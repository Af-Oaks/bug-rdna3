"""Audit dependency waits in the qualified MB-040 work loop."""

import hashlib
import json
import re
import sys
from pathlib import Path

from microbench.mechanisms import explore


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    if data["ladder"] != "MB-040":
        raise ValueError("wrong ladder")
    gate = explore.definition()["ladders"]["MB-040"]["work_loop_gate"]
    rows = []
    for item in data["results"]:
        assembly = Path(item["runs"]["compile"]) / "result.json.ir2.txt"
        if digest(assembly) != item["assembly_sha256"]:
            raise ValueError(f"assembly changed: {assembly}")
        text = assembly.read_text(errors="replace")
        if explore.code_digest(text) != item["code_sha256"]:
            raise ValueError(f"code changed: {assembly}")
        loop = explore.work_loop_audit(text, gate)
        if not loop["passed"]:
            raise ValueError(f"work loop gate failed: {assembly}")
        blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(text)}
        lines = explore.expand_repetitions(blocks[loop["loop_label"]]).splitlines()
        values = []
        for line in lines:
            if re.match(r"\s*s_waitcnt_depctr\b", line):
                encoding = re.search(r";\s*bf88([0-9a-fA-F]{4})\b", line, re.I)
                if not encoding:
                    raise ValueError(f"missing dependency-wait encoding: {line}")
                values.append(int(encoding.group(1), 16))
        rows.append({"slot": item["slot"], "order": item["value"],
                     "assembly": str(assembly), "assembly_sha256": digest(assembly),
                     "loop_label": loop["loop_label"], "depctr_total": len(values),
                     "va_vdst_zero": sum((x >> 12) & 15 == 0 for x in values),
                     "immediates": [hex(x) for x in values], "work_loop": loop})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary": str(summary), "summary_sha256": digest(summary),
                   "script_sha256": digest(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
