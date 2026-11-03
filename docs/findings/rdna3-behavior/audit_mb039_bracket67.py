"""Audit MB-039 CLOCK=6 and CLOCK=7 listings against full-subgroup baseline.

This checks reported assembly structure, loop register mappings, and raw stamp
progress for retained runs; it does not claim calibrated frequency or uploaded
instruction identity.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from microbench.mechanisms import clock_stamps, explore

REG = re.compile(r"\b[sv]\d+\b")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _clean_lines(text):
    return [line.partition(";")[0].split("//", 1)[0].strip() for line in text.splitlines()]


def compare_loops(baseline_body, clocked_body):
    def inst_lines(body):
        lines = _clean_lines(explore.expand_repetitions(body))
        return [line for line in lines if line and not line.endswith(":")]

    left, right = inst_lines(baseline_body), inst_lines(clocked_body)
    if len(left) != len(right):
        return {"matched": False, "reason": "instruction count differs"}
    forward, reverse = {}, {}
    for i, (x, y) in enumerate(zip(left, right, strict=True)):
        if re.search(r"\b[sv]\[", x + y):
            return {"matched": False, "reason": f"register range unsupported at {i}"}
        if REG.split(x) != REG.split(y):
            return {"matched": False, "reason": f"non-register text differs at {i}"}
        for u, v in zip(REG.findall(x), REG.findall(y), strict=True):
            if u[0] != v[0] or (u in forward and forward[u] != v) or (v in reverse and reverse[v] != u):
                return {"matched": False, "reason": f"inconsistent register mapping at {i}"}
            forward[u], reverse[v] = v, u
    vgpr_renames = {k: v for k, v in forward.items() if k != v and k.startswith("v")}
    sgpr_renames = {k: v for k, v in forward.items() if k != v and k.startswith("s")}
    return {
        "matched": True,
        "instruction_count": len(left),
        "vgpr_renames": vgpr_renames,
        "sgpr_renames": sgpr_renames,
        "zero_vgpr_renames": not vgpr_renames,
    }


def analyze_bracket(text, clock, serial):
    expanded = explore.expand_repetitions(text)
    lines = _clean_lines(expanded)
    cycles = [i for i, line in enumerate(lines) if "s_getreg_b32" in line and "HW_REG_SHADER_CYCLES" in line]
    realtime = [i for i, line in enumerate(lines) if "s_sendmsg_rtn_b64" in line and "REALTIME" in line]
    if len(cycles) != 2 or len(realtime) != 2:
        raise ValueError("expected exactly two cycle and two realtime reads")
    c0, c1 = cycles
    r0, r1 = realtime
    fmas = [i for i, line in enumerate(lines) if re.match(r"v_(?:dual_)?fma(?:c|ak|mk)?_f32\b", line)]
    if len(fmas) != 8:
        raise ValueError(f"expected 8 FMA instructions, found {len(fmas)}")
    loop_first, loop_last = fmas[0], fmas[-1]
    execz = [i for i, line in enumerate(lines) if line.startswith("s_cbranch_execz")]
    cmps_between = [i for i in range(c0 + 1, c1) if re.match(r"v_cmp_\w+_f32", lines[i])]
    adds_after_c1 = [i for i in range(c1 + 1, len(lines)) if "add_f32" in lines[i]]
    stores_after_c1 = [i for i in range(c1 + 1, len(lines)) if lines[i].startswith("buffer_store_")]
    realtime_inside = any(c0 < i < c1 for i in realtime)
    expected_cmps = 2 if serial else 8
    adds_ok = (len(adds_after_c1) == 0) if serial else (len(adds_after_c1) > 0)
    if clock == 6:
        order_ok = r0 < c0 < loop_first <= loop_last < c1 < r1
        execz_before_c0 = any(i < c0 for i in execz)
        execz_between_loop_and_c1 = any(loop_last < i < c1 for i in execz)
        fmas_inside = sum(1 for i in fmas if c0 < i < c1)
        passed = (
            order_ok
            and not realtime_inside
            and execz_before_c0
            and execz_between_loop_and_c1
            and fmas_inside == 8
            and len(cmps_between) == expected_cmps
            and adds_ok
            and len(stores_after_c1) >= 2
        )
    elif clock == 7:
        order_ok = r0 < loop_first <= loop_last < c0 < c1 < r1
        cmps_pre_c0 = [i for i in range(loop_last + 1, c0) if re.match(r"v_cmp_\w+_f32", lines[i])]
        execz_between_loop_and_c0 = any(loop_last < i < c0 for i in execz)
        execz_between_c0_and_c1 = any(c0 < i < c1 for i in execz)
        fmas_inside = sum(1 for i in fmas if c0 < i < c1)
        passed = (
            order_ok
            and not realtime_inside
            and execz_between_loop_and_c0
            and execz_between_c0_and_c1
            and fmas_inside == 0
            and len(cmps_pre_c0) == expected_cmps
            and len(cmps_between) == expected_cmps
            and adds_ok
            and len(stores_after_c1) >= 2
        )
    else:
        raise ValueError(f"unsupported clock mode {clock}")
    return {
        "passed": passed,
        "cycle_lines": [c0 + 1, c1 + 1],
        "realtime_lines": [r0 + 1, r1 + 1],
        "fma_line_span": [loop_first + 1, loop_last + 1],
        "execz_lines": [i + 1 for i in execz],
        "realtime_inside_cycle_bracket": realtime_inside,
        "comparisons_between_c0_c1": len(cmps_between),
        "adds_after_c1": len(adds_after_c1),
        "stores_after_c1": len(stores_after_c1),
    }


def _stamp_summary(run_dir, subgroup):
    raw = (run_dir / "result.json.stamps.0.bin").read_bytes()
    waves = len(raw) // clock_stamps.ROW.size
    dcs, drs = [], []
    for i in range(waves):
        c0, c1, r0lo, r0hi, r1lo, r1hi, width, _ = clock_stamps.ROW.unpack_from(raw, i * clock_stamps.ROW.size)
        if width != subgroup:
            raise ValueError(f"wave {i} width {width} != {subgroup}")
        r0 = r0lo | (r0hi << 32)
        r1 = r1lo | (r1hi << 32)
        if r1 <= r0:
            raise ValueError(f"wave {i} realtime did not advance")
        dcs.append((c1 - c0) & clock_stamps.CYCLE_MASK)
        drs.append(r1 - r0)
    return {"waves": waves, "dc": dcs, "dr": drs, "all_dr_multiple_of_4": all(x % 4 == 0 for x in drs)}


def main():
    baseline_path, twin_path, output = map(Path, sys.argv[1:4])
    baseline = json.loads(baseline_path.read_text())
    twin = json.loads(twin_path.read_text())
    if baseline["ladder"] != "MB-039-full-baseline":
        raise ValueError("incorrect baseline ladder")
    lookup = {(r["slot"], r["value"]): r for r in baseline["results"]}
    gate = explore.definition()["ladders"]["MB-039-full-baseline"]["work_loop_gate"]
    rows = []
    for clock in (6, 7):
        cases = [r for r in twin["rows"] if r["clock"] == clock]
        if len(cases) != 8 or set(lookup) != {(r["slot"], r["serial"]) for r in cases}:
            raise ValueError(f"coverage mismatch for CLOCK={clock}")
        for case in cases:
            base = lookup[case["slot"], case["serial"]]
            if base["identity"]["driver_files"] != case["identity"]["driver_files"]:
                raise ValueError("driver_files mismatch")
            base_dir = Path(base["runs"]["compile"])
            base_val = Path(base["runs"]["validate"])
            twin_dir = Path(case["run_directory"])
            base_asm = (base_dir / "result.json.ir2.txt").read_text(errors="replace")
            twin_asm = (twin_dir / "result.json.ir2.txt").read_text(errors="replace")
            base_loop = explore.work_loop_audit(base_asm, gate)
            twin_loop = explore.work_loop_audit(twin_asm, gate)
            if not (base_loop["passed"] and twin_loop["passed"]):
                raise ValueError("work_loop_gate failed")
            base_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(base_asm)}
            twin_blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(twin_asm)}
            base_body = base_blocks[base_loop["loop_label"]]
            twin_body = twin_blocks[twin_loop["loop_label"]]
            loop_cmp = compare_loops(base_body, twin_body)
            bracket = analyze_bracket(twin_asm, clock, case["serial"])
            subgroup = int(case["slot"].partition("@")[2])
            stamps = _stamp_summary(twin_dir, subgroup)
            rows.append({
                "clock": clock,
                "slot": case["slot"],
                "serial": case["serial"],
                "baseline_binary_sha256": base["identity"]["binary_sha256"],
                "twin_binary_sha256": case["identity"]["binary_sha256"],
                "baseline_assembly_sha256": sha(base_dir / "result.json.ir2.txt"),
                "twin_assembly_sha256": sha(twin_dir / "result.json.ir2.txt"),
                "same_loop_words": explore.code_digest(base_body) == explore.code_digest(twin_body),
                "loop_comparison": loop_cmp,
                "bracket": bracket,
                "stamps": stamps,
                "same_input": sha(base_val / "result.json.input.bin") == sha(twin_dir / "result.json.input.bin"),
                "same_output": sha(base_val / "result.json.output.bin") == sha(twin_dir / "result.json.output.bin"),
            })
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({
            "baseline_sha256": sha(baseline_path),
            "twin_sha256": sha(twin_path),
            "script_sha256": sha(Path(__file__)),
            "rows": rows,
        }, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
