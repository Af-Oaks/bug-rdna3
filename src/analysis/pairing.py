"""Why did each VOPD-eligible pair fail to pair?

`isa.py` counts mnemonics; this counts **lost opportunities**, and says which
rule lost them. It is the instrument Arm 2's central claim needs, and it needs
no compiler modification: everything below is a static analysis of the Final
Assembly this repo already produces.

The claim it exists to test
---------------------------
ACO runs `schedule_vopd` post-register-allocation, and
`aco_register_allocation.cpp` contains zero occurrences of `vopd`. VOPD legality
on RDNA3 is decided almost entirely by *which physical VGPRs the operands landed
in* -- the 4-bank source rules and the even/odd destination rule -- so every
pair lost to a bank conflict is lost by accident of allocation rather than by a
decision. That is a structural argument. Turning it into a magnitude means
counting the accidents, which is what this module does.

The legality model, read from Mesa at 6e3d8057357
--------------------------------------------------
Reimplemented from `aco_scheduler_ilp.cpp` (`get_vopd_info`, `is_vopd_compatible`,
`are_src_banks_compatible`) and cross-checked against RDNA3 ISA section 7.6:

* eligible opcodes are VOP1/VOP2 only, from a fixed table; three of them
  (`v_add_u32`, `v_lshlrev_b32`, `v_and_b32`) are **OPY-only**, which is why two
  integer adds can never pair;
* an instruction using both an SGPR and a literal is not eligible at all
  (`aco_scheduler_ilp.cpp:211-212`) -- this alone explains long runs of
  unpaired `v_fmamk_f32` in real shaders, and it is not a bank problem;
* destinations must have opposite parity;
* if both carry a literal, the literals must be identical;
* source operands contend for **(port, bank) pairs**, not banks:
  `src_banks |= 1 << (port * 4 + (reg & bank_mask[port]))` with
  `bank_mask = {0x3, 0x3, 0x1}` -- src0 and src1 see 4 banks, src2 sees parity
  only. Compatibility is `(a.src_banks & b.src_banks) == 0`.
  (Chips and Cheese's RDNA3 microbenchmarking describes the hardware as four
  single-ported banks fronted by a per-bank register cache whose three read
  ports are tied to operand positions -- which is exactly the resource this bit
  layout models.)
* on a conflict ACO retries once with a commutative operation's operands
  swapped, and only that. There is no re-allocation and no copy insertion, so
  that single retry bounds how much of the accident the compiler can recover.

What this measures, and what it does not
-----------------------------------------
It examines **adjacent independent pairs** in the emitted code. That is
deliberately conservative: proving ACO *could* have paired two instructions
further apart would require re-deriving its 16-node scheduling window and its
dependence graph, and a wrong answer there would inflate the headline. Adjacent
pairs are the subset where "these two could have been one instruction" is
checkable from the text alone.

So a `bank_conflict` count here is a **lower bound** on lost pairs, and the
module says so in its own output. It is not an estimate of achievable speedup:
a pair that fails to form costs an issue slot, and whether that slot was on the
critical path is a question only Metric 3 can answer.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core import util
from core.errors import TccError

from . import isa as isa_mod

# --- the opcode table, transcribed from aco_scheduler_ilp.cpp:139-176 -------
# value: (can_be_opx, is_commutative_by_opcode)
VOPD_OPCODES: dict[str, tuple[bool, bool]] = {
    "v_fmac_f32": (True, True),
    "v_fmaak_f32": (True, True),
    "v_fmamk_f32": (True, False),
    "v_mul_f32": (True, True),
    "v_add_f32": (True, True),
    "v_sub_f32": (True, True),
    "v_subrev_f32": (True, True),
    "v_mul_legacy_f32": (True, True),
    "v_mov_b32": (True, True),
    "v_bfrev_b32": (True, True),      # only when its source is a constant
    "v_cndmask_b32": (True, False),
    "v_max_f32": (True, True),
    "v_min_f32": (True, True),
    "v_dot2c_f32_f16": (True, True),
    # OPY-only: integer work exists on slot Y alone, so two integer adds can
    # never be paired together.
    "v_add_u32": (False, True),
    "v_lshlrev_b32": (False, False),
    "v_and_b32": (False, True),
}
BANK_MASK = (0x3, 0x3, 0x1)

_COMMENT_RE = re.compile(r";.*$")
_MODIFIER_RE = re.compile(r"^[a-z_]+:")
_VGPR_RE = re.compile(r"^v(\d+)$")
_VGPR_RANGE_RE = re.compile(r"^v\[(\d+):(\d+)\]$")
_SGPR_RE = re.compile(r"^s(\d+)$|^s\[(\d+):\d+\]$")
_LITERAL_RE = re.compile(r"^(0x[0-9a-fA-F]+|-?\d+\.?\d*(?:e-?\d+)?)$")
# Inline constants are free: they are encoded in the operand field and cost no
# literal slot. RDNA3 ISA table of inline constants, abbreviated to what shows
# up in disassembly.
_INLINE_CONSTANTS = {
    "0", "1", "-1", "2", "-2", "4", "-4", "0.5", "-0.5", "1.0", "-1.0",
    "2.0", "-2.0", "4.0", "-4.0", "0.15915494", "null",
}


class PairingError(TccError):
    pass


@dataclass
class Operand:
    text: str
    kind: str          # vgpr | sgpr | literal | inline | other
    reg: int | None = None


@dataclass
class Insn:
    index: int
    mnemonic: str
    operands: list[Operand]
    raw: str

    @property
    def dst(self) -> Operand | None:
        return self.operands[0] if self.operands else None

    @property
    def srcs(self) -> list[Operand]:
        return self.operands[1:]


@dataclass
class VopdInfo:
    """The eligibility verdict for ONE instruction."""
    eligible: bool
    reason: str = ""
    can_be_opx: bool = False
    is_commutative: bool = False
    dst_odd: int = 0
    src_banks: int = 0
    port_vgprs: tuple[int, int] = (0, 0)
    has_literal: bool = False
    literal: str = ""


@dataclass
class PairVerdict:
    index_a: int
    index_b: int
    mnemonic_a: str
    mnemonic_b: str
    outcome: str        # paired | would_pair | would_pair_with_swap | <failure reason>


@dataclass
class ShaderPairing:
    path: str = ""
    pipeline_hash: str = ""
    stage: str = ""
    total_instructions: int = 0
    already_vopd: int = 0
    eligible_instructions: int = 0
    adjacent_candidates: int = 0
    outcomes: dict[str, int] = field(default_factory=dict)
    ineligible_reasons: dict[str, int] = field(default_factory=dict)
    examples: list[dict] = field(default_factory=list)

    @property
    def lost_to_banks(self) -> int:
        return self.outcomes.get("bank_conflict", 0)


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------


def _classify_operand(tok: str) -> Operand:
    t = tok.strip()
    if m := _VGPR_RE.match(t):
        return Operand(t, "vgpr", int(m.group(1)))
    if m := _VGPR_RANGE_RE.match(t):
        return Operand(t, "vgpr", int(m.group(1)))
    if _SGPR_RE.match(t) or t in ("exec_lo", "exec_hi", "exec", "vcc_lo", "vcc_hi", "vcc", "m0"):
        return Operand(t, "sgpr")
    if t in _INLINE_CONSTANTS:
        return Operand(t, "inline")
    if _LITERAL_RE.match(t):
        # A float that happens to be an inline constant was caught above; what
        # is left needs a 32-bit literal slot, and the literal slot is shared
        # across a VOPD pair.
        return Operand(t, "literal")
    return Operand(t, "other")


def parse_instruction(line: str, index: int) -> Insn | None:
    body = _COMMENT_RE.sub("", line).strip()
    if not body or body.endswith(":"):
        return None
    parts = body.split(None, 1)
    mnemonic = parts[0]
    operands: list[Operand] = []
    if len(parts) > 1:
        for tok in parts[1].split(","):
            tok = tok.strip()
            if not tok:
                continue
            # Trailing modifiers (`wait_vdst:15`, `dmask:0xf`) are attached to
            # the last operand rather than comma-separated; strip them.
            head = tok.split()[0] if " " in tok else tok
            if _MODIFIER_RE.match(head):
                continue
            operands.append(_classify_operand(head))
    return Insn(index=index, mnemonic=mnemonic, operands=operands, raw=body)


def parse_assembly(text: str) -> list[Insn]:
    """Instructions of the Final Assembly section, in emission order."""
    asm = isa_mod.final_assembly(text)
    out: list[Insn] = []
    for line in asm.splitlines():
        insn = parse_instruction(line, len(out))
        if insn is not None:
            out.append(insn)
    return out


# ---------------------------------------------------------------------------
# the legality model
# ---------------------------------------------------------------------------


def vopd_info(insn: Insn) -> VopdInfo:
    """Port of `get_vopd_info`. Returns why an instruction is not eligible."""
    base = insn.mnemonic.replace("_e32", "").replace("_e64", "")
    if base not in VOPD_OPCODES:
        return VopdInfo(False, "opcode_not_dual_issuable")
    if base != insn.mnemonic and insn.mnemonic.endswith("_e64"):
        # VOP3-encoded forms carry modifiers VOPD cannot express; ACO only
        # considers Format::VOP1 / VOP2.
        return VopdInfo(False, "vop3_encoding")
    can_be_opx, commutative = VOPD_OPCODES[base]

    dst = insn.dst
    if dst is None or dst.kind != "vgpr" or dst.reg is None:
        return VopdInfo(False, "no_vgpr_destination")

    srcs = insn.srcs
    if base == "v_cndmask_b32" and srcs and srcs[0].kind == "sgpr":
        return VopdInfo(False, "cndmask_sgpr_src0")

    has_sgpr = False
    has_literal = False
    literal = ""
    src_banks = 0
    port_vgprs = [0, 0]
    for i, op in enumerate(srcs):
        # fmamk's second source is the literal and occupies the SRC2 port.
        port = 2 if (base == "v_fmamk_f32" and i == 1) else i
        if port > 2:
            return VopdInfo(False, "too_many_sources")
        if op.kind == "vgpr" and op.reg is not None:
            src_banks |= 1 << (port * 4 + (op.reg & BANK_MASK[port]))
            if port < 2:
                port_vgprs[port] = op.reg
        if op.kind == "literal":
            has_literal, literal = True, op.text
        if op.kind == "sgpr":
            has_sgpr = True

    # aco_scheduler_ilp.cpp:211-212. This is a large, under-appreciated
    # exclusion: it takes out every instruction that multiplies an SGPR
    # uniform by a literal constant, which is extremely common in shader code.
    if has_sgpr and has_literal:
        return VopdInfo(False, "sgpr_and_literal")

    if commutative and not (srcs and srcs[0].kind == "vgpr"):
        commutative = False

    return VopdInfo(
        eligible=True, can_be_opx=can_be_opx, is_commutative=commutative,
        dst_odd=dst.reg & 1, src_banks=src_banks,
        port_vgprs=(port_vgprs[0], port_vgprs[1]),
        has_literal=has_literal, literal=literal,
    )


def _swap_banks(info: VopdInfo) -> int:
    """src0 <-> src1 port swap, as `are_src_banks_compatible(..., swap=true)`."""
    src0 = info.src_banks & 0xF
    src1 = info.src_banks & 0xF0
    src2 = info.src_banks & 0x300
    return (src0 << 4) | (src1 >> 4) | src2


def pair_outcome(a: VopdInfo, b: VopdInfo) -> str:
    """Port of `is_vopd_compatible`. Returns "would_pair",
    "would_pair_with_swap", or the name of the rule that rejected it."""
    if not a.can_be_opx and not b.can_be_opx:
        return "both_opy_only"
    if a.dst_odd == b.dst_odd:
        return "dst_parity"
    if a.has_literal and b.has_literal and a.literal != b.literal:
        return "literal_conflict"
    if (a.src_banks & b.src_banks) == 0:
        return "would_pair"
    if not a.is_commutative and not b.is_commutative:
        return "bank_conflict"
    if (_swap_banks(a) & b.src_banks) == 0 or (a.src_banks & _swap_banks(b)) == 0:
        return "would_pair_with_swap"
    return "bank_conflict"


def _independent(x: Insn, y: Insn) -> bool:
    """No RaW or WaW between adjacent instructions.

    WaR is deliberately NOT checked: `can_use_vopd` only rejects WaR on GFX12+,
    quoting the RDNA4 ISA -- RDNA3 hardware tolerates it. Modelling RDNA4's rule
    here would under-count pairs that gfx1101 can legally form.
    """
    xd = x.dst
    yd = y.dst
    if xd is None or yd is None:
        return False
    if xd.kind == "vgpr" and yd.kind == "vgpr" and xd.reg == yd.reg:
        return False  # WaW
    for op in y.srcs:
        if op.kind == "vgpr" and xd.kind == "vgpr" and op.reg == xd.reg:
            return False  # RaW
    return True


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------


def analyse_text(text: str, path: str = "", pipeline_hash: str = "",
                 stage: str = "", max_examples: int = 5) -> ShaderPairing:
    insns = parse_assembly(text)
    result = ShaderPairing(path=path, pipeline_hash=pipeline_hash, stage=stage,
                           total_instructions=len(insns))
    outcomes: Counter = Counter()
    ineligible: Counter = Counter()

    infos: list[VopdInfo] = []
    for insn in insns:
        if insn.mnemonic.startswith("v_dual_"):
            result.already_vopd += 1
            infos.append(VopdInfo(False, "already_paired"))
            continue
        info = vopd_info(insn)
        infos.append(info)
        if info.eligible:
            result.eligible_instructions += 1
        elif info.reason != "opcode_not_dual_issuable":
            ineligible[info.reason] += 1

    for i in range(len(insns) - 1):
        a, b = infos[i], infos[i + 1]
        if not (a.eligible and b.eligible):
            continue
        if not _independent(insns[i], insns[i + 1]):
            outcomes["dependent"] += 1
            result.adjacent_candidates += 1
            continue
        result.adjacent_candidates += 1
        outcome = pair_outcome(a, b)
        outcomes[outcome] += 1
        if outcome == "bank_conflict" and len(result.examples) < max_examples:
            result.examples.append({
                "index": insns[i].index,
                "a": insns[i].raw,
                "b": insns[i + 1].raw,
                "a_src_banks": f"0b{a.src_banks:010b}",
                "b_src_banks": f"0b{b.src_banks:010b}",
                "overlap": f"0b{a.src_banks & b.src_banks:010b}",
            })

    result.outcomes = dict(outcomes)
    result.ineligible_reasons = dict(ineligible)
    return result


def analyse_file(path: Path) -> ShaderPairing:
    name = Path(path).name
    parts = name.split(".")
    pipeline_hash = parts[2] if len(parts) >= 4 else ""
    stage = parts[-1] if len(parts) >= 2 else ""
    return analyse_text(Path(path).read_text(encoding="utf-8", errors="replace"),
                        path=str(path), pipeline_hash=pipeline_hash, stage=stage)


def analyse_dir(isa_dir: Path) -> list[ShaderPairing]:
    out: list[ShaderPairing] = []
    for f in sorted(Path(isa_dir).iterdir()):
        if not f.is_file():
            continue
        try:
            out.append(analyse_file(f))
        except isa_mod.IsaError:
            continue  # not a --target isa dump
    if not out:
        raise PairingError(f"no parsable ISA dumps in {isa_dir}")
    return out


def summarize(rows: list[ShaderPairing]) -> dict:
    outcomes: Counter = Counter()
    ineligible: Counter = Counter()
    for r in rows:
        outcomes.update(r.outcomes)
        ineligible.update(r.ineligible_reasons)
    candidates = sum(outcomes.values())
    formed = sum(r.already_vopd for r in rows)
    return {
        "shaders": len(rows),
        "instructions": sum(r.total_instructions for r in rows),
        "vopd_instructions_formed": formed,
        "eligible_instructions": sum(r.eligible_instructions for r in rows),
        "adjacent_candidate_pairs": candidates,
        "outcomes": dict(outcomes.most_common()),
        "ineligible_reasons": dict(ineligible.most_common()),
        "lost_to_bank_conflict": outcomes.get("bank_conflict", 0),
        "lost_to_bank_conflict_pct_of_candidates":
            round(outcomes.get("bank_conflict", 0) / candidates * 100, 2) if candidates else 0.0,
        "caveats": [
            "Adjacent pairs only. ACO's post-RA scheduler reorders within a "
            "16-node window, so pairs it could have formed at a distance are "
            "NOT counted here: every 'lost' figure is a LOWER BOUND.",
            "A lost pair costs an issue slot. Whether that slot was on the "
            "critical path is a Metric 3 question, not a static one.",
            "'would_pair' means the legality model says the pair is legal and "
            "ACO did not form it. Confirm against the driver's VOPD counter "
            "before treating any such count as a compiler failure.",
            "VOPD is wave32-only. Analysing a wave64 disassembly yields zero "
            "formed pairs by construction and says nothing about the compiler.",
        ],
    }


def write_report(out_path: Path, rows: list[ShaderPairing]) -> Path:
    payload = {"summary": summarize(rows), "shaders": [asdict(r) for r in rows]}
    util.write_json(out_path, payload)
    return out_path


def render(rows: list[ShaderPairing]) -> str:
    s = summarize(rows)
    lines = [
        f"shaders {s['shaders']}   instructions {s['instructions']:,}   "
        f"VOPD formed {s['vopd_instructions_formed']:,}",
        f"VOPD-eligible instructions {s['eligible_instructions']:,}   "
        f"adjacent candidate pairs {s['adjacent_candidate_pairs']:,}",
        "",
        "why each adjacent independent candidate pair did or did not form:",
    ]
    total = s["adjacent_candidate_pairs"] or 1
    for name, n in s["outcomes"].items():
        lines.append(f"  {name:<26} {n:>8,}  {n / total * 100:5.1f}%")
    if s["ineligible_reasons"]:
        lines += ["", "instructions excluded before pairing was even considered:"]
        for name, n in s["ineligible_reasons"].items():
            lines.append(f"  {name:<26} {n:>8,}")
    lines += ["", "caveats that travel with these numbers:"]
    lines += [f"  - {c}" for c in s["caveats"]]
    return "\n".join(lines)
