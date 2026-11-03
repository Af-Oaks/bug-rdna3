"""Validate every qualified generated kernel against the independent exact oracle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from core import provenance
from core.session import Session

from . import qualify, run


def validate(session: Session, manifest_path: Path, qualification_path: Path,
             profile: str, label: str, subgroup_size: int = 0) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    qualified = json.loads(qualification_path.read_text(encoding="utf-8"))
    if qualified["manifest_sha256"] != provenance.sha256_file(manifest_path):
        raise run.PatternAttackError("qualification belongs to another manifest")
    if qualified["profile"] != profile:
        raise run.PatternAttackError("qualification belongs to another compiler profile")
    if qualified.get("required_subgroup", 0) != subgroup_size:
        raise run.PatternAttackError("qualification belongs to another subgroup size")
    cases = manifest["cases"]
    rows = {}
    for name, case in sorted(cases.items()):
        if not qualified["cases"][name]["qualified"]:
            continue
        source = manifest_path.parent / case["source"]
        if provenance.sha256_file(source) != case["sha256"]:
            raise run.PatternAttackError(f"source changed since qualification: {name}")
        spv = run.variant_spv(session, source, {})
        expected = qualified["cases"][name]
        if provenance.sha256_file(spv) != expected.get("spv_sha256"):
            raise run.PatternAttackError(f"SPIR-V differs from qualification: {name}")
        result = run.dispatch(session, profile, f"{label}_{name}_validate", spv,
                              count=65, iterations=64, mode="validate", probe_bytes=4096,
                              warmup=1, repetitions=2, required_subgroup=subgroup_size)
        if qualify.machine_code(qualify.final_assembly(result)) != expected.get("code_sha256"):
            raise run.PatternAttackError(f"executable differs from qualification: {name}")
        if run.compiler_identity(result) != expected.get("compiler_identity"):
            raise run.PatternAttackError(f"compiler identity differs from qualification: {name}")
        rows[name] = {"status": result["status"], "oracle_passed": result["oracle_passed"],
                      "readbacks_checked": result["readbacks_checked"],
                      "subgroup_size": result["subgroup_size"],
                      "run_directory": result["run_directory"]}
    if "baseline" not in rows:
        raise run.PatternAttackError("qualified baseline missing")
    baseline_source = manifest_path.parent / cases["baseline"]["source"]
    baseline_spv = run.variant_spv(session, baseline_source, {})
    for control in ("zero-work", "partial-write", "corrupt-output"):
        run.dispatch(session, profile, f"{label}_negative_{control}", baseline_spv,
                     count=65, iterations=64, mode="validate", control=control,
                     probe_bytes=0, warmup=1, repetitions=1,
                     required_subgroup=subgroup_size)
    return {"schema_version": 1, "profile": profile, "required_subgroup": subgroup_size,
            "manifest_sha256": provenance.sha256_file(manifest_path),
            "qualification_sha256": provenance.sha256_file(qualification_path),
            "geometry": {"count": 65, "iterations": 64, "warmup": 1, "repetitions": 2},
            "negative_controls": ["zero-work", "partial-write", "corrupt-output"],
            "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--profile", default="stock-wave32")
    parser.add_argument("--subgroup-size", type=int, choices=(32, 64), default=0)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    session = Session.create("microbench", "pattern-attack-validate",
                             note="Track A exact-output validation and negative controls; no timing")
    report = validate(session, args.manifest, args.qualification, args.profile, args.label,
                      args.subgroup_size)
    out = session.subdir("reports") / "pattern_attack_validation.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind="pattern_attack_validation", producer="pattern_attack.validate")
    session.close()
    print(f"SESSION={session.session_id} VALIDATED={len(report['cases'])} REPORT={out}")


if __name__ == "__main__":
    main()
