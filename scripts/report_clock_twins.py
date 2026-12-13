#!/usr/bin/env python3
"""Create a fresh clock-twin audit from retained quiet-run evidence."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from microbench.mechanisms import clock_twin, quiet  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    parser.add_argument('--name', required=True, help='fresh report directory name')
    args = parser.parse_args()
    result = clock_twin.twin_report(args.label, out_name=args.name)
    print(json.dumps({'qualified': result['qualified'], 'units': len(result['units']),
                      'output': str(quiet.root(args.label) / args.name / 'summary.json')}))


if __name__ == '__main__':
    main()
