# Corpus to research — retained questions with explicit priorities

**Updated: 2026-09-08.** This is the research backlog, not the shader database or a list of simultaneous commitments. Each route follows **premise A → objective B, because Y**. Only [currentResearch](currentResearch.md) names the active topic.

**States:** REVIEWED = recorded finding, within its stated limits; NOW = active prerequisite; NEXT = after that increment; GATED = evidence prerequisite; CONTEXT = relevant background outside the experimental core. “Source” establishes a fact; “hypothesis” remains unmeasured. Reference IDs resolve in [BIBLIOGRAPHY](BIBLIOGRAPHY.md). Historic A1/E2 labels are retained where useful; they do not promise every old experiment.

**Campaign reviewed, 2026-09-08:** [P1/P2/P3 conclusions](findings/review-2026-09-08/FINDINGS.md) supersede their initial reports. A1-01–05 have a scoped raw static result; A1-11 has a corrected descriptive result; A1-14 has a coverage diagnosis. They do not authorize further parallel work. **Only A2-02 is NOW:** BK-001–003 of the [behavior kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md) are recorded (claim frozen, canary qualified for outputs and compiler effect, one matched compiled case). BK-004 timing is blocked on gate 4 (clock-control permission). Runtime comparisons and corpus expansion remain gated until that passes.

## Type 1 — ARM1: captured production pipelines

| ID / state | A → B, because Y | Evidence / condition for progress |
|---|---|---|
| A1-01 / REVIEWED | Same captured input under A/B/C → separate wave-policy effects from VOPD-pass effects, because those are different interventions | Source: R01/R04. E2.2, one merged Sol Cesto snapshot |
| A1-02 / REVIEWED | Existing corpus and prior run disagree in size → freeze membership and hashes, because 300-stage and 410-stage populations are not interchangeable | Artifact: `data/corpus/solcesto/corpus.json`, E2.6 manifest |
| A1-03 / REVIEWED | Requested flags can be inert or inapplicable → verify actual transitions and a positive control, because a null is otherwise ambiguous | Source: debug option tables and subgroup-choice function |
| A1-04 / REVIEWED | Executable hashes change with compilation → join input pipeline identity/full executable name, because output-hash joins preferentially lose affected code | Source: stats/runner implementation; audit duplicates and missing rows |
| A1-05 / REVIEWED | Presence is not pairing efficiency → report VOPD prevalence and encoded-operation fractions separately, because their denominators answer different questions | R04; METRICS definitions |
| A1-06 / NEXT | Games have different stage/workgroup mixes → characterize wave-size distributions by stage/provenance, because policy exceptions confound a pooled percentage | Start Sol Cesto, then Mechabellum and Remnant II; no mandatory 80% threshold |
| A1-07 / NEXT | Resource demand changes across profiles → derive per-arm physical capacity, because raw `max_waves` is normalized and capacity differs from use | R04/R06; record actual device limits and LDS/workgroup constraints |
| A1-08 / NEXT | Static models may predict the wrong sign → compare model and validated timing on selected compute cases, because emitted counts alone cannot rank performance | M3 candidate/correctness gate; no whole-game sum of model costs |
| A1-09 / NEXT | Four Sol Cesto compute stages exist in the recorded snapshot → inspect them for M3, because the old graphics-only pilot cannot be timed by this harness | P1 rejected the inspected candidates for unavailable independent inputs/oracles; reconsider only with new input evidence |
| A1-10 / GATED | Historical Mechabellum compute execution exists → test a second input population, because one title cannot support cross-title conclusions | Check old artifacts and current input semantics; native Vulkan alone is insufficient |
| A1-11 / REVIEWED | `S_DELAY_ALU` appears in generated code → describe hint density/classes, because proposal objective (i) concerns compiler-managed dependencies | Reviewed P2: five live executables separated from 60 mixed archive records; timing attribution remains gated |
| A1-12 / GATED | A policy effect survives compute timing → measure a repeatable game scene, because frame impact is the external-validity question | M2 scene/control/warm-cache protocol; a named candidate, not all games |
| A1-13 / GATED | Pipeline creation does not prove use → capture a frame/profiling trace, because hotness and frame-time attribution require execution evidence | RenderDoc/SQTT workflow first validated; do not revive broken GFXReconstruct injection |
| A1-14 / REVIEWED | 300/410 stages missing under LLVM → diagnose coverage, because complete-case compiler averages are biased | Reviewed P3: 118 explicit filter matches plus 32 residual pipelines; no full-corpus backend ranking |
| A1-15 / GATED | Capture generator/API labels can be uncertain → verify translator provenance, because API stratification must not rest on guessed generator IDs | Inspect `Unknown(30017)` against vkd3d source/registry if classification becomes necessary |
| A1-16 / GATED | Many shader variants share origins → report within-title and duplicate-aware summaries, because pipeline counts are not independent game samples | Small fixed title set first; inference at the independent unit |
| A1-17 / GATED | Static instruction mix differs → use descriptive features before bottleneck labels, because “memory-heavy” counts do not prove memory-bound execution | Runtime validation before taxonomy/clustering; avoid tuning offender weights on evaluation data |
| A1-18 / GATED | Compiler intervention may increase compilation cost → measure controlled compile durations, because a runtime gain can have a compilation tradeoff | Only after a meaningful intervention; does not establish game stutter without M2 evidence |
| A1-19 / CONTEXT | Corpus archives and Steam caches can diverge → verify collection before changing inputs, because uninstall/update can remove uncopied data | Read-only inventory/`collect --check` at measurement time; stale “10 unsaved games” is not current evidence |

## Type 2 — ARM2: controlled compute and compiler mechanisms

| ID / state | A → B, because Y | Evidence / condition for progress |
|---|---|---|
| A2-01 / GATED | Valid wave32 code contains VOPD → time B/C, because only execution can establish whether the pass helps | One checkable compute case, same useful work and positive control |
| A2-02 / NOW | Independent and dependent arithmetic expose different scheduling opportunity → compare controlled cases, because a mechanism needs a discriminating control | [Kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md): BK-001 claim/oracle, BK-002 output/effect qualification and BK-003 matched ISA are [recorded](findings/rdna3-behavior/INCREMENTS.md); clocks and A/A calibration (BK-004) wait for gate 4 |
| A2-03 / GATED | Wave size changes more than pairing → time A/B independently, because a VOPD win can coexist with a policy loss | Actual subgroup size, resources, correctness and fixed work recorded |
| A2-04 / GATED | Short kernels include measurement overhead → use two declared work budgets, because launch/barrier cost can dilute a shader effect | Do not infer a linear slope without checking scaling; retain untrimmed repetitions |
| A2-05 / GATED | Actual capacity changes near a resource threshold → step VGPR demand across that threshold, because an occupancy explanation needs an intervention | Former E2.5; actual live ranges, LDS/spills and output checked, not source-variable counts |
| A2-06 / GATED | VOPD has bank/parity restrictions → enumerate validated blocked candidates, because an allocator patch needs feasible opportunities | Former E2.3; fix/validate analyzer limitations before using any quantitative bound |
| A2-07 / GATED | A validated bank-only candidate has timing relevance → test bounded affinity placement, because globally optimal RA is unnecessary for a first intervention | R11/R12/R13; preserve liveness, legality, compile time, spills and correctness |
| A2-08 / GATED | ACO's local VOPD graph has 16 nodes → inspect pass-input distance and vary the window, because source-distance thresholds can disappear in earlier passes | Former E2.1; `nosched` disables VOPD too, so it is not a selective horizon control |
| A2-09 / GATED | Hints depend on producer distance and wave concurrency → time a controlled hint change, because hint count is not stall cost | Former E2.4; preserve required waits; no verified “disable delay” debug flag |
| A2-10 / GATED | EXEC affects wave64 issue behavior → vary known masks at fixed useful computation, because input-dependent scheduling cannot be inferred from static code alone | R01/R09; avoid attributing changed work to scheduling |
| A2-11 / GATED | Memory readiness can overlap arithmetic dependencies → add one controlled memory-latency condition, because a hint's effect may depend on other stalls | After A2-09; not a general cache-optimization project |
| A2-12 / CONTEXT | LLVM 18.1.3 and pinned ACO both form VOPD post-RA → compare their actual algorithms, because phase order alone is not a distinguishing explanation | R07 checked; whole allocator awareness/optimality still unestablished |
| A2-13 / GATED | Wider scheduler ablations change multiple transformations → test selective passes at fixed wave size, because “each pass's gain” needs explicit controls | Former broad E2.2; after three-arm result. A default-wave64 VOPD-off control may be structurally null |
| A2-14 / GATED | Fewer registers do not always add waves → use occupancy-aware pressure costs/APRP, because raw register minimization can reward irrelevant changes | R08/R10; adapt to gfx1101, not gfx906 thresholds |
| A2-15 / GATED | Divergence changes spill opportunities → inspect spill placement/rematerialization, because locality and register demand can interact | [Sampaio et al., SBLP 2012](https://homepages.dcc.ufmg.br/~fernando/publications/papers/diogo_SBLP12.pdf); only when spills are observed |
| A2-16 / GATED | Physical-bank legality differs from operand-cache reuse → test operand-position locality separately, because a bank-mask implementation does not prove cache topology or a cache bottleneck | Need primary hardware semantics and controlled timing; no “zero-cost safe patch” assumption |

## Type 3 — related, but outside the current arms' scope

These routes are retained because they may explain a later result or position the thesis. Each needs a specific reason to re-enter the experimental plan.

| ID / state | A → B, because Y | Why important despite being outside / reopening condition |
|---|---|---|
| R-01 / CONTEXT | Launch claims and reviews use different populations → audit historical motivation, because a numerical “gap” requires matched conditions | Protects the thesis introduction. No RDNA2 bench; resolve review driver/settings before numerical cohort use |
| R-02 / CONTEXT | Offline compilers can target multiple ISAs → compare code generation, because architectural differences can contextualize R01/R02 | Static cross-target RGA work is not a generational FPS test; defer tool acquisition until a precise question requires it |
| R-03 / CONTEXT | Future architectures change constraints → read GFX12/gfx1250 primary definitions, because an outlook should describe verified evolution | Not necessary to establish current gfx1101 behavior. Do not equate gfx1250 with a marketed generation from the number alone |
| R-04 / CONTEXT | Control-code designs differ across vendors → compare qualitative tradeoffs, because NVIDIA work positions ARM2's method | R16/R17; no transfer of bit-count ratios or measured gains to AMD |
| R-05 / GATED | Cache contention might limit a measured workload → collect supported hardware counters, because static VMEM counts cannot prove cache thrashing | Explains a future null, not a starting patch. Verify device/tool counter availability and capture validity |
| R-06 / GATED | Low-reuse memory accesses may displace useful data → test explicit non-temporal hints, because retention policy could matter for a demonstrated case | GFX11 `ACCESS_NON_TEMPORAL` currently maps to SLC for non-SMEM, not automatically DLC; GL0 has no equivalent non-temporal flag in that mapping |
| R-07 / GATED | Load ordering changes outstanding memory work → test pacing/clause length, because MLP and reuse can trade off | A clause is not a cache reservation. A load's returned value is in registers; later cache eviction does not erase it. Need measured reuse/traffic before intervention |
| R-08 / GATED | Unrolling changes reuse, ILP and register pressure → test a bounded NIR unroll decision, because those effects can oppose each other | Broad compiler/loop analysis lies beyond current VOPD study. Reopen only for a selected loop with a demonstrated problem |
| R-09 / GATED | Explicit tiles can reuse data in LDS → compare staging/double buffering on a checkable kernel, because explicit reuse is easier to control than arbitrary game accesses | GEMM/WMMA/Triton/CUTLASS is a separate optimization workload. LDS can conflict and consume occupancy; no universal throughput guarantee |
| R-10 / CONTEXT | Cache allocation depends on interacting waves → read CCWS and coordinated bypassing, because they challenge a purely static cache story | [CCWS author PDF](https://engineering.purdue.edu/tgrogers/publication/rogers-micro-2012/rogers-micro-2012.pdf), [Xie et al.](https://nicsefc.ee.tsinghua.edu.cn/nics_file/pdf/publications/2015/HPCA15_22.pdf). Hardware adaptation/profiling are not zero-cost compiler-only mechanisms |
| R-11 / CONTEXT | Schedule search can improve some compiled workloads → read CuAsmRL/SIP/Maxas/CuAssembler, because they offer methods for a later bounded search | R16 and [CuAssembler](https://github.com/cloudcores/CuAssembler). Reinforcement learning or a binary assembler is unnecessary for the first ACO experiment |
| R-12 / CONTEXT | GPU characterization has a broad literature → retain Volta/Turing/Ampere/Blackwell survey leads, because later writing may need methodological comparisons | Wong is sufficient as the initial lineage anchor. Verify each arXiv/title/author before promotion; surveys are not a prerequisite to run |
| R-13 / CONTEXT | Many tests and features can generate spurious stories → plan effect sizes/clustered inference/FDR, because scientific validity depends on the unit of replication | Cross-cutting method, not a third architecture hypothesis. Add complex models only when the actual dataset requires them |
| R-14 / CONTEXT | Tools and prose have drifted apart → keep one active question and source audit, because stale “ready to run” claims stalled execution | Preserve old plans; build only missing functionality required by the selected experiment. [Expected/Observed/compiler model](findings/rdna3-behavior/MODEL.md) accumulates scoped findings; source-history tracing needs a concrete discrepancy. Code refactors/skills/report generators are not research results |
| R-15 / CONTEXT | Proposal v5 contains errors but defines the motivation → prepare a future numbered revision, because academic framing must match verified evidence | Correct references and inference limits in PREMISE; do not alter the archived PDF/TeX in place |

## Mental-notes review — 2026-09-09

The user requested an independent microbenchmark foundation and literature review.
[MN-001 findings](findings/mental-notes-2026-09-09/FINDINGS.md) specify the first
`src/microbench/fp32_vopd/` context and intentional per-case code duplication.
It is a design, not an implemented/qualified new runner. Historical BK-002 retained
outputs were re-audited on the CPU; no timing or additional GPU experiment ran.

| Route | Proposed follow-up / source | Reopening condition |
|---|---|---|
| A2-02 | Independently owned FP32/VOPD foundation; R01/R04/R15 | Implement local oracle, tests, runner and provenance; qualify anew |
| A2-05 / A2-16 | Legal register-operand and swap cases | Controlled physical allocation and qualified timing; never time an illegal pair |
| R-06 | Hot-reuse/streaming policy specimen; R21/R22/R23 | Demonstrated reuse effect and verified gfx1101 modifier semantics |
| R-09 | Separate LDS-address and GEMM-tile contexts; R15 | Independent output/synchronization checks and fixed resource/work accounting |
| R-10 | Learn static way-allocation algorithm; R20/R24 provide hardware context | GPU multi-kernel partitioning stays gated on a real control mechanism and per-kernel measurements |

The current BK-004 clock gate remains unchanged. These source-backed design ideas
do not validate the old architecture note's cache-thrashing predictions.

## How to decide what comes next

Read `currentResearch` before this table. Complete its current increment, then record one result and choose one route whose prerequisite is now met. If a route still needs an unobserved bottleneck, a different target GPU, a new general-purpose compiler subsystem, or an unvalidated measurement path, it remains gated. A precise null can close a route; it does not require a replacement hunt for a positive result.
