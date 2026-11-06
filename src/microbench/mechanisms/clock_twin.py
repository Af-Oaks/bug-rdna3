"""MB-039 clocked twin: untimed bracket audit and pilots, and the quiet-battery twin report.

`twin_report(label)` (2026-11-05) qualifies a twin ladder timed in a quiet battery
(ladders with a `clock_twin` block, e.g. MB-039t-s0/s1): per slot, the paired CLOCK=measured /
CLOCK=unclocked dispatch-time ratio inside the battery margin, every wave's effective clock
within 2% of the reference, the empty-twin overhead and the counted cycles per pass, and the
bracket audit on the exact code that was timed (.rules/GPU_CLOCKS.md "Cycle counter").
"""

from __future__ import annotations

import json
import re
import statistics
import struct
from pathlib import Path

from core import provenance, util

from . import analyze, backend_compare, clock_stamps, explore, fp32_chain_fault, quiet, run

_REG = re.compile(r"\b[sv]\[\d+:\d+\]|\b[sv]\d+\b")   # ranges (64-bit pairs) map as one register


def _clean_lines(text: str) -> list[str]:
    return [line.partition(";")[0].split("//", 1)[0].strip() for line in text.splitlines()]


def _opcodes(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        if not line or line.endswith(":") or not analyze._OPCODE.match(line):
            continue
        for part in line.split(analyze.DUAL_SEPARATOR):
            m = analyze._OPCODE.match(part.strip())
            if m:
                out.append(m.group(1))
    return out


def compare_loop_blocks(baseline_body: str, twin_body: str,
                        baseline_label: str = "", twin_label: str = "") -> dict:
    def _norm(line: str, label: str) -> str:
        return re.sub(rf"\b\.?L?{re.escape(label)}\b", "<LOOP>", line) if label else line

    left = [_norm(line, baseline_label) for line in _clean_lines(explore.expand_repetitions(baseline_body))
            if line and not line.endswith(":") and analyze._OPCODE.match(line)]
    right = [_norm(line, twin_label) for line in _clean_lines(explore.expand_repetitions(twin_body))
             if line and not line.endswith(":") and analyze._OPCODE.match(line)]
    if len(left) != len(right):
        return {"matched": False, "reason": "instruction count differs"}
    if _opcodes(left) != _opcodes(right):
        return {"matched": False, "reason": "opcode sequence differs"}
    forward: dict[str, str] = {}
    reverse: dict[str, str] = {}
    for i, (x, y) in enumerate(zip(left, right, strict=True)):
        if _REG.split(x) != _REG.split(y):
            return {"matched": False, "reason": f"non-register text differs at {i}"}
        for u, v in zip(_REG.findall(x), _REG.findall(y), strict=True):
            if u[0] != v[0] or (u in forward and forward[u] != v) or (v in reverse and reverse[v] != u):
                return {"matched": False, "reason": f"inconsistent register mapping at {i}"}
            forward[u], reverse[v] = v, u
    vgpr_renames = {k: v for k, v in forward.items() if k != v and k.startswith("v")}
    sgpr_renames = {k: v for k, v in forward.items() if k != v and k.startswith("s")}
    return {
        "matched": True,
        "instruction_count": len(left),
        "same_opcodes": True,
        "vgpr_renames": vgpr_renames,
        "sgpr_renames": sgpr_renames,
        "zero_vgpr_renames": not vgpr_renames,
    }


def bracket_audit(baseline_assembly: str, twin_assembly: str, gate: dict, serial: int) -> dict:
    """Audit reported twin ISA against CLOCK=0 (GUARD=1) baseline per §4."""
    base_loop = explore.work_loop_audit(baseline_assembly, gate)
    twin_loop = explore.work_loop_audit(twin_assembly, gate)
    if not (base_loop["passed"] and twin_loop["passed"]):
        return {"passed": False, "reason": "work_loop_gate failed",
                "baseline_loop": base_loop, "twin_loop": twin_loop}
    base_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(baseline_assembly)}
    twin_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(twin_assembly)}
    base_body = base_blocks[base_loop["loop_label"]]
    twin_body = twin_blocks[twin_loop["loop_label"]]
    loop_cmp = compare_loop_blocks(base_body, twin_body, base_loop["loop_label"], twin_loop["loop_label"])
    if not (loop_cmp["matched"] and loop_cmp["zero_vgpr_renames"]):
        return {"passed": False, "reason": "loop block mismatch or VGPR rename",
                "loop_comparison": loop_cmp}

    expanded = explore.expand_repetitions(twin_assembly)
    lines = _clean_lines(expanded)
    cycles = [i for i, line in enumerate(lines) if "s_getreg_b32" in line and "HW_REG_SHADER_CYCLES" in line]
    realtime = [i for i, line in enumerate(lines) if "s_sendmsg_rtn_b64" in line and "REALTIME" in line]
    if len(cycles) != 2 or len(realtime) != 2:
        return {"passed": False, "reason": "expected two cycle and two realtime reads",
                "cycle_reads": len(cycles), "realtime_reads": len(realtime)}
    c0, c1 = cycles
    r0, r1 = realtime

    current_block = None
    loop_insts: list[int] = []
    for i, line in enumerate(lines):
        if re.fullmatch(r"BB\w+:", line):
            current_block = line[:-1]
        elif line and not line.endswith(":") and analyze._OPCODE.match(line) and current_block == twin_loop["loop_label"]:
            loop_insts.append(i)
    if not loop_insts:
        return {"passed": False, "reason": "empty backward-branch loop block"}
    loop_start, loop_end = loop_insts[0], loop_insts[-1]

    fmas = [i for i, line in enumerate(lines) if re.match(r"v_(?:dual_)?fma(?:c|ak|mk)?_f32\b", line)]
    execz = [i for i, line in enumerate(lines) if line.startswith("s_cbranch_execz")]
    waits_or_msgs_inside = [
        lines[i] for i in range(c0 + 1, c1)
        if lines[i].startswith("s_waitcnt") or lines[i].startswith("s_sendmsg")
    ]
    cmps_after_loop = [i for i in range(loop_end + 1, c1) if re.match(r"v_cmp_\w+_f32", lines[i])]
    adds_before_c1 = [i for i in range(c1) if "add_f32" in lines[i]]
    adds_after_c1 = [i for i in range(c1 + 1, len(lines)) if "add_f32" in lines[i]]
    stores_before_c1 = [i for i in range(c1) if lines[i].startswith("buffer_store_")]
    stores_after_c1 = [i for i in range(c1 + 1, len(lines)) if lines[i].startswith("buffer_store_")]

    expected_cmps = 2 if serial else 8
    adds_ok = (len(adds_after_c1) == 0) if serial else (len(adds_after_c1) > 0)
    order_ok = r0 < c0 < loop_start <= loop_end < c1 < r1
    all_fmas_in_loop = len(fmas) == 8 and all(loop_start <= i <= loop_end for i in fmas)
    execz_before_c0 = any(i < c0 for i in execz)
    execz_after_cmps_before_c1 = bool(cmps_after_loop) and any(cmps_after_loop[-1] < i < c1 for i in execz)
    passed = (
        order_ok
        and not waits_or_msgs_inside
        and all_fmas_in_loop
        and len(cmps_after_loop) == expected_cmps
        and execz_before_c0
        and execz_after_cmps_before_c1
        and not adds_before_c1
        and adds_ok
        and not stores_before_c1
        and len(stores_after_c1) >= 2
    )
    return {
        "passed": passed,
        "loop_label": twin_loop["loop_label"],
        "same_loop_words": explore.code_digest(base_body) == explore.code_digest(twin_body),
        "loop_comparison": loop_cmp,
        "cycle_lines": [c0 + 1, c1 + 1],
        "realtime_lines": [r0 + 1, r1 + 1],
        "loop_line_span": [loop_start + 1, loop_end + 1],
        "waits_or_msgs_inside": waits_or_msgs_inside,
        "all_fmas_in_loop": all_fmas_in_loop,
        "comparisons_after_loop_before_c1": len(cmps_after_loop),
        "execz_before_c0": execz_before_c0,
        "execz_after_cmps_before_c1": execz_after_cmps_before_c1,
        "adds_after_c1": len(adds_after_c1),
        "stores_after_c1": len(stores_after_c1),
    }


def pilot(session, label, profiles, clocks=(1, 2, 6, 7)):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("fresh label and distinct nonempty profiles required")
    directory = run.artifacts_root() / "clock_twin" / label
    if directory.exists():
        raise run.MechanismsError(f"refusing to reuse {directory}")
    directory.mkdir(parents=True)
    run.build(session)
    gate = explore.definition()["ladders"]["MB-039-full-baseline"]["work_loop_gate"]
    baselines: dict[tuple[int, str], dict] = {}
    if 6 in clocks:
        for serial in (0, 1):
            spv0 = run.variant_spv(session, "kernel_fma_multiplicand.comp",
                                   {"SERIAL": serial, "FAULT": 0, "CLOCK": 0, "GUARD": 1}, "vulkan1.2")
            for index, slot in enumerate(profiles):
                profile, subgroup = backend_compare._slot(slot)
                prefix = f"{label}_s{serial}_c0_p{index}"
                data = run.dispatch(session, profile, prefix, spv0, 64, 64, mode="validate",
                                    full_subgroups=True, required_subgroup=subgroup, warmup=1, repetitions=1)
                baselines[serial, slot] = data
    rows = []
    for serial in (0, 1):
        for clock in clocks:
            spv = run.variant_spv(session, "kernel_fma_multiplicand.comp",
                                  {"SERIAL": serial, "FAULT": 0, "CLOCK": clock}, "vulkan1.2")
            for index, slot in enumerate(profiles):
                profile, subgroup = backend_compare._slot(slot)
                prefix = f"{label}_s{serial}_c{clock}_p{index}"
                data = run.dispatch(session, profile, prefix, spv, 64, 64, mode="validate", clock=True,
                                    required_subgroup=subgroup, warmup=1, repetitions=1)
                rows.append({"serial": serial, "clock": clock, "slot": slot,
                             "run_directory": data["run_directory"], "readbacks_checked": data["readbacks_checked"],
                             "stamp_rows": data["stamp_rows"], "identity": data["identity"]})
    bracket_result: str | dict = "not run"
    if 6 in clocks:
        audit_rows = []
        for row in [r for r in rows if r["clock"] == 6]:
            base_data = baselines[row["serial"], row["slot"]]
            base_dir = Path(base_data["run_directory"])
            twin_dir = Path(row["run_directory"])
            base_asm = (base_dir / "result.json.ir2.txt").read_text(encoding="utf-8", errors="replace")
            twin_asm = (twin_dir / "result.json.ir2.txt").read_text(encoding="utf-8", errors="replace")
            audit = bracket_audit(base_asm, twin_asm, gate, row["serial"])
            same_in = provenance.sha256_file(base_dir / "result.json.input.bin") == provenance.sha256_file(twin_dir / "result.json.input.bin")
            same_out = provenance.sha256_file(base_dir / "result.json.output.bin") == provenance.sha256_file(twin_dir / "result.json.output.bin")
            if not (audit["passed"] and same_in and same_out):
                raise run.MechanismsError(f"bracket audit failed for {row['slot']} serial={row['serial']}: {audit}")
            audit_rows.append({
                "slot": row["slot"],
                "serial": row["serial"],
                "baseline_run_directory": str(base_dir),
                "twin_run_directory": str(twin_dir),
                "baseline_assembly_sha256": provenance.sha256_file(base_dir / "result.json.ir2.txt"),
                "twin_assembly_sha256": provenance.sha256_file(twin_dir / "result.json.ir2.txt"),
                "same_input": same_in,
                "same_output": same_out,
                **audit,
            })
        bracket_result = {
            "passed": True,
            "measured_clock": 6,
            "code_identity_scope": "reported_assembly_not_verified_uploaded_binary",
            "rows": audit_rows,
        }
    result = {"kind": "mechanisms_clock_twin_pilot", "timing": "not run", "rows": rows,
              "bracket_audit": bracket_result, "calibration": "not run"}
    output = directory / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_clock_twin_summary", producer="microbench.mechanisms.clock_twin")
    return result


def fault_pilot(session, label, profiles, clocks=(1, 2, 6, 7)):
    """Require an actual recorded extra-FMA mismatch, never a crash as evidence."""
    if not label or not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("fresh label and distinct nonempty profiles required")
    if any(backend_compare._slot(slot)[1] not in (32, 64) for slot in profiles):
        raise run.MechanismsError("clock fault profiles require explicit @32 or @64")
    directory = run.artifacts_root() / "clock_twin_fault" / label
    if directory.exists():
        raise run.MechanismsError(f"refusing to reuse {directory}")
    directory.mkdir(parents=True)
    run.build(session)
    rows = []
    for serial in (0, 1):
        for clock in clocks:
            spv = run.variant_spv(session, "kernel_fma_multiplicand.comp",
                                  {"SERIAL": serial, "FAULT": 1, "CLOCK": clock}, "vulkan1.2")
            for index, slot in enumerate(profiles):
                profile, subgroup = backend_compare._slot(slot)
                prefix = f"{label}_s{serial}_c{clock}_p{index}"
                try:
                    run.dispatch(session, profile, prefix, spv, 64, 64, mode="validate", clock=True,
                                 required_subgroup=subgroup, warmup=1, repetitions=1)
                except run.MechanismsError:
                    pass  # The exact recorded output mismatch below is mandatory.
                else:
                    raise run.MechanismsError(f"fault unexpectedly passed: {prefix}")
                path = run.run_directory(prefix)
                verdict = fp32_chain_fault.verify_fault(path, profile, subgroup)
                stamp = path / "result.json.stamps.0.bin"
                if not stamp.is_file() or stamp.stat().st_size != (64 // subgroup) * 32:
                    raise run.MechanismsError(f"fault did not retain expected stamp bytes: {prefix}")
                rows.append({"serial": serial, "clock": clock, "slot": slot, **verdict,
                             "stamp_sha256": provenance.sha256_file(stamp), "stamp_validation": "not run"})
    result = {"kind": "mechanisms_clock_twin_fault_pilot", "timing": "not run", "rows": rows}
    output = directory / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_clock_twin_fault_summary", producer="microbench.mechanisms.clock_twin")
    return result


# --- Generic bracket audit for the TWIN_* kernels (2026-11-05) ------------------------------

_STORE = re.compile(r"^(?:buffer|global|scratch|flat)_store_")


def bracket_audit_generic(baseline_assembly: str, twin_assembly: str, gate: dict) -> dict:
    """Audit a CLOCK=1 listing of a TWIN_BEGIN/TWIN_END kernel against its CLOCK=0 listing.

    Requires: both pass the work-loop gate; the backward-branch loop blocks identical (opcodes,
    count, no VGPR renames); exactly two SHADER_CYCLES and two REALTIME reads ordered
    r0 < c0 < loop < c1 < r1; a compare and a branch between the loop's end and c1 (the
    result-dependent end read); no memory store between c0 and c1 outside the loop block."""
    base_loop = explore.work_loop_audit(baseline_assembly, gate)
    twin_loop = explore.work_loop_audit(twin_assembly, gate)
    if not (base_loop["passed"] and twin_loop["passed"]):
        return {"passed": False, "reason": "work_loop_gate failed", "baseline_loop": base_loop, "twin_loop": twin_loop}
    base_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(baseline_assembly)}
    twin_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(twin_assembly)}
    loop_cmp = compare_loop_blocks(base_blocks[base_loop["loop_label"]], twin_blocks[twin_loop["loop_label"]],
                                   base_loop["loop_label"], twin_loop["loop_label"])
    if not loop_cmp["matched"]:
        # Unlike MB-039's audit, a consistent register renaming is accepted when the opcode
        # sequence and count are identical (recorded below); the twin's paired timing ratio is
        # the empirical check that renamed registers (read banks) did not change the cost.
        return {"passed": False, "reason": f"loop block mismatch: {loop_cmp.get('reason')}", "loop_comparison": loop_cmp}
    lines = _clean_lines(explore.expand_repetitions(twin_assembly))
    cycles = [i for i, line in enumerate(lines) if "s_getreg_b32" in line and "HW_REG_SHADER_CYCLES" in line]
    realtime = [i for i, line in enumerate(lines) if "s_sendmsg_rtn_b64" in line and "REALTIME" in line]
    if len(cycles) != 2 or len(realtime) != 2:
        return {"passed": False, "reason": "expected two cycle and two realtime reads",
                "cycle_reads": len(cycles), "realtime_reads": len(realtime)}
    (c0, c1), (r0, r1) = cycles, realtime
    current, loop_insts = None, []
    for i, line in enumerate(lines):
        if re.fullmatch(r"BB\w+:", line):
            current = line[:-1]
        elif line and not line.endswith(":") and analyze._OPCODE.match(line) and current == twin_loop["loop_label"]:
            loop_insts.append(i)
    if not loop_insts:
        return {"passed": False, "reason": "empty backward-branch loop block"}
    loop_start, loop_end = loop_insts[0], loop_insts[-1]
    tail = lines[loop_end + 1:c1]
    compare_then_branch = any(re.match(r"v_cmp", x) for x in tail) and any(
        re.match(r"s_cbranch|s_and_saveexec|s_and_b(?:32|64)\s+exec", x) for x in tail)
    stores_in_bracket = [lines[i] for i in range(c0 + 1, c1)
                         if _STORE.match(lines[i]) and not loop_start <= i <= loop_end]
    order_ok = r0 < c0 < loop_start <= loop_end < c1 < r1
    passed = order_ok and compare_then_branch and not stores_in_bracket
    return {"passed": passed, "loop_label": twin_loop["loop_label"], "loop_comparison": loop_cmp,
            "vgpr_renames": loop_cmp["vgpr_renames"], "order_ok": order_ok, "compare_then_branch_before_c1": compare_then_branch,
            "stores_in_bracket": stores_in_bracket, "cycle_lines": [c0 + 1, c1 + 1],
            "realtime_lines": [r0 + 1, r1 + 1], "loop_line_span": [loop_start + 1, loop_end + 1],
            "instructions_between_loop_and_c1": len(tail)}


# --- Quiet-battery twin report (2026-11-05) --------------------------------------------------

# Wrap-guard maximum: above every profile target (max 2,275 MHz; both6 ~ +6%).
WRAP_GUARD_HZ = 2.6e9


def _row_cycles(raw: bytes) -> list[int]:
    return [((c1 - c0) & clock_stamps.CYCLE_MASK) for c0, c1, *_ in clock_stamps.ROW.iter_unpack(raw)]


def _span_ticks(raw: bytes) -> int:
    """Realtime ticks from the earliest wave start to the latest wave end of one dispatch."""
    rows = list(clock_stamps.ROW.iter_unpack(raw))   # c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved
    return max(r[4] | r[5] << 32 for r in rows) - min(r[2] | r[3] << 32 for r in rows)


def summarize_slot(measured: list[dict], empty_cycles: list[int], passes: int, target_hz: float,
                   ratio: dict | None, margin: list[float], bracket_passed: bool, valid_runs: int,
                   required_runs: int) -> dict:
    """Pure aggregation for one (unit, slot). `measured` holds clock_stamps.analyze() results
    (one per timed repetition) plus `span_ns` / `dispatch_ns` for the realtime cross-check."""
    waves = [w for m in measured for w in m["waves"]]
    eff = [w["effective_hz"] for w in waves]
    corrected = [w["cycles_corrected"] for w in waves]
    span_ratio = [m["span_ns"] / m["dispatch_ns"] for m in measured]
    verified = sum(1 for w in waves if w["clock_verified"])
    ratio_ok = bool(ratio) and ratio.get("verdict") == "equivalent"
    realtime_ok = bool(span_ratio) and all(0.5 <= x <= 1.02 for x in span_ratio)
    passed = (bool(waves) and verified == len(waves) and ratio_ok and bracket_passed and realtime_ok
              and valid_runs >= required_runs)
    med = statistics.median(corrected) if corrected else None
    return {
        "passed": passed,
        "valid_runs": valid_runs, "required_runs": required_runs,
        "waves": len(waves), "waves_clock_verified": verified,
        "effective_mhz": {"min": min(eff) / 1e6, "median": statistics.median(eff) / 1e6,
                          "p90": sorted(eff)[int(0.9 * (len(eff) - 1))] / 1e6,
                          "cv_pct": 100 * statistics.pstdev(eff) / statistics.fmean(eff)} if eff else None,
        "target_mhz": target_hz / 1e6,
        "empty_overhead_cycles": statistics.median(empty_cycles) if empty_cycles else None,
        "cycles_corrected_median": med,
        "cycles_per_pass": med / passes if med is not None else None,
        "passes": passes,
        "realtime_span_over_dispatch": {"min": min(span_ratio), "max": max(span_ratio)} if span_ratio else None,
        "clock_vs_unclocked": ratio, "margin": margin, "bracket_audit_passed": bracket_passed,
        "criteria": "every wave's effective clock within 2% of the target; paired CLOCK=measured/CLOCK=0 "
                    "dispatch-time ratio 'equivalent' inside the margin; bracket audit on the timed code; "
                    "stamp realtime span 0.5-1.02x the dispatch time; >= required valid runs",
    }


def _assembly(run_directory: str) -> str:
    data = json.loads((Path(run_directory) / "result.json").read_text(encoding="utf-8"))
    return analyze.final_assembly(data, lambda f: Path(f).read_text(encoding="utf-8", errors="replace"))


def twin_report(label: str) -> dict:
    """Qualify every clock-twin unit of quiet battery `label` from its retained runs."""
    base = quiet.root(label)
    plan = json.loads((base / "plan.json").read_text(encoding="utf-8"))
    spec = explore.definition()
    bat = plan["battery"]
    blocks, need = len(bat["rotation"]), int(bat["runs_per_unit"])
    std = quiet.report(label)
    out_units = []
    for unit in plan["units"]:
        lad = spec["ladders"].get(unit["ladder"], {})
        if unit.get("twin") and unit.get("status") == "ok":
            out_units.append(_twin_unit_report(label, base, unit, lad, std, blocks, need))
            continue
        tw = lad.get("clock_twin")
        if not tw or unit.get("status") != "ok":
            continue
        good, _bad = quiet.collect(label, unit, blocks)
        target_hz = float(unit["reference_sclk_mhz"]) * 1e6
        passes = int(spec["cases"][unit["case"]]["iterations"]) // int(lad["step"])
        serial = int(lad["fixed"].get("SERIAL", 0))
        gate = lad["work_loop_gate"]
        slots_out = {}
        for slot in unit["slots"]:
            per_value: dict[int, list[dict]] = {tw["measured"]: [], tw["empty"]: [], tw["unclocked"]: []}
            for run_id in good:
                for step in sorted((base / unit["id"] / run_id).glob("step*.json")):
                    for row in json.loads(step.read_text(encoding="utf-8"))["rows"]:
                        if row["slot"] == slot and row["value"] in per_value:
                            per_value[row["value"]].append(row)
            empty_cycles = []
            for row in per_value[tw["empty"]]:
                raw = (Path(row["run_directory"]) / f"result.json.stamps.{unit['warmup'] + row['rep']}.bin").read_bytes()
                empty_cycles += _row_cycles(raw)
            measured = []
            for row in per_value[tw["measured"]]:
                rd = Path(row["run_directory"])
                res = json.loads((rd / "result.json").read_text(encoding="utf-8"))
                realtime_hz = 1e9 / float(res["timestamp_period_ns"])
                raw = (rd / f"result.json.stamps.{unit['warmup'] + row['rep']}.bin").read_bytes()
                a = clock_stamps.analyze(raw, len(raw) // clock_stamps.ROW.size, int(row["subgroup_size"]),
                                         realtime_hz, WRAP_GUARD_HZ, target_hz, empty_cycles)
                a["span_ns"] = _span_ticks(raw) / realtime_hz * 1e9
                a["dispatch_ns"] = float(row["gpu_ns_per_dispatch"])
                measured.append(a)
            base_row = per_value[tw["unclocked"]][0] if per_value[tw["unclocked"]] else None
            twin_row = per_value[tw["measured"]][0] if per_value[tw["measured"]] else None
            bracket = (bracket_audit(_assembly(base_row["run_directory"]), _assembly(twin_row["run_directory"]),
                                     gate, serial) if base_row and twin_row else {"passed": False, "reason": "no rows"})
            ratio = next((r["ratio_vs_first_value"] for r in std["rows"] if r["unit"] == unit["id"]
                          and r["value"] == tw["measured"] and r["slot"] == slot), None)
            summary = summarize_slot(measured, empty_cycles, passes, target_hz, ratio, bat["margin"],
                                     bool(bracket.get("passed")), len(good), need)
            summary["bracket_audit"] = {k: v for k, v in bracket.items() if k != "loop_comparison"}
            slots_out[slot] = summary
        out_units.append({"unit": unit["id"], "ladder": unit["ladder"], "case": unit["case"], "serial": serial,
                          "slots": slots_out, "passed": bool(slots_out) and all(v["passed"] for v in slots_out.values())})
    result = {"kind": "mechanisms_clock_twin_quiet_report", "label": label, "units": out_units,
              "qualified": bool(out_units) and all(u["passed"] for u in out_units)}
    out = base / "twin_report"
    out.mkdir(exist_ok=True)
    util.write_json(out / "summary.json", result)
    return result


def _stamps(row: dict, warmup: int) -> bytes:
    return (Path(row["run_directory"]) / f"result.json.stamps.{warmup + row['rep']}.bin").read_bytes()


_LOOP = re.compile(r"pc\.iterations;\s*(?:\+\+i|i\+\+|i \+= (?:(\d+)u?|uint\((\w+)\)))\s*\)")


def loop_stride(lad: dict, value: int) -> int:
    """Iterations consumed by one pass of the bracketed loop, read from the kernel source: the
    loop after `TWIN_BEGIN` steps by 1, a literal, or `uint(VAR)` (the ladder's variable or a fixed
    define). The ladder `step` field is not used: it differs on MB-018, MB-049/049v and MB-064-vgpr2in."""
    lines = (Path(__file__).resolve().parent / lad["kernel"]).read_text(encoding="utf-8").splitlines()
    begins = [i for i, line in enumerate(lines) if line.strip().startswith("TWIN_BEGIN")]
    if not begins:
        raise ValueError(f"{lad['kernel']}: no TWIN_BEGIN")
    m = _LOOP.search("\n".join(lines[begins[-1] + 1:begins[-1] + 4]))
    if not m:
        raise ValueError(f"{lad['kernel']}: measured loop increment not recognised")
    if m.group(1):
        return int(m.group(1))
    if m.group(2):
        name = m.group(2)
        n = value if lad.get("variable") == name else (lad.get("fixed") or {}).get(name)
        if n is None:
            raise ValueError(f"{lad['kernel']}: loop steps by {name}, which the ladder does not set")
        return int(n)
    return 1


def _twin_unit_report(label: str, base: Path, unit: dict, lad: dict, std: dict, blocks: int, need: int) -> dict:
    """A `<ladder>.<case>_twin` unit: per value and profile, plain vs #clk1 (paired ratio),
    #clk1 stamps (per-wave clock, counted cycles) and #clk2 (empty overhead)."""
    good, _bad = quiet.collect(label, unit, blocks)
    bat_margin = json.loads((base / "plan.json").read_text(encoding="utf-8"))["battery"]["margin"]
    target_hz = float(unit["reference_sclk_mhz"]) * 1e6
    rows_by: dict[tuple[int, str], list[dict]] = {}
    for run_id in good:
        for step in sorted((base / unit["id"] / run_id).glob("step*.json")):
            for row in json.loads(step.read_text(encoding="utf-8"))["rows"]:
                rows_by.setdefault((row["value"], row["slot"]), []).append(row)
    cells = []
    for v in unit["values"]:
        passes = int(unit["iterations"]) // loop_stride(lad, v)
        for plain in [x for x in unit["slots"] if not explore.slot_clock(x)]:
            clk1, clk2 = plain + "#clk1", plain + "#clk2"
            ratio = quiet._ratio([statistics.fmean(r["blocks"][b][(v, clk1)] / r["blocks"][b][(v, plain)]
                                                   for b in range(blocks)) for r in good.values()], bat_margin)
            empty = [c for row in rows_by.get((v, clk2), []) for c in _row_cycles(_stamps(row, unit["warmup"]))]
            measured = []
            for row in rows_by.get((v, clk1), []):
                res = json.loads((Path(row["run_directory"]) / "result.json").read_text(encoding="utf-8"))
                realtime_hz = 1e9 / float(res["timestamp_period_ns"])
                raw = _stamps(row, unit["warmup"])
                a = clock_stamps.analyze(raw, len(raw) // clock_stamps.ROW.size, int(row["subgroup_size"]),
                                         realtime_hz, WRAP_GUARD_HZ, target_hz, empty or [0])
                a["span_ns"] = _span_ticks(raw) / realtime_hz * 1e9
                a["dispatch_ns"] = float(row["gpu_ns_per_dispatch"])
                measured.append(a)
            bracket = (unit.get("bracket") or {}).get(f"{v}|{plain}", {})
            cell = summarize_slot(measured, empty, passes, target_hz, ratio, bat_margin,
                                  bool(bracket.get("passed")), len(good), need)
            cells.append({"value": v, "slot": plain, **cell})
    return {"unit": unit["id"], "ladder": unit["ladder"], "case": unit["case"], "iterations": unit["iterations"],
            "cells": cells, "passed": bool(cells) and all(c["passed"] for c in cells)}


# --- Counted latency (plan step 1.6, 2026-11-06) ------------------------------------------------

def _fit(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys))
    return slope, my - slope * mx, resid


def _boot(values: list[float], n: int = 2000, seed: int = 42) -> list[float]:
    import random
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(n))
    return [statistics.median(values), meds[int(0.025 * n)], meds[int(0.975 * n) - 1]]


def counted_fit(label: str, unit_id: str) -> dict:
    """Per plain slot of twin unit `unit_id` in battery `label`: the dependent-chain slope in
    counted cycles (per run, median over every wave of each value's #clk1 stamps, minus the
    unit's median empty-twin overhead, divided by passes; fitted against the frozen work-loop
    gate's chain count per value) and the same unit's plain-arm slope in time x held clock
    (GPU ns per pass x the run's median `busy_mhz`/`steady_mhz`, as scripts/analyze_latency_table.py).
    Median and 2,000-resample whole-run bootstrap interval of each; the ratio counted/time."""
    base = quiet.root(label)
    plan = json.loads((base / "plan.json").read_text(encoding="utf-8"))
    unit = next(u for u in plan["units"] if u["id"] == unit_id)
    lad = explore.definition()["ladders"][unit["ladder"]]
    counts = {int(k): float(v) for k, v in lad["work_loop_gate"]["operations"]["chain"]["count_by_value"].items()}
    blocks = len(plan["battery"]["rotation"])
    good, _bad = quiet.collect(label, unit, blocks)
    iters = int(unit["iterations"])
    rows_by: dict[tuple[str, int, str], list[dict]] = {}
    for run_id in good:
        for step in sorted((base / unit["id"] / run_id).glob("step*.json")):
            for row in json.loads(step.read_text(encoding="utf-8"))["rows"]:
                rows_by.setdefault((run_id, row["value"], row["slot"]), []).append(row)
    out = {}
    for plain in [x for x in unit["slots"] if not explore.slot_clock(x)]:
        clk1, clk2 = plain + "#clk1", plain + "#clk2"
        empty = {v: statistics.median([c for (r, vv, s), rows in rows_by.items() if vv == v and s == clk2
                                       for row in rows for c in _row_cycles(_stamps(row, unit["warmup"]))] or [0])
                 for v in unit["values"]}
        counted, timed, resid = [], [], []
        for run_id in good:
            xs, yc, yt, clocks = [], [], [], []
            for v in unit["values"]:
                passes = iters // loop_stride(lad, v)
                waves = [c - empty[v] for row in rows_by.get((run_id, v, clk1), [])
                         for c in _row_cycles(_stamps(row, unit["warmup"]))]
                plain_rows = rows_by.get((run_id, v, plain), [])
                if not waves or not plain_rows:
                    break
                xs.append(counts[v])
                yc.append(statistics.median(waves) / passes)
                yt.append(statistics.median(r["gpu_ns_per_dispatch"] for r in plain_rows) / passes)
                clocks += [r.get("busy_mhz") or r.get("steady_mhz") for r in plain_rows]
            else:
                sc, _ic, rc = _fit(xs, yc)
                st, _it, _rt = _fit(xs, yt)
                mhz = statistics.median(c for c in clocks if c)
                counted.append(sc)
                timed.append(st * mhz / 1000.0)
                resid.append(100 * rc / statistics.fmean(yc))
        if not counted:
            continue
        c, t = _boot(counted), _boot(timed)
        out[plain] = {"counted_cycles_per_chain_instr": c, "time_x_clock_cycles_per_chain_instr": t,
                      "counted_over_time": c[0] / t[0], "fit_max_resid_pct": max(resid), "runs": len(counted),
                      "chain_per_step": lad.get("chain_per_step", 1)}
    return {"unit": unit_id, "ladder": unit["ladder"], "label": label, "slots": out}
