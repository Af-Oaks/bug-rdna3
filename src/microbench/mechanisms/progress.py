"""Read retained Phase 1 unit reports and distinguish finished runs from open work."""
from __future__ import annotations

import json
from pathlib import Path

from core import provenance

from . import explore, quiet, run

TIMING_LADDERS = frozenset(('MB-044', 'MB-044b', 'MB-044c', 'MB-045', 'MB-046', 'MB-047a', 'MB-047b'))


def audit(quiet_dir: Path) -> dict:
    """Count ten-run completion for existing units; qualification is a separate gate."""
    spec = explore.definition()
    units = quiet.units(spec, quiet.battery())
    def extended(unit: dict) -> bool:
        return bool(spec['ladders'].get(unit['ladder'], {}).get('clock_twin', {}).get('same_dispatch_empty'))

    desired = [u for u in units if u.get('twin') or u['ladder'] in TIMING_LADDERS or extended(u)]
    observed: dict[str, list[dict]] = {}
    reports = {}
    for report in sorted(quiet_dir.glob('*/report/summary.json')):
        obj = json.loads(report.read_text(encoding='utf-8'))
        reports[str(report)] = provenance.sha256_file(report)
        for item in obj.get('units', []):
            valid, required = item.get('valid_runs'), item.get('required_runs')
            if not isinstance(valid, int) or not isinstance(required, int) or required < 10 or valid < 0:
                raise run.MechanismsError(f'{report}: invalid run-count evidence')
            observed.setdefault(item['unit'], []).append({'label': report.parent.parent.name,
                                                           'valid_runs': valid, 'required_runs': required})
    rows = []
    for unit in desired:
        candidates = observed.get(unit['id'], [])
        completed = [r for r in candidates if r['valid_runs'] >= r['required_runs']]
        rows.append({'unit': unit['id'], 'ladder': unit['ladder'], 'case': unit['case'],
                     'twin': bool(unit.get('twin')), 'same_dispatch_candidate': extended(unit),
                     'runs_complete': bool(completed),
                     'complete_reports': completed, 'partial_reports': [r for r in candidates if r not in completed],
                     'twin_qualification': 'not_assessed_by_run_count_audit' if unit.get('twin') or extended(unit)
                                           else 'not_applicable'})
    return {'kind': 'phase1_remaining_unit_audit', 'source': str(quiet_dir), 'units': rows,
            'input_sha256': {'battery': provenance.sha256_file(quiet.BATTERY),
                             'ladders': provenance.sha256_file(Path(explore.__file__).with_name('ladders.json')),
                             'audit_code': provenance.sha256_file(Path(__file__)),
                             'unit_selection_code': provenance.sha256_file(Path(quiet.__file__)),
                             'reports': reports},
            'twin_total': sum(r['twin'] for r in rows),
            'twin_runs_complete': sum(r['twin'] and r['runs_complete'] for r in rows),
            'twin_runs_pending': sum(r['twin'] and not r['runs_complete'] for r in rows),
            'timing_total': sum(not r['twin'] and not r['same_dispatch_candidate'] for r in rows),
            'timing_runs_complete': sum(not r['twin'] and not r['same_dispatch_candidate'] and r['runs_complete'] for r in rows),
            'same_dispatch_total': sum(r['same_dispatch_candidate'] for r in rows),
            'same_dispatch_runs_complete': sum(r['same_dispatch_candidate'] and r['runs_complete'] for r in rows),
            'mb065': 'defined' if any(k == 'MB-065' or k.startswith('MB-065-') for k in spec['ladders'])
                     else 'not_defined_in_current_ladders'}
