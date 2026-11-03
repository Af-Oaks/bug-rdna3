"""CPU regressions for paired timing identity and invalid-sample rejection."""
import numpy as np
import pytest

from benchmark import canary


def test_same_profile_null_keeps_two_distinct_runs(monkeypatch):
    calls = []
    def dispatch(session, profile, tag, cfg):
        calls.append(tag)
        value = 120 if "_x_" in tag else 100
        return {"profile": profile, "reps_ns": [value, value], "artifact_path": tag}
    monkeypatch.setattr(canary, "run_canary_dispatch", dispatch)
    result = canary.run_paired_blocks(None, "stock", "stock", "null", 2,
                                       canary.CanaryConfig(repetitions=2))
    assert result["ratios"] == [1.2, 1.2]
    assert len(set(calls)) == 4
    assert result["block_records"][0]["order"] == ["x", "y"]
    assert result["block_records"][1]["order"] == ["y", "x"]
    assert set(result["block_records"][0]["runs"]) == {"x", "y"}


def test_pair_direction_survives_order_alternation(monkeypatch):
    calls = []
    def dispatch(session, profile, tag, cfg):
        calls.append(profile)
        return {"reps_ns": [80, 80] if profile == "B" else [100, 100]}
    monkeypatch.setattr(canary, "run_canary_dispatch", dispatch)
    result = canary.run_paired_blocks(None, "B", "C", "bc", 2,
                                       canary.CanaryConfig(repetitions=2))
    assert calls == ["B", "C", "C", "B"]
    assert result["ratios"] == [0.8, 0.8]


@pytest.mark.parametrize("values", [[], [0], [-1], [np.nan], [np.inf]])
def test_invalid_ratios_are_not_reported_as_nulls(values):
    with pytest.raises(canary.CanaryError):
        canary.bootstrap_ci(np.array(values))


def test_bootstrap_resamples_whole_ratios():
    assert canary.bootstrap_ci(np.array([0.8, 0.8]), seed=5) == (0.8, 0.8, 0.8)


def test_incomplete_repetition_count_fails(monkeypatch):
    monkeypatch.setattr(canary, "run_canary_dispatch", lambda *a, **k: {"reps_ns": [100]})
    with pytest.raises(canary.CanaryError, match="incomplete"):
        canary.run_paired_blocks(None, "A", "B", "short", 2,
                                canary.CanaryConfig(repetitions=2))


def test_existing_artifact_is_not_overwritten(tmp_path, monkeypatch):
    class Session:
        root = tmp_path
        def subdir(self, name):
            return self.root / name
    existing = tmp_path / "bench/canary/canary_duplicate.json"
    existing.parent.mkdir(parents=True)
    existing.write_text("original evidence")
    monkeypatch.setattr(canary, "canary_binary_path", lambda: tmp_path / "binary")
    monkeypatch.setattr(canary, "default_spv_path", lambda: tmp_path / "shader")
    with pytest.raises(canary.CanaryError, match="overwrite"):
        canary.run_canary_dispatch(Session(), "stock", "duplicate")
    assert existing.read_text() == "original evidence"


def test_plain_lease_does_not_authorize_timing(tmp_path):
    from core import gpuclock

    class Session:
        def subdir(self, name):
            return tmp_path / name

    with gpuclock.lease(tmp_path / "lease"):
        with pytest.raises(canary.CanaryError, match="controlled-clock"):
            canary.run_canary_dispatch(Session(), "stock-wave32", "uncontrolled")


def test_missing_qualification_stops_before_clock_changes(monkeypatch):
    monkeypatch.setattr(canary.gpuclock, "pinned", lambda *a: pytest.fail("pin attempted"))
    with pytest.raises(canary.CanaryError, match="qualification"):
        canary.run_timed_contrast(None, "stock-wave32", "stock-wave32", "aa")


@pytest.fixture
def qualified(tmp_path, monkeypatch):
    import json
    artifact = tmp_path / "raw.json"
    artifact.write_text("{}")
    binary = tmp_path / "binary"
    binary.write_bytes(b"built")
    digest = canary.provenance.sha256_file(binary)
    monkeypatch.setattr(canary, "canary_binary_path", lambda: binary)
    monkeypatch.setattr(canary, "default_spv_path", lambda: binary)
    monkeypatch.setattr(canary, "source_identity", lambda: {"source": "frozen"})
    monkeypatch.setattr(canary, "orchestration_identity", lambda: {"runner": "frozen"})
    q = {"correctness_passed": True, "effect_passed": True,
         "source_identity": {"source": "frozen"}, "orchestration": {"runner": "frozen"},
         "profiles": ["B", "C"], "records": [{
             "artifact_path": str(artifact), "artifact_sha256": canary.provenance.sha256_file(artifact),
             "identity": {"binary_sha256": digest, "spv_sha256": digest, "driver_files": {}}}] * 10}
    path = tmp_path / "qualification.json"
    path.write_text(json.dumps(q))
    return path, artifact


def test_timing_pins_and_restores_with_valid_qualification(qualified, monkeypatch):
    import contextlib
    order = []
    @contextlib.contextmanager
    def pinned(*a):
        order.append("pin")
        try:
            yield {"card": "cardX"}
        finally:
            order.append("restore")
    monkeypatch.setattr(canary.gpuclock, "pinned", pinned)
    def blocks(*a):
        assert canary._TIMING_ACTIVE
        order.append("blocks")
        return {"ratios": [1, 1]}
    monkeypatch.setattr(canary, "run_paired_blocks", blocks)
    result = canary.run_timed_contrast(None, "B", "B", "aa", 2, qualification=qualified[0])
    assert order == ["pin", "blocks", "restore"]
    assert result["clock_control"]["card"] == "cardX"
    assert not canary._TIMING_ACTIVE


def test_changed_evidence_blocks_timing(qualified, monkeypatch):
    qualified[1].write_text("changed")
    monkeypatch.setattr(canary.gpuclock, "pinned", lambda *a: pytest.fail("pin attempted"))
    with pytest.raises(canary.CanaryError, match="raw evidence changed"):
        canary.run_timed_contrast(None, "B", "B", "aa", qualification=qualified[0])


def test_contrast_requires_independent_calibration(qualified, monkeypatch):
    monkeypatch.setattr(canary.gpuclock, "pinned", lambda *a: pytest.fail("pin attempted"))
    with pytest.raises(canary.CanaryError, match="independent A/A"):
        canary.run_timed_contrast(None, "B", "C", "bc", qualification=qualified[0])


@pytest.mark.parametrize("change", [{"iterations": 0}, {"count": 65537},
    {"count": 65536, "iterations": 1048576}, {"control": "zero-work", "mode": "time"}])
def test_invalid_work_or_timed_negative_control_rejected(change):
    with pytest.raises(canary.CanaryError):
        canary.validate_config(canary.CanaryConfig(**change))


@pytest.fixture
def built_runner():
    try:
        return canary.canary_binary_path()
    except canary.CanaryError:
        pytest.skip("source-identified canary build absent; run recorded build first")


def test_cpp_independent_oracle_selftest(built_runner):
    import subprocess
    result = subprocess.run([str(built_runner), "--self-test"], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert "range PASS" in result.stdout


@pytest.mark.parametrize("payload", [b"", b"123", bytes(20)])
def test_cpp_rejects_malformed_spirv_before_vulkan(built_runner, tmp_path, payload):
    import subprocess
    spv, out = tmp_path / "invalid.spv", tmp_path / "result.json"
    spv.write_bytes(payload)
    result = subprocess.run([str(built_runner), "--spv", str(spv), "--out", str(out)],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode != 0
    assert "SPIR-V" in result.stderr
    assert not out.exists()
