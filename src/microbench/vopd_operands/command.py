"""Session-aware Track A1 fixture command owner."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import paths
from core.session import Session

from . import audit, explore, generate, qualify, run, validate


def _required(path: Path | None, flag: str) -> Path:
    if path is None or not path.is_file():
        raise run.VopdOperandsError(f"{flag} must name an existing file")
    return path


def _report(session: Session, label: str, kind: str, result: dict) -> Path:
    out = session.subdir("reports") / f"{label}_{kind}.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind=f"vopd_operands_{kind}", producer="tcc microbench vopd-operands")
    return out


def execute(args) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.label):
        raise audit.OperandAuditError("a fresh simple --label is required")
    session = Session.load(args.session)
    if args.mode == "audit-fixtures":
        result = audit.audit()
        out = _report(session, args.label, "fixtures", result)
        return {"output": str(out), "fixtures": len(result["cases"]),
                "scope": "fixed-register predictions only"}
    if args.mode == "generate":
        out_dir = paths.data_dir() / "microbench" / "vopd_operands" / "generated" / args.label
        manifest = generate.generate(out_dir)
        for path in sorted(out_dir.iterdir()):
            session.record_artifact(path, kind="vopd_operands_generated_source",
                                    producer="tcc microbench vopd-operands")
        return {"manifest": str(out_dir / "manifest.json"), "cases": len(manifest["cases"])}
    if args.mode == "bank-probe":
        from . import probe_bank

        if not args.profiles:
            raise run.VopdOperandsError("bank-probe needs --profiles")
        result = probe_bank.compare_matrix(session, args.label,
                                           [s.strip() for s in args.profiles.split(",")])
        return {"output": str(run.artifacts_root() / "bank_probe" / args.label / "summary.json"),
                "arms": [{k: a[k] for k in ("slot", "qualified_normal", "validated_normal", "fault_rejected")}
                         for a in result["arms"]],
                "timing": result["timing"]}
    manifest_path = _required(args.manifest, "--manifest")
    if args.mode == "compare-backends":
        from . import backend_compare

        if not args.profiles:
            raise run.VopdOperandsError("compare-backends needs --profiles")
        result = backend_compare.compare(session, manifest_path, args.label,
                                         [s.strip() for s in args.profiles.split(",")])
        return {"output": str(run.artifacts_root() / "backend_compare" / args.label / "summary.json"),
                "arms": [{k: a[k] for k in ("slot", "qualified", "validated")} for a in result["arms"]],
                "timing": result["timing"]}
    if args.mode == "qualify":
        result = qualify.qualify(session, manifest_path, args.profile, args.subgroup_size, args.label)
        out = _report(session, args.label, "qualification", result)
        return {"output": str(out), "qualified": sum(x["static_qualified"] for x in result["cases"].values()),
                "cases": len(result["cases"])}
    if args.mode == "validate":
        qualification_path = _required(args.qualification, "--qualification")
        result = validate.validate(session, manifest_path, qualification_path, args.profile, args.label)
        out = _report(session, args.label, "validation", result)
        return {"output": str(out), "validated": len(result["cases"])}
    if args.mode == "explore":
        reports = {}
        for item in (args.qualifications or "").split(","):
            profile, _, path = item.partition("=")
            reports[profile.strip()] = _required(Path(path.strip()), "--qualifications")
        cases = [c for c in (args.cases or "").split(",") if c]
        result = explore.explore(session, manifest_path, reports, cases, args.label,
                                 geometries=[g for g in (args.geometries or "full,low").split(",") if g],
                                 blocks=args.blocks)
        return {"output": str(run.artifacts_root() / "explore" / args.label / "summary.json"),
                "claim_level": result["claim_level"], "rows": result["rows"],
                "summary": [{k: r[k] for k in ("geometry", "case", "slot", "vopd", "median_us_per_dispatch", "reading")}
                            | {"vs_ref": round(r["ratio_vs_reference"]["median"], 4) if r["ratio_vs_reference"] else None,
                               "cycles_vs_base": round(r["cycles_ratio_vs_baseline_case"]["median"], 4)
                               if r["cycles_ratio_vs_baseline_case"] else None}
                            for r in result["summary"]]}
    raise run.VopdOperandsError(f"unknown mode: {args.mode}")
