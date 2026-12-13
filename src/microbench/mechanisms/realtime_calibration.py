"""Read same-dispatch REALTIME calibration evidence from mechanisms runner files.

This module cannot grant a timing qualification. Its caller must still establish
that observations belong to independent, valid quiet runs in one frozen session.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from core import provenance

from . import analyze, clock_stamps, explore, oracle, run

# One wave, the same MB-039 CLOCK=6 shader and three runtime trip counts. These
# are a starting protocol for a fresh plan; actual clock/timestamp resolution,
# linearity, budget and the final ISA bracket must pass before use.
WORK_LEVELS = (2048, 4096, 8192)
RESOLUTION_PROTOCOL = {'model': 'uniform_integer_step_counter',
                       'method': 'gcd_of_verified_absolute_endpoint_differences',
                       'selection': 'same_frozen_repetition_as_frequency_fit'}


def resolution_bound(samples: list[dict]) -> dict:
    """Derive a conservative integer quantum bound under the uniform counter model.

    For a fixed-step counter, q divides every difference between returned
    values. Their GCD is therefore a multiple of q, hence an upper bound, even
    when sampling aliases the actual step. It is not an exact resolution claim.
    Callers must verify raw provenance, device identity and independent runs.
    """
    if not samples:
        raise clock_stamps.ClockStampError('resolution requires raw endpoint observations')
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
            raise clock_stamps.ClockStampError(f'invalid resolution evidence: {exc}') from exc
        windows.append((window[0], window[1], start, end))
        points.extend((start, end))
    previous = None
    for observation in sorted(windows):
        if previous is not None and (observation[0] <= previous[1] or observation[2] < previous[3]):
            raise clock_stamps.ClockStampError('resolution evidence overlaps or changes counter epoch')
        previous = observation
    values = sorted(set(points))
    bound = 0
    for value in values[1:]:
        bound = math.gcd(bound, value - values[0])
    if bound < 1:
        raise clock_stamps.ClockStampError('resolution evidence has no advancing endpoints')
    return {'bound_ticks': bound, 'observations': len(samples), 'distinct_values': len(values),
            'model': 'uniform_integer_step_counter', 'method': 'gcd_of_verified_absolute_endpoint_differences',
            'interpretation': 'upper_bound_under_model_not_exact_resolution', 'host_sequence_checked': True}


def prepare(session, tag: str) -> dict:
    """Compile and validate the frozen calibration specimen before a quiet run."""
    from . import clock_twin  # local: clock_twin uses the quiet owner

    source = 'kernel_fma_multiplicand.comp'
    common = {'SERIAL': 1, 'FAULT': 0, 'GUARD': 1}
    spvs = {clock: run.variant_spv(session, source, {**common, 'CLOCK': clock}, 'vulkan1.2')
            for clock in (0, 6)}
    static = {clock: run.dispatch(session, 'stock', f'{tag}_calstatic_c{clock}', spvs[clock], 64, 64,
                                  mode='compile', clock=clock != 0, required_subgroup=64, full_subgroups=True)
              for clock in (0, 6)}
    assemblies = {clock: analyze.final_assembly(static[clock], lambda p: Path(p).read_text(encoding='utf-8'))
                  for clock in (0, 6)}
    gate = explore.definition()['ladders']['MB-039t-s1']['work_loop_gate']
    bracket = clock_twin.bracket_audit(assemblies[0], assemblies[6], gate, serial=1)
    if not bracket['passed']:
        raise clock_stamps.ClockStampError(f'calibration ISA bracket failed: {bracket.get("reason")}')
    digests = {clock: explore.code_digest(assemblies[clock]) for clock in (0, 6)}
    validations = []
    for work in WORK_LEVELS:
        rows = [run.dispatch(session, 'stock', f'{tag}_calvalidate_w{work}_c{clock}', spvs[clock], 64, work,
                             mode='validate', warmup=1, repetitions=1, batch=1, clock=clock != 0,
                             required_subgroup=64, full_subgroups=True) for clock in (0, 6)]
        for clock, row in zip((0, 6), rows, strict=True):
            asm = analyze.final_assembly(row, lambda p: Path(p).read_text(encoding='utf-8'))
            if explore.code_digest(asm) != digests[clock]:
                raise clock_stamps.ClockStampError('calibration validation ISA differs from its static compile')
        for suffix in ('input', 'output'):
            files = [Path(row['run_directory']) / f'result.json.{suffix}.bin' for row in rows]
            if provenance.sha256_file(files[0]) != provenance.sha256_file(files[1]):
                raise clock_stamps.ClockStampError(f'calibration plain/twin {suffix} differs at work {work}')
        validations.append({'work': work, 'directories': [row['run_directory'] for row in rows]})
    return {'kind': 'realtime_calibration_plan', 'work_levels': list(WORK_LEVELS),
            'resolution_protocol': dict(RESOLUTION_PROTOCOL),
            'spv': str(spvs[6]), 'spv_sha256': provenance.sha256_file(spvs[6]),
            'code_sha256': digests[6], 'bracket': bracket, 'validations': validations,
            'qualification': 'untimed_only'}


def capture(session, tag: str, spv: Path, expected_spv: str, expected_code: str, *, reverse: bool = False) -> dict:
    """Collect paired single-dispatch calibration samples inside a quiet step.

    The caller owns the frozen plan, final-ISA bracket gate, elapsed-time budget,
    cache flush and sampler, and must retain the result in that step's evidence.
    This function alone cannot verify the quiet run or qualify a frequency.
    """
    from . import quiet  # local: quiet owns the enclosing step

    env = quiet.quiet_env()
    if env['TCC_CLOCK_PROFILE'] != 'max':
        raise clock_stamps.ClockStampError('calibration capture requires the max quiet-run profile')
    return _capture(session, tag, spv, expected_spv, expected_code, env, reverse)


def rehearse(session, tag: str, spv: Path, expected_spv: str, expected_code: str) -> dict:
    """Exercise the same calls for plan sizing; these measurements are never data."""
    env = {'TCC_QUIET_RUN': 'rehearsal', 'TCC_QUIET_STEP': '0', 'TCC_CLOCK_PROFILE': 'rehearsal'}
    result = _capture(session, tag, spv, expected_spv, expected_code, env, False)
    result['qualification'] = 'rehearsal_not_data'
    return result


def _capture(session, tag: str, spv: Path, expected_spv: str, expected_code: str, env: dict,
             reverse: bool) -> dict:
    if not run._EXPLORE_ACTIVE or not run.gpuclock.lease_held():
        raise clock_stamps.ClockStampError('calibration capture requires the quiet timing lease')
    if provenance.sha256_file(spv) != expected_spv:
        raise clock_stamps.ClockStampError('calibration SPIR-V differs from the frozen plan')
    observations = []
    for work in reversed(WORK_LEVELS) if reverse else WORK_LEVELS:
        data = run.dispatch(session, 'stock', f'{tag}_realtime_w{work}', spv, 64, work,
                            mode='time', warmup=2, repetitions=3, batch=1, clock=True,
                            required_subgroup=64, full_subgroups=True)
        if explore.code_digest((Path(data['run_directory']) / 'result.json.ir2.txt').read_text()) != expected_code:
            raise clock_stamps.ClockStampError('calibration ISA differs from the frozen plan')
        observations.append([observation(Path(data['run_directory']), rep) for rep in range(3)])
    identities = {sample['identity_sha256'] for level in observations for sample in level}
    if len(identities) != 1:
        raise clock_stamps.ClockStampError('calibration shader or device identity changed between dispatches')
    return {'kind': 'realtime_calibration_capture', 'quiet_run': env['TCC_QUIET_RUN'],
            'quiet_step': env['TCC_QUIET_STEP'], 'profile': env['TCC_CLOCK_PROFILE'],
            'work_levels': list(reversed(WORK_LEVELS)) if reverse else list(WORK_LEVELS),
            'observations': observations, 'qualification': 'unverified_until_quiet_run_and_fit_are_checked'}


def verify_capture(data: dict, plan: dict, label: str, unit: str, run_id: str, block: int) -> None:
    """Re-read every capture artifact and bind it to one planned quiet-run step."""
    expected_work = list(reversed(WORK_LEVELS)) if block % 2 else list(WORK_LEVELS)
    if (not isinstance(data, dict) or data.get('kind') != 'realtime_calibration_capture'
            or data.get('quiet_run') != run_id or data.get('quiet_step') != str(block)
            or data.get('profile') != 'max' or data.get('work_levels') != expected_work
            or not isinstance(data.get('observations'), list) or len(data['observations']) != len(expected_work)):
        raise clock_stamps.ClockStampError('calibration capture does not match its quiet-run step')
    identities, directories, previous_end = set(), set(), None
    for work, samples in zip(expected_work, data['observations'], strict=True):
        if not isinstance(samples, list) or len(samples) != 3:
            raise clock_stamps.ClockStampError('calibration needs three recorded repetitions per work level')
        expected_name = f'q{label}_{unit}_{run_id}_s{block}_realtime_w{work}'
        for rep, stored in enumerate(samples):
            if not isinstance(stored, dict) or not isinstance(stored.get('directory'), str):
                raise clock_stamps.ClockStampError('calibration observation is malformed')
            directory = Path(stored['directory'])
            if directory != run.run_directory(expected_name):
                raise clock_stamps.ClockStampError('calibration directory does not belong to this quiet step')
            fresh = observation(directory, rep)
            if (fresh != stored or fresh['work'] != work
                    or fresh['identity']['identity']['spv_sha256'] != plan['spv_sha256']
                    or fresh['identity']['assembly_code_digest'] != plan['code_sha256']):
                raise clock_stamps.ClockStampError('calibration artifact or frozen shader identity changed')
            if previous_end is not None and fresh['host_window_ns'][0] <= previous_end:
                raise clock_stamps.ClockStampError('calibration host windows are not sequential')
            previous_end = fresh['host_window_ns'][1]
            identities.add(fresh['identity_sha256'])
            directories.add(str(directory))
    if len(identities) != 1 or len(directories) != len(WORK_LEVELS):
        raise clock_stamps.ClockStampError('calibration mixes shader identities or reuses dispatches')


def verify_workload_identity(base: Path, unit: dict, run_ids: list[str], calibration_identity: dict) -> None:
    """Bind every retained timed workload dispatch to the calibration device/runner."""
    cached = {}
    for run_id in run_ids:
        for step_path in sorted((base / unit['id'] / run_id).glob('step*.json')):
            for row in json.loads(step_path.read_text(encoding='utf-8'))['rows']:
                directory = Path(row['run_directory'])
                if directory not in cached:
                    result_path = directory / 'result.json'
                    result = json.loads(result_path.read_text(encoding='utf-8'))
                    record = json.loads((directory / 'record.json').read_text(encoding='utf-8'))
                    identity = record['identity']
                    reference = calibration_identity['identity']
                    if (record['raw'] != result or record['returncode'] != 0 or record['gpu_reset'] is not False
                            or record['mode'] != 'time' or record['control'] != 'normal'
                            or result['mode'] != 'time' or result['status'] != 'ok'
                            or any(identity[k] != reference[k]
                                   for k in ('sources', 'orchestration', 'binary_sha256', 'driver_files'))
                            or any(result[k] != calibration_identity[k]
                                   for k in ('device', 'device_id', 'vendor_id', 'driver_info',
                                             'timestamp_period_ns', 'timestamp_valid_bits'))
                            or provenance.sha256_file(Path(identity['spv'])) != identity['spv_sha256']):
                        raise clock_stamps.ClockStampError('workload device, driver or runner differs from calibration')
                    assembly = (directory / 'result.json.ir2.txt').read_text(encoding='utf-8')
                    code = explore.code_digest(assembly)
                    run._check_oracles(result, directory, result_path, result['count'], result['iterations'],
                                       result['warmup'], result['repetitions'], 'normal', 0,
                                       result['oracle_mode'])
                    cached[directory] = (result, record, code)
                result, record, code = cached[directory]
                rep = row['rep']
                profile, _subgroup = explore.split_slot(row['slot'])
                if (type(rep) is not int or not 0 <= rep < result['repetitions']
                        or record['profile'] != profile or result['batch'] != row['batch']
                        or result['warmup'] != unit['warmup'] or result['subgroup_size'] != row['subgroup_size']
                        or code != row['code_sha256']
                        or not math.isclose(result['reps_ns'][rep] / result['batch'], row['gpu_ns_per_dispatch'],
                                            rel_tol=1e-12, abs_tol=1e-9)):
                    raise clock_stamps.ClockStampError('workload row does not match its runner evidence')


def fit_quiet_runs(label: str, unit_id: str) -> dict:
    """Fit one preselected repetition from step zero of each validated quiet run.

    The independent unit is the whole quiet run, not an individual repetition or
    step. This is an exploratory fit; linking it to the workload's device/driver,
    accepting uncertainty, and enabling the twin gate remain separate checks.
    """
    from . import quiet

    root = quiet.root(label)
    try:
        plan = json.loads((root / 'plan.json').read_text(encoding='utf-8'))
        unit = next(u for u in plan['units'] if u['id'] == unit_id)
        if unit.get('status') != 'ok' or not unit.get('realtime_calibration'):
            raise clock_stamps.ClockStampError('unit has no frozen REALTIME calibration specimen')
        if unit['realtime_calibration'].get('resolution_protocol') != RESOLUTION_PROTOCOL:
            raise clock_stamps.ClockStampError('plan has no frozen counter-resolution protocol')
        good, bad = quiet.collect(label, unit, len(plan['battery']['rotation']))
        required = max(10, int(plan['battery']['runs_per_unit']))
        if len(good) < required:
            raise clock_stamps.ClockStampError(f'need {required} independent valid runs, have {len(good)}')
        blocks, identities, inputs = [], set(), []
        for run_id in sorted(good):
            step_path = root / unit_id / run_id / 'step00.json'
            step = json.loads(step_path.read_text(encoding='utf-8'))
            captured = step['realtime_calibration']
            verify_capture(captured, unit['realtime_calibration'], label, unit_id, run_id, 0)
            selected = [samples[1] for samples in captured['observations']]
            blocks.append(selected)
            identities.update(s['identity_sha256'] for s in selected)
            inputs.append({'run_id': run_id, 'step_sha256': provenance.sha256_file(step_path)})
        if len(identities) != 1:
            raise clock_stamps.ClockStampError('calibration identity differs between quiet runs')
        verify_workload_identity(root, unit, sorted(good), blocks[0][0]['identity'])
        timestamp_period = blocks[0][0]['identity']['timestamp_period_ns']
        fit = clock_stamps.fit_realtime_frequency(blocks, timestamp_period)
        resolution = resolution_bound([sample for block in blocks for sample in block])
        fit['resolution_bound_ticks'] = resolution['bound_ticks']
        fit['resolution_status'] = 'verified_endpoints_upper_bound_under_uniform_counter_model'
        return {'kind': 'realtime_calibration_quiet_fit', 'label': label, 'unit': unit_id,
                'plan_sha256': provenance.sha256_file(root / 'plan.json'), 'inputs': inputs,
                'invalid_runs': bad, 'identity_sha256': next(iter(identities)), 'fit': fit,
                'resolution_evidence': resolution,
                'selection': 'step 0, repetition 1 of each work level, one block per valid quiet run',
                'qualification': 'exploratory_fit_workload_identity_checked_twin_gate_closed'}
    except (OSError, KeyError, TypeError, ValueError, StopIteration, run.MechanismsError) as exc:
        raise clock_stamps.ClockStampError(f'cannot fit quiet calibration for {label}/{unit_id}: {exc}') from exc


def observation(directory: Path, rep: int) -> dict:
    """Read one timestamp/stamp pair from a single-wave, single-dispatch repetition.

    The raw result and recorded snapshot must agree, both output oracles must
    have passed, and the saved SPIR-V and assembly are content identified. A
    batch of multiple dispatches is never acceptable: its stamp contains only
    the final dispatch while its timestamp covers all of them.
    """
    result_path = directory / 'result.json'
    record_path = directory / 'record.json'
    try:
        result = json.loads(result_path.read_text(encoding='utf-8'))
        record = json.loads(record_path.read_text(encoding='utf-8'))
        if not isinstance(result, dict) or not isinstance(record, dict) or record['raw'] != result:
            raise clock_stamps.ClockStampError('runner result and recorded snapshot disagree')
        if (record['mode'] != 'time' or record['control'] != 'normal' or record['returncode'] != 0
                or record['gpu_reset'] is not False or result['mode'] != 'time' or result['status'] != 'ok'
                or result['control'] != 'normal' or result['batch'] != 1 or result['preroll'] != 0
                or result['count'] != 64 or result['workgroups'] != 1 or result['local_size'] != 64
                or result['subgroup_size'] != 64 or result['required_subgroup_size'] != 64
                or result['stamp_rows'] != 1 or result['clock_stamps'] is not True
                or result['full_subgroups'] is not True or result['oracle_mode'] != 'float'):
            raise clock_stamps.ClockStampError('calibration requires a successful single-dispatch, single-wave run')
        work, warmup, repetitions = result['iterations'], result['warmup'], result['repetitions']
        if (type(work) is not int or work <= 0 or work % 4 or type(warmup) is not int or warmup < 0
                or type(repetitions) is not int or repetitions < 1 or type(rep) is not int
                or not 0 <= rep < repetitions or record['iterations'] != work or record['count'] != 64):
            raise clock_stamps.ClockStampError('invalid work, repetition or recorded dispatch identity')
        times, windows = result['reps_ns'], result['reps_host_ns']
        period, bits = result['timestamp_period_ns'], result['timestamp_valid_bits']
        if (not isinstance(times, list) or len(times) != repetitions or not isinstance(windows, list)
                or len(windows) != repetitions or isinstance(period, bool) or not isinstance(period, (int, float))
                or not math.isfinite(period) or period <= 0 or type(bits) is not int or not 1 <= bits <= 64):
            raise clock_stamps.ClockStampError('invalid timestamp metadata')
        duration = times[rep]
        window = windows[rep]
        if (isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration)
                or duration <= 0 or not isinstance(window, list) or len(window) != 2
                or any(type(x) is not int for x in window) or window[1] <= window[0]):
            raise clock_stamps.ClockStampError('invalid paired duration or host window')
        run._check_oracles(result, directory, result_path, 64, work, warmup, repetitions, 'normal', 0)
        input_path = directory / 'result.json.input.bin'
        if input_path.read_bytes() != oracle.input_buffer(64):
            raise clock_stamps.ClockStampError('saved calibration input does not match the independent oracle')
        identity = record['identity']
        spv = Path(identity['spv'])
        if provenance.sha256_file(spv) != identity['spv_sha256']:
            raise clock_stamps.ClockStampError('saved SPIR-V identity changed')
        assembly_path = directory / 'result.json.ir2.txt'
        assembly = assembly_path.read_text(encoding='utf-8')
        stamp_path = directory / f'result.json.stamps.{warmup + rep}.bin'
        raw = stamp_path.read_bytes()
        if len(raw) != clock_stamps.ROW.size:
            raise clock_stamps.ClockStampError('stamp file does not contain exactly one wave')
        c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved = clock_stamps.ROW.unpack(raw)
        if (any(x == clock_stamps.POISON for x in (c0, c1, r0lo, r0hi, r1lo, r1hi, width))
                or c0 > clock_stamps.CYCLE_MASK or c1 > clock_stamps.CYCLE_MASK or width != 64 or reserved != 0):
            raise clock_stamps.ClockStampError('invalid, poisoned or wrong-wave stamp')
        r0, r1 = r0lo | r0hi << 32, r1lo | r1hi << 32
        if r1 <= r0:
            raise clock_stamps.ClockStampError('REALTIME did not advance')
        key = {'identity': identity, 'profile': record['profile'],
               'device': result['device'], 'device_id': result['device_id'], 'vendor_id': result['vendor_id'],
               'driver_info': result['driver_info'], 'timestamp_period_ns': period, 'timestamp_valid_bits': bits,
               'assembly_code_digest': explore.code_digest(assembly)}
        canonical = json.dumps(key, sort_keys=True, separators=(',', ':')).encode()
        return {'work': work, 'duration_ns': duration, 'realtime_ticks': r1 - r0,
                'realtime_start': r0, 'realtime_end': r1, 'rep': rep,
                'host_window_ns': window, 'identity_sha256': hashlib.sha256(canonical).hexdigest(),
                'identity': key, 'directory': str(directory),
                'evidence_sha256': {str(p): provenance.sha256_file(p)
                                    for p in (result_path, record_path, assembly_path, stamp_path, input_path,
                                              directory / 'result.json.output.bin')}}
    except (OSError, KeyError, TypeError, ValueError, run.MechanismsError) as exc:
        raise clock_stamps.ClockStampError(f'invalid calibration evidence in {directory}: {exc}') from exc
