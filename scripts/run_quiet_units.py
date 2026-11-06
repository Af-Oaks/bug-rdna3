#!/usr/bin/env python3
"""Run quiet-battery units one at a time, each as its own battery (user decision 2026-11-06).

A battery packs many units into each quiet run and reports only at the end; a stop in the
middle leaves the units of unfinished packs incomplete. Here every unit is its own
`run_quiet_battery.sh --units <unit> --label <prefix>_<unit>` invocation that collects its
10 valid runs and reports before the next unit starts, so an interruption costs at most the
unit in progress. Resumable: a unit is skipped when any battery label given with
`--done-labels`, or its own label, already reports it with its required valid runs. A unit
left partial is never topped up (no rescue reruns): its next attempt is a fresh label
(`<prefix>_<unit>_a2`, `_a3`, ...).

Usage:
    scripts/run_quiet_units.py --units-file units.txt --prefix p1lat [--done-labels phase1_lat02]
    scripts/run_quiet_units.py ... --dry-run     # list what would run
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUIET = ROOT / "data/microbench/mechanisms/quiet"


def label_for(prefix: str, unit: str, attempt: int = 1) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]", "_", f"{prefix}_{unit}")
    return base if attempt == 1 else f"{base}_a{attempt}"


def complete_in(label: str, quiet_dir: Path = QUIET) -> set[str]:
    rep = quiet_dir / label / "report" / "summary.json"
    if not rep.is_file():
        return set()
    units = json.loads(rep.read_text(encoding="utf-8")).get("units", [])
    return {u["unit"] for u in units if u.get("valid_runs", 0) >= u.get("required_runs", 10)}


def next_attempt(prefix: str, unit: str, quiet_dir: Path = QUIET) -> int | None:
    """None when an earlier attempt of this unit is complete; else the first unused attempt."""
    attempt = 1
    while (quiet_dir / label_for(prefix, unit, attempt)).exists():
        if unit in complete_in(label_for(prefix, unit, attempt), quiet_dir):
            return None
        attempt += 1
    return attempt


def todo(units: list[str], prefix: str, done_labels: list[str], quiet_dir: Path = QUIET) -> list[tuple[str, str]]:
    done = set().union(*(complete_in(lab, quiet_dir) for lab in done_labels)) if done_labels else set()
    out = []
    for unit in units:
        if unit in done:
            continue
        attempt = next_attempt(prefix, unit, quiet_dir)
        if attempt is not None:
            out.append((unit, label_for(prefix, unit, attempt)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--units-file", type=Path, required=True, help="comma- or newline-separated unit ids")
    ap.add_argument("--prefix", required=True, help="label prefix ([A-Za-z0-9_-])")
    ap.add_argument("--done-labels", default="", help="comma-separated batteries whose complete units are skipped")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    units = [u for u in re.split(r"[,\s]+", args.units_file.read_text()) if u]
    plan = todo(units, args.prefix, [x for x in args.done_labels.split(",") if x])
    print(f"{len(units)} units, {len(units) - len(plan)} already complete, {len(plan)} to run", flush=True)
    for i, (unit, label) in enumerate(plan, 1):
        print(f"\n=== [{i}/{len(plan)}] {unit} -> {label}", flush=True)
        if args.dry_run:
            continue
        rc = subprocess.run([str(ROOT / "scripts/run_quiet_battery.sh"), "--units", unit, "--label", label],
                            cwd=ROOT).returncode
        ok = unit in complete_in(label)
        print(f"=== {unit}: {'complete' if ok else f'INCOMPLETE (exit {rc})'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
