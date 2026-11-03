"""Static weak-spot signatures read from llvm-objdump text (analysis.weakspot_join)."""

from __future__ import annotations

from analysis import weakspot_join as wj

# A top-tested loop as ACO lays it out: forward s_branch into the test block, body before it,
# back edge from the test block to the body; a descriptor s_load inside the body.
DISASM = """
0000000000000000 <_amdgpu_cs_main>:
\ts_load_b128 s[8:11], s[2:3], null                          // 000000000000: F4080201 F8000000
\ts_branch 3                                                 // 000000000008: BFA00003 <_amdgpu_cs_main+0x18>
\ts_load_b128 s[8:11], s[2:3], 0x20                          // 00000000000C: F4080201 F8000020
\ts_buffer_load_b64 s[6:7], s[8:11], s5                      // 000000000014: F4240184 0A000000
\ts_cmp_ge_u32 s0, s4                                        // 000000000018: BF090400
\ts_cbranch_scc0 65532                                       // 00000000001C: BFA1FFFB <_amdgpu_cs_main+0xc>
\ts_waitcnt_depctr 0xfffd                                    // 000000000020: BF88FFFD
\ts_waitcnt_depctr 0xfff                                     // 000000000024: BF880FFF
\ts_endpgm                                                   // 000000000028: BFB00000
"""


def test_loop_signatures_and_depctr_fields() -> None:
    f = wj.symbol_features(DISASM)["_amdgpu_cs_main"]
    assert f["backward_branches"] == 1
    assert f["top_tested_loops"] == 1
    assert f["loop_pointer_loads"] == 1          # the in-loop s_load, not the s_buffer_load
    assert f["depctr_va_vcc"] == 1 and f["depctr_va_vdst"] == 1
    assert f["depctr_va_sdst"] == 0 and f["depctr_sa_sdst"] == 0


def test_depctr_fields_decode_each_wait() -> None:
    assert wj.depctr_fields(0xfffd)["depctr_va_vcc"] and not wj.depctr_fields(0xfffd)["depctr_va_sdst"]
    assert wj.depctr_fields(0xf1ff)["depctr_va_sdst"] and not wj.depctr_fields(0xf1ff)["depctr_va_vcc"]
    assert wj.depctr_fields(0xfffe)["depctr_sa_sdst"]
    assert wj.depctr_fields(0x0fff)["depctr_va_vdst"]


def test_allocation_step_matches_mb021_cliffs() -> None:
    # wave32: 144 VGPRs is the full 10-wave budget, 168 the 9-wave budget; 150 rounds to 168.
    assert wj.at_allocation_step(144, 32) and wj.at_allocation_step(168, 32)
    assert not wj.at_allocation_step(96, 32)          # 16 waves: at the cap, no squeeze
    # 120 is the 12-wave budget: a candidate only (MB-021's L=96 sat there unsqueezed).
    assert wj.at_allocation_step(120, 32)
    assert not wj.at_allocation_step(264, 32)         # 5 waves allow 288, so 264 has slack
    assert wj.at_allocation_step(None, 32) is None
