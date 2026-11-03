# Current research — qualify one wave32/VOPD comparison

Updated 2026-09-08. **One active question:** on gfx1101, does the VOPD scheduling pass change GPU time at fixed wave32 and identical useful computation?

A = default ACO policy; B = wave32 preference; C = B with VOPD scheduling disabled. B/C is the primary contrast. B/A is a later separate policy contrast, not an explanation of B/C.

## What is already useful

The [reviewed P1 static result](findings/current-research/FINDINGS.md) establishes VOPD removal and unchanged B/C VGPRs on 410 emitted executables. [P2](findings/delay-hints/FINDINGS.md) supplies conditional hint-generation facts and scoped descriptive counts. [P3](findings/llvm-coverage/FINDINGS.md) explains why the full LLVM population is not comparable. [The review](findings/review-2026-09-08/FINDINGS.md) contains corrections and tool decisions.

The historical canary timing does **not** answer the question: A/A compared an overwritten value with itself, clocks were automatic, and artifact/environment identity was incomplete. Python pairing/parser/provenance fixes now have CPU regression coverage; the Vulkan instrument is still unqualified.

## Next increment: canary qualification

**Queued; no GPU increment opened by this review.** Premise: a timing result requires a functioning control → establish one valid A/A calibration and final-ISA effect control, because the previous apparent regression cannot be separated from instrument failures.

1. Close the C++ error, timestamp, readback, device-selection and bounded-execution gaps; add deliberate oracle-failure controls and route the qualified command through `tcc` provenance.
2. Freeze matching shader/source/binary hashes and actual A/B/C final ISA; use the same fixed useful work and a documented numerical oracle tolerance.
3. Hold the shared GPU lease across the entire run, verify controlled clocks and restore `auto`; record all driver controls, including `ACO_DEBUG`.
4. Collect distinct A/A slots under the [methodology](../.rules/METHODOLOGY.md); retain every repetition and test the declared equivalence margin. A failed control is a completed written finding.

**Stop there.** Do not collect another B/C result until qualification passes. Do not expand titles, patch register allocation, start hint timing, add cache mechanisms or reopen LLVM benchmarking to avoid this gate.

## Minimum reading and scope

Use [ARM1](ARM1_CORPUS.md) for emitted production-code evidence, [ARM2](ARM2_COMPILER.md) for controlled causality, and [metrics](../.rules/METRICS.md) for units. Technical source references are R01/R04 in [bibliography](BIBLIOGRAPHY.md); newly checked API/control references are in the review. [Premise](PREMISE.md) preserves the proposal's motivation and limits.

Success for the next increment is a qualified instrument or a precise recorded failed gate. It is not a positive speedup. The runtime direction and physical cause remain unresolved.
