#!/usr/bin/env python3
"""Fit retained per-session REALTIME calibration records; never qualify a twin."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from microbench.mechanisms import realtime_calibration  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    parser.add_argument('--unit', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing fit')
    result = realtime_calibration.fit_quiet_runs(args.label, args.unit)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f"exploratory REALTIME fit: {result['fit']['frequency_hz']:.3f} Hz; "
          f"{result['fit']['blocks']} independent runs; no twin qualified; wrote {args.out}")


if __name__ == '__main__':
    main()
