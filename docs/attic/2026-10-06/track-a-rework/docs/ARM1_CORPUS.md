# ARM1 — characterize the production corpus

**Updated: 2026-09-08.** Goal: determine where wave-size policy and VOPD emission change in captured production pipelines, then select justified cases for controlled timing. [Current task](currentResearch.md) · [Method](../.rules/METHODOLOGY.md) · [Metrics](../.rules/METRICS.md).

Delegation: [current static pilot](plans/CURRENT_STUDY.md) first, then the
[gated production-corpus expansion](plans/ARM1_CORPUS_EXPANSION.md).

For the authorized parallel campaign, use [P1 current research](plans/parallel/CURRENT_RESEARCH.md),
[P2 A1-11](plans/parallel/DELAY_HINTS.md) and [P3 A1-14](plans/parallel/LLVM_COVERAGE.md).
Those investigations are closed and [reviewed](findings/review-2026-09-08/FINDINGS.md); the historical campaign is not an active assignment.

## Question and unit of observation

**Given the same recorded pipeline input, what changes under RADV's default policy, a wave32 preference, and wave32 with VOPD disabled?**

The unit is a pipeline executable within a named corpus snapshot. Preserve `(game, corpus hash, pipeline type, pipeline hash, executable name)` and profile. The local tidy CSV calls its executable-name field `stage`; do not replace composite names with a coarse `compute/graphics` label when joining. Check uniqueness first.

Fossilize records pipeline creation inputs. Replay recompiles those inputs; it does not replay scene execution. Counts characterize the captured corpus, not every shader shipped with a game, frequency of execution, or contribution to frame time. [Fossilize documentation](https://github.com/ValveSoftware/Fossilize).

## Evidence checked on disk

| Evidence | Verified status and limit |
|---|---|
| Tool regression checks | See the review validation record; CPU checks do not qualify GPU timing |
| Merged corpus metadata | Nine `data/corpus/*/corpus.json` files present: kh3, remnant2, cyberpunk2077, solcesto, mechabellum, and (2026-09-08) onimusha, sottr, armoredcore6, 007firstlight. This is not a 22-title completed analysis |
| E2.6 ACO/LLVM run | ACO 410 rows, LLVM 110; 110/410 = 26.83% joined. 300 missing rows are 150 vertex and 150 fragment; feature filtering is source-supported, with residual attribution qualified in P3 |
| Sol Cesto in that run | ACO: 203 vertex, 203 fragment, 4 compute; all 410 report wave64. Four compute candidates exist, but successful isolated execution is unverified |
| Earlier 300-stage Sol Cesto ablation | Historical pilot on a different input, outside the later evidence chain. Its 2,990 VOPD / 14.08% modeled reduction are not current measured GPU gains |

**Corpus inputs added 2026-09-08 (preservation, not scope).** At the user's request the
recorded caches for four extensively played titles were collected, sha256- and
`--deep`-verified, and merged. Pipeline counts are from each `data/corpus/<slug>/corpus.json`.

| slug | title / appid | archive | run_recorded | graphics | compute | rt | api (detected) |
|---|---|---|---|---|---|---|---|
| `onimusha` | Onimusha: Way of the Sword / 2638890 | 99.6 MB | 1 of 1 file | 27,874 | 847 | 0 | vkd3d |
| `sottr` | Shadow of the Tomb Raider / 750920 | 248.0 MB | **0 of 3 files** | 72,344 | 1,060 | 0 | vulkan (glslang) |
| `armoredcore6` | ARMORED CORE VI / 1888160 | 14.4 MB | 2 of 3 files | 3,197* | 68* | 1* | vkd3d |
| `007firstlight` | 007 First Light / 3768760 | 174.7 MB | 2 of 3 files | 37,188 | 1,168 | 0 | vkd3d |

Two entries carry limits that constrain use. `sottr`'s live cache holds no
`steamapprun_*` directory, so every hash is `steam_precache`/`whitelist` and none of it
evidences what this machine's driver compiled; it is also the second configured
native-Vulkan title after `cs2` and the first at AAA scale. `armoredcore6` (*) is a
**deliberately incomplete capture**: the user reported the snapshot came from a session
of a couple of minutes and intends to play more, so its counts describe that session
rather than the title, and it must be re-collected and rebuilt before any coverage or
cross-title use. The other three are fully `run_recorded` in the merged counts.

The archive is now 22 titles / 30.73 GB. This enlarges the *available input set* only:
the ARM2 qualification gate in [currentResearch](currentResearch.md) still governs, and
no replay or timing was run against any of the four.

Read the [E2.6 manifest](../data/results/E2.6/20260902-215918/manifest.json) and [Sol Cesto corpus metadata](../data/corpus/solcesto/corpus.json). Current reproduced counts and file hashes are recorded in the [review](findings/review-2026-09-08/FINDINGS.md). The corpus metadata hash is a recorded input identity; this audit did not rehash every large `.foz` or verify current Steam cache completeness.

## Reviewed result and next scope

The [P1 static table](findings/current-research/FINDINGS.md) now establishes the A/B/C emitted-code comparison on 410 executables, with corrected resource/model totals and string identities. P2 provides scoped hint descriptions; P3 limits LLVM comparisons. Treat the steps below as the arm's protocol, not five new commitments. Corpus expansion waits for the single ARM2 qualification in `currentResearch`.

## First comparison

| Profile | Intervention | Comparison licensed |
|---|---|---|
| A: `stock` | Existing local unmodified ACO, default RADV policy | Baseline |
| B: `stock-wave32` | `cswave32,pswave32,gewave32` preference | B/A: total effect of policy on emitted code |
| C: `stock-wave32-novopd` | B plus `ACO_DEBUG=nosched-vopd` | B/C: effect of the VOPD scheduling pass at fixed actual wave size |

The flag changes defaults, not every application's required subgroup size. Report transitions 64→32, 64→64, 32→32, and unexpected transitions. Existing small workgroups, subgroup requirements, ray queries, and stage-specific policy explain why a population need not be uniformly wave64. A title's different wave-size distribution does not refute the documented default.

`E2.2` retains its identifier to connect with historical notes, but its revised definition is explicitly a new, narrowed protocol. Broad `nosched`/`nosched-ilp` sweeps are deferred. Their absence is deliberate: they answer additional questions and can obscure the first comparison.

## Execute in five bounded increments

1. **Freeze one input.** Start with Sol Cesto's merged corpus because there is a readable prior run and the snapshot is small. Record its membership, hash, capture provenance, pipeline counts and tool revisions. Avoid expanding the corpus during the pilot.
2. **Validate the instrument.** Run E2.2 through the recorded runner. Inspect A/A equality, B's wave-size movement, C's VOPD removal, missing/duplicate rows, and profile environments. A failed gate is a diagnostic result; inspect the reason rather than bypassing it.
3. **Report the distribution.** Use the metrics table: transition counts, VOPD stage prevalence and encoded fraction, VGPR allocation, physical-wave capacity, code size, spills, and modeled B/C and B/A deltas. Give raw denominators and regressions. Do not sum unweighted model costs into a “game slowdown.”
4. **Extend to a small contrasting set.** Add Mechabellum for compute candidates and Remnant II for translated D3D12 static characterization. Confirm provenance/API per snapshot. Their differing coverage is part of the report. Expand beyond these three only after the table and one ARM2 timing case work.
5. **Connect to timing.** Select compute cases by declared features before viewing timing gains. ARM2 supplies controls and correctness. M2 becomes relevant for a specific repeatable scene only when a corresponding policy change is worth checking; use frame evidence for any claim about which pipeline mattered.

## Required output and stopping rule

Deliver one coverage table, one within-title paired-effect table, and a small case-selection table stating why each candidate was chosen. Keep title summaries separate: a large cache must not dominate a pooled conclusion. Tag repeated shared shaders so duplication is visible.

The first increment is complete when the three-profile comparison is interpretable on one snapshot, including a valid null or absence of eligible pairs. Do not require a positive result or 80% VOPD prevalence. If there are no suitable compute candidates, record that limitation and move to ARM2's authored canary instead of building a graphics harness first.

## What this arm can establish

Controlled compiler/profile changes on production inputs can identify their effect on emitted code; ARM1 is not restricted to correlation. With validated M2/M3 measurements it can also estimate intervention effects on those workloads. However, it cannot by itself identify the physical cause of a timing change, prove missed pairs are recoverable, measure theoretical peak utilization from counts, or explain a generational FPS gap.

**Remaining validation:** corpus completeness at execution time, exact pipeline/executable joins, runtime input correctness, and successful profile application. No new replay or timing experiment was run during this reorganization.
