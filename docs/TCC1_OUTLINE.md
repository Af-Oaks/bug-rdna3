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
  measured time) suitable for a figure. Strongest candidate now: MB-049v at low
  occupancy (same shader, VOPD on/off: 1.14–1.59×, registers and occupancy equal).
  Other candidate: MB-013b (occupancy-only, b04) with
  MB-039u full vs low (b02/b03): the same FP32 chain is hidden at full occupancy
  (1.03–1.05×) and exposed at low (1.89–1.90×); clocked-twin qualification pending.

## 3. Desenvolvimento / Metodologia

> Join tooling (planned 2026-11-03): per-draw replay time, a static cost model built on the
> latency table, throughput/hiding ladders, replay counters and in-place amplification — see
> [JOIN_TOOLING_PLAN](plans/JOIN_TOOLING_PLAN.md). Each tool's paragraph here is filled when it
> is validated.

- **Per-draw GPU time in replays** (`tool built`, T1, 2026-11-04): a Vulkan layer
  (VK_LAYER_TCC_drawtime) timestamps every draw/dispatch of a GFXReconstruct replay and records
  each pipeline's driver hash, so frame time splits into per-pipeline cost and joins the RGP
  inventory and the corpus (AC6 scene: 100% of 5,463 actions joined; the two costliest pipelines
  are 16% of GPU time). Validated against the microbenchmark runner's own timestamps (≤ 0.01%), a
  graphics app of known cost (linear within ~1%) and RGP's draw counts; overhead +2.75% host frame
  time; limit: RADV flushes caches at the end of every timed command buffer.
  [layer](../src/layer/CONTEXT.md).
- **Throughput and latency-hiding microbenchmarks** (`tool built`, T3, 2026-11-04): MB-062
  measures how many independent instructions per cycle a wave issues (FP32 add: 1 per cycle in
  wave64, VOPD dual issue in wave32) and MB-063 how many resident waves hide a dependent latency
  (an L0 load: 91 cycles at one wave per SIMD, halving with each doubling of waves down to a
  12-cycle floor). Together with the latency table they are the inputs of the cost model.
  [mechanisms](../src/microbench/mechanisms/CONTEXT.md). Measured (`phase1_tput01`, 2026-11-05,
  `measured`): full-GPU rates per CU per clock — FP32 add 119 (wave64) / 107 (wave32), FP32 FMA
  61.5 / 31.3 (wave32 at half rate with two scalar operands; a discriminator is pending), integer
  add 61, integer multiply and reciprocal 16, FP64 add 2; counted cycles in the shader agree with
  time × clock within 1%. [Evidence](findings/rdna3-behavior/INCREMENTS.md#mb-062063-throughput-and-latency-hiding-with-twins-phase1_tput01-max-2026-11-05).
- **Clocked twins** (`partial`, 2026-11-05): every timed kernel has a variant that reads the
  shader cycle counter and the 100 MHz realtime clock around its measured loop, so a timing can
  be read in counted cycles. Qualified at one-workgroup geometry (MB-039; 43/60 MB-062 cells),
  not at full occupancy (firmware clock drop and realtime-message latency); cells fail when the
  firmware runs more than 2% above the reference clock.
- **Static cost model** (`tool built`, T2, 2026-11-04): reads any shader's ISA and computes, per loop,
  the dependent critical path and steady-state cycles from the measured latency tables, plus the
  latency the resident waves can hide (MB-063). Reproduces 200 of 203 latency-ladder rows within 5%,
  predicts MB-036u/037u within 10% out of sample, covers ≥ 99% of the worst titles' instructions,
  and showed that loops pay a ~38-cycle taken back-edge. Reports for Elden Ring, SOTTR and
  Cyberpunk 2077: median loop latency 3.2–3.7× its issue cost (≥ 3–4 waves needed to hide it).
  [analysis](../src/analysis/CONTEXT.md).
- **Hardware counters on replays** (`tool built`, T4, 2026-11-04): per command buffer or per draw,
  GPU-active cycles, VRAM traffic and L0/L1/L2 hit ratios from `VK_KHR_performance_query` (one
  one-pass counter group per replay, joined across deterministic replays), plus RGP's SPM series per
  submission; they confirm a diagnosis on the real frame (AC6: the costliest draws read 2–41 MB from
  VRAM with 29–90% L2 hits). Limit: the driver's shader-side counters (waves, VALU busy) read 0 on
  RDNA3, so occupancy and ALU load come from the cost model, not from counters.
- **Isolating one real shader** (`tool built`, T5, 2026-11-04): the layer re-issues every draw or
  dispatch of one pipeline K times in place, so a single shader's cost is measured on its real
  bound data inside the replayed frame and a compiler profile's effect on that shader alone can be
  read (AC6: the costliest pipeline scaled ×1.99 / ×3.97 at K = 2 / 4 while the rest of the frame
  stayed within run-to-run noise). Extracting the dispatch into a standalone benchmark is not
  possible on these captures: the D3D12 translation layer's descriptor heaps are not tracked by the
  capture tool's resource dump (recorded negative result).

- **Two arms** (`tool built`): ARM1 static corpus (22 titles, ~40,000 shaders replayed through
  RADV/ACO, ISA parsed) and ARM2 controlled compute microbenchmarks. [ARM1](ARM1_CORPUS.md),
  [ARM2](ARM2_COMPILER.md), [method](../.rules/METHODOLOGY.md), [metrics](../.rules/METRICS.md).
- **Measurement instrument** (`tool built`, `pilot`): the mechanisms runner with exact output
  oracles; quiet runs with the desktop detached, clocks held at `max` (top DPM level) and
  verified from in-window gpu_metrics samples, 10 valid runs per unit with a palindromic A/A.
  [GPU_CLOCKS](../.rules/GPU_CLOCKS.md), [quiet-run plan](plans/GPU_QUIET_RUN_AND_CLOCKS.md).
- **Battery validity** (`pilot`, `open`): b01–b18 produced exploratory readings for all 81 eligible units, 50/50
  or 20/20 valid runs each and retained-run integrity audits passing. b03 needed a
  third label (`qf01_b03_retry02`): the first lost console isolation and the second
  was refused while a desktop editor held the GPU; the client list was never
  relaxed. A per-value A/A correction reclassifies one b02 reading as within noise.
  The runner reports plan refusals as incomplete and runs a root-visible preflight
  before rehearsals. Four cells remain unresolved under the noise gates (MB-030, MB-027.low); their noise sources
  are diagnosed (one clock-not-held, two bistable workloads, one block shift), and a per-cell
  clock audit now complements the step-level clock gate. Four
  ladders were found to time something else than their question (MB-036, MB-037, MB-039
  loop-bound; MB-020 compiles identically) and got loop-amortized replacements or a null record. Each batch's
  static claims come from untimed audits whose code hashes match the timed plan.
  See [b04](findings/rdna3-behavior/INCREMENTS.md#qf01_b04--occupancy-divergence-and-lds-stride-ladders-max-2026-11-03).
- **Microbenchmark battery** (`tool built`; timing `pilot`): 59 eligible (ladder, case) units
  over ALU latency/throughput, VOPD, scalar/vector balance, registers/occupancy, hazards,
  control flow, memory, descriptors, LDS, instruction delivery. [suite goal](plans/RDNA3_MICROBENCH_SUITE_GOAL.md),
  [inventory](findings/rdna3-behavior/MICROBENCH_SUITE_INVENTORY.md).
- **Prerequisites** (`gathered`): pinned Mesa `6e3d8057`, RX 7800 XT (gfx1101), Linux kernel
  and firmware recorded per run, Fossilize corpus snapshots with hashes, clock reference
  measured per kernel/driver.
- **Gap** (`open`): the corpus→microbenchmark link written as a method (which corpus feature
  selects which microbenchmark, and how a measured effect is mapped back).
- **Middle-title calibration** (`gathered`, `open`): Control's sampled compute median
  is between the original extremes; Metro EE has only two sampled compute executables
  and is not a density midpoint. The existing load ladder is not yet calibrated to
  either title's instruction density. Repeat-aware recorded replays retain the
  Control/Cyberpunk/Elden Ring compute medians, but shader representation coverage
  and dynamic game relevance remain limitations. [Audit](findings/rdna3-behavior/INCREMENTS.md#mb-050--corpus-density-calibration-candidate-2026-11-03).
- **Density fixture** (`pilot`, `open`): MB-050 passed untimed outputs and
  its enforced per-value loop census. Unchanged-shader impulse controls observed
  each sampled load contribution. Its 64-add companion MB-051 brackets Cyberpunk's
  sampled median in wave64 and passes its own controls; b15 exploratory timing is
  frozen and pending. Static density is only an analogy to a game shader.
  [Record](findings/rdna3-behavior/INCREMENTS.md#mb-051--lower-scalar-density-candidate-and-b15-freeze-2026-11-03).

## 4. Resultados Esperados

- **Per-instruction latency table** (`pilot`, measured 2026-11-03): dependent-issue latency
  of the basic gfx1101 instructions under `max` (5 cycles for FP32/FP16/INT VALU, 8 for
  `v_mul_lo_u32`, 22/27 for transcendentals in wave32/wave64, 2 for SALU, ≈38/44/86 for
  scalar-cache, LDS and vector L0 loads). AMD publishes no such table; it agrees with the
  ISA guide's `S_DELAY_ALU` semantics. [LATENCY_TABLE](findings/rdna3-behavior/LATENCY_TABLE.md).
  Part 2 (MB-061, measured 2026-11-03, 960/960 runs): 96 more rows — FP64 38/64, SALU 2–4,
  DPP/permlane 6, `ds_bpermute` 36, rounding/maxmin/VCC pairs +1 in wave64, single conversions
  5/5 (corrects part 1's wave64 5.5), and the vector memory ladder L0 ≈83, GL1 ≈129, L2 ≈235,
  Infinity Cache ≈370–386 cycles to use; uncertain rows cross-checked by second constructions.
- **Expected kinds of result** (`gathered`): per mechanism, a measured time ratio with an
  interval under each intervention (including nulls and regressions), explained by emitted
  code and resources; a static census of how often each mechanism appears in real titles.
- **Exploratory examples** (`pilot`): scalar-load density costs wave32 more than wave64
  at full occupancy (MB-048; the MB-048b fixed-index control keeps the gap, so it is
  not index arithmetic); a spill-associated cliff (MB-049 LIVE 128: 15× full, 24–27×
  low); at low occupancy wave32 beats wave64 by 13–59% as accumulators grow, where
  only wave32 has VOPD pairs, and turning pairing off reproduces the whole gap
  (MB-049v); at corpus-calibrated scalar-load densities the wave-size penalty shrinks
  to ≤9% (MB-050/051, frozen b15); FP32 dependency latency
  matters only below a few resident waves (MB-013b, MB-039u); a lane-32 branch split
  costs wave64 the full divergence penalty and wave32 nothing (MB-014); an
  instruction-cache cliff (≈2.2×) appears past 32 KiB only at low occupancy (MB-018);
  wave64's lane-mask cost survives the removal of all its hazard waits (MB-023b),
  and the `maskvcc` compiler patch removes only one of three (MB-023c). Nulls are
  results too: three memory qualifiers compile to identical stores (MB-020). ACO's
  scheduler undoes a hand-filled TransUse gap (MB-024b); descriptor-heap footprint, not
  code, sets MB-025's cost (2.3–2.4× at 65,536, low occupancy; pipelining recovers
  ≤22%). Memory-pattern ladders show reproducible reversals (MB-030, MB-032 64 KiB, MB-033
  1 MiB); MB-052 shows that power-of-two lane spacing alone costs up to 2.2× at full
  occupancy (odd neighbour 0.45–0.83×), so aligned addresses explain the stride peaks. Changed work
  and resource demand limit causal attribution; clocked-twin qualification and
  replication remain open. [b07](findings/rdna3-behavior/INCREMENTS.md#qf01_b07--lane-mask-remedies-and-transuse-placement-max-2026-11-03),
  [b03](findings/rdna3-behavior/INCREMENTS.md#qf01_b03_retry02--b03-completed-max-2026-11-03),
  [b04](findings/rdna3-behavior/INCREMENTS.md#qf01_b04--occupancy-divergence-and-lds-stride-ladders-max-2026-11-03).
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
3. Corpus-derived microbenchmarks from best/worst/middle titles, battery runs (MB-062/063
   throughput and latency-hiding campaign run on 2026-11-05; the latency table re-read in counted cycles).
4. Compiler interventions on the cases with a measured effect; held-out reproduction; each one
   also measured on its real shader in the replayed frame by in-place amplification (T5).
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

- 2026-11-05: MB-062/063 measured and clocked twins (§3); §5 item 3 updated.
- 2026-11-04: T5 amplification validated, extraction recorded negative (§3); T4 replay counters validated (§3); T2 cost model validated (§3); T3 throughput/hiding ladders validated (§3, §5); T1 per-draw replay time validated (§3).
- 2026-11-03: join tooling plan (T1–T5) linked from §3.
- 2026-11-03: latency table part 2 (MB-061, qf01_lat05–13).
- 2026-11-03: per-instruction latency table (MB-060, qf01_lat01–04).
- 2026-11-03: noise sources of the unresolved cells; per-cell clock audit; MB-052 alignment result (b18).
- 2026-11-03: b13–b17 recorded; battery complete (79 units); MB-049v VOPD result; figure candidate.
- 2026-11-03: b08–b12 recorded (MB-036u/MB-037u added, memory-pattern reversals).
- 2026-11-03: b05–b07 recorded (instruction cache, lane-mask remedies, MB-020 null).
- 2026-11-03: b03 (retry02) and b04 recorded; exploratory examples and figure candidate updated.
- 2026-11-03: audited the middle-title density assumption and retained the sample limits.
- 2026-11-03: added b01–b03 battery status and exploratory b02 examples.
- 2026-11-02: created from PREMISE, ARM1/ARM2, uplift summary, suite goal and GPU_CLOCKS.
