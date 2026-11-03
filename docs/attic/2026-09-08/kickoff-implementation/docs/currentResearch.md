# Current research — expected and observed wave32/VOPD behavior

Updated 2026-09-08. **One active question:** how does legal wave32/VOPD behavior on gfx1101 compare with AMD's documented expectations, and which differences arise from RADV/ACO choices? The first case is FP32 pairing, output correctness and its scoped B/C timing effect.

A = default ACO policy; B = wave32 preference; C = B with VOPD scheduling disabled. B/C is the primary contrast. B/A is a later separate policy contrast, not an explanation of B/C.

## What is already useful

The [reviewed P1 static result](findings/current-research/FINDINGS.md) establishes VOPD removal and unchanged B/C VGPRs on 410 emitted executables. [P2](findings/delay-hints/FINDINGS.md) supplies conditional hint-generation facts and scoped descriptive counts. [P3](findings/llvm-coverage/FINDINGS.md) explains why the full LLVM population is not comparable. [The review](findings/review-2026-09-08/FINDINGS.md) contains corrections and tool decisions.

The historical canary timing does **not** answer the question: A/A compared an overwritten value with itself, clocks were automatic, and artifact/environment identity was incomplete. Python pairing/parser/provenance fixes now have CPU regression coverage; the Vulkan instrument is still unqualified.

## Kickoff and next increment

The [behavior kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md) provides five sequential increments. **BK-001 is queued:** freeze BH-001's documented claim, legal input/output expectations and possible counterexample. BK-002 then resumes the existing A2-02 canary qualification below. No execution increment is open.

Each relevant finding updates the [behavioral model](findings/rdna3-behavior/MODEL.md), with a dated [increment record](findings/rdna3-behavior/INCREMENTS.md). Its A = Expected / B = Observed columns are separate from experimental profile labels. Compare documentation, compiler implementation and actual behavior; do not turn an unexplained timing ratio into an AMD contradiction or presumed Valve optimization.

## Timing prerequisite: canary qualification

**Queued; no GPU increment opened by this review.** Premise: a timing result requires a functioning control → establish one valid A/A calibration and final-ISA effect control, because the previous apparent regression cannot be separated from instrument failures.

1. Close the C++ error, timestamp, readback, device-selection and bounded-execution gaps; add deliberate oracle-failure controls using the existing `tcc bench canary` and provenance owners.
2. Freeze matching shader/source/binary hashes and actual A/B/C final ISA; use the same fixed useful work and a documented numerical oracle tolerance.
3. Hold the shared GPU lease across the entire run, verify controlled clocks and restore `auto`; record all driver controls, including `ACO_DEBUG`.
4. Collect distinct A/A slots under the [methodology](../.rules/METHODOLOGY.md); retain every repetition and test the declared equivalence margin. A failed control is a completed written finding.

**Stop there.** Do not collect another B/C result until qualification passes. Do not expand titles, patch register allocation, start hint timing, add cache mechanisms or reopen LLVM benchmarking to avoid this gate.

## Minimum reading and scope

Use [ARM1](ARM1_CORPUS.md) for emitted production-code evidence, [ARM2](ARM2_COMPILER.md) for controlled causality, and [metrics](../.rules/METRICS.md) for units. Technical source references are R01/R04 in [bibliography](BIBLIOGRAPHY.md); newly checked API/control references are in the review. [Premise](PREMISE.md) preserves the proposal's motivation and limits.

Success for BK-001 is a frozen, testable claim card; BK-002 requires a qualified instrument or a precise recorded failed gate. Later increments compare observations and challenge one model prediction on a held-out case. The runtime direction, physical cause and historical attribution of any compiler adaptation remain unresolved.
