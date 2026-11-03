# Methodology — evidence from one intervention at a time

**Updated: 2026-09-07.** This file owns the research protocol and incorporates the former research guidelines. [Premise](PREMISE.md) · [ARM1](ARM1_CORPUS.md) · [ARM2](ARM2_COMPILER.md) · [Metrics](METRICS.md).

## Scope and hypotheses

Study one RX 7800 XT/gfx1101 on a recorded Linux/RADV/ACO stack. Production pipelines provide workload diversity; controlled compute workloads isolate selected mechanisms. No local RDNA2 comparison, proprietary-driver comparison, or complete attribution of the launch-performance gap is claimed.

| Question | Test | Outcome that limits the claim |
|---|---|---|
| H-policy: changing RADV's default wave preference changes VOPD availability in eligible stages | A/B on identical pipeline inputs; report actual subgroup transitions and emission | No transition may reflect application/stage constraints. A transition without VOPD means wave32 is insufficient, not an ISA contradiction |
| H-VOPD: the VOPD scheduling pass changes execution time at fixed wave size | B/C, same actual subgroup size, useful work and inputs; inspect final code and outputs | A precise null or regression rejects benefit for those cases. An imprecise interval is inconclusive |
| H-resource: resource changes condition the total policy effect | Compare B/A timing with per-arm allocated VGPRs/capacity; follow with a controlled resource sweep if warranted | Correlation alone does not identify occupancy as the cause |
| H-delay: optional delay hints affect throughput under selected dependency/concurrency conditions | Later controlled hint intervention with required waits preserved | Density alone cannot test this causal hypothesis; a null applies only to tested conditions |

The first three form one study. H-delay remains a staged follow-up tied to proposal objective (i). There is no requirement that a hypothesis produce an improvement.

## Comparisons and controls

| Label | Configuration | Interpretation |
|---|---|---|
| A | `stock` | Default RADV policy and ACO |
| B | `stock-wave32` | Total wave-preference intervention versus A |
| C | `stock-wave32-novopd` | VOPD-pass intervention versus B at equal actual wave size |

`stock` means the local unmodified Mesa build, not necessarily the OS distribution driver. `custom` is not evidence of a modification: inspect build/source hashes and emitted code.

Hold device, compiler revision, application/pipeline input, useful work, inputs, launch geometry and run settings fixed for each contrast. Record treatment-induced differences such as register demand rather than treating them as independently controlled. A/B estimates the total policy effect; B/C estimates the total pass effect. Neither alone identifies the cost of an individual hardware mechanism.

## Five experimental gates

1. **Identity and input.** Record device/target, OS/kernel, Mesa/Fossilize/tool versions, source commits and dirty state, compiler binaries/ICD hashes, complete profile, corpus hash, commands and session ID. Every thesis-bound subprocess goes through `run_recorded()` and `profile_env()`. An environment snapshot proves what was requested; independently record device/driver identity and profile effects to establish what ran.
2. **Instrument effect and null.** Show an applicable positive control changes actual subgroup size or emitted VOPD. Distinguish an inapplicable shader from an inert flag. Repeat the same compiler/configuration for a static A/A null: deterministic code metrics must match. Compile duration and GPU timings are noisy and are not required to equal zero exactly. No different binary is required to test repeatability of the same instrument.
3. **Coverage and joins.** Record requested pipelines, successful replay, produced executables, duplicates, faults, skips, missing counters and paired rows. Use input pipeline identity plus full executable name, never a generated shader hash. The current 95% join gate is a provisional quality check, not proof that the missing 5% are unbiased; inspect missingness by stage/profile. No failed join is a whole-corpus estimate.
4. **Correct execution and timing.** For compute, verify outputs against a declared reference/tolerance and reject invalid memory/resource behavior before interpreting timing. For games, record the scene, visual correctness, wrapper consumption and actual driver. Warm up, balance order, retain raw samples, and quantify A/A timing variation. A GPU process exit of zero alone is not semantic correctness.
5. **Interpretation and replication.** Report effect sizes, intervals, failures and regressions before explanation. Reproduce the effect on independent repeated blocks and then on held-out workloads. Promote a mechanism claim only after the targeted intervention rules out plausible alternatives. A null does not establish optimal code or a silicon cause.

Existing code implements parts of these gates. In particular, the runner does not replace a runtime output oracle, a full correctness audit, or statistical analysis. Passing 11 repository tests does not validate all scientific instruments.

## Static protocol

Use a frozen merged corpus. Isolate and bypass compiler caches during replay so both profiles actually compile. The static experimental unit is a pipeline executable, with game and capture provenance retained. Report stages that remained wave64 separately from stages that changed. Treat unsupported backend counters as missing, never zero.

Check the driver's VOPD counter against representative final assembly. `VOPD > 0` prevalence describes how many stages contain a pair; it does not measure how many possible pairs were captured. Ratios use [METRICS](METRICS.md), not legacy `vopd/valu` “capture rate” wording.

Summaries describe the snapshot. Give each title its own distribution and count; label any equal-title aggregate. Do not weight titles by the number of cached pipelines or treat all pipeline variants as independent evidence. Capture-source labels are provenance, not proof of draw-time use.

## Timing protocol and statistical decisions

**Design recommendation, to freeze before the first confirmatory timing run:** use a small pilot to assess duration/variation, then 20 balanced paired blocks per selected workload and contrast. A block contains both configurations with alternating AB/BA order. Keep all valid blocks; stop for an independently defined correctness/device/drift failure, not because the effect becomes significant. If the planned budget cannot resolve the effect, report that precision limit rather than extending until the sign changes.

The primary endpoint is the within-block time ratio `t_treatment / t_control`; less than one is faster. Report the median ratio and a 95% bootstrap interval resampling whole paired blocks. These intervals describe repeatability on this workload/device, not all games. For a small number of titles, show title-specific estimates; shader-row bootstrapping cannot create additional independent games.

Use **2% as a proposed practical-equivalence margin**, not a known noise floor: ratio interval inside `[0.98, 1.02]` means practical equivalence under that declared margin; entirely below `0.98` means a resolved practical improvement; entirely above `1.02` means a resolved practical regression; otherwise the practical conclusion is inconclusive. Also show the raw interval so a detectable but smaller effect remains visible. Freeze or revise the margin using the pilot's scientific requirements before confirmatory data.

Keep one primary contrast, B/C, for the first timing study. A/B is secondary. When a later study tests many workload/metric hypotheses, declare the family and use a multiple-comparison procedure such as Benjamini–Hochberg; do not invent a family after seeing results. Exploratory case selection and confirmatory evaluation use separate data.

The current harness measures a timed sequence of dispatches and divides by iteration count; it does **not** produce 200 independent median-reduced timing samples. It trims the slowest repetition by default. This can bias effects differently across profiles; identical trimming does not guarantee cancellation. Preserve per-repetition values, report untrimmed paired analysis as primary, and use the legacy trimmed statistic only as sensitivity analysis. Raw per-dispatch samples are not currently provided.

Validate two predeclared work budgets to expose fixed dispatch/barrier overhead. More points are required before treating a slope/intercept as a valid scaling model. Synthetic resources change memory traffic, divergence and cache behavior; even a reproducible relative difference applies only to those inputs.

## In-game measurement boundary

M2 uses a fixed scene, resolution, settings, API, game version and warm steady-state caches. Compile-cache bypass used for M1 is inappropriate for a steady-state frame-rate comparison. Record separate runs; the existing summarizer can combine files already in a session.

Retain raw MangoHud data. The current parser drops frames over 200 ms; those may be real stalls, so its filtered summary cannot by itself establish stutter behavior. Its `fps_1pct_low` is `1000/p99(frametime)`, not an average of the slowest 1%. Name the statistic accurately. A `.foz` cannot provide scene-time pipeline weights; use frame capture/profiling for that attribution.

## Claim and maintenance rules

| Class | Required evidence |
|---|---|
| Cited/source-verified | Resolved source identity and exact scope/section; distinguish paper, preprint, software and vendor material |
| Measured | Session/run ID, command, actual environment/device and artifact hash |
| Derived | Formula plus identified inputs and units |
| Hypothesis | Explicit uncertainty, test and a result that would restrict/refute it |
| Historical/unverified | Link to its origin; cannot be promoted to measured evidence without rechecking |

Count is not cost; theoretical capacity is not achieved occupancy; creation is not use; synthetic inputs are not scene inputs. Required waits and VOPD legality remain correctness constraints. Preserve every failed requested case in coverage accounting and run experimental GPU work through the existing process-isolation path.

The order in which this protocol is actually executed — one open increment, its six
phases, and the log they are recorded in — is [WORKFLOW](WORKFLOW.md). That file owns
procedure; this one owns validity. A run that satisfies the gates below but was not
picked, frozen and recorded through WORKFLOW is still evidence, but it is not yet work.

New durable references enter [BIBLIOGRAPHY](BIBLIOGRAPHY.md) only when they support an active premise, method or experiment. New vocabulary enters [GLOSSARY](GLOSSARY.md). Research possibilities enter [corpusToResearch](corpusToResearch.md); only the active question enters [currentResearch](currentResearch.md). Archive superseded documents under a dated attic folder, preserving originals and their hashes. Correct active claims rather than maintaining conflicting research narratives.
