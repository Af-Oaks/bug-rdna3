"""Quiet-run battery for this owner's ladders (.rules/GPU_CLOCKS.md, battery.json).

Four entry points, all owner-local:

- `plan` (no root, outside a quiet run): build, compile, signature/work-loop gates,
  negative controls, exact validation, batch sizing and one *rehearsal* of every unit's
  step, timed with the exploratory entry point. Freezes batches, repetitions and the
  reported code digest per combination in `plan.json`. Rehearsal times are not data;
  they prove the step fits the quiet-run budget before any root run is proposed.
- `step` (only inside `scripts/gpu_quiet_run.py`): one block of one unit: every
  (value, compiler slot) timed with the frozen batch; step 1 runs them in reverse
  order. Outputs are checked exactly by the runner on every readback; the reported
  code digest must equal the plan's. A step that would overrun its budget fails.
- `load` (only inside a quiet run): a saturating load for `--calibrate`.
- `report`: joins steps with the quiet run's own `result.json`; uses only
  `valid: true` runs, lists the others, and gives n/median/mean/SD/CV/MAD/min/max and
  run-resampled paired ratios with the within-run A/A noise floor.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import statistics
import time
from collections import Counter
from pathlib import Path

from core import gpuenv, gputelemetry, paths, provenance, util
from core.session import Session

from . import analyze, clock_stamps, explore, run

HERE = Path(__file__).resolve().parent
BATTERY = HERE / "battery.json"
QUIET_ENV = ("TCC_QUIET_RUN", "TCC_QUIET_RUN_DIR", "TCC_QUIET_STEP", "TCC_CLOCK_PROFILE",
             "TCC_QUIET_DEADLINE_S", "TCC_CLOCK_TARGET_MHZ")
LOAD_LADDER = ("MB-013b", "full", "stock-wave32")
REFERENCE_PROFILE = "max"     # scripts/gpu_quiet_run.py CALIBRATION_PROFILE
REFERENCE_SIGNAL = "in-window"   # scripts/gpu_quiet_run.py CLOCK_SIGNAL


def reference() -> dict:
    """The quiet-run clock reference (data/gpu_quiet/reference.json), measured under `max`."""
    path = paths.data_dir() / "gpu_quiet" / "reference.json"
    if not path.is_file():
        raise run.MechanismsError(f"no {path}: calibrate first (gpu_quiet_run.py --calibrate)")
    ref = json.loads(path.read_text(encoding="utf-8"))
    if ref.get("profile") != REFERENCE_PROFILE or ref.get("signal") != REFERENCE_SIGNAL:
        raise run.MechanismsError(f"{path} was measured under {ref.get('profile') or ref.get('level')!r} "
                                  f"from {ref.get('signal') or 'hwmon'!r}, not {REFERENCE_PROFILE!r} from "
                                  f"{REFERENCE_SIGNAL!r}: recalibrate")
    return ref


def reference_ok() -> bool:
    try:
        reference()
    except run.MechanismsError:
        return False
    return True


# Step-time model, refitted on quiet_core01_max (`max`; plan rehearsals of 22 units, steps of
# 5 packs). Overhead per step = STEP_FIXED_S + per combination COMBO_FIXED_S (runner process,
# Vulkan device, pipeline, recorded provenance: 0.34 s/combination in the first rehearsals, while
# the session was small) + per repetition HOST_S_PER_ELEMENT x count (poison, bulk readback,
# exact check). The runner's bulk readback replaced element-wise reads of uncached memory
# (56 ms per readback for `host`, 700 ms for `vram` at 61,440 elements); 4e-7 s/element is an
# upper bound until a plan measures it. Estimates only: a plan replaces them with its rehearsal,
# and the orchestrator then learns actual/estimate from passing runs.
STEP_FIXED_S = 1.5
COMBO_FIXED_S = 0.35
HOST_S_PER_ELEMENT = 4e-7
RUN_OVERHEAD_S = 8.0


def estimate_step_s(bat: dict, combos: int, count: int) -> float:
    one_rep = combos * float(bat["target_rep_ns"]) / 1e9
    reps = max(int(bat["repetitions"]), math.ceil(float(bat["min_load_s"]) / one_rep) - int(bat["warmup"]))
    total_reps = reps + int(bat["warmup"])
    return STEP_FIXED_S + combos * (COMBO_FIXED_S + total_reps * count * HOST_S_PER_ELEMENT) + one_rep * total_reps


def estimate_run_s(bat: dict, step_s: float) -> float:
    return len(bat["rotation"]) * step_s + RUN_OVERHEAD_S


def size_for_reference(rows: list[dict], bat: dict, ref_sclk: float) -> dict:
    """Batches and repetitions at the reference clock from rehearsal rows timed at `auto`.

    The rehearsal runs outside a quiet run, at boost clocks (~2.6 GHz here vs 2213 MHz `max`);
    quiet_battery01 sized at boost and its steps took 1.7x the plan. Each combination's
    per-dispatch time is scaled by (rehearsal steady sclk / reference sclk): exact for
    sclk-bound work, an overestimate for memory-bound work (its batch is then smaller and the
    repetitions are raised to keep min_load_s)."""
    per, scale, batch = {}, {}, {}
    keys = sorted({f"{r['value']}|{r['slot']}" for r in rows})
    for key in keys:
        mine = [r for r in rows if f"{r['value']}|{r['slot']}" == key]
        ns = statistics.median(r["gpu_ns_per_dispatch"] for r in mine)
        clocks = [r["steady_mhz"] for r in mine if r.get("steady_mhz")]
        scale[key] = (statistics.median(clocks) / ref_sclk) if clocks else 1.0
        per[key] = ns * scale[key]
        batch[key] = max(1, min(4096, round(float(bat["target_rep_ns"]) / per[key])))
    one_rep_s = sum(batch[k] * per[k] for k in keys) / 1e9
    reps = max(int(bat["repetitions"]), math.ceil(float(bat["min_load_s"]) / one_rep_s) - int(bat["warmup"]))
    return {"per_dispatch_ns": per, "batch": batch, "clock_scale": scale, "repetitions": reps,
            "est_load_s": one_rep_s * reps, "est_timed_s": one_rep_s * (reps + int(bat["warmup"]))}


def battery() -> dict:
    bat = json.loads(BATTERY.read_text(encoding="utf-8"))
    if int(bat["runs_per_unit"]) < 10:
        raise run.MechanismsError("GPU_CLOCKS requires >= 10 runs per unit")
    if len(bat["rotation"]) < 2:
        raise run.MechanismsError("the rotation needs >= 2 steps for the within-run A/A")
    if not 0 < float(bat["step_budget_s"]) * len(bat["rotation"]) + 3 * len(bat["rotation"]) <= 84:
        raise run.MechanismsError("rotation does not fit 84 s (30% margin under 120 s)")
    return bat


def _eligible(mb: str, lad: dict, bat: dict) -> bool:
    if lad.get("execution_blocked_values"):
        return False
    return not (lad.get("timing_blocked") and mb not in bat["timing_block_overrides"])


def units(spec: dict, bat: dict) -> list[dict]:
    """The battery's units: its explicit `units` selection (values/slots subsets, with reasons),
    or, without one, every eligible (ladder, case)."""
    if bat.get("units"):
        out = []
        for sel in bat["units"]:
            mb, _, case = sel["unit"].rpartition(".")
            lad = spec["ladders"].get(mb)
            twin = case.endswith(TWIN_SUFFIX)
            case = case[:-len(TWIN_SUFFIX)] if twin else case
            if lad is None or case not in lad["cases"] or (twin and not explore.twin_capable(lad)):
                raise run.MechanismsError(f"battery unit {sel['unit']}: no such ladder/case")
            if not _eligible(mb, lad, bat):
                raise run.MechanismsError(f"battery unit {sel['unit']}: ladder is blocked from timing")
            values = [int(v) for v in sel.get("values", lad["values"])]
            slots = list(sel.get("slots", lad["profiles"]))
            if not set(values) <= {int(v) for v in lad["values"]} or not set(slots) <= set(lad["profiles"]):
                raise run.MechanismsError(f"battery unit {sel['unit']}: values/slots outside the ladder")
            if lad["reference"] not in slots:
                raise run.MechanismsError(f"battery unit {sel['unit']}: reference slot {lad['reference']} missing")
            out.append({"id": sel["unit"], "ladder": mb, "case": case, "values": values, "slots": slots,
                        "family": sel.get("family"), "why": sel.get("why"), **({"twin": True} if twin else {})})
        if len({u["id"] for u in out}) != len(out):
            raise run.MechanismsError("battery units repeat")
        return out
    out = []
    for mb, lad in spec["ladders"].items():
        if lad.get("execution_blocked_values"):
            continue
        if lad.get("timing_blocked") and mb not in bat["timing_block_overrides"]:
            continue
        for case in lad["cases"]:
            out.append({"id": f"{mb}.{case}", "ladder": mb, "case": case})
            if explore.twin_capable(lad) and int(spec["cases"][case]["count"]) <= TWIN_MAX_COUNT:
                # Clocked-twin unit (2026-11-05): plain, #clk1 and #clk2 slots per profile at a
                # wrap-safe iteration count, for the twin qualification and counted cycles. Only
                # low-occupancy geometries: at a full GPU the twin does not qualify (twin_pilot02:
                # realtime-message latency stretches short waves' spans; epilogue +1.5-3.4%).
                out.append({"id": f"{mb}.{case}{TWIN_SUFFIX}", "ladder": mb, "case": case, "twin": True})
    return out


TWIN_SUFFIX = "_twin"
TWIN_MAX_COUNT = 3840      # 60 workgroups: about one wave64 per SIMD pair (case `low`)
# 20-bit SHADER_CYCLES: a twin dispatch is cut to <= 2^18 cycles at the wrap-guard clock, so no
# wave in it can reach the 2^19-cycle guard (a dispatch bounds each of its waves).
TWIN_MAX_DISPATCH_CYCLES = 1 << 18
TWIN_GUARD_HZ = 2.6e9


def twin_ladder(lad: dict, unit: dict) -> dict:
    """The ladder as a twin unit runs it: full subgroups and a SPIR-V >= 1.3 env for every arm."""
    if not unit.get("twin"):
        return lad
    return {**lad, "full_subgroups": True, "target_env": explore.twin_env(lad)}


def _clocks(unit: dict) -> list[int]:
    return sorted({explore.slot_clock(s) for s in unit["slots"]}) if unit.get("twin") else [0]


def twin_case(case: dict, unit: dict) -> dict:
    return ({**case, "iterations": int(unit["iterations"])}
            if unit.get("twin") or unit.get("same_dispatch_clock") else case)


def root(label: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label or ""):
        raise run.MechanismsError("a simple battery label is required")
    return run.artifacts_root() / "quiet" / label


def _slot_label(slot: str) -> str:
    return slot.replace("#", "-").replace("@", "-w")


def _identity() -> dict:
    return {"battery_sha256": provenance.sha256_file(BATTERY),
            "ladders_sha256": provenance.sha256_file(HERE / "ladders.json"),
            "quiet_sha256": provenance.sha256_file(Path(__file__)),
            "realtime_calibration_sha256": provenance.sha256_file(HERE / "realtime_calibration.py"),
            "clock_twin_sha256": provenance.sha256_file(HERE / "clock_twin.py"),
            "clock_stamps_sha256": provenance.sha256_file(HERE / "clock_stamps.py"),
            "clock_packing_audit_sha256": provenance.sha256_file(HERE / "clock_packing_audit.py"),
            "clock_path_audit_sha256": provenance.sha256_file(HERE / "clock_path_audit.py"),
            "sources": run.source_identity(), "orchestration": run.orchestration_identity()}


def _kwargs(lad: dict, value: int, slot: str = "") -> dict:
    memory, probe = explore._probe(lad)
    return {"memory": memory, "probe_bytes": probe, "heap": explore._heap(lad, value),
            "probe_pattern": lad.get("probe_pattern", "zero"), "output_oracle": explore._output_oracle(lad, value),
            "full_subgroups": lad.get("full_subgroups", False),
            "clock": explore.clock_stamps(lad, value) or explore.slot_clock(slot) != 0}


def _digest(data: dict) -> str:
    asm = analyze.final_assembly(data, lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))
    return explore.code_digest(asm)


def quiet_env() -> dict:
    env = {k: os.environ.get(k) for k in QUIET_ENV}
    if not env["TCC_QUIET_RUN"] or not env["TCC_QUIET_DEADLINE_S"]:
        raise run.MechanismsError("this mode runs only as a step of scripts/gpu_quiet_run.py (TCC_QUIET_RUN unset)")
    return env


def _combos(unit: dict, reverse: bool) -> list[tuple[int, str]]:
    combos = [(int(v), s) for v in unit["values"] for s in unit["slots"]]
    return combos[::-1] if reverse else combos


def _measure(session: Session, prefix: str, lad: dict, case: dict, unit: dict, spvs: dict, block: int,
             budget_s: float, sampler: gputelemetry.Sampler) -> list[dict]:
    """Time every combination once with the frozen batch; fail rather than truncate.

    Rows carry their host windows; `_attach_telemetry` joins them with the telemetry after
    the buffered sampler has stopped, so nothing reads or parses telemetry while timing."""
    start = time.monotonic()
    rows: list[dict] = []
    for value, slot in _combos(unit, reverse=block % 2 == 1):
        key = f"{value}|{slot}"
        pre = int(unit.get("preroll", {}).get(key, 0))
        expected = (unit["batch"][key] * (unit["warmup"] + unit["repetitions"]) + pre * unit["repetitions"]) \
            * unit["per_dispatch_ns"][key] / 1e9
        if time.monotonic() - start + expected > budget_s:
            raise run.MechanismsError(f"{unit['id']} block {block}: {key} would overrun the {budget_s:.0f} s step budget")
        base, rss = explore.split_slot(slot)
        data = run.dispatch(session, base, f"{prefix}_v{value}_{_slot_label(slot)}",
                            spvs[(value, explore.slot_clock(slot))],
                            int(case["count"]), int(case["iterations"]), mode="time", warmup=unit["warmup"],
                            repetitions=unit["repetitions"], batch=unit["batch"][key], required_subgroup=rss,
                            preroll=pre, **_kwargs(lad, value, slot))
        code = _digest(data)
        if code != unit["code_sha256"][key]:
            raise run.MechanismsError(f"{unit['id']} {key}: reported code {code[:12]} differs from plan "
                                      f"{unit['code_sha256'][key][:12]}")
        windows = data.get("reps_host_ns") or []
        if len(windows) != len(data["reps_ns"]):
            raise run.MechanismsError(f"{unit['id']} {key}: host windows missing")
        pre_ns = data.get("preroll_ns") or [None] * len(windows)
        if pre and len(pre_ns) != len(windows):
            raise run.MechanismsError(f"{unit['id']} {key}: pre-roll times missing")
        for r, (ns, (t0, t1)) in enumerate(zip(data["reps_ns"], windows, strict=True)):
            extra = {"preroll": pre, "preroll_ns_per_dispatch": float(pre_ns[r]) / pre} if pre else {}
            rows.append({"block": block, "value": value, "slot": slot, "rep": r, "batch": unit["batch"][key], **extra,
                         "gpu_ns_per_dispatch": float(ns) / unit["batch"][key],
                         "subgroup_size": data["subgroup_size"], "code_sha256": code,
                         "run_directory": data["run_directory"], "_window": (int(t0), int(t1))})
    return rows


TELEMETRY_KEYS = ("steady_mhz", "busy_mhz", "busy_samples", "effective_mhz", "clock_cv", "gfx_activity_mean", "umc_activity_mean",
                  "power_mean_w", "hotspot_max_c")


CLOCK_EVIDENCE_SOURCE = "gpu_metrics current_gfxclk/current_uclk inside timed windows"


def clock_evidence(windows: list[tuple[int, int]], samples: list) -> dict:
    """Clocks read while the GPU executed timed work, for gpu_quiet_run's verification.

    Under `manual` the GPU drops its clock (deep sleep / gfxoff) in the host gaps between
    repetitions and combinations; quiet_battery02's MB-039.full read 2000-2164 MHz from
    100 ms hwmon averages while every in-window sample read ~2267 MHz and per-dispatch time
    stayed within 0.4%. Only samples inside a timed window describe the measured work."""
    ordered = sorted(windows)
    inside = []
    for smp in samples:
        for t0, t1 in ordered:
            if t0 <= smp.host_ns <= t1:
                inside.append(smp)
                break
    return {"source": CLOCK_EVIDENCE_SOURCE, "windows": len(ordered),
            "sclk_mhz": [int(x.gfxclk_mhz) for x in inside], "mclk_mhz": [int(x.uclk_mhz) for x in inside]}


def _write_evidence(env: dict, block: int, evidence: dict) -> None:
    if env.get("TCC_QUIET_RUN_DIR"):
        util.write_json(Path(env["TCC_QUIET_RUN_DIR"]) / f"step{block:02d}.clock.json", evidence)


def _attach_telemetry(rows: list[dict], samples: list) -> list[dict]:
    for row in rows:
        tel = gputelemetry.window(samples, *row.pop("_window"))
        row["telemetry_samples"] = tel["n"]
        row.update({k: tel.get(k) for k in TELEMETRY_KEYS})
    return rows


def _spvs(session: Session, lad: dict, values: list[int], clocks: list[int] = (0,)) -> dict[tuple[int, int], Path]:
    """SPIR-V per (value, CLOCK): CLOCK 0 is the ladder's own build; 1/2 are its twins."""
    return {(v, c): run.variant_spv(session, lad["kernel"], {**explore._defines(lad, v), **({"CLOCK": c} if c else {})},
                                    lad.get("target_env"))
            for v in values for c in clocks}


FLUSH_COUNT = 65536                     # oracle COUNT_MAX: 1,024 workgroups of 64


def flush_caches(session: Session, bat: dict, tag: str) -> dict | None:
    """Untimed cache flush before a quiet step's measurements (battery `flush_bytes`, user
    decision 2026-11-06): one validated dispatch of kernel_flush.comp that streams 2 x
    `flush_bytes` through L2 and the Infinity Cache from a zero-filled device-local buffer, so a
    unit does not start on what the previous unit or run left there. None when disabled."""
    nbytes = int(bat.get("flush_bytes", 0))
    if nbytes <= 0:
        return None
    if nbytes & (nbytes - 1) or nbytes < FLUSH_COUNT * 16:
        raise run.MechanismsError("flush_bytes must be a power of two >= 1 MiB")
    elems = nbytes // 16
    spv = run.variant_spv(session, "kernel_flush.comp", {"FLUSH_LOG2": elems.bit_length() - 1}, None)
    iterations = 2 * elems // FLUSH_COUNT
    t = time.monotonic()
    run.dispatch(session, "stock", f"{tag}_flush", spv, FLUSH_COUNT, iterations, mode="validate",
                 probe_bytes=nbytes)
    return {"bytes_read": FLUSH_COUNT * iterations * 16, "elapsed_s": round(time.monotonic() - t, 3)}


def preroll_counts(per_dispatch_ns: dict, bat: dict) -> dict:
    """Untimed dispatches before each timed batch (battery `preroll_ns`, 2026-11-03): enough to
    cover that much GPU time after the host gap's deep sleep, at least one; 0 when unset."""
    target = float(bat.get("preroll_ns", 0))
    if target <= 0:
        return dict.fromkeys(per_dispatch_ns, 0)
    return {key: max(1, min(4096, math.ceil(target / ns))) for key, ns in per_dispatch_ns.items()}


def _extended_twin_gate(session: Session, tag: str, lad: dict, static: list[dict], slots: list[str]) -> dict:
    """Refuse an extended twin without per-slot ISA and actual extra-FMA fault evidence."""
    from . import clock_twin, fp32_chain_fault

    tw = lad['clock_twin']
    by_key = {(st['value'], st['profile']): st for st in static}
    fault_spv = run.variant_spv(session, lad['kernel'], {**lad['fixed'], 'FAULT': 1, 'CLOCK': tw['measured']},
                                lad.get('target_env'))
    result = {}
    for slot in slots:
        base, subgroup = explore.split_slot(slot)
        candidate = clock_twin.audit_extended_candidate(
            clock_twin._assembly(by_key[(tw['unclocked'], slot)]['assembly_file']),
            clock_twin._assembly(by_key[(tw['measured'], slot)]['assembly_file']),
            lad['work_loop_gate'], int(lad['fixed']['SERIAL']), subgroup)
        if not candidate['static_checks_passed']:
            raise run.MechanismsError(f'extended twin static audit failed for {slot}: {candidate.get("reason")}')
        fault_label = f'{tag}_fault_{_slot_label(slot)}'
        try:
            run.dispatch(session, base, fault_label, fault_spv, 64, fp32_chain_fault.ITERATIONS,
                         mode='validate', warmup=1, repetitions=1, batch=1, clock=2,
                         full_subgroups=True, required_subgroup=subgroup)
        except run.MechanismsError:
            pass  # A recorded, exact output mismatch is required below.
        else:
            raise run.MechanismsError(f'extended twin extra-FMA fault escaped for {slot}')
        try:
            fault = fp32_chain_fault.verify_fault(run.run_directory(fault_label), base, subgroup)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise run.MechanismsError(f'extended twin fault evidence missing or invalid for {slot}: {exc}') from exc
        result[slot] = {'static_audit': candidate, 'fault': fault}
    return result


def _plan_unit(session: Session, label: str, spec: dict, bat: dict, unit: dict) -> dict:
    lad = spec["ladders"][unit["ladder"]]
    case = spec["cases"][unit["case"]]
    tag = f"q{label}_{unit['id']}"
    if lad.get("clock_twin", {}).get("same_dispatch_empty"):
        unit = {**unit, "same_dispatch_clock": True}
    needs_calibration = bool(unit.get("twin") or lad.get("clock_twin"))
    calibration = None
    if needs_calibration:
        if set(bat["rotation"]) != {"max"}:
            raise run.MechanismsError("REALTIME calibration is currently scoped to the max profile")
        from . import realtime_calibration

        calibration = realtime_calibration.prepare(session, tag)
    values = [int(v) for v in unit.get("values", lad["values"])]
    slots = list(unit.get("slots", lad["profiles"]))
    reference_slot = lad["reference"]
    if unit.get("twin"):
        # Each profile's wave size from a plain compile, then plain / #clk1 / #clk2 slots at it.
        plain = _spvs(session, lad, values[:1])[(values[0], 0)]
        sized = {p: p if "@" in p else f"{p}@{explore._static(session, tag + '_ws', lad, values[0], p, plain)['subgroup_size']}"
                 for p in slots}
        reference_slot = sized.get(reference_slot, reference_slot)
        slots = [sized[p] + suffix for p in slots for suffix in ("", "#clk1", "#clk2")]
        lad = twin_ladder(lad, unit)
    spvs = _spvs(session, lad, values, _clocks({**unit, "slots": slots}))
    static = [explore._static(session, tag, lad, v, s, spvs[(v, explore.slot_clock(s))]) for v in values for s in slots]
    floor = int(lad.get("min_signature", 1))
    lost = [(s["value"], s["profile"]) for s in static if s["signature"] < floor]
    if lost:
        raise run.MechanismsError(f"signature below {floor} in {lost}")
    if "work_loop_gate" in lad:
        failed = [(s["value"], s["profile"]) for s in static if not (s.get("work_loop") or {}).get("passed")]
        if failed:
            raise run.MechanismsError(f"work-loop gate failed in {failed}")
    bracket = {}
    if unit.get("twin"):
        from . import clock_twin  # local import: clock_twin imports this module
        by_key = {f"{st['value']}|{st['profile']}": st for st in static}
        for v in values:
            for s in [x for x in slots if not explore.slot_clock(x)]:
                gate = explore.work_loop_gate_for_value("static", lad, v) if "work_loop_gate" in lad else None
                audit = clock_twin.bracket_audit_generic(clock_twin._assembly(by_key[f"{v}|{s}"]["assembly_file"]),
                                                         clock_twin._assembly(by_key[f"{v}|{s}#clk1"]["assembly_file"]), gate)
                bracket[f"{v}|{s}"] = {k: x for k, x in audit.items() if k != "loop_comparison"}
                if not audit["passed"]:
                    raise run.MechanismsError(f"twin bracket audit failed for v{v} {s}: {audit.get('reason') or audit}")
    if unit.get("same_dispatch_clock"):
        bracket = _extended_twin_gate(session, tag, lad, static, slots)
    for v in values:
        for s in slots:
            explore._validate(session, f"{tag}_{unit['case']}", lad, v, s, spvs[(v, explore.slot_clock(s))], case)
    if unit.get("twin") or unit.get("same_dispatch_clock"):
        # Wrap-safe geometry: size at the case's iterations, then cut them so the longest
        # dispatch stays <= TWIN_MAX_DISPATCH_CYCLES at the guard clock (a multiple of the step).
        longest = 0.0
        with run.exploratory_timing():
            for v in values:
                for s in slots:
                    base, rss = explore.split_slot(s)
                    data = run.dispatch(session, base, f"{tag}_twinsize_v{v}_{_slot_label(s)}",
                                        spvs[(v, explore.slot_clock(s))], int(case["count"]), int(case["iterations"]),
                                        mode="time", warmup=1, repetitions=2, batch=1, required_subgroup=rss,
                                        **_kwargs(lad, v, s))
                    longest = max(longest, statistics.median(data["reps_ns"]))
        step = max(1, int(lad.get("step", 1)))
        cycles = longest * 1e-9 * TWIN_GUARD_HZ
        iterations = int(case["iterations"])
        if cycles > TWIN_MAX_DISPATCH_CYCLES:
            iterations = max(step, int(iterations * TWIN_MAX_DISPATCH_CYCLES / cycles) // step * step)
        unit = {**unit, "iterations": iterations}
        case = twin_case(case, unit)
    per, batch = {}, {}
    with run.exploratory_timing():
        for v in values:
            for s in slots:
                base, rss = explore.split_slot(s)
                data = run.dispatch(session, base, f"{tag}_size_v{v}_{_slot_label(s)}",
                                    spvs[(v, explore.slot_clock(s))], int(case["count"]),
                                    int(case["iterations"]), mode="time", warmup=1, repetitions=2, batch=1,
                                    required_subgroup=rss, **_kwargs(lad, v, s))
                ns = statistics.median(data["reps_ns"])
                if ns > float(bat["max_dispatch_ns"]):
                    raise run.MechanismsError(f"v{v} {s}: one dispatch takes {ns / 1e6:.0f} ms")
                per[f"{v}|{s}"] = ns
                batch[f"{v}|{s}"] = max(1, min(4096, round(float(bat["target_rep_ns"]) / ns)))
    one_rep_s = sum(batch[k] * per[k] for k in per) / 1e9
    # Twin units: battery `twin_warmup` untimed repetitions (phase1_tput01: 14 of 19 waves above the
    # 2% clock band were in the first timed repetition, while the clock decays after the host gap).
    warmup = (int(bat.get("twin_warmup", bat["warmup"]))
              if unit.get("twin") or unit.get("same_dispatch_clock") else int(bat["warmup"]))
    reps = max(int(bat["repetitions"]), math.ceil(float(bat["min_load_s"]) / one_rep_s) - warmup)
    if reps > int(bat["max_repetitions"]):
        raise run.MechanismsError(f"needs {reps} repetitions for {bat['min_load_s']} s of load")
    planned = {**unit, "status": "ok", "values": values, "slots": slots, "reference": reference_slot,
               **({"bracket": bracket} if unit.get("twin") or unit.get("same_dispatch_clock") else {}),
               **({"realtime_calibration": calibration} if calibration else {}),
               "warmup": warmup, "repetitions": reps, "batch": batch, "per_dispatch_ns": per,
               "code_sha256": {f"{s['value']}|{s['profile']}": s["code_sha256"] for s in static},
               "subgroup_size": {f"{s['value']}|{s['profile']}": s["subgroup_size"] for s in static},
               "est_load_s": one_rep_s * reps, "preroll": preroll_counts(per, bat)}
    rehearsal = root(label) / "rehearsal" / unit["id"]
    rehearsal.mkdir(parents=True)
    t0 = time.monotonic()
    with run.exploratory_timing(), gputelemetry.Sampler(rehearsal / "telemetry.csv",
                                                        interval_s=float(bat["telemetry_interval_s"]),
                                                        buffered=True,
                                                        on_change=bool(bat.get("telemetry_on_change", False))) as sampler:
        if calibration:
            realtime_calibration.rehearse(session, f"{tag}_rh", Path(calibration["spv"]),
                                          calibration["spv_sha256"], calibration["code_sha256"])
        remaining = float(bat["step_budget_s"]) - (time.monotonic() - t0)
        rows = _measure(session, f"{tag}_rh", lad, case, planned, spvs, 0, remaining, sampler)
    rows = _attach_telemetry(rows, sampler.samples)
    planned["rehearsal_s"] = round(time.monotonic() - t0, 2)
    util.write_json(rehearsal / "rows.json", {"not_data": "rehearsal for budget only", "rows": rows})
    # Measured timed work of the rehearsal (rows are the timed repetitions; warmups scale in).
    # quiet_battery02 used the sizing dispatch instead and put MB-039.low's overhead at 0.2 s
    # where the real step overhead was ~2 s.
    rehearsal_timed = sum(r["gpu_ns_per_dispatch"] * r["batch"] for r in rows) / 1e9 \
        * (planned["warmup"] + planned["repetitions"]) / planned["repetitions"]
    overhead_s = max(0.0, planned["rehearsal_s"] - rehearsal_timed)
    ref = reference()
    sized = size_for_reference(rows, bat, float(ref["sclk_mhz"]))
    if sized["repetitions"] > int(bat["max_repetitions"]):
        raise run.MechanismsError(f"needs {sized['repetitions']} repetitions for {bat['min_load_s']} s at the reference")
    pre = preroll_counts(sized["per_dispatch_ns"], bat)
    pre_s = sum(pre[k] * sized["per_dispatch_ns"][k] for k in pre) * sized["repetitions"] / 1e9
    planned.update({"batch": sized["batch"], "per_dispatch_ns": sized["per_dispatch_ns"],
                    "repetitions": sized["repetitions"], "est_load_s": sized["est_load_s"],
                    "clock_scale": sized["clock_scale"], "reference_sclk_mhz": ref["sclk_mhz"],
                    "rehearsal_overhead_s": round(overhead_s, 2), "preroll": pre,
                    "est_step_s": round(overhead_s + sized["est_timed_s"] + pre_s, 2)})
    if planned["est_step_s"] > float(bat["step_budget_s"]):
        raise run.MechanismsError(f"estimated step {planned['est_step_s']} s at the reference clock > "
                                  f"{bat['step_budget_s']} s; split the unit")
    return planned


def plan(session: Session, label: str, only: list[str] | None = None, profile: str = "max",
         runs_per_unit: int | None = None) -> dict:
    out = root(label)
    if (out / "plan.json").exists():
        raise run.MechanismsError(f"refusing to overwrite {out / 'plan.json'}")
    spec, bat = explore.definition(), battery()
    if profile not in ("max", "both6"):
        raise run.MechanismsError(f"unsupported quiet profile {profile!r}")
    bat = {**bat, "rotation": [profile] * len(bat["rotation"])}
    if runs_per_unit is not None:
        if isinstance(runs_per_unit, bool) or not isinstance(runs_per_unit, int) or runs_per_unit < 10:
            raise run.MechanismsError("quiet runs per unit must be an integer of at least 10")
        bat["runs_per_unit"] = runs_per_unit
    if profile == "both6":
        bat["claim_level"] = ("Clock-held (`both6`: OverDrive sclk/mclk targets up to +6%) and desktop-detached. "
                              "Confirmatory only for a fully qualified clocked twin; otherwise exploratory.")
    reference()                      # fail before building anything when uncalibrated
    chosen = units(spec, bat)
    if only:
        unknown = sorted(set(only) - {u["id"] for u in chosen})
        if unknown:
            raise run.MechanismsError(f"unknown or excluded units {unknown}")
        chosen = [u for u in chosen if u["id"] in only]
    report = gpuenv.preflight()
    blocking = [g for g in report.failed if g.id in set(spec["required_gates"])]
    if blocking:
        raise run.MechanismsError("plan rehearsal needs " + ", ".join(f"{g.id} ({g.detail})" for g in blocking))
    out.mkdir(parents=True, exist_ok=True)
    run.build(session)
    control_spv = run.variant_spv(session, "kernel_occupancy.comp", {"BOUND": 0, "LDS_BYTES": 0})
    for ref in sorted({spec["ladders"][u["ladder"]]["reference"] for u in chosen}):
        for control in ("zero-work", "partial-write", "corrupt-output"):
            explore._validate(session, f"q{label}_ctl", {"step": 8, "memory": "host"}, 0, ref, control_spv,
                              spec["cases"]["low"], control)
    planned = []
    for unit in chosen:
        try:
            with session.deferred_saves():
                planned.append(_plan_unit(session, label, spec, bat, unit))
        except (run.MechanismsError, analyze.MechAnalysisError, clock_stamps.ClockStampError) as exc:
            planned.append({**unit, "status": "refused", "reason": str(exc)})
        print(f"plan {unit['id']}: {planned[-1]['status']} "
              f"{planned[-1].get('rehearsal_s', planned[-1].get('reason', ''))}", flush=True)
    result = {"kind": "mechanisms_quiet_plan", "label": label, "session": session.session_id,
              "identity": _identity(), "battery": bat, "units": planned}
    util.write_json(out / "plan.json", result)
    session.record_artifact(out / "plan.json", kind="mechanisms_quiet_plan", producer="microbench.mechanisms.quiet")
    return result


def load_plan(label: str) -> dict:
    path = root(label) / "plan.json"
    if not path.is_file():
        raise run.MechanismsError(f"no plan at {path}; run --mode quiet-plan first")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["identity"] != _identity():
        raise run.MechanismsError("sources, ladders, battery or quiet.py changed since the plan; make a new plan")
    return data


def step(session: Session, label: str, unit_id: str) -> dict:
    """One block of one unit, or of a pack of units (`unit_id` comma-separated).

    A pack shares one quiet run: the units run back to back inside each step, in reverse
    order (and with reversed combinations) on odd blocks, so each unit keeps its own
    palindromic A/A. One buffered sampler covers the step; every file is written after the
    last timed window, and the session manifest is saved once, at the end."""
    with session.deferred_saves():
        return _step(session, label, unit_id)


def _step(session: Session, label: str, unit_id: str) -> dict:
    env = quiet_env()
    data = load_plan(label)
    ids = [u.strip() for u in unit_id.split(",") if u.strip()]
    units_by_id = {u["id"]: u for u in data["units"]}
    bad = [i for i in ids if units_by_id.get(i, {}).get("status") != "ok"]
    if not ids or bad or len(set(ids)) != len(ids):
        raise run.MechanismsError(f"units {bad or ids} are not distinct ok units of plan {label}")
    block = int(env["TCC_QUIET_STEP"] or 0)
    targets = {}
    for uid in ids:
        out = root(label) / uid / env["TCC_QUIET_RUN"]
        out.mkdir(parents=True, exist_ok=True)
        targets[uid] = out / f"step{block:02d}.json"
        if targets[uid].exists():
            raise run.MechanismsError(f"refusing to overwrite {targets[uid]}")
    budget = min(float(env["TCC_QUIET_DEADLINE_S"]) - 2.0, float(data["battery"]["step_budget_s"]))
    spec = explore.definition()
    run.build(session)
    prepared = []
    for uid in ids:
        unit = units_by_id[uid]
        lad = twin_ladder(spec["ladders"][unit["ladder"]], unit)
        case = twin_case(spec["cases"][unit["case"]], unit)
        prepared.append((unit, lad, case, _spvs(session, lad, unit["values"], _clocks(unit))))
    order = prepared[::-1] if block % 2 == 1 else prepared
    run_dir = Path(env["TCC_QUIET_RUN_DIR"]) if env["TCC_QUIET_RUN_DIR"] else targets[ids[0]].parent
    t0 = time.monotonic()
    calibration_results = {}
    with run.exploratory_timing():
        for unit, _lad, _case, _shaders in prepared:
            cal = unit.get("realtime_calibration")
            if cal:
                from . import realtime_calibration

                prefix = f"q{label}_{unit['id']}_{env['TCC_QUIET_RUN']}_s{block}"
                calibration_results[unit['id']] = realtime_calibration.capture(
                    session, prefix, Path(cal["spv"]), cal["spv_sha256"], cal["code_sha256"],
                    reverse=block % 2 == 1)
    flushed = flush_caches(session, data["battery"], f"q{label}_{env['TCC_QUIET_RUN']}_s{block}")
    measured: dict[str, tuple[list[dict], float]] = {}
    with run.exploratory_timing(), gputelemetry.Sampler(run_dir / f"step{block:02d}.gpu_metrics.csv",
                                                        interval_s=float(data["battery"]["telemetry_interval_s"]),
                                                        buffered=True,
                                                        on_change=bool(data["battery"].get("telemetry_on_change", False))) as sampler:
        for unit, lad, case, spvs in order:
            u0 = time.monotonic()
            prefix = f"q{label}_{unit['id']}_{env['TCC_QUIET_RUN']}_s{block}"
            rows = _measure(session, prefix, lad, case, unit, spvs, block, budget - (u0 - t0), sampler)
            measured[unit["id"]] = (rows, time.monotonic() - u0)
    samples = sampler.samples
    windows = [r["_window"] for rows, _ in measured.values() for r in rows]
    _write_evidence(env, block, clock_evidence(windows, samples))
    plan_sha = provenance.sha256_file(root(label) / "plan.json")
    results = {}
    for uid in ids:
        rows, elapsed = measured[uid]
        result = {"kind": "mechanisms_quiet_step", "label": label, "unit": uid, "block": block, "quiet": env,
                  "pack": ids, "elapsed_s": round(elapsed, 3), "plan_sha256": plan_sha, "cache_flush": flushed,
                  "rows": _attach_telemetry(rows, samples)}
        if uid in calibration_results:
            result['realtime_calibration'] = calibration_results[uid]
        util.write_json(targets[uid], result)
        session.record_artifact(targets[uid], kind="mechanisms_quiet_step", producer="microbench.mechanisms.quiet")
        results[uid] = result
    if env["TCC_QUIET_RUN_DIR"]:
        Path(env["TCC_QUIET_RUN_DIR"], f"mechanisms-step{block:02d}.path").write_text(
            "".join(str(targets[u]) + "\n" for u in ids))
    return {"block": block, "units": ids, "elapsed_s": round(time.monotonic() - t0, 3),
            "rows": [r for res in results.values() for r in res["rows"]]}


def load(session: Session, seconds: float) -> dict:
    """Saturating load for `gpu_quiet_run.py --calibrate`; nothing it times is data."""
    env = quiet_env()
    if not 5 <= seconds <= min(60.0, float(env["TCC_QUIET_DEADLINE_S"]) - 5):
        raise run.MechanismsError("load seconds must be in [5, min(60, deadline - 5)]")
    spec = explore.definition()
    mb, case_name, slot = LOAD_LADDER
    lad, case = spec["ladders"][mb], spec["cases"][case_name]
    value = int(lad["values"][0])
    run.build(session)
    spv = _spvs(session, lad, [value])[(value, 0)]
    base, rss = explore.split_slot(slot)
    end = time.monotonic() + seconds
    calls, tag = 0, f"qload_{env['TCC_QUIET_RUN']}"
    windows: list[tuple[int, int]] = []
    record = Path(env["TCC_QUIET_RUN_DIR"] or root("load")) / "load.telemetry.csv"
    with run.exploratory_timing(), gputelemetry.Sampler(record, interval_s=float(battery()["telemetry_interval_s"]),
                                                        buffered=True,
                                                        on_change=bool(battery().get("telemetry_on_change", False))) as sampler:
        first = run.dispatch(session, base, f"{tag}_0", spv, int(case["count"]), int(case["iterations"]), mode="time",
                             warmup=1, repetitions=1, batch=1, required_subgroup=rss, **_kwargs(lad, value))
        batch = max(1, min(4096, round(1.5e9 / max(1.0, float(first["reps_ns"][0])))))
        while time.monotonic() < end:
            calls += 1
            data = run.dispatch(session, base, f"{tag}_{calls}", spv, int(case["count"]), int(case["iterations"]),
                                mode="time", warmup=0, repetitions=1, batch=batch, required_subgroup=rss,
                                **_kwargs(lad, value))
            windows += [(int(a), int(b)) for a, b in data.get("reps_host_ns") or []]
    evidence = clock_evidence(windows, sampler.samples)
    _write_evidence(env, int(env["TCC_QUIET_STEP"] or 0), evidence)
    return {"kind": "mechanisms_quiet_load", "calls": calls, "batch": batch, "seconds": seconds,
            "in_window_samples": len(evidence["sclk_mhz"])}


# ----------------------------------------------------------------------------- report

def _describe(values: list[float]) -> dict:
    med = statistics.median(values)
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return {"n": len(values), "median": med, "mean": mean, "sd": sd, "cv_pct": 100 * sd / mean if mean else None,
            "mad": statistics.median(abs(v - med) for v in values), "min": min(values), "max": max(values)}


def _ratio(ratios: list[float], margin: list[float]) -> dict | None:
    if len(ratios) < 2:
        return None
    s = analyze.paired_block_stats(ratios, tuple(margin))
    return {"median": s["median_ratio"], "ci": [s["ci_95_lower"], s["ci_95_upper"]], "runs": s["blocks"],
            "verdict": s["verdict"]}


def collect(label: str, unit: dict, blocks: int) -> tuple[dict, list[dict]]:
    """Per valid run: {run_id: {block: {(value, slot): median ns}}}; plus the invalid runs."""
    runs_dir = paths.data_dir() / "gpu_quiet" / "runs"
    good, bad = {}, []
    base = root(label) / unit["id"]
    plan_path = root(label) / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rotation = plan["battery"]["rotation"]
    if len(rotation) != blocks:
        raise run.MechanismsError("requested block count differs from frozen rotation")
    plan_sha = provenance.sha256_file(plan_path)
    expected = {(v, slot, rep) for v in unit["values"] for slot in unit["slots"]
                for rep in range(unit["repetitions"])}
    if not expected or len(expected) != len(unit["values"]) * len(unit["slots"]) * unit["repetitions"]:
        raise run.MechanismsError("frozen unit has empty or duplicate value/slot/repetition coverage")
    for run_dir in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
        record = runs_dir / run_dir.name / "result.json"
        try:
            if not record.is_file():
                raise run.MechanismsError("quiet-run result.json missing")
            quiet = json.loads(record.read_text(encoding="utf-8"))
            if not isinstance(quiet, dict):
                raise run.MechanismsError("quiet-run result is not an object")
            if quiet.get("valid") is not True:
                raise run.MechanismsError(f"valid={quiet.get('valid')} aborted={quiet.get('aborted')}")
            quiet_steps = quiet["steps"]
            if (quiet.get("run_id") != run_dir.name or not isinstance(quiet_steps, list) or len(quiet_steps) != blocks
                    or any(not isinstance(s, dict) or type(s.get("index")) is not int or s["index"] != i
                           or s.get("profile") != rotation[i] or s.get("clock") != "ok"
                           or type(s.get("exit_code")) is not int or s["exit_code"] != 0
                           for i, s in enumerate(quiet_steps))):
                raise run.MechanismsError("quiet-run identity, profile, clock or step status mismatch")
            steps = sorted(run_dir.glob("step*.json"))
            if [p.name for p in steps] != [f"step{i:02d}.json" for i in range(blocks)]:
                raise run.MechanismsError("step files do not match frozen rotation")
            per_block: dict[int, dict] = {}
            for block, path in enumerate(steps):
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("quiet"), dict):
                    raise run.MechanismsError(f"step {block} is not a valid object")
                env = data["quiet"]
                if (data.get("label") != label or data.get("unit") != unit["id"]
                        or type(data.get("block")) is not int or data["block"] != block
                        or data.get("plan_sha256") != plan_sha or env.get("TCC_QUIET_RUN") != run_dir.name
                        or env.get("TCC_QUIET_STEP") != str(block) or env.get("TCC_CLOCK_PROFILE") != rotation[block]):
                    raise run.MechanismsError(f"step {block} identity or plan mismatch")
                flush_bytes = plan["battery"].get("flush_bytes", 0)
                if type(flush_bytes) is not int or flush_bytes < 0:
                    raise run.MechanismsError("invalid frozen cache-flush size")
                if flush_bytes:
                    flush = data.get("cache_flush")
                    if (not isinstance(flush, dict) or type(flush.get("bytes_read")) is not int
                            or flush["bytes_read"] != 2 * flush_bytes):
                        raise run.MechanismsError(f"step {block} missing or incomplete cache-flush evidence")
                if unit.get("realtime_calibration"):
                    from . import realtime_calibration

                    realtime_calibration.verify_capture(data.get("realtime_calibration"), unit["realtime_calibration"],
                                                        label, unit["id"], run_dir.name, block)
                rows = data["rows"]
                if (not isinstance(rows, list) or any(not isinstance(r, dict) or type(r.get("value")) is not int
                        or not isinstance(r.get("slot"), str) or type(r.get("rep")) is not int for r in rows)):
                    raise run.MechanismsError(f"step {block} has malformed row identifiers")
                actual = Counter((r["value"], r["slot"], r["rep"]) for r in rows)
                if set(actual) != expected or any(n != 1 for n in actual.values()):
                    raise run.MechanismsError(f"step {block} repetition coverage mismatch")
                cells: dict[tuple[int, str], list[float]] = {}
                for row in rows:
                    key = f"{row['value']}|{row['slot']}"
                    ns = row["gpu_ns_per_dispatch"]
                    if (type(row["block"]) is not int or row["block"] != block or type(row["batch"]) is not int
                            or row["batch"] != unit["batch"][key] or type(row["subgroup_size"]) is not int
                            or row["code_sha256"] != unit["code_sha256"][key]
                            or row["subgroup_size"] != unit["subgroup_size"][key]
                            or isinstance(ns, bool) or not isinstance(ns, (int, float))
                            or not math.isfinite(ns) or ns <= 0):
                        raise run.MechanismsError(f"step {block} measurement identity or duration mismatch ({key})")
                    cells.setdefault((row["value"], row["slot"]), []).append(ns)
                per_block[block] = {k: statistics.median(v) for k, v in cells.items()}
            good[run_dir.name] = {"blocks": per_block,
                                  "clock": [(s.get("profile"), s.get("clock"), (s.get("load") or {}).get("sclk_mhz"))
                                            for s in quiet_steps]}
        except (OSError, ValueError, KeyError, TypeError, run.MechanismsError, clock_stamps.ClockStampError) as exc:
            bad.append({"run_id": run_dir.name, "reason": str(exc)})
    return good, bad


def report(label: str, *, out_name: str = "report") -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", out_name):
        raise run.MechanismsError("report output name must be simple")
    out = root(label) / out_name
    if out_name != "report" and out.exists():
        raise run.MechanismsError(f"refusing to overwrite {out}")
    data = json.loads((root(label) / "plan.json").read_text(encoding="utf-8"))
    bat = data["battery"]
    blocks, need = len(bat["rotation"]), int(bat["runs_per_unit"])
    out_rows, units_out = [], []
    for unit in data["units"]:
        if unit.get("status") != "ok":
            units_out.append({"unit": unit["id"], "status": "refused", "reason": unit.get("reason"),
                              "valid_runs": 0, "required_runs": need, "invalid_runs": [], "clock": {}})
            continue
        good, bad = collect(label, unit, blocks)
        ref = unit["reference"]
        first = unit["values"][0]
        for v in unit["values"]:
            # Each value has its own noise floor, with one paired ratio per independent run.
            aa = [r["blocks"][1][(v, ref)] / r["blocks"][0][(v, ref)] for r in good.values()]
            aa_stat = _ratio(aa, bat["margin"])
            aa_half = (aa_stat["ci"][1] - aa_stat["ci"][0]) / 2 if aa_stat else None
            ref_runs = [statistics.fmean(r["blocks"][b][(v, ref)] for b in range(blocks)) for r in good.values()]
            ref_cv = _describe(ref_runs)["cv_pct"] if len(ref_runs) > 1 else None
            for s in unit["slots"]:
                key = f"{v}|{s}"
                per_run = [statistics.fmean(r["blocks"][b][(v, s)] for b in range(blocks)) for r in good.values()]
                if not per_run:
                    continue
                vs_ref = _ratio([statistics.fmean(r["blocks"][b][(v, s)] / r["blocks"][b][(v, ref)]
                                                  for b in range(blocks)) for r in good.values()], bat["margin"]) \
                    if s != ref else None
                vs_first = _ratio([statistics.fmean(r["blocks"][b][(v, s)] / r["blocks"][b][(first, s)]
                                                    for b in range(blocks)) for r in good.values()], bat["margin"]) \
                    if v != first else None
                null = (unit["code_sha256"][key], unit["subgroup_size"][key]) == \
                    (unit["code_sha256"][f"{v}|{ref}"], unit["subgroup_size"][f"{v}|{ref}"])
                if len(per_run) < need:
                    reading = f"incomplete ({len(per_run)}/{need} valid runs)"
                elif ref_cv is not None and ref_cv > 2.0:
                    reading = f"unresolved (reference CV {ref_cv:.2f}% > 2%)"
                elif s == ref:
                    reading = "reference"
                elif null:
                    reading = "null control (reported code identical to reference)"
                elif vs_ref and aa_half is not None and abs(vs_ref["median"] - 1) < 2 * aa_half:
                    reading = "within noise (< 2x A/A half-width)"
                elif vs_ref:
                    reading = "faster than reference" if vs_ref["ci"][1] < 1 else \
                        "slower than reference" if vs_ref["ci"][0] > 1 else "interval includes 1"
                else:
                    reading = "no ratio"
                stats_us = {k: (x / 1e3 if isinstance(x, float) and k not in ("n", "cv_pct") else x)
                            for k, x in _describe(per_run).items()}
                out_rows.append({"unit": unit["id"], "ladder": unit["ladder"], "case": unit["case"], "value": v,
                                 "slot": s, "wave": unit["subgroup_size"][key], "us_per_dispatch": stats_us,
                                 "ratio_vs_reference": vs_ref, "ratio_vs_first_value": vs_first,
                                 "aa_within_run": aa_stat, "reading": reading})
        units_out.append({"unit": unit["id"], "valid_runs": len(good), "required_runs": need,
                          "invalid_runs": bad, "clock": {k: r["clock"] for k, r in good.items()}})
    result = {"kind": "mechanisms_quiet_report", "label": label, "claim_level": bat["claim_level"],
              "units": units_out, "rows": out_rows}
    out.mkdir(exist_ok=out_name == "report")
    util.write_json(out / "summary.json", result)
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["unit", "value", "slot", "wave", "n", "median_us", "cv_pct", "min_us", "max_us",
                    "ratio_vs_ref", "ci_lo", "ci_hi", "reading"])
        for r in out_rows:
            st, vr = r["us_per_dispatch"], r["ratio_vs_reference"] or {}
            w.writerow([r["unit"], r["value"], r["slot"], r["wave"], st["n"], f"{st['median']:.3f}",
                        f"{st['cv_pct']:.2f}" if st["cv_pct"] is not None else "", f"{st['min']:.3f}",
                        f"{st['max']:.3f}", f"{vr['median']:.4f}" if vr else "",
                        f"{vr['ci'][0]:.4f}" if vr else "", f"{vr['ci'][1]:.4f}" if vr else "", r["reading"]])
    return result
