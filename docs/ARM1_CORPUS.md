# ARM1 — what the compiler decides on real game code

**Updated: 2026-10-06. Reframed at the user's direction.** ARM1 used to be a *feeder*: characterize the corpus, "then select justified cases for controlled timing", and wait for ARM2's timing before looking beyond three titles. In practice that left 22 captured titles with one analyzed. ARM1 is now a **standalone study that is Track A of [currentResearch](currentResearch.md)**: it answers its own question from emitted code and needs no clock control. The pre-reframe text is preserved in `docs/attic/2026-10-06/track-a-rework/`. [Method](../.rules/METHODOLOGY.md) · [Metrics](../.rules/METRICS.md) · [Model](findings/rdna3-behavior/MODEL.md).

## The question and the unit

**What does RADV/ACO actually emit for real game pipelines on gfx1101, mechanism by mechanism, and what changes under controlled compiler interventions?**

The unit is a pipeline executable within a named, hashed corpus snapshot. Preserve `(game, corpus hash, pipeline type, pipeline hash, executable name)` and profile; the tidy CSV calls the executable name `stage`. Join on `(pipeline_hash, stage)`, never the shader `Hash`.

Fossilize records pipeline creation inputs; replay recompiles them under the pinned driver. Counts therefore characterize the captured corpus, not every shader a game ships, how often one runs, or its share of frame time. [Fossilize](https://github.com/ValveSoftware/Fossilize).

**Provenance, restated for this arm.** ARM1 recompiles every pipeline itself, so a `steam_precache` pipeline is valid *compile input*: its emitted code under our driver is real data. What `run_recorded` adds is "this machine's play created it", which matters for *which pipelines are relevant to play*, not for whether the emitted code is valid. Report the `run_recorded` subset separately wherever the provenance column allows, and use everything.

## Four mechanisms, each with a clock-free observable and an intervention

This follows the AA02 cycle (Phases 2–4 repeat per mechanism). Each row has a [model entry](findings/rdna3-behavior/MODEL.md).

| Mechanism | Observables (all in RADV stats or the final ISA) | Compile-time intervention | Model |
|---|---|---|---|
| **VOPD dual issue** | prevalence, encoded fraction, paired-operation fraction, actual subgroup size | A→B (wave preference); B vs C (`nosched-vopd`) | BH-001–003 |
| **Registers / occupancy** | VGPRs, physical-wave capacity, spills, scratch; `Pre-Sched VGPRs` once promoted | A→B (allocation granularity); `presched-only` vs `nosched` (pre-RA scheduler alone) | BH-004 |
| **Delay hints** | `S_DELAY_ALU` density and decoded dependency mix | observed under the scheduler ablations; no flag removes them | BH-005 |
| **Memory access** | VMEM/SMEM counts, clauses, `s_waitcnt`; cache-policy bits (parser to build) | B vs `forcewait` (`force-waitcnt`) | BH-006 |
| ACO's own cost model | `latency`, `inverse_throughput` | moves under every intervention | always labelled **model, never time** |

**The clock-free link to the thesis motivation.** Under RADV's default policy Sol Cesto compiles all 410 executables as wave64, where VOPD cannot be emitted. So the dual-issue feature AMD marketed is not emitted at all by default for that title. Whether that holds across titles and translation layers is a defensible static finding about the launch-versus-reviews gap. Scope it as "under RADV's default policy on these titles", never as "AMD's feature is unused".

## Profiles

| Profile | Changes, relative to its reference | Reference | Audit (Sol Cesto) |
|---|---|---|---|
| A `stock` | none: default policy | — | — |
| B `stock-wave32` | `cswave32,pswave32,gewave32` | `stock` | subgroup size moves, 99% floor |
| C `stock-wave32-novopd` | + `nosched-vopd` | B | VOPD zero, 100% |
| `stock-wave32-noilp` | + `nosched-ilp` | B | 46.8% stages change (2026-10-05) |
| `stock-wave32-presched-only` | + `nosched-ilp,nosched-vopd` | B | 80.0% |
| `stock-wave32-nosched` | `nosched` (all three schedulers) | presched-only | 98.8% |
| `stock-wave32-forcewait` | + `force-waitcnt` | B | 100% |

Design rules: one knob per profile relative to a named reference; compiler ablations are built on B so wave size is fixed and VOPD exists; every profile carries a `[bite]` that can fail. Avoid knobs that change program structure (`nongg`, `nonggc` change which stages exist and break the join) and whole-optimizer hammers (`noopt`, `novn`). The older `stock-nosched` and `stock-nosched-ilp` sit on wave64 `stock` and were never run, and `stock-novopd` is vacuous (wave64 emits no VOPD); the wave32 ladder supersedes all three, and none was deleted. `stock-llvm` swaps the backend and is P3 context, not an ablation: ACO-only counters read as zero under it.

## Increments

1. **Protect and freeze inputs.** Done 2026-10-06 for the four stale titles (see the corpus table). Record corpus hashes in every run (the runner does).
2. **[A1.2](../config/experiments/A1.2.toml)** — A/B/C over solcesto, mechabellum, remnant2, sottr and 007firstlight. Per-title tables only. Definition settled 2026-10-06; not yet run.
3. **[A1.3](../config/experiments/A1.3.toml)** — the ablation ladder on Sol Cesto, read as four pairs. Draft awaiting the user's evaluation.
4. **Mechanism observables** over the same outputs: build the cache-bit parser, promote `Pre-Sched VGPRs`, run the hint decoder per executable.
5. **[A1.1](../config/experiments/A1.1.toml)** — default-policy census over every title; building all corpora approved 2026-10-06.

Each run is a result; use one only after cross-checks recorded with `tcc experiment review`, and never past a failed bite/null/join/sweep gate.

## Evidence checked on disk

| Evidence | Verified status and limit |
|---|---|
| Merged corpora | All 22 titles merged as of 2026-10-06 (27 GB under `data/corpus/`). The largest graphics populations: re6 1,870,119; cs2 1,534,681; metro-ee 798,874; helldivers2 675,562; marvelrivals 603,908. A full A1.1 replay over these is millions of pipelines |
| E2.6 ACO/LLVM run | ACO 410 rows, LLVM 110; 110/410 = 26.83% joined. Missing rows 150 vertex + 150 fragment; feature filtering source-supported, residual attribution qualified in P3 |
| Sol Cesto in that run | ACO: 203 vertex, 203 fragment, 4 compute; all 410 report wave64 |
| P1 static on Sol Cesto | A/B/C emitted-code comparison on 410 executables with corrected totals ([findings](findings/current-research/FINDINGS.md)) |
| Earlier 300-stage ablation | Historical pilot on a different input, outside the evidence chain; its modeled reduction is not a measured gain |
| Replay coverage — **found and fixed 2026-10-06** | Stock `fossilize-replay` disabled `VK_EXT_descriptor_buffer` because older capture records lack its features, then silently dropped every pipeline whose layout used descriptor buffers: Sol Cesto replayed 211 of 1,820 graphics pipelines. The patched `fossilize-replay-tcc` replays 1,655 and produces 2,619 executables; the 410 both produce are identical on all compiled metrics. Splitting by application was tested and is worse. Earlier Sol Cesto results (P1, E2.2, E2.6) describe a 15.7% subset. See [MB-004](findings/rdna3-behavior/INCREMENTS.md) |
| Replay throughput | remnant2 full replay: 13,126 pipelines in 67 s at 4 threads ≈ 195 pipelines/s. Estimates: A1.3 ≈ 1 min; A1.2 ≈ 0.7 h; A1.1 (6.36 M pipelines, one arm) ≈ 9 h at 4 threads, ≈ 2–3 h at 16 if it scales. Hours, not days |

**Corpus inputs added 2026-09-08, re-collected 2026-10-06.** Counts from each `data/corpus/<slug>/corpus.json` after the 2026-10-06 rebuild.

| slug | title / appid | archive | run_recorded | graphics | compute | rt | api |
|---|---|---|---|---|---|---|---|
| `onimusha` | Onimusha: Way of the Sword / 2638890 | 99.8 MB | 1 run file + 25 KB precache | 27,874 | 875 | 0 | vkd3d |
| `sottr` | Shadow of the Tomb Raider / 750920 | 295.7 MB | **0 of 3 files** | 81,430 | 1,153 | 0 | vulkan (glslang) |
| `armoredcore6` | ARMORED CORE VI / 1888160 | 40.6 MB | 4 of 6 files (8,640 graphics run_recorded) | 8,828 | 139 | 12 | vkd3d |
| `007firstlight` | 007 First Light / 3768760 | 174.7 MB | 2 of 3 files | 37,188 | 1,168 | 0 | vkd3d |

**Provenance corrected 2026-10-08.** The `run_recorded` column above came from the directory rule replaced on 2026-10-07 (Steam's download inside `steamapprun_*/` was counted as local). After `tcc corpus reindex`: armoredcore6 3,197 graphics run-recorded (not 8,640), sottr **628** (its top-level `steamapp_pipeline_cache.foz`, previously called precache), onimusha 27,874 and 007firstlight 37,188 unchanged. Titles most affected elsewhere: kh3 83,288 → 5, eldenring 26,408 → 6, re6 1,318,299 → 35,057, helldivers2 390,517 → 7,272, peak 39,789 → 613; cs2 0 → 7,352. Current values live in each `data/corpus/<slug>/corpus.json`.

`armoredcore6` is no longer the couple-of-minutes capture recorded on 2026-09-08 (3,197 graphics then). `sottr`'s Steam-named `steam_pipeline_cache.foz` grew from 245 MB to 292 MB with still no `steamapprun_*` directory. Whether a native-runtime title records local play into that file, or Steam replaced its precache, is not established; it does not affect ARM1's static use of the pipelines. Archive: 22 titles, 31.47 GB, all current.

## What this arm can establish

Controlled compiler interventions on production inputs identify their **effect on emitted code and on ACO's model**; this is causal for code, not correlation. ARM1 cannot establish a runtime effect, a game's frame time, which pipeline mattered in a frame, or a physical hardware cause. Those need Track B (ARM2 timing) and, for scenes, frame evidence. A pooled percentage across titles is not a result: titles are reported separately and shaders inside one title are not independent samples.
