"""All emitted instruction families must contribute to the density denominator."""
import pytest

from analysis.isa import IsaError, parse_text


def test_memory_lds_and_exports_are_counted_once():
    text = """Representation: Assembly (Final Assembly)
image_load v0, v1, s[0:7] ; f0000000 00000000
global_load_b32 v0, v1, off ; dc500000 00000000
flat_load_dword v0, v1 ; dc500000 00000000
tbuffer_load_format_x v0, v1, s[0:3], 0 ; e8000000 00000000
ds_read_b32 v0, v1 ; d8d80000 00000000
exp mrt0 v0, off, off, off ; f8000001 00000000
s_delay_alu instid0(VALU_DEP_1) ; bf870001
v_dual_add_f32 v0, v1, v2 :: v_dual_add_f32 v3, v4, v5 ; c9000000 00000000
s_endpgm ; bfb00000
"""
    result = parse_text(text)
    assert result.total_instructions == 9
    assert result.counts["vmem"] == 4
    assert result.counts["lds"] == 1
    assert result.counts["export"] == 1
    assert result.counts["vopd"] == 1
    assert result.stall_ratio == pytest.approx(1/9)


def test_compiler_ir_is_not_a_machine_instruction_denominator():
    with pytest.raises(IsaError):
        parse_text("Representation: ACO IR\nv_add_f32 %0 %1 %2")
