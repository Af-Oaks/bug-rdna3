"""Exploratory compiler-mutation timing, read together with clock and counter telemetry.

    tcc microbench fp32-vopd --session <id> --mode explore --label <fresh>

Why (2026-10-24, user direction): the pinned path (run.py `timed_contrast`) stays
blocked until the root clock grant exists. This path runs the same specimen under
every compiler profile in explore.json without pinning, and records, for every
timed repetition:

* the GPU duration (timestamp queries), per dispatch of a serialized batch;
* the clock it ran at, sampled from sysfs gpu_metrics during that repetition's
  host window, and the clock-time integral (an estimate of core cycles);
* graphics-engine and memory-controller activity, power, hotspot temperature
  and the raw throttle bits;

and, once per profile and case, the static code (ISA digest, VGPRs, the
occupancy ACO allocates for -- "Subgroups per SIMD" -- VOPD count, ACO's latency
model) and, when the telemetry RADV build exists (scripts/build_mesa_perf.sh),
the hardware counters of one dispatch: waves, instructions, VALU/SALU busy and
the L0/L1/L2 cache hit ratios.

What makes a ratio here worth reading, and what it still cannot mean:

* the reference profile runs twice per block in separate processes (A/A twin),
  so the run carries its own noise floor under the same unpinned conditions;
* slot order rotates every block, so drift cannot line up with one profile;
* a profile whose code is byte-identical to the reference is a null control,
  and is flagged as such instead of being read as an effect;
* counters are used only if the counter build compiled byte-identical code, and
  the wave counter is checked against the exact launched wave count.

Two additions from run x1 (2026-10-25):

* `--unroll U` runs kernel_unroll.comp, the same additions with the loop body
  written out U times, so loop control stops dominating (x1: 6 instructions per
  iteration, 1 VALU). The oracle is unchanged; batches are re-sized by a probe
  so a repetition still lasts about 100 ms.
* `counter_check()` tests each counter family on configurations whose answer is
  known (linearity in work, bytes written back, a warm re-read that must hit L2).
  Its verdicts travel with the run, and a counter that fails is not reported.

None of this is a pin. Results are labeled exploratory; they direct the pinned
experiment and cannot satisfy its frozen decision rules.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import statistics
from pathlib import Path

from core import gpuenv, gputelemetry, paths, provenance, util
from core.session import Session

from . import analyze, oracle, run
from .run import Fp32VopdError

HERE = Path(__file__).resolve().parent
PERF_ICD_GLOB = "build/install_perf/share/vulkan/icd.d/radeon_icd.*.json"
STATIC_KEYS = ("VGPRs", "SGPRs", "Subgroups per SIMD", "Instructions", "VOPD", "VALU", "SALU",
               "Latency", "Inverse Throughput", "Code size", "Spilled VGPRs", "Scratch size")
UNROLLS = (1, 2, 4, 8, 16, 32)
MIXES = {1: "fma", 2: "mul", 3: "int", 4: "trans", 5: "ac6", 6: "ac6mem"}   # kernel_mix.comp OP values
MIX_STEPS = {5: 8, 6: 8}            # steps per loop iteration; 32 unless listed
MIX_PROBE_LOADS = {6: 2}            # probe loads per step (OP 6 needs --wset)
TARGET_REP_NS = 100e6
MAX_DISPATCH_NS = 1e9               # one dispatch longer than this is refused (GPU timeout margin)
# Scale for gpu_metrics UMC activity: 100% = the RX 7800 XT's published peak
# (19.5 Gbps x 256 bit = 624 GB/s). Cross-checked by cache sweep c1 (MB-008):
# at 512 MB it implies 116 B per missing load, against RDNA3's 128 B line.
DRAM_PEAK_BYTES_PER_S = 624e9
COUNTER_KEYS = ("GPU active cycles", "Waves", "Instructions", "VALU Instructions",
                "SALU Instructions", "VALU Busy", "SALU Busy", "L0 cache hit ratio",
                "L1 cache hit ratio", "L2 cache hit ratio", "VRAM read size", "VRAM write size")


def definition() -> dict:
    spec = json.loads((HERE / "explore.json").read_text(encoding="utf-8"))
    for name, c in spec["cases"].items():
        oracle.validate_case(int(c["count"]), int(c["iterations"]))
        if not 1 <= int(c["batch"]) <= 4096:
            raise Fp32VopdError(f"explore case {name}: batch out of range")
    if spec["reference"] not in spec["profiles"]:
        raise Fp32VopdError("the explore reference must be one of its profiles")
    return spec


_ENCODING = re.compile(r"^(?:[0-9a-fA-F]{8})(?:\s+[0-9a-fA-F]{8})*$")


def code_digest(assembly: str) -> str:
    """Digest of the emitted code.

    When every instruction line carries its machine encoding (RADV prints the
    words after `;`), the digest is over the encodings: the same binary prints
    differently under different LLVM disassemblers (`v10` vs `v10.l` for a 16-bit
    operand, perf vs stock build, 2026-10-25). Otherwise it is over the
    whitespace-normalized instruction text, so comments and offsets cannot differ.
    Compressed repeats ("(then repeated N times)") keep their count in both modes.
    """
    text, words, encoded = [], [], True
    for raw in assembly.splitlines():
        line, _, comment = raw.partition(";")
        line = line.split("//", 1)[0].strip()
        if line.startswith("(then repeated"):
            text.append(line)
            words.append(line)
            continue
        if not line or line.endswith(":") or not analyze._OPCODE.match(line):
            continue
        text.append(" ".join(line.split()))
        comment = comment.strip()
        if _ENCODING.match(comment):
            words.append(comment.lower())
        else:
            encoded = False
    chosen = words if encoded and words else text
    return hashlib.sha256("\n".join(chosen).encode()).hexdigest()


def _assembly(data: dict) -> str:
    return analyze.final_assembly(
        data, lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))


def perf_icd() -> Path | None:
    found = sorted(paths.repo_root().glob(PERF_ICD_GLOB))
    return found[0] if found else None


def slots(spec: dict, block: int) -> list[str]:
    """Profiles plus the reference's A/A twin, rotated by block."""
    names = [*spec["profiles"], spec["reference"] + "#twin"]
    k = block % len(names)
    return names[k:] + names[:k]


def unroll_spv(session: Session, unroll: int) -> Path | None:
    """The ladder's shader for `unroll`; None means the built kernel.spv (U = 1, run x1)."""
    if unroll not in UNROLLS:
        raise Fp32VopdError(f"unroll must be one of {UNROLLS}")
    if unroll == 1:
        return None
    return _variant_spv(session, "kernel_unroll.comp", "UNROLL", unroll, f"u{unroll}")


def mix_spv(session: Session, op: int, wset_log2: int | None = None) -> Path:
    """The opcode ladder's shader (32 steps per iteration through MIXES[op])."""
    if op not in MIXES:
        raise Fp32VopdError(f"mix must be one of {sorted(MIXES)} ({MIXES})")
    if (op in MIX_PROBE_LOADS) != (wset_log2 is not None):
        raise Fp32VopdError(f"mix {op} {'needs' if op in MIX_PROBE_LOADS else 'takes no'} --wset")
    if wset_log2 is None:
        return _variant_spv(session, "kernel_mix.comp", "OP", op, f"mix{op}")
    if not 8 <= wset_log2 <= 25:
        raise Fp32VopdError("--wset must be 8..25 (4 KB .. 512 MB of vec4)")
    return _variant_spv(session, "kernel_mix.comp", "OP", op, f"mix{op}-w{wset_log2}",
                        extra={"WSET_LOG2": wset_log2})


def _variant_spv(session: Session, name: str, define: str, value: int, stem: str,
                 extra: dict[str, int] | None = None) -> Path:
    source = HERE / name
    digest = provenance.sha256_file(source)
    sub = digest[:16] if name == "kernel_unroll.comp" else f"{source.stem}-{digest[:16]}"
    directory = run.artifacts_root() / "explore" / "spv" / sub
    spv, record = directory / f"{stem}.spv", directory / f"{stem}.json"
    if spv.is_file() and record.is_file():
        if json.loads(record.read_text(encoding="utf-8")).get("spv_sha256") != provenance.sha256_file(spv):
            raise Fp32VopdError(f"unroll shader changed on disk: {spv}")
        return spv
    directory.mkdir(parents=True, exist_ok=True)
    defines = [f"-D{define}={value}", *(f"-D{k}={v}" for k, v in (extra or {}).items())]
    for i, argv in enumerate((["glslangValidator", "-V", *defines, str(source), "-o", str(spv)],
                              ["spirv-val", str(spv)])):
        if provenance.run_recorded(session, f"fp32_vopd_{stem}_{i}", argv, timeout=120).returncode:
            raise Fp32VopdError(f"building {name} with {define}={value} failed at {argv[0]}; see the session logs")
    util.write_json(record, {"source": str(source), "source_sha256": digest, define.lower(): value,
                             **{k.lower(): v for k, v in (extra or {}).items()},
                             "spv_sha256": provenance.sha256_file(spv)})
    return spv


def _size_batch(session: Session, label: str, reference: str, case: str, c: dict,
                spv: Path | None, memory: str = "host", probe_bytes: int = 0) -> int:
    """Re-size a case's batch so one repetition lasts about TARGET_REP_NS on this shader.

    The probe is ONE dispatch per submission. It once reused explore.json's batch
    (sized on kernel.comp): the memory-bearing AC6 kernel then ran for seconds per
    submission and tripped the kernel's gfx ring timeout twice (two ring resets,
    2026-10-25 06:06/06:07). A shader whose single dispatch already exceeds
    MAX_DISPATCH_NS is refused rather than batched.
    """
    data = run.dispatch(session, reference, f"{label}_sizing_{case}", int(c["count"]),
                        int(c["iterations"]), mode="time", warmup=1, repetitions=2,
                        batch=1, spv=spv, memory=memory, probe_bytes=probe_bytes)
    per_dispatch = statistics.median(data["reps_ns"])
    if per_dispatch > MAX_DISPATCH_NS:
        raise Fp32VopdError(f"case {case}: one dispatch takes {per_dispatch / 1e6:.0f} ms; "
                            f"refusing to batch past the GPU timeout")
    return max(1, min(4096, round(TARGET_REP_NS / per_dispatch)))


# Known-answer configurations for counter_check: (name, count, iterations, batch).
_CHECKS = (("lin_a", 3840, 4096, 1), ("lin_b", 3840, 16384, 1), ("lin_c", 3840, 65536, 1),
           ("warm_1", 61440, 64, 1), ("warm_8", 61440, 64, 8))
# Cache levels are tested inside one dispatch with kernel_wset.comp: a working set
# that fits the level must hit >= 90%, and one 4x (or 16x) its published capacity
# must hit within 15 points of capacity / working set. (level, log2 that fits,
# log2 beyond, expected hit beyond.) A first version tested a warm re-read across
# serialized dispatches; the barrier between them writes back and invalidates the
# caches (report.py ledger, 2026-10-25), so it wrongly failed every cache counter.
_CACHE_CHECKS = (("L0 cache hit ratio", 8, 12, 50.0), ("L1 cache hit ratio", 12, 16, 25.0),
                 ("L2 cache hit ratio", 16, 20, 25.0))


def counter_verdicts(values: dict[str, dict], reference_wave: int = 32) -> dict[str, dict]:
    """Judge each counter on the _CHECKS readings; pure, so it is tested on CPU.

    * GPU active cycles must grow linearly with iterations (two slopes within 2%).
      Its unit is not established by this, so it is reported as relative work.
    * Waves must equal the launched wave count exactly.
    * VRAM write bytes, with buffers in VRAM: batch 8 writes back the output 7
      times inside the query (the last write-back falls after it), so the reading
      over 7 x bytes is the counter's unit factor; it must agree across cases.
    * VRAM read bytes must be at least the input once.
    * A cache hit ratio must be >= 90% for a working set that fits its level and
      near capacity / working set beyond it (_CACHE_CHECKS, readings "wset_<log2>").
    """
    out: dict[str, dict] = {}
    a, b, c = (values[k]["GPU active cycles"] for k in ("lin_a", "lin_b", "lin_c"))
    s1, s2 = (b - a) / (16384 - 4096), (c - b) / (65536 - 16384)
    linear = s1 > 0 and abs(s2 / s1 - 1) < 0.02
    out["GPU active cycles"] = {"valid": linear, "use": "relative work only" if linear else None,
                                "evidence": {"slope_4k_16k": s1, "slope_16k_64k": s2}}
    waves = values["lin_a"].get("Waves")
    expected = oracle.workgroups(3840) * (oracle.LOCAL_SIZE // reference_wave)
    out["Waves"] = {"valid": waves == expected, "evidence": {"read": waves, "expected": expected}}
    bytes_once = 61440 * 16
    w1, w8 = values["warm_1"].get("VRAM write size") or 0, values["warm_8"].get("VRAM write size") or 0
    factor = (w8 - w1) / (7 * bytes_once)
    out["VRAM write size"] = {"valid": factor > 0, "use": f"divide by {factor:.4f}" if factor > 0 else None,
                              "evidence": {"batch_1": w1, "batch_8": w8, "unit_factor": factor}}
    read = values["warm_1"].get("VRAM read size") or 0
    out["VRAM read size"] = {"valid": read >= bytes_once,
                             "evidence": {"read": read, "input_bytes": bytes_once}}
    for name, fits, beyond, expected in _CACHE_CHECKS:
        h_in = values.get(f"wset_{fits}", {}).get(name)
        h_out = values.get(f"wset_{beyond}", {}).get(name)
        ok = h_in is not None and h_out is not None and h_in >= 90 and abs(h_out - expected) <= 15
        out[name] = {"valid": ok, "evidence": {f"{16 << fits} B": h_in, f"{16 << beyond} B": h_out,
                                               "expected_beyond": expected}}
    return out


def counter_check(session: Session, label: str, reference: str, icd: Path) -> dict:
    """Run the known-answer configurations once per run and judge every counter."""
    values = {}
    for name, count, iterations, batch in _CHECKS:
        data = run.dispatch(session, reference, f"{label}_ccheck_{name}", count, iterations,
                            mode="counters", warmup=1, repetitions=1, batch=batch, icd=icd,
                            memory="vram")
        values[name] = {x["name"]: x["value"] for x in data["counters"]}
    from . import cache_sweep  # imports explore; deferred to avoid the cycle
    for log2 in sorted({lg for _, a, b, _ in _CACHE_CHECKS for lg in (a, b)}):
        data = run.dispatch(session, reference, f"{label}_ccheck_wset_{log2}", 61440, 256,
                            mode="counters", warmup=1, repetitions=1, icd=icd, memory="vram",
                            spv=cache_sweep.wset_spv(session, log2), probe_bytes=16 << log2)
        values[f"wset_{log2}"] = {x["name"]: x["value"] for x in data["counters"]}
    return {"readings": values, "verdicts": counter_verdicts(values)}


def totals(rows: list[dict], batches: dict[str, int]) -> dict:
    """Whole-run sums: GPU time, cycles, energy, DRAM traffic, time-weighted activity and clock.

    `engine_active_cycles` is the user's "clock per second x utilization that
    second, summed": the clock times graphics activity, integrated over every
    window. `dram_bytes_est` integrates UMC activity at DRAM_PEAK_BYTES_PER_S.
    """
    gpu_ns = sum(r["gpu_ns_per_dispatch"] * batches[r["case"]] for r in rows)
    host_ns = sum(r["host_window_ns"] for r in rows)
    def weighted(key: str) -> float | None:
        pairs = [(r[key], r["host_window_ns"]) for r in rows if r.get(key) is not None]
        weight = sum(w for _, w in pairs)
        return sum(v * w for v, w in pairs) / weight if weight else None
    energy = sum(r["power_mean_w"] * r["host_window_ns"] * 1e-9 for r in rows
                 if r.get("power_mean_w") is not None)
    cycles = sum(r["cycles_est_per_dispatch"] * batches[r["case"]] for r in rows
                 if r.get("cycles_est_per_dispatch") is not None)
    engine = sum(r["effective_mhz"] * 1e6 * r["gfx_activity_mean"] / 100 * r["host_window_ns"] * 1e-9
                 for r in rows if r.get("effective_mhz") is not None and r.get("gfx_activity_mean") is not None)
    dram = sum(r["umc_activity_mean"] / 100 * DRAM_PEAK_BYTES_PER_S * r["host_window_ns"] * 1e-9
               for r in rows if r.get("umc_activity_mean") is not None)
    return {"repetitions": len(rows), "gpu_time_s": gpu_ns * 1e-9, "host_window_s": host_ns * 1e-9,
            "engine_active_cycles": engine, "dram_bytes_est": dram,
            "mean_umc_activity": weighted("umc_activity_mean"),
            "gpu_busy_fraction_of_windows": gpu_ns / host_ns if host_ns else None,
            "cycles_est": cycles, "energy_j": energy,
            "mean_clock_mhz": weighted("effective_mhz"), "mean_gfx_activity": weighted("gfx_activity_mean"),
            "mean_power_w": weighted("power_mean_w"), "max_hotspot_c": max(
                (r["hotspot_max_c"] for r in rows if r.get("hotspot_max_c") is not None), default=None)}


def _environment(spec: dict) -> dict:
    report = gpuenv.preflight()
    required = set(spec["required_gates"])
    blocking = [g for g in report.failed if g.id in required]
    if blocking:
        raise Fp32VopdError("exploratory timing needs " + ", ".join(sorted(required)) + "; failed: "
                            + "; ".join(f"{g.id} {g.name} ({g.detail})" for g in blocking))
    return report.to_dict()


def _static(session: Session, label: str, profile: str, spv: Path | None = None,
            probe_bytes: int = 0) -> dict:
    count, iterations = run.case("smoke")
    data = run.dispatch(session, profile, f"{label}_static_{profile}", count, iterations,
                        mode="compile", spv=spv, probe_bytes=probe_bytes)
    stats = data.get("statistics", {})
    isa = analyze.inspect_isa(_assembly(data))
    return {"profile": profile, "subgroup_size": data["subgroup_size"],
            "code_sha256": code_digest(_assembly(data)),
            "dual_pairs": len(isa.dual_pairs), "isa_lines": isa.total_lines,
            **{k: stats.get(k) for k in STATIC_KEYS}}


def _counters(session: Session, label: str, profile: str, case: str, c: dict, icd: Path,
              static: dict, verdicts: dict | None = None, spv: Path | None = None,
              memory: str = "host", probe_bytes: int = 0) -> dict:
    data = run.dispatch(session, profile, f"{label}_counters_{case}_{profile}", int(c["count"]),
                        int(c["iterations"]), mode="counters", warmup=1, repetitions=1, icd=icd,
                        spv=spv, memory=memory, probe_bytes=probe_bytes)
    values = {x["name"]: x["value"] for x in data["counters"]}
    same_code = (code_digest(_assembly(data)) == static["code_sha256"]
                 and data["subgroup_size"] == static["subgroup_size"])
    waves_expected = oracle.workgroups(int(c["count"])) * (oracle.LOCAL_SIZE // data["subgroup_size"])
    row = {"profile": profile, "case": case, "code_identical_to_stock": same_code,
           "waves_expected": waves_expected, "waves_exact": values.get("Waves") == waves_expected,
           "passes": data.get("counter_passes"), **{k: values.get(k) for k in COUNTER_KEYS}}
    waves = values.get("Waves") or 0
    if waves:
        row["instructions_per_wave_iteration"] = (values.get("Instructions") or 0) / (
            waves * int(c["iterations"]))
    row["usable"] = bool(same_code and row["waves_exact"])
    # Per counter: usable when the code matches and that counter passed its own
    # known-answer check (counter_check), whatever the wave counter did.
    for name, verdict in (verdicts or {}).items():
        row[f"{name} valid"] = bool(same_code and verdict["valid"])
    return row


def _timed(session: Session, label: str, slot: str, case: str, c: dict, block: int,
           spec: dict, sampler: gputelemetry.Sampler, spv: Path | None = None) -> list[dict]:
    memory = spec.get("memory", "host")
    probe_bytes = int(spec.get("probe_bytes", 0))
    profile = slot.split("#", 1)[0]
    data = run.dispatch(session, profile, f"{label}_b{block}_{case}_{slot.replace('#', '-')}",
                        int(c["count"]), int(c["iterations"]), mode="time",
                        warmup=int(spec["warmup"]), repetitions=int(spec["repetitions"]),
                        batch=int(c["batch"]), spv=spv, memory=memory, probe_bytes=probe_bytes)
    windows = data.get("reps_host_ns") or []
    if len(windows) != len(data["reps_ns"]):
        raise Fp32VopdError(f"{slot} {case} block {block}: host windows missing")
    batch = int(c["batch"])
    rows = []
    for r, (ns, (start, end)) in enumerate(zip(data["reps_ns"], windows, strict=True)):
        tel = gputelemetry.window(sampler.samples, int(start), int(end))
        per_dispatch_ns = float(ns) / batch
        mhz = tel.get("effective_mhz")
        steady = tel.get("steady_mhz")
        rows.append({"block": block, "case": case, "slot": slot, "profile": profile, "rep": r,
                     "gpu_ns_per_dispatch": per_dispatch_ns,
                     "cycles_est_per_dispatch": per_dispatch_ns * mhz * 1e-3 if mhz else None,
                     "cycles_steady_per_dispatch": per_dispatch_ns * steady * 1e-3 if steady else None,
                     "host_window_ns": int(end) - int(start), "telemetry_samples": tel["n"],
                     **{k: tel.get(k) for k in ("gfxclk_mean_mhz", "steady_mhz", "gfxclk_min_mhz",
                                                "gfxclk_max_mhz", "clock_cv", "effective_mhz",
                                                "gfx_activity_mean", "umc_activity_mean",
                                                "uclk_mean_mhz", "power_mean_w", "hotspot_max_c",
                                                "throttle_bits", "indep_throttle_bits")}})
    return rows


def _median(values: list) -> float:
    """Median of the present values; NaN (never a silent zero) when none were measured."""
    present = [v for v in values if v is not None]
    return statistics.median(present) if present else float("nan")


def _ratio_stats(rows: list[dict], case: str, slot: str, reference: str, key: str) -> dict | None:
    """Per block: median(slot) / median(reference), then the block bootstrap."""
    def med(s: str, block: int) -> float | None:
        vals = [r[key] for r in rows if r["case"] == case and r["slot"] == s
                and r["block"] == block and r[key]]
        return statistics.median(vals) if vals else None

    ratios = []
    for block in sorted({r["block"] for r in rows}):
        a, b = med(slot, block), med(reference, block)
        if a and b:
            ratios.append(a / b)
    if len(ratios) < 2:
        return None
    return analyze.paired_block_stats(ratios, (0.98, 1.02))


def summarize(rows: list[dict], static: dict[str, dict], counters: list[dict], spec: dict) -> list[dict]:
    reference = spec["reference"]
    # Instruction text does not show the wave size: wave64 and wave32 builds of
    # this loop print the same lines (x1), so identity is digest plus subgroup size.
    ref_code = (static[reference]["code_sha256"], static[reference]["subgroup_size"])
    out = []
    for case in spec["cases"]:
        twin = _ratio_stats(rows, case, reference + "#twin", reference, "gpu_ns_per_dispatch")
        for slot in [*spec["profiles"], reference + "#twin"]:
            profile = slot.split("#", 1)[0]
            ns = _ratio_stats(rows, case, slot, reference, "gpu_ns_per_dispatch")
            cyc = _ratio_stats(rows, case, slot, reference, "cycles_steady_per_dispatch")
            mine = [r for r in rows if r["case"] == case and r["slot"] == slot]
            identical = (static[profile]["code_sha256"], static[profile]["subgroup_size"]) == ref_code
            if slot == reference:
                reading = "reference"
            elif slot.endswith("#twin"):
                reading = "A/A noise floor"
            elif identical:
                reading = "null control (code identical to reference)"
            elif ns and twin and (ns["ci_95_upper"] < min(1.0, twin["ci_95_lower"])
                                  or ns["ci_95_lower"] > max(1.0, twin["ci_95_upper"])):
                reading = "faster than reference" if ns["median_ratio"] < 1 else "slower than reference"
            else:
                reading = "not separated from noise"
            counter = next((c for c in counters if c["profile"] == profile and c["case"] == case), {})
            out.append({
                "case": case, "slot": slot, "subgroup_size": static[profile]["subgroup_size"],
                "code_identical_to_reference": identical,
                "VOPD": static[profile]["VOPD"], "VGPRs": static[profile]["VGPRs"],
                "occupancy_subgroups_per_simd": static[profile]["Subgroups per SIMD"],
                "aco_latency": static[profile]["Latency"],
                "median_us_per_dispatch": _median([r["gpu_ns_per_dispatch"] for r in mine]) / 1e3,
                "median_clock_mhz": _median([r["effective_mhz"] for r in mine]),
                "median_steady_mhz": _median([r["steady_mhz"] for r in mine]),
                "median_power_w": _median([r["power_mean_w"] for r in mine]),
                "median_gfx_activity": _median([r["gfx_activity_mean"] for r in mine]),
                "ratio_time": ns["median_ratio"] if ns else None,
                "ratio_time_ci": [ns["ci_95_lower"], ns["ci_95_upper"]] if ns else None,
                "ratio_cycles": cyc["median_ratio"] if cyc else None,
                "ratio_cycles_ci": [cyc["ci_95_lower"], cyc["ci_95_upper"]] if cyc else None,
                "reading": reading,
                **{f"counter {k}": counter.get(k) for k in COUNTER_KEYS
                   if counter.get(f"{k} valid")},
                "instructions_per_wave_iteration": counter.get("instructions_per_wave_iteration")
                if counter.get("usable") else None,
            })
    return out


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def explore(session: Session, label: str, profiles: list[str] | None = None,
            cases: list[str] | None = None, blocks: int | None = None, unroll: int = 1,
            memory: str = "host", mix: int | None = None, wset_log2: int | None = None) -> dict:
    spec = definition()
    if profiles:
        unknown = set(profiles) - set(spec["profiles"])
        if unknown or spec["reference"] not in profiles:
            raise Fp32VopdError(f"profiles must come from explore.json and include the reference; "
                                f"unknown: {sorted(unknown)}")
        spec["profiles"] = profiles
    if cases:
        spec["cases"] = {k: spec["cases"][k] for k in cases}
    spec["blocks"] = int(blocks or spec["blocks"])
    spec["unroll"] = int(unroll)
    spec["mix"] = mix
    spec["wset_log2"] = wset_log2
    spec["probe_bytes"] = 16 << wset_log2 if wset_log2 is not None else 0
    spec["probe_loads_per_iteration"] = MIX_PROBE_LOADS.get(mix, 0)
    if spec["probe_bytes"] and memory != "vram":
        raise Fp32VopdError("a probe working set is measured in VRAM: pass --memory vram")
    if mix is not None and spec["unroll"] != 1:
        raise Fp32VopdError("--mix has its own 32-step body; it cannot be combined with --unroll")
    divisor = MIX_STEPS.get(mix, 32) if mix is not None else spec["unroll"]
    # host = system RAM over PCIe, the qualified placement; vram = device-local.
    # A probe on 2026-10-25 showed host placement adds up to ~40% at w1920.
    spec["memory"] = memory
    for name, c in spec["cases"].items():
        if int(c["iterations"]) % divisor:
            raise Fp32VopdError(f"case {name}: {divisor} steps per iteration do not divide {c['iterations']}")
    out_dir = run.artifacts_root() / "explore" / label
    if out_dir.exists():
        raise Fp32VopdError(f"refusing to reuse {out_dir}")
    environment = _environment(spec)
    out_dir.mkdir(parents=True)
    icd = perf_icd()
    static: dict[str, dict] = {}
    counters: list[dict] = []
    rows: list[dict] = []
    check: dict = {}
    spv = mix_spv(session, mix, wset_log2) if mix is not None else unroll_spv(session, spec["unroll"])
    probe = spec["probe_bytes"]
    with run.exploratory_timing(), gputelemetry.Sampler(
            out_dir / "telemetry.csv", interval_s=float(spec["telemetry_interval_s"])) as sampler:
        for profile in spec["profiles"]:
            static[profile] = _static(session, label, profile, spv, probe)
        if spv is not None or memory != "host":
            # explore.json's batches were sized on kernel.comp in host memory.
            for case, c in spec["cases"].items():
                c["batch_explore_json"] = int(c["batch"])
                c["batch"] = _size_batch(session, label, spec["reference"], case, c, spv, memory, probe)
        counter_error = None
        if icd:
            try:
                check = counter_check(session, label, spec["reference"], icd)
            except Fp32VopdError as exc:
                counter_error = f"counter_check: {exc}"
            # The counter build is experimental on GFX11: the first failure is
            # recorded and ends the counter passes; it never ends the timing run.
            for case, c in spec["cases"].items():
                for profile in spec["profiles"]:
                    if counter_error:
                        break
                    try:
                        counters.append(_counters(session, label, profile, case, c, icd,
                                                  static[profile], check.get("verdicts"), spv, memory,
                                                  probe))
                    except Fp32VopdError as exc:
                        counter_error = f"{profile} {case}: {exc}"
        for case, c in spec["cases"].items():
            for block in range(spec["blocks"]):
                for slot in slots(spec, block):
                    rows.extend(_timed(session, label, slot, case, c, block, spec, sampler, spv))
    summary = summarize(rows, static, counters, spec)
    _write_csv(out_dir / "reps.csv", rows)
    _write_csv(out_dir / "static.csv", list(static.values()))
    _write_csv(out_dir / "counters.csv", counters)
    _write_csv(out_dir / "summary.csv", summary)
    result = {"kind": "fp32_vopd_explore", "label": label, "claim_level": spec["claim_level"],
              "definition_sha256": provenance.sha256_file(HERE / "explore.json"),
              "definition": spec, "environment": environment,
              "counter_build": str(icd) if icd else None, "counter_error": counter_error,
              "counter_check": check, "unroll": spec["unroll"], "memory": memory,
              "mix": MIXES.get(mix) if mix is not None else None,
              "shader": str(spv) if spv else "kernel.spv",
              "totals": totals(rows, {k: int(c["batch"]) for k, c in spec["cases"].items()}),
              "telemetry": {"samples": len(sampler.samples), "errors": sampler.errors[:20]},
              "source_identity": run.source_identity(), "static": static,
              "counters": counters, "summary": summary, "out_dir": str(out_dir)}
    util.write_json(out_dir / "explore.json", result)
    for f in sorted(out_dir.iterdir()):
        session.record_artifact(f, kind="fp32_vopd_explore", producer="microbench.fp32_vopd.explore")
    return result


def format_summary(result: dict) -> str:
    """One line per case and slot: what changed in the code, and what the clock said."""
    head = (f"{'case':6} {'slot':28} {'wave':>4} {'vopd':>4} {'occ':>3} {'same':>4} "
            f"{'us/disp':>8} {'MHz':>5} {'W':>4} {'act%':>4} {'t ratio [95%]':>22} {'cyc ratio':>9}  reading")
    lines = [result["claim_level"], head]
    for s in result["summary"]:
        ci = s["ratio_time_ci"]
        ratio = f"{s['ratio_time']:.4f} [{ci[0]:.4f},{ci[1]:.4f}]" if ci else "-"
        cyc = f"{s['ratio_cycles']:.4f}" if s["ratio_cycles"] else "-"
        lines.append(f"{s['case']:6} {s['slot']:28} {s['subgroup_size']:>4} {s['VOPD'] or 0:>4} "
                     f"{s['occupancy_subgroups_per_simd'] or 0:>3} "
                     f"{'yes' if s['code_identical_to_reference'] else 'no':>4} "
                     f"{s['median_us_per_dispatch']:>8.1f} {s['median_steady_mhz']:>5.0f} {s['median_power_w']:>4.0f} "
                     f"{s['median_gfx_activity']:>4.0f} {ratio:>22} {cyc:>9}  {s['reading']}")
    t = result.get("totals") or {}
    if t:
        lines.append(f"whole run: {t['repetitions']} repetitions, GPU {t['gpu_time_s']:.1f} s of "
                     f"{t['host_window_s']:.1f} s windows, {t['cycles_est'] / 1e9:.1f} G cycles, "
                     f"{t['energy_j']:.0f} J, mean {t['mean_clock_mhz'] or 0:.0f} MHz, "
                     f"{t['mean_gfx_activity'] or 0:.0f}% gfx activity, {t['mean_power_w'] or 0:.0f} W, "
                     f"{t['engine_active_cycles'] / 1e9:.1f} G engine-active cycles, "
                     f"UMC {t['mean_umc_activity'] or 0:.1f}% = ~{t['dram_bytes_est'] / 1e9:.2f} GB from DRAM")
    for name, v in ((result.get("counter_check") or {}).get("verdicts") or {}).items():
        lines.append(f"counter {name}: {'valid' if v['valid'] else 'FAILS its known-answer check'}"
                     f"{' (' + v['use'] + ')' if v.get('use') else ''}")
    lines.append(f"artifacts: {result['out_dir']}")
    return "\n".join(lines)
