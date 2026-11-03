"""Coverage is measured against replayable pipelines, and provenance follows the title.

Both regressions come from 2026-10-06: the join gate passed at 100% while most
of a title was never replayed, and experiment sweeps labelled every row
steam_precache because provenance was looked up under the session's game.
"""
import json
from types import SimpleNamespace

import pandas as pd

from experiment import runner
from shader_extractor import foz


def test_hashes_compare_in_one_spelling():
    assert foz.normalize_hash("0x00AB12") == "000000000000ab12"
    assert foz.normalize_hash("0002f39cd919caff") == "0002f39cd919caff"


def test_payload_hashes_exclude_hash_only_whitelist_entries(monkeypatch):
    listing = {
        "6": "001264dac8c02142 464 compressed bytes, 976 uncompressed bytes\n"
             "0095feef7d1f2698 16 compressed bytes, 0 uncompressed bytes\n"
             "Total size (compressed): 480 bytes.\n"
             "Total size (uncompressed): 976 bytes.\n",
        "7": "00000000000000aa 30 compressed bytes, 90 uncompressed bytes\n",
        "9": "",
    }
    # run_tool returns a CompletedProcess; an earlier version of this test returned
    # a bare string, matched a bug in the code, and the real sweep crashed on it.
    monkeypatch.setattr(foz, "run_tool",
                        lambda name, args: SimpleNamespace(stdout=listing[args[2]]))
    assert foz.payload_pipeline_hashes("x.foz") == {"001264dac8c02142", "00000000000000aa"}


def _outcome():
    return runner.ArmOutcome(game="g", arm="b")


def test_coverage_counts_distinct_replayed_pipelines_against_the_payload():
    payload = {f"{i:016x}" for i in range(100)}
    # 95 pipelines replayed, each with two stages; one hash outside the payload.
    rows = [{"pipeline_hash": f"{i:016x}", "stage": s} for i in range(95) for s in ("vs", "ps")]
    rows.append({"pipeline_hash": "ffffffffffffffff", "stage": "cs"})
    outcome = _outcome()
    runner._measure_coverage(outcome, pd.DataFrame(rows), payload, payload, 0.90)
    assert outcome.replayed_pipelines == 95 and outcome.payload_pipelines == 100
    assert outcome.pipeline_coverage == 0.95 and outcome.coverage_status == "pass"


def test_coverage_below_the_floor_fails():
    payload = {f"{i:016x}" for i in range(100)}
    rows = [{"pipeline_hash": f"{i:016x}", "stage": "vs"} for i in range(3)]
    outcome = _outcome()
    runner._measure_coverage(outcome, pd.DataFrame(rows), payload, payload, 0.90)
    assert outcome.pipeline_coverage == 0.03 and outcome.coverage_status == "fail"


def test_an_empty_denominator_cannot_pass():
    outcome = _outcome()
    runner._measure_coverage(outcome, pd.DataFrame({"pipeline_hash": ["a"], "stage": ["vs"]}),
                             set(), set(), 0.90)
    assert outcome.coverage_status == "fail"


def test_the_gate_divides_by_device_eligible_pipelines_and_keeps_raw():
    """cs2's shape: half the payload cannot be built on this GPU at all."""
    payload = {f"{i:016x}" for i in range(200)}
    eligible = {f"{i:016x}" for i in range(100)}
    rows = [{"pipeline_hash": f"{i:016x}", "stage": "vs"} for i in range(99)]
    outcome = _outcome()
    runner._measure_coverage(outcome, pd.DataFrame(rows), payload, eligible, 0.90)
    assert outcome.pipeline_coverage == 0.495
    assert outcome.eligible_coverage == 0.99 and outcome.coverage_status == "pass"


def test_replaying_ineligible_pipelines_cannot_lift_eligible_coverage():
    """Hits outside the eligible set count for raw coverage only."""
    payload = {f"{i:016x}" for i in range(200)}
    eligible = {f"{i:016x}" for i in range(100)}
    rows = [{"pipeline_hash": f"{i:016x}", "stage": "vs"} for i in range(50, 200)]
    outcome = _outcome()
    runner._measure_coverage(outcome, pd.DataFrame(rows), payload, eligible, 0.90)
    assert outcome.eligible_coverage == 0.5 and outcome.coverage_status == "fail"


def test_sweep_provenance_is_looked_up_under_the_replayed_title(monkeypatch, tmp_path):
    from analysis import stats

    asked = []
    monkeypatch.setattr("shader_extractor.corpus.provenance_lookup",
                        lambda slug: asked.append(slug) or {})

    class Session:
        game = "corpus"
        root = tmp_path
        def subdir(self, name):
            (tmp_path / name).mkdir(exist_ok=True)
            return tmp_path / name
        def use_profile(self, name): pass
        def record_artifact(self, *a, **k): pass

    raw = "Database,Pipeline type,Pipeline hash,Executable name,VGPRs\nx,GRAPHICS,0x1,vs,8\n"
    def fake_replay(session, step, foz_path, out_path, env, threads, timeout_s, **kwargs):
        out_path.write_text(raw)
        return foz.ReplayResult(out_path, 0, 1, 0)

    monkeypatch.setattr(stats.foz_mod, "replay_stats", fake_replay)
    monkeypatch.setattr(stats.foz_mod, "resolve_foz", lambda s, explicit=None: tmp_path / "c.foz")
    stats.run_profile(Session(), "stock", label="onimusha.stock", game="onimusha")
    assert asked == ["onimusha"]


def _raw(tmp_path, rows):
    head = "Database,Pipeline type,Pipeline hash,Executable name,PSO duration (ns),VGPRs,Code size\n"
    path = tmp_path / "raw.csv"
    path.write_text(head + "".join(rows))
    return path


def test_identical_recompiles_collapse_to_one_executable(tmp_path):
    from analysis import stats
    path = _raw(tmp_path, ["x,GRAPHICS,8343e29b4799261c,vertex,100,24,512\n",
                           "x,GRAPHICS,8343e29b4799261c,vertex,180,24,512\n",
                           "x,GRAPHICS,8343e29b4799261c,fragment,90,16,256\n"])
    df = stats.load_stats_csv(path, "stock")
    assert len(df) == 2


def test_same_stage_name_with_different_stats_is_kept(tmp_path):
    """Ray-tracing pipelines report several executables per stage name.

    The first version of the collapse keyed on (pipeline_hash, stage), rejected
    these as non-deterministic, and failed every ray-tracing title (2026-10-07).
    """
    from analysis import stats
    path = _raw(tmp_path, ["x,RAYTRACING,01ac9684d3f20ab5,closest hit,100,24,512\n",
                           "x,RAYTRACING,01ac9684d3f20ab5,closest hit,100,32,768\n",
                           "x,RAYTRACING,01ac9684d3f20ab5,closest hit,140,24,512\n"])
    df = stats.load_stats_csv(path, "stock")
    assert len(df) == 2  # the two distinct hit groups; the timing-only repeat dropped


def test_provenance_matches_hashes_written_without_padding(tmp_path):
    from analysis import stats
    path = _raw(tmp_path, ["x,GRAPHICS,0x2f39cd919caff,vertex,1,8,64\n"])
    df = stats.load_stats_csv(path, "stock", provenance_map={"0002f39cd919caff": "run_recorded"})
    assert df["provenance"].tolist() == ["run_recorded"]


def test_posthoc_coverage_reads_recorded_stats_and_changes_nothing(tmp_path, monkeypatch):
    table = pd.DataFrame({"pipeline_hash": [f"{i:016x}" for i in range(4)],
                          "kind": "graphics", "library": False,
                          "reason": ["", "", "", "via-library"]})
    monkeypatch.setattr(runner.fozgraph, "eligibility", lambda foz, unsupported: table)
    stats = tmp_path / "stats.g.b.csv"
    pd.DataFrame({"pipeline_hash": ["0000000000000000", "0x1", "0000000000000003"],
                  "stage": "vs"}).to_csv(stats, index=False)
    manifest = {"coverage": [
        {"game": "g", "arm": "b", "status": "ok", "stats_csv": str(stats),
         "coverage_status": "fail"},
        {"game": "g", "arm": "c", "status": "failed", "stats_csv": ""}]}
    before = json.dumps(manifest, sort_keys=True)
    rows = runner.posthoc_coverage(manifest, lambda game: tmp_path / "corpus.foz", frozenset())
    assert json.dumps(manifest, sort_keys=True) == before
    assert len(rows) == 1
    row = rows[0]
    assert row["recorded_status"] == "fail" and row["raw"] == 0.75
    assert (row["eligible_replayed"], row["eligible"]) == (2, 3)
    assert row["ineligible"] == {"via-library": 1}
