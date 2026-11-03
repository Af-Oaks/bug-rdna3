# TCC outline — the advisor's structure, mapped to what the repository has

Started 2026-11-02. The advisor asked for this structure (in Portuguese, as the TCC is written):
1. Introdução; 2. Contextualização (an example that shows the problem; the transformation
that shows the solution); 3. Desenvolvimento/Metodologia (how the problem will be solved;
prerequisites; the transformation); 4. Resultados Esperados (what is expected — faster, more
precise…; limitations); 5. Cronograma (TCC2 plan with intermediate steps); 6. Trabalhos
Relacionados; 7. Conclusão.

**Phase: TCC part 1 — gathering.** Everything below is gathered material, tools and pilot
results, **not** confident conclusions. Each mini-summary carries a status:
`gathered` (sources or data collected), `tool built` (code exists, CPU-tested), `pilot`
(ran on the GPU, exploratory), `qualified` (passed its gates), `open` (missing).
Nothing here is a thesis claim until promoted through `.rules/REPORTING.md` and the
`claim-audit` skill. The standing job that keeps this file current is
[TCC1_GATHERING_JOB](plans/TCC1_GATHERING_JOB.md).

## 1. Introdução

- **Motivation** (`gathered`): RDNA3 doubled FP32 vector issue (dual issue/VOPD, wave32), yet
  measured RX 7900 XTX / RX 6950 XT gains were ~1.29–1.34× on average against AMD's "up to
  1.7×" selected titles. [PREMISE](PREMISE.md), [uplift summary](findings/uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md).
- **Question** (`gathered`): how do wave-size policy, VOPD formation and resource usage
  condition the effect of compiler scheduling interventions on gfx1101 (RX 7800 XT)?
  [PREMISE](PREMISE.md#research-question-and-contribution).
- **Corrections owed** to the old proposal v5 (`gathered`): launch-vs-review numbers, novelty
  claim, fixed occupancy cliffs, silicon-cause inference. [PREMISE](PREMISE.md#corrections-for-the-next-proposal-revision).

## 2. Contextualização

- **Example of the problem** (`gathered`, candidates):
  - Under RADV's default policy, Sol Cesto compiles all 410 executables as wave64, where VOPD
    cannot be encoded: the dual-issue feature is not emitted at all for that title.
    [ARM1](ARM1_CORPUS.md).
  - Best vs worst uplift titles: high-uplift code (Cyberpunk 2077) is ALU-dense compute with
    few scalar loads and waits; low-uplift code (Elden Ring, Shadow of the Tomb Raider,
    Guardians of the Galaxy) is scalar/descriptor-heavy and register-pressured. A case
    contrast, not a law (ρ −0.18 out of sample). [uplift summary](findings/uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md).
- **Transformation to demonstrate** (`tool built` / `pilot`): compiler profiles that change
  one decision each — wave32 preference (A→B), VOPD scheduling off (B→C), scheduler
  ablations, forced waits; source-level remedies in the microbenchmarks (scalar hoisting,
  LICM, loop rotation, independent chains). [ARM1 profiles](ARM1_CORPUS.md#profiles),
  [ARM2](ARM2_COMPILER.md).
- **Gap** (`open`): one small, self-contained example (shader + emitted ISA before/after +
  measured time) suitable for a figure. Candidate: an MB-013b/MB-039 pair once its quiet
  battery qualifies.

## 3. Desenvolvimento / Metodologia

- **Two arms** (`tool built`): ARM1 static corpus (22 titles, ~40,000 shaders replayed through
  RADV/ACO, ISA parsed) and ARM2 controlled compute microbenchmarks. [ARM1](ARM1_CORPUS.md),
  [ARM2](ARM2_COMPILER.md), [method](../.rules/METHODOLOGY.md), [metrics](../.rules/METRICS.md).
- **Measurement instrument** (`tool built`, `pilot`): the mechanisms runner with exact output
  oracles; quiet runs with the desktop detached, clocks held at `max` (top DPM level) and
  verified from in-window gpu_metrics samples, 10 valid runs per unit with a palindromic A/A.
  [GPU_CLOCKS](../.rules/GPU_CLOCKS.md), [quiet-run plan](plans/GPU_QUIET_RUN_AND_CLOCKS.md).
- **Microbenchmark battery** (`tool built`; timing `pilot`): 59 eligible (ladder, case) units
  over ALU latency/throughput, VOPD, scalar/vector balance, registers/occupancy, hazards,
  control flow, memory, descriptors, LDS, instruction delivery. [suite goal](plans/RDNA3_MICROBENCH_SUITE_GOAL.md),
  [inventory](findings/rdna3-behavior/MICROBENCH_SUITE_INVENTORY.md).
- **Prerequisites** (`gathered`): pinned Mesa `6e3d8057`, RX 7800 XT (gfx1101), Linux kernel
  and firmware recorded per run, Fossilize corpus snapshots with hashes, clock reference
  measured per kernel/driver.
- **Gap** (`open`): the corpus→microbenchmark link written as a method (which corpus feature
  selects which microbenchmark, and how a measured effect is mapped back).

## 4. Resultados Esperados

- **Expected kinds of result** (`gathered`): per mechanism, a measured time ratio with an
  interval under each intervention (including nulls and regressions), explained by emitted
  code and resources; a static census of how often each mechanism appears in real titles.
- **Limitations** (`gathered`): one device (gfx1101), no RDNA2 bench; static counts are not
  frame time; reviews ran Windows drivers; best/worst labels disagree across outlets
  (ρ 0.52); microbenchmarks are isolated mechanisms, not game workloads; `max` vs `both6`
  clock comparisons are unpaired. [PREMISE](PREMISE.md#scope-boundary), [uplift caution](findings/uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md#how-far-to-trust-this).
- **Gap** (`open`): which results are expected to be "more efficient" vs "more precise"
  (method contribution: a reproducible, clock-verified microbenchmark protocol).

## 5. Cronograma (TCC2)

Draft (`open`; to be agreed with the advisor). Intermediate steps for next semester:
1. Finish the `max` battery and its analysis (10 valid runs per unit; A/A floors).
2. `both6` battery (OverDrive) and the clock-sensitivity comparison.
3. Corpus-derived microbenchmarks from best/worst/middle titles, battery runs.
4. Compiler interventions on the cases with a measured effect; held-out reproduction.
5. Map measured effects back to the corpus census (prevalence × effect, labelled static).
6. Writing: results, limitations, related work, conclusion; review rounds with the advisor.

## 6. Trabalhos Relacionados

- (`gathered`) Scheduling vs register pressure on AMD (Shobaki et al., gfx906); register-bank
  assignment (PresCount, Intel's allocator); divergence (Sampaio et al.); GPU
  microbenchmarking methodology (e.g. van Stigt et al. 2022 on isolation); NVIDIA
  control-code work as analogy only. [BIBLIOGRAPHY](BIBLIOGRAPHY.md).
- **Gap** (`open`): a positioning table (problem, platform, method, what they measured,
  how this work differs) and a bounded literature search log.

## 7. Conclusão

- (`open`) Written last. It may only restate qualified results and the limitations above.

## Change log (newest first)

- 2026-11-02: created from PREMISE, ARM1/ARM2, uplift summary, suite goal and GPU_CLOCKS.
