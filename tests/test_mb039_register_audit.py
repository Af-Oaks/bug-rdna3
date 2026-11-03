"""The loop mapping must preserve register classes, aliases and literals."""

import importlib.util
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "docs/findings/rdna3-behavior/audit_mb039_registers.py"
SPEC = importlib.util.spec_from_file_location("audit_mb039_registers", PATH)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def test_register_mapping_preserves_aliases_and_constants():
    left = "v_fma_f32 v1, v1, s2, v3\ns_add_u32 s4, s4, 4\n"
    assert audit.compare(left, "v_fma_f32 v8, v8, s9, v5\ns_add_u32 s6, s6, 4\n")["matched"]
    assert not audit.compare(left, "v_fma_f32 v8, v7, s9, v5\ns_add_u32 s6, s6, 4\n")["matched"]
    assert not audit.compare(left, "v_fma_f32 v8, v8, s9, v5\ns_add_u32 s6, s6, 8\n")["matched"]
    assert not audit.compare("s_load_b64 s[0:1], s[2:3], 0\n", "s_load_b64 s[4:5], s[6:7], 0\n")["matched"]
