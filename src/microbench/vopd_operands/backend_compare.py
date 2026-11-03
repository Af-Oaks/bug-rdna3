"""Untimed per-profile qualification of this benchmark's generated cases."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import qualify, run, validate


def _slot(slot: str) -> tuple[str, int]:
    match = re.fullmatch(r"([A-Za-z0-9_-]+)@(32|64)", slot)
    if not match:
        raise run.VopdOperandsError(f"profile slot must include @32 or @64: {slot!r}")
    return match.group(1), int(match.group(2))


def compare(session: Session, manifest_path: Path, label: str, slots: list[str]) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.VopdOperandsError("a fresh simple label is required")
    if len(slots) < 2 or len(set(slots)) != len(slots):
        raise run.VopdOperandsError("comparison needs at least two distinct profile slots")
    profiles = [_slot(slot) for slot in slots]
    if any(wave != 32 for _, wave in profiles):
        raise run.VopdOperandsError("operand signatures require wave32")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "base" not in manifest.get("cases", {}):
        raise run.VopdOperandsError("manifest has no baseline case")
    output_dir = run.artifacts_root() / "backend_compare" / label
    if output_dir.exists():
        raise run.VopdOperandsError(f"refusing to reuse {output_dir}")
    output_dir.mkdir(parents=True)
    arms = []
    for index, (profile, wave) in enumerate(profiles):
        qualification = qualify.qualify(session, manifest_path, profile, wave, f"{label}_p{index}")
        identities = {json.dumps(row["compiler_identity"], sort_keys=True)
                      for row in qualification["cases"].values()}
        if len(identities) != 1:
            raise run.VopdOperandsError(f"{slots[index]}: compiler identity changed across cases")
        qpath = output_dir / f"profile-{index}-qualification.json"
        util.write_json(qpath, qualification)
        session.record_artifact(qpath, kind="vopd_operands_backend_qualification",
                                producer="microbench.vopd_operands.backend_compare")
        validation = validate.validate(session, manifest_path, qpath, profile, f"{label}_p{index}")
        vpath = output_dir / f"profile-{index}-validation.json"
        util.write_json(vpath, validation)
        session.record_artifact(vpath, kind="vopd_operands_backend_validation",
                                producer="microbench.vopd_operands.backend_compare")
        arms.append({"slot": slots[index], "qualification": str(qpath), "validation": str(vpath),
                     "qualification_sha256": provenance.sha256_file(qpath),
                     "validation_sha256": provenance.sha256_file(vpath),
                     "qualified": sum(bool(v["static_qualified"]) for v in qualification["cases"].values()),
                     "validated": len(validation["cases"]), "cases": qualification["cases"]})
    first = arms[0]["cases"]
    for arm in arms[1:]:
        if set(arm["cases"]) != set(first):
            raise run.VopdOperandsError("profile case sets differ")
        for name, row in arm["cases"].items():
            ref = first[name]
            if row["spv_sha256"] != ref["spv_sha256"]:
                raise run.VopdOperandsError(f"{name}: profile SPIR-V differs")
            for key in ("device_id", "vendor_id"):
                if row["compiler_identity"][key] != ref["compiler_identity"][key]:
                    raise run.VopdOperandsError(f"{name}: profile {key} differs")
    result = {"kind": "vopd_operands_backend_comparison", "manifest": str(manifest_path),
              "manifest_sha256": provenance.sha256_file(manifest_path), "slots": slots,
              "timing": "not run", "arms": arms, "source_sha256": provenance.sha256_file(Path(__file__))}
    summary = output_dir / "summary.json"
    util.write_json(summary, result)
    session.record_artifact(summary, kind="vopd_operands_backend_comparison",
                            producer="microbench.vopd_operands.backend_compare")
    return result
