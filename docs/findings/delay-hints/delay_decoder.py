"""Standalone S_DELAY_ALU decoder and descriptive analyzer for RDNA3 ISA.

P2 Investigation: A1-11 S_DELAY_ALU Characterization.
Location: docs/findings/delay-hints/delay_decoder.py

Decodes GFX11+ (RDNA3) SOPP opcode 7 (s_delay_alu, 0xbf87xxxx), verifies bitfields
against disassembler text, classifies dependency and skip patterns, and computes
descriptive statistics with explicit instruction denominators.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# ISA Bitfield Mappings according to RDNA3 Manual §§5.7, 16.5 & ACO Source
# ---------------------------------------------------------------------------

DEP_CODES: dict[int, str] = {
    0x0: "NO_DEP",
    0x1: "VALU_DEP_1",
    0x2: "VALU_DEP_2",
    0x3: "VALU_DEP_3",
    0x4: "VALU_DEP_4",
    0x5: "TRANS32_DEP_1",
    0x6: "TRANS32_DEP_2",
    0x7: "TRANS32_DEP_3",
    0x8: "FMA_ACCUM_CYCLE_1",  # Reserved in Table 19; single cycle penalty in §16.5
    0x9: "SALU_CYCLE_1",
    0xa: "SALU_CYCLE_2",
    0xb: "SALU_CYCLE_3",
}

DEP_CATEGORIES: dict[str, str] = {
    "NO_DEP": "none",
    "VALU_DEP_1": "valu",
    "VALU_DEP_2": "valu",
    "VALU_DEP_3": "valu",
    "VALU_DEP_4": "valu",
    "TRANS32_DEP_1": "trans",
    "TRANS32_DEP_2": "trans",
    "TRANS32_DEP_3": "trans",
    "FMA_ACCUM_CYCLE_1": "fma_accum",
    "SALU_CYCLE_1": "salu",
    "SALU_CYCLE_2": "salu",
    "SALU_CYCLE_3": "salu",
}

SKIP_CODES: dict[int, str] = {
    0x0: "SAME",     # Both DEP codes apply to the next instruction
    0x1: "NEXT",     # Dep0 to next, Dep1 to next + 1 (no skip)
    0x2: "SKIP_1",   # Skip 1 instruction between Dep0 and Dep1
    0x3: "SKIP_2",   # Skip 2 instructions
    0x4: "SKIP_3",   # Skip 3 instructions
    0x5: "SKIP_4",   # Skip 4 instructions
    0x6: "RESERVED_6",
    0x7: "RESERVED_7",
}

_FINAL_ASSEMBLY_HEADER = "Representation: Assembly (Final Assembly)"
_SECTION_RE = re.compile(r"^Representation:\s*(.+?)\s*$", re.M)
_MNEMONIC_RE = re.compile(r"^\s*(?:[0-9a-fA-F]{4,}:\s*)?((?:s_|v_|buffer_|image_|global_|scratch_|flat_|tbuffer_|ds_|exp\b)[a-z0-9_]*)\b")
_HEX_COMMENT_RE = re.compile(r";\s*([0-9a-fA-F]{8})\b")
_BB_RE = re.compile(r"^(BB\d+):")

_CLASSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("vopd",        re.compile(r"^v_dual_")),
    ("s_delay_alu", re.compile(r"^s_delay_alu\b")),
    ("s_waitcnt",   re.compile(r"^s_wait")),
    ("s_nop",       re.compile(r"^s_nop\b")),
    ("branch",      re.compile(r"^s_(branch|cbranch|setpc|swappc|call)")),
    ("export",      re.compile(r"^exp\b|^s_sendmsg")),
    ("vmem",        re.compile(r"^(buffer_|image_|global_|scratch_|flat_|tbuffer_)")),
    ("smem",        re.compile(r"^s_(load|store|buffer_load|buffer_store|clause)")),
    ("lds",         re.compile(r"^ds_")),
    ("valu",        re.compile(r"^v_")),
    ("salu",        re.compile(r"^s_")),
)


@dataclass
class DecodedDelay:
    line_number: int
    raw_line: str
    bb: str
    raw_hex: int
    simm16: int
    instid0_raw: int
    instid0_name: str
    instskip_raw: int
    instskip_name: str
    instid1_raw: int
    instid1_name: str
    reserved_raw: int
    is_dual: bool
    is_combined_skip: bool  # True if instskip > 0 (merged across instructions)
    is_dual_same: bool       # True if instid1 != 0 and instskip == 0
    is_single: bool          # True if instid1 == 0 and instskip == 0
    has_unknown: bool
    disasm_match: bool       # Whether decoded fields match textual mnemonic tokens


@dataclass
class ShaderAnalysis:
    file_path: str
    pipeline_hash: str
    stage: str
    total_instructions: int
    class_counts: dict[str, int]
    delay_count: int
    delay_conditions_count: int  # Counting each packed condition (1 or 2 per hint)
    delays: list[DecodedDelay]
    dep0_counts: Counter[str] = field(default_factory=Counter)
    dep1_counts: Counter[str] = field(default_factory=Counter)
    total_dep_counts: Counter[str] = field(default_factory=Counter)
    skip_counts: Counter[str] = field(default_factory=Counter)
    structure_counts: Counter[str] = field(default_factory=Counter)
    unknown_count: int = 0

    @property
    def total_alu(self) -> int:
        return (
            self.class_counts.get("valu", 0)
            + self.class_counts.get("vopd", 0)
            + self.class_counts.get("salu", 0)
        )

    @property
    def pure_valu(self) -> int:
        return self.class_counts.get("valu", 0) + self.class_counts.get("vopd", 0)

    @property
    def delay_density_total(self) -> float:
        return self.delay_count / self.total_instructions if self.total_instructions else 0.0

    @property
    def delay_density_alu(self) -> float:
        return self.delay_count / self.total_alu if self.total_alu else 0.0

    @property
    def delay_density_valu(self) -> float:
        return self.delay_count / self.pure_valu if self.pure_valu else 0.0

    @property
    def combination_rate(self) -> float:
        """Fraction of s_delay_alu that combine two conditions."""
        return self.structure_counts.get("combined_skip", 0) / self.delay_count if self.delay_count else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file_path,
            "pipeline_hash": self.pipeline_hash,
            "stage": self.stage,
            "total_instructions": self.total_instructions,
            "total_alu": self.total_alu,
            "pure_valu": self.pure_valu,
            "s_delay_alu_count": self.delay_count,
            "delay_conditions_total": self.delay_conditions_count,
            "s_waitcnt_count": self.class_counts.get("s_waitcnt", 0),
            "s_nop_count": self.class_counts.get("s_nop", 0),
            "delay_density_total": round(self.delay_density_total, 6),
            "delay_density_alu": round(self.delay_density_alu, 6),
            "delay_density_valu": round(self.delay_density_valu, 6),
            "combination_rate": round(self.combination_rate, 6),
            "structure": dict(self.structure_counts),
            "skips": dict(self.skip_counts),
            "dep_kinds": dict(self.total_dep_counts),
            "unknowns": self.unknown_count,
        }


def decode_simm16(imm: int) -> tuple[int, str, int, str, int, str, int, bool]:
    """Decode raw 16-bit immediate from S_DELAY_ALU."""
    id0_raw = imm & 0xf
    skip_raw = (imm >> 4) & 0x7
    id1_raw = (imm >> 7) & 0xf
    res_raw = (imm >> 11) & 0x1f

    id0_name = DEP_CODES.get(id0_raw, f"UNKNOWN_DEP_{id0_raw}")
    skip_name = SKIP_CODES.get(skip_raw, f"UNKNOWN_SKIP_{skip_raw}")
    id1_name = DEP_CODES.get(id1_raw, f"UNKNOWN_DEP_{id1_raw}")

    has_unknown = (
        id0_raw not in DEP_CODES
        or skip_raw not in SKIP_CODES
        or id1_raw not in DEP_CODES
        or res_raw != 0
        or skip_raw in (0x6, 0x7)
        or id0_raw == 0x8  # Reserved/FMA_ACCUM
        or id1_raw == 0x8
    )
    return id0_raw, id0_name, skip_raw, skip_name, id1_raw, id1_name, res_raw, has_unknown


def decode_delay_line(line: str, line_no: int = 0, bb: str = "") -> DecodedDelay:
    """Decode a single s_delay_alu assembly line."""
    m_hex = _HEX_COMMENT_RE.search(line)
    if not m_hex:
        raise ValueError("Delay decoding requires the encoded instruction word")
    raw_hex = int(m_hex.group(1), 16)
    if raw_hex >> 16 != 0xbf87:
        raise ValueError("Instruction word is not a GFX11 S_DELAY_ALU encoding")
    # SOPP encoding: 31:23 = 0xbf8, 22:16 = opcode 0x7 (S_DELAY_ALU) -> high word 0xbf87
    simm16 = raw_hex & 0xffff

    id0_raw, id0_name, skip_raw, skip_name, id1_raw, id1_name, res_raw, has_unknown = decode_simm16(simm16)

    is_dual = (id1_raw != 0)
    is_dual_same = (id1_raw != 0 and skip_raw == 0)
    is_combined_skip = (id1_raw != 0 and skip_raw > 0)
    is_single = (id1_raw == 0 and skip_raw == 0)

    # Cross check with textual tokens
    disasm_match = True
    clean_text = line.split(";")[0].strip()
    m_id0 = re.search(r"instid0\(([^)]+)\)", clean_text)
    m_skip = re.search(r"instskip\(([^)]+)\)", clean_text)
    m_id1 = re.search(r"instid1\(([^)]+)\)", clean_text)

    if m_id0:
        expected_token = m_id0.group(1)
        if expected_token != id0_name and not (expected_token == "INSTID_NO_DEP" and id0_name == "NO_DEP"):
            # Allow prefix variation like INSTID_VALU_DEP_1 vs VALU_DEP_1
            if not id0_name.endswith(expected_token) and not expected_token.endswith(id0_name):
                disasm_match = False
    if m_skip:
        expected_token = m_skip.group(1)
        if expected_token != skip_name and not expected_token.endswith(skip_name):
            disasm_match = False
    elif is_combined_skip:
        disasm_match = False

    if m_id1:
        expected_token = m_id1.group(1)
        if expected_token != id1_name and not (expected_token == "INSTID_NO_DEP" and id1_name == "NO_DEP"):
            if not id1_name.endswith(expected_token) and not expected_token.endswith(id1_name):
                disasm_match = False
    elif is_dual:
        disasm_match = False

    return DecodedDelay(
        line_number=line_no,
        raw_line=line.strip(),
        bb=bb,
        raw_hex=raw_hex,
        simm16=simm16,
        instid0_raw=id0_raw,
        instid0_name=id0_name,
        instskip_raw=skip_raw,
        instskip_name=skip_name,
        instid1_raw=id1_raw,
        instid1_name=id1_name,
        reserved_raw=res_raw,
        is_dual=is_dual,
        is_combined_skip=is_combined_skip,
        is_dual_same=is_dual_same,
        is_single=is_single,
        has_unknown=has_unknown,
        disasm_match=disasm_match,
    )


def extract_final_assembly(text: str) -> str:
    """Return only the Final Assembly section from disasm text, or raw text if not structured."""
    marks = [(m.start(), m.group(1)) for m in _SECTION_RE.finditer(text)]
    for i, (pos, name) in enumerate(marks):
        if "final assembly" in name.lower():
            if sum("final assembly" in label.lower() for _, label in marks) != 1:
                raise ValueError("Expected exactly one Final Assembly section")
            end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
            return text[pos:end]
    raise ValueError("Expected one structured Final Assembly section; archive bundles need separate accounting")


def classify_mnemonic(mnemonic: str) -> str | None:
    for name, pattern in _CLASSES:
        if pattern.match(mnemonic):
            return name
    return None


def analyze_assembly(
    text: str,
    pipeline_hash: str = "",
    stage: str = "",
    file_path: str = "<memory>",
) -> ShaderAnalysis:
    """Parse Final Assembly and perform complete delay hint and instruction accounting."""
    body = extract_final_assembly(text)
    class_counts: Counter[str] = Counter()
    delays: list[DecodedDelay] = []
    dep0_counts: Counter[str] = Counter()
    dep1_counts: Counter[str] = Counter()
    total_dep_counts: Counter[str] = Counter()
    skip_counts: Counter[str] = Counter()
    structure_counts: Counter[str] = Counter()
    unknown_count = 0

    total_instructions = 0
    current_bb = "entry"

    for line_no, raw_line in enumerate(body.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("Representation:"):
            continue

        m_bb = _BB_RE.match(line)
        if m_bb:
            current_bb = m_bb.group(1)

        code_part = line.split(";")[0].strip()
        if not code_part:
            continue

        m_mnem = _MNEMONIC_RE.match(code_part)
        if not m_mnem:
            continue
        mnemonic = m_mnem.group(1)
        cls = classify_mnemonic(mnemonic)
        if cls is None:
            continue

        total_instructions += 1
        class_counts[cls] += 1

        if cls == "s_delay_alu":
            decoded = decode_delay_line(raw_line, line_no=line_no, bb=current_bb)
            delays.append(decoded)
            dep0_counts[decoded.instid0_name] += 1
            total_dep_counts[decoded.instid0_name] += 1
            skip_counts[decoded.instskip_name] += 1

            if decoded.is_dual:
                dep1_counts[decoded.instid1_name] += 1
                total_dep_counts[decoded.instid1_name] += 1

            if decoded.is_single:
                structure_counts["single"] += 1
            elif decoded.is_dual_same:
                structure_counts["dual_same"] += 1
            elif decoded.is_combined_skip:
                structure_counts["combined_skip"] += 1

            if decoded.has_unknown:
                unknown_count += 1
                structure_counts["unknown_reserved"] += 1

    delay_conditions_count = sum(2 if d.is_dual else 1 for d in delays)

    return ShaderAnalysis(
        file_path=file_path,
        pipeline_hash=pipeline_hash,
        stage=stage,
        total_instructions=total_instructions,
        class_counts=dict(class_counts),
        delay_count=len(delays),
        delay_conditions_count=delay_conditions_count,
        delays=delays,
        dep0_counts=dep0_counts,
        dep1_counts=dep1_counts,
        total_dep_counts=total_dep_counts,
        skip_counts=skip_counts,
        structure_counts=structure_counts,
        unknown_count=unknown_count,
    )
