"""Untimed MB-039 clock feature, bracket audit, and raw-stamp pilot; no timing."""

from __future__ import annotations

import re
from pathlib import Path

from core import provenance, util

from . import analyze, backend_compare, explore, fp32_chain_fault, run

_REG = re.compile(r"\b[sv]\d+\b")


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
        if re.search(r"\b[sv]\[", x + y):
            return {"matched": False, "reason": f"register range unsupported at {i}"}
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
