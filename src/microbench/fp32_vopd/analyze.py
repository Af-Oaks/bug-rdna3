"""Emitted-code checks and block statistics for fp32_vopd, owned by this directory.

Two jobs, both deliberately local copies rather than shared helpers:

1. `inspect_isa` reads the final assembly the runner retained and answers what
   the compiler actually emitted -- which dual-issue pairs exist, on which
   physical registers, with what destination parity and source banks, plus
   register pressure, spills, waits and delays. A profile flag *requests* a
   change; only emitted code establishes one, so the B/C effect gate reads this
   and not the profile name.

2. `paired_block_stats` turns per-block time ratios into a median and a
   whole-block bootstrap interval, per the repository timing methodology.
   Resampling whole blocks (not individual repetitions) is the point: samples
   inside one block share a clock state and are not independent.

What the register/bank reporting is NOT: evidence about an undocumented physical
structure. `bank = register % 4` is AMD ISA section 7.6's documented four-bank
operand model, and a pair either satisfies the documented legality rules or it
is invalid. A legal pair's cost is a separate question this module cannot answer
from text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from core.errors import TccError

# ACO prints a dual-issue instruction as two halves joined by "::".
DUAL_SEPARATOR = "::"
OPERAND_BANKS = 4
# Instruction classes worth counting separately: the scheduler's job is visible
# in the delay/wait instructions as much as in the arithmetic.
COUNTED_PREFIXES = ("v_dual_", "v_add_f32", "v_mov_b32", "s_delay_alu", "s_waitcnt",
                    "s_load_", "global_load_", "global_store_", "buffer_load_",
                    "buffer_store_", "scratch_load_", "scratch_store_")
SPILL_KEYS = ("spill", "scratch")
_REGISTER = re.compile(r"\bv(\d+)\b")
_OPCODE = re.compile(r"^\s*([a-z][a-z0-9_]*)")


class Fp32VopdAnalysisError(TccError):
    """Unparseable emitted code or invalid block statistics."""


@dataclass
class DualHalf:
    opcode: str
    destination: int
    sources: list[int]

    @property
    def destination_parity(self) -> str:
        return "odd" if self.destination % 2 else "even"

    @property
    def source_banks(self) -> list[int]:
        return [reg % OPERAND_BANKS for reg in self.sources]


@dataclass
class DualPair:
    text: str
    halves: list[DualHalf]

    @property
    def signature(self) -> str:
        """A stable, comparable description: `v5=v5+v7 :: v4=v4+v6` style."""
        return " :: ".join(
            f"v{h.destination}=" + "+".join(f"v{s}" for s in h.sources) for h in self.halves)

    @property
    def parity_opposite(self) -> bool:
        """Destination parity must differ; AMD section 7.6 requires it of a legal pair."""
        return len({h.destination % 2 for h in self.halves}) == 2

    @property
    def same_position_banks_differ(self) -> list[bool]:
        """Per source position, whether the two halves read different operand banks."""
        width = min(len(h.sources) for h in self.halves)
        return [len({h.source_banks[i] for h in self.halves}) == 2 for i in range(width)]


@dataclass
class IsaReport:
    dual_pairs: list[DualPair] = field(default_factory=list)
    instruction_counts: dict[str, int] = field(default_factory=dict)
    total_lines: int = 0

    @property
    def dual_count(self) -> int:
        return len(self.dual_pairs)

    @property
    def signatures(self) -> list[str]:
        return [pair.signature for pair in self.dual_pairs]


def _parse_half(text: str) -> DualHalf:
    opcode = _OPCODE.match(text)
    if not opcode:
        raise Fp32VopdAnalysisError(f"cannot read an opcode from {text.strip()!r}")
    registers = [int(m) for m in _REGISTER.findall(text)]
    if not registers:
        raise Fp32VopdAnalysisError(f"dual-issue half names no vector register: {text.strip()!r}")
    return DualHalf(opcode=opcode.group(1), destination=registers[0], sources=registers[1:])


def inspect_isa(assembly: str) -> IsaReport:
    """Parse retained final assembly. Only real instruction lines are counted."""
    if not assembly.strip():
        raise Fp32VopdAnalysisError("empty assembly text; the representation was not retained")
    report = IsaReport()
    for raw in assembly.splitlines():
        line = raw.split(";", 1)[0].split("//", 1)[0].strip()
        if not line or line.endswith(":") or not _OPCODE.match(line):
            continue
        report.total_lines += 1
        if DUAL_SEPARATOR in line:
            halves = [_parse_half(part) for part in line.split(DUAL_SEPARATOR)]
            if len(halves) != 2:
                raise Fp32VopdAnalysisError(f"dual-issue line is not a pair: {line!r}")
            report.dual_pairs.append(DualPair(text=line, halves=halves))
        for prefix in COUNTED_PREFIXES:
            if line.startswith(prefix):
                report.instruction_counts[prefix] = report.instruction_counts.get(prefix, 0) + 1
    return report


def final_assembly(record: dict, read_text) -> str:
    """The last text representation the runner retained is the final assembly.

    RADV reports its representations in pipeline order (NIR, then ACO IR, then
    the assembly), so the intended target is the final text one. Reading an
    earlier stage would describe code that later passes still rewrite, which is
    exactly the mistake the findings warn about.
    """
    texts = [r for r in record.get("representations", []) if r.get("is_text")]
    if not texts:
        raise Fp32VopdAnalysisError("no text representation was retained for this pipeline")
    return read_text(texts[-1]["file"])


def resource_summary(statistics: dict) -> dict:
    """Register pressure, code size and spills, by their reported names.

    Names are not normalized away: RADV owns them, and a renamed statistic must
    surface as a missing key rather than silently read as zero.
    """
    if not isinstance(statistics, dict) or not statistics:
        raise Fp32VopdAnalysisError("pipeline reported no executable statistics")
    spills = {k: v for k, v in statistics.items()
              if any(word in k.lower() for word in SPILL_KEYS)}
    return {"statistics": dict(statistics), "spills": spills,
            "spilled": any(bool(v) for v in spills.values())}


def vopd_statistic(statistics: dict) -> int | None:
    """RADV's own VOPD count, when it reports one. None means it did not."""
    for key, value in statistics.items():
        if key.lower() == "vopd":
            return int(value)
    return None


def compare_arms(b_report: IsaReport, c_report: IsaReport,
                 b_statistics: dict, c_statistics: dict) -> dict:
    """The B/C emitted-code gate: pairs present in B and removed in C.

    Both directions matter. B with no pair means the intervention had nothing to
    act on and any timing null would be vacuous. C with pairs still present
    means `ACO_DEBUG=nosched-vopd` did not take effect on this shader.
    """
    b_stat, c_stat = vopd_statistic(b_statistics), vopd_statistic(c_statistics)
    return {
        "b_dual_pairs": b_report.dual_count,
        "c_dual_pairs": c_report.dual_count,
        "b_signatures": b_report.signatures,
        "c_signatures": c_report.signatures,
        "b_vopd_statistic": b_stat,
        "c_vopd_statistic": c_stat,
        "b_parity_legal": all(p.parity_opposite for p in b_report.dual_pairs),
        "b_instruction_counts": dict(b_report.instruction_counts),
        "c_instruction_counts": dict(c_report.instruction_counts),
        "b_resources": resource_summary(b_statistics),
        "c_resources": resource_summary(c_statistics),
        "pair_formed_in_b": b_report.dual_count > 0,
        "pair_removed_in_c": c_report.dual_count == 0,
        "statistic_agrees": (b_stat is None and c_stat is None)
                            or (b_stat == b_report.dual_count and c_stat == c_report.dual_count),
        "effect_passed": b_report.dual_count > 0 and c_report.dual_count == 0
                         and all(p.parity_opposite for p in b_report.dual_pairs),
    }


def bootstrap_ci(ratios, n_resamples: int = 2000, alpha: float = 0.05,
                 seed: int = 42) -> tuple[float, float, float]:
    """Median and (1-alpha) percentile interval, resampling whole blocks."""
    data = np.asarray(ratios, dtype=float)
    if data.ndim != 1 or not data.size or not np.all(np.isfinite(data)) or np.any(data <= 0):
        raise Fp32VopdAnalysisError("bootstrap needs a nonempty vector of finite positive ratios")
    if n_resamples < 1 or not 0 < alpha < 1:
        raise Fp32VopdAnalysisError("bootstrap needs positive resamples and alpha in (0,1)")
    rng = np.random.default_rng(seed)
    medians = np.array([np.median(rng.choice(data, size=data.size, replace=True))
                        for _ in range(n_resamples)])
    return (float(np.median(data)),
            float(np.percentile(medians, 100 * alpha / 2)),
            float(np.percentile(medians, 100 * (1 - alpha / 2))))


def paired_block_stats(ratios, margin: tuple[float, float], n_resamples: int = 2000,
                       alpha: float = 0.05, seed: int = 42) -> dict:
    """Median ratio, bootstrap interval and the frozen decision against `margin`.

    The verdict vocabulary is fixed before data: an interval entirely inside the
    margin is equivalence, entirely below is a practical improvement, entirely
    above is a regression, anything straddling is inconclusive. A narrow
    interval cannot repair a failed correctness or device gate elsewhere.
    """
    low_margin, high_margin = margin
    if not 0 < low_margin < high_margin:
        raise Fp32VopdAnalysisError(f"invalid practical margin {margin}")
    median, low, high = bootstrap_ci(ratios, n_resamples=n_resamples, alpha=alpha, seed=seed)
    if low_margin <= low <= high <= high_margin:
        verdict = "equivalent"
    elif high < low_margin:
        verdict = "practical_improvement"
    elif low > high_margin:
        verdict = "practical_regression"
    else:
        verdict = "inconclusive"
    return {"blocks": int(np.asarray(ratios, dtype=float).size), "median_ratio": median,
            "ci_95_lower": low, "ci_95_upper": high, "margin": [low_margin, high_margin],
            "verdict": verdict, "bootstrap": {"resamples": n_resamples, "alpha": alpha,
                                              "seed": seed, "unit": "whole block"},
            "ratios": [float(r) for r in np.asarray(ratios, dtype=float)]}


def calibration_passed(stats: dict, margin: tuple[float, float], min_blocks: int) -> bool:
    """An A/A calibration qualifies only as equivalence over enough blocks."""
    low, high = margin
    return (stats.get("verdict") == "equivalent" and stats.get("blocks", 0) >= min_blocks
            and low <= stats["ci_95_lower"] <= stats["ci_95_upper"] <= high)
