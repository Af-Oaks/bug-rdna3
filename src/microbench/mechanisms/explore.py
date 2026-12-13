"""Run one mechanism ladder: every ladder value x profile, timed with telemetry (exploratory).

A ladder (ladders.json) varies one preprocessor define of one kernel. For every
value and profile this:

1. builds the shader and compiles it once without dispatch, keeping the final
   assembly: subgroup size, RADV's statistics, a code digest and the count of
   the ladder's signature instructions. A value whose code lacks its signature
   is refused (the mechanism was compiled away), and a profile whose digest and
   wave equal the reference's is a null control;
2. validates the outputs exactly (both oracles), and once per run checks that
   the three negative controls are rejected;
3. sizes a batch so one timed repetition lasts about `target_rep_ns`;
4. times `blocks` rotated blocks of every profile plus the reference's A/A twin,
   joining every repetition's host window to the gpu_metrics samples taken during
   it (clock, activity, power, memory controller).

The summary gives, per case and value, each profile's median time per dispatch
and steady-clock cycles, its block-bootstrap ratio to the reference (same value)
with the twin's noise floor, and per profile the ratio of every value to the
ladder's first value. Nothing here is a pinned-clock result.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import statistics
from pathlib import Path

from core import gpuenv, gputelemetry, util
from core.session import Session

from . import analyze, oracle, run

HERE = Path(__file__).resolve().parent
STATIC_KEYS = ("VGPRs", "SGPRs", "Subgroups per SIMD", "Instructions", "VOPD", "VALU", "SALU",
               "Latency", "Inverse Throughput", "Code size", "Spilled VGPRs", "Scratch size", "LDS size")
_ENCODING = re.compile(r"^(?:[0-9a-fA-F]{8})(?:\s+[0-9a-fA-F]{8})*$")
_REPEATED = re.compile(r"^\(then repeated (\d+) times\)$")
_BLOCK = re.compile(r"(?m)^(BB\w+):\s*\n(.*?)(?=^BB\w+:|\Z)", flags=re.S)
_BRANCH_TARGET = re.compile(r"(?m)^\s*s_c?branch\w*\s+\.?L?(BB\w+)\b")


def _validate_work_loop_gate(mb: str, gate: object) -> None:
    if not isinstance(gate, dict) or not isinstance(gate.get("operations"), dict) or not gate["operations"]:
        raise run.MechanismsError(f"{mb}: work_loop_gate needs a nonempty operations map")
    for name, spec in gate["operations"].items():
        if (not isinstance(spec, dict) or int(spec.get("count", 0)) < 1
                or not isinstance(spec.get("opcodes"), dict) or not spec["opcodes"]):
            raise run.MechanismsError(f"{mb}: invalid work_loop_gate operation {name!r}")
        for pattern, weight in spec["opcodes"].items():
            try:
                re.compile(pattern)
            except re.error as exc:
                raise run.MechanismsError(f"{mb}: invalid work_loop_gate regex {pattern!r}") from exc
            if int(weight) < 1:
                raise run.MechanismsError(f"{mb}: work_loop_gate weight must be positive for {name!r}")


def work_loop_gate_for_value(mb: str, lad: dict, value: int) -> dict:
    """Resolve explicit per-value counts; a missing or extra value is an error."""
    gate = lad["work_loop_gate"]
    if not isinstance(gate, dict) or not isinstance(gate.get("operations"), dict):
        raise run.MechanismsError(f"{mb}: invalid work_loop_gate")
    resolved = {**gate, "operations": {}}
    keys = {str(v) for v in lad["values"]}
    for name, spec in gate["operations"].items():
        if not isinstance(spec, dict):
            raise run.MechanismsError(f"{mb}: invalid work_loop_gate operation {name!r}")
        if "count_by_value" in spec:
            counts = spec["count_by_value"]
            if "count" in spec or not isinstance(counts, dict) or set(counts) != keys:
                raise run.MechanismsError(f"{mb}: {name} needs exactly one count for every ladder value")
            if str(value) not in counts:
                raise run.MechanismsError(f"{mb}: {name} has no count for {value}")
            operation = {k: v for k, v in spec.items() if k != "count_by_value"}
            operation["count"] = counts[str(value)]
        else:
            operation = spec.copy()
        resolved["operations"][name] = operation
    _validate_work_loop_gate(mb, resolved)
    return resolved


def definition() -> dict:
    spec = json.loads((HERE / "ladders.json").read_text(encoding="utf-8"))
    for c in spec["cases"].values():
        oracle.validate_case(int(c["count"]), int(c["iterations"]))
    for mb, lad in spec["ladders"].items():
        if lad["reference"] not in lad["profiles"]:
            raise run.MechanismsError(f"{mb}: reference must be one of its profiles")
        if not (HERE / lad["kernel"]).is_file():
            raise run.MechanismsError(f"{mb}: missing kernel {lad['kernel']}")
        if "work_loop_gate" in lad:
            for value in lad["values"]:
                work_loop_gate_for_value(mb, lad, value)
        for case in lad["cases"]:
            if case not in spec["cases"]:
                raise run.MechanismsError(f"{mb}: unknown case {case}")
            # The kernel loop takes `step` steps per pass, so a count that is not a
            # multiple would run a different number of additions than the oracle expects.
            iterations = int(spec["cases"][case]["iterations"])
            if iterations % int(lad["step"]):
                raise run.MechanismsError(f"{mb}: case {case} iterations not a multiple of step {lad['step']}")
            count = int(spec["cases"][case]["count"])
            if lad.get("power_of_two_count") and count & (count - 1):
                raise run.MechanismsError(f"{mb}: case {case} count must be a power of two")
            if "max_exact_integer" in lad and oracle.max_intermediate(count, iterations) >= int(lad["max_exact_integer"]):
                raise run.MechanismsError(f"{mb}: case {case} exceeds max_exact_integer {lad['max_exact_integer']}")
    return spec


def expand_repetitions(assembly: str) -> str:
    """Expand RADV's compressed instructions; malformed or excessive counts fail closed."""
    lines = []
    previous = None
    for raw in assembly.splitlines():
        stripped = raw.strip()
        if stripped.startswith("(then repeated"):
            match = _REPEATED.fullmatch(stripped)
            if not match or previous is None or int(match.group(1)) > 4096:
                raise run.MechanismsError("invalid repeated-instruction marker")
            lines.extend([previous] * int(match.group(1)))
            continue
        line = raw.partition(";")[0].split("//", 1)[0].strip()
        previous = raw if line and not line.endswith(":") and analyze._OPCODE.match(line) else None
        lines.append(raw)
    return "\n".join(lines)


def code_digest(assembly: str) -> str:
    """Digest words in the reported assembly, or normalized text if unavailable.

    This identifies the representation, not a verified copy of the uploaded
    executable: RADV's LLVM representation can contain symbolic relocations.
    Expand compressed repeats first.
    """
    text, words, encoded = [], [], True
    for raw in expand_repetitions(assembly).splitlines():
        line, _, comment = raw.partition(";")
        line = line.split("//", 1)[0].strip()
        if not line or line.endswith(":") or not analyze._OPCODE.match(line):
            continue
        text.append(" ".join(line.split()))
        if _ENCODING.match(comment.strip()):
            words.append(comment.strip().lower())
        else:
            encoded = False
    chosen = words if encoded and words else text
    return hashlib.sha256("\n".join(chosen).encode()).hexdigest()


def signature_count(assembly: str, pattern: str) -> int:
    rx = re.compile(pattern)
    n = 0
    for raw in expand_repetitions(assembly).splitlines():
        line = raw.partition(";")[0].split("//", 1)[0].strip()
        m = analyze._OPCODE.match(line)
        if m and rx.search(m.group(1)):
            n += 1
    return n


def mnemonic_counts(assembly: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for raw in expand_repetitions(assembly).splitlines():
        line = raw.partition(";")[0].split("//", 1)[0].strip()
        m = analyze._OPCODE.match(line)
        if m and not line.endswith(":"):
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return counts


def work_loop_audit(assembly: str, gate: dict) -> dict:
    """Locate the backward-branch work loop, expand repeat markers and count slot operations."""
    _validate_work_loop_gate("work_loop_audit", gate)
    by_label: dict[str, str] = {}
    seen: set[str] = set()
    back_targets: list[str] = []
    for match in _BLOCK.finditer(assembly):
        label, body = match.group(1), match.group(2)
        if label in by_label:
            raise run.MechanismsError(f"duplicate basic-block label {label} in assembly")
        by_label[label] = body
        seen.add(label)
        for target in _BRANCH_TARGET.findall(body):
            if target in seen:
                back_targets.append(target)
    if not back_targets or (len(back_targets) != 1 and not gate.get("allow_helper_loops")):
        raise run.MechanismsError(f"missing or ambiguous backward-branch work loop: {back_targets}")
    loop_label = back_targets[0]
    expanded = expand_repetitions(by_label[loop_label])
    opcodes: list[str] = []
    for raw in expanded.splitlines():
        line = raw.partition(";")[0].split("//", 1)[0].strip()
        if not line or line.endswith(":") or not analyze._OPCODE.match(line):
            continue
        for part in line.split(analyze.DUAL_SEPARATOR):
            m = analyze._OPCODE.match(part.strip())
            if m:
                opcodes.append(m.group(1))
    counts: dict[str, int] = {}
    expected: dict[str, int] = {}
    for name, spec in gate["operations"].items():
        expected[name] = int(spec["count"])
        total = 0
        for pattern, weight in spec["opcodes"].items():
            rx = re.compile(pattern)
            total += sum(int(weight) for op in opcodes if rx.search(op))
        counts[name] = total
    return {"loop_label": loop_label, "counts": counts, "expected": expected, "passed": counts == expected}


def split_slot(slot: str) -> tuple[str, int]:
    """`profile[@N][#twin]` -> (profile, required subgroup size or 0)."""
    base = slot.split("#", 1)[0]
    profile, _, size = base.partition("@")
    return profile, int(size) if size else 0


def _defines(lad: dict, value: int) -> dict[str, int]:
    return {**lad.get("fixed", {}), lad["variable"]: value}


def _output_oracle(lad: dict, value: int) -> str:
    modes = lad.get("output_oracles")
    if modes is None:
        return "float"
    if str(value) not in modes:
        raise run.MechanismsError(f"no output oracle for ladder value {value}")
    return modes[str(value)]


def _probe(lad: dict) -> tuple[str, int]:
    log2 = lad.get("probe_log2")
    return lad.get("memory", "host"), (16 << int(log2)) if log2 is not None else 0


def _heap(lad: dict, value: int) -> int:
    """Descriptors in the probe array: the kernel's HEAP define (MB-025), else none. The
    negative controls' ladder stub has no variable and no heap."""
    if "variable" not in lad:
        return 0
    return int(_defines(lad, value).get("HEAP", 0))


def clock_stamps(lad: dict, value: int) -> bool | int:
    """CLOCK=8 MB-039 uses the extended 64-byte layout; other twins use 32 bytes."""
    if "variable" not in lad:
        return False
    clock = int(_defines(lad, value).get("CLOCK", 0))
    if clock == 8 and lad.get("kernel") == "kernel_fma_multiplicand.comp":
        return 2
    return clock != 0


_CLK_SLOT = re.compile(r"#clk([12])$")


def slot_clock(slot: str) -> int:
    """Twin slot suffix: profile@N#clk1 is the measured twin (CLOCK=1), #clk2 the empty twin; else 0."""
    m = _CLK_SLOT.search(slot)
    return int(m.group(1)) if m else 0


def twin_env(lad: dict) -> str:
    """Twins need SPIR-V >= 1.3 (subgroupElect); every arm of a twin unit uses this env."""
    env = lad.get("target_env")
    return env if env in ("vulkan1.1", "vulkan1.2", "vulkan1.3") else "vulkan1.1"


def twin_capable(lad: dict) -> bool:
    """Kernels instrumented with the TWIN_BEGIN/TWIN_END blocks (CLOCK 0..2)."""
    path = Path(__file__).resolve().parent / lad.get("kernel", "")
    return path.is_file() and "TWIN_BEGIN" in path.read_text(encoding="utf-8")


def _static(session: Session, label: str, lad: dict, value: int, profile: str, spv: Path) -> dict:
    _memory, probe = _probe(lad)
    base, rss = split_slot(profile)
    data = run.dispatch(session, base, f"{label}_static_v{value}_{profile.replace('@', '-w')}", spv, 64,
                        max(64, int(lad["step"])), mode="compile", probe_bytes=probe, required_subgroup=rss,
                        heap=_heap(lad, value), probe_pattern=lad.get("probe_pattern", "zero"),
                        output_oracle=_output_oracle(lad, value),
                        clock=clock_stamps(lad, value) or slot_clock(profile) != 0,
                        full_subgroups=bool(lad.get("full_subgroups", False)))
    asm = analyze.final_assembly(data, lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))
    stats = data.get("statistics", {})
    counts = mnemonic_counts(asm)
    work_loop = work_loop_audit(asm, work_loop_gate_for_value("static", lad, value)) if "work_loop_gate" in lad else None
    return {"value": value, "profile": profile, "subgroup_size": data["subgroup_size"],
            "code_sha256": code_digest(asm), "signature": signature_count(asm, lad["signature"]),
            "work_loop": work_loop,
            "depctr": counts.get("s_waitcnt_depctr", 0), "delay_alu": counts.get("s_delay_alu", 0),
            "waitcnt": sum(v for k, v in counts.items() if k.startswith("s_waitcnt") and k != "s_waitcnt_depctr"),
            "clause": counts.get("s_clause", 0), "branches": sum(v for k, v in counts.items() if k.startswith("s_cbranch")),
            "assembly_file": str(Path(data["run_directory"])),
            **{k: stats.get(k) for k in STATIC_KEYS}}


def _validate(session: Session, label: str, lad: dict, value: int, profile: str, spv: Path, case: dict,
              control: str = "normal") -> None:
    memory, probe = _probe(lad)
    base, rss = split_slot(profile)
    # Negative controls and the small validation use the case geometry with few iterations.
    step = int(lad["step"])
    clock = clock_stamps(lad, value) or slot_clock(profile) != 0
    iterations = max(step, (int(case["iterations"]) // 64) // step * step)
    if clock:
        iterations = max(iterations, min(int(case["iterations"]), 256 // step * step))
    run.dispatch(session, base, f"{label}_val_v{value}_{profile.replace('@', '-w')}_{control}", spv,
                 int(case["count"]), iterations, mode="validate", control=control, warmup=1, repetitions=1,
                 memory=memory, probe_bytes=probe, required_subgroup=rss, heap=_heap(lad, value),
                 probe_pattern=lad.get("probe_pattern", "zero"), output_oracle=_output_oracle(lad, value),
                 clock=clock,
                 full_subgroups=bool(lad.get("full_subgroups", False)))


def _size_batch(session: Session, label: str, lad: dict, value: int, profile: str, spv: Path, case_name: str,
                case: dict, spec: dict) -> int:
    memory, probe = _probe(lad)
    base, rss = split_slot(profile)
    data = run.dispatch(session, base, f"{label}_sizing_{case_name}_v{value}", spv, int(case["count"]),
                        int(case["iterations"]), mode="time", warmup=1, repetitions=2, batch=1,
                        memory=memory, probe_bytes=probe, required_subgroup=rss, heap=_heap(lad, value),
                        probe_pattern=lad.get("probe_pattern", "zero"), output_oracle=_output_oracle(lad, value))
    per = statistics.median(data["reps_ns"])
    if per > float(spec["max_dispatch_ns"]):
        raise run.MechanismsError(f"{case_name} value {value}: one dispatch takes {per / 1e6:.0f} ms; "
                                  "refusing to batch past the GPU timeout margin")
    return max(1, min(4096, round(float(spec["target_rep_ns"]) / per)))


def _timed(session: Session, label: str, lad: dict, value: int, slot: str, spv: Path, case_name: str,
           case: dict, batch: int, block: int, spec: dict, sampler: gputelemetry.Sampler) -> list[dict]:
    memory, probe = _probe(lad)
    profile = slot.split("#", 1)[0]
    base, rss = split_slot(slot)
    data = run.dispatch(session, base, f"{label}_b{block}_{case_name}_v{value}_{slot.replace('#', '-').replace('@', '-w')}",
                        spv, int(case["count"]), int(case["iterations"]), mode="time", warmup=int(spec["warmup"]),
                        repetitions=int(spec["repetitions"]), batch=batch, memory=memory, probe_bytes=probe,
                        required_subgroup=rss, heap=_heap(lad, value), probe_pattern=lad.get("probe_pattern", "zero"),
                        output_oracle=_output_oracle(lad, value))
    windows = data.get("reps_host_ns") or []
    if len(windows) != len(data["reps_ns"]):
        raise run.MechanismsError(f"{slot} {case_name} v{value} block {block}: host windows missing")
    rows = []
    for r, (ns, (start, end)) in enumerate(zip(data["reps_ns"], windows, strict=True)):
        tel = gputelemetry.window(sampler.samples, int(start), int(end))
        per = float(ns) / batch
        steady = tel.get("steady_mhz")
        rows.append({"block": block, "case": case_name, "value": value, "slot": slot, "profile": profile, "rep": r,
                     "batch": batch, "gpu_ns_per_dispatch": per,
                     "cycles_steady_per_dispatch": per * steady * 1e-3 if steady else None,
                     "host_window_ns": int(end) - int(start), "telemetry_samples": tel["n"],
                     **{k: tel.get(k) for k in ("steady_mhz", "effective_mhz", "clock_cv", "gfx_activity_mean",
                                                "umc_activity_mean", "power_mean_w", "hotspot_max_c")}})
    return rows


def _block_medians(rows: list[dict], key: str, **match) -> dict[int, float]:
    out = {}
    for b in sorted({r["block"] for r in rows}):
        vals = [r[key] for r in rows if r["block"] == b and r[key] and all(r[k] == v for k, v in match.items())]
        if vals:
            out[b] = statistics.median(vals)
    return out


def _ratio(rows: list[dict], key: str, num: dict, den: dict) -> dict | None:
    a, b = _block_medians(rows, key, **num), _block_medians(rows, key, **den)
    ratios = [a[k] / b[k] for k in sorted(a) if b.get(k)]
    if len(ratios) < 2:
        return None
    s = analyze.paired_block_stats(ratios, (0.98, 1.02))
    return {"median": s["median_ratio"], "ci": [s["ci_95_lower"], s["ci_95_upper"]], "blocks": s["blocks"]}


def summarize(rows: list[dict], static: list[dict], lad: dict) -> list[dict]:
    ref = lad["reference"]
    st = {(s["value"], s["profile"]): s for s in static}
    out = []
    for case in lad["cases"]:
        for value in lad["values"]:
            twin = _ratio(rows, "gpu_ns_per_dispatch", {"case": case, "value": value, "slot": ref + "#twin"},
                          {"case": case, "value": value, "slot": ref})
            for slot in [*lad["profiles"], ref + "#twin"]:
                profile = slot.split("#", 1)[0]
                mine = [r for r in rows if r["case"] == case and r["value"] == value and r["slot"] == slot]
                if not mine:
                    continue
                s = st[(value, profile)]
                identical = (s["code_sha256"], s["subgroup_size"]) == (st[(value, ref)]["code_sha256"],
                                                                       st[(value, ref)]["subgroup_size"])
                vs_ref = _ratio(rows, "gpu_ns_per_dispatch", {"case": case, "value": value, "slot": slot},
                                {"case": case, "value": value, "slot": ref})
                vs_first = _ratio(rows, "gpu_ns_per_dispatch", {"case": case, "value": value, "slot": slot},
                                  {"case": case, "value": lad["values"][0], "slot": slot})
                cyc_first = _ratio(rows, "cycles_steady_per_dispatch", {"case": case, "value": value, "slot": slot},
                                   {"case": case, "value": lad["values"][0], "slot": slot})
                if slot == ref:
                    reading = "reference"
                elif slot.endswith("#twin"):
                    reading = "A/A noise floor"
                elif identical:
                    reading = "null control (code identical to reference)"
                elif vs_ref and twin and (vs_ref["ci"][1] < min(1.0, twin["ci"][0])
                                          or vs_ref["ci"][0] > max(1.0, twin["ci"][1])):
                    reading = "faster than reference" if vs_ref["median"] < 1 else "slower than reference"
                else:
                    reading = "not separated from noise"
                def med(k, sample=mine):
                    values = [r[k] for r in sample if r.get(k) is not None]
                    return statistics.median(values) if values else None
                out.append({"case": case, "value": value, "slot": slot, "wave": s["subgroup_size"],
                            "vgprs": s["VGPRs"], "subgroups_per_simd": s["Subgroups per SIMD"],
                            "instructions": s["Instructions"], "signature": s["signature"], "vopd": s["VOPD"],
                            "depctr": s["depctr"], "waitcnt": s["waitcnt"], "clause": s["clause"],
                            "median_us_per_dispatch": med("gpu_ns_per_dispatch") / 1e3,
                            "median_steady_mhz": med("steady_mhz"), "median_power_w": med("power_mean_w"),
                            "median_umc_activity": med("umc_activity_mean"),
                            "ratio_vs_reference": vs_ref, "twin_floor": twin, "reading": reading,
                            "ratio_vs_first_value": vs_first, "cycles_ratio_vs_first_value": cyc_first})
    return out


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in r.items()})


def explore(session: Session, mb: str, label: str, blocks: int | None = None, timing: bool = True) -> dict:
    """`timing=False` stops after the static compile, the signature gate, the negative
    controls and exact validation; it needs no idle GPU (nothing is timed), so it runs
    while gate E7 fails (2026-10-25: Steam's web helper kept the GPU ~16% busy)."""
    spec = definition()
    if mb not in spec["ladders"]:
        raise run.MechanismsError(f"unknown ladder {mb}; known: {sorted(spec['ladders'])}")
    lad = spec["ladders"][mb]
    for value in lad["values"]:
        reason = lad.get("execution_blocked_values", {}).get(str(value))
        if reason:
            raise run.MechanismsError(f"{mb} value {value} execution blocked: {reason}")
    if timing and lad.get("timing_blocked"):
        raise run.MechanismsError(f"{mb} timing blocked: {lad['timing_blocked']}")
    out_dir = run.artifacts_root() / ("explore" if timing else "static") / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    report = gpuenv.preflight()
    blocking = [g for g in report.failed if g.id in set(spec["required_gates"])] if timing else []
    if blocking:
        raise run.MechanismsError("exploratory timing needs " + ", ".join(spec["required_gates"]) + "; failed: "
                                  + "; ".join(f"{g.id} {g.name} ({g.detail})" for g in blocking))
    out_dir.mkdir(parents=True)
    run.build(session)
    spvs = {v: run.variant_spv(session, lad["kernel"], _defines(lad, v), lad.get("target_env")) for v in lad["values"]}
    static = [_static(session, label, lad, v, p, spvs[v]) for v in lad["values"] for p in lad["profiles"]]
    util.write_json(out_dir / "static.json", static)
    # `min_signature`: how many signature instructions must survive. A loop the compiler
    # folded keeps its branch but loses its work (MB-014 run t3: 16 FMAs became one).
    floor = int(lad.get("min_signature", 1))
    lost = [s for s in static if s["signature"] < floor]
    if lost:
        raise run.MechanismsError(f"{mb}: fewer than {floor} instructions matching {lad['signature']!r} in "
                                  f"{[(s['value'], s['profile'], s['signature']) for s in lost]}; "
                                  "the mechanism was compiled away")
    if "work_loop_gate" in lad:
        failed_loops = [s for s in static if not s.get("work_loop", {}).get("passed")]
        if failed_loops:
            raise run.MechanismsError(
                f"{mb}: work-loop gate failed in "
                f"{[(s['value'], s['profile'], s['work_loop']['counts'], s['work_loop']['expected']) for s in failed_loops]}"
            )
    # The negative controls qualify this folder's runner and oracles, so they run on one
    # fixed probe-free kernel: the runner refuses controls while a probe buffer is bound.
    control_lad = {"step": 8, "memory": "host"}
    control_spv = run.variant_spv(session, "kernel_occupancy.comp", {"BOUND": 0, "LDS_BYTES": 0})
    for control in ("zero-work", "partial-write", "corrupt-output"):
        _validate(session, label, control_lad, 0, lad["reference"], control_spv, spec["cases"]["low"], control)
    for v in lad["values"]:
        for p in lad["profiles"]:
            for case_name in lad["cases"]:
                _validate(session, f"{label}_{case_name}", lad, v, p, spvs[v], spec["cases"][case_name])
    if not timing:
        result = {"ladder": mb, "label": label, "question": lad["question"], "timed": False,
                  "environment": report.to_dict(), "static": static,
                  "identity": {"sources": run.source_identity(), "orchestration": run.orchestration_identity()}}
        util.write_json(out_dir / "summary.json", result)
        session.record_artifact(out_dir / "summary.json", kind="mechanisms_static",
                                producer="microbench.mechanisms.explore")
        return result
    rows: list[dict] = []
    n_blocks = int(blocks or spec["blocks"])
    slots_all = [*lad["profiles"], lad["reference"] + "#twin"]
    with run.exploratory_timing(), gputelemetry.Sampler(out_dir / "telemetry.csv",
                                                        interval_s=float(spec["telemetry_interval_s"])) as sampler:
        batches = {(c, v): _size_batch(session, label, lad, v, lad["reference"], spvs[v], c, spec["cases"][c], spec)
                   for c in lad["cases"] for v in lad["values"]}
        for b in range(n_blocks):
            for case_name in lad["cases"]:
                for v in lad["values"]:
                    k = (b + v) % len(slots_all)
                    for slot in slots_all[k:] + slots_all[:k]:
                        rows += _timed(session, label, lad, v, slot, spvs[v], case_name, spec["cases"][case_name],
                                       batches[(case_name, v)], b, spec, sampler)
    _write_csv(out_dir / "rows.csv", rows)
    summary = summarize(rows, static, lad)
    _write_csv(out_dir / "summary.csv", summary)
    result = {"ladder": mb, "label": label, "question": lad["question"], "claim_level": spec["claim_level"],
              "environment": report.to_dict(), "batches": {f"{c}/{v}": n for (c, v), n in batches.items()},
              "static": static, "summary": summary, "rows": len(rows),
              "identity": {"sources": run.source_identity(), "orchestration": run.orchestration_identity()}}
    util.write_json(out_dir / "summary.json", result)
    for p in (out_dir / "summary.json", out_dir / "summary.csv", out_dir / "rows.csv", out_dir / "static.json"):
        session.record_artifact(p, kind="mechanisms_explore", producer="microbench.mechanisms.explore")
    return result


def format_static(result: dict) -> str:
    lines = [f"{result['ladder']} (static, exact outputs validated): {result['question']}"]
    for s in result["static"]:
        lines.append(f"  v={s['value']:<6} {s['profile']:24} w{s['subgroup_size']} vgpr {s['VGPRs']} occ "
                     f"{s['Subgroups per SIMD']} instr {s['Instructions']} sig {s['signature']} vopd {s['VOPD']} "
                     f"wait {s['waitcnt']} depctr {s['depctr']} delay {s['delay_alu']} clause {s['clause']} "
                     f"br {s['branches']} lds {s.get('LDS size')}")
    return "\n".join(lines)


def format_summary(result: dict) -> str:
    if not result.get("summary"):
        return format_static(result)
    lines = [f"{result['ladder']}: {result['question']}", f"  ({result['claim_level'].split(':')[0]})"]
    for r in result["summary"]:
        vr, vf = r["ratio_vs_reference"], r["ratio_vs_first_value"]
        lines.append(f"  {r['case']:4} v={r['value']:<6} {r['slot']:24} w{r['wave']} vgpr {r['vgprs']} "
                     f"occ {r['subgroups_per_simd']} sig {r['signature']:4} {r['median_us_per_dispatch']:9.1f} us "
                     f"@{(r['median_steady_mhz'] or 0):5.0f} MHz"
                     + (f" vs ref {vr['median']:.3f} [{vr['ci'][0]:.3f},{vr['ci'][1]:.3f}]" if vr else "")
                     + (f" vs v0 {vf['median']:.3f}" if vf else "") + f"  {r['reading']}")
    return "\n".join(lines)
