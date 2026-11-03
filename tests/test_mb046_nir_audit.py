"""The cross-lane NIR audit must reject wrong addresses and missing dependencies."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb046_nir.py"
SPEC = importlib.util.spec_from_file_location("audit_mb046_nir", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    header = """%1 = @load_vector_arg_amd (base=5)
%2 = load_const (0x00000001)
%3 = load_const (0x0000003f)
%4 = load_const (0x00000002)
%5 = iadd %1, %2
%6 = iand %5, %3
%7 = ishl %1, %4
%8 = ishl %6, %4
loop {
"""
    steps = "".join(
        f"@store_shared (%5, %7) (base=0, access=none)\n"
        f"@barrier (execution_scope=WORKGROUP, mem_modes=shared)\n"
        f"%{10 + i} = @load_shared (%8) (base=0, access=none)\n"
        f"@barrier (execution_scope=WORKGROUP, mem_modes=shared)\n"
        for i in range(4)
    )
    return header + steps + "%20 = vec4 %10, %11, %12, %13\n@store_ssbo (%20, %1)\n"


def test_cross_lane_nir_accepts_verified_addresses_and_dependencies():
    result = audit.audit(fixture(), 1)
    assert result["lanes_checked"] == 64
    assert result["shared_loads_in_output"] == 4


def test_cross_lane_nir_rejects_wrong_address_and_missing_load_dependency():
    with pytest.raises(ValueError, match="neighbor/address"):
        audit.audit(fixture().replace("@load_shared (%8)", "@load_shared (%7)"), 1)
    with pytest.raises(ValueError, match="not in the output dataflow"):
        audit.audit(fixture().replace("vec4 %10, %11, %12, %13", "vec4 %10, %11, %12, %12"), 1)
    with pytest.raises(ValueError, match="operation sequence"):
        audit.audit(fixture().replace("@barrier (execution_scope=WORKGROUP, mem_modes=shared)\n", "", 1), 1)
