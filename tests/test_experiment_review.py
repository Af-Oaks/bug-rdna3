"""CPU regressions for the 2026-10-05 result-status definition.

Every run is a result; usage is decided by cross-check feedback. The tests that
matter are the ones proving the definition cannot be talked around: a failed
gate stays rejected whatever feedback says, a negative needs an explicit,
explained withdrawal, and the record is append-only.
"""
import json

import pytest

from experiment import registry, results, review


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "results_root", lambda: tmp_path / "results")
    return tmp_path / "results"


def finished_run(store, exp="X1", run="r1", **manifest):
    directory = store / exp / run
    directory.mkdir(parents=True)
    base = {"experiment": exp, "run_id": run, "finished_at": "2026-10-05T00:00:00+00:00",
            "bite_checks": [{"arm": "b", "status": "pass"}],
            "null_check": {"status": "pass"},
            "join_report": [{"game": "g", "status": "pass", "join_rate": 1.0}],
            "coverage": [{"game": "g", "arm": "b", "status": "ok"}]}
    base.update(manifest)
    (directory / "manifest.json").write_text(json.dumps(base))
    return exp, run


def test_a_clean_unchecked_run_is_recorded_not_rejected(store):
    exp, run = finished_run(store)
    assert review.status_of(exp, run)["status"] == "recorded"


def test_positive_feedback_accepts(store):
    exp, run = finished_run(store)
    review.add_feedback(exp, run, "positive", "repeat run reproduced VOPD counts")
    status = review.status_of(exp, run)
    assert status["status"] == "accepted"
    assert status["positive"] == ["#1 repeat run reproduced VOPD counts"]


def test_negative_feedback_rejects_even_after_positives(store):
    exp, run = finished_run(store)
    review.add_feedback(exp, run, "positive", "ISA shows the pair")
    review.add_feedback(exp, run, "negative", "second run disagrees on 4 titles")
    assert review.status_of(exp, run)["status"] == "rejected"


def test_a_negative_is_withdrawn_only_with_a_reason(store):
    exp, run = finished_run(store)
    review.add_feedback(exp, run, "negative", "join looked short")
    with pytest.raises(review.ReviewError, match="note"):
        review.add_feedback(exp, run, "positive", "recount", supersedes=1)
    review.add_feedback(exp, run, "positive", "recount: denominator was the right one",
                        note="the short join was a reader bug, not data", supersedes=1)
    status = review.status_of(exp, run)
    assert status["status"] == "accepted" and status["superseded"] == [1]


@pytest.mark.parametrize("manifest", [
    {"bite_checks": [{"arm": "b", "status": "fail"}]},
    {"bite_checks": [{"arm": "b", "status": "vacuous"}]},
    {"bite_checks": [{"arm": "b", "status": "unaudited"}]},
    {"null_check": {"status": "fail", "metrics_moved": ["vgprs"]}},
    {"join_report": [{"game": "g", "status": "fail", "join_rate": 0.4}]},
    {"coverage": [{"game": "g", "arm": "b", "status": "failed"}]},
    {"finished_at": ""},
])
def test_a_failed_gate_cannot_be_accepted_by_feedback(store, manifest):
    """An inert knob's null means nothing however it is argued."""
    exp, run = finished_run(store, **manifest)
    review.add_feedback(exp, run, "positive", "looks fine to me")
    status = review.status_of(exp, run)
    assert status["status"] == "rejected"
    assert status["gate_failures"]


def test_feedback_is_append_only(store):
    exp, run = finished_run(store)
    review.add_feedback(exp, run, "positive", "first")
    path = review.review_path(exp, run)
    first = path.read_text()
    review.add_feedback(exp, run, "negative", "second")
    assert path.read_text().startswith(first)
    assert [e["id"] for e in review.load_feedback(exp, run)] == [1, 2]


@pytest.mark.parametrize("sign,check", [("maybe", "x"), ("positive", "  ")])
def test_malformed_feedback_is_refused(store, sign, check):
    exp, run = finished_run(store)
    with pytest.raises(review.ReviewError):
        review.add_feedback(exp, run, sign, check)


def test_feedback_needs_an_existing_run(store):
    with pytest.raises(review.ReviewError, match="no run"):
        review.add_feedback("X1", "missing", "positive", "anything")


def test_superseding_a_nonexistent_entry_is_refused(store):
    exp, run = finished_run(store)
    with pytest.raises(review.ReviewError, match="names no feedback"):
        review.add_feedback(exp, run, "positive", "x", note="y", supersedes=9)


def test_old_schema_manifests_are_still_readable(store):
    """Runs recorded before 2026-10-05 carry exploratory/definition_committed.

    They are never rewritten; the status derivation simply ignores those fields.
    """
    exp, run = finished_run(store, exploratory=True, definition_committed=False)
    assert review.status_of(exp, run)["status"] == "recorded"


def test_definition_identity_hashes_definition_and_every_arm_profile():
    exp = registry.load("E2.2")
    identity = registry.definition_identity(exp)
    assert set(identity["sha256"]) == {"definition", *(f"profile:{a}" for a in exp.arms)}
    assert identity["files"]["definition"] == "config/experiments/E2.2.toml"
    assert all(len(h) == 64 for h in identity["sha256"].values())
    assert isinstance(identity["uncommitted"], list)


def test_low_pipeline_coverage_rejects_even_with_a_perfect_join(store):
    """The 2026-10-06 lesson: joins were 100% while a title was 97% unreplayed."""
    exp, run = finished_run(store, coverage=[
        {"game": "g", "arm": "b", "status": "ok", "pipeline_coverage": 0.03,
         "coverage_status": "fail"}])
    review.add_feedback(exp, run, "positive", "the arms agree")
    status = review.status_of(exp, run)
    assert status["status"] == "rejected"
    assert any("coverage g/b" in f for f in status["gate_failures"])


def test_eligible_coverage_names_its_denominator(store):
    exp, run = finished_run(store, coverage=[
        {"game": "g", "arm": "b", "status": "ok", "pipeline_coverage": 0.5,
         "eligible_coverage": 0.6, "coverage_status": "fail"}])
    failures = review.status_of(exp, run)["gate_failures"]
    assert failures == ["coverage g/b: 60.0% of device-eligible pipelines"]
