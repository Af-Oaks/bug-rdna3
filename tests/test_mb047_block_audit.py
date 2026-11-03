"""The MB-047 structural census rejects missing work and ambiguous loops."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb047_blocks.py"
SPEC = importlib.util.spec_from_file_location("audit_mb047_blocks", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    fmas = "v_fma_f32 v0, v0, v1, v2\n" * 32
    return ("BB0:\ns_branch BB1\nBB1:\ns_cbranch_execz BB3\nBB2:\n" + fmas
            + "BB3:\ns_cbranch_execz BB5\nBB4:\n" + fmas + "BB5:\ns_branch BB1\n")


def test_census_finds_two_fma_blocks():
    result = audit.inspect(fixture(), [32, 32])
    assert [row["scalar_fma_slots"] for row in result["fma_blocks"]] == [32, 32]
    assert result["execution_mask_branches"] == 2


def test_census_refuses_missing_work_and_ambiguous_backedges():
    with pytest.raises(ValueError, match="FMA block counts"):
        audit.inspect(fixture().replace("v_fma_f32 v0, v0, v1, v2\n", "", 1), [32, 32])
    with pytest.raises(ValueError, match="backward edge"):
        audit.inspect(fixture().replace("BB5:\ns_branch BB1", "BB5:\ns_cbranch_scc1 BB2\ns_branch BB1"), [32, 32])
