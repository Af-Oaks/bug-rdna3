# Kickoff — test documented RDNA3 behavior and its compiler realization

**Registered plan: 2026-09-08. Status: BK-000–003 recorded in the [increment log](../findings/rdna3-behavior/INCREMENTS.md). Since the 2026-10-06 rearrangement BK-004/005 are Track B in [currentResearch](../currentResearch.md): parked until `tcc gpu env --check` is READY, with the instruments qualified and waiting. Track A (the compiler study, [ARM1](../ARM1_CORPUS.md)) proceeds without them.** This is a bounded ARM2 extension of the current wave32/VOPD study, linked to ARM1 patterns. Planning does not claim a new GPU result or bypass the existing canary qualification.

## Objective and acceptance

**Objective:** determine whether documented RDNA3 behavior explains observations on gfx1101, isolate reproducible discrepancies, and incrementally map how RADV/ACO implements or adapts that behavior.

**Requirements:** one device, one FP32/VOPD family, one open increment; Expected/Observed comparison plus compiler evidence; legal code and qualified controls; one compact evolving [behavioral model](../findings/rdna3-behavior/MODEL.md). [Reporting](../../.rules/REPORTING.md) owns the reusable card; [methodology](../../.rules/METHODOLOGY.md) owns validity.

**Kickoff acceptance:** a claim with explicit preconditions and a possible counterexample; qualified instrument or recorded failed gate; one traced code-generation case; one interpretable observation if execution gates pass; a model update with evidence and one next decision. A documentation-only kickoff is complete now; scientific execution is complete only after these requirements are recorded. No speedup or AMD contradiction is required for success.

## First claim and the question it can answer

**BH-001 — legal wave32 VOPD behavior.** AMD describes a paired X/Y operation with source/destination restrictions and parallel execution. The cited section does not specify a universal kernel-time ratio. Start with the output semantics of two independent FP32 additions and the actual formation of a legal pair. [R01, AMD ISA §7.6](https://docs.amd.com/api/khub/documents/UkT_UPQL21KfKAMUBFnZTw/content); [bibliography](../BIBLIOGRAPHY.md).

| Layer | Expected / possible contradiction | Scope of the conclusion |
|---|---|---|
| AMD semantics | Both outputs match the documented FP32 operations on valid inputs; a repeatable wrong output under all verified preconditions is a candidate counterexample | Check legality, floating-point mode and the oracle before attributing a hardware/document discrepancy |
| AMD execution description | Parallel X/Y execution; an independent timing/trace model must specify a discriminating prediction before this claim is tested | B/C kernel timing alone cannot identify parallel versus serial internal execution |
| Our runtime hypothesis | Enabling the VOPD pass may reduce time for a case with independent useful work; use the declared ratio/interval to classify the effect | A null/regression restricts this hypothesis, not an undocumented AMD promise of 2× performance |
| Compiler realization | Actual B code contains the intended legal pairing and C removes it while preserving useful computation | Pair legality does not require a heuristic to find every possible pair; a missing pair is initially a compiler observation |

**A/B notation:** the knowledge card uses A = Expected, B = Observed. Experimental profiles remain `stock` (A), `stock-wave32` (B), and `stock-wave32-novopd` (C); spell out the profile names in artifacts. The first runtime contrast is B/C. Wave-policy B/A remains outside this kickoff.

## Five sequential increments

1. **BK-001 — freeze one falsifiable claim and source map.**
   Complete BH-001's preconditions, independent output oracle and rejected alternatives. Use FP32 additions with bounded exactly representable inputs/results for the first semantic test; avoid overflow, NaN, denormals and unspecified behavior. List every expected value and whether exact or tolerance comparison is justified. Record the manual/file hashes and pinned source/build identities. A proposed cycle/port model must state its extra assumptions and a different prediction from its alternative. If timing cannot distinguish them, mark that part unidentifiable and retain the semantics/compiler question. **Output:** a frozen claim card, oracle specification and predicted outcomes before new measurements.

2. **BK-002 — finish the existing canary qualification.**
   This is the current A2-02 prerequisite, not a second instrument project. Resolve C++ Vulkan error checks, supported timestamps, device identity, bounded execution, host readback visibility and wrong-output/zero-work controls. Qualify the existing clock/lease owner on the device; record effective `ACO_DEBUG`, shader/build hashes and actual wave size. Run genuinely independent A/A slots only after these checks. **Output:** five gate verdicts and qualification artifacts, or a recorded failed prerequisite. Do not advance to timing on a failure.

3. **BK-003 — inspect one matched compiled case.**
   Start with two independently initialized FP32 accumulation chains, both contributing to checked output. Compile matched `stock-wave32` and `stock-wave32-novopd` variants through the recorded path. Inspect actual opcode/operand legality and retain matched pass-input/final-ISA evidence; source-level independence is not enough. Record VOPD count, other instructions, allocated VGPRs, capacity, spills, hints and loop structure. Require real pairing in the enabled case and removal in the disabled case. If the compiler removes the work or the eligible pair does not form, record the failed effect control and investigate that case before timing. **Output:** one specimen linking documented constraints → relevant compiler checks → emitted code. Other downstream changes make B/C a pass-effect comparison, not an isolated port test.

4. **BK-004 — collect the first qualified Expected/Observed record.**
   Check both outputs first; correctness failures stop timing. After a separate pilot, freeze invocation geometry, work budget, warmup, repetitions and fault/drift stops. Start with 20 order-balanced B/C blocks; use a separate A/A calibration and retain every artifact. Report the median within-block time ratio and 95% whole-block bootstrap interval, with the predeclared practical margin [0.98, 1.02]; these are research decisions, not AMD guarantees. Give useful FP32 operations and executed instruction counts separately. If prerequisites fail, record the failure instead of a hardware verdict. **Output:** BH-001 updated as supported within scope, inconsistent under tested conditions, inconclusive or untested; distinguish semantic evidence from performance evidence.

5. **BK-005 — challenge the model and choose one continuation.**
   Before inspecting a held-out case, state what the current model predicts. Reproduce on a preselected distinct input/dependency case; a longer runtime budget alone is not held-out workload validation. If a discrepancy persists, choose one discriminator: dependency spacing, legal operand placement/reuse, or an identified compiler transformation. A 1/2/4/8-chain sweep is eligible only if it answers that discriminator at fixed useful work with verified resource-capacity effects. Otherwise close the tested claim and relate its pattern to one ARM1 cohort. **Output:** prediction versus observation, model revision and exactly one next route or a justified stop.

BK-001 is the next documentation/source increment; BK-002 incorporates the already queued qualification. Only one is open at a time. The [increment log](../findings/rdna3-behavior/INCREMENTS.md) records progress; [currentResearch](../currentResearch.md) remains the single active question.

## How to trace compiler adaptations

Follow the same specimen through RADV subgroup policy, ACO allocation/scheduling, final code and output/timing. Begin at pinned Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`; record the actual revision and dirty diff again at execution. Relevant owners are [ACO pass order](../../lib/mesa/src/amd/compiler/aco_interface.cpp), [pair legality/scheduling](../../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp) and [RADV shader policy](../../lib/mesa/src/amd/vulkan/radv_shader.c).

Classify an observed difference as a hardware-required restriction, driver policy, heuristic choice, correctness workaround, measured optimization or unresolved difference. A stricter heuristic can preserve correctness while leaving opportunities unused; that is not automatically an AMD violation. An implementation comment is evidence of stated intent, not of achieved benefit.

For an adaptation worth investigating, inspect the relevant function history (`git log -L` / blame), introducing commit and associated review. Record before/after behavior, rationale, affected gfx target and confounding changes. Prefer a selective ablation in the same revision to comparing unrelated Mesa releases. Attribution to Valve requires primary authorship/affiliation or project evidence; use “Mesa/RADV/ACO adaptation; attribution unresolved” until then. General RADV context: [official Mesa documentation](https://docs.mesa3d.org/drivers/radv.html).

Do not start a broad history-mining campaign. One observed discrepancy or measured gain justifies tracing one transformation. A code-generation change becomes an optimization result only after a controlled timing/correctness comparison; a candidate stays labeled a candidate.

## Existing tools and missing work

| Owner | Reuse and boundary |
|---|---|
| `analysis.stats`, experiment runner, `profile_env` / `run_recorded` | Recorded code-generation comparisons, string identities and artifact provenance; counters do not establish execution |
| `tcc bench canary`, `core/gpuclock.py` | Existing paired timing and clock/lease entry points; command presence is not GPU qualification |
| `shaderlab/harness/canary_runner.cpp` | Existing prototype to qualify; the first ADD specimen/oracle is planned and must not be claimed already implemented |
| ACO source and selected disassembly | Explain the actual transformation and test eligibility; existing pairing analyzer is not a validated global opportunity bound |
| MODEL plus INCREMENTS | Human-readable comparison cards and evidence history; no simulator, new database or report framework needed |

Confirm the interface with `rtk proxy ./build/venv/bin/tcc bench canary --help`. Once qualified, invoke this existing command with the frozen session, profiles and work budget. It currently exposes no arbitrary shader-selection option; integrate only the minimum specimen selection needed into its existing owner during execution work. Never replace a shader/binary beneath another run. Any device permission change requires the applicable approval; this plan grants none.

## Boundaries and thesis contribution

Keep the scope on one gfx1101 device and legal FP32/VOPD code. Defer exact cache topology/capacity, full ALU reverse engineering, additional architectures, broad corpus replay, whole-game attribution and allocator patches. A mismatch opens a narrow question; it does not authorize all of those routes.

ARM2 contributes a tested relationship between documented behavior, compiler choices and observed execution. ARM1 describes where the relevant code pattern occurs; its counts do not measure dynamic hotness. The evolving schematic is a summary of evidence, not a circuit reconstruction or a mandatory extra deliverable per run.

A successful result can be documented conformance, an experimentally bounded limitation, a compiler adaptation with measured benefit, or a reproducible candidate discrepancy. Finding AMD wrong is not required. Agreement does not prove universal correctness; a timing shortfall does not identify silicon failure.

**First action:** complete BK-001's output-oracle/precondition card, using BH-001 in the model. No new measurement or compiler modification was performed while writing this plan.
