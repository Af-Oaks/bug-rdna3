"""Run lifecycle: nothing may be lost that the user did not authorise losing.

The plan must keep the run current analyses read, archive before removing,
only drop bulk from verified near-duplicates, never touch a session a kept run
uses, and change nothing on a dry run.
"""
import json

import pandas as pd
import pytest

from experiment import lifecycle, results


@pytest.fixture
def store(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(results, "results_root", lambda: data / "results")
    monkeypatch.setattr(lifecycle.paths, "data_dir", lambda: data)
    return data


def make_run(data, exp, run, games=("g",), arms=("stock",), finished=True, mode="full",
             session="s1", vgprs=24.0, coverage_status="pass"):
    run_dir = data / "results" / exp / run
    run_dir.mkdir(parents=True)
    sess = data / "sessions" / "corpus" / session
    (sess / "stats").mkdir(parents=True, exist_ok=True)
    cov = []
    for g in games:
        for a in arms:
            tidy = sess / "stats" / f"stats.{g}.{a}.{run}.csv"
            pd.DataFrame({"vgprs": [vgprs, vgprs], "valu": [10, 20]}).to_csv(tidy, index=False)
            cov.append({"game": g, "arm": a, "status": "ok", "stats_csv": str(tidy),
                        "coverage_status": coverage_status})
    (run_dir / "observations.csv").write_text("game,arm,value\ng,stock,1\n")
    (run_dir / "manifest.json").write_text(json.dumps({
        "experiment": exp, "run_id": run, "finished_at": "2026-10-10T00:00:00+00:00" if finished else "",
        "games": list(games), "arms": list(arms), "corpus_mode": mode, "sessions": [session],
        "bite_checks": [], "null_check": {"status": "pass"}, "join_report": [], "coverage": cov}))
    return run_dir


def plan_for(data):
    infos = lifecycle.inventory()
    summaries = {i.key: lifecycle.title_summary(i) for i in infos}
    return infos, summaries, lifecycle.evaluate(infos, summaries).set_index("run")


def test_classes_and_the_newest_run_per_title_set_stays_local(store):
    make_run(store, "A", "r1", games=("g", "h"), session="s1")
    make_run(store, "A", "r2", games=("g",), session="s2")            # one-title re-run
    make_run(store, "A", "r3", games=("g", "h"), finished=False, session="s3")
    _infos, _s, plan = plan_for(store)
    assert plan.loc["A/r1", "action"] == "keep_local"                # not displaced by r2
    assert plan.loc["A/r2", "action"] == "keep_local"
    assert plan.loc["A/r3", "class"] == "rejected" and plan.loc["A/r3", "action"] == "archive"


def test_only_near_identical_repeats_become_duplicates(store):
    make_run(store, "A", "r0", session="s0", vgprs=30.0)               # 25% away
    make_run(store, "A", "r1", session="s1", vgprs=24.0)               # identical
    make_run(store, "A", "r2", session="s2", vgprs=24.05)              # 0.2% away
    make_run(store, "A", "r3", session="s3", vgprs=24.0)               # newest, kept
    _i, _s, plan = plan_for(store)
    assert plan.loc["A/r3", "action"] == "keep_local"
    assert plan.loc["A/r1", "class"] == "duplicate" and plan.loc["A/r1", "duplicate_of"] == "A/r3"
    assert plan.loc["A/r2", "class"] == "duplicate" and plan.loc["A/r2", "action"] == "drop_bulk"
    assert plan.loc["A/r0", "class"] == "ground_truth" and plan.loc["A/r0", "action"] == "archive"


def test_dry_run_changes_nothing_and_a_kept_session_is_never_reduced(store, tmp_path):
    make_run(store, "A", "r1", finished=False, session="shared")
    make_run(store, "A", "r2", session="shared")                       # kept, same session
    infos, _summaries, plan = plan_for(store)
    before = sorted(p.name for p in store.rglob("*"))
    done = lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=True)
    assert sorted(p.name for p in store.rglob("*")) == before
    row = done.set_index("run").loc["A/r1"]
    assert row["action"] == "archive"
    # only r1's own observations would go: the shared session is used by a kept run
    assert row["bulk_removed_gb"] == round((store / "results/A/r1/observations.csv").stat().st_size / 1e9, 2)


def test_archive_is_verified_then_bulk_removed_and_records_kept(store, tmp_path):
    make_run(store, "A", "r1", finished=False, session="s1")
    make_run(store, "A", "r2", session="s2")
    infos, _summaries, plan = plan_for(store)
    done = lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=False).set_index("run")
    arch = tmp_path / "arch" / "A" / "r1.tar.zst"
    assert done.loc["A/r1", "archive_path"] == str(arch) and arch.is_file()
    assert len(done.loc["A/r1", "archive_sha256"]) == 64
    assert not (store / "results/A/r1/observations.csv").exists()
    assert (store / "results/A/r1/manifest.json").exists()             # the record stays
    assert json.loads((store / "results/A/r1/LIFECYCLE.json").read_text())["action"] == "archive"
    assert (store / "results/A/r2/observations.csv").exists()          # kept run untouched
    with pytest.raises(FileExistsError):
        lifecycle.archive_run(next(i for i in infos if i.run_id == "r1"), tmp_path / "arch")


def test_second_apply_reuses_a_verified_archive_and_keeps_unarchived_bulk(store, tmp_path):
    make_run(store, "A", "r1", finished=False, session="s1")
    make_run(store, "A", "r2", session="s2")
    infos, _summaries, plan = plan_for(store)
    lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=False)
    arch = tmp_path / "arch" / "A" / "r1.tar.zst"
    before = arch.read_bytes()
    (store / "results/A/r1/observations.csv").write_text("written after the archive\n")
    infos, _summaries, plan = plan_for(store)
    done = lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=False).set_index("run")
    assert arch.read_bytes() == before                                  # never overwritten
    assert done.loc["A/r1", "archive_path"] == str(arch)
    assert (store / "results/A/r1/observations.csv").exists()          # newer than the archive: kept


def test_second_apply_with_a_changed_archive_does_not_remove_bulk(store, tmp_path):
    make_run(store, "A", "r1", finished=False, session="s1")
    make_run(store, "A", "r2", session="s2")
    infos, _summaries, plan = plan_for(store)
    lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=False)
    arch = tmp_path / "arch" / "A" / "r1.tar.zst"
    (store / "results/A/r1/observations.csv").write_text("new\n")
    arch.write_bytes(arch.read_bytes() + b"\0")                         # sha256 no longer matches
    infos, _summaries, plan = plan_for(store)
    with pytest.raises(FileExistsError):
        lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=False)
    assert (store / "results/A/r1/observations.csv").exists()


def test_master_index_lists_every_run_and_title(store, tmp_path):
    make_run(store, "A", "r1", games=("g", "h"))
    infos, summaries, plan = plan_for(store)
    done = lifecycle.apply(plan.reset_index(), infos, tmp_path / "arch", dry_run=True)
    path = lifecycle.master_index(done, summaries, tmp_path / "master")
    m = pd.read_csv(path)
    assert set(m["game"]) == {"g", "h"} and set(m["class"]) == {"ground_truth"}
    assert "vgprs_mean" in m.columns and (tmp_path / "master" / "A.svg").is_file()
