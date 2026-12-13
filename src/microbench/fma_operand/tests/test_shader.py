"""SPIR-V validation only; this does not compile final GPU ISA or dispatch."""
import shutil
from pathlib import Path

import pytest

from core import provenance

SHADER = Path(__file__).resolve().parents[1] / 'kernel.comp'


def test_all_operand_shapes_and_clock_variants_compile(tmp_path):
    compiler, validator = shutil.which('glslangValidator'), shutil.which('spirv-val')
    if not compiler or not validator:
        pytest.skip('SPIR-V tools unavailable')

    class Session:
        root = tmp_path

        def subdir(self, name):
            return tmp_path / name

        def record_step(self, *args, **kwargs):
            pass

    session = Session()
    for pattern in (0, 1, 2):
        for chains in (1, 2, 4, 8, 16):
            for clock in (0, 8):
                step = f'p{pattern}_n{chains}_c{clock}'
                out = tmp_path / f'{step}.spv'
                argv = [compiler, '-V', '--target-env', 'vulkan1.2', f'-DPATTERN={pattern}',
                        f'-DCHAINS={chains}', '-DFAULT=0', f'-DCLOCK={clock}', '-o', str(out), str(SHADER)]
                assert provenance.run_recorded(session, step + '_compile', argv).returncode == 0
                assert provenance.run_recorded(session, step + '_validate',
                                               [validator, '--target-env', 'vulkan1.2', str(out)]).returncode == 0
    out = tmp_path / 'fault.spv'
    argv = [compiler, '-V', '--target-env', 'vulkan1.2', '-DPATTERN=0', '-DCHAINS=8',
            '-DFAULT=1', '-DCLOCK=8', '-o', str(out), str(SHADER)]
    assert provenance.run_recorded(session, 'fault_compile', argv).returncode == 0
    assert provenance.run_recorded(session, 'fault_validate',
                                   [validator, '--target-env', 'vulkan1.2', str(out)]).returncode == 0


def test_source_addressed_variant_rejects_tampered_spirv(tmp_path, monkeypatch):
    from microbench.fma_operand import shader
    from microbench.fma_operand.build import FmaOperandError

    if not shutil.which('glslangValidator') or not shutil.which('spirv-val'):
        pytest.skip('SPIR-V tools unavailable')

    class Session:
        root = tmp_path / 'session'

        def subdir(self, name):
            return self.root / name

        def record_step(self, *args, **kwargs):
            pass

        def record_artifact(self, *args, **kwargs):
            pass

    monkeypatch.setattr(shader.paths, 'data_dir', lambda: tmp_path / 'data')
    out = shader.variant(Session(), 0, 8, 8)
    assert shader.variant(Session(), 0, 8, 8) == out
    out.write_bytes(out.read_bytes() + b'tamper')
    with pytest.raises(FmaOperandError, match='changed'):
        shader.variant(Session(), 0, 8, 8)
    with pytest.raises(FmaOperandError, match='invalid'):
        shader.variant(Session(), True, 8, 8)
