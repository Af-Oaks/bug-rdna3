# Premise — the thesis question and its limits

**Updated: 2026-09-07.** The cornerstone remains the retired [PRE_PROJETO_v5.pdf](faculdade/preprojeto/PRE_PROJETO_v5.pdf), read in full and kept as the motivation record rather than as citable evidence. Its `.tex` source is preserved byte for byte; the `.pdf` and `.log` there are a 2026-09-07 latexmk rebuild from that same source, so their hashes differ from the values first recorded in the [preservation manifest](attic/2026-09-07/preservation-manifest.json). `docs/faculdade/` is gitignored: the proposal history is local-only, preserved by those recorded hashes. Its motivation survives; several supporting assertions require correction. Start the work through [currentResearch](currentResearch.md).

## Motivation

Peak arithmetic capability does not determine game performance. RDNA3 exposes compiler-controlled instruction pairing and ALU dependency hints, making the open RADV/ACO stack a useful place to measure how generated code affects achieved performance. The thesis studies **conditions under which specific software interventions help or hurt on one gfx1101 device**.

AMD's November 3, 2022 announcement advertised **up to 1.7× in selected 4K titles**, not a guaranteed average gain. TechSpot's December 12 review reports different gains by title and resolution; its 16-game 4K comparison reports 35% over the RX 6950 XT. These are different experimental populations, not a controlled estimate of a compiler-caused shortfall. The review's exact AMD driver revision was not established in this audit, so its figures must not supply high/low-gain labels or a numerical dependent variable. [AMD announcement](https://www.amd.com/en/newsroom/press-releases/2022-11-3-amd-unveils-world-s-most-advanced-gaming-graphics-.html), [TechSpot's own measurements](https://www.techspot.com/review/2588-amd-radeon-7900-xtx/).

The launch comparison concerns Navi 31 products. This bench targets the **RX 7800 XT, Navi 32, gfx1101**. There is no RDNA2 device in the documented bench. Historical reviews explain the motivation; they do not establish the cause or magnitude of a deficit on this device. Multiplying IPC, clock, CU-count, and peak-FP32 factors is not an expected FPS model.

## What the sources establish

| Source-backed statement | What it licenses |
|---|---|
| RDNA2 §4.4 and RDNA3 §5.6 both describe hardware resolution of most dependencies | Reject the claim that RDNA3 removed all hardware dependency detection |
| RDNA3 §§5.7/16.5 describe `S_DELAY_ALU` as optional for correctness; hardware determines the required delay | Study a performance hint, not a fixed number of wasted cycles per opcode |
| RDNA3 §7.6 restricts VOPD encoding to wave32 with operand/register restrictions | Wave64 excludes this encoding; wave32 alone does not guarantee pair formation or higher throughput |
| The pinned RADV source chooses subgroup size before backend code generation | Distinguish driver policy from ACO's pairing heuristic and from application requirements |
| The pinned ACO source schedules VOPD after register allocation | Investigate phase-ordering tradeoffs; do not infer recoverable runtime headroom from pass order alone |

Sources: local [RDNA2 manual](../pdf_context/rdna2-shader-instruction-set-architecture.pdf), [RDNA3 manual](../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf), and Mesa **`6e3d8057357e9375952343c6ed7bc4ef0237f5c7`**, [RADV subgroup selection](../lib/mesa/src/amd/vulkan/radv_shader.c), [ACO pass order](../lib/mesa/src/amd/compiler/aco_interface.cpp). Manual cover dates are **30-November-2020** and **15-August-2023**, respectively; filenames and PDF regeneration dates are not revision dates.

## Research question and contribution

**How do wave-size policy, VOPD formation, and resource usage condition the execution-time effect of controlled scheduling interventions on gfx1101?**

[ARM1](ARM1_CORPUS.md) establishes prevalence and variation in captured production pipelines. [ARM2](ARM2_COMPILER.md) tests selected mechanisms with controlled compute workloads. Their contribution is a reproducible connection between compiler output and measured behavior, including nulls and regressions. A successful compiler patch is an optional extension, not a graduation requirement.

The strongest prior art is already about this tradeoff: Shobaki et al. study scheduling and register pressure on AMD gfx906; PresCount and Intel's allocator address register-bank assignment; Sampaio et al. study divergence; microbenchmarking studies explain how to isolate architectural behavior. NVIDIA control-code work is an analogy, not evidence of AMD's circuit area or identical internal design. [References and precise scopes](BIBLIOGRAPHY.md).

A bounded search on September 7 found relevant prior work and compiler implementations, but did not establish an exact peer-reviewed duplicate of this particular gfx1101/RADV/corpus-plus-controlled-timing experiment. **This is a positioning statement, not proof of being first.** Do not claim that AMD compiler scheduling or RDNA3 has never been studied.

## Corrections for the next proposal revision

| v5 passage | Replacement obligation |
|---|---|
| Introduction: launch-versus-review percentages | Identify selected-title versus suite results, exact conditions, and product mismatch; remove unsupported averages |
| Reference [9]: CuAssembler / arXiv:2311.14470 | The ID belongs to an unrelated physics paper. Cite the actual software repository if still needed |
| Huerta area comparison | Describe a NVIDIA mechanism/storage estimate relative to register-file size; do not claim measured AMD silicon savings or an exact 59× hardware-area ratio |
| “Every lost pair is an allocation accident” | Pass order identifies a candidate mechanism; allocation feasibility, dependencies, other optimizations, and runtime value remain unmeasured |
| Fixed 24-VGPR occupancy cliffs | Distinguish wave32/64, rounding, capacity versus achieved occupancy, and whether a resource actually binds |
| Definitive RDNA4/5 trajectory / FP8/BF8 / `s_wait_alu` | Remove from the central argument; version-specific future-ISA claims require their own primary-source check |
| §1.1 preliminary counts | Label the old Sol Cesto pilot as historical and input-specific; its static counts are not measured gains |
| §1.2 inaugural investigation | Replace the absolute novelty claim with the bounded contribution above |
| §4 no improvement implies silicon cause | Report no detected benefit for the tested interventions, workloads, and precision; other software/hardware causes remain open |

The archived v5 remains the motivation record, not an authority that overrides a corrected source. A future proposal must be a new numbered revision.

## Scope boundary

A static shader characteristic is not automatically a bottleneck. A compiler model is not measured time. A captured pipeline is not evidence that it contributed to a frame. A null result does not prove optimality or hardware fault. These boundaries make a narrower thesis defensible without requiring it to explain the entire RDNA3 launch narrative.
