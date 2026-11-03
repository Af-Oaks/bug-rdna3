"""A census interrupted by a shutdown resumes instead of starting over.

This machine was shut down twice during ten-hour A1.1 runs (2026-10-07 21:41 and
2026-10-09 08:34). The tests that matter: a resumed run replays only what is
missing, never duplicates observation rows, refuses to mix two measurement
setups, and repairs an append that a crash interrupted.
"""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from experiment import registry, results, runner


class FakeSession:
    def __init__(self, root, session_id="s1"):
        self.root, self.session_id, self.notes = root, session_id, []

    def subdir(self, name):
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def add_note(self, text):
        self.notes.append(text)

    def record_artifact(self, *args, **kwargs):
        pass


class Shutdown(Exception):
    pass


@pytest.fixture
def harness(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "results_root", lambda: tmp_path / "results")
    monkeypatch.setattr(results, "mesa_commit", lambda: "mesa1")
    monkeypatch.setattr(registry, "definition_identity", lambda exp: {"sha256": {"definition": "d"}})
    monkeypatch.setattr(runner.foz_mod, "replayer_identity", lambda: {"sha256": "bin1"})
    monkeypatch.setattr(runner.foz_mod, "remap_d24_active", lambda cfg: False)
    monkeypatch.setattr(runner.config, "profile_env", lambda *a, **k: {})
    monkeypatch.setattr(runner.config, "load_profile_config", lambda name: None)
    monkeypatch.setattr(runner.fozgraph, "device_limits",
                        lambda env, remap_d24=False: runner.fozgraph.DeviceLimits(frozenset(), frozenset()))
    monkeypatch.setattr(runner, "_game_meta", lambda: {})
    monkeypatch.setattr(runner, "check_null", lambda *a, **k: {"status": "pass", "metrics_moved": []})
    # The 20 GB guard reads the real filesystem; pytest's tmp_path can sit on a
    # small tmpfs (/tmp is 16 GB here), so the harness reports plenty free and
    # the low-disk test overrides it.
    monkeypatch.setattr(runner.shutil, "disk_usage", lambda p: SimpleNamespace(free=1024**4))
    hashes = {g: [f"{g}{i:014d}" for i in range(4)] for g in ("ga", "gb", "gc")}
    monkeypatch.setattr(runner, "_replayable",
                        lambda foz, limits: (set(hashes[foz.name]), set(hashes[foz.name]), {}, set()))
    state = {"replayed": [], "fail_on": None}

    def fake_run_profile(session, arm, label, foz_path, cfg, game, whitelist=None):
        state["replayed"].append(label)
        if game == state["fail_on"]:
            raw = session.subdir("stats") / f"_raw.{label}.csv.3.__tmp.foz"
            raw.write_text("partial")                       # what a killed replay leaves
            raise Shutdown(game)
        out = session.subdir("stats") / f"stats.{label}.csv"
        pd.DataFrame({"pipeline_hash": hashes[game], "stage": "fragment", "vopd": [0, 1, 2, 3],
                      "valu": 5, "vgprs": 24, "subgroup_size": 64}).to_csv(out, index=False)
        return out

    monkeypatch.setattr(runner.stats_mod, "run_profile", fake_run_profile)
    exp = registry.load("A1.1")
    exp.metrics = ["vopd", "valu", "vgprs"]
    session = FakeSession(tmp_path / "session")
    return exp, session, state


def _run(exp, session, **kw):
    cfg = SimpleNamespace(defaults=SimpleNamespace(replay_shader_cache=False, replay_module_cache_mb=0))
    return runner.run(exp, session, games=["ga", "gb", "gc"], foz_for_game=lambda g: _Path(g),
                      cfg=cfg, **kw)


class _Path(str):
    @property
    def name(self):
        return str(self)


def test_a_resumed_run_replays_only_what_is_missing(harness):
    exp, session, state = harness
    state["fail_on"] = "gb"
    with pytest.raises(Shutdown):
        _run(exp, session, run_id="r1")
    manifest = results.load_manifest("A1.1", "r1")
    assert not manifest["finished_at"]
    assert [o["game"] for o in manifest["coverage"]] == ["ga"]

    state["fail_on"], state["replayed"] = None, []
    report = _run(exp, session, resume="r1")
    assert state["replayed"] == ["gb.stock.r2", "gc.stock"]     # ga not replayed; gb under a fresh label
    manifest = results.load_manifest("A1.1", "r1")
    assert manifest["finished_at"] and len(manifest["resumes"]) == 1
    assert [o["game"] for o in manifest["coverage"]] == ["ga", "gb", "gc"]
    obs = pd.read_csv(results.run_dir("A1.1", "r1") / "observations.csv")
    per_game = obs.groupby("game").size()
    assert per_game["ga"] == per_game["gb"] == per_game["gc"]   # no duplicated rows
    assert report.null_check["status"] == "pass"
    summary = pd.read_csv(results.run_dir("A1.1", "r1") / "summary.vopd.csv")
    assert summary["n"].sum() == 12                             # ga counted once, from its table


def test_a_crash_inside_an_append_is_repaired_not_duplicated(harness):
    exp, session, state = harness
    state["fail_on"] = "gb"
    with pytest.raises(Shutdown):
        _run(exp, session, run_id="r2")
    path = results.run_dir("A1.1", "r2") / "manifest.json"
    manifest = json.loads(path.read_text())
    # Simulate dying after ga's rows were appended but before its outcome was saved.
    manifest["pending_append"] = ["ga", "stock"]
    manifest["coverage"] = []
    path.write_text(json.dumps(manifest))
    state["fail_on"], state["replayed"] = None, []
    _run(exp, session, resume="r2")
    assert "ga.stock.r2" not in state["replayed"] and "ga.stock" in state["replayed"]
    obs = pd.read_csv(results.run_dir("A1.1", "r2") / "observations.csv")
    assert obs.groupby("game").size().nunique() == 1
    assert any("removed" in n for n in session.notes)


@pytest.mark.parametrize("change", ["replayer", "mesa", "session", "finished", "gates"])
def test_resume_refuses_to_mix_measurement_setups(harness, monkeypatch, change):
    exp, session, state = harness
    state["fail_on"] = "gb"
    with pytest.raises(Shutdown):
        _run(exp, session, run_id="r3")
    path = results.run_dir("A1.1", "r3") / "manifest.json"
    manifest = json.loads(path.read_text())
    if change == "replayer":
        monkeypatch.setattr(runner.foz_mod, "replayer_identity", lambda: {"sha256": "bin2"})
    elif change == "mesa":
        monkeypatch.setattr(results, "mesa_commit", lambda: "mesa2")
    elif change == "session":
        session = FakeSession(session.root, session_id="other")
    elif change == "finished":
        manifest["finished_at"] = "2026-10-09T00:00:00+00:00"
    elif change == "gates":
        manifest["null_check"] = {}
    path.write_text(json.dumps(manifest))
    state["fail_on"] = None
    with pytest.raises(runner.ResumeError):
        _run(exp, session, resume="r3")


def test_drop_rows_streams_out_one_game_arm(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "results_root", lambda: tmp_path)
    frame = pd.DataFrame({"game": ["a", "a", "b"], "arm": ["x", "y", "x"], "value": [1, 2, 3]})
    results.append("E", "r", frame)
    assert results.drop_rows("E", "r", "a", "x", chunksize=1) == 1
    left = pd.read_csv(results.run_dir("E", "r") / "observations.csv")
    assert left[["game", "arm"]].values.tolist() == [["a", "y"], ["b", "x"]]


def test_iteration_mode_refuses_a_title_without_an_iteration_set(harness):
    exp, session, _state = harness
    with pytest.raises(runner.RunnerError, match="iteration set"):
        _run(exp, session, run_id="r9", iteration=True)


def test_a_run_stops_before_a_title_when_disk_is_low_and_stays_resumable(harness, monkeypatch):
    exp, session, _state = harness
    from types import SimpleNamespace as NS
    monkeypatch.setattr(runner.shutil, "disk_usage", lambda p: NS(free=5 * 1024**3))
    report = _run(exp, session, run_id="r10")
    assert "GB free" in report.aborted and "--resume r10" in report.aborted
    manifest = results.load_manifest("A1.1", "r10")
    assert not manifest["finished_at"] and manifest["coverage"] == []
