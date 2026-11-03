"""CPU regressions for the fp32_vopd emitted-code checks and block statistics."""

import pytest

from microbench.fp32_vopd import analyze

# The reviewed BK-002 pair: opposite destination parity, and the same-position
# sources sit in different operand banks (v5 bank 1 / v4 bank 0; v7 bank 3 / v6 bank 2).
PAIRED_ISA = """
BB0:
	s_load_b128 s[0:3], s[0:1], 0x0
	v_mov_b32 v4, 1.0
	s_delay_alu instid0(VALU_DEP_1)
	v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6
	s_waitcnt vmcnt(0)
	global_store_b128 v0, v[4:7], s[0:1]
	s_endpgm
"""

UNPAIRED_ISA = """
BB0:
	s_load_b128 s[0:3], s[0:1], 0x0
	v_add_f32 v5, v7, v5
	v_add_f32 v4, v6, v4
	s_waitcnt vmcnt(0)
	global_store_b128 v0, v[4:7], s[0:1]
	s_endpgm
"""

B_STATS = {"VOPD": 1, "VGPRs": 8, "SGPRs": 6, "Code Size": 128, "Scratch Bytes Per Wave": 0}
C_STATS = {"VOPD": 0, "VGPRs": 8, "SGPRs": 6, "Code Size": 136, "Scratch Bytes Per Wave": 0}


def test_dual_pair_is_parsed_with_registers_and_parity():
    report = analyze.inspect_isa(PAIRED_ISA)
    assert report.dual_count == 1
    pair = report.dual_pairs[0]
    assert pair.signature == "v5=v5+v7 :: v4=v4+v6"
    assert pair.parity_opposite
    assert [h.destination_parity for h in pair.halves] == ["odd", "even"]
    assert [h.source_banks for h in pair.halves] == [[1, 3], [0, 2]]
    assert pair.same_position_banks_differ == [True, True]


def test_documented_bank_expectations_from_the_findings():
    """Study step 3: src0 banks 1/0, src1 banks 3/2, destinations odd/even."""
    pair = analyze.inspect_isa(PAIRED_ISA).dual_pairs[0]
    src0 = [h.source_banks[0] for h in pair.halves]
    src1 = [h.source_banks[1] for h in pair.halves]
    assert src0 == [1, 0]
    assert src1 == [3, 2]


def test_unpaired_assembly_reports_no_dual_issue():
    report = analyze.inspect_isa(UNPAIRED_ISA)
    assert report.dual_count == 0
    assert report.instruction_counts["v_add_f32"] == 2


def test_instruction_classes_are_counted():
    counts = analyze.inspect_isa(PAIRED_ISA).instruction_counts
    assert counts["s_delay_alu"] == 1
    assert counts["s_waitcnt"] == 1
    assert counts["v_dual_"] == 1
    assert counts["global_store_"] == 1


def test_comments_and_labels_are_not_instructions():
    report = analyze.inspect_isa("BB0:\n\t; a comment\n\tv_add_f32 v1, v2, v3 // trailing\n")
    assert report.total_lines == 1


def test_empty_assembly_is_refused():
    with pytest.raises(analyze.Fp32VopdAnalysisError, match="empty"):
        analyze.inspect_isa("   \n\n")


def test_effect_gate_passes_only_when_the_pair_appears_and_disappears():
    effect = analyze.compare_arms(analyze.inspect_isa(PAIRED_ISA),
                                  analyze.inspect_isa(UNPAIRED_ISA), B_STATS, C_STATS)
    assert effect["effect_passed"]
    assert effect["pair_formed_in_b"] and effect["pair_removed_in_c"]
    assert effect["statistic_agrees"]
    assert effect["b_signatures"] == ["v5=v5+v7 :: v4=v4+v6"]


def test_vacuous_null_is_rejected_when_b_forms_no_pair():
    """B without a pair means the intervention had nothing to remove."""
    effect = analyze.compare_arms(analyze.inspect_isa(UNPAIRED_ISA),
                                  analyze.inspect_isa(UNPAIRED_ISA),
                                  {"VOPD": 0}, {"VOPD": 0})
    assert not effect["effect_passed"]
    assert not effect["pair_formed_in_b"]


def test_ineffective_flag_is_rejected_when_c_keeps_the_pair():
    effect = analyze.compare_arms(analyze.inspect_isa(PAIRED_ISA),
                                  analyze.inspect_isa(PAIRED_ISA), B_STATS, B_STATS)
    assert not effect["effect_passed"]
    assert not effect["pair_removed_in_c"]


def test_disagreeing_driver_statistic_is_surfaced():
    effect = analyze.compare_arms(analyze.inspect_isa(PAIRED_ISA),
                                  analyze.inspect_isa(UNPAIRED_ISA),
                                  {"VOPD": 7}, {"VOPD": 0})
    assert effect["effect_passed"]
    assert not effect["statistic_agrees"]


def test_resources_expose_spills():
    summary = analyze.resource_summary({"VGPRs": 8, "Scratch Bytes Per Wave": 64})
    assert summary["spilled"]
    assert summary["spills"] == {"Scratch Bytes Per Wave": 64}
    assert not analyze.resource_summary(B_STATS)["spilled"]


def test_missing_statistics_are_refused():
    with pytest.raises(analyze.Fp32VopdAnalysisError):
        analyze.resource_summary({})


def test_final_assembly_takes_the_last_text_representation():
    record = {"representations": [
        {"name": "NIR", "file": "a", "is_text": True},
        {"name": "ACO IR", "file": "b", "is_text": True},
        {"name": "Assembly", "file": "c", "is_text": True},
        {"name": "binary", "file": "d", "is_text": False},
    ]}
    assert analyze.final_assembly(record, lambda path: path) == "c"


def test_final_assembly_refuses_a_record_with_no_text():
    with pytest.raises(analyze.Fp32VopdAnalysisError):
        analyze.final_assembly({"representations": [{"file": "x", "is_text": False}]}, str)


def test_bootstrap_resamples_whole_blocks():
    assert analyze.bootstrap_ci([0.8, 0.8], seed=5) == (0.8, 0.8, 0.8)


@pytest.mark.parametrize("ratios", [[], [0], [-1], [float("nan")], [float("inf")]])
def test_invalid_ratios_are_not_reported_as_nulls(ratios):
    with pytest.raises(analyze.Fp32VopdAnalysisError):
        analyze.bootstrap_ci(ratios)


def test_equivalence_verdict_inside_the_margin():
    stats = analyze.paired_block_stats([1.0] * 20, (0.98, 1.02))
    assert stats["verdict"] == "equivalent"
    assert stats["blocks"] == 20


def test_improvement_and_regression_verdicts():
    assert analyze.paired_block_stats([0.90] * 20, (0.98, 1.02))["verdict"] == \
        "practical_improvement"
    assert analyze.paired_block_stats([1.20] * 20, (0.98, 1.02))["verdict"] == \
        "practical_regression"


def test_straddling_interval_is_inconclusive():
    ratios = [0.95, 1.05] * 10
    assert analyze.paired_block_stats(ratios, (0.98, 1.02))["verdict"] == "inconclusive"


def test_invalid_margin_is_refused():
    with pytest.raises(analyze.Fp32VopdAnalysisError, match="margin"):
        analyze.paired_block_stats([1.0], (1.02, 0.98))


def test_calibration_needs_equivalence_and_enough_blocks():
    good = analyze.paired_block_stats([1.0] * 20, (0.98, 1.02))
    assert analyze.calibration_passed(good, (0.98, 1.02), 20)
    assert not analyze.calibration_passed(good, (0.98, 1.02), 21)
    short = analyze.paired_block_stats([1.0] * 4, (0.98, 1.02))
    assert not analyze.calibration_passed(short, (0.98, 1.02), 20)
    drifting = analyze.paired_block_stats([0.90] * 20, (0.98, 1.02))
    assert not analyze.calibration_passed(drifting, (0.98, 1.02), 20)
