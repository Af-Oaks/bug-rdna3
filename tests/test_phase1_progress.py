"""Run-count completion does not imply twin qualification."""
import json

import pytest

from microbench.mechanisms import progress, run


def test_audit_distinguishes_partial_complete_and_twin_gate(tmp_path, monkeypatch):
    fake_spec = {'ladders': {'MB-065-operand': {},
                             'MB-039e-s1': {'clock_twin': {'same_dispatch_empty': True}}}}
    monkeypatch.setattr(progress.explore, 'definition', lambda: fake_spec)
    monkeypatch.setattr(progress.quiet, 'battery', lambda: {})
    monkeypatch.setattr(progress.quiet, 'units', lambda *_: [
        {'id': 'MB-044.full', 'ladder': 'MB-044', 'case': 'full'},
        {'id': 'MB-027.low_twin', 'ladder': 'MB-027', 'case': 'low', 'twin': True},
        {'id': 'MB-014.low_twin', 'ladder': 'MB-014', 'case': 'low', 'twin': True},
        {'id': 'MB-039e-s1.twin_low', 'ladder': 'MB-039e-s1', 'case': 'twin_low'},
    ])
    report = tmp_path / 'battery' / 'report' / 'summary.json'
    report.parent.mkdir(parents=True)
    report.write_text(json.dumps({'units': [
        {'unit': 'MB-044.full', 'valid_runs': 10, 'required_runs': 10},
        {'unit': 'MB-027.low_twin', 'valid_runs': 10, 'required_runs': 10},
        {'unit': 'MB-014.low_twin', 'valid_runs': 3, 'required_runs': 10},
    ]}))
    result = progress.audit(tmp_path)
    assert (result['timing_runs_complete'], result['twin_runs_complete'], result['twin_runs_pending']) == (1, 1, 1)
    assert result['mb065'] == 'defined'
    assert (result['same_dispatch_runs_complete'], result['same_dispatch_total']) == (0, 1)
    twin = next(row for row in result['units'] if row['unit'] == 'MB-027.low_twin')
    assert twin['runs_complete'] and twin['twin_qualification'] == 'not_assessed_by_run_count_audit'
    report.write_text(json.dumps({'units': [{'unit': 'MB-014.low_twin', 'valid_runs': 10, 'required_runs': 0}]}))
    with pytest.raises(run.MechanismsError, match='invalid run-count evidence'):
        progress.audit(tmp_path)
