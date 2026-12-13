---
name: data-lifecycle
description: Evaluate experiment runs as ground truth, archive them to another drive, drop near-duplicate bulk and keep the master run index, before disk space runs low.
---

Owner: `src/experiment/lifecycle.py` (tests: `tests/test_lifecycle.py`). Never move or
delete run data by hand.

1. `rtk proxy ./build/venv/bin/tcc data plan` — evaluates every run under
   `data/results/` and writes `data/results/_master/master.csv` (one row per run ×
   title × arm: class, action, bulk path, archive path, coverage, mean/median of each
   metric) plus one SVG chart per experiment. It changes nothing.
2. Read the plan. Classes: `rejected` (gate failed or unfinished), `ground_truth`
   (finished full-corpus run, no gate failure), `iteration`, `duplicate` (same
   experiment, arms, mode and titles as a kept run, every per-title metric mean within
   0.5%). The newest non-rejected run per (experiment, mode, title set) stays local.
3. `rtk proxy ./build/venv/bin/tcc data apply --yes` — archives each `archive` run to
   `[paths] archive_dir` (default `/mnt/SataSSD/tcc-archive`) as a verified `.tar.zst`
   (listing, size, sha256) before removing its local bulk, and removes duplicate bulk
   without archiving. Refuses when the archive drive lacks room plus 20 GB.

Guarantees: manifests, `review.jsonl`, summaries, session JSON and logs always stay;
each touched run gets `LIFECYCLE.json`; a session used by a kept run is never reduced;
an existing archive is never overwritten. The user authorised archiving and dropping
near-duplicate bulk on 2026-10-10; any other deletion still needs the user.
Keep at least 20 GB free on the data disk and one CPU thread free during runs.

Mechanisms run directories (`data/microbench/mechanisms/runs`) have their own owner:
`src/microbench/mechanisms/retention.py` (tests: `tests/test_retention.py`). `plan(mech_dir,
[data/analysis, docs], [scripts, src])` changes nothing; `apply` writes a manifest under
`data/microbench/mechanisms/retention/` and then deletes. It keeps the newest battery that
measured each unit, battery-level directories of current labels, run directories that an audit,
analysis, integrity report or document names, explorations of ladders no battery measured, and
any name a tool builds in code; reports and summaries are never touched. User decision
2026-11-05: older runs may be deleted, not archived.

Cloud copy: `scripts/drive_backup.py` (owner `src/experiment/drive_backup.py`, tests
`tests/test_drive_backup.py`) mirrors the project and the archive drive to
`google:TCC_bug_amd`; installed triggers: post-commit hook and a daily timer
(`scripts/install_drive_backup.sh`). It never deletes on Drive; replaced files go to `_replaced/`.
