"""CPU checks for the mechanism owner's independent backend comparison."""

import pytest

from core import config, provenance
from microbench.mechanisms import backend_compare, explore, run


class Session:
    def __init__(self):
        self.steps = []
        self.artifacts = []

    def record_artifact(self, path, **kwargs):
        self.artifacts.append(path)


def test_stats_and_slot_validation():
    assert backend_compare._stats({"Instructions": 0, "VGPRs": 12}, "llvm")["Instructions"] is None
    assert backend_compare._stats({"Instructions": 0}, "aco")["Instructions"] == 0
    assert backend_compare._slot("stock@32") == ("stock", 32)
    with pytest.raises(run.MechanismsError, match="invalid compiler profile"):
        backend_compare._slot("stock#twin")


def test_each_profile_runs_controls_and_signature_gate(tmp_path, monkeypatch):
    session = Session()
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "out")
    monkeypatch.setattr(run, "build", lambda session: {})
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path)
    for profile in ("aco", "llvm"):
        (tmp_path / f"{profile}.toml").write_text(profile, encoding="utf-8")
    shader = tmp_path / "shader.spv"
    shader.write_bytes(b"shader")
    control_shader = tmp_path / "control.spv"
    control_shader.write_bytes(b"control")
    monkeypatch.setattr(run, "variant_spv", lambda _s, kernel, _d, *args: control_shader
                        if kernel == "kernel_occupancy.comp" else shader)
    assembly = tmp_path / "assembly.txt"
    assembly.write_text("v_exp_f32 v0, v1 ; 12345678\n", encoding="utf-8")
    state = {"bad_driver": False, "iterations": []}

    def dispatch(_session, profile, name, spv, count, iterations, mode, **kwargs):
        control = kwargs.get("control", "normal")
        if control == "normal":
            state["iterations"].append(iterations)
        session.steps.append({"name": f"mechanisms_{name}", "returncode": 3 if control != "normal" else 0,
                              "env_snapshot": {"RADV_DEBUG": profile}})
        driver = "bad" if state["bad_driver"] and mode == "validate" and control == "normal" else "ok"
        return {"identity": {"spv_sha256": provenance.sha256_file(spv), "binary_sha256": "runner",
                             "driver_files": {"driver": driver}},
                "device_id": 1, "vendor_id": 2, "driver_info": "driver", "subgroup_size": 64,
                "statistics": {"Instructions": 0, "VGPRs": 12}, "readbacks_checked": 2,
                "representations": [{"name": "ACO IR" if profile == "aco" else "LLVM IR"},
                                    {"name": "Assembly", "is_text": True, "file": str(assembly)}],
                "run_directory": name}

    monkeypatch.setattr(run, "dispatch", dispatch)
    result = backend_compare.compare(session, "MB-016", "first", ["aco", "llvm"], [0])
    assert len(result["results"]) == 2
    assert all(row["code_identity_scope"] == "reported_assembly_not_verified_uploaded_binary" for row in result["results"])
    assert all(len(row["controls"]) == 3 for row in result["results"])
    assert all(row["signature_passed"] for row in result["results"])
    assert result["results"][1]["statistics"]["Instructions"] is None
    assert result["timing"] == "not run" and len(session.artifacts) == 1
    longer = backend_compare.compare(session, "MB-016", "longer", ["aco", "llvm"], [0], validation_iterations=256)
    assert longer["iterations"] == 256 and state["iterations"][-4:] == [256] * 4
    state["bad_driver"] = True
    with pytest.raises(run.MechanismsError, match="identity or code differ"):
        backend_compare.compare(session, "MB-016", "second", ["aco", "llvm"], [0])


def test_refuses_invalid_ladder_and_values(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(run.MechanismsError, match="unknown ladder"):
        backend_compare.compare(Session(), "unknown", "x", ["a", "b"])
    with pytest.raises(run.MechanismsError, match="unique subset"):
        backend_compare.compare(Session(), "MB-016", "x", ["a", "b"], [999999])
    with pytest.raises(run.MechanismsError, match="multiple"):
        backend_compare.compare(Session(), "MB-031", "x", ["a", "b"], [0], validation_iterations=255)


def test_unsynchronized_neighbor_ladder_refuses_before_dispatch(monkeypatch):
    monkeypatch.setattr(run, "build", lambda *_: pytest.fail("blocked ladder reached build"))
    with pytest.raises(run.MechanismsError, match="neighbor read races"):
        backend_compare.compare(Session(), "MB-015b", "blocked", ["a", "b"], [0])
    with pytest.raises(run.MechanismsError, match="neighbor read races"):
        explore.explore(Session(), "MB-015b", "blocked", timing=False)
