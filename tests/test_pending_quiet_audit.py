"""Pending-run audit must preserve attempt boundaries and invalid-run evidence."""
import importlib.util
import json
from pathlib import Path


def test_pending_audit_keeps_attempts_separate(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[1] / 'scripts/audit_pending_quiet_runs.py'
    spec = importlib.util.spec_from_file_location('pending_quiet_audit', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    base = tmp_path / 'microbench/mechanisms/quiet'
    for label in ('a', 'b'):
        directory = base / label
        directory.mkdir(parents=True)
        (directory / 'plan.json').write_text(json.dumps({
            'session': label, 'battery': {'rotation': ['max', 'max']},
            'units': [{'id': 'MB-x.low_twin', 'status': 'ok'}]}))
        run = directory / 'MB-x.low_twin' / f'{label}-run'
        run.mkdir(parents=True)
        (run / 'step00.json').write_text('{}')
        record = tmp_path / 'gpu_quiet/runs' / f'{label}-run'
        record.mkdir(parents=True)
        (record / 'result.json').write_text('{}')
    monkeypatch.setattr(module.paths, 'data_dir', lambda: tmp_path)
    monkeypatch.setattr(module.progress, 'audit', lambda _: {
        'units': [{'unit': 'MB-x.low_twin', 'runs_complete': False}]})
    monkeypatch.setattr(module.quiet, 'collect', lambda label, unit, blocks: (
        {f'{label}-run': {}}, [{'run_id': f'{label}-bad', 'reason': 'aborted'}]))
    result = module.audit_pending(base)
    attempts = result['units'][0]['attempts']
    assert [item['valid_runs'] for item in attempts] == [['a-run'], ['b-run']]
    assert [item['invalid_runs'][0]['reason'] for item in attempts] == ['aborted', 'aborted']
    assert len(attempts[0]['evidence_sha256']['a-run']) == 2
    assert attempts[0]['evidence_sha256']['a-bad'] == {}
