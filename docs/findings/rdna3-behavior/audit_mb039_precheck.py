"""Trace listed FMA destinations through simple moves to the first mask update.

Restricted to the retained CLOCK=4 listings; this is not a complete CFG or
hardware-execution model. Unknown operations and incomplete masks fail closed.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

VECTOR = re.compile(r"\bv\d+\b")
SCALAR = re.compile(r"s\[\d+:\d+\]|\bs\d+\b|\bvcc(?:_lo|_hi)?\b")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace(text, serial):
    lines = [line.partition(";")[0].strip() for line in text.splitlines()]
    reads = [i for i, line in enumerate(lines) if "s_getreg_b32" in line and "HW_REG_SHADER_CYCLES" in line]
    if len(reads) != 2:
        raise ValueError("expected two cycle reads")
    start = reads[0]
    fmas = [(i, re.match(r"v_fma_f32\s+(v\d+),", line)) for i, line in enumerate(lines[:start])]
    fmas = [(i, m.group(1)) for i, m in fmas if m]
    if len(fmas) != 8:
        raise ValueError("expected eight FMA encodings")
    origins = {reg for _, reg in fmas}
    if len(origins) != (2 if serial else 8):
        raise ValueError("unexpected distinct FMA destinations")
    aliases = {reg: {reg} for reg in origins}
    scalar = {}
    compared = set()
    mask = None
    for line in lines[fmas[-1][0] + 1:start]:
        if re.match(r"v_cmp_le_f32", line):
            vector = VECTOR.findall(line)
            destination = SCALAR.findall(line)
            if len(vector) != 1 or not destination or vector[0] not in aliases:
                raise ValueError(f"unresolved result comparison: {line}")
            value = aliases[vector[0]]
            compared |= value
            scalar[destination[0]] = set(value)
            continue
        if re.match(r"s_and_b(?:32|64)\b", line):
            regs = SCALAR.findall(line)
            if len(regs) != 3:
                raise ValueError(f"unrecognized scalar AND: {line}")
            scalar[regs[0]] = scalar.get(regs[1], set()) | scalar.get(regs[2], set())
            continue
        if re.match(r"s_and_saveexec_b(?:32|64)\b", line):
            regs = SCALAR.findall(line)
            if len(regs) != 2:
                raise ValueError(f"unrecognized mask update: {line}")
            mask = scalar.get(regs[1], set())
            continue
        moves = list(re.finditer(r"v_(?:dual_)?mov_b32(?:_e\d+)?\s+(v\d+),\s*(v\d+|0)\b", line))
        if moves:
            before = dict(aliases)
            for move in moves:
                dst, src = move.groups()
                aliases[dst] = before.get(src, set())
            continue
        if re.match(r"v_(?!cmp_)\w+\s+v\d+,", line):
            raise ValueError(f"unsupported vector write: {line}")
    if compared != origins or mask != origins:
        raise ValueError(f"incomplete result/mask coverage: expected {origins}, compared {compared}, mask {mask}")
    return {"fma_destinations": sorted(origins), "compared_origins": sorted(compared),
            "mask_origins": sorted(mask)}


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    cases = [r for r in data["rows"] if r["clock"] == 4]
    if len(cases) != 8 or len({(r["slot"], r["serial"]) for r in cases}) != 8:
        raise ValueError("expected eight distinct control cases")
    rows = []
    for case in cases:
        assembly = Path(case["run_directory"]) / "result.json.ir2.txt"
        try:
            result = {"matched": True, **trace(assembly.read_text(errors="replace"), case["serial"])}
        except ValueError as error:
            result = {"matched": False, "reason": str(error)}
        rows.append({"slot": case["slot"], "serial": case["serial"], "assembly_sha256": sha(assembly), **result})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary_sha256": sha(summary), "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
