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


def test_dispatch_drops_per_child_flock_when_run_wide_lease_is_held(tmp_path, monkeypatch):
    from core import gpuclock
    seen = {}

    class Res:
        returncode = 1

    def fake_run(session, step, argv, env=None, timeout=None):
        seen["argv"] = argv
        return Res()

    class Session:
        root = tmp_path

        def subdir(self, name):
            return tmp_path / name

    monkeypatch.setattr(canary, "canary_binary_path", lambda: tmp_path / "tcc-canary")
    monkeypatch.setattr(canary, "default_spv_path", lambda: tmp_path / "c.spv")
    monkeypatch.setattr(canary.config, "load_profile_config", lambda name: object())
    monkeypatch.setattr(canary.config, "profile_env", lambda *a, **k: {})
    monkeypatch.setattr(canary.provenance, "run_recorded", fake_run)
    monkeypatch.setattr(canary, "read_gpu_sensors", lambda: {})
    with pytest.raises(canary.CanaryError):
        canary.run_canary_dispatch(Session(), "stock", "solo")
    assert seen["argv"][0] == "flock"
    with gpuclock.lease(tmp_path / "lease"):
        with pytest.raises(canary.CanaryError):
            canary.run_canary_dispatch(Session(), "stock", "leased")
    assert seen["argv"][0].endswith("tcc-canary")


def test_timed_contrast_pins_around_blocks_and_records_clocks(monkeypatch):
    import contextlib

    from core import gpuclock
    order = []

    @contextlib.contextmanager
    def fake_pinned(session, dev=None, level="profile_peak", lease_file=None):
        order.append("pin")
        yield {"card": "cardX", "pinned": {"level": level}}
        order.append("restore")

    monkeypatch.setattr(gpuclock, "pinned", fake_pinned)
    monkeypatch.setattr(canary, "run_paired_blocks",
                        lambda *a, **k: (order.append("blocks") or {"ratios": [1.0, 1.0]}))
    result = canary.run_timed_contrast(None, "stock", "stock", "calibration_AA", 2)
    assert order == ["pin", "blocks", "restore"]
    assert result["clock_control"]["card"] == "cardX"
