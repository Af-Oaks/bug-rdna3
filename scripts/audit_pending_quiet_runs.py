#!/usr/bin/env python3
"""Recheck retained quiet records for units missing a completed Phase 1 report.

Each plan is kept separate. Counts are not authority to resume an attempt: follow
the frozen campaign and its no-rescue policy when deciding what to run next.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from core import paths, provenance  # noqa: E402
from microbench.mechanisms import progress, quiet  # noqa: E402


def audit_pending(base: Path) -> dict:
    """Inspect each frozen plan and validate its available runs with the owner."""
    pending = progress.audit(base)
    wanted = {u['unit'] for u in pending['units'] if not u['runs_complete']}
    attempts: dict[str, list[dict]] = {unit: [] for unit in wanted}
    records = paths.data_dir() / 'gpu_quiet' / 'runs'
    for plan_path in sorted(base.glob('*/plan.json')):
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        label = plan_path.parent.name
        matches = [unit for unit in plan['units'] if unit['id'] in wanted]
        if not matches:
            continue
        plan_hash = provenance.sha256_file(plan_path)
        for unit in matches:
            item = {'label': label, 'session': plan['session'], 'plan_sha256': plan_hash,
                    'status': unit['status']}
            if unit['status'] != 'ok':
                item.update({'reason': unit.get('reason'), 'valid_runs': [], 'invalid_runs': []})
            else:
                good, bad = quiet.collect(label, unit, len(plan['battery']['rotation']))
                evidence = {}
                for run_id in sorted(set(good) | {run['run_id'] for run in bad}):
                    files = [records / run_id / 'result.json']
                    files += sorted((plan_path.parent / unit['id'] / run_id).glob('step*.json'))
                    evidence[run_id] = {str(p): provenance.sha256_file(p) for p in files if p.is_file()}
                item.update({'valid_runs': sorted(good), 'invalid_runs': bad, 'evidence_sha256': evidence})
            attempts[unit['id']].append(item)
    return {'kind': 'phase1_pending_quiet_record_audit',
            'scope': 'current pending units, per-plan; no pooling and no timing qualification',
            'collector_sha256': provenance.sha256_file(Path(quiet.__file__)),
            'audit_sha256': provenance.sha256_file(Path(__file__)),
            'progress_audit_sha256': provenance.sha256_file(Path(progress.__file__)),
            'units': [{'unit': unit, 'attempts': attempts[unit]} for unit in sorted(wanted)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing audit')
    result = audit_pending(paths.data_dir() / 'microbench/mechanisms/quiet')
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    for row in result['units']:
        attempts = [f"{x['label']}:{len(x['valid_runs'])} valid/{len(x['invalid_runs'])} invalid"
                    if x['status'] == 'ok' else f"{x['label']}:refused" for x in row['attempts']]
        print(row['unit'], ', '.join(attempts) or 'no retained plan')
    print('wrote', args.out)


if __name__ == '__main__':
    main()
