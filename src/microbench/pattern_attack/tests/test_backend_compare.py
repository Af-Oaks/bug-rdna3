"""Per-owner multi-profile comparison checks using CPU fixtures."""

import json

import pytest

from microbench.pattern_attack import backend_compare, qualify, run, validate


class Session:
    def record_artifact(self, path, **kwargs):
        pass


def test_slots_and_cross_profile_input_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "out")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"cases": {"baseline": {}}}), encoding="utf-8")
    state = {"different": False}

    def qualify_case(session, path, profile, label, wave):
        return {"cases": {"baseline": {"qualified": True,
                    "spv_sha256": "different" if state["different"] and profile == "llvm" else "same",
                    "compiler_identity": {"device_id": 1, "vendor_id": 2}}}}

    def validate_case(session, path, report, profile, label, wave):
        return {"cases": {"baseline": {}}}

    monkeypatch.setattr(qualify, "qualify", qualify_case)
    monkeypatch.setattr(validate, "validate", validate_case)
    result = backend_compare.compare(Session(), manifest, "first", ["aco@32", "llvm@32"])
    assert [arm["qualified"] for arm in result["arms"]] == [1, 1]
    assert [arm["validated"] for arm in result["arms"]] == [1, 1]
    assert result["timing"] == "not run"
    state["different"] = True
    with pytest.raises(run.PatternAttackError, match="SPIR-V differs"):
        backend_compare.compare(Session(), manifest, "second", ["aco@32", "llvm@32"])
    with pytest.raises(run.PatternAttackError, match="must include"):
        backend_compare.compare(Session(), manifest, "third", ["aco", "llvm@32"])


def test_changed_driver_within_arm_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "out")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"cases": {"baseline": {}, "case": {}}}), encoding="utf-8")
    result = {"cases": {"baseline": {"compiler_identity": {"driver": "a"}},
                        "case": {"compiler_identity": {"driver": "b"}}}}
    monkeypatch.setattr(qualify, "qualify", lambda *args: result)
    with pytest.raises(run.PatternAttackError, match="identity changed across cases"):
        backend_compare.compare(Session(), manifest, "changed", ["aco@32", "llvm@32"])
