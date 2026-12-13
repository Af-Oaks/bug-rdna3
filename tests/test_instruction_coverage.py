"""Coverage classifications must not turn modeled or composite costs into measurements."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('instruction_coverage', ROOT / 'scripts/instruction_coverage.py')
coverage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(coverage)


def test_measured_map_keeps_composites_and_fused_opcodes_out():
    measured = coverage.measured_map()
    assert measured['v_mul_f32'] == 'MB-060-fmul'
    assert measured['v_subrev_f32'] == 'MB-061-fsub'
    assert 'v_sub_f32' not in measured  # emitted as the reverse opcode
    assert 'v_add_nc_u32' not in measured  # ACO fused the tested chain
    assert 'v_cndmask_b32' not in measured  # measured only in a pair
    assert 'v_mov_b32' not in measured  # only the DPP form was tested
