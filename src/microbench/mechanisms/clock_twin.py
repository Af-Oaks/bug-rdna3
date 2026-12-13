"""MB-039 clocked twin: untimed bracket audit and pilots, and the quiet-battery twin report.

`twin_report(label)` checks bracket, calibrated clock, and paired dispatch-time gates.
Historical uncalibrated paths remain diagnostic. Current empty twins are separate
dispatches, so same-dispatch overhead qualification remains unmet.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from pathlib import Path

from core import provenance, util
from core.errors import TccError
from core.session import Session

from . import (
    analyze,
    backend_compare,
    cfg_audit,
    clock_packing_audit,
    clock_path_audit,
    clock_stamps,
    explore,
    fp32_chain_fault,
    quiet,
    run,
)

_REG = re.compile(r"\b[sv]\[\d+:\d+\]|\b[sv]\d+\b")
_REG_RANGE = re.compile(r"([sv])\[(\d+):(\d+)\]$")


def _physical_registers(token: str) -> list[str]:
    match = _REG_RANGE.fullmatch(token)
    if not match:
        return [token]
    first, last = int(match[2]), int(match[3])
    if last < first or last - first > 255:
        raise run.MechanismsError(f"invalid register range {token}")
    return [f"{match[1]}{number}" for number in range(first, last + 1)]


_SCALAR_REUSE_OPS = frozenset({
    "s_load_b128", "s_buffer_load_b64", "s_lshr_b32", "s_mul_i32", "s_add_u32",
    "s_bfe_u32", "s_lshl_b32", "s_addk_i32", "v_add_f32_e32",
    "s_waitcnt", "s_clause", "s_delay_alu",
})
_SCALAR_REUSE_CONTROL = frozenset({"s_waitcnt", "s_clause", "s_delay_alu"})


def _compare_scalar_reuse(left: list[str], right: list[str]) -> dict:
    """Compare loop-local dataflow under a candidate mapping of live-in values.

    Expand register ranges, read before writing overlapping destinations, and
    simulate two loop iterations to check carried dependencies. This does not
    prove equal live-in values from the preheader. VGPR renames, unknown opcodes,
    special registers and unrecognised operands fail closed.
    """
    parsed = []
    pairs: set[tuple[str, str]] = set()
    for index, (a, b) in enumerate(zip(left, right, strict=True)):
        ma, mb = analyze._OPCODE.match(a), analyze._OPCODE.match(b)
        if not ma or not mb or ma.group(1) != mb.group(1) or ma.group(1) not in _SCALAR_REUSE_OPS:
            return {"matched": False, "reason": f"unsupported opcode for scalar reuse at {index}"}
        opcode = ma.group(1)
        if _REG.split(a) != _REG.split(b) or re.search(r"\b(?:exec|vcc|scc|m0)(?:_lo|_hi)?\b", a + ' ' + b):
            return {"matched": False, "reason": f"unsupported non-register operands at {index}"}
        raw_a, raw_b = _REG.findall(a), _REG.findall(b)
        regs_a = [_physical_registers(x) for x in raw_a]
        regs_b = [_physical_registers(x) for x in raw_b]
        if len(regs_a) != len(regs_b) or any(len(x) != len(y) for x, y in zip(regs_a, regs_b, strict=True)):
            return {"matched": False, "reason": f"register range mismatch at {index}"}
        if any(x[0] != y[0] or (x[0] == 'v' and x != y)
               for aa, bb in zip(regs_a, regs_b, strict=True) for x, y in zip(aa, bb, strict=True)):
            return {"matched": False, "reason": f"VGPR rename or register kind mismatch at {index}"}
        if opcode in _SCALAR_REUSE_CONTROL:
            if regs_a:
                return {"matched": False, "reason": f"unexpected control register at {index}"}
            continue
        if not regs_a or not re.match(r"^[sv](?:\d+|\[\d+:\d+\])\s*(?:,|$)", a[ma.end():].strip()):
            return {"matched": False, "reason": f"unknown destination at {index}"}
        uses_from = 0 if opcode == "s_addk_i32" else 1
        parsed.append((index, regs_a, regs_b, uses_from))
        pairs.update((x, y) for aa, bb in zip(regs_a, regs_b, strict=True)
                     for x, y in zip(aa, bb, strict=True) if x.startswith('s') and x != y)
    state_a: dict[str, int] = {}
    state_b: dict[str, int] = {}
    next_symbol = 0
    for _iteration in range(2):
        for index, regs_a, regs_b, uses_from in parsed:
            for aa, bb in zip(regs_a[uses_from:], regs_b[uses_from:], strict=True):
                for x, y in zip(aa, bb, strict=True):
                    if x not in state_a and y not in state_b:
                        next_symbol += 1
                        state_a[x] = state_b[y] = next_symbol
                    elif state_a.get(x) is None or state_a.get(x) != state_b.get(y):
                        return {"matched": False, "reason": f"register dataflow mismatch at {index}"}
            for x, y in zip(regs_a[0], regs_b[0], strict=True):
                next_symbol += 1
                state_a[x] = state_b[y] = next_symbol
    return {"matched": True, "instruction_count": len(left), "same_opcodes": True,
            "vgpr_renames": {}, "sgpr_renames": {}, "zero_vgpr_renames": True,
            "scalar_mapping_mode": "two_iteration_dataflow_with_register_reuse",
            "scalar_register_pairs": [list(p) for p in sorted(pairs)]}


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
            source, target = _physical_registers(u), _physical_registers(v)
            if len(source) != len(target):
                return {"matched": False, "reason": f"register range width differs at {i}"}
            for source_reg, target_reg in zip(source, target, strict=True):
                if (source_reg[0] != target_reg[0] or
                        (source_reg in forward and forward[source_reg] != target_reg) or
                        (target_reg in reverse and reverse[target_reg] != source_reg)):
                    fallback = _compare_scalar_reuse(left, right)
                    if fallback["matched"]:
                        # Equal live-in values on incoming CFG paths still need proof.
                        return {"matched": False,
                                "reason": "scalar reuse candidate; preheader live-in values not proven",
                                "scalar_reuse_check": fallback}
                    return {"matched": False, "reason": f"inconsistent register mapping at {i}",
                            "scalar_reuse_check": fallback}
                forward[source_reg], reverse[target_reg] = target_reg, source_reg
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


def compare_loop_cfg(baseline_assembly: str, twin_assembly: str, baseline_work: str, twin_work: str) -> dict:
    """Compare the entire natural loop, including control blocks and branch edges."""
    descriptions = []
    for assembly, work in ((baseline_assembly, baseline_work), (twin_assembly, twin_work)):
        try:
            blocks = cfg_audit.basic_blocks(explore.expand_repetitions(assembly))
            loops = [loop for loop in cfg_audit.natural_loops(blocks) if work in loop['body']]
        except (ValueError, IndexError) as exc:
            return {"matched": False, "reason": f"invalid loop CFG: {exc}"}
        if len(loops) != 1:
            return {"matched": False, "reason": f"work block belongs to {len(loops)} natural loops"}
        body = loops[0]['body']
        index = {name: i for i, name in enumerate(body)}
        by_name = {block['name']: block for block in blocks}
        exits = {target for name in body for target in by_name[name]['succ'] if target not in index}
        if len(exits) > 1:
            return {"matched": False, "reason": "multiple loop exits require separate identity proof"}
        normalized, edges = [], []
        for name in body:
            block = by_name[name]
            normalized.extend(re.sub(r"\bBB\w+\b", lambda m, idx=index: f"LOOP{idx[m.group()]}" if m.group() in idx
                                     else "OUTSIDE", line) for line in block['lines'])
            edges.append([index.get(target, 'outside') for target in block['succ']])
        descriptions.append({'body': body, 'edges': edges, 'lines': normalized,
                             'header_index': index[loops[0]['header']]})
    a, b = descriptions
    if len(a['body']) != len(b['body']) or a['edges'] != b['edges'] or a['header_index'] != b['header_index']:
        return {"matched": False, "reason": "natural-loop control-flow shape differs"}
    comparison = compare_loop_blocks('\n'.join(a['lines']), '\n'.join(b['lines']))
    return {**comparison, 'baseline_blocks': a['body'], 'twin_blocks': b['body'], 'edges': a['edges']}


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
    cfg = compare_loop_cfg(baseline_assembly, twin_assembly, base_loop['loop_label'], twin_loop['loop_label'])
    if not (cfg['matched'] and cfg['zero_vgpr_renames']):
        return {"passed": False, "reason": "full loop CFG mismatch", "cfg_comparison": cfg}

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
        elif line and not line.endswith(":") and analyze._OPCODE.match(line) and current_block in cfg['twin_blocks']:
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


def audit_same_dispatch_candidate(baseline_assembly: str, twin_assembly: str, gate: dict, serial: int,
                                  subgroup: int = 64) -> dict:
    """Inspect CLOCK=8 read placement; never qualify without a final-ISA dataflow proof."""
    lines = _clean_lines(explore.expand_repetitions(twin_assembly))
    cycles = [i for i, line in enumerate(lines) if 's_getreg_b32' in line and 'HW_REG_SHADER_CYCLES' in line]
    realtime = [i for i, line in enumerate(lines) if 's_sendmsg_rtn_b64' in line and 'REALTIME' in line]
    if len(cycles) != 4 or len(realtime) != 2:
        return {'passed': False, 'structural_candidate': False, 'reason': 'expected four cycle and two REALTIME reads'}
    first, second = cycles[2:]
    intervening = [line for line in lines[first + 1:second] if line and analyze._OPCODE.match(line)]
    if first <= realtime[1] or intervening:
        return {'passed': False, 'structural_candidate': False,
                'reason': 'empty-region cycle reads are not adjacent after the measured REALTIME end'}
    cleaned = '\n'.join(line for i, line in enumerate(lines) if i not in (first, second))
    bracket = bracket_audit(baseline_assembly, cleaned, gate, serial)
    if not bracket['passed']:
        return {'passed': False, 'structural_candidate': False, 'reason': 'measured bracket does not match baseline',
                'measured_bracket': bracket}
    flow = clock_packing_audit.audit(twin_assembly, subgroup)
    path = clock_path_audit.audit(twin_assembly, subgroup) if flow['matched'] else None
    return {'passed': False, 'structural_candidate': True, 'packed_bitflow': flow,
            'clock_paths': path,
            'reason': ('reported ISA checks matched; runtime binding, uploaded code and GPU validation remain unproven'
                       if path and path['matched'] else 'final-ISA dataflow or clock paths are not proven'),
            'empty_read_lines': [first + 1, second + 1], 'measured_bracket': bracket}


def audit_extended_candidate(baseline_assembly: str, twin_assembly: str, gate: dict, serial: int,
                             subgroup: int) -> dict:
    """Audit both independently timestamped pairs in a reported CLOCK=8 listing."""
    lines = _clean_lines(explore.expand_repetitions(twin_assembly))
    cycles = [i for i, line in enumerate(lines) if 's_getreg_b32' in line and 'HW_REG_SHADER_CYCLES' in line]
    realtime = [i for i, line in enumerate(lines) if 's_sendmsg_rtn_b64' in line and 'REALTIME' in line]
    if len(cycles) != 4 or len(realtime) != 4:
        return {'passed': False, 'static_checks_passed': False, 'reason': 'expected four cycle and four REALTIME reads'}
    c0, c1, e0, e1 = cycles
    r0, r1, er0, er1 = realtime
    between = [line for line in lines[e0 + 1:e1] if line and analyze._OPCODE.match(line)]
    if not (r0 < c0 < c1 < r1 < er0 < e0 < e1 < er1) or between:
        return {'passed': False, 'static_checks_passed': False, 'reason': 'clock order or empty-read adjacency failed'}
    removed = {er0, e0, e1, er1}
    cleaned = '\n'.join(line for i, line in enumerate(lines) if i not in removed)
    bracket = bracket_audit(baseline_assembly, cleaned, gate, serial)
    flow = clock_packing_audit.audit(twin_assembly, subgroup, extended=True)
    path = clock_path_audit.audit(twin_assembly, subgroup, extended=True) if flow['matched'] else None
    static_passed = bool(bracket['passed'] and flow['matched'] and path and path['matched'])
    return {'passed': False, 'static_checks_passed': static_passed, 'measured_bracket': bracket,
            'extended_bitflow': flow, 'clock_paths': path,
            'reason': ('reported ISA checks passed; actual device, runtime binding and timing remain unqualified'
                       if static_passed else 'reported ISA checks failed')}


def pilot(session, label, profiles, clocks=(1, 2, 6, 7)):
    if any(type(clock) is not int or not 1 <= clock <= 7 for clock in clocks):
        raise run.MechanismsError('legacy pilot supports CLOCK=1..7; CLOCK=8 needs the extended plan')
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
    if any(type(clock) is not int or not 1 <= clock <= 8 for clock in clocks):
        raise run.MechanismsError('clock fault pilot supports CLOCK=1..8')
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
                    run.dispatch(session, profile, prefix, spv, 64, 64, mode="validate", clock=2 if clock == 8 else True,
                                 required_subgroup=subgroup, warmup=1, repetitions=1)
                except run.MechanismsError:
                    pass  # The exact recorded output mismatch below is mandatory.
                else:
                    raise run.MechanismsError(f"fault unexpectedly passed: {prefix}")
                path = run.run_directory(prefix)
                verdict = fp32_chain_fault.verify_fault(path, profile, subgroup)
                stamp = path / "result.json.stamps.0.bin"
                if not stamp.is_file() or stamp.stat().st_size != (64 // subgroup) * (64 if clock == 8 else 32):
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


def _loop_span(assembly: str) -> tuple[str, str, set[str]]:
    """Backward-branch loop header label, loop body (or header..latch span when multi-block), and block set."""
    blocks = [(m.group(1), m.group(2)) for m in explore._BLOCK.finditer(assembly)]
    seen: dict[str, int] = {}
    back: list[tuple[int, int]] = []
    for idx, (label, body) in enumerate(blocks):
        if label in seen:
            raise run.MechanismsError(f"duplicate basic-block label {label} in assembly")
        seen[label] = idx
        for target in explore._BRANCH_TARGET.findall(body):
            if target in seen:
                back.append((seen[target], idx))
    headers = sorted({h for h, _ in back})
    if len(headers) != 1:
        raise run.MechanismsError(f"missing or ambiguous backward-branch work loop: {[blocks[h][0] for h, _ in back]}")
    h = headers[0]
    header_label, header_body = blocks[h]
    if sum(1 for line in _clean_lines(header_body) if line and not line.endswith(":") and analyze._OPCODE.match(line)) > 2:
        return header_label, header_body, {header_label}
    latch = max(end for hh, end in back if hh == h)
    span_labels = [blocks[i][0] for i in range(h, latch + 1)]
    span_body = "\n".join(blocks[i][1] for i in range(h, latch + 1))
    for pos, lbl in enumerate(span_labels):
        span_body = re.sub(rf"\b\.?L?{re.escape(lbl)}\b", f"<L{pos}>", span_body)
    return header_label, span_body, set(span_labels)


def bracket_audit_generic(baseline_assembly: str, twin_assembly: str, gate: dict | None = None) -> dict:
    """Audit a CLOCK=1 listing of a TWIN_BEGIN/TWIN_END kernel against its CLOCK=0 listing.

    Requires: both pass the work-loop gate (when defined); the backward-branch loop blocks identical
    (opcodes, count, consistent register mapping); exactly two SHADER_CYCLES and two REALTIME reads
    ordered r0 < c0 < loop < c1 < r1; a compare and a branch between the loop's end and c1 (the
    result-dependent end read); no memory store between c0 and c1 outside the loop block."""
    if gate is not None:
        base_loop = explore.work_loop_audit(baseline_assembly, gate)
        twin_loop = explore.work_loop_audit(twin_assembly, gate)
        if not (base_loop["passed"] and twin_loop["passed"]):
            return {"passed": False, "reason": "work_loop_gate failed", "baseline_loop": base_loop, "twin_loop": twin_loop}
        base_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(baseline_assembly)}
        twin_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(twin_assembly)}
        base_label, twin_label = base_loop["loop_label"], twin_loop["loop_label"]
        base_body, twin_body = base_blocks[base_label], twin_blocks[twin_label]
        twin_loop_blocks = {twin_label}
    else:
        base_label, base_body, _ = _loop_span(baseline_assembly)
        twin_label, twin_body, twin_loop_blocks = _loop_span(twin_assembly)
    loop_cmp = compare_loop_blocks(base_body, twin_body, base_label, twin_label)
    if not loop_cmp["matched"]:
        # Unlike MB-039's audit, a consistent register renaming is accepted when the opcode
        # sequence and count are identical (recorded below); the twin's paired timing ratio is
        # the empirical check that renamed registers (read banks) did not change the cost.
        return {"passed": False, "reason": f"loop block mismatch: {loop_cmp.get('reason')}", "loop_comparison": loop_cmp}
    cfg = compare_loop_cfg(baseline_assembly, twin_assembly, base_label, twin_label)
    if not cfg['matched']:
        return {"passed": False, "reason": "full loop CFG mismatch", "cfg_comparison": cfg}
    twin_loop_blocks = set(cfg['twin_blocks'])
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
        elif line and not line.endswith(":") and analyze._OPCODE.match(line) and current in twin_loop_blocks:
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
    return {"passed": passed, "loop_label": twin_label, "loop_comparison": loop_cmp,
            "vgpr_renames": loop_cmp["vgpr_renames"], "order_ok": order_ok, "compare_then_branch_before_c1": compare_then_branch,
            "stores_in_bracket": stores_in_bracket, "cycle_lines": [c0 + 1, c1 + 1],
            "realtime_lines": [r0 + 1, r1 + 1], "loop_line_span": [loop_start + 1, loop_end + 1],
            "instructions_between_loop_and_c1": len(tail)}


# --- Quiet-battery twin report (2026-11-05) --------------------------------------------------

# Wrap-guard maximum: above every profile target (max 2,275 MHz; both6 ~ +6%).
WRAP_GUARD_HZ = 2.6e9


def extension_diagnostic(cycles: float, ratio: float, margin_upper: float,
                         budget_cycles: int = quiet.TWIN_MAX_DISPATCH_CYCLES) -> dict:
    """Conditional diagnostic if perturbation is a fixed per-dispatch cost.

    A longer bracket can amortize a fixed cost, but cannot exceed the existing
    conservative per-dispatch wrap budget. This predicts no measured outcome.
    """
    if cycles <= 0 or ratio <= 0 or margin_upper <= 1 or budget_cycles <= 0:
        raise run.MechanismsError("positive cycles, ratio and a margin above one required")
    required = max(1.0, (ratio - 1.0) / (margin_upper - 1.0))
    available = budget_cycles / cycles
    return {"assumption": "fixed additive overhead; unchanged work rate and clock",
            "required_work_factor": required, "max_work_factor_under_dispatch_budget": available,
            "possible_under_assumption": available >= required,
            "status": "unverified_hypothesis"}


def _row_cycles(raw: bytes, subgroup: int) -> list[int]:
    return [(c1 - c0) & clock_stamps.CYCLE_MASK for c0, c1, _r0, _r1 in clock_stamps.decode(raw, subgroup)]


def _span_ticks(raw: bytes) -> int:
    """Realtime ticks from the earliest wave start to the latest wave end of one dispatch."""
    rows = list(clock_stamps.ROW.iter_unpack(raw))   # c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved
    return max(r[4] | r[5] << 32 for r in rows) - min(r[2] | r[3] << 32 for r in rows)


def analyze_calibrated(raw: bytes, subgroup: int, target_hz: float, empty_cycles: list[int],
                       frequency_hz: float, interval_hz: list[float], dispatch_ns: float, *,
                       quantum_ticks: int | None = None) -> dict:
    """Check the whole calibration interval, including the conservative wrap bound."""
    if (not isinstance(interval_hz, list) or len(interval_hz) != 2
            or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0
                   for x in [frequency_hz, *interval_hz])
            or not interval_hz[0] <= frequency_hz <= interval_hz[1]
            or not math.isfinite(dispatch_ns) or dispatch_ns <= 0):
        raise clock_stamps.ClockStampError("invalid REALTIME frequency interval or dispatch duration")
    if type(quantum_ticks) is not int or quantum_ticks < 1:
        raise clock_stamps.ClockStampError('independently established REALTIME resolution bound required')
    waves = len(raw) // clock_stamps.ROW.size
    lo, hi = interval_hz
    lower = clock_stamps.analyze(raw, waves, subgroup, lo, WRAP_GUARD_HZ, target_hz, empty_cycles, quantum_ticks=quantum_ticks)
    upper = clock_stamps.analyze(raw, waves, subgroup, hi, WRAP_GUARD_HZ, target_hz, empty_cycles, quantum_ticks=quantum_ticks)
    middle = clock_stamps.analyze(raw, waves, subgroup, frequency_hz, WRAP_GUARD_HZ, target_hz, empty_cycles, quantum_ticks=quantum_ticks)
    middle['realtime_resolution_bound_ticks'] = quantum_ticks
    for wave, low_wave, high_wave in zip(middle['waves'], lower['waves'], upper['waves'], strict=True):
        wave['effective_hz_ci95'] = [low_wave['effective_hz_bounds'][0], high_wave['effective_hz_bounds'][1]]
        wave['clock_verified'] = low_wave['clock_verified'] and high_wave['clock_verified']
    middle['all_clocks_verified'] = all(wave['clock_verified'] for wave in middle['waves'])
    span_ticks = _span_ticks(raw)
    middle['span_ns'] = span_ticks / frequency_hz * 1e9
    span_low, span_high = clock_stamps.tick_delta_bounds(span_ticks, quantum_ticks)
    middle['span_bounds_ns'] = [span_low / hi * 1e9, span_high / lo * 1e9]
    middle['dispatch_ns'] = dispatch_ns
    return middle


def analyze_same_dispatch(raw: bytes, subgroup: int, target_hz: float, frequency_hz: float,
                          interval_hz: list[float], dispatch_ns: float, *, quantum_ticks: int | None = None) -> dict:
    """Analyze work and empty pairs from one extended stamp buffer.

    The empty pair has its own REALTIME bracket, so its wrap bound is tested
    independently at the low end of the calibrated frequency interval. The
    same-dispatch median, not a median from other dispatches, is subtracted.
    """
    measured, pairs = clock_stamps.decode_same_dispatch(raw, subgroup)
    empty = [(e1 - e0) & clock_stamps.CYCLE_MASK for e0, e1, _r0, _r1 in pairs]
    result = analyze_calibrated(measured, subgroup, target_hz, empty, frequency_hz, interval_hz, dispatch_ns,
                                quantum_ticks=quantum_ticks)
    work = clock_stamps.decode(measured, subgroup)
    for i, ((_e0, _e1, er0, er1), (_c0, _c1, _r0, r1)) in enumerate(zip(pairs, work, strict=True)):
        if er0 < r1:
            raise clock_stamps.ClockStampError(f'wave {i}: empty REALTIME bracket precedes work end')
        _low, high = clock_stamps.tick_delta_bounds(er1 - er0, quantum_ticks)
        upper_cycles = high / interval_hz[0] * WRAP_GUARD_HZ
        if upper_cycles >= clock_stamps.MAX_UNAMBIGUOUS_CYCLES:
            raise clock_stamps.ClockStampError(f'wave {i}: empty-region wrap guard failed')
        if not 0 < empty[i] < upper_cycles:
            raise clock_stamps.ClockStampError(f'wave {i}: empty cycle delta exceeds calibrated tick bound or is zero')
    result['empty_same_dispatch'] = True
    result['empty_cycles_raw'] = empty
    result['empty_realtime_ticks'] = [er1 - er0 for _e0, _e1, er0, er1 in pairs]
    result['empty_realtime_tick_bounds'] = [list(clock_stamps.tick_delta_bounds(er1 - er0, quantum_ticks))
                                           for _e0, _e1, er0, er1 in pairs]
    result['empty_subtick_rows'] = sum(er1 == er0 for _e0, _e1, er0, er1 in pairs)
    return result


def summarize_slot(measured: list[dict], empty_cycles: list[int], passes: int, target_hz: float,
                   ratio: dict | None, margin: list[float], bracket_passed: bool, valid_runs: int,
                   required_runs: int, realtime_calibrated: bool = False, empty_same_dispatch: bool = False) -> dict:
    """Pure aggregation for one (unit, slot). `measured` holds clock_stamps.analyze() results
    (one per timed repetition) plus `span_ns` / `dispatch_ns` for the realtime cross-check."""
    waves = [w for m in measured for w in m["waves"]]
    eff = [w["effective_hz"] for w in waves]
    corrected = [w["cycles_corrected"] for w in waves]
    span_ratio = [span / m["dispatch_ns"] for m in measured for span in m.get("span_bounds_ns", [m["span_ns"]])]
    verified = sum(1 for w in waves if w["clock_verified"])
    interval_evidence = bool(measured) and all('span_bounds_ns' in m for m in measured) \
        and all('effective_hz_ci95' in w for w in waves)
    resolution_evidence = bool(measured) and all(
        type(m.get('realtime_resolution_bound_ticks')) is int and m['realtime_resolution_bound_ticks'] > 0
        for m in measured)
    ratio_ok = bool(ratio) and ratio.get("verdict") == "equivalent"
    realtime_ok = bool(span_ratio) and all(0.5 <= x <= 1.02 for x in span_ratio)
    passed = (realtime_calibrated and interval_evidence and resolution_evidence and empty_same_dispatch
              and bool(empty_cycles) and bool(waves)
              and verified == len(waves) and ratio_ok and bracket_passed and realtime_ok
              and valid_runs >= required_runs)
    med = statistics.median(corrected) if corrected else None
    diag = None
    if med is not None and empty_cycles and ratio and ratio.get("median", 0) > 0:
        diag = extension_diagnostic(med + statistics.median(empty_cycles), ratio["median"], margin[1])
    return {
        "passed": passed,
        "valid_runs": valid_runs, "required_runs": required_runs,
        "waves": len(waves),
        "waves_clock_within_assumed_band": verified,
        "waves_clock_verified": verified if realtime_calibrated and interval_evidence and resolution_evidence else 0,
        "effective_mhz": {"min": min(eff) / 1e6, "median": statistics.median(eff) / 1e6,
                          "p90": sorted(eff)[int(0.9 * (len(eff) - 1))] / 1e6,
                          "cv_pct": 100 * statistics.pstdev(eff) / statistics.fmean(eff)} if eff else None,
        "target_mhz": target_hz / 1e6,
        "empty_overhead_cycles": statistics.median(empty_cycles) if empty_cycles else None,
        "empty_overhead_same_dispatch": empty_same_dispatch,
        "frequency_interval_evidence": interval_evidence,
        "counter_resolution_evidence": resolution_evidence,
        "realtime_frequency_calibrated": realtime_calibrated,
        "realtime_frequency_source": "independently_calibrated" if realtime_calibrated else "unverified_timestamp_period_assumption",
        "cycles_corrected_median": med,
        "cycles_per_pass": med / passes if med is not None else None,
        "longer_bracket_diagnostic": diag,
        "passes": passes,
        "realtime_span_over_dispatch": {"min": min(span_ratio), "max": max(span_ratio)} if span_ratio else None,
        "clock_vs_unclocked": ratio, "margin": margin, "bracket_audit_passed": bracket_passed,
        "criteria": "independent per-session REALTIME frequency interval and counter-resolution bound; same-dispatch empty region; "
                    "every wave's effective clock within 2% of the target; paired CLOCK=measured/CLOCK=0 "
                    "dispatch-time ratio 'equivalent' inside the margin; bracket audit on the timed code; "
                    "stamp realtime span 0.5-1.02x the dispatch time; >= required valid runs",
    }


def _assembly(run_directory: str) -> str:
    data = json.loads((Path(run_directory) / "result.json").read_text(encoding="utf-8"))
    return analyze.final_assembly(data, lambda f: Path(f).read_text(encoding="utf-8", errors="replace"))


def _calibration_for_unit(label: str, unit: dict) -> tuple[dict | None, str | None]:
    if not unit.get('realtime_calibration'):
        return None, 'plan has no per-session REALTIME calibration'
    from . import realtime_calibration

    try:
        return realtime_calibration.fit_quiet_runs(label, unit['id']), None
    except clock_stamps.ClockStampError as exc:
        return None, str(exc)


def verify_extended_evidence(label: str, unit: dict, good: dict) -> None:
    """Bind new extended-clock records and fault evidence to their session registry."""
    base = quiet.root(label)
    plan_path = base / 'plan.json'
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    if plan.get('identity') != quiet._identity():
        raise clock_stamps.ClockStampError('frozen sources differ from current report code')
    session = Session.load(plan['session'])
    registered = {}
    for entry in session.artifacts:
        path = entry['path']
        if path in registered:
            raise clock_stamps.ClockStampError('session artifact registry repeats a path')
        registered[path] = entry['sha256']
    checked = set()

    def require_artifact(path: Path) -> None:
        resolved = str(path.resolve())
        if resolved in checked:
            return
        if resolved not in registered or provenance.sha256_file(path) != registered[resolved]:
            raise clock_stamps.ClockStampError(f'missing or changed session artifact: {path}')
        checked.add(resolved)

    require_artifact(plan_path)
    for slot in unit['slots']:
        base_profile, subgroup = explore.split_slot(slot)
        directory = run.run_directory(f"q{label}_{unit['id']}_fault_{quiet._slot_label(slot)}")
        for name in ('record.json', 'result.json', 'result.json.output.bin'):
            require_artifact(directory / name)
        expected = unit['bracket'][slot]['fault']
        actual = fp32_chain_fault.verify_fault(directory, base_profile, subgroup)
        if actual != expected:
            raise clock_stamps.ClockStampError(f'fault-control evidence changed for {slot}')
    for run_id in good:
        for block in range(len(plan['battery']['rotation'])):
            step_path = base / unit['id'] / run_id / f'step{block:02d}.json'
            require_artifact(step_path)
            step = json.loads(step_path.read_text(encoding='utf-8'))
            for samples in step['realtime_calibration']['observations']:
                for sample in samples:
                    for path in sample['evidence_sha256']:
                        require_artifact(Path(path))
            for row in step['rows']:
                directory = Path(row['run_directory'])
                for name in ('record.json', 'result.json', 'result.json.ir2.txt',
                             'result.json.input.bin', 'result.json.output.bin'):
                    require_artifact(directory / name)
                if row['value'] == 8:
                    require_artifact(directory / f"result.json.stamps.{unit['warmup'] + row['rep']}.bin")


def _analyze_row(row: dict, warmup: int, target_hz: float, empty: list[int], calibration: dict | None) -> dict:
    raw = _stamps(row, warmup)
    if calibration:
        fit = calibration['fit']
        return analyze_calibrated(raw, int(row['subgroup_size']), target_hz, empty,
                                  fit['frequency_hz'], fit['ci95_hz'], float(row['gpu_ns_per_dispatch']),
                                  quantum_ticks=fit.get('resolution_bound_ticks'))
    result = json.loads((Path(row['run_directory']) / 'result.json').read_text(encoding='utf-8'))
    assumed_hz = 1e9 / float(result['timestamp_period_ns'])
    analyzed = clock_stamps.analyze(raw, len(raw) // clock_stamps.ROW.size, int(row['subgroup_size']),
                                    assumed_hz, WRAP_GUARD_HZ, target_hz, empty)
    analyzed['span_ns'] = _span_ticks(raw) / assumed_hz * 1e9
    analyzed['dispatch_ns'] = float(row['gpu_ns_per_dispatch'])
    return analyzed


def twin_report(label: str, *, out_name: str = 'twin_report_v2') -> dict:
    """Recheck retained twins without replacing earlier reports."""
    if not re.fullmatch(r'[A-Za-z0-9_-]+', out_name):
        raise run.MechanismsError('twin report output name must be simple')
    base = quiet.root(label)
    out = base / out_name
    std_name = f'{out_name}_std'
    if out.exists() or (base / std_name).exists():
        raise run.MechanismsError(f'refusing to overwrite {out} or {base / std_name}')
    plan = json.loads((base / "plan.json").read_text(encoding="utf-8"))
    spec = explore.definition()
    bat = plan["battery"]
    blocks, need = len(bat["rotation"]), int(bat["runs_per_unit"])
    std = quiet.report(label, out_name=std_name)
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
        calibration, calibration_error = _calibration_for_unit(label, unit)
        same_dispatch = tw.get('same_dispatch_empty') is True
        evidence_error = None
        evidence_verified = False
        if same_dispatch and calibration:
            try:
                verify_extended_evidence(label, unit, good)
                evidence_verified = True
            except (TccError, OSError, ValueError, KeyError, TypeError) as exc:
                evidence_error = str(exc)
        target_hz = float(unit["reference_sclk_mhz"]) * 1e6
        passes = int(unit.get('iterations', spec["cases"][unit["case"]]["iterations"])) // int(lad["step"])
        serial = int(lad["fixed"].get("SERIAL", 0))
        gate = lad["work_loop_gate"]
        slots_out = {}
        for slot in unit["slots"]:
            per_value: dict[int, list[dict]] = {tw["measured"]: [], tw["unclocked"]: []}
            if not same_dispatch:
                per_value[tw['empty']] = []
            for run_id in good:
                for step in sorted((base / unit["id"] / run_id).glob("step*.json")):
                    for row in json.loads(step.read_text(encoding="utf-8"))["rows"]:
                        if row["slot"] == slot and row["value"] in per_value:
                            per_value[row["value"]].append(row)
            empty_cycles = []
            measured = []
            if same_dispatch:
                for row in per_value[tw['measured']]:
                    raw = _stamps(row, unit['warmup'])
                    expected = int(spec['cases'][unit['case']]['count']) // int(row['subgroup_size'])
                    if len(raw) != expected * clock_stamps.EXTENDED_ROW.size:
                        raise clock_stamps.ClockStampError('extended stamp row count does not match dispatch geometry')
                    if calibration:
                        fit = calibration['fit']
                        hz, interval = fit['frequency_hz'], fit['ci95_hz']
                    else:
                        result = json.loads((Path(row['run_directory']) / 'result.json').read_text(encoding='utf-8'))
                        hz = 1e9 / float(result['timestamp_period_ns'])
                        interval = [hz, hz]
                    sample = analyze_same_dispatch(raw, int(row['subgroup_size']), target_hz, hz, interval,
                                                   float(row['gpu_ns_per_dispatch']),
                                                   quantum_ticks=calibration['fit'].get('resolution_bound_ticks')
                                                   if calibration else None)
                    measured.append(sample)
                    empty_cycles.extend(sample['empty_cycles_raw'])
            else:
                for row in per_value[tw["empty"]]:
                    empty_cycles += _row_cycles(_stamps(row, unit['warmup']), int(row["subgroup_size"]))
                for row in per_value[tw["measured"]] if empty_cycles else []:
                    measured.append(_analyze_row(row, unit['warmup'], target_hz, empty_cycles, calibration))
            base_row = per_value[tw["unclocked"]][0] if per_value[tw["unclocked"]] else None
            twin_row = per_value[tw["measured"]][0] if per_value[tw["measured"]] else None
            if base_row and twin_row:
                baseline, instrumented = _assembly(base_row['run_directory']), _assembly(twin_row['run_directory'])
                bracket = (audit_extended_candidate(baseline, instrumented, gate, serial, int(twin_row['subgroup_size']))
                           if same_dispatch else bracket_audit(baseline, instrumented, gate, serial))
            else:
                bracket = {"passed": False, "reason": "no rows"}
            ratio = next((r["ratio_vs_first_value"] for r in std["rows"] if r["unit"] == unit["id"]
                          and r["value"] == tw["measured"] and r["slot"] == slot), None)
            summary = summarize_slot(measured, empty_cycles, passes, target_hz, ratio, bat["margin"],
                                     bool(bracket.get('static_checks_passed') if same_dispatch else bracket.get('passed')),
                                     len(good), need,
                                     realtime_calibrated=calibration is not None,
                                     empty_same_dispatch=bool(same_dispatch and evidence_verified and measured))
            summary["bracket_audit"] = {k: v for k, v in bracket.items() if k != "loop_comparison"}
            slots_out[slot] = summary
        out_units.append({"unit": unit["id"], "ladder": unit["ladder"], "case": unit["case"], "serial": serial,
                          "realtime_calibration": calibration, "calibration_error": calibration_error,
                          "same_dispatch_evidence_verified": evidence_verified, "evidence_error": evidence_error,
                          "slots": slots_out, "passed": bool(slots_out) and all(v["passed"] for v in slots_out.values())})
    result = {"kind": "mechanisms_clock_twin_quiet_report", "label": label, "units": out_units,
              "qualified": bool(out_units) and all(u["passed"] for u in out_units)}
    out.mkdir()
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
    calibration, calibration_error = _calibration_for_unit(label, unit)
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
            empty = [c for row in rows_by.get((v, clk2), [])
                     for c in _row_cycles(_stamps(row, unit["warmup"]), int(row["subgroup_size"]))]
            measured = []
            for row in rows_by.get((v, clk1), []) if empty else []:
                measured.append(_analyze_row(row, unit['warmup'], target_hz, empty, calibration))
            bracket = (unit.get("bracket") or {}).get(f"{v}|{plain}", {})
            cell = summarize_slot(measured, empty, passes, target_hz, ratio, bat_margin,
                                  bool(bracket.get("passed")), len(good), need,
                                  realtime_calibrated=calibration is not None)
            cells.append({"value": v, "slot": plain, **cell})
    return {"unit": unit["id"], "ladder": unit["ladder"], "case": unit["case"], "iterations": unit["iterations"],
            "realtime_calibration": calibration, "calibration_error": calibration_error,
            "cells": cells, "passed": bool(cells) and all(c["passed"] for c in cells)}


# --- Counted latency (plan step 1.6, 2026-11-06) ------------------------------------------------

def _fit(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys, strict=True))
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
        empty = {}
        for v in unit["values"]:
            samples = [c for (r, vv, s), rows in rows_by.items() if vv == v and s == clk2
                       for row in rows for c in _row_cycles(_stamps(row, unit["warmup"]), int(row["subgroup_size"]))]
            if not samples:
                raise run.MechanismsError(f"{label}/{unit_id} {plain} value {v}: empty-twin samples missing")
            empty[v] = statistics.median(samples)
        counted, timed, resid = [], [], []
        for run_id in good:
            xs, yc, yt, clocks = [], [], [], []
            for v in unit["values"]:
                passes = iters // loop_stride(lad, v)
                waves = [c - empty[v] for row in rows_by.get((run_id, v, clk1), [])
                         for c in _row_cycles(_stamps(row, unit["warmup"]), int(row["subgroup_size"]))]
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
        out[plain] = {"qualified": False, "qualification": "realtime calibration and per-cell twin gates not established",
                      "counted_cycles_per_chain_instr": c, "time_x_clock_cycles_per_chain_instr": t,
                      "counted_over_time": c[0] / t[0], "fit_max_resid_pct": max(resid), "runs": len(counted),
                      "chain_per_step": lad.get("chain_per_step", 1)}
    return {"unit": unit_id, "ladder": unit["ladder"], "label": label, "slots": out}
