"""Count FP32 add operations in the retained MB-036 work-loop assemblies."""

import hashlib
import json
import re
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def count_adds(loop):
    count = 0
    previous = 0
    for line in loop.splitlines():
        repeated = re.search(r"\(then repeated (\d+) times?\)", line)
        if repeated:
            count += previous * int(repeated.group(1))
            continue
        code = line.split(";", 1)[0]
        previous = len(re.findall(r"\bv_(?:dual_)?add_f32(?:_e\d+)?\b", code))
        count += previous
    return count


def main(summary_path, output_path):
    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text())
    if summary["ladder"] != "MB-036" or len(summary["results"]) != 10:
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
        if len(matches) != 1:
            raise ValueError(f"missing or ambiguous loop {loop_label}")
        count = count_adds(matches[0])
        if count != 8:
            raise ValueError(f"unexpected FP32 loop operations: {case['slot']} {case['value']}: {count}")
        rows.append({"slot": case["slot"], "serial": case["value"], "loop_label": loop_label,
                     "fp32_add_operations": count, "broad_signature_passed": case["signature_passed"],
                     "assembly_sha256": sha(assembly_file)})
    Path(output_path).write_text(json.dumps({"summary_sha256": sha(summary_path), "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
