"""Control-flow-aware loop audit (microbench.mechanisms.cfg_audit), CPU only."""

from microbench.mechanisms import cfg_audit

ARM = "\n".join("\tv_fma_f32 v1, s0, v1, v3\n\tv_fma_f32 v2, s0, v2, v4" for _ in range(16))

# LLVM-style layout: labels BB0_n, branch targets .LBB0_n, mid-region conditional branches and a
# loop with two latches (as the six previously unverified MB-047 listings).
BRANCH = f"""main:
BB0_0:
\ts_mov_b32 s5, 0
\ts_branch .LBB0_3
BB0_2:
\ts_add_i32 s5, s5, 16
BB0_3:
\ts_cmp_ge_u32 s5, s4
\ts_cbranch_scc1 .LBB0_8
\tv_cmpx_gt_u32_e32 0x41, v1
\ts_cbranch_execz .LBB0_6
{ARM}
BB0_6:
\ts_cbranch_execz .LBB0_2
{ARM}
\ts_branch .LBB0_2
BB0_8:
\tbuffer_store_b128 v[1:4], v5, s[8:11], 0 offen
\ts_endpgm
"""


def test_llvm_two_latch_branch_layout_passes():
    r = cfg_audit.mb047_audit(BRANCH, "branch")
    assert r["passed"], r
    assert r["header"] == "BB0_3" and len(r["latches"]) >= 1
    assert sorted(x["scalar_fma_slots"] for x in r["fma_blocks"]) == [32, 32]


def test_missing_fma_in_one_arm_fails():
    broken = BRANCH.replace(ARM, ARM.replace("\tv_fma_f32 v2, s0, v2, v4", "\tv_add_f32 v2, v2, v4", 1), 1)
    assert not cfg_audit.mb047_audit(broken, "branch")["passed"]


def test_fma_outside_loop_or_second_loop_fails():
    assert not cfg_audit.mb047_audit(BRANCH.replace("\ts_mov_b32 s5, 0", "\ts_mov_b32 s5, 0\n\tv_fma_f32 v9, s0, v9, v3"),
                                     "branch")["passed"]
    two_loops = BRANCH.replace("BB0_8:\n", "BB0_7:\n\ts_cbranch_scc0 .LBB0_7\nBB0_8:\n")
    assert not cfg_audit.mb047_audit(two_loops, "branch")["passed"]


def test_select_mode_wants_one_block():
    assert not cfg_audit.mb047_audit(BRANCH, "select")["passed"]
