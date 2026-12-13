"""Synthetic recorded-pair checks using retained target ISA; no GPU is run."""
import hashlib
import json
from pathlib import Path

import pytest

from core import paths, provenance
from microbench.fma_operand import calibration, clock_stamps, compile, oracle

FIXTURE = Path(__file__).resolve().parents[4] / 'docs/findings/rdna3-behavior/fixtures/navi32-mb065-calibration-shape-20261109'


@pytest.fixture
def factory(tmp_path):
    spv, binary, driver = (tmp_path / name for name in ('shader.spv', 'runner', 'driver.so'))
    for path in (spv, binary, driver):
        path.write_bytes(b'CPU fixture only')
    raw_isa = (FIXTURE / 'assembly.isa.txt').read_bytes()
    assert hashlib.sha256(raw_isa).hexdigest() == json.loads((FIXTURE / 'manifest.json').read_text())['isa_sha256']
    identity = {'sources': {name: provenance.sha256_file(paths.repo_root() / name) for name in compile._OWNER_SOURCES},
                'driver_files': {str(driver): provenance.sha256_file(driver)},
                'binary_sha256': provenance.sha256_file(binary), 'runner_build': {'binary': str(binary)},
                'spv': str(spv), 'spv_sha256': provenance.sha256_file(spv),
                'shader_manifest': {'sha256': provenance.sha256_file(spv), 'identity': {
                    'source_sha256': provenance.sha256_file(Path(calibration.__file__).with_name('kernel.comp')),
                    'defines': {'PATTERN': 0, 'CHAINS': 8, 'CLOCK': 8, 'FAULT': 0}}}}

    def create(block=0, work=256):
        directory = tmp_path / f'b{block}_w{work}'
        directory.mkdir()
        duration = {128: 25000, 256: 45000, 512: 85000}[work]
        delta = (duration - 5000) // 20  # shader REALTIME 50 MHz, Vulkan timestamp 100 MHz
        windows = [[block * 100_000_000 + work * 1000 + rep * 100_000,
                    block * 100_000_000 + work * 1000 + rep * 100_000 + duration] for rep in range(3)]
        result = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': 'time', 'status': 'ok',
                  'control': 'normal', 'device': 'CPU fixture, not hardware calibration',
                  'device_id': 29822, 'vendor_id': 4098, 'driver_info': 'synthetic', 'count': 64,
                  'local_size': 64, 'workgroups': 1, 'subgroup_size': 64, 'required_subgroup_size': 64,
                  'full_subgroups': True, 'batch': 1, 'preroll': 0, 'clock_stamps': True,
                  'stamp_stride_bytes': 64, 'stamp_rows': 1, 'oracle_mode': 'float',
                  'oracle_passed': True, 'warmup': 2, 'repetitions': 3,
                  'readbacks_checked': 5, 'mismatched_invocations': [0] * 5, 'iterations': work,
                  'reps_ns': [duration] * 3, 'reps_host_ns': windows,
                  'timestamp_period_ns': 10, 'timestamp_valid_bits': 64,
                  'representations': [{'name': 'Assembly', 'is_text': True, 'file': str(directory / 'assembly.txt')}]}
        record = {'mode': 'time', 'control': 'normal', 'returncode': 0, 'gpu_reset': False,
                  'profile': 'stock', 'iterations': work, 'count': 64, 'identity': identity, 'raw': result}
        (directory / 'result.json').write_text(json.dumps(result))
        (directory / 'record.json').write_text(json.dumps(record))
        (directory / 'assembly.txt').write_bytes(raw_isa)
        (directory / 'result.json.input.bin').write_bytes(oracle.input_bytes(64, work))
        (directory / 'result.json.output.bin').write_bytes(oracle.expected_bytes(64, work))
        for rep in range(3):
            start = block * 10_000_002 + work * 100 + rep * 5000 + 1
            end = start + delta
            words = (100, 8000, start, 0, end, 0, 64, 0, 9000, 9008, end + 4, 0, end + 6, 0, 64, 0xa5c30001)
            (directory / f'result.json.stamps.{2 + rep}.bin').write_bytes(clock_stamps.ROW.pack(*words))
        return directory
    return create


def rewrite(directory, **values):
    result = json.loads((directory / 'result.json').read_text())
    result.update(values)
    record = json.loads((directory / 'record.json').read_text())
    record['raw'] = result
    (directory / 'result.json').write_text(json.dumps(result))
    (directory / 'record.json').write_text(json.dumps(record))


def test_extracts_independently_checked_timed_pair(factory):
    directory = factory()
    data = calibration.observation(directory)
    assert data['duration_ns'] == 45000 and data['realtime_ticks'] == 2000
    assert data['realtime_end'] - data['realtime_start'] == 2000
    assert data['rep'] == 1 and data['python_last_readback_checked']
    assert len(data['evidence_sha256']) == 8


@pytest.mark.parametrize('fault', ['batch', 'untimed', 'snapshot', 'input', 'output', 'poison', 'spv',
                                  'binary', 'driver', 'window', 'duration', 'shader_shape', 'isa'])
def test_reader_rejects_plausible_wrong_calibration(factory, fault):
    directory = factory()
    record = json.loads((directory / 'record.json').read_text())
    if fault == 'batch':
        rewrite(directory, batch=2)
    elif fault == 'untimed':
        rewrite(directory, mode='validate')
    elif fault == 'snapshot':
        result = json.loads((directory / 'result.json').read_text())
        result['reps_ns'][1] = 1
        (directory / 'result.json').write_text(json.dumps(result))
    elif fault in ('input', 'output'):
        (directory / f'result.json.{fault}.bin').write_bytes(bytes(1024))
    elif fault == 'poison':
        (directory / 'result.json.stamps.3.bin').write_bytes(bytes([255]) * 64)
    elif fault == 'spv':
        Path(record['identity']['spv']).write_bytes(b'changed')
    elif fault == 'binary':
        Path(record['identity']['runner_build']['binary']).write_bytes(b'changed')
    elif fault == 'driver':
        Path(next(iter(record['identity']['driver_files']))).write_bytes(b'changed')
    elif fault == 'window':
        rewrite(directory, reps_host_ns=[[20, 10]] * 3)
    elif fault == 'duration':
        rewrite(directory, reps_ns=[0] * 3)
    elif fault == 'shader_shape':
        record['identity']['shader_manifest']['identity']['defines']['CHAINS'] = 4
        (directory / 'record.json').write_text(json.dumps(record))
    elif fault == 'isa':
        path = directory / 'assembly.txt'
        path.write_text(path.read_text().replace('v_fma_f32', 'v_add_f32', 1))
    with pytest.raises(calibration.CalibrationError):
        calibration.observation(directory)


def test_fit_uses_shader_frequency_and_bound_without_granting_quiet_validity(factory, tmp_path, monkeypatch):
    blocks = [[factory(block, work) for work in calibration.WORK_LEVELS] for block in range(10)]
    fit = calibration.fit_records(blocks)
    assert fit['fit']['frequency_hz'] == pytest.approx(50e6)
    assert fit['fit']['resolution_bound_ticks'] == 2
    assert fit['resolution_evidence']['observations'] == 30
    assert fit['valid_independent_quiet_runs'] == 0 and fit['timing_qualified'] is False
    assert fit['qualification'] == 'recorded_pair_fit_only_requires_quiet_run_provenance'
    with pytest.raises(calibration.CalibrationError, match='ten recorded'):
        calibration.fit_records(blocks[:9])
    with pytest.raises(calibration.CalibrationError, match='reused'):
        calibration.fit_records([blocks[0]] * 10)

    class Session:
        def record_artifact(self, *args, **kwargs):
            pass

    manifest = tmp_path / 'records.json'
    manifest.write_text(json.dumps({'blocks': [[str(p) for p in block] for block in blocks]}))
    monkeypatch.setattr(paths, 'data_dir', lambda: tmp_path / 'data')
    report = calibration.record_fit(Session(), 'fit', manifest)
    assert report['status'] == 'recorded_pairs_fitted_quiet_validity_unproven'
    with pytest.raises(calibration.CalibrationError, match='overwrite'):
        calibration.record_fit(Session(), 'fit', manifest)
    rewrite(blocks[-1][-1], driver_info='different driver epoch')
    with pytest.raises(calibration.CalibrationError, match='identity changed'):
        calibration.fit_records(blocks)


def test_resolution_aliasing_and_epoch_reversal_are_independently_checked():
    samples = [{'realtime_start': start, 'realtime_end': start + 12, 'realtime_ticks': 12,
                'host_window_ns': [index * 100, index * 100 + 20]}
               for index, start in enumerate((101, 125, 149))]
    result = calibration.resolution_bound(samples)
    assert result['bound_ticks'] == 12
    assert result['interpretation'] == 'upper_bound_under_model_not_exact_resolution'
    samples.append({'realtime_start': 163, 'realtime_end': 165, 'realtime_ticks': 2,
                    'host_window_ns': [400, 420]})
    assert calibration.resolution_bound(samples)['bound_ticks'] == 2
    samples[-1].update(realtime_start=99, realtime_end=101)
    with pytest.raises(calibration.CalibrationError, match='epoch'):
        calibration.resolution_bound(samples)
