"""Regressions for descriptive inputs and non-vacuous emitted-code gates."""

from __future__ import annotations

import json

import pytest

from microbench.pattern_attack import generate, qualify, run, spec


def test_missing_load_wait_cells_are_counted_without_becoming_zero() -> None:
    rows = [{"load_use_distance_mean": ""}, {"load_use_distance_mean": "4"},
            {"load_use_distance_mean": "6"}]
    summary = spec.distribution(rows, "load_use_distance_mean")
    assert summary["valid"] == 2 and summary["missing"] == 1
    assert summary["p50"] == 5
    with pytest.raises(spec.PatternSpecError):
        spec.distribution([{"load_use_distance_mean": "bad"}], "load_use_distance_mean")


def test_saved_sources_preserve_distinct_title_targets(tmp_path) -> None:
    frozen = spec.freeze()
    assert "next vmcnt wait" in frozen["load_distance_definition"]
    assert frozen["titles"]["eldenring"]["census"]["fragment"]["vgpr_p50"] == 48
    assert frozen["titles"]["sottr"]["census"]["fragment"]["vgpr_p50"] == 72
    source = tmp_path / "patterns.json"
    source.write_text(json.dumps(frozen), encoding="utf-8")
    manifest = generate.generate(source, tmp_path / "generated")
    assert len(manifest["cases"]) == 56
    assert manifest["cases"]["eldenring_fragment_registers"]["amount"] == 48
    assert manifest["cases"]["sottr_fragment_registers"]["amount"] == 72
    assert manifest["cases"]["register_ladder_160"]["amount"] == 160


def test_signature_gate_rejects_vacuous_register_and_wait_variants() -> None:
    baseline = {"vgprs": 24, "smem_loads": 2, "vmem_loads": 1,
                "vmem_to_next_wait_n": 1, "waitcnt": 3, "valu_add": 1}
    register_case = {"mode": "registers", "amount": 72,
                     "min_signature": {"metric": "vgprs", "minimum": 72}}
    weak = {**baseline, "vgprs": 48}
    assert qualify.gate(register_case, weak, baseline, "changed", "baseline")
    assert qualify.gate(register_case, {**weak, "vgprs": 96}, baseline,
                        "same", "same") == ["identical machine code to baseline"]
    wait_case = {"mode": "wait_chain", "amount": 7,
                 "min_signature": {"metric": "waitcnt", "minimum": 1}}
    assert "no extra wait instruction" in qualify.gate(wait_case, baseline, baseline,
                                                          "changed", "baseline")


def test_rotated_case_does_not_pass_missing_loop_analysis() -> None:
    case = {"mode": "scalar_rotated", "amount": 1,
            "min_signature": {"metric": "smem_loads", "minimum": 1}}
    baseline = {"smem_loads": 1}
    observed = {"smem_loads": 2, "loop_pointer_loads": None}
    assert "loop pointer load analysis unavailable" in qualify.gate(case, observed, baseline, "different", "base")


def test_wave64_statistic_is_normalized_before_occupancy_claim() -> None:
    assembly = "\ts_waitcnt vmcnt(0)\n\tv_add_f32 v0, v1, v2\n"
    stats = {"Subgroups per SIMD": 24, "VGPRs": 60}
    w64 = qualify.features(assembly, stats, 64)
    assert w64["max_waves_wave32_equiv"] == 24
    assert w64["physical_wave_capacity"] == 12
    assert w64["lane_capacity"] == 768
    w32 = qualify.features(assembly, stats, 32)
    assert w32["physical_wave_capacity"] == 24


def test_timing_refused_before_any_gpu_or_artifact_access(tmp_path) -> None:
    with pytest.raises(run.PatternAttackError, match="exploratory entry point"):
        run.dispatch(None, "stock-wave32", "forbidden-time", tmp_path / "unused.spv",
                     count=64, iterations=64, mode="time")
    assert not (run.artifacts_root() / "runs" / "forbidden-time").exists()


def test_explore_slots_need_an_explicit_size_and_match_the_report(tmp_path) -> None:
    import hashlib
    import json

    from microbench.pattern_attack import explore
    assert explore.split_slot("stock@64#twin") == ("stock", 64)
    with pytest.raises(run.PatternAttackError, match="explicit"):
        explore.split_slot("stock")
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"cases": {"baseline": {}}}))
    rep = tmp_path / "q.json"
    rep.write_text(json.dumps({"manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                               "profile": "stock", "required_subgroup": 64,
                               "cases": {"baseline": {"qualified": True}}}))
    assert explore._qualified(manifest, {"stock@64": rep}, ["baseline"])
    with pytest.raises(run.PatternAttackError, match="not stock@32"):
        explore._qualified(manifest, {"stock@32": rep}, ["baseline"])


def test_register_ilp_always_makes_the_same_number_of_updates() -> None:
    from microbench.pattern_attack import generate as gen
    for amount in (*gen.ILP_LADDER, *gen.ILP_BRACKET):
        source = gen.render("register_ilp", amount)
        assert source.count(" = (r") == gen.ILP_UPDATES, amount


def test_rotated_loop_keeps_the_body_and_gates_on_the_hoisted_descriptor() -> None:
    plain, rotated = generate.render("scalar", 4), generate.render("scalar_rotated", 4)
    body = [line for line in plain.splitlines() if "probe.data" in line or "sum +=" in line]
    assert body == [line for line in rotated.splitlines() if "probe.data" in line or "sum +=" in line]
    assert "do {" in rotated and "} while (i < pc.iterations);" in rotated and "for (" not in rotated
    in_loop = ("BB1:\n\ts_load_b128 s[0:3], s[2:3], null ; f4080001 f8000000\nBB4:\n"
               "\ts_load_b128 s[8:11], s[2:3], 0x20 ; f4080201 f8000020\n"
               "\ts_buffer_load_b64 s[6:7], s[8:11], s5 ; f4240184 0a000000\n"
               "\ts_cbranch_scc0 BB4 ; bfa1ff94\n")
    hoisted = in_loop.replace("BB4:\n\ts_load_b128 s[8:11], s[2:3], 0x20 ; f4080201 f8000020\n",
                              "\ts_load_b128 s[8:11], s[2:3], 0x20 ; f4080201 f8000020\nBB4:\n")
    assert qualify.loop_pointer_loads(in_loop) == 1
    assert qualify.loop_pointer_loads(hoisted) == 0
    case = {"mode": "scalar_rotated", "amount": 4, "min_signature": {"metric": "smem_loads", "minimum": 1}}
    baseline = {"smem_loads": 2, "loop_pointer_loads": 0}
    assert "descriptor load still inside the loop" in qualify.gate(
        case, {"smem_loads": 6, "loop_pointer_loads": 1}, baseline, "changed", "baseline")
    assert qualify.gate(case, {"smem_loads": 6, "loop_pointer_loads": 0}, baseline, "changed", "baseline") == []
