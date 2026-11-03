"""Unit tests for MB-039 CLOCK=6 and CLOCK=7 bracket and loop-rename audit."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb039_bracket67.py"
SPEC = importlib.util.spec_from_file_location("audit_mb039_bracket67", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def test_compare_loops_separates_vgpr_and_sgpr_renames():
    base = "v_fma_f32 v0, v0, s4, v1\ns_add_i32 s5, s5, -8\n"
    sgpr_only = "v_fma_f32 v0, v0, s4, v1\ns_add_i32 s10, s10, -8\n"
    vgpr_moved = "v_fma_f32 v2, v2, s4, v1\ns_add_i32 s10, s10, -8\n"
    res_sgpr = audit.compare_loops(base, sgpr_only)
    assert res_sgpr["matched"] and res_sgpr["zero_vgpr_renames"]
    assert res_sgpr["sgpr_renames"] == {"s5": "s10"}
    res_vgpr = audit.compare_loops(base, vgpr_moved)
    assert res_vgpr["matched"] and not res_vgpr["zero_vgpr_renames"]
    assert res_vgpr["vgpr_renames"] == {"v0": "v2"}


def test_analyze_bracket_clock6_and_clock7():
    r_read = "s_sendmsg_rtn_b64 s[0:1], sendmsg(MSG_RTN_GET_REALTIME)\n"
    c_read = "s_getreg_b32 s2, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n"
    branch = "s_cbranch_execz BB9\n"
    fmas = "v_fma_f32 v0, v0, s0, v1\n" * 8
    cmps = "v_cmp_le_f32_e32 vcc_lo, 0, v0\n" * 2
    stores = "buffer_store_b128 v[0:3], v0, s[4:7], 0 offen\n" * 2

    c6_listing = branch + r_read + c_read + fmas + cmps + branch + c_read + r_read + stores
    assert audit.analyze_bracket(c6_listing, 6, 1)["passed"]
    assert not audit.analyze_bracket(r_read + c_read + fmas + cmps + c_read + r_read + stores, 6, 1)["passed"]

    c7_listing = branch + r_read + fmas + cmps + branch + c_read + cmps + branch + c_read + r_read + stores
    assert audit.analyze_bracket(c7_listing, 7, 1)["passed"]
    assert not audit.analyze_bracket(c6_listing, 7, 1)["passed"]
    with pytest.raises(ValueError, match="exactly two"):
        audit.analyze_bracket(r_read + c_read + fmas, 6, 1)
