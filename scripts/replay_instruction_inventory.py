#!/usr/bin/env python3
"""Create a separate instruction inventory from a recorded drawtime replay."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from instruction_coverage import measured_map  # noqa: E402

from analysis.replay_instruction_inventory import collect, write_snapshot  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True)
    parser.add_argument('--replay', required=True)
    parser.add_argument('--drawtime', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True, help='fresh output directory')
    args = parser.parse_args()
    frame, summary, manifests = collect(args.drawtime, args.game, args.replay, measured_map())
    write_snapshot(frame, summary, manifests, args.out)
    print(f"{summary['active_pipelines']} active pipelines, {summary['actions']} recorded actions, "
          f"{summary['executable_isa_files']} executable ISA files, "
          f"{len(summary['missing_executables'])} missing; wrote {args.out}")


if __name__ == '__main__':
    main()
