"""Shader structure features (uplift dissection): a miscounted loop, wait or
load-to-use distance would change what we say separates titles.

A backward branch is a loop and a forward one is not; `s_cbranch_execz` is
divergence handling; a VMEM load's distance runs to the first wait on vmcnt; every
count column exists in every row; densities are per the shader's own length.
"""
import pytest

from analysis import isa_structure as s

DUMP = """Pixel Shader
disasm:
BB0:
\ts_and_saveexec_b64 s[0:1], vcc         ; be80216a
\timage_sample v[0:3], v[4:5], s[8:15], s[16:19] dmask:0xf ; f06c0f04
\tv_add_f32_e32 v6, v7, v8               ; 060c0f07
\ts_waitcnt vmcnt(0)                     ; bf8903f7
\tv_mul_f32_e32 v0, v0, v6               ; 10000d00
\ts_delay_alu instid0(VALU_DEP_1) | instskip(NEXT) | instid1(SALU_CYCLE_1) ; bf870091
\ts_cbranch_execz BB2                    ; bfa50002
BB1:
\tv_add_f32_e32 v1, v1, v0               ; 06020101
\ts_cbranch_scc1 BB1                     ; bfa2fffe
BB2:
\texp mrt0 v0, v1, v2, v3 done vm        ; f800180f

Vertex Shader as ESGS
disasm:
BB0:
\ts_endpgm                               ; bfb00000
"""


def test_features_count_structure_waits_and_latency_window():
    t = s.per100(s.shader_table(DUMP, "g"))
    assert list(t.stage) == ["fragment", "vertex"]
    px = t.iloc[0]
    assert px.instructions == 10 and px.blocks == 3
    assert px.branches == 2 and px.execz_branches == 1 and px.backward_branches == 1 and px.has_loop == 1
    assert px.exec_writes == 1 and px.waitcnt == 1 and px.wait_vmcnt0 == 1
    assert px.delay_alu == 1 and px.delay_valu == 1 and px.delay_salu == 1 and px.delay_combined == 1
    assert px.image_sample == 1 and px.vmem_loads == 1 and px.exports == 1
    assert px.load_use_distance_mean == 2            # sample at 2, first vmcnt wait at 4
    assert px.cls_valu_f32 == 3 and px.branches_p100 == 20.0


def test_every_row_has_every_count_column():
    t = s.shader_table(DUMP, "g")
    vs = t.iloc[1]
    assert all(c in t.columns for c in s.COUNTS)
    assert vs.vmem_loads == 0 and vs.has_loop == 0 and vs.instructions == 1


def test_loop_pointer_loads_counts_only_descriptor_loads_inside_a_loop() -> None:
    from analysis import isa_structure
    body = ["BB0:", "\ts_load_b128 s[0:3], s[2:3], null", "BB1:",
            "\ts_load_b128 s[8:11], s[2:3], 0x20", "\ts_buffer_load_b64 s[6:7], s[8:11], s5",
            "BB2:", "\ts_cmp_ge_u32 s0, s4", "\ts_cbranch_scc0 BB1", "BB3:", "\ts_load_b128 s[0:3], s[2:3], 0x10",
            "\ts_endpgm"]
    f = isa_structure.features(body)
    assert f["loop_pointer_loads"] == 1 and f["smem_loads"] == 4 and f["backward_branches"] == 1


def test_repeated_instructions_affect_counts_density_and_load_distance():
    body = ["BB0:", "\tbuffer_load_b32 v0, v1, s[0:3], 0", "\tv_add_f32 v2, v2, v3",
            "\t(then repeated 2 times)", "\ts_waitcnt vmcnt(0)", "\ts_endpgm"]
    f = s.features(body)
    assert f["instructions"] == 6
    assert f["cls_valu_f32"] == 3
    assert f["load_use_distance_mean"] == 4
    for malformed in (["\t(then repeated 1 times)"], ["BB0:", "\t(then repeated 1 times)"],
                      ["\tv_add_f32 v0, v0, v1", "\t(then repeated 4097 times)"],
                      ["\tv_add_f32 v0, v0, v1", "\t(then repeated bad times)"]):
        with pytest.raises(s.IsaStructureError, match="invalid repeated"):
            s.features(malformed)
