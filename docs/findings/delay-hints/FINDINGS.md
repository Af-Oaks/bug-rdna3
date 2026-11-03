# P2 — reviewed S_DELAY_ALU characterization

Reviewed 2026-09-08. **Retain the compiler-source explanation and scoped encoding counts; reject the 65-independent-shader denominator and measured optimization claims.** [Independent review](../review-2026-09-08/FINDINGS.md) · [reproduced evidence](../review-2026-09-08/evidence.json).

## Source result

Pinned Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` is **26.1.0-devel**, not 25.1. ACO builds optional ALU delay hints after earlier scheduling/wait handling, then combines compatible hints. A hint can represent two dependency conditions, with selection priority trans → VALU → SALU in the inspected construction path. It is not a fixed measurement of stalled cycles.

The ordinary eligible SALU path's modeled latency/issue treatment explains why a SALU one-cycle code can occur; do not generalize that latency to every scalar opcode or later architecture. `VALUTransUseHazard` applies under its explicit `gfx_level < GFX11_5` branch and inserts a dependency wait for its narrow trans/VALU-distance condition. This supports conditional suppression in the pinned path, not a universal architectural claim derived from zero sample occurrences. See [source audit](source_audit.md).

The AMD manual's cover date is August 15, 2023. Conflicting reserved-code labels remain a documentation discrepancy; this review does not claim a vendor erratum has been resolved.

## Correct observation units

| Cohort | Records | Encoded instruction lines | S_DELAY_ALU | Encoded program endings |
|---|---:|---:|---:|---:|
| Live Sol Cesto final programs | 4 | 748 | 60 | 4 |
| Live Remnant II final program | 1 | 3,335 | 142 | 1 |
| Archive top VOPD | 20 | 56,764 | 7,705 | 20 |
| Archive baseline | 20 | 19,168 | 1,407 | 30 |
| Archive top delay count | 20 | 1,206,283 | 93,509 | 730 |
| Total inspected material | 65 | 1,286,298 | 102,823 | 785 |

Five live files each contain one final executable. The 60 archive records are mixed compiler dumps, often containing multiple encoded programs; their 780 program endings are not a verified count of unique independent shaders. Top-count selection also prevents a random-population interpretation. Keep the two populations separate. The old decoder missed instruction families, understating instruction totals while the hint total reproduced.

Live hint density is 60/748 for Sol Cesto and 142/3,335 for Remnant II, with individual-file values in the evidence JSON. Archive aggregate density describes inspected text only. Dependency-distance fields are not accumulated latency. The final combined-skip fraction describes emitted packing; it does not measure hints eliminated or instruction-cache savings. Absence of a code in this material is not a proof of universal impossibility.

## Tool decision

The research decoder now requires one final-assembly section and a valid `S_DELAY_ALU` encoding, and includes previously omitted opcode families. Its tests cover encoding rejection, instruction coverage and mixed-input rejection. The analyzer accepts the five explicit live files, retains identity and SHA-256, and requires a fresh output directory. It no longer assigns an archive record's BLAKE3 source identifier to a pipeline hash.

`sample_metrics.csv` remains the original historical output: its instruction denominators are superseded and it lacks the claimed file-hash column. Do not cite it as corrected evidence. `isa_patch.diff` was not integrated: fields were left unpopulated and decoding was not wired to analysis output. Only the demonstrated shared instruction-count defect was repaired in `src/analysis/isa.py`.

**Conclusion:** useful for ARM1's dependency-hint description and ARM2's later control design. It does not establish measured stall cost, a timing benefit, cache savings or a ready-to-apply hint optimization. Hint timing stays gated behind a qualified runtime instrument.
