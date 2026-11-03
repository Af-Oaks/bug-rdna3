"""The MB-040 audit must count encoded vector instructions before the first read."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb040_dataflow.py"
SPEC = importlib.util.spec_from_file_location("audit_mb040_dataflow", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def test_exp_trace_counts_dual_as_one_and_records_wait():
    block = """v_exp_f32_e32 v1, v0
v_dual_add_f32 v2, v2, v3 :: v_dual_add_f32 v4, v4, v5
s_waitcnt_depctr 0xfff
v_fma_f32 v6, v6, v1, v7
""" * 8
    rows = audit.trace(block)
    assert len(rows) == 8
    assert all(row["intervening_vector_instructions"] == 1 for row in rows)
    assert all(row["dependency_waits"] == ["s_waitcnt_depctr 0xfff"] for row in rows)


def test_exp_trace_refuses_overwrite_before_consumer():
    with pytest.raises(ValueError, match="overwritten"):
        audit.trace("v_exp_f32_e32 v1, v0\nv_mov_b32_e32 v1, v2\n")
