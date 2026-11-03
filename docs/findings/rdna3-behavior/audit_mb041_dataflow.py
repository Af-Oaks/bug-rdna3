"""Trace each loop exp destination to its first subsequent vector read.

This is a bounded textual ISA audit, not a cycle or hardware dependency model.
It rejects overwrites and missing consumers instead of inventing a distance.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from microbench.mechanisms import explore

OP = re.compile(r"^(v_[a-zA-Z0-9_]+)\s+(.*)$")
REG = re.compile(r"\bv(\d+)\b")
EXP = re.compile(r"^v_exp_f32(?:_e\d+)?\s+v(\d+)\s*,")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace(body):
    lines = [x.partition(";")[0].strip() for x in explore.expand_repetitions(body).splitlines()]
    out = []
    for index, line in enumerate(lines):
        exp = EXP.match(line)
        if not exp:
            continue
        target = int(exp.group(1))
        vector_instructions, waits = 0, []
        for next_line in lines[index + 1:]:
            if next_line.startswith("s_waitcnt_depctr"):
                waits.append(next_line)
            parts = next_line.split(" :: ")
            slots = []
            for part in parts:
                op = OP.match(part.strip())
                if not op:
                    continue
                operands = op.group(2).split(",")
                if not operands or "[" in op.group(2):
                    raise ValueError(f"unsupported vector operand: {next_line}")
                dest = REG.fullmatch(operands[0].strip())
                sources = {int(r) for operand in operands[1:] for r in REG.findall(operand)}
                slots.append((int(dest.group(1)) if dest else None, sources))
            if not slots:
                continue
            if any(target in sources for _, sources in slots):
                out.append({"exp": line, "first_vector_read": next_line,
                            "intervening_vector_instructions": vector_instructions,
                            "dependency_waits": waits})
                break
            if any(dst == target for dst, _ in slots):
                raise ValueError(f"exp destination overwritten before read: {next_line}")
            vector_instructions += 1
        else:
            raise ValueError(f"no same-loop consumer for {line}")
    if len(out) != 8:
        raise ValueError(f"expected eight exp instructions, found {len(out)}")
    return out


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    if data["ladder"] != "MB-041":
        raise ValueError("wrong ladder")
    gate = explore.definition()["ladders"]["MB-041"]["work_loop_gate"]
    rows = []
    for item in data["results"]:
        path = Path(item["runs"]["compile"]) / "result.json.ir2.txt"
        if digest(path) != item["assembly_sha256"]:
            raise ValueError(f"assembly changed: {path}")
        asm = path.read_text(errors="replace")
        if explore.code_digest(asm) != item["code_sha256"]:
            raise ValueError(f"code digest mismatch: {path}")
        loop = explore.work_loop_audit(asm, gate)
        if not loop["passed"]:
            raise ValueError(f"loop gate failed: {path}")
        blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(asm)}
        traces = trace(blocks[loop["loop_label"]])
        no_wait = all(t["intervening_vector_instructions"] >= 6 and not t["dependency_waits"]
                      for t in traces)
        close_wait = all(t["intervening_vector_instructions"] < 6 and t["dependency_waits"]
                         for t in traces)
        rows.append({"slot": item["slot"], "order": item["value"],
                     "assembly": str(path), "assembly_sha256": digest(path),
                     "loop": loop["loop_label"], "traces": traces,
                     "no_wait_candidate": no_wait, "close_wait_candidate": close_wait})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary": str(summary), "summary_sha256": digest(summary),
                   "script_sha256": digest(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
