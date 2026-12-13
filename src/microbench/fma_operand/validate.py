"""MB-065 exact-output and injected-FMA validation; no timing qualification."""
from __future__ import annotations

import json
import math
import re
import shutil
from contextlib import nullcontext
from pathlib import Path

from core import config, gpuclock, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session

from . import build, clock_path, clock_stamps, compile, isa, oracle, shader
from .build import FmaOperandError

CONTROLS = ('normal', 'zero-work', 'partial-write', 'corrupt-output')


def _control_readback(raw: bytes, count: int, iterations: int, control: str) -> bool:
    expected = oracle.expected_bytes(count, iterations)
    if control == 'zero-work':
        return len(raw) == len(expected) and all(math.isnan(x) for row in oracle.ROW.iter_unpack(raw) for x in row)
    if control == 'partial-write':
        return (len(raw) == len(expected) and raw[:-oracle.ROW.size] == expected[:-oracle.ROW.size]
                and all(math.isnan(x) for x in oracle.ROW.unpack(raw[-oracle.ROW.size:])))
    if control == 'corrupt-output':
        last = list(oracle.ROW.unpack(expected[-oracle.ROW.size:]))
        last[0] += 1
        return raw == expected[:-oracle.ROW.size] + oracle.ROW.pack(*last)
    raise FmaOperandError('unknown negative output control')


def case(session: Session, label: str, compile_record: Path, fault: bool = False,
         control: str = 'normal') -> dict:
    if not isinstance(label, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', label):
        raise FmaOperandError('label must be a fresh simple artifact name')
    if type(fault) is not bool:
        raise FmaOperandError('fault must be boolean')
    if control not in CONTROLS or (fault and control != 'normal'):
        raise FmaOperandError('select one known output control or the injected FMA')
    if shutil.disk_usage(paths.repo_root()).free < 20 * 1024**3:
        raise FmaOperandError('restore the 20 GiB disk reserve before validation')
    directory = paths.data_dir() / 'microbench' / 'fma_operand' / 'runs' / label
    if directory.exists():
        raise FmaOperandError(f'refusing to overwrite run: {directory}')
    try:
        prior = json.loads(compile_record.read_text(encoding='utf-8'))
        pattern, chains, subgroup, clock = (prior[k] for k in ('pattern', 'chains', 'subgroup', 'clock'))
        if prior['static_passed'] is not True or prior['returncode'] != 0 or prior['gpu_reset'] is not False:
            raise FmaOperandError('compile record did not pass')
        if subgroup not in (32, 64) or clock not in (0, 8):
            raise FmaOperandError('invalid recorded configuration')
        compile_data = json.loads((compile_record.parent / 'result.json').read_text(encoding='utf-8'))
        compile._check_result(compile_data, subgroup, clock)
        assembly = compile._assembly(compile_data, compile_record.parent)
        if provenance.sha256_file(assembly) != prior['assembly_sha256'] or not isa.audit(
                assembly.read_text(encoding='utf-8'), pattern, chains)['passed']:
            raise FmaOperandError('recorded compile assembly changed or no longer passes')
    except (OSError, ValueError, KeyError, TypeError, TccError) as exc:
        raise FmaOperandError(f'invalid compile evidence: {exc}') from exc
    normal_spv = shader.variant(session, pattern, chains, clock)
    runner = build.build(session)
    binary = Path(runner['binary'])
    profile_name = 'stock-wave32-novopd' if subgroup == 32 else 'stock'
    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    current = {'sources': {name: provenance.sha256_file(paths.repo_root() / name) for name in compile._OWNER_SOURCES},
               'driver_files': compile._driver_files(env), 'binary_sha256': provenance.sha256_file(binary),
               'spv_sha256': provenance.sha256_file(normal_spv), 'runner_build': runner,
               'shader_manifest': json.loads(normal_spv.with_suffix('.json').read_text(encoding='utf-8'))}
    if prior.get('identity') != current or prior.get('profile') != profile_name:
        raise FmaOperandError('compile evidence does not match current sources, shader, driver or runner')
    spv = shader.variant(session, pattern, chains, clock, fault=int(fault))
    count, iterations = 64, 64
    negative = fault or control != 'normal'
    warmup, repetitions = (0, 1) if negative else (1, 2)
    directory.mkdir(parents=True)
    out = directory / 'result.json'
    argv = [str(binary), '--spv', str(spv), '--out', str(out), '--mode', 'validate', '--control', control,
            '--count', str(count), '--iterations', str(iterations), '--warmup', str(warmup),
            '--repetitions', str(repetitions), '--subgroup-size', str(subgroup), '--full-subgroups', '1']
    if clock == 8:
        argv += ['--clock', '2']
    lease = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with lease:
        mark = gpuguard.dmesg_mark()
        process = provenance.run_recorded(session, f'fma_operand_validate_{label}', argv, env=env, timeout=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
    for artifact in sorted(directory.iterdir()):
        if artifact.is_file():
            session.record_artifact(artifact, kind='fma_operand_raw', producer='tcc-fma-operand')
    record = {'label': label, 'fault': fault, 'control': control, 'compile_record': str(compile_record.resolve()),
              'compile_record_sha256': provenance.sha256_file(compile_record), 'identity': current,
              'spv_sha256': provenance.sha256_file(spv), 'returncode': process.returncode,
              'gpu_reset': reset, 'reset_excerpt': excerpt, 'passed': False,
              'scope': 'untimed exact-output validation; no timing or twin-clock qualification'}
    record_path = directory / 'record.json'
    try:
        if reset is not False:
            raise FmaOperandError('GPU reset detected or reset log unavailable')
        data = json.loads(out.read_text(encoding='utf-8'))
        # Validate the compile metadata fields against the actual dispatch too.
        compile_view = dict(data, mode='compile', control='normal', status='compiled', oracle_passed=None, reps_ns=[])
        compile._check_result(compile_view, subgroup, clock)
        if data.get('mode') != 'validate' or data.get('control') != control or data.get('reps_ns') != []:
            raise FmaOperandError('runner did not report the requested untimed validation control')
        asm = compile._assembly(data, directory)
        audit = (isa.audit_fault if fault else isa.audit)(asm.read_text(encoding='utf-8'), pattern, chains)
        record['assembly_sha256'] = provenance.sha256_file(asm)
        record['static_audit'] = audit
        if clock == 8:
            record['clock_path_diagnostic'] = clock_path.audit(
                asm.read_text(encoding='utf-8'), subgroup, extended=True)
        if not audit['passed']:
            raise FmaOperandError(f'validation ISA gate failed: {audit}')
        input_bytes = Path(str(out) + '.input.bin').read_bytes()
        output_bytes = Path(str(out) + '.output.bin').read_bytes()
        if input_bytes != oracle.input_bytes(count, iterations):
            raise FmaOperandError('runner input does not match the independent oracle')
        wrong = oracle.mismatches(output_bytes, count, iterations)
        record['mismatches'] = wrong
        if fault:
            if (process.returncode != 3 or data.get('status') != 'mismatch'
                    or data.get('oracle_passed') is not False or data.get('readbacks_checked') != 1
                    or data.get('mismatched_invocations') != [count] or wrong != list(range(count))):
                raise FmaOperandError('injected FMA was not rejected on every lane by both oracles')
        elif control != 'normal':
            wanted_wrong = list(range(count)) if control == 'zero-work' else [count - 1]
            if (process.returncode != 3 or data.get('status') != 'mismatch'
                    or data.get('oracle_passed') is not False or data.get('readbacks_checked') != 1
                    or data.get('mismatched_invocations') != [len(wanted_wrong)] or wrong != wanted_wrong
                    or not _control_readback(output_bytes, count, iterations, control)):
                raise FmaOperandError(f'negative output control {control} escaped or produced unexpected bytes')
        elif (process.returncode != 0 or data.get('status') != 'ok' or data.get('oracle_passed') is not True
              or data.get('readbacks_checked') != warmup + repetitions
              or data.get('mismatched_invocations') != [0] * (warmup + repetitions) or wrong):
            raise FmaOperandError('exact output was not accepted by both oracles for every readback')
        if clock == 8 and not negative:
            waves = 64 // subgroup
            if data.get('clock_stamps') is not True or data.get('stamp_rows') != waves:
                raise FmaOperandError('runner did not report the expected clock stamp rows')
            record['stamp_files'] = []
            for index in range(warmup + repetitions):
                stamp = Path(str(out) + f'.stamps.{index}.bin')
                rows = clock_stamps.decode(stamp.read_bytes(), waves, subgroup)
                record['stamp_files'].append({'path': str(stamp), 'sha256': provenance.sha256_file(stamp),
                                              'rows': len(rows)})
        record['passed'] = True
    except (OSError, ValueError, KeyError, TypeError, TccError) as exc:
        record['failure'] = str(exc)
        raise FmaOperandError(f'{exc}; evidence retained in {directory}') from exc
    finally:
        util.write_json(record_path, record)
        session.record_artifact(record_path, kind='fma_operand_validation', producer='microbench.fma_operand.validate')
    return record
