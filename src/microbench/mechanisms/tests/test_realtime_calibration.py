"""Recorded-pair extraction regressions; these fixtures do not exercise a GPU."""
import json

import pytest

from core import provenance
from microbench.mechanisms import (
    analyze,
    clock_stamps,
    clock_twin,
    explore,
    oracle,
    quiet,
    realtime_calibration,
    run,
)


def fixture(tmp_path):
    directory = tmp_path / 'dispatch'
    directory.mkdir()
    spv = tmp_path / 'kernel.spv'
    spv.write_bytes(b'test shader')
    work = 4096
    result = {'mode': 'time', 'status': 'ok', 'control': 'normal', 'batch': 1, 'preroll': 0,
              'count': 64, 'workgroups': 1, 'local_size': 64, 'subgroup_size': 64,
              'required_subgroup_size': 64, 'stamp_rows': 1, 'clock_stamps': True,
              'full_subgroups': True, 'oracle_mode': 'float', 'iterations': work,
              'warmup': 1, 'repetitions': 1, 'reps_ns': [120000.0], 'reps_host_ns': [[10, 200000]],
              'timestamp_period_ns': 10.0, 'timestamp_valid_bits': 64, 'oracle_passed': True,
              'readbacks_checked': 2, 'mismatched_invocations': [0, 0], 'device': 'test', 'device_id': 1,
              'vendor_id': 2, 'driver_info': 'test'}
    record = {'raw': result, 'mode': 'time', 'control': 'normal', 'returncode': 0, 'gpu_reset': False,
              'iterations': work, 'count': 64, 'profile': 'stock',
              'identity': {'spv': str(spv), 'spv_sha256': provenance.sha256_file(spv),
                           'sources': {'runner': 'source'}, 'orchestration': {'run': 'source'},
                           'binary_sha256': 'binary', 'driver_files': {'icd': 'driver'}}}
    (directory / 'result.json').write_text(json.dumps(result))
    (directory / 'record.json').write_text(json.dumps(record))
    (directory / 'result.json.ir2.txt').write_text('BB0:\n  v_add_f32 v0, v0, v1\n')
    (directory / 'result.json.input.bin').write_bytes(oracle.input_buffer(64))
    (directory / 'result.json.output.bin').write_bytes(oracle.expected_buffer(64, work))
    (directory / 'result.json.stamps.1.bin').write_bytes(clock_stamps.ROW.pack(100, 200, 1000, 0, 6000, 0, 64, 0))
    return directory


def rewrite_result(directory, **values):
    result_file, record_file = directory / 'result.json', directory / 'record.json'
    result, record = json.loads(result_file.read_text()), json.loads(record_file.read_text())
    result.update(values)
    record['raw'] = result
    result_file.write_text(json.dumps(result))
    record_file.write_text(json.dumps(record))


def test_extracts_paired_raw_timestamp_and_stamp(tmp_path):
    result = realtime_calibration.observation(fixture(tmp_path), 0)
    assert result['duration_ns'] == 120000 and result['realtime_ticks'] == 5000
    assert (result['realtime_start'], result['realtime_end']) == (1000, 6000)
    assert result['work'] == 4096 and len(result['evidence_sha256']) == 6


@pytest.mark.parametrize('fault', ['batch', 'snapshot', 'input', 'output', 'poison', 'spv', 'window', 'rep'])
def test_rejects_unpaired_or_untrusted_evidence(tmp_path, fault):
    directory = fixture(tmp_path)
    if fault == 'batch':
        rewrite_result(directory, batch=2)
    elif fault == 'snapshot':
        path = directory / 'result.json'
        data = json.loads(path.read_text())
        data['reps_ns'] = [1]
        path.write_text(json.dumps(data))
    elif fault == 'output':
        (directory / 'result.json.output.bin').write_bytes(bytes(64 * 16))
    elif fault == 'input':
        (directory / 'result.json.input.bin').write_bytes(bytes(64 * 16))
    elif fault == 'poison':
        (directory / 'result.json.stamps.1.bin').write_bytes(bytes([255]) * 32)
    elif fault == 'spv':
        (tmp_path / 'kernel.spv').write_bytes(b'changed')
    elif fault == 'window':
        rewrite_result(directory, reps_host_ns=[[100, 50]])
    with pytest.raises(clock_stamps.ClockStampError):
        realtime_calibration.observation(directory, 1 if fault == 'rep' else 0)


def test_capture_uses_single_dispatch_and_one_frozen_shader(tmp_path, monkeypatch):
    directory = fixture(tmp_path)
    spv = tmp_path / 'kernel.spv'
    monkeypatch.setattr(quiet, 'quiet_env', lambda: {'TCC_CLOCK_PROFILE': 'max', 'TCC_QUIET_RUN': 'q1',
                                                     'TCC_QUIET_STEP': '0'})
    monkeypatch.setattr(run, '_EXPLORE_ACTIVE', True)
    monkeypatch.setattr(run.gpuclock, 'lease_held', lambda: True)
    calls = []

    def dispatch(_session, _profile, _tag, used_spv, count, work, **kwargs):
        calls.append((used_spv, count, work, kwargs))
        return {'run_directory': str(directory)}

    monkeypatch.setattr(run, 'dispatch', dispatch)
    monkeypatch.setattr(realtime_calibration, 'observation', lambda _directory, rep: {
        'rep': rep, 'identity_sha256': 'same'})
    code = explore.code_digest((directory / 'result.json.ir2.txt').read_text())
    result = realtime_calibration.capture(None, 'test', spv, provenance.sha256_file(spv), code, reverse=True)
    assert result['work_levels'] == [8192, 4096, 2048]
    assert [c[2] for c in calls] == [8192, 4096, 2048]
    assert all(c[0] == spv and c[1] == 64 and c[3]['batch'] == 1 and c[3]['clock'] for c in calls)
    assert len(result['observations']) == 3 and all(len(level) == 3 for level in result['observations'])
    monkeypatch.setattr(run.gpuclock, 'lease_held', lambda: False)
    with pytest.raises(clock_stamps.ClockStampError, match='lease'):
        realtime_calibration.capture(None, 'test', spv, provenance.sha256_file(spv), code)


@pytest.mark.parametrize('different_output', [False, True])
def test_prepare_checks_bracket_and_plain_twin_outputs(tmp_path, monkeypatch, different_output):
    def variant(_session, _source, defines, _target):
        path = tmp_path / f"c{defines['CLOCK']}.spv"
        path.write_bytes(bytes([defines['CLOCK']]))
        return path

    def dispatch(_session, _profile, tag, _spv, _count, _work, **kwargs):
        directory = tmp_path / tag
        directory.mkdir()
        if kwargs['mode'] == 'validate':
            (directory / 'result.json.input.bin').write_bytes(b'input')
            output = b'changed' if different_output and kwargs['clock'] else b'output'
            (directory / 'result.json.output.bin').write_bytes(output)
        return {'run_directory': str(directory), 'assembly': 'BB0:\n  v_add_f32 v0, v0, v1\n'}

    monkeypatch.setattr(run, 'variant_spv', variant)
    monkeypatch.setattr(run, 'dispatch', dispatch)
    monkeypatch.setattr(analyze, 'final_assembly', lambda row, _read: row['assembly'])
    monkeypatch.setattr(clock_twin, 'bracket_audit', lambda *_a, **_kw: {'passed': True})
    if different_output:
        with pytest.raises(clock_stamps.ClockStampError, match='output differs'):
            realtime_calibration.prepare(None, 'cal')
    else:
        result = realtime_calibration.prepare(None, 'cal')
        assert result['qualification'] == 'untimed_only' and len(result['validations']) == 3


def test_verification_reloads_each_artifact_and_binds_run_and_shader(tmp_path, monkeypatch):
    monkeypatch.setattr(run, 'run_directory', lambda name: tmp_path / name)
    samples = []
    for index, work in enumerate(realtime_calibration.WORK_LEVELS):
        directory = tmp_path / f'qb_U_run1_s0_realtime_w{work}'
        samples.append([{'directory': str(directory), 'work': work, 'rep': rep,
                         'host_window_ns': [index * 100 + rep * 10, index * 100 + rep * 10 + 1],
                         'identity_sha256': 'same',
                         'identity': {'identity': {'spv_sha256': 'spv'}, 'assembly_code_digest': 'code'}}
                        for rep in range(3)])
    expected = {(s['directory'], s['rep']): s.copy() for level in samples for s in level}
    monkeypatch.setattr(realtime_calibration, 'observation', lambda path, rep: expected[(str(path), rep)])
    capture = {'kind': 'realtime_calibration_capture', 'quiet_run': 'run1', 'quiet_step': '0',
               'profile': 'max', 'work_levels': list(realtime_calibration.WORK_LEVELS), 'observations': samples}
    plan = {'spv_sha256': 'spv', 'code_sha256': 'code'}
    realtime_calibration.verify_capture(capture, plan, 'b', 'U', 'run1', 0)
    samples[1][0]['work'] = 1
    with pytest.raises(clock_stamps.ClockStampError, match='artifact'):
        realtime_calibration.verify_capture(capture, plan, 'b', 'U', 'run1', 0)


def test_fit_uses_independent_quiet_runs_not_individual_repetitions(tmp_path, monkeypatch):
    unit = {'id': 'U', 'status': 'ok', 'realtime_calibration': {
        'spv_sha256': 'x', 'resolution_protocol': realtime_calibration.RESOLUTION_PROTOCOL}}
    (tmp_path / 'plan.json').write_text(json.dumps({
        'units': [unit], 'battery': {'rotation': ['max', 'max'], 'runs_per_unit': 10}}))
    good = {}
    for number in range(10):
        run_id = f'run{number}'
        good[run_id] = {}
        directory = tmp_path / 'U' / run_id
        directory.mkdir(parents=True)
        samples = [[{'work': work, 'duration_ns': duration, 'realtime_ticks': (duration - 5000) // 20,
                     'realtime_start': number * 10_000_002 + work * 100 + 1,
                     'realtime_end': number * 10_000_002 + work * 100 + 1 + (duration - 5000) // 20,
                     'host_window_ns': [number * 100_000_000 + work * 1000,
                                        number * 100_000_000 + work * 1000 + duration],
                     'identity_sha256': 'same', 'identity': {'timestamp_period_ns': 10}}
                    for _ in range(3)] for work, duration in zip(realtime_calibration.WORK_LEVELS,
                                                                  (25000, 45000, 85000), strict=True)]
        (directory / 'step00.json').write_text(json.dumps({'realtime_calibration': {'observations': samples}}))
    monkeypatch.setattr(quiet, 'root', lambda _: tmp_path)
    monkeypatch.setattr(quiet, 'collect', lambda *_: (good, []))
    monkeypatch.setattr(realtime_calibration, 'verify_capture', lambda *_: None)
    monkeypatch.setattr(realtime_calibration, 'verify_workload_identity', lambda *_: None)
    result = realtime_calibration.fit_quiet_runs('label', 'U')
    assert result['fit']['frequency_hz'] == pytest.approx(50e6)
    assert result['fit']['blocks'] == 10
    assert result['fit']['resolution_bound_ticks'] == 2
    assert result['resolution_evidence']['observations'] == 30
    assert result['qualification'].startswith('exploratory_fit')
    good.pop('run9')
    with pytest.raises(clock_stamps.ClockStampError, match='independent valid runs'):
        realtime_calibration.fit_quiet_runs('label', 'U')
    unit['realtime_calibration'].pop('resolution_protocol')
    (tmp_path / 'plan.json').write_text(json.dumps({
        'units': [unit], 'battery': {'rotation': ['max', 'max'], 'runs_per_unit': 10}}))
    with pytest.raises(clock_stamps.ClockStampError, match='frozen counter-resolution protocol'):
        realtime_calibration.fit_quiet_runs('label', 'U')


def test_resolution_bound_is_conservative_when_sampling_aliases_the_step():
    samples = [{'realtime_start': a, 'realtime_end': b, 'realtime_ticks': b - a,
                'host_window_ns': [i * 100, i * 100 + 10]}
               for i, (a, b) in enumerate(((101, 113), (125, 137), (149, 161)))]
    result = realtime_calibration.resolution_bound(samples)
    # Even a true q=2 counter could be sampled every 12 units. Bound 12 is safe;
    # claiming the exact quantum is 12 would be unjustified.
    assert result['bound_ticks'] == 12
    assert result['interpretation'] == 'upper_bound_under_model_not_exact_resolution'
    samples.append({'realtime_start': 163, 'realtime_end': 165, 'realtime_ticks': 2,
                    'host_window_ns': [400, 410]})
    assert realtime_calibration.resolution_bound(samples)['bound_ticks'] == 2
    samples[-1]['realtime_start'] = 99
    samples[-1]['realtime_end'] = 101
    with pytest.raises(clock_stamps.ClockStampError, match='epoch'):
        realtime_calibration.resolution_bound(samples)
    with pytest.raises(clock_stamps.ClockStampError, match='raw endpoint'):
        realtime_calibration.resolution_bound([])


def test_workload_identity_rejects_changed_driver(tmp_path):
    directory = fixture(tmp_path)
    reference = realtime_calibration.observation(directory, 0)['identity']
    target = tmp_path / 'battery/U/run1'
    target.mkdir(parents=True)
    code = explore.code_digest((directory / 'result.json.ir2.txt').read_text())
    row = {'run_directory': str(directory), 'rep': 0, 'slot': 'stock@64#clk1', 'batch': 1,
           'subgroup_size': 64, 'code_sha256': code, 'gpu_ns_per_dispatch': 120000.0}
    (target / 'step00.json').write_text(json.dumps({'rows': [row]}))
    unit = {'id': 'U', 'warmup': 1}
    realtime_calibration.verify_workload_identity(tmp_path / 'battery', unit, ['run1'], reference)
    record_path = directory / 'record.json'
    record = json.loads(record_path.read_text())
    record['identity']['driver_files']['icd'] = 'changed'
    record_path.write_text(json.dumps(record))
    with pytest.raises(clock_stamps.ClockStampError, match='driver'):
        realtime_calibration.verify_workload_identity(tmp_path / 'battery', unit, ['run1'], reference)
