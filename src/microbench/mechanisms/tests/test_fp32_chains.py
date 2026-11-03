"""Source-level FP32 chain equivalence and extra-work counterexample."""

import runpy
from pathlib import Path

import pytest

from microbench.mechanisms import explore, fp32_chain_fault, oracle, run


@pytest.mark.parametrize("gid", [0, 1, 63, 65535])
@pytest.mark.parametrize("n", [4, 64, 4096])
def test_serial_and_independent_sums_match_closed_form_and_detect_fault(gid, n):
    start = oracle.inputs(gid)
    for component in range(2):
        delta = start[component + 2]
        serial = float(start[component])
        independent = [float(start[component]), 0.0, 0.0, 0.0]
        faulty_serial = serial
        faulty_independent = independent.copy()
        for _ in range(n // 4):
            for lane in range(4):
                serial += delta
                independent[lane] += delta
                faulty_serial += delta
                faulty_independent[lane] += delta
            faulty_serial += delta
            faulty_independent[0] += delta
        expected = oracle.expected(gid, n)[component]
        assert serial == sum(independent) == expected
        assert faulty_serial != expected and sum(faulty_independent) != expected


def test_fp32_chain_timing_is_blocked_until_work_loop_gate():
    for ladder in ("MB-036", "MB-037", "MB-038", "MB-039"):
        with pytest.raises(run.MechanismsError, match="timing blocked"):
            explore.explore(None, ladder, "must-not-run", timing=True)


def test_mb038_work_loop_audit_counts_dual_and_scalar_fmas():
    gate = explore.definition()["ladders"]["MB-038"]["work_loop_gate"]
    dual_loop = """BB0:
  s_branch BB2
BB4:
  v_dual_fmac_f32 v0, s0, v1 :: v_dual_fmac_f32 v2, s0, v3 ; encoding
  (then repeated 3 times)
BB2:
  s_cbranch_scc0 BB4
"""
    scalar_loop = """BB0_0:
  s_branch .LBB0_3
BB0_2:
  v_fmac_f32_e32 v0, s0, v1 ; encoding
  (then repeated 7 times)
BB0_3:
  s_cbranch_scc0 .LBB0_2
"""
    fault_loop = scalar_loop.replace("(then repeated 7 times)", "(then repeated 9 times)")
    assert explore.work_loop_audit(dual_loop, gate)["passed"] is True
    assert explore.work_loop_audit(scalar_loop, gate)["passed"] is True
    assert explore.work_loop_audit(fault_loop, gate)["passed"] is False
    with pytest.raises(run.MechanismsError, match="choose at most one"):
        fp32_chain_fault.check(None, "both", ["stock@32"], fp16=True, fma=True)


def test_offline_audit_counts_dual_slots_and_repeated_encodings():
    root = Path(__file__).resolve().parents[4]
    audit = runpy.run_path(str(root / "docs/findings/rdna3-behavior/audit_mb036.py"))
    loop = """v_dual_add_f32 v0, v0, v1 :: v_dual_add_f32 v2, v2, v3 ; encoding
(then repeated 1 times)
v_add_f32_e32 v4, v4, v5 ; encoding
(then repeated 2 times)
"""
    assert audit["count_adds"](loop) == 7
