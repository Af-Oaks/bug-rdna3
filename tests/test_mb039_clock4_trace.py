"""CLOCK=4 text tracing rejects an unrelated threshold and missing work."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb039_clock4_trace.py"
SPEC = importlib.util.spec_from_file_location("audit_mb039_clock4_trace", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    return ("v_fma_f32 v1, v1, s0, v2\n" * 8
            + "v_cmp_le_f32_e32 vcc, 0, v1\n" * 2
            + "s_and_saveexec_b32 s5, s6\n"
            + "s_getreg_b32 s4, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n"
            + "v_mov_b32_e32 v8, s4\nv_and_b32_e32 v9, 1, v8\n"
            + "s_delay_alu instid0(VALU_DEP_1)\nv_add_nc_u32_e32 v9, 0.5, v9\n"
            + "v_cmp_ge_f32_e32 vcc, v1, v9\n" * 2
            + "s_and_b32 exec_lo, s1, exec_lo\n"
            + "s_getreg_b32 s0, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n")


def test_trace_detects_unrelated_threshold_and_missing_fma():
    assert audit.trace(fixture(), 1)["threshold_compares"] == 2
    with pytest.raises(ValueError, match="threshold path"):
        audit.trace(fixture().replace("v_mov_b32_e32 v8, s4", "v_mov_b32_e32 v8, s3"), 1)
    with pytest.raises(ValueError, match="eight textual"):
        audit.trace(fixture().replace("v_fma_f32 v1, v1, s0, v2\n", "", 1), 1)
