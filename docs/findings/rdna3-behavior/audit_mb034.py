"""Audit work-loop integer updates, separate from the broad signature gate."""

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
    if summary["ladder"] != "MB-034" or len(summary["results"]) != 8:
        raise ValueError("unexpected ladder/matrix")
    rows = []
    for case in summary["results"]:
        record = json.loads((Path(case["runs"]["compile"]) / "record.json").read_text())
        assembly_file = Path(next(r["file"] for r in record["raw"]["representations"] if r["name"] == "Assembly"))
        if sha(assembly_file) != case["assembly_sha256"]:
            raise ValueError("assembly hash mismatch")
        assembly = assembly_file.read_text(errors="replace")
        loop_label = "BB4" if case["backend_representation"] == "aco" else "BB0_2"
        pattern = rf"(?m)^{loop_label}:\s*\n(.*?)(?=^BB\w+:)"
        matches = re.findall(pattern, assembly, flags=re.S)
        if len(matches) != 1:
            raise ValueError(f"missing or ambiguous work loop {loop_label}")
        loop = matches[0]
        instructions = [line.strip() for line in loop.splitlines()
                        if re.match(r"\s*v_(?:mul_lo_u32|mad_u64_u32)\b", line)]
        if any("repeated" in line for line in loop.splitlines() if "mul" in line or "mad" in line):
            raise ValueError("repeated instruction annotation needs manual analysis")
        rows.append({"slot": case["slot"], "serial": case["value"], "loop_label": loop_label,
                     "integer_multiply_instructions": instructions, "count": len(instructions),
                     "expected_count": 4, "matched_update_gate": len(instructions) == 4,
                     "broad_signature_passed": case["signature_passed"], "assembly_sha256": sha(assembly_file)})
    if sorted((r["serial"], r["count"]) for r in rows) != [(0, 4)] * 4 + [(1, 1)] * 4:
        raise ValueError("unexpected loop count; inspect before interpreting")
    Path(output_path).write_text(json.dumps({"summary_sha256": sha(summary_path), "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
