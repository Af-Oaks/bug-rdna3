"""Count retained LDS, barrier and wait encodings in qualified MB-044 loops."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    if data["ladder"] != "MB-044":
        raise ValueError("wrong ladder")
    gate = explore.definition()["ladders"]["MB-044"]["work_loop_gate"]
    rows = []
    for item in data["results"]:
        path = Path(item["runs"]["compile"]) / "result.json.ir2.txt"
        if sha(path) != item["assembly_sha256"]:
            raise ValueError(f"assembly changed: {path}")
        asm = path.read_text(errors="replace")
        if explore.code_digest(asm) != item["code_sha256"]:
            raise ValueError(f"code changed: {path}")
        loop = explore.work_loop_audit(asm, gate)
        if not loop["passed"]:
            raise ValueError(f"loop gate failed: {path}")
        blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(asm)}
        counts = explore.mnemonic_counts(blocks[loop["loop_label"]])
        rows.append({"slot": item["slot"], "barrier": item["value"],
                     "assembly_sha256": sha(path), "code_sha256": item["code_sha256"],
                     "loop": loop["loop_label"], "mnemonics": counts,
                     "statistics": item["statistics"]})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary": str(summary), "summary_sha256": sha(summary),
                   "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
