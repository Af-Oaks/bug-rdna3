# Current research — wave-size policy and VOPD

**Updated: 2026-09-07. Status: research plan; no new GPU experiment run.**

Delegation: [current-study assignments](plans/CURRENT_STUDY.md), starting with C1
under I-001. The static record closes I-001; case validation and timing are later
increments in the same study. [Shared agent/report contract](AGENT_RESEARCH_PLANS.md).

## The one question

**On the RX 7800 XT, when does enabling wave32 VOPD improve execution time, and when do the other effects of changing wave size outweigh that benefit?**

Start with the smallest static comparison below. It establishes the controls; timing follows on workloads the compute harness can actually execute. This directly serves proposal v5 §1.1 objectives (ii)–(iv). Keep `S_DELAY_ALU` characterization as the next controlled mechanism, not a competing first project.

## Start here

```bash
./build/venv/bin/tcc experiment show E2.2
```

The definition now contains only these three profiles:

| Label | Profile | Purpose |
|---|---|---|
| A | `stock` | RADV default policy |
| B | `stock-wave32` | Prefer wave32; verify actual subgroup size per stage |
| C | `stock-wave32-novopd` | Same wave32 preference, VOPD scheduling disabled |

**B versus C** measures the effect of the VOPD pass at fixed wave size. **A versus B** measures the total policy intervention. Both comparisons are meaningful; they answer different questions. Neither static comparison measures GPU time.

The next measurement command, after reviewing the definition, is:

```bash
./build/venv/bin/tcc experiment run E2.2 --session-game solcesto
```

An uncommitted definition is labelled exploratory by the runner. Do not call the historical pilot or this revised definition confirmatory evidence. Freeze the definition before a confirmatory run. Do not disable failed instrument checks to obtain a result.

## What finishes this topic's first increment

1. **Validate the comparison.** Record the merged corpus hash, actual device/driver, profile effects, static A/A null, duplicate keys, and requested/replayed/joined counts. The old 300-stage pilot is a different input; matching its totals is not an acceptance criterion.
2. **Produce one table.** Per actual stage and wave size: VOPD presence, encoded-instruction fraction, VGPRs, physical-wave capacity, and paired model deltas. Report B/C and A/B separately, including regressions and unchanged stages.
3. **Select the timing case before timing.** Inspect the four compute stages in the recorded Sol Cesto snapshot; accept one only if its inputs, output, subgroup behavior, and emitted VOPD are validated. Mechabellum is a second candidate based on historical execution, not an automatic pass. If neither qualifies, the next implementation is one authored compute canary in ARM2.
4. **Measure and close.** Apply the timing/correctness protocol in [METHODOLOGY](METHODOLOGY.md). Record improvement, regression, practical equivalence, or an inconclusive interval. Then choose one next question using [ARM2](ARM2_COMPILER.md), rather than reopening all routes.

## Reading needed now

| Read | What to extract |
|---|---|
| [AMD RDNA3 ISA, §§5.7 and 7.6](../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf) | Delay-hint semantics and VOPD legality |
| [Pinned ACO implementation](../lib/mesa/src/amd/compiler/aco_interface.cpp) | VOPD occurs after register allocation |
| [RADV subgroup choice](../lib/mesa/src/amd/vulkan/radv_shader.c) | Why the preference does not override every shader |
| [Metrics](METRICS.md) | VOPD denominators and occupancy units |
| [Shobaki et al., CGO 2024](https://athena.ecs.csus.edu/~gordonvs/papers/cgo24-paper69b.pdf) | Scheduling versus register pressure; its AMD result is on gfx906, not RDNA3 |

Full reference metadata is in [BIBLIOGRAPHY](BIBLIOGRAPHY.md). The retired v5 [proposal](attic/preprojeto/PRE_PROJETO_v5.pdf) is kept as the motivation record, not as evidence — its `.tex` is unchanged, its PDF is a 2026-09-07 rebuild; [PREMISE](PREMISE.md) identifies corrections needed in a future revision.

**Deferred:** allocator patches, cache-policy changes, GEMM optimization, LLVM performance comparison, RDNA4/5 trajectory, corpus clustering, and graphics-harness expansion. Their reasons and reopening conditions live in [corpusToResearch](corpusToResearch.md).

**Confidence:** high in this ordering and the source corrections; no confidence claim about the sign of the unmeasured timing effect. The first unresolved fact is whether an existing compute candidate meets the timing prerequisites.
