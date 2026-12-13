"""MB-065 local recorded-pair calibration analysis; never dispatches or qualifies timing.

Arithmetic is a deliberate owner-local copy, independently tested here. There
are no sibling benchmark imports. Quiet-run validity remains a separate gate.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from itertools import pairwise
from pathlib import Path
from statistics import fmean, median

from core import paths, provenance
from core.errors import TccError

from . import clock_path, clock_stamps, compile, isa, oracle
from .build import FmaOperandError

WORK_LEVELS = (128, 256, 512)


class CalibrationError(FmaOperandError):
    """Recorded data cannot establish this owner's calibration model."""


def fit_frequency(blocks: list[list[dict]], timestamp_period_ns: float, *,
                           resamples: int = 2000, seed: int = 42) -> dict:
    """Estimate REALTIME Hz from independently timestamped, variable-length dispatches.

    Every independent block supplies the same >=3 work levels, each a single
    dispatch's Vulkan timestamp duration in ns and its shader REALTIME tick span.
    The fitted intercept absorbs constant dispatch/bracket overhead. Whole-block
    bootstrap gives the 95% interval. This arithmetic alone does not verify the
    raw records, quiet-run isolation, shader identity or timing gates.
    """
    if len(blocks) < 10 or not math.isfinite(timestamp_period_ns) or timestamp_period_ns <= 0:
        raise CalibrationError("at least ten independent blocks and a positive timestamp period required")
    if resamples < 100:
        raise CalibrationError("at least 100 bootstrap resamples required")
    slopes, residuals, levels = [], [], None
    for block in blocks:
        try:
            samples = sorted(block, key=lambda item: item['work'])
            work = [item['work'] for item in samples]
            xs = [float(item['duration_ns']) for item in samples]
            ys = [float(item['realtime_ticks']) for item in samples]
        except (KeyError, TypeError, ValueError) as exc:
            raise CalibrationError("malformed calibration observation") from exc
        if (len(work) < 3 or any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in work)
                or len(set(work)) != len(work) or (levels is not None and work != levels)):
            raise CalibrationError("blocks require the same three or more distinct positive work levels")
        levels = work
        if any(not math.isfinite(x) or x <= 0 for x in xs + ys):
            raise CalibrationError("calibration observations must be positive and finite")
        if any(b <= a for a, b in pairwise(xs)) or any(b <= a for a, b in pairwise(ys)):
            raise CalibrationError("duration and realtime ticks must increase with work")
        span = xs[-1] - xs[0]
        if span < 1000 * timestamp_period_ns:
            raise CalibrationError("calibration duration range is too small for timestamp resolution")
        mx, my = fmean(xs), fmean(ys)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum((x - mx) ** 2 for x in xs)
        residual = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys, strict=True)) / (ys[-1] - ys[0])
        if slope <= 0 or residual > 0.01:
            raise CalibrationError("calibration fit is nonlinear by more than 1% of its measured range")
        slopes.append(slope * 1e9)
        residuals.append(residual)
    rng = random.Random(seed)
    boots = sorted(median(rng.choices(slopes, k=len(slopes))) for _ in range(resamples))
    low, high = boots[int(0.025 * resamples)], boots[int(0.975 * resamples) - 1]
    estimate = median(slopes)
    return {"frequency_hz": estimate, "ci95_hz": [low, high], "blocks": len(blocks),
            "resolution_bound_ticks": None, "resolution_status": "not_established_by_frequency_fit",
            "work_levels": levels, "max_fit_residual_pct": max(residuals) * 100,
            "interval_width_pct": (high - low) / estimate * 100,
            "resamples": resamples, "seed": seed,
            "qualification": "arithmetic_only_requires_raw_provenance_and_quiet_run_validation"}



def resolution_bound(samples: list[dict]) -> dict:
    """Derive a conservative integer quantum bound under the uniform counter model.

    For a fixed-step counter, q divides every difference between returned
    values. Their GCD is therefore a multiple of q, hence an upper bound, even
    when sampling aliases the actual step. It is not an exact resolution claim.
    Callers must verify raw provenance, device identity and independent runs.
    """
    if not samples:
        raise CalibrationError('resolution requires raw endpoint observations')
    points, windows = [], []
    for sample in samples:
        try:
            start, end = sample['realtime_start'], sample['realtime_end']
            window = sample['host_window_ns']
            if (type(start) is not int or type(end) is not int or not 0 <= start < end < 1 << 64
                    or end - start != sample['realtime_ticks'] or not isinstance(window, list)
                    or len(window) != 2 or any(type(x) is not int for x in window)
                    or not 0 <= window[0] < window[1]):
                raise ValueError('invalid endpoint or host window')
        except (KeyError, TypeError, ValueError) as exc:
            raise CalibrationError(f'invalid resolution evidence: {exc}') from exc
        windows.append((window[0], window[1], start, end))
        points.extend((start, end))
    previous = None
    for observation in sorted(windows):
        if previous is not None and (observation[0] <= previous[1] or observation[2] < previous[3]):
            raise CalibrationError('resolution evidence overlaps or changes counter epoch')
        previous = observation
    values = sorted(set(points))
    bound = 0
    for value in values[1:]:
        bound = math.gcd(bound, value - values[0])
    if bound < 1:
        raise CalibrationError('resolution evidence has no advancing endpoints')
    return {'bound_ticks': bound, 'observations': len(samples), 'distinct_values': len(values),
            'model': 'uniform_integer_step_counter', 'method': 'gcd_of_verified_absolute_endpoint_differences',
            'interpretation': 'upper_bound_under_model_not_exact_resolution', 'host_sequence_checked': True}



def observation(directory: Path, rep: int = 1) -> dict:
    """Verify one fixed calibration pair: SS/8 chains/wave64, one dispatch.

    The timed producer must retain the runner snapshot, SPIR-V path and identity.
    Untimed validation files cannot be substituted for calibration data.
    """
    directory = directory.resolve()
    result_path, record_path = directory / 'result.json', directory / 'record.json'
    try:
        result = json.loads(result_path.read_text(encoding='utf-8'))
        record = json.loads(record_path.read_text(encoding='utf-8'))
        if not isinstance(result, dict) or not isinstance(record, dict):
            raise CalibrationError('runner result and record must be objects')
        if result.get('mode') != 'time':
            raise CalibrationError('untimed validation cannot calibrate the counters')
        if record['raw'] != result:
            raise CalibrationError('runner snapshot differs from the retained result')
        wanted = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': 'time', 'status': 'ok',
                  'control': 'normal', 'device_id': 29822, 'vendor_id': 4098, 'count': 64,
                  'local_size': 64, 'workgroups': 1, 'subgroup_size': 64, 'required_subgroup_size': 64,
                  'full_subgroups': True, 'batch': 1, 'preroll': 0, 'clock_stamps': True,
                  'stamp_stride_bytes': 64, 'stamp_rows': 1, 'oracle_mode': 'float',
                  'oracle_passed': True, 'warmup': 2, 'repetitions': 3,
                  'readbacks_checked': 5, 'mismatched_invocations': [0] * 5}
        if any(key not in result or result[key] != value for key, value in wanted.items()):
            raise CalibrationError('calibration needs the frozen successful single-wave/single-dispatch timed case')
        if (record['mode'] != 'time' or record['control'] != 'normal' or record['returncode'] != 0
                or record['gpu_reset'] is not False or record['profile'] != 'stock'):
            raise CalibrationError('timed process, profile or reset evidence is invalid')
        work = result['iterations']
        if type(work) is not int or work not in WORK_LEVELS or type(rep) is not int or not 0 <= rep < 3:
            raise CalibrationError('work or repetition differs from the calibration protocol')
        if record['iterations'] != work or record['count'] != 64:
            raise CalibrationError('recorded workload differs from the runner')
        times, windows = result['reps_ns'], result['reps_host_ns']
        period, bits = result['timestamp_period_ns'], result['timestamp_valid_bits']
        if (not isinstance(times, list) or len(times) != 3 or not isinstance(windows, list) or len(windows) != 3
                or isinstance(period, bool) or not isinstance(period, (int, float))
                or not math.isfinite(period) or period <= 0 or type(bits) is not int or not 1 <= bits <= 64):
            raise CalibrationError('invalid timestamp metadata')
        duration, window = times[rep], windows[rep]
        if (isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration)
                or duration <= 0 or not isinstance(window, list) or len(window) != 2
                or any(type(x) is not int for x in window) or not 0 <= window[0] < window[1]):
            raise CalibrationError('invalid paired duration or host window')
        input_path, output_path = directory / 'result.json.input.bin', directory / 'result.json.output.bin'
        if input_path.read_bytes() != oracle.input_bytes(64, work) or oracle.mismatches(output_path.read_bytes(), 64, work):
            raise CalibrationError('independent input/output oracle rejected calibration bytes')
        identity = record['identity']
        expected_sources = {name: provenance.sha256_file(paths.repo_root() / name) for name in compile._OWNER_SOURCES}
        if identity['sources'] != expected_sources:
            raise CalibrationError('execution source identity differs from current owner')
        spv = Path(identity['spv'])
        manifest = identity['shader_manifest']
        if (manifest['identity']['defines'] != {'PATTERN': 0, 'CHAINS': 8, 'CLOCK': 8, 'FAULT': 0}
                or manifest['identity']['source_sha256'] != provenance.sha256_file(Path(__file__).with_name('kernel.comp'))
                or identity['spv_sha256'] != manifest['sha256']
                or provenance.sha256_file(spv) != identity['spv_sha256']):
            raise CalibrationError('calibration shader identity differs')
        binary = Path(identity['runner_build']['binary'])
        if provenance.sha256_file(binary) != identity['binary_sha256']:
            raise CalibrationError('calibration runner changed')
        if not identity['driver_files'] or any(provenance.sha256_file(Path(path)) != digest
                                              for path, digest in identity['driver_files'].items()):
            raise CalibrationError('calibration driver changed or is unidentified')
        assembly = compile._assembly(result, directory)
        text = assembly.read_text(encoding='utf-8')
        if not isa.audit(text, 0, 8)['passed'] or not clock_path.audit(text, 64, extended=True)['matched']:
            raise CalibrationError('calibration reported ISA fails work/clock gates')
        stamp = directory / f'result.json.stamps.{2 + rep}.bin'
        row, = clock_stamps.decode(stamp.read_bytes(), 1, 64)
        start, end = row['work_realtime']
        key = {'sources': identity['sources'], 'driver_files': identity['driver_files'],
               'binary_sha256': identity['binary_sha256'], 'spv_sha256': identity['spv_sha256'],
               'assembly_sha256': provenance.sha256_file(assembly), 'profile': record['profile'],
               'device': result['device'], 'driver_info': result['driver_info'],
               'timestamp_period_ns': period, 'timestamp_valid_bits': bits,
               'reader_sha256': provenance.sha256_file(Path(__file__))}
        return {'directory': str(directory), 'rep': rep, 'work': work, 'duration_ns': duration,
                'realtime_start': start, 'realtime_end': end, 'realtime_ticks': end - start,
                'host_window_ns': window, 'identity': key,
                'identity_sha256': hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest(),
                'python_last_readback_checked': True,
                'evidence_sha256': {str(p): provenance.sha256_file(p)
                                    for p in (result_path, record_path, input_path, output_path, assembly, stamp, spv, binary)}}
    except (OSError, ValueError, KeyError, TypeError, TccError) as exc:
        raise CalibrationError(f'invalid MB-065 calibration evidence in {directory}: {exc}') from exc


def fit_records(blocks: list[list[Path]]) -> dict:
    """Fit the recorded pairs; block independence/quiet validity is not inferred.

    One frozen middle repetition from each of three work levels is selected.
    Ten record groups are necessary but cannot alone prove ten valid quiet runs.
    """
    if not isinstance(blocks, list) or len(blocks) < 10:
        raise CalibrationError('at least ten recorded calibration blocks required')
    samples, identities, directories = [], set(), set()
    for block in blocks:
        if not isinstance(block, list) or len(block) != 3:
            raise CalibrationError('each block needs three recorded work levels')
        data = sorted((observation(Path(directory), 1) for directory in block), key=lambda item: item['work'])
        if [item['work'] for item in data] != list(WORK_LEVELS):
            raise CalibrationError('calibration work levels differ from protocol')
        for item in data:
            if item['directory'] in directories:
                raise CalibrationError('reused calibration dispatch')
            directories.add(item['directory'])
            identities.add(item['identity_sha256'])
        samples.append(data)
    if len(identities) != 1:
        raise CalibrationError('calibration shader, device, driver or timestamp identity changed')
    fit = fit_frequency(samples, samples[0][0]['identity']['timestamp_period_ns'])
    resolution = resolution_bound([item for block in samples for item in block])
    fit['resolution_bound_ticks'] = resolution['bound_ticks']
    fit['resolution_status'] = 'verified_endpoints_upper_bound_under_uniform_counter_model'
    return {'kind': 'MB-065 recorded-pair calibration fit', 'fit': fit, 'resolution_evidence': resolution,
            'observations': samples, 'selection': 'repetition 1 of each frozen work level in every record group',
            'work_levels': list(WORK_LEVELS), 'record_groups': len(blocks),
            'valid_independent_quiet_runs': 0, 'timing_qualified': False,
            'qualification': 'recorded_pair_fit_only_requires_quiet_run_provenance'}


def record_fit(session, label: str, records_path: Path) -> dict:
    """CPU-only report over a JSON object containing a `blocks` directory list."""
    import re

    from core import util

    if not isinstance(label, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', label):
        raise CalibrationError('calibration fit needs a fresh simple label')
    out = paths.data_dir() / 'microbench/fma_operand/calibration_fits' / f'{label}.json'
    if out.exists():
        raise CalibrationError(f'refusing to overwrite calibration fit: {out}')
    report = {'records_manifest': str(records_path.resolve()), 'timing_qualified': False, 'status': 'failed'}
    try:
        report['records_manifest_sha256'] = provenance.sha256_file(records_path)
        manifest = json.loads(records_path.read_text(encoding='utf-8'))
        report['result'] = fit_records(manifest['blocks'])
        report['status'] = 'recorded_pairs_fitted_quiet_validity_unproven'
    except (OSError, ValueError, KeyError, TypeError, TccError) as exc:
        report['failure'] = str(exc)
        raise CalibrationError(f'calibration fit failed: {exc}; evidence retained in {out}') from exc
    finally:
        out.parent.mkdir(parents=True, exist_ok=True)
        util.write_json(out, report)
        session.record_artifact(out, kind='fma_operand_calibration_fit', producer='microbench.fma_operand.calibration')
    return report
