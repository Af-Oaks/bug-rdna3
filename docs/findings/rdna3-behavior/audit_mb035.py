"""Count retained nonlinear work-loop operations in MB-035's recorded matrix."""

import hashlib
import json
import re
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(summary_path, output_path):
    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text())
    if summary["ladder"] != "MB-035" or len(summary["results"]) != 8:
        raise ValueError("unexpected ladder/matrix")
    rows = []
    for case in summary["results"]:
        record = json.loads((Path(case["runs"]["compile"]) / "record.json").read_text())
        assembly_file = Path(next(r["file"] for r in record["raw"]["representations"] if r["name"] == "Assembly"))
        if sha(assembly_file) != case["assembly_sha256"]:
            raise ValueError("assembly hash mismatch")
        assembly = assembly_file.read_text(errors="replace")
        loop_label = "BB4" if case["backend_representation"] == "aco" else "BB0_2"
        matches = re.findall(rf"(?m)^{loop_label}:\s*\n(.*?)(?=^BB\w+:)", assembly, flags=re.S)
        if len(matches) != 1 or "(then repeated" in matches[0]:
            raise ValueError(f"missing, ambiguous or compressed work loop {loop_label}")
        loop = matches[0]
        patterns = {"multiply": r"^\s*v_(?:mul_lo_u32|mad_u64_u32)\b",
                    "shift": r"^\s*v_lshrrev_b32\w*\b", "xor": r"^\s*v_xor_b32\w*\b"}
        counts = {key: len(re.findall(pattern, loop, flags=re.M)) for key, pattern in patterns.items()}
        if counts != {"multiply": 4, "shift": 4, "xor": 4}:
            raise ValueError(f"unexpected work-loop count: {case['slot']} {case['value']}: {counts}")
        rows.append({"slot": case["slot"], "serial": case["value"], "loop_label": loop_label,
                     "counts": counts, "assembly_sha256": sha(assembly_file)})
    Path(output_path).write_text(json.dumps({"summary_sha256": sha(summary_path), "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
