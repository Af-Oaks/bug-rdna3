"""Audit retained VOPD shared-source bank conflict and bank-nudge remedy matrix."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.vopd_operands import probe_bank


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(summary_path_str, output_path_str):
    summary_path = Path(summary_path_str)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary.get("kind") != "vopd_operands_bank_probe_matrix" or len(summary.get("arms", [])) != 3:
        raise ValueError(f"unexpected bank probe summary in {summary_path}")
    rows = []
    for arm in summary["arms"]:
        slot = arm["slot"]
        profile = arm["profile"]
        if arm["qualified_normal"] != 4 or arm["validated_normal"] != 4 or arm["fault_rejected"] is not True:
            raise ValueError(f"{slot} did not qualify/validate all 4 normal variants and reject bank1_fault")
        for name in probe_bank.BANK_VARIANTS:
            case = arm["cases"][name]
            source = Path(case["source"])
            if sha(source) != case["source_sha256"]:
                raise ValueError(f"source hash mismatch for {name}")
            failures = probe_bank.evaluate_bank_gates(name, case["backend"], profile, case)
            if failures != case["gate_failures"] or failures:
                raise ValueError(f"gate failure mismatch for {slot} {name}: {failures}")
            wl = case["work_loop"]
            val = case["validation"]
            rows.append({
                "slot": slot,
                "variant": name,
                "backend": case["backend"],
                "loop_label": wl["loop_label"],
                "scalar_fp32_adds": wl["scalar_fp32_adds"],
                "work_loop_passed": wl["passed"],
                "loop_vopd": wl["vopd"],
                "loop_bank_conflict": wl["bank_conflict"],
                "loop_would_pair_with_swap": wl["would_pair_with_swap"],
                "step_vgprs": wl["step_vgprs"],
                "step_banks": wl["step_banks"],
                "shader_vopd": case["vopd"],
                "vopd_stat": case["vopd_statistic"],
                "vgprs": case["vgprs"],
                "instructions": case["instructions"],
                "oracle_passed": val["oracle_passed"],
                "mismatched_invocations": val["mismatched_invocations"],
                "source_sha256": case["source_sha256"],
                "spv_sha256": case["spv_sha256"],
                "code_sha256": case["code_sha256"],
            })
    payload = {
        "label": summary["label"],
        "summary_sha256": sha(summary_path),
        "probe_bank_sha256": summary["source_sha256"],
        "rows": rows,
    }
    Path(output_path_str).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
