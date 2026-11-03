"""Whether a recorded result is used: decided by cross-checks, not by git state.

Definition adopted 2026-10-05 at the user's direction, replacing the old
"uncommitted definition => exploratory, not reportable" rule:

  **Every run is a result.** Recording it says nothing about whether it is
  trusted. A result is *used* -- in the benchmark, in a model entry, in the
  thesis -- only after it has been cross-checked, and every cross-check is
  written down as **positive** or **negative** feedback against that run.

Three sources of evidence decide a run's usage status:

1. **The run's own gates**, already in its manifest: a failed bite, a failed
   null or a join below its floor. These are mechanical facts about the run
   (the knob did nothing, the harness moved on its own, the sample shrank).
   They make the run unusable and **cannot be overridden by feedback**: a null
   from an inert profile means nothing however it is argued.
2. **Negative feedback**: a cross-check that contradicts the run -- it did not
   reproduce, its effect is absent from the emitted ISA, an independent oracle
   disagreed, a coverage loss was found. A negative can be withdrawn only by a
   later entry that names it in `supersedes` and states why.
3. **Positive feedback**: a cross-check that agrees -- a repeat run reproduced
   it, the effect is visible in the disassembly, a second tool agrees.

Derived status:

    rejected  any failed gate, or any negative feedback not superseded
    accepted  at least one positive feedback and nothing rejecting it
    recorded  everything else: a result that exists and has not been checked

`recorded` is a legitimate state, not a failure. It means "measured, not yet
cross-checked", which is the honest description of most data on the day it is
produced.

Storage is `review.jsonl` beside the run's manifest, append-only. The manifest
itself is never edited: a closed experimental record is not rewritten, and a
change of mind is a new line with a reason.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from core.errors import TccError
from experiment import results

REVIEW_FILE = "review.jsonl"
SIGNS = ("positive", "negative")
STATUSES = ("recorded", "accepted", "rejected")


class ReviewError(TccError):
    """Malformed feedback or a missing run."""


def review_path(experiment_id: str, run_id: str) -> Path:
    return results.run_dir(experiment_id, run_id) / REVIEW_FILE


def load_feedback(experiment_id: str, run_id: str) -> list[dict]:
    path = review_path(experiment_id, run_id)
    if not path.is_file():
        return []
    entries: list[dict] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except ValueError as exc:
            raise ReviewError(f"{path}:{number}: unreadable feedback line: {exc}") from exc
    return entries


def add_feedback(experiment_id: str, run_id: str, sign: str, check: str,
                 evidence: str = "", note: str = "", supersedes: int | None = None) -> dict:
    """Append one cross-check. Never edits an earlier line."""
    if sign not in SIGNS:
        raise ReviewError(f"sign must be one of {SIGNS}, got {sign!r}")
    if not check.strip():
        raise ReviewError("a feedback entry must name the cross-check it records")
    manifest_path = results.run_dir(experiment_id, run_id) / "manifest.json"
    if not manifest_path.is_file():
        raise ReviewError(f"no run {experiment_id}/{run_id}: {manifest_path} does not exist")
    existing = load_feedback(experiment_id, run_id)
    if supersedes is not None:
        target = next((e for e in existing if e["id"] == supersedes), None)
        if target is None:
            raise ReviewError(f"supersedes={supersedes} names no feedback entry of this run")
        if not note.strip():
            raise ReviewError("withdrawing an earlier entry needs a note saying why")
    entry = {"id": len(existing) + 1, "sign": sign, "check": check.strip(),
             "evidence": evidence.strip(), "note": note.strip(), "supersedes": supersedes,
             "recorded_at": datetime.now(UTC).replace(microsecond=0).isoformat()}
    with review_path(experiment_id, run_id).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def gate_failures(manifest: dict) -> list[str]:
    """The run's own mechanical failures, read from its manifest."""
    failures: list[str] = []
    for bite in manifest.get("bite_checks", []):
        if bite.get("status") in ("fail", "vacuous", "error", "unaudited"):
            failures.append(f"bite {bite.get('arm')}: {bite.get('status')}")
    null = manifest.get("null_check") or {}
    if null.get("status") == "fail":
        failures.append(f"null: moved {null.get('metrics_moved')}")
    for join in manifest.get("join_report", []):
        if join.get("status") == "fail":
            failures.append(f"join {join.get('game')}: {join.get('join_rate', 0):.1%}")
    for outcome in manifest.get("coverage", []):
        if outcome.get("status") == "failed":
            failures.append(f"sweep {outcome.get('game')}/{outcome.get('arm')}: failed")
        elif outcome.get("coverage_status") == "fail":
            # Runs before 2026-10-07 gated on raw coverage and have no eligible figure.
            if "eligible_coverage" in outcome:
                ratio, of = outcome["eligible_coverage"], "device-eligible"
            else:
                ratio, of = outcome.get("pipeline_coverage", 0), "replayable"
            failures.append(f"coverage {outcome.get('game')}/{outcome.get('arm')}: "
                            f"{ratio:.1%} of {of} pipelines")
    if not manifest.get("finished_at"):
        failures.append("run did not finish")
    return failures


def usage_status(manifest: dict, feedback: list[dict]) -> dict:
    """Derive recorded / accepted / rejected, with every reason that produced it."""
    superseded = {e["supersedes"] for e in feedback if e.get("supersedes") is not None}
    live = [e for e in feedback if e["id"] not in superseded]
    negatives = [e for e in live if e["sign"] == "negative"]
    positives = [e for e in live if e["sign"] == "positive"]
    gates = gate_failures(manifest)
    if gates or negatives:
        status = "rejected"
    elif positives:
        status = "accepted"
    else:
        status = "recorded"
    return {"status": status, "gate_failures": gates,
            "negative": [f"#{e['id']} {e['check']}" for e in negatives],
            "positive": [f"#{e['id']} {e['check']}" for e in positives],
            "superseded": sorted(superseded)}


def status_of(experiment_id: str, run_id: str) -> dict:
    return usage_status(results.load_manifest(experiment_id, run_id),
                        load_feedback(experiment_id, run_id))
