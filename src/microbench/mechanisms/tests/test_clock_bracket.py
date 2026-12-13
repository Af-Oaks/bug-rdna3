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


def test_same_dispatch_candidate_checks_adjacency_but_does_not_claim_dataflow():
    extra = ('\ts_getreg_b32 s20, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n'
             '\ts_getreg_b32 s21, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n')
    twin = PASSING_TWIN_SERIAL.replace('\tbuffer_store_b128 v[4:7],', extra + '\tbuffer_store_b128 v[4:7],')
    candidate = clock_twin.audit_same_dispatch_candidate(BASELINE_SERIAL, twin, GATE, serial=1)
    assert candidate['structural_candidate'] and not candidate['passed']
    assert 'dataflow' in candidate['reason']
    changed = twin.replace(extra, extra.replace('\ts_getreg_b32 s21', '\ts_mov_b32 s22, 0\n\ts_getreg_b32 s21'))
    result = clock_twin.audit_same_dispatch_candidate(BASELINE_SERIAL, changed, GATE, serial=1)
    assert not result['structural_candidate'] and 'adjacent' in result['reason']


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


def test_scalar_register_reuse_is_diagnostic_until_live_ins_are_proven():
    baseline = '''\
    s_lshl_b32 s5, s0, 4
    s_buffer_load_b64 s[6:7], s[8:11], s5
    v_add_f32_e32 v4, s6, v4
    '''
    twin = '''\
    s_lshl_b32 s10, s8, 4
    s_buffer_load_b64 s[10:11], s[12:15], s10
    v_add_f32_e32 v4, s10, v4
    '''
    result = clock_twin.compare_loop_blocks(baseline, twin)
    assert not result['matched']
    assert result['reason'] == 'scalar reuse candidate; preheader live-in values not proven'
    assert result['scalar_reuse_check']['matched']
    # An old live value is read after the twin overwrites its register: reject.
    bad = baseline + '\n    s_add_u32 s5, s5, s0\n'
    changed = twin + '\n    s_add_u32 s10, s10, s8\n'
    failed = clock_twin.compare_loop_blocks(bad, changed)
    assert not failed['matched']
    assert not failed['scalar_reuse_check']['matched']


def test_scalar_reuse_check_refuses_unknown_instruction_semantics():
    left = ['s_lshl_b32 s5, s0, 4', 's_xor_b32 s6, s5, s1']
    right = ['s_lshl_b32 s10, s8, 4', 's_xor_b32 s10, s10, s9']
    result = clock_twin._compare_scalar_reuse(left, right)
    assert not result['matched'] and 'unsupported opcode' in result['reason']


def test_full_loop_cfg_rejects_changed_separate_control_block():
    # The work block is identical, but its separate loop header changes the trip condition.
    baseline = '''\
BB0:
 s_branch BB2
BB1:
 v_add_f32_e32 v1, v1, v2
 s_add_u32 s0, s0, 1
BB2:
 s_cmp_lt_u32 s0, s1
 s_cbranch_scc1 BB1
BB3:
 s_endpgm
'''
    assert clock_twin.compare_loop_cfg(baseline, baseline, 'BB1', 'BB1')['matched']
    changed = baseline.replace('s_cmp_lt_u32', 's_cmp_ge_u32')
    result = clock_twin.compare_loop_cfg(baseline, changed, 'BB1', 'BB1')
    assert not result['matched']
    repeated = baseline.replace('s_cmp_lt_u32 s0, s1', 's_cmp_lt_u32 s0, s1\n (then repeated 2 times)')
    assert not clock_twin.compare_loop_cfg(repeated, baseline, 'BB1', 'BB1')['matched']


def test_loop_comparison_checks_range_and_scalar_register_aliases():
    baseline = 's_load_b64 s[0:1], s[8:9], 0\ns_mov_b32 s4, s0\n'
    same = 's_load_b64 s[2:3], s[10:11], 0\ns_mov_b32 s5, s2\n'
    wrong = same.replace('s5, s2', 's5, s7')
    assert clock_twin.compare_loop_blocks(baseline, same)['matched']
    result = clock_twin.compare_loop_blocks(baseline, wrong)
    assert not result['matched'] and 'inconsistent register mapping' in result['reason']
