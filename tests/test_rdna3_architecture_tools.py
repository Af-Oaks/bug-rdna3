"""Unit tests for RDNA3 architecture audit tools and CSV matrix."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_module_from_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


audit_matrix = load_module_from_path(
    "audit_matrix", REPO_ROOT / "docs/rdna3-architeture/tools/audit_matrix.py"
)
vopd_bank_checker = load_module_from_path(
    "vopd_bank_checker", REPO_ROOT / "docs/rdna3-architeture/tools/vopd_bank_checker.py"
)
depctr_analyzer = load_module_from_path(
    "depctr_analyzer", REPO_ROOT / "docs/rdna3-architeture/tools/depctr_analyzer.py"
)


def test_audit_csv_exists_and_valid():
    csv_path = REPO_ROOT / audit_matrix.DEFAULT_CSV
    assert csv_path.is_file(), f"Audit CSV not found at {csv_path}"

    rows = audit_matrix.load_audit(csv_path)
    assert len(rows) >= 30, f"Expected at least 30 entries, got {len(rows)}"
    assert audit_matrix.validate_audit(rows) is True

    # Check that all expected columns are present
    for row in rows:
        for col in audit_matrix.EXPECTED_COLUMNS:
            assert col in row
            assert len(row[col].strip()) > 0


def test_vopd_bank_checker_legal_pair():
    instr = "v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6"
    res = vopd_bank_checker.analyze_instruction_string(instr)
    assert res["is_legal_vopd"] is True
    assert res["destination_parity_valid"] is True
    assert res["direct_compatible"] is True


def test_vopd_bank_checker_illegal_parity():
    # Both destinations even: v4 and v6
    operands_x = [("vgpr", 4), ("vgpr", 6)]
    operands_y = [("vgpr", 8), ("vgpr", 10)]
    res = vopd_bank_checker.check_compatibility(dst_x=4, operands_x=operands_x, dst_y=6, operands_y=operands_y)
    assert res["destination_parity_valid"] is False
    assert res["is_legal_vopd"] is False


def test_vopd_bank_checker_bank_swap_resolution():
    # Force collision on port 0 with commutative swap capability
    # v5 (odd) dst, src0=v4 (bank 0), src1=v5 (bank 1)
    # v4 (even) dst, src0=v8 (bank 0), src1=v7 (bank 3)
    # Port 0 collision: v4 & 3 == 0, v8 & 3 == 0.
    operands_x = [("vgpr", 4), ("vgpr", 5)]
    operands_y = [("vgpr", 8), ("vgpr", 7)]
    res = vopd_bank_checker.check_compatibility(
        dst_x=5, operands_x=operands_x, dst_y=4, operands_y=operands_y, commutative_x=True
    )
    assert res["destination_parity_valid"] is True
    assert res["direct_compatible"] is False
    assert res["swap_compatible"] is True
    assert res["is_legal_vopd"] is True


def test_depctr_analyzer_known_hazards():
    # 0x0fff -> va_vdst = 0
    res_0fff = depctr_analyzer.decode_depctr(0x0FFF)
    assert res_0fff["fields"]["va_vdst"][0] == 0
    assert res_0fff["known_hazard_mapping"] is not None
    assert "VALUTransUseHazard" in res_0fff["known_hazard_mapping"]["hazard"]

    # 0xfffe -> sa_sdst = 0
    res_fffe = depctr_analyzer.decode_depctr(0xFFFE)
    assert res_fffe["fields"]["sa_sdst"][0] == 0
    assert "VALUMaskWriteHazard" in res_fffe["known_hazard_mapping"]["hazard"]

    # 0xffe3 -> vm_vsrc = 0
    res_ffe3 = depctr_analyzer.decode_depctr(0xFFE3)
    assert res_ffe3["fields"]["vm_vsrc"][0] == 0
    assert "LdsDirectVMEMHazard" in res_ffe3["known_hazard_mapping"]["hazard"]
