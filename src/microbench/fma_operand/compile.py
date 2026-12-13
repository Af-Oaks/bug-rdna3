"""Recorded target-ISA compilation for MB-065; never dispatches a shader."""
from __future__ import annotations

import json
import re
import shutil
from contextlib import nullcontext
from pathlib import Path

from core import config, gpuclock, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session

from . import build, clock_path, isa, shader
from .build import FmaOperandError

_OWNER_SOURCES = ('src/microbench/fma_operand/runner.cpp', 'src/microbench/fma_operand/kernel.comp',
                  'src/microbench/fma_operand/oracle.py', 'src/microbench/fma_operand/isa.py',
                  'src/microbench/fma_operand/cfg.py', 'src/microbench/fma_operand/shader.py',
                  'src/microbench/fma_operand/clock_path.py', 'src/microbench/fma_operand/clock_packing.py',
                  'src/microbench/fma_operand/clock_stamps.py',
                  'src/microbench/fma_operand/loop_compare.py',
                  'src/microbench/fma_operand/build.py', 'src/microbench/fma_operand/compile.py',
                  'src/microbench/fma_operand/validate.py',
                  'src/core/config.py', 'src/core/provenance.py', 'src/core/gpuclock.py',
                  'src/core/gpuguard.py', 'src/core/session.py')


def _driver_files(env: dict[str, str]) -> dict[str, str]:
    result = {}
    for item in filter(None, env.get('VK_ICD_FILENAMES', '').split(':')):
        icd = Path(item)
        if not icd.is_file():
            raise FmaOperandError(f'missing explicit ICD: {icd}')
        try:
            library = Path(json.loads(icd.read_text(encoding='utf-8'))['ICD']['library_path'])
            if not library.is_absolute():
                library = icd.parent / library
            result[str(icd.resolve())] = provenance.sha256_file(icd)
            result[str(library.resolve())] = provenance.sha256_file(library)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise FmaOperandError(f'invalid ICD {icd}: {exc}') from exc
    if not result:
        raise FmaOperandError('an explicit identifiable ICD is required')
    return result


def _assembly(data: dict, directory: Path) -> Path:
    reps = data.get('representations')
    if not isinstance(reps, list):
        raise FmaOperandError('missing pipeline representations')
    matches = [r for r in reps if isinstance(r, dict) and r.get('name') == 'Assembly'
               and r.get('is_text') is True]
    if len(matches) != 1:
        raise FmaOperandError('exactly one text Assembly representation is required')
    candidate = Path(matches[0].get('file', '')).resolve()
    if candidate.parent != directory.resolve() or not candidate.is_file():
        raise FmaOperandError('assembly path is missing or outside the run directory')
    return candidate


def _check_result(data: dict, subgroup: int, clock: int) -> None:
    wanted = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': 'compile',
              'control': 'normal', 'status': 'compiled', 'device_id': 29822, 'vendor_id': 4098,
              'subgroup_size': subgroup, 'required_subgroup_size': subgroup,
              'subgroup_source': 'pipeline executable properties', 'count': 64, 'iterations': 64,
              'local_size': 64, 'workgroups': 1, 'full_subgroups': True,
              'oracle_passed': None, 'reps_ns': []}
    if clock == 8:
        wanted['stamp_stride_bytes'] = 64
    differences = {key: (data.get(key), value) for key, value in wanted.items()
                   if key not in data or data[key] != value}
    if differences:
        raise FmaOperandError(f'unexpected compile result: {differences}')


def case(session: Session, label: str, pattern: int, chains: int, subgroup: int, clock: int) -> dict:
    if not isinstance(label, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', label):
        raise FmaOperandError('label must be a fresh simple artifact name')
    if type(subgroup) is not int or subgroup not in (32, 64):
        raise FmaOperandError('subgroup must be 32 or 64')
    if shutil.disk_usage(paths.repo_root()).free < 20 * 1024**3:
        raise FmaOperandError('restore the 20 GiB disk reserve before target-device compilation')
    directory = paths.data_dir() / 'microbench' / 'fma_operand' / 'runs' / label
    if directory.exists():
        raise FmaOperandError(f'refusing to overwrite run: {directory}')
    spv = shader.variant(session, pattern, chains, clock)
    runner = build.build(session)
    binary = Path(runner['binary'])
    profile_name = 'stock-wave32-novopd' if subgroup == 32 else 'stock'
    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    identity = {'sources': {name: provenance.sha256_file(paths.repo_root() / name) for name in _OWNER_SOURCES},
                'driver_files': _driver_files(env), 'binary_sha256': provenance.sha256_file(binary),
                'spv_sha256': provenance.sha256_file(spv), 'runner_build': runner,
                'shader_manifest': json.loads(spv.with_suffix('.json').read_text(encoding='utf-8'))}
    directory.mkdir(parents=True)
    out = directory / 'result.json'
    argv = [str(binary), '--spv', str(spv), '--out', str(out), '--mode', 'compile',
            '--control', 'normal', '--count', '64', '--iterations', '64', '--warmup', '0',
            '--repetitions', '1', '--subgroup-size', str(subgroup), '--full-subgroups', '1']
    if clock == 8:
        argv += ['--clock', '2']
    lease = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with lease:
        mark = gpuguard.dmesg_mark()
        result = provenance.run_recorded(session, f'fma_operand_compile_{label}', argv, env=env, timeout=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
    for artifact in sorted(directory.iterdir()):
        if artifact.is_file():
            session.record_artifact(artifact, kind='fma_operand_raw', producer='tcc-fma-operand')
    record = {'label': label, 'profile': profile_name, 'pattern': pattern, 'chains': chains,
              'subgroup': subgroup, 'clock': clock, 'identity': identity, 'returncode': result.returncode,
              'gpu_reset': reset, 'reset_excerpt': excerpt, 'static_passed': False,
              'scope': 'compile-only static ISA; no GPU correctness or timing qualification'}
    record_path = directory / 'record.json'
    try:
        if reset is not False or result.returncode:
            raise FmaOperandError(f'compile failed (rc={result.returncode}, reset={reset})')
        data = json.loads(out.read_text(encoding='utf-8'))
        _check_result(data, subgroup, clock)
        assembly = _assembly(data, directory)
        record['assembly_sha256'] = provenance.sha256_file(assembly)
        record['static_audit'] = isa.audit(assembly.read_text(encoding='utf-8'), pattern, chains)
        if clock == 8:
            record['clock_path_diagnostic'] = clock_path.audit(
                assembly.read_text(encoding='utf-8'), subgroup, extended=True)
        record['static_passed'] = record['static_audit']['passed']
        if not record['static_passed']:
            raise FmaOperandError(f"static ISA gate failed: {record['static_audit']}")
    except (OSError, ValueError, KeyError, TypeError, TccError) as exc:
        record['failure'] = str(exc)
        raise FmaOperandError(f'{exc}; evidence retained in {directory}') from exc
    finally:
        util.write_json(record_path, record)
        session.record_artifact(record_path, kind='fma_operand_compile', producer='microbench.fma_operand.compile')
    return record
