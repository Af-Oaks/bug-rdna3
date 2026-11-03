"""CPU unit tests for the owner-local MB-039 clock-twin bracket audit."""

from microbench.mechanisms import clock_twin, explore

GATE = explore.definition()["ladders"]["MB-039-full-baseline"]["work_loop_gate"]

BASELINE_SERIAL = """\
BB0:
\ts_cbranch_execz BB9
BB1:
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\ts_add_u32 s5, s5, 4
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\ts_cmp_lt_u32 s5, s4
\ts_cbranch_scc1 BB1
BB2:
\tbuffer_store_b128 v[4:7], v0, s[12:15], 0 offen
BB9:
\ts_endpgm
"""

PASSING_TWIN_SERIAL = """\
BB0:
\ts_cbranch_execz BB9
BB1:
\ts_sendmsg_rtn_b64 s[8:9], sendmsg(MSG_RTN_GET_REALTIME)
\ts_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)
BB2:
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\ts_add_u32 s10, s10, 4
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\tv_fma_f32 v4, v4, s0, v6
\tv_fma_f32 v5, v5, s0, v7
\ts_cmp_lt_u32 s10, s4
\ts_cbranch_scc1 BB2
BB3:
\tv_cmp_le_f32_e32 vcc_lo, 0, v4
\tv_cmp_le_f32_e64 s0, 0, v5
\ts_and_b32 s0, s0, vcc_lo
\ts_and_saveexec_b32 s0, s0
\ts_cbranch_execz BB9
BB4:
\ts_getreg_b32 s4, hwreg(HW_REG_SHADER_CYCLES, 0, 20)
\ts_sendmsg_rtn_b64 s[10:11], sendmsg(MSG_RTN_GET_REALTIME)
\tbuffer_store_b128 v[4:7], v0, s[12:15], 0 offen
\tbuffer_store_b128 v[0:3], off, s[16:19], s5
BB9:
\ts_endpgm
"""


def test_bracket_audit_accepts_passing_clock6_listing():
    result = clock_twin.bracket_audit(BASELINE_SERIAL, PASSING_TWIN_SERIAL, GATE, serial=1)
    assert result["passed"]
    assert result["loop_comparison"]["zero_vgpr_renames"]
    assert result["loop_comparison"]["sgpr_renames"] == {"s5": "s10"}


def test_bracket_audit_rejects_vgpr_renames_in_loop():
    renamed = PASSING_TWIN_SERIAL.replace("v_fma_f32 v4, v4", "v_fma_f32 v8, v8")
    result = clock_twin.bracket_audit(BASELINE_SERIAL, renamed, GATE, serial=1)
    assert not result["passed"]
    assert not result["loop_comparison"]["zero_vgpr_renames"]


def test_bracket_audit_rejects_realtime_or_waitcnt_inside_cycle_bracket():
    with_wait = PASSING_TWIN_SERIAL.replace(
        "\ts_cbranch_execz BB9\nBB4:",
        "\ts_waitcnt lgkmcnt(0)\n\ts_cbranch_execz BB9\nBB4:",
    )
    assert not clock_twin.bracket_audit(BASELINE_SERIAL, with_wait, GATE, serial=1)["passed"]

    swapped_start = PASSING_TWIN_SERIAL.replace(
        "\ts_sendmsg_rtn_b64 s[8:9], sendmsg(MSG_RTN_GET_REALTIME)\n"
        "\ts_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)",
        "\ts_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n"
        "\ts_sendmsg_rtn_b64 s[8:9], sendmsg(MSG_RTN_GET_REALTIME)",
    )
    assert not clock_twin.bracket_audit(BASELINE_SERIAL, swapped_start, GATE, serial=1)["passed"]


def test_bracket_audit_rejects_missing_post_loop_execz_or_early_store():
    no_post_execz = PASSING_TWIN_SERIAL.replace("\ts_cbranch_execz BB9\nBB4:", "BB4:")
    assert not clock_twin.bracket_audit(BASELINE_SERIAL, no_post_execz, GATE, serial=1)["passed"]

    store_before_c1 = PASSING_TWIN_SERIAL.replace(
        "\ts_cbranch_execz BB9\nBB4:",
        "\tbuffer_store_b128 v[4:7], v0, s[12:15], 0 offen\n\ts_cbranch_execz BB9\nBB4:",
    )
    assert not clock_twin.bracket_audit(BASELINE_SERIAL, store_before_c1, GATE, serial=1)["passed"]
