"""Compile MB-039 clock variants and check the uninstrumented identity."""

import shutil
from pathlib import Path

import pytest

from core import provenance

SHADER = Path(__file__).resolve().parents[1] / "kernel_fma_multiplicand.comp"


def test_clock_variants_compile_and_clock_zero_matches_default(tmp_path):
    compiler = shutil.which("glslangValidator")
    validator = shutil.which("spirv-val")
    if not compiler or not validator:
        pytest.skip("SPIR-V tools unavailable")

    class Session:
        root = tmp_path

        def subdir(self, name):
            return tmp_path / name

        def record_step(self, *args, **kwargs):
            pass

    session = Session()
    for serial in (0, 1):
        for fault in (0, 1):
            outputs = []
            for clock in (None, 0, 1, 2, 3, 4, 5, 6, 7, 8):
                out = tmp_path / f"{serial}-{fault}-{clock}.spv"
                args = [compiler, "-V", "--target-env", "vulkan1.2", f"-DSERIAL={serial}",
                        f"-DFAULT={fault}", "-o", str(out)]
                if clock is not None:
                    args.append(f"-DCLOCK={clock}")
                step = f"{serial}-{fault}-{clock}"
                assert provenance.run_recorded(session, step + "-compile", [*args, str(SHADER)]).returncode == 0
                assert provenance.run_recorded(session, step + "-validate",
                                               [validator, "--target-env", "vulkan1.2", str(out)]).returncode == 0
                if clock == 8 and fault == 0 and shutil.which('spirv-dis'):
                    disassembly = tmp_path / f'{serial}-clock8.spvasm'
                    assert provenance.run_recorded(session, step + '-disassemble',
                                                   [shutil.which('spirv-dis'), str(out), '-o',
                                                    str(disassembly)]).returncode == 0
                    # Four REALTIME and four subgroup clock operations in SPIR-V;
                    # this does not prove placement or dataflow in final machine ISA.
                    assert disassembly.read_text().count('OpReadClockKHR') == 8
                outputs.append(out.read_bytes())
            assert outputs[0] == outputs[1]
