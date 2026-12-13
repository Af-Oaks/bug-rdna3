#!/usr/bin/env python3
"""Recheck completed Phase 1 report counts using retained quiet-run records."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from core import paths, provenance  # noqa: E402
from microbench.mechanisms import progress, quiet  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing audit')
    base = paths.data_dir() / 'microbench/mechanisms/quiet'
    audit = progress.audit(base)
    rows = []
    for item in audit['units']:
        if not item['runs_complete']:
            continue
        for report in item['complete_reports']:
            label = report['label']
            plan_path = base / label / 'plan.json'
            plan = json.loads(plan_path.read_text(encoding='utf-8'))
            unit = next(u for u in plan['units'] if u['id'] == item['unit'])
            good, bad = quiet.collect(label, unit, len(plan['battery']['rotation']))
            rows.append({'unit': item['unit'], 'twin': item['twin'], 'label': label,
                         'reported_valid': report['valid_runs'], 'required': report['required_runs'],
                         'rechecked_valid': len(good), 'valid_run_ids': sorted(good), 'invalid_runs': bad,
                         'complete_on_recheck': len(good) >= report['required_runs'],
                         'plan_sha256': provenance.sha256_file(plan_path),
                         'report_sha256': provenance.sha256_file(base / label / 'report/summary.json')})
    result = {'kind': 'completed_phase1_quiet_record_recheck',
              'scope': 'run integrity only; no twin calibration or timing qualification; plans not pooled',
              'audit_sha256': provenance.sha256_file(Path(__file__)),
              'collector_sha256': provenance.sha256_file(Path(quiet.__file__)), 'rows': rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('reports', len(rows), 'still complete', sum(row['complete_on_recheck'] for row in rows),
          'incomplete', sum(not row['complete_on_recheck'] for row in rows), '->', args.out)


if __name__ == '__main__':
    main()
