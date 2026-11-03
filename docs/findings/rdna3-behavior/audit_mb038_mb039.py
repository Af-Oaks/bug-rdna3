"""Audit retained MB-038 (addend FMA) and MB-039 (multiplicand FMA) work loops."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def audit_summary(summary_path: Path, expected_ladder: str, expected_pass_by_serial: dict[int, bool]) -> dict:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary["ladder"] != expected_ladder or len(summary["results"]) != 10:
        raise ValueError(f"unexpected ladder or matrix size in {summary_path}")
    gate = explore.definition()["ladders"][expected_ladder]["work_loop_gate"]
    rows = []
    for case in summary["results"]:
        record = json.loads((Path(case["runs"]["compile"]) / "record.json").read_text(encoding="utf-8"))
        assembly_file = Path(next(r["file"] for r in record["raw"]["representations"] if r["name"] == "Assembly"))
        if sha(assembly_file) != case["assembly_sha256"]:
            raise ValueError("assembly hash mismatch")
        assembly = assembly_file.read_text(encoding="utf-8", errors="replace")
        audited = explore.work_loop_audit(assembly, gate)
        expected_pass = expected_pass_by_serial[int(case["value"])]
        if audited != case.get("work_loop") or case.get("work_loop_passed") is not expected_pass:
            raise ValueError(f"work-loop audit mismatch for {expected_ladder} {case['slot']} {case['value']}: {audited}")
        mnemonics = explore.mnemonic_counts(assembly)
        fma_mnemonics = {k: v for k, v in sorted(mnemonics.items()) if "fma" in k}
        rows.append({
            "slot": case["slot"],
            "serial": case["value"],
            "backend": case["backend_representation"],
            "loop_label": audited["loop_label"],
            "fp32_fma_operations": audited["counts"]["fp32_fma"],
            "work_loop_passed": case["work_loop_passed"],
            "broad_signature_passed": case["signature_passed"],
            "vopd_stat": case["statistics"].get("VOPD"),
            "vgprs": case["statistics"].get("VGPRs"),
            "fma_mnemonics": fma_mnemonics,
            "code_sha256": case["code_sha256"],
            "assembly_sha256": sha(assembly_file),
        })
    return {"ladder": expected_ladder, "summary_sha256": sha(summary_path), "rows": rows}


def main(mb038_summary_path, mb039_summary_path, output_path):
    payload = {
        "mb038": audit_summary(Path(mb038_summary_path), "MB-038", {0: True, 1: False}),
        "mb039": audit_summary(Path(mb039_summary_path), "MB-039", {0: True, 1: True}),
    }
    Path(output_path).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
