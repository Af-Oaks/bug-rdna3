"""Check this benchmark owner's shader cache with the actual compiler and validator."""

import json
import shutil
from pathlib import Path

import pytest

from core import provenance
from microbench.pattern_attack import explore, qualify, run, validate


class Session:
    def __init__(self, root: Path):
        self.root = root

    def subdir(self, name: str) -> Path:
        return self.root / name

    def record_step(self, step, argv, returncode, **extra):
        pass


@pytest.mark.skipif(not shutil.which("glslangValidator") or not shutil.which("spirv-val"), reason="shader tools absent")
def test_cache_distinguishes_target_compiler_and_detects_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "artifacts")
    source = tmp_path / "kernel.comp"
    source.write_text("#version 450\nlayout(local_size_x = 1) in;\nvoid main() {}\n", encoding="utf-8")
    session = Session(tmp_path)
    first = run.variant_spv(session, source, {}, "vulkan1.0")
    assert run.variant_spv(session, source, {}, "vulkan1.0") == first
    assert run.variant_spv(session, source, {}, "vulkan1.1") != first
    assert run.variant_spv(session, source, {"VALUE": 1}, "vulkan1.0") != first

    original_which = shutil.which
    compiler = Path(original_which("glslangValidator")).resolve()
    wrapper = tmp_path / "other-glslang"
    wrapper.write_text(f'#!/bin/sh\nexec "{compiler}" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    monkeypatch.setattr(shutil, "which", lambda name: str(wrapper) if name == "glslangValidator" else original_which(name))
    other = run.variant_spv(session, source, {}, "vulkan1.0")
    assert other != first
    wrapper.write_text(f'#!/bin/sh\n# changed binary\nexec "{compiler}" "$@"\n', encoding="utf-8")
    assert run.variant_spv(session, source, {}, "vulkan1.0") != other
    wrapper.write_text(f'#!/bin/sh\nexec "{compiler}" "$@"\n', encoding="utf-8")
    record = other.with_suffix(".json")
    data = json.loads(record.read_text(encoding="utf-8"))
    data["identity"]["target_env"] = "vulkan1.1"
    record.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(run.PatternAttackError, match="identity or artifact"):
        run.variant_spv(session, source, {}, "vulkan1.0")


def test_cache_requires_both_tools(tmp_path, monkeypatch):
    source = tmp_path / "kernel.comp"
    source.write_text("void main() {}", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(run.PatternAttackError, match="glslangValidator and spirv-val"):
        run.variant_spv(Session(tmp_path), source, {})


def test_exploration_checks_each_profile_spirv_before_sizing(tmp_path):
    spv = tmp_path / "test.spv"
    spv.write_bytes(b"correct")
    good = {"cases": {"case": {"spv_sha256": provenance.sha256_file(spv), "compiler_identity": {"driver": "A"}}}}
    bad = {"cases": {"case": {"spv_sha256": "wrong"}}}
    explore._check_spvs({"case": spv}, {"first": good, "second": good})
    with pytest.raises(run.PatternAttackError, match="second case: SPIR-V differs"):
        explore._check_spvs({"case": spv}, {"first": good, "second": bad})
    with pytest.raises(run.PatternAttackError, match="lacks compiler identity"):
        explore._check_spvs({"case": spv}, {"old": {"cases": {"case": {"spv_sha256": provenance.sha256_file(spv)}}}})


def test_timed_dispatch_rejects_changed_driver_before_returning_samples(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "dispatch", lambda *args, **kwargs: {})
    monkeypatch.setattr(run, "compiler_identity", lambda data: {"driver": "changed"})
    monkeypatch.setattr(qualify, "final_assembly", lambda data: "assembly")
    monkeypatch.setattr(qualify, "machine_code", lambda data: "same")
    with pytest.raises(run.PatternAttackError, match="compiler identity differs"):
        explore._timed(None, "label", "stock@32", "case", tmp_path / "case.spv",
                       "full", 1, 0, None, {"compiler_identity": {"driver": "qualified"}, "code_sha256": "same"})


@pytest.mark.parametrize("mismatch", ["spirv", "executable", "compiler"])
def test_validation_rejects_changed_qualified_artifact(tmp_path, monkeypatch, mismatch):
    source = tmp_path / "kernel.comp"
    source.write_text("source", encoding="utf-8")
    spv = tmp_path / "kernel.spv"
    spv.write_bytes(b"spirv")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"cases": {"baseline": {
        "source": source.name, "sha256": provenance.sha256_file(source)
    }}}), encoding="utf-8")
    report = tmp_path / "qualification.json"
    report.write_text(json.dumps({
        "manifest_sha256": provenance.sha256_file(manifest),
        "profile": "stock-wave32", "required_subgroup": 32,
        "cases": {"baseline": {
            "qualified": True, "static_qualified": True,
            "spv_sha256": "wrong" if mismatch == "spirv" else provenance.sha256_file(spv),
            "code_sha256": "qualified-code", "compiler_identity": {"driver": "qualified"}
        }}
    }), encoding="utf-8")
    called = []
    monkeypatch.setattr(run, "variant_spv", lambda *args: spv)
    monkeypatch.setattr(run, "dispatch", lambda *args, **kwargs: called.append(True) or {})
    monkeypatch.setattr(qualify, "final_assembly", lambda result: "assembly")
    monkeypatch.setattr(qualify, "machine_code",
                        lambda assembly: "different-code" if mismatch == "executable" else "qualified-code")
    monkeypatch.setattr(run, "compiler_identity", lambda result: {"driver": "changed"})
    message = {"spirv": "SPIR-V differs", "executable": "executable differs", "compiler": "compiler identity differs"}
    with pytest.raises(run.PatternAttackError, match=message[mismatch]):
        validate.validate(Session(tmp_path), manifest, report, "stock-wave32", "case", subgroup_size=32)
    assert bool(called) == (mismatch != "spirv")
