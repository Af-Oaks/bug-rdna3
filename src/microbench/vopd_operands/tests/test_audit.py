"""A1 fixture predictions are fail-closed and source-identified."""

import json

import pytest

from analysis import pairing
from microbench.vopd_operands import audit, generate, qualify, run


def test_six_frozen_fixtures_cover_both_legal_and_illegal_paths() -> None:
    result = audit.audit()
    assert len(result["cases"]) == 6
    assert result["cases"]["legal"]["parser_outcome"] == "would_pair"
    assert result["cases"]["source_bank_conflict"]["parser_outcome"] == "bank_conflict"
    assert result["cases"]["sgpr_and_literal"]["eligible"] is False
    assert len(result["sources_sha256"]) == 3


def test_changed_prediction_is_rejected(tmp_path) -> None:
    source = json.loads(audit.SPEC.read_text(encoding="utf-8"))
    source["cases"]["conflicting_literals"]["expected"] = "would_pair"
    changed = tmp_path / "cases.json"
    changed.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(audit.OperandAuditError, match="conflicting_literals"):
        audit.audit(changed)


def test_radv_repetition_marker_expands_before_vopd_count() -> None:
    raw = "BB0:\n\tv_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6\n\t(then repeated 3 times)\n"
    expanded = qualify.expand_repetitions(raw)
    report = pairing.analyse_text("Representation: Final Assembly\n" + expanded)
    assert report.already_vopd == 4


def test_llvm_vopd_counter_is_unavailable_not_zero():
    llvm = {"representations": [{"name": "LLVM IR"}], "statistics": {"VOPD": 0}}
    assert qualify.backend_vopd_statistic(llvm, 3) == ("llvm", None)
    aco = {"representations": [{"name": "ACO IR"}], "statistics": {"VOPD": 3}}
    assert qualify.backend_vopd_statistic(aco, 3) == ("aco", 3)
    with pytest.raises(run.VopdOperandsError, match="disagreement"):
        qualify.backend_vopd_statistic(aco, 2)
    with pytest.raises(run.VopdOperandsError, match="cannot identify"):
        qualify.backend_vopd_statistic({"representations": []}, 0)


def test_generated_variants_preserve_useful_work_and_refuse_timing(tmp_path) -> None:
    manifest = generate.generate(tmp_path / "generated")
    assert len(manifest["cases"]) == 13
    for case in manifest["cases"].values():
        source = (tmp_path / "generated" / case["source"]).read_text(encoding="utf-8")
        assert source.count("sum += input_value.zw;") == 8
        assert "pc.iterations >> 31u" in source
    with pytest.raises(run.VopdOperandsError, match="exploratory entry point"):
        run.dispatch(None, "stock-wave32", "forbidden-a1-time", tmp_path / "unused.spv",
                     count=64, iterations=64, mode="time")


def test_explore_block_interval_and_qualification_gate(tmp_path) -> None:
    import hashlib
    import json

    from microbench.vopd_operands import explore
    iv = explore.block_interval([1.0, 1.02, 0.98, 1.01, 0.99, 1.0])
    assert iv["ci"][0] <= iv["median"] <= iv["ci"][1] and iv["blocks"] == 6
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"cases": {"base": {}, "x": {}}}))
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    rep = tmp_path / "q.json"
    rep.write_text(json.dumps({"manifest_sha256": digest, "profile": "stock-wave32",
                               "cases": {"base": {"static_qualified": True}, "x": {"static_qualified": False}}}))
    assert explore._qualified(manifest, {"stock-wave32": rep}, ["base"])
    with pytest.raises(run.VopdOperandsError, match="not statically qualified"):
        explore._qualified(manifest, {"stock-wave32": rep}, ["base", "x"])
    with pytest.raises(run.VopdOperandsError, match="profile"):
        explore._qualified(manifest, {"stock-wave32-novopd": rep}, ["base"])


def test_bank_probe_variants_and_work_loop_gates() -> None:
    from microbench.vopd_operands import probe_bank

    for name in probe_bank.NORMAL_VARIANTS:
        src = probe_bank.render_bank_variant(name)
        expected_step = "sum += vec2(input_value.z);" if name == "shared_z_compensated" else "sum += vec2(step_z);"
        assert src.count(expected_step) == 8
        assert "(input_value.w - input_value.z);" in src
    fault_src = probe_bank.render_bank_variant("bank1_fault")
    assert fault_src.count("sum += vec2(step_z);") == 9
    assert "pc.iterations + (gid >> 31u)" in probe_bank.render_bank_variant("bank2_remedy")

    blocked_asm = (
        "BB0:\n\ts_branch BB4\n"
        "BB4:\n"
        + "\tv_add_f32_e32 v4, v1, v4\n\tv_add_f32_e32 v5, v1, v5\n" * 8
        + "\ts_add_co_i32 s4, s4, 8\n\ts_cbranch_scc1 BB4\n"
        "BB5:\n\ts_endpgm\n"
    )
    blocked_loop = probe_bank.audit_work_loop(blocked_asm, "bank1_blocked.comp", expected_adds=16)
    assert blocked_loop["passed"] is True
    assert blocked_loop["scalar_fp32_adds"] == 16
    assert blocked_loop["vopd"] == 0
    assert blocked_loop["bank_conflict"] == 15
    assert blocked_loop["step_banks"] == [1]
    assert probe_bank.evaluate_bank_gates(
        "bank1_blocked", "aco", "stock-wave32",
        {"actual_wave": 32, "vopd": 0, "work_loop": blocked_loop},
    ) == []
    assert probe_bank.evaluate_bank_gates(
        "bank2_remedy", "aco", "stock-wave32",
        {"actual_wave": 32, "vopd": 0, "work_loop": blocked_loop},
    ) != []

    remedy_asm = (
        "BB0:\n\ts_branch BB4\n"
        "BB4:\n\tv_dual_add_f32 v5, v5, v2 :: v_dual_add_f32 v4, v2, v4\n\t(then repeated 7 times)\n"
        "\ts_add_co_i32 s3, s3, 8\n\ts_cbranch_scc1 BB4\n"
        "BB5:\n\ts_endpgm\n"
    )
    remedy_loop = probe_bank.audit_work_loop(remedy_asm, "bank2_remedy.comp", expected_adds=16)
    assert remedy_loop["passed"] is True
    assert remedy_loop["scalar_fp32_adds"] == 16
    assert remedy_loop["vopd"] == 8
    assert remedy_loop["bank_conflict"] == 0
    assert remedy_loop["step_banks"] == [2]
    assert probe_bank.evaluate_bank_gates(
        "bank2_remedy", "aco", "stock-wave32",
        {"actual_wave": 32, "vopd": 8, "work_loop": remedy_loop},
    ) == []

    fault_asm = (
        "BB0:\n\ts_branch BB4\n"
        "BB4:\n"
        + "\tv_add_f32_e32 v4, v1, v4\n\tv_add_f32_e32 v5, v1, v5\n" * 9
        + "\ts_add_co_i32 s4, s4, 8\n\ts_cbranch_scc1 BB4\n"
        "BB5:\n\ts_endpgm\n"
    )
    fault_loop = probe_bank.audit_work_loop(fault_asm, "bank1_fault.comp", expected_adds=16)
    assert fault_loop["passed"] is False
    assert fault_loop["scalar_fp32_adds"] == 18
    assert probe_bank.evaluate_bank_gates(
        "bank1_fault", "aco", "stock-wave32",
        {"actual_wave": 32, "vopd": 0, "work_loop": fault_loop},
    ) == []
