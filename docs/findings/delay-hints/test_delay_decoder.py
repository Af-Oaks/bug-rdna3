"""Tests for standalone S_DELAY_ALU decoder.

Validates:
1. Known hand-calculated bitfield decodings (single, dual-same, combined-skip).
2. Reserved and unknown bit handling (codes 8, 12..15, skip 6..7, non-zero reserved bits 15:11).
3. Edge cases: empty shader, shader with zero hints, shader with only waitcnt/nop.
4. Real production shader validation using the fresh Remnant II compute shader
   e4e11cc77a498f8f.main.00425b93a4329868.comp (142 s_delay_alu instructions).
"""

from __future__ import annotations

from pathlib import Path
import pytest

from delay_decoder import (
    decode_simm16,
    decode_delay_line,
    analyze_assembly,
    DEP_CODES,
    SKIP_CODES,
)


def test_decode_simm16_single_conditions():
    # 0x0001: instid0 = VALU_DEP_1 (1), skip = 0, instid1 = 0
    id0, name0, skip, sname, id1, name1, res, unk = decode_simm16(0x0001)
    assert id0 == 1 and name0 == "VALU_DEP_1"
    assert skip == 0 and sname == "SAME"
    assert id1 == 0 and name1 == "NO_DEP"
    assert res == 0
    assert not unk

    # 0x0004: VALU_DEP_4
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x0004)
    assert id0 == 4 and name0 == "VALU_DEP_4"
    assert not unk

    # 0x0005: TRANS32_DEP_1
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x0005)
    assert id0 == 5 and name0 == "TRANS32_DEP_1"
    assert not unk

    # 0x0007: TRANS32_DEP_3
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x0007)
    assert id0 == 7 and name0 == "TRANS32_DEP_3"
    assert not unk

    # 0x0009: SALU_CYCLE_1
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x0009)
    assert id0 == 9 and name0 == "SALU_CYCLE_1"
    assert not unk

    # 0x000b: SALU_CYCLE_3
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x000b)
    assert id0 == 11 and name0 == "SALU_CYCLE_3"
    assert not unk


def test_decode_simm16_combined_conditions():
    # 0x0091: instid0=VALU_DEP_1 (1), skip=NEXT (1<<4 = 0x10), instid1=VALU_DEP_1 (1<<7 = 0x80)
    # 1 + 0x10 + 0x80 = 0x0091
    id0, name0, skip, sname, id1, name1, res, unk = decode_simm16(0x0091)
    assert id0 == 1 and name0 == "VALU_DEP_1"
    assert skip == 1 and sname == "NEXT"
    assert id1 == 1 and name1 == "VALU_DEP_1"
    assert res == 0
    assert not unk

    # 0x0122: instid0=VALU_DEP_2 (2), skip=SKIP_1 (2<<4 = 0x20), instid1=VALU_DEP_2 (2<<7 = 0x100)
    # 2 + 0x20 + 0x100 = 0x0122
    id0, name0, skip, sname, id1, name1, res, unk = decode_simm16(0x0122)
    assert id0 == 2 and name0 == "VALU_DEP_2"
    assert skip == 2 and sname == "SKIP_1"
    assert id1 == 2 and name1 == "VALU_DEP_2"
    assert res == 0
    assert not unk

    # 0x01b1: instid0=VALU_DEP_1 (1), skip=SKIP_2 (3<<4 = 0x30), instid1=VALU_DEP_3 (3<<7 = 0x180)
    # 1 + 0x30 + 0x180 = 0x01b1
    id0, name0, skip, sname, id1, name1, res, unk = decode_simm16(0x01b1)
    assert id0 == 1 and name0 == "VALU_DEP_1"
    assert skip == 3 and sname == "SKIP_2"
    assert id1 == 3 and name1 == "VALU_DEP_3"
    assert not unk

    # 0x04d9: instid0=SALU_CYCLE_1 (9), skip=SKIP_4 (5<<4 = 0x50), instid1=SALU_CYCLE_1 (9<<7 = 0x480)
    # 9 + 0x50 + 0x480 = 0x04d9
    id0, name0, skip, sname, id1, name1, res, unk = decode_simm16(0x04d9)
    assert id0 == 9 and name0 == "SALU_CYCLE_1"
    assert skip == 5 and sname == "SKIP_4"
    assert id1 == 9 and name1 == "SALU_CYCLE_1"
    assert not unk


def test_decode_simm16_unknown_and_reserved():
    # Reserved FMA accumulation (0x8)
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x0008)
    assert id0 == 8 and name0 == "FMA_ACCUM_CYCLE_1"
    assert unk  # Reserved flag triggered

    # Undefined dependency code 0xc
    id0, name0, _, _, _, _, _, unk = decode_simm16(0x000c)
    assert id0 == 12 and name0 == "UNKNOWN_DEP_12"
    assert unk

    # Reserved skip code 0x6
    _, _, skip, sname, _, _, _, unk = decode_simm16(0x0061)
    assert skip == 6 and sname == "RESERVED_6"
    assert unk

    # Non-zero upper reserved bits 15:11 (e.g. 0x0800)
    _, _, _, _, _, _, res, unk = decode_simm16(0x0801)
    assert res == 1
    assert unk


def test_decode_delay_line_disasm_matching():
    line = "\ts_delay_alu instid0(VALU_DEP_1) | instskip(SKIP_2) | instid1(VALU_DEP_3) ; bf8701b1"
    decoded = decode_delay_line(line, line_no=42, bb="BB2")
    assert decoded.line_number == 42
    assert decoded.bb == "BB2"
    assert decoded.raw_hex == 0xbf8701b1
    assert decoded.simm16 == 0x01b1
    assert decoded.instid0_name == "VALU_DEP_1"
    assert decoded.instskip_name == "SKIP_2"
    assert decoded.instid1_name == "VALU_DEP_3"
    assert decoded.is_dual and decoded.is_combined_skip
    assert not decoded.is_single
    assert decoded.disasm_match


def test_empty_and_zero_hint_shaders():
    empty_shader = "Representation: Assembly (Final Assembly)\n\n"
    res_empty = analyze_assembly(empty_shader)
    assert res_empty.total_instructions == 0
    assert res_empty.delay_count == 0
    assert res_empty.delay_density_total == 0.0
    assert res_empty.delay_density_alu == 0.0

    no_delay_shader = """Representation: Assembly (Final Assembly)
BB0:
\ts_mov_b32 s0, 1 ; be8000ff 00000001
\tv_mov_b32_e32 v0, 0 ; 7e000280
\ts_waitcnt lgkmcnt(0) ; bf89fc07
\ts_nop 0 ; bf800000
\ts_endpgm ; bfb00000
"""
    res_no_delay = analyze_assembly(no_delay_shader)
    assert res_no_delay.total_instructions == 5
    assert res_no_delay.delay_count == 0
    assert res_no_delay.class_counts.get("s_waitcnt") == 1
    assert res_no_delay.class_counts.get("s_nop") == 1
    assert res_no_delay.delay_density_total == 0.0


def test_real_remnant2_shader_validation():
    p = Path("data/sessions/remnant2/20260907-233500_remnant2_p2-delay-audit/isa/stock/e4e11cc77a498f8f.main.00425b93a4329868.comp")
    if not p.is_file():
        pytest.skip("Remnant II extracted file not available in test run")

    content = p.read_text(encoding="utf-8")
    analysis = analyze_assembly(content, pipeline_hash="00425b93a4329868", stage="comp", file_path=str(p))

    # Historical and source expectations
    assert analysis.delay_count == 142
    assert analysis.total_instructions > 3000
    assert analysis.class_counts.get("s_delay_alu") == 142
    assert analysis.unknown_count == 0  # All 142 hints in production shader are strictly valid

    # Check that waits and NOPs are kept separate
    assert analysis.class_counts.get("s_waitcnt", 0) > 0
    assert analysis.class_counts.get("s_delay_alu") != analysis.total_instructions

    # Verify every decoded hint matches its disasm text
    for d in analysis.delays:
        assert d.disasm_match, f"Disasm mismatch on line {d.line_number}: {d.raw_line}"


def test_missing_and_wrong_encoding_are_rejected():
    with pytest.raises(ValueError):
        decode_delay_line("s_delay_alu")
    with pytest.raises(ValueError):
        decode_delay_line("s_delay_alu ; bf800001")


def test_archive_bundle_is_not_one_shader():
    with pytest.raises(ValueError):
        analyze_assembly("source_blake3: data\ns_delay_alu instid0(VALU_DEP_1) ; bf870001")
