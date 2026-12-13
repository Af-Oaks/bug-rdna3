"""Recorded, source-addressed MB-065 SPIR-V variants."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from core import paths, provenance, util
from core.session import Session

from .build import FmaOperandError

SOURCE = Path(__file__).with_name('kernel.comp')


def variant(session: Session, pattern: int, chains: int, clock: int, fault: int = 0) -> Path:
    if (type(pattern) is not int or pattern not in (0, 1, 2)
            or type(chains) is not int or chains not in (1, 2, 4, 8, 16)
            or type(clock) is not int or clock not in (0, 8)
            or type(fault) is not int or fault not in (0, 1)):
        raise FmaOperandError('invalid MB-065 shader variant')
    found = {name: shutil.which(name) for name in ('glslangValidator', 'spirv-val')}
    if any(value is None for value in found.values()):
        raise FmaOperandError('glslangValidator and spirv-val are required')
    tools = {name: {'path': str(Path(path).resolve()), 'sha256': provenance.sha256_file(Path(path).resolve())}
             for name, path in found.items()}
    defines = {'PATTERN': pattern, 'CHAINS': chains, 'CLOCK': clock, 'FAULT': fault}
    identity = {'source_sha256': provenance.sha256_file(SOURCE), 'defines': defines,
                'target_env': 'vulkan1.2', 'tools': tools}
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    directory = paths.data_dir() / 'microbench' / 'fma_operand' / 'spv' / digest
    output, manifest = directory / 'shader.spv', directory / 'shader.json'
    if manifest.is_file() and output.is_file():
        record = json.loads(manifest.read_text(encoding='utf-8'))
        if record.get('identity') != identity or record.get('sha256') != provenance.sha256_file(output):
            raise FmaOperandError(f'shader cache identity changed: {directory}')
        return output
    if directory.exists():
        raise FmaOperandError(f'partial shader build requires inspection: {directory}')
    directory.mkdir(parents=True)
    commands = [[tools['glslangValidator']['path'], '-V', '--target-env', 'vulkan1.2',
                 *(f'-D{key}={value}' for key, value in sorted(defines.items())),
                 '-o', str(output), str(SOURCE)],
                [tools['spirv-val']['path'], '--target-env', 'vulkan1.2', str(output)]]
    for index, command in enumerate(commands):
        if provenance.run_recorded(session, f'fma_operand_shader_{digest[:16]}_{index}',
                                   command, timeout=120).returncode:
            raise FmaOperandError(f'shader build step {index} failed; inspect session logs')
    util.write_json(manifest, {'identity': identity, 'sha256': provenance.sha256_file(output),
                               'commands': commands})
    session.record_artifact(manifest, kind='fma_operand_shader', producer='microbench.fma_operand.shader')
    return output
