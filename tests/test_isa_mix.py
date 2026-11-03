"""ISA class mix: the split RDNA3 cares about must be classified correctly.

RDNA3 doubled 32-bit float VALU issue; it did not speed up integer, conversion,
transcendental or move work. Lumping those together would hide exactly the
difference the uplift dissection looks for.
"""
import pytest

from analysis import isa_mix


@pytest.mark.parametrize("mnemonic,cls", [
    ("v_fmac_f32_e32", "valu_f32"), ("v_mul_f32_e64", "valu_f32"), ("v_fma_f32", "valu_f32"),
    ("v_add_nc_u32_e32", "valu_int"), ("v_lshlrev_b32_e32", "valu_int"), ("v_and_b32", "valu_int"),
    ("v_rsq_f32_e32", "valu_trans"), ("v_exp_f32", "valu_trans"),
    ("v_cvt_f32_u32_e32", "valu_cvt"), ("v_pk_fma_f16", "valu_packed16"), ("v_fma_f16", "valu_packed16"),
    ("v_cndmask_b32_e64", "valu_move"), ("v_mov_b32_e32", "valu_move"),
    ("v_cmp_gt_f32_e32", "valu_cmp"), ("v_dual_fmac_f32", "vopd"), ("v_dot2_f32_f16", "valu_dot_wmma"),
    ("image_sample", "image"), ("buffer_load_b128", "buffer_global"), ("ds_load_b32", "lds"),
    ("s_load_b128", "smem"), ("s_waitcnt", "wait"), ("s_delay_alu", "wait"),
    ("s_cbranch_execz", "branch"), ("s_endpgm", "branch"), ("exp", "export"), ("s_mov_b32", "salu"),
])
def test_classes(mnemonic, cls):
    assert isa_mix.classify(mnemonic) == cls


DUMP = """Fossilize INFO: noise
Pixel Shader
disasm:
BB0:
\tv_fmac_f32_e32 v0, v1, v2                                   ; 56000501
\tv_add_nc_u32_e32 v3, v4, v5                                 ; 4a060b04
\ts_endpgm                                                    ; bfb00000

Vertex Shader as ESGS
disasm:
\tv_mul_f32_e32 v0, v1, v2                                    ; 10000501
\ts_endpgm                                                    ; bfb00000

"""


def test_dump_is_split_per_shader_with_its_stage():
    shaders = isa_mix.parse_asm_dump(DUMP)
    assert [s for s, _ in shaders] == ["Pixel Shader", "Vertex Shader as ESGS"]
    assert shaders[0][1] == {"valu_f32": 1, "valu_int": 1, "branch": 1}
    mix = isa_mix.class_mix(shaders, "g").set_index("scope")
    assert mix.loc["all", "shaders"] == 2 and mix.loc["all", "instructions"] == 5
    assert mix.loc["all", "valu_f32_share"] == 2 / 5
    assert set(mix.index) == {"all", "fragment", "vertex"}
