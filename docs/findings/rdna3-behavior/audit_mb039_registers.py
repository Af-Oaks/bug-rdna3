"""Check consistent physical-register renaming within reported MB-039 loop blocks.

This is not a proof of preheader values, loop exits, encoding neutrality, or
runtime uploaded code identity. Unsupported register ranges fail closed.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from microbench.mechanisms import explore

REG = re.compile(r"\b[sv]\d+\b")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(a, b):
    def lines(body):
        result = [line.partition(";")[0].strip() for line in explore.expand_repetitions(body).splitlines()]
        return [line for line in result if line and not line.endswith(":")]

    left, right = lines(a), lines(b)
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
    return {"matched": True, "instruction_count": len(left), "mapping": forward}


def main():
    baseline_path, twin_path, output = map(Path, sys.argv[1:4])
    baseline, twin = (json.loads(p.read_text()) for p in (baseline_path, twin_path))
    if baseline["ladder"] != "MB-039-guard-baseline":
        raise ValueError("wrong baseline")
    entries = {(r["slot"], r["value"]): r for r in baseline["results"]}
    twins = [r for r in twin["rows"] if r["clock"] == 1]
    if len(entries) != 8 or len(twins) != 8 or set(entries) != {(r["slot"], r["serial"]) for r in twins}:
        raise ValueError("coverage mismatch")
    gate = explore.definition()["ladders"]["MB-039-guard-baseline"]["work_loop_gate"]
    rows = []
    for t in twins:
        b = entries[t["slot"], t["serial"]]
        paths = [Path(b["runs"]["compile"]) / "result.json.ir2.txt",
                 Path(t["run_directory"]) / "result.json.ir2.txt"]
        bodies = []
        for p in paths:
            asm = p.read_text(errors="replace")
            result = explore.work_loop_audit(asm, gate)
            if not result["passed"]:
                raise ValueError("work loop gate failed")
            bodies.append(next(m.group(2) for m in explore._BLOCK.finditer(asm)
                               if m.group(1) == result["loop_label"]))
        rows.append({"slot": t["slot"], "serial": t["serial"],
                     "assembly_sha256": [digest(p) for p in paths], **compare(*bodies)})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"baseline_sha256": digest(baseline_path), "twin_sha256": digest(twin_path),
                   "script_sha256": digest(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
