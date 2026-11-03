"""The backend comparison must not interpret unavailable counters as zero."""

import pytest

from core import config
from microbench.fp32_vopd import backend_compare, run


class Session:
    def __init__(self):
        self.steps = []


def test_compiler_statistics_are_missing_under_llvm_or_unknown():
    raw = {"Instructions": 0, "VGPRs": 12, "VOPD": 0}
    assert backend_compare._statistics(raw, "aco")["Instructions"] == 0
    for backend in ("llvm", "unknown"):
        stats = backend_compare._statistics(raw, backend)
        assert stats["Instructions"] is None and stats["VOPD"] is None
        assert stats["VGPRs"] == 12 and stats["Code size"] is None


def test_distinct_backend_records_and_mismatches(tmp_path, monkeypatch):
    assembly = tmp_path / "asm"
    assembly.write_text("v_add_f32 v0, v1, v2 ; 12345678\n", encoding="utf-8")
    session = Session()
    state = {"different_spv": False, "changed_driver": False}
    monkeypatch.setattr(run, "binary_path", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path)
    for profile in ("aco", "llvm"):
        (tmp_path / f"{profile}.toml").write_text(profile, encoding="utf-8")

    def dispatch(_session, profile, label, count, iterations, mode, control):
        session.steps.append({"name": f"fp32_vopd_{label}", "returncode": 0,
                              "env_snapshot": {"RADV_DEBUG": profile}})
        spv = "different" if state["different_spv"] and profile == "llvm" else "same"
        driver = "changed" if state["changed_driver"] and control == "partial-write" else "driver"
        return {"identity": {"spv_sha256": spv, "binary_sha256": "runner", "driver_files": {"driver": driver}},
                "device_id": 1, "vendor_id": 2, "driver_info": "v", "subgroup_size": 64,
                "statistics": {"Instructions": 0, "VGPRs": 12}, "readbacks_checked": 3,
                "representations": [{"name": "LLVM IR" if profile == "llvm" else "ACO IR"},
                                    {"name": "Assembly", "is_text": True, "file": str(assembly)}],
                "run_directory": label}

    monkeypatch.setattr(run, "dispatch", dispatch)
    result = backend_compare.compare(session, "test", "smoke", ["aco", "llvm"])
    assert [x["backend_representation"] for x in result["profiles"]] == ["aco", "llvm"]
    assert result["profiles"][1]["statistics"]["Instructions"] is None
    assert len(result["profiles"][0]["runs"]) == 5 and result["timing"] == "not run"
    session.steps.clear()
    state["different_spv"] = True
    with pytest.raises(run.Fp32VopdError, match="identical SPIR-V"):
        backend_compare.compare(session, "different", "smoke", ["aco", "llvm"])
    session.steps.clear()
    state.update(different_spv=False, changed_driver=True)
    with pytest.raises(run.Fp32VopdError, match="identity or emitted code changed"):
        backend_compare.compare(session, "driver", "smoke", ["aco", "llvm"])


def test_rejects_duplicate_or_empty_profiles():
    for profiles in (["a", "a"], ["a", ""], ["a"]):
        with pytest.raises(run.Fp32VopdError, match="two distinct"):
            backend_compare.compare(None, "x", "smoke", profiles)
