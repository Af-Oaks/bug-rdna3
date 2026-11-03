# Current research — expected and observed wave32/VOPD behavior

Updated 2026-09-08. **One active question:** how does legal wave32/VOPD behavior on gfx1101 compare with AMD's documented expectations, and which differences arise from RADV/ACO choices? The first case is FP32 pairing, output correctness and its scoped B/C timing effect.

A = default ACO policy; B = wave32 preference; C = B with VOPD scheduling disabled. B/C is the primary contrast. B/A is a later separate policy contrast, not an explanation of B/C.

## What is already useful

The [reviewed P1 static result](findings/current-research/FINDINGS.md) establishes VOPD removal and unchanged B/C VGPRs on 410 emitted executables. [P2](findings/delay-hints/FINDINGS.md) supplies conditional hint-generation facts and scoped descriptive counts. [P3](findings/llvm-coverage/FINDINGS.md) explains why the full LLVM population is not comparable. [The review](findings/review-2026-09-08/FINDINGS.md) contains corrections and tool decisions.

[BK-002](findings/rdna3-behavior/INCREMENTS.md#bk-002--instrument-qualification) qualifies the canary for exact output validation and for the B/C compiler-effect control on the BK-001 specimen: bit-exact outputs on 65×7 and 4096×100 under both profiles, three deliberate-failure controls rejected per profile, actual wave size 32, VOPD 1 → 0. [BK-003](findings/rdna3-behavior/INCREMENTS.md#bk-003--one-matched-compiled-case) traces the pair `v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6` from the documented bank/parity constraints through ACO's checks to the final ISA, with no other B/C code difference. Both are semantic and static results; they say nothing about time.

The historical canary timing does **not** answer the question: A/A compared an overwritten value with itself, clocks were automatic, and artifact/environment identity was incomplete. No new timing exists either: the clock pin was refused for this user, so gate 4 is recorded as unmet.

## Kickoff and next increment

The [behavior kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md) provides five sequential increments. BK-000 to BK-003 are recorded; **no increment is open.** BK-004 (first qualified Expected/Observed timing record) is the next route and requires gate 4 first. BK-005 keeps the reserved held-out input `count=127, n=13`.

Each relevant finding updates the [behavioral model](findings/rdna3-behavior/MODEL.md) (revision 1), with a dated increment record. Its A = Expected / B = Observed columns are separate from experimental profile labels. Compare documentation, compiler implementation and actual behavior; do not turn an unexplained timing ratio into an AMD contradiction or presumed Valve optimization.

## Timing prerequisite: gate 4 and calibration

Premise: a timing result requires a functioning control → establish controlled clocks and one valid A/A calibration before any B/C ratio.

1. **Gate 4 (blocked, user decision):** `tcc gpu clock status` reports `writable=False`. The one-time grant is printed by `tcc gpu clock setup --print` and is applied only with the user's approval; this repository grants nothing. Then `tcc gpu clock check --session <id>` records one pin/verify/restore.
2. **Pilot:** `tcc bench canary --mode time --arms stock-wave32,stock-wave32 --qualification <bk002-final_summary.json>` on a fresh session; check that durations exceed instrument resolution/overhead and that the loop-overhead-bounded B/C difference predicted in BK-003 is resolvable. Freeze the confirmatory work budget, geometry, warmup, repetitions and fault stops after the pilot.
3. **Calibration:** ≥20 order-balanced A/A blocks; the code requires the 95% whole-block bootstrap interval inside [0.98, 1.02] before accepting a B/C run.
4. **BK-004:** 20 balanced B/C blocks with the same configuration; report the median within-block ratio and interval; classify against the frozen margin. Correctness failures stop timing.

**Stop there.** Do not expand titles, patch register allocation, start hint timing, add cache mechanisms or reopen LLVM benchmarking to avoid this gate.

## Minimum reading and scope

Use [ARM1](ARM1_CORPUS.md) for emitted production-code evidence, [ARM2](ARM2_COMPILER.md) for controlled causality, and [metrics](../.rules/METRICS.md) for units. Technical source references are R01/R04 in [bibliography](BIBLIOGRAPHY.md); newly checked API/control references are in the review. [Premise](PREMISE.md) preserves the proposal's motivation and limits.

Success for BK-004 is a classified B/C ratio with a passing calibration, or a precisely recorded failed gate. The runtime direction, physical cause and historical attribution of any compiler adaptation remain unresolved.
