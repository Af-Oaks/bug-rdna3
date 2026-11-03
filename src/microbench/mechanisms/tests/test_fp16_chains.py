"""CPU checks for MB-037 exact FP16 chains and enforced work-loop qualification."""

import json

import numpy as np
import pytest

from core import config, provenance
from microbench.mechanisms import backend_compare, explore, oracle, run


@pytest.mark.parametrize("gid", [0, 1, 63, 65535])
@pytest.mark.parametrize("n", [4, 64, 256])
def test_fp16_serial_and_independent_sums_are_exact_and_detect_fault(gid, n):
    start = oracle.inputs(gid)
    for component in range(2):
        step = np.float16(start[component + 2])
        serial = np.float16(start[component])
        independent = [np.float16(start[component]), np.float16(0.0), np.float16(0.0), np.float16(0.0)]
        faulty_serial = serial
        faulty_independent = independent.copy()
        for _ in range(n // 4):
            for idx in range(4):
                serial = np.float16(serial + step)
                independent[idx] = np.float16(independent[idx] + step)
                faulty_serial = np.float16(faulty_serial + step)
                faulty_independent[idx] = np.float16(faulty_independent[idx] + step)
            faulty_serial = np.float16(faulty_serial + step)
            faulty_independent[0] = np.float16(faulty_independent[0] + step)
        reduced = np.float16(np.float16(np.float16(independent[0] + independent[1]) + independent[2]) + independent[3])
        faulty_reduced = np.float16(
            np.float16(np.float16(faulty_independent[0] + faulty_independent[1]) + faulty_independent[2])
            + faulty_independent[3]
        )
        expected = np.float32(oracle.expected(gid, n)[component])
        assert int(expected) < 2048
        assert np.float32(serial) == np.float32(reduced) == expected
        assert np.float32(faulty_serial) != expected and np.float32(faulty_reduced) != expected


def test_fp16_bounds_reject_rounding_iterations(tmp_path, monkeypatch):
    assert oracle.max_intermediate(65536, 256) < 2048
    assert oracle.max_intermediate(64, 512) >= 2048
    with pytest.raises(run.MechanismsError, match="max_exact_integer"):
        backend_compare.compare(None, "MB-037", "too-long", ["stock@32", "stock-llvm@32"], validation_iterations=512)
    spec = explore.definition()
    spec["ladders"]["MB-037"]["cases"] = ["full"]
    (tmp_path / "ladders.json").write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setattr(explore, "HERE", tmp_path)
    monkeypatch.setattr(explore.Path, "is_file", lambda self: True)
    with pytest.raises(run.MechanismsError, match="max_exact_integer"):
        explore.definition()


def test_work_loop_audit_counts_packed_scalar_dual_and_repeated_ops():
    gate = explore.definition()["ladders"]["MB-037"]["work_loop_gate"]
    packed_loop = """BB0:
  s_branch BB2
BB4:
  v_pk_add_f16 v0, v0, v1 ; encoding
  (then repeated 3 times)
BB2:
  s_cbranch_scc0 BB4
BB5:
  s_endpgm
"""
    scalar_loop = """BB0_0:
  s_branch .LBB0_3
BB0_2:
  v_add_f16_e32 v0, v0, v1 ; encoding
  (then repeated 7 times)
BB0_3:
  s_cbranch_scc0 .LBB0_2
BB0_5:
  s_endpgm
"""
    folded_loop = packed_loop.replace("(then repeated 3 times)", "")
    assert explore.work_loop_audit(packed_loop, gate) == {
        "loop_label": "BB4",
        "counts": {"fp16_add": 8},
        "expected": {"fp16_add": 8},
        "passed": True,
    }
    assert explore.work_loop_audit(scalar_loop, gate)["passed"] is True
    assert explore.work_loop_audit(folded_loop, gate)["passed"] is False
    for invalid in ("BB0:\n  s_endpgm\n", "BB0:\n  s_cbranch_scc0 BB0\nBB0:\n  s_endpgm\n",
                    "BB0:\n  s_cbranch_scc0 BB0\nBB1:\n  s_cbranch_scc0 BB1\n"):
        with pytest.raises(run.MechanismsError):
            explore.work_loop_audit(invalid, gate)


def test_per_value_work_gate_rejects_missing_or_mismatched_counts():
    lad = explore.definition()["ladders"]["MB-050"]
    assembly = """BB4:
  s_buffer_load_b64 s[0:1], s[4:7], s2
  s_buffer_load_b64 s[2:3], s[4:7], s3
  v_dual_add_f32 v0, v0, v1 :: v_dual_add_f32 v2, v2, v3
  (then repeated 33 times)
  s_cbranch_scc0 BB4
"""
    assert explore.work_loop_audit(assembly, explore.work_loop_gate_for_value("MB-050", lad, 2))["passed"]
    assert not explore.work_loop_audit(assembly, explore.work_loop_gate_for_value("MB-050", lad, 1))["passed"]
    incomplete = json.loads(json.dumps(lad))
    del incomplete["work_loop_gate"]["operations"]["adds"]["count_by_value"]["4"]
    with pytest.raises(run.MechanismsError, match="exactly one count"):
        explore.work_loop_gate_for_value("MB-050", incomplete, 2)
    extra = json.loads(json.dumps(lad))
    extra["work_loop_gate"]["operations"]["adds"]["count_by_value"]["16"] = 96
    with pytest.raises(run.MechanismsError, match="exactly one count"):
        explore.work_loop_gate_for_value("MB-050", extra, 2)
    with pytest.raises(run.MechanismsError, match="has no count"):
        explore.work_loop_gate_for_value("MB-050", lad, 16)


def test_longer_density_ladder_uses_its_own_work_budget():
    ladder = explore.definition()["ladders"]["MB-051"]
    assert ladder["step"] == 64
    for value in (1, 2, 4, 8):
        gate = explore.work_loop_gate_for_value("MB-051", ladder, value)
        assert gate["operations"]["adds"]["count"] == 128 + 2 * value
        assert gate["operations"]["probe_loads"]["count"] == value


def test_static_uses_requested_value_gate(tmp_path, monkeypatch):
    assembly = tmp_path / "assembly.txt"
    assembly.write_text("BB4:\n  s_buffer_load_b64 s[0:1], s[4:7], s2\n"
                        "  s_buffer_load_b64 s[2:3], s[4:7], s3\n"
                        "  v_dual_add_f32 v0, v0, v1 :: v_dual_add_f32 v2, v2, v3\n"
                        "  (then repeated 33 times)\n  s_cbranch_scc0 BB4\n")
    monkeypatch.setattr(run, "dispatch", lambda *_a, **_k: {
        "subgroup_size": 32, "statistics": {}, "run_directory": str(tmp_path),
        "representations": [{"name": "Assembly", "is_text": True, "file": str(assembly)}],
    })
    lad = explore.definition()["ladders"]["MB-050"]
    assert explore._static(None, "value-gate", lad, 2, "stock-wave32", tmp_path / "s.spv")["work_loop"]["passed"]
    assert not explore._static(None, "value-gate", lad, 1, "stock-wave32", tmp_path / "s.spv")["work_loop"]["passed"]


def test_explore_enforces_work_loop_gate_when_broad_signature_passes(tmp_path, monkeypatch):
    # Broad signature has 4 v_pk_add_f16 instructions outside the loop, but the work loop folded to 1.
    folded_asm = """BB0:
  v_pk_add_f16 v1, v1, v2 ; e0
  v_pk_add_f16 v1, v1, v2 ; e1
  v_pk_add_f16 v1, v1, v2 ; e2
BB4:
  v_pk_add_f16 v0, v0, v2 ; e3
  s_cbranch_scc0 BB4 ; e4
BB5:
  s_endpgm ; e5
"""
    asm_file = tmp_path / "folded.txt"
    asm_file.write_text(folded_asm, encoding="utf-8")
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "out")
    monkeypatch.setattr(run, "build", lambda _s: {})
    monkeypatch.setattr(run, "variant_spv", lambda *_a, **_k: tmp_path / "s.spv")
    monkeypatch.setattr(
        run,
        "dispatch",
        lambda *_a, **_k: {
            "subgroup_size": 32,
            "statistics": {},
            "representations": [{"name": "Assembly", "is_text": True, "file": str(asm_file)}],
            "run_directory": str(tmp_path),
        },
    )
    with pytest.raises(run.MechanismsError, match="work-loop gate failed"):
        explore.explore(None, "MB-037", "folded-must-fail", timing=False)


def test_backend_compare_records_work_loop_audit(tmp_path, monkeypatch):
    class _Session:
        def __init__(self):
            self.steps = []
            self.artifacts = []

        def record_artifact(self, path, **_kwargs):
            self.artifacts.append(path)

    session = _Session()
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "out")
    monkeypatch.setattr(run, "build", lambda _s: {})
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path)
    for profile in ("aco", "llvm"):
        (tmp_path / f"{profile}.toml").write_text(profile, encoding="utf-8")
    shader = tmp_path / "shader.spv"
    shader.write_bytes(b"shader")
    monkeypatch.setattr(run, "variant_spv", lambda *_a, **_k: shader)
    assembly = tmp_path / "assembly.txt"
    assembly.write_text(
        "BB0:\n  v_pk_add_f16 v0, v0, v1 ; 11111111\n  (then repeated 3 times)\n  s_cbranch_scc0 BB0 ; 22222222\n",
        encoding="utf-8",
    )

    def dispatch(_session, profile, name, spv, count, iterations, mode, **kwargs):
        control = kwargs.get("control", "normal")
        session.steps.append({"name": f"mechanisms_{name}", "returncode": 3 if control != "normal" else 0,
                              "env_snapshot": {"RADV_DEBUG": profile}})
        return {
            "identity": {"spv_sha256": provenance.sha256_file(spv), "binary_sha256": "runner",
                         "driver_files": {"driver": "ok"}},
            "device_id": 1, "vendor_id": 2, "driver_info": "driver", "subgroup_size": 32,
            "statistics": {"VGPRs": 8}, "readbacks_checked": 2,
            "representations": [{"name": "ACO IR" if profile == "aco" else "LLVM IR"},
                                {"name": "Assembly", "is_text": True, "file": str(assembly)}],
            "run_directory": name,
        }

    monkeypatch.setattr(run, "dispatch", dispatch)
    result = backend_compare.compare(session, "MB-037", "fp16-check", ["aco@32", "llvm@32"], [0], validation_iterations=256)
    assert all(row["work_loop_passed"] is True for row in result["results"])
    assert all(row["work_loop"]["counts"] == {"fp16_add": 8} for row in result["results"])
