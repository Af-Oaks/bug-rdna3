"""Session-aware command owner for the corpus-pattern benchmark."""

from __future__ import annotations

import json
from pathlib import Path

from core import paths
from core.session import Session

from . import explore, generate, qualify, run, spec, validate


def _label(value: str | None) -> str:
    if not value or value.startswith(".") or "/" in value or "\\" in value:
        raise run.PatternAttackError("a fresh simple --label is required")
    return value


def _required(path: Path | None, flag: str) -> Path:
    if path is None or not path.is_file():
        raise run.PatternAttackError(f"{flag} must name an existing file")
    return path


def _report(session: Session, label: str, mode: str, payload: dict) -> Path:
    out = session.subdir("reports") / f"{label}_{mode}.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind=f"pattern_attack_{mode}", producer="tcc microbench pattern-attack")
    return out


def execute(args) -> dict:
    session = Session.load(args.session)
    label = _label(args.label)
    if args.mode == "spec":
        return {"output": str(_report(session, label, "spec", spec.freeze()))}
    if args.mode == "generate":
        source = _required(args.spec, "--spec")
        out_dir = paths.data_dir() / "microbench" / "pattern_attack" / "generated" / label
        result = generate.generate(source, out_dir)
        for path in sorted(out_dir.iterdir()):
            session.record_artifact(path, kind="pattern_attack_generated_source",
                                    producer="tcc microbench pattern-attack")
        return {"manifest": str(out_dir / "manifest.json"), "cases": len(result["cases"])}
    manifest = _required(args.manifest, "--manifest")
    if args.mode == "compare-backends":
        from . import backend_compare

        if not args.profiles:
            raise run.PatternAttackError("compare-backends needs --profiles")
        result = backend_compare.compare(session, manifest, label, [s.strip() for s in args.profiles.split(",")])
        return {"output": str(run.artifacts_root() / "backend_compare" / label / "summary.json"),
                "arms": [{k: a[k] for k in ("slot", "qualified", "validated")} for a in result["arms"]],
                "timing": result["timing"]}
    if args.mode == "qualify":
        result = qualify.qualify(session, manifest, args.profile, label, args.subgroup_size)
        out = _report(session, label, "qualification", result)
        return {"output": str(out), "qualified": sum(x["qualified"] for x in result["cases"].values()),
                "cases": len(result["cases"])}
    if args.mode == "validate":
        source = _required(args.qualification, "--qualification")
        result = validate.validate(session, manifest, source, args.profile, label, args.subgroup_size)
        out = _report(session, label, "validation", result)
        return {"output": str(out), "validated": len(result["cases"])}
    if args.mode == "explore":
        manifest_path = _required(args.manifest, "--manifest")
        reports = {}
        for item in (args.qualifications or "").split(","):
            slot, _, path = item.partition("=")
            reports[slot.strip()] = _required(Path(path.strip()), "--qualifications")
        cases = [c for c in (args.cases or "").split(",") if c]
        result = explore.explore(Session.load(args.session), manifest_path, reports, cases, args.label,
                                 geometries=[g for g in (args.geometries or "full,low").split(",") if g],
                                 blocks=args.blocks)
        return {"output": str(run.artifacts_root() / "explore" / args.label / "summary.json"),
                "claim_level": result["claim_level"], "rows": result["rows"],
                "summary": [{k: r[k] for k in ("geometry", "case", "slot", "vgprs", "physical_wave_capacity",
                                                "median_us_per_dispatch", "reading")}
                            | {"vs_ref": round(r["ratio_vs_reference"]["median"], 4) if r["ratio_vs_reference"] else None,
                               "cycles_vs_baseline": round(r["cycles_ratio_vs_baseline_case"]["median"], 4)
                               if r["cycles_ratio_vs_baseline_case"] else None}
                            for r in result["summary"]]}
    raise run.PatternAttackError(f"unknown mode: {args.mode}")
