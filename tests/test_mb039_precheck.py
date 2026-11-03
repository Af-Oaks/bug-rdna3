"""Restricted precheck tracing must reject a missing accumulator dependency."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb039_precheck.py"
SPEC = importlib.util.spec_from_file_location("audit_mb039_precheck", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    return ("v_fma_f32 v0, v0, s0, v2\nv_fma_f32 v1, v1, s0, v3\n" * 4
            + "v_cmp_le_f32_e32 vcc_lo, 0, v0\n"
            + "v_cmp_le_f32_e64 s1, 0, v1\n"
            + "s_and_b32 s0, s1, vcc_lo\n"
            + "s_and_saveexec_b32 s2, s0\n"
            + "s_getreg_b32 s3, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n"
            + "s_getreg_b32 s4, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n")


def test_precheck_rejects_missing_result_and_broken_mask():
    assert audit.trace(fixture(), 1)["mask_origins"] == ["v0", "v1"]
    with pytest.raises(ValueError, match="incomplete"):
        audit.trace(fixture().replace("0, v1\n", "0, v0\n"), 1)
    with pytest.raises(ValueError, match="incomplete"):
        audit.trace(fixture().replace("s_and_saveexec_b32 s2, s0", "s_and_saveexec_b32 s2, s1"), 1)
