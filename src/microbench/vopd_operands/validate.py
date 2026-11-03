"""Exact-output validation of all A1 source variants and negative controls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from core import provenance
from core.session import Session

from . import qualify, run


def validate(session: Session, manifest_path: Path, qualification_path: Path,
             profile: str, label: str) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    qualified = json.loads(qualification_path.read_text(encoding="utf-8"))
    if qualified["manifest_sha256"] != provenance.sha256_file(manifest_path):
        raise run.VopdOperandsError("qualification belongs to another source manifest")
    if qualified["profile"] != profile or qualified["required_subgroup"] != 32:
        raise run.VopdOperandsError("qualification belongs to another profile or wave size")
    rows = {}
    for name, case in sorted(manifest["cases"].items()):
        source = manifest_path.parent / case["source"]
        if provenance.sha256_file(source) != case["sha256"]:
            raise run.VopdOperandsError(f"source changed since qualification: {name}")
        spv = run.variant_spv(session, source, {})
        expected = qualified["cases"][name]
        if provenance.sha256_file(spv) != expected.get("spv_sha256"):
            raise run.VopdOperandsError(f"SPIR-V differs from qualification: {name}")
        result = run.dispatch(session, profile, f"{label}_{name}_validate", spv,
                              count=65, iterations=64, mode="validate", warmup=1,
                              repetitions=2, required_subgroup=32)
        if qualify.code_digest(qualify.final_assembly(result)) != expected.get("code_sha256"):
            raise run.VopdOperandsError(f"executable differs from qualification: {name}")
        if run.compiler_identity(result) != expected.get("compiler_identity"):
            raise run.VopdOperandsError(f"compiler identity differs from qualification: {name}")
        rows[name] = {"oracle_passed": result["oracle_passed"],
                      "readbacks_checked": result["readbacks_checked"],
                      "mismatched_invocations": result["mismatched_invocations"],
                      "actual_wave": result["subgroup_size"],
                      "run_directory": result["run_directory"]}
    base = manifest_path.parent / manifest["cases"]["base"]["source"]
    spv = run.variant_spv(session, base, {})
    for control in ("zero-work", "partial-write", "corrupt-output"):
        run.dispatch(session, profile, f"{label}_negative_{control}", spv,
                     count=65, iterations=64, mode="validate", control=control,
                     warmup=1, repetitions=1, required_subgroup=32)
    return {"schema_version": 1, "profile": profile, "required_subgroup": 32,
            "manifest_sha256": provenance.sha256_file(manifest_path),
            "qualification_sha256": provenance.sha256_file(qualification_path),
            "geometry": {"count": 65, "iterations": 64, "warmup": 1, "repetitions": 2},
            "negative_controls": ["zero-work", "partial-write", "corrupt-output"],
            "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    session = Session.create("microbench", "a1-operand-validate",
                             note="Track A1 exact-output checks and negative controls; no timing")
    report = validate(session, args.manifest, args.qualification, args.profile, args.label)
    out = session.subdir("reports") / "vopd_operands_validation.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind="vopd_operands_validation", producer="vopd_operands.validate")
    session.close()
    print(f"SESSION={session.session_id} VALIDATED={len(report['cases'])} REPORT={out}")


if __name__ == "__main__":
    main()
