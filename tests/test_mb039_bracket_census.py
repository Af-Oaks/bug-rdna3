"""The clock census must reject missing reads and expose misplaced realtime."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb039_bracket_census.py"
SPEC = importlib.util.spec_from_file_location("audit_mb039_bracket_census", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def test_bracket_census_counts_and_flags_realtime_inside():
    cycle = "s_getreg_b32 s0, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n"
    realtime = "s_sendmsg_rtn_b64 s[0:1], sendmsg(MSG_RTN_GET_REALTIME)\n"
    work = "v_fma_f32 v0, v0, s0, v1\n" * 8 + "v_cmp_le_f32_e32 vcc, 0, v0\n" * 2
    result = audit.census(realtime + cycle + work + cycle + realtime, 1)
    assert result["expected_fma_count"] and result["expected_comparison_count"]
    assert not result["realtime_inside_cycle_bracket"]
    assert audit.census(cycle + realtime + work + cycle + realtime, 1)["realtime_inside_cycle_bracket"]
    with pytest.raises(ValueError, match="exactly two"):
        audit.census(realtime + cycle + work + realtime, 1)
