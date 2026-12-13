#!/usr/bin/env python3
"""Print current Phase 1 run-count completion without modifying retained reports."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from microbench.mechanisms import progress  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quiet-dir', type=Path, default=ROOT / 'data/microbench/mechanisms/quiet')
    parser.add_argument('--out', type=Path, required=True, help='fresh JSON output path')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing audit')
    result = progress.audit(args.quiet_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f"twins: {result['twin_runs_complete']}/{result['twin_total']} have ten runs; "
          f"{result['twin_runs_pending']} pending; MB-044–047 plain timing: "
          f"{result['timing_runs_complete']}/{result['timing_total']}; MB-065: {result['mb065']}")
    print(f'No twin is confirmed by this run-count audit; wrote {args.out}')
    print(f"Same-dispatch candidates with complete runs: {result['same_dispatch_runs_complete']}/{result['same_dispatch_total']}")


if __name__ == '__main__':
    main()
