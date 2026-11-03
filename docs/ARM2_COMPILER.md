# ARM2 — isolate the mechanism before changing the compiler

**Updated: 2026-09-08.** Goal: explain a selected ARM1 observation using controlled compute workloads and measured execution time. [Current task](currentResearch.md) · [Method](../.rules/METHODOLOGY.md) · [Backlog](corpusToResearch.md).

The [documented-behavior kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md) is the selected FP32/VOPD entry into this arm. Its [incremental model](findings/rdna3-behavior/MODEL.md) compares AMD expectations, observed behavior and pinned RADV/ACO transformations. It reuses the current canary qualification; reconstruct additional components only when a finding needs a discriminating test. Historical author/Valve attribution and measured optimization benefit require separate evidence.

Delegation: [current case/oracle/timing assignments](plans/CURRENT_STUDY.md), then
[one gated mechanism follow-up](plans/ARM2_MECHANISMS.md). Each writes findings
and a tool assessment before any skill/integration decision.

Parallel dispatch is defined by [the campaign](../.rules/COLLABORATION.md). Its A1-11
hint description and A1-14 coverage diagnosis can proceed alongside the current
study; causal hint timing and backend performance comparison remain gated.

## Start with VOPD benefit at fixed wave size

**Working hypothesis:** on a compute workload with independent eligible FP32 operations, enabling ACO's VOPD pass can change GPU time; that effect can differ from the total effect of preferring wave32. This is an expectation to test, not a predicted percentage.

Use the same A/B/C profiles as ARM1. Compare B/C first, holding actual wave size, inputs, useful work, invocation count, device and compiler revision fixed. Compare A/B separately. Inspect the emitted code because disabling a pass can also change subsequent scheduling and hints: the causal estimate is the **pass intervention**, not a pure hardware cost per VOPD instruction.

## What exists and what does not

| Component | State verified from implementation |
|---|---|
| Fossilize-based C++ timing executor | Exists; dispatches compute pipelines with synthesized resources |
| Profile-based M3 orchestration | Exists; `--compilers` accepts profile labels through `profile_env()` |
| Graphics-stage timing | Not implemented in this harness; vertex/fragment replay statistics are not executable M3 cases |
| Authored microbenchmark suite and output oracle | Not implemented as a complete experiment path |
| Pairing analyzer | Exists, but is a diagnostic heuristic with correctness/coverage limitations; not a proven opportunity bound |

Implementation: [shaderbench.py](../src/benchmark/shaderbench.py), [harness.cpp](../shaderlab/harness/harness.cpp), [pairing.py](../src/analysis/pairing.py). A native-Vulkan label does not guarantee safe or meaningful isolated execution. The documented D3D12 failures constrain the current synthetic-resource harness, not every conceivable isolation method.

## Five-step sequence

1. **Choose a valid compute case.** First inspect existing candidates selected in ARM1. Require known inputs and checkable outputs, VOPD-emitting wave32 code, enough useful work to resolve timing, and no undefined resource access. Otherwise build one authored FP32 canary with explicit buffers and a CPU reference. That missing path is the first permitted tool extension.
2. **Separate parallel and dependent arithmetic.** Use a small independent-accumulator case and a dependency-chain control, both with an observable output so optimization cannot erase the work. Verify final assembly rather than assuming source order or register placement survived compilation. Hold loop work and launch geometry comparable; record any extra register demand.
3. **Run the same A/B/C comparison.** Validate output for every profile, run A/A timing calibration, balance profile order, and report B/C and B/A time ratios with intervals. Include two predeclared work budgets to check dispatch-overhead dilution, without assuming GPU time is linear in problem size.
4. **Explain the outcome with code and resources.** Inspect pairing, VGPR allocation, physical-wave capacity, spills, dependencies and delay hints. A VOPD increase with no practical timing benefit completes a valid result. If a specific resource boundary is implicated, measure that boundary next rather than starting all resource sweeps.
5. **Choose one follow-up.** A validated bank-only missed-pair opportunity can justify an allocation experiment. An unexplained dependency-sensitive effect can justify `S_DELAY_ALU` ablation. A measured pressure transition can justify an occupancy sweep. Reproduce the selected effect on held-out cases before generalizing.

The minimum ARM2 contribution is a validated controlled timing contrast with an explanation of its scope. It does not require a new allocator, a comprehensive ISA latency atlas, or an ACO/LLVM winner.

## Current evidence boundary

The [September 8 review](findings/review-2026-09-08/FINDINGS.md) withdraws P1's validated timing/regression claim: A/A overwrote its control, clocks were uncontrolled, and shader/environment identity was incomplete. The Python helpers are repaired, and [BK-002](findings/rdna3-behavior/INCREMENTS.md#bk-002--instrument-qualification) qualified the Vulkan canary for exact outputs and the B/C compiler-effect control; timing stays unqualified until clock control (gate 4) is granted and an A/A calibration passes. The next step is that calibration, not a register-allocation patch or another timing contrast. P2 hint semantics inform a later control; P3 coverage diagnosis keeps LLVM ranking outside this increment.

## Source facts and their limits

All Mesa facts below refer to **`6e3d8057357e9375952343c6ed7bc4ef0237f5c7`**, local version `26.1.0-devel`.

| Fact | Consequence |
|---|---|
| `aco_interface.cpp`: pre-RA scheduling → RA → post-RA optimization/lowering → VOPD → ILP → waits/NOPs → delay hints → clauses → hint combination | Pair formation operates after physical allocation; later passes can mediate an ablation's final effect |
| `aco_scheduler_ilp.cpp`: 16-node scheduling structure; opcode, dependency, bank and destination-parity checks; operand-swap recovery | A bounded local algorithm exists. A source-level distance of 16 is not automatically its cutoff after all other passes |
| `aco_ir.cpp`: `nosched` disables pre-RA scheduling **and both** VOPD/ILP schedulers | `nosched` cannot isolate the VOPD window: it turns VOPD off. A true window experiment needs a more selective instrument |
| `aco_register_allocation.cpp`: affinity machinery exists; no explicit VOPD reference was found | A research lead, not proof that assigning different banks is globally feasible, cheap, or profitable |
| LLVM 18.1.3 `GCNCreateVOPD.cpp` and `AMDGPUTargetMachine.cpp` | LLVM also uses post-RA pairing and subsequent VOPD creation; “LLVM does it pre-RA” is not a supported contrast for this version |

Local [ACO source](../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp), [debug switches](../lib/mesa/src/amd/compiler/aco_ir.cpp), [register allocator](../lib/mesa/src/amd/compiler/aco_register_allocation.cpp); official versioned [LLVM VOPD pass](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/GCNCreateVOPD.cpp) and [target pipeline](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/AMDGPUTargetMachine.cpp). LLVM source was read from the official tagged files; verify the exact linked-library build before equating that tag with a runtime measurement.

## Pairing-analysis gate before any allocator patch

The current analyzer walks overlapping adjacent pairs and does not solve a globally feasible allocation/schedule. It omits implicit accumulator dependencies, approximates inline constants and special opcode handling, and its swap check can consider a swap on an operand marked noncommutative. Therefore its “lower bound” wording is not established.

Before using it as evidence, validate selected cases against ACO's own legality checks, preserve basic-block boundaries and implicit operands, account for opcode encoding, and select mutually compatible non-overlapping opportunities. Distinguish **bank-blocked candidate occurrences**, **legally formable pairs under a proposed assignment**, and **measured benefit**. They are three different quantities.

If this validation identifies an opportunity, compare Option A, a bounded affinity experiment, with Option B, a joint allocation/scheduling algorithm. Prefer A only if the allocator's existing affinity representation can express the needed constraints without violating liveness or increasing costly spills. PresCount and Intel's allocator provide prior art; neither establishes a drop-in solution for ACO's RDNA3 VOPD legality problem. [Bibliography](BIBLIOGRAPHY.md).

## Delay hints and occupancy remain thesis work

`S_DELAY_ALU` directly serves proposal objective (i). Keep its static density and dependency-class description in the characterization. A causal timing study requires an explicit, validated change to these optional hints while preserving correctness-critical waits, identical useful computation, and controlled wave concurrency. `force-waitdeps` is not assumed to disable `S_DELAY_ALU`; no such isolated toggle was verified here.

An occupancy sweep should cross actual rounded allocation/capacity transitions, inspect generated live ranges and spills, and vary one resource at a time. More declared variables do not guarantee more allocated registers; more capacity does not guarantee more achieved occupancy or faster execution. See [METRICS](../.rules/METRICS.md).

## Stop conditions

Defer LLVM benchmarking because the reviewed 300/410 missing-stage capability confound prevents a full-population comparison, and cross-backend counter semantics still require qualification. Defer cache and GEMM interventions until a validated timing/counter observation makes them necessary. Do not infer irrecoverable hardware limitations from a failed heuristic, a missing pair, or a null result.
