"""Audit retained MB-037 FP16 work loops, packing strategies and True16 disassembler lines."""

import hashlib
import json
import re
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(summary_path, output_path):
    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary["ladder"] != "MB-037" or len(summary["results"]) != 10:
        raise ValueError("unexpected ladder or matrix size")
    gate = explore.definition()["ladders"]["MB-037"]["work_loop_gate"]
    rows = []
    for case in summary["results"]:
        record = json.loads((Path(case["runs"]["compile"]) / "record.json").read_text(encoding="utf-8"))
        assembly_file = Path(next(r["file"] for r in record["raw"]["representations"] if r["name"] == "Assembly"))
        if sha(assembly_file) != case["assembly_sha256"]:
            raise ValueError("assembly hash mismatch")
        assembly = assembly_file.read_text(encoding="utf-8", errors="replace")
        audited = explore.work_loop_audit(assembly, gate)
        if audited != case.get("work_loop") or not case.get("work_loop_passed") or audited["counts"] != {"fp16_add": 8}:
            raise ValueError(f"work-loop audit mismatch for {case['slot']} {case['value']}: {audited}")
        mnemonics = explore.mnemonic_counts(assembly)
        fp16_mnemonics = {k: v for k, v in sorted(mnemonics.items()) if "f16" in k}
        disasm_invalid = len(re.findall(r"(?m)^\(invalid instruction\)\s*;\s*[0-9a-fA-F]{8}\b", assembly))
        rows.append({
            "slot": case["slot"],
            "serial": case["value"],
            "backend": case["backend_representation"],
            "loop_label": audited["loop_label"],
            "fp16_add_operations": audited["counts"]["fp16_add"],
            "work_loop_passed": case["work_loop_passed"],
            "broad_signature_passed": case["signature_passed"],
            "fp16_mnemonics": fp16_mnemonics,
            "true16_undisassembled_lines": disasm_invalid,
            "assembly_sha256": sha(assembly_file),
        })
    payload = {"summary_sha256": sha(summary_path), "rows": rows}
    Path(output_path).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
