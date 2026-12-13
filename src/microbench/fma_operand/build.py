"""Source-addressed build of the isolated MB-065 Vulkan runner."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from core import paths, provenance, util
from core.errors import TccError
from core.session import Session

SOURCES = ('src/microbench/fma_operand/runner.cpp', 'lib/Fossilize/cli/volk/volk.c',
           'lib/Fossilize/cli/volk/volk.h')
BINARY = 'tcc-fma-operand'


class FmaOperandError(TccError):
    """The independent MB-065 build is unavailable or inconsistent."""


def build(session: Session) -> dict:
    root = paths.repo_root()
    gxx = shutil.which('g++')
    if not gxx:
        raise FmaOperandError('g++ is required')
    compiler = Path(gxx).resolve()
    identity = {'sources': {name: provenance.sha256_file(root / name) for name in SOURCES},
                'compiler': {'path': str(compiler), 'sha256': provenance.sha256_file(compiler)}}
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    directory = paths.data_dir() / 'microbench' / 'fma_operand' / 'build' / digest
    manifest_path = directory / 'build.json'
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        binary = directory / BINARY
        if (manifest.get('identity') != identity or not binary.is_file()
                or manifest.get('binary_sha256') != provenance.sha256_file(binary)):
            raise FmaOperandError(f'build identity or binary changed: {directory}')
        return manifest
    if directory.exists():
        raise FmaOperandError(f'partial build directory requires inspection: {directory}')
    volk = root / 'lib/Fossilize/cli/volk'
    directory.mkdir(parents=True)
    commands = [[str(compiler), '--version'],
                [str(compiler), '-O2', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                 '-Wno-missing-field-initializers', '-DVK_NO_PROTOTYPES', '-I', str(volk),
                 str(root / SOURCES[0]), str(volk / 'volk.c'), '-ldl', '-lpthread', '-o',
                 str(directory / BINARY)], [str(directory / BINARY), '--self-test']]
    for index, command in enumerate(commands):
        result = provenance.run_recorded(session, f'fma_operand_build_{digest[:16]}_{index}',
                                         command, timeout=300)
        if result.returncode:
            raise FmaOperandError(f'build step {index} failed; inspect session logs')
    manifest = {'specimen': 'MB-065', 'identity': identity, 'commands': commands,
                'binary': str(directory / BINARY),
                'binary_sha256': provenance.sha256_file(directory / BINARY),
                'scope': 'runner CPU self-test only; no GPU qualification'}
    util.write_json(manifest_path, manifest)
    session.record_artifact(manifest_path, kind='fma_operand_build',
                            producer='microbench.fma_operand.build')
    return manifest
