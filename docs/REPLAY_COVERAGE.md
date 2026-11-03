# Replay coverage — everything learned about recompiling the corpus

Written 2026-10-08/09 at the user's request ("gather everything about fixing the replay and write it as a file"). It records how the corpus is replayed, every failure found and how it was fixed, what is still lost and why, and what could still be recovered. Owners of the code are named in each section; their `CONTEXT.md` files hold the implementation detail.

## 1. What "coverage" means here

The corpus is every pipeline a game created, captured by Steam's Fossilize layer or downloaded by Steam as precache. ARM1 recompiles each one offline with `fossilize-replay-tcc` under a driver profile and reads RADV's per-executable statistics. Coverage is the share of the corpus that actually produced statistics.

| Term | Definition | Owner |
|---|---|---|
| payload pipeline | graphics, compute or ray-tracing entry with a body (`fossilize-list --size`, excluding "0 uncompressed bytes" whitelist entries and the "Total size" trailer) | `foz.payload_pipeline_hashes` |
| raw coverage | distinct replayed pipelines ÷ payload pipelines | `runner._measure_coverage` → `pipeline_coverage` |
| device-eligible | payload pipelines this GPU can build at all, proven from the database and `vulkaninfo` | `fozgraph.eligibility` |
| eligible coverage | replayed ÷ device-eligible; the experiment gate since 2026-10-07 (floor 0.90) | `eligible_coverage`, `coverage_status` |
| provenance | `run_recorded` (recorded by a launch on this machine) or `steam_precache` | `collect.classify`, `corpus.json` |

The user's goal for the replay is **raw coverage near 90% in every title**. Eligible coverage is the measure of replayer quality; raw coverage is the measure of how much of each game's corpus becomes data. Both are recorded in every manifest.

## 2. The pipeline end to end

1. **Capture.** Steam writes `fozpipelinesv6/` per game. Local recordings are `steamapp_pipeline_cache.foz` and raw `steamapprun_pipeline_cache.<hex>.<n>.foz`; Steam's download is `steam_pipeline_cache.foz`, at the top level **or inside** `steamapprun_pipeline_cache.<hex>/`. `tcc collect` archives them verified into `data/foz/<slug>/`.
2. **Merge.** `tcc corpus build` merges a title's files into `data/corpus/<slug>/corpus.foz` (content-addressed union) and writes `corpus.json` with the run-recorded hash set, computed before the merge erases file boundaries.
3. **Eligibility.** `fozgraph.eligibility` scans the merged database once (cs2, 5.5 GB: about 3.5 min with module capabilities) and caches `corpus.eligibility.csv` + `.json` beside it, keyed on size, mtime, scanner version and device limits.
4. **Replay.** `stats.run_profile` → `foz.replay_stats` runs `fossilize-replay-tcc --master-process --enable-pipeline-stats` with 15 threads and a 300 s per-pipeline timeout, under the profile's ICD and `RADV_DEBUG=nocache`, through `provenance.run_recorded`.
5. **Load.** `stats.load_stats_csv` (pandas C parser) turns the raw CSV into the tidy table, joining provenance by the replayed title.
6. **Gate.** The runner measures raw and eligible coverage per (title, arm); `review.gate_failures` rejects a run whose eligible coverage is under the floor. `tcc experiment coverage <id> --run <run>` recomputes eligible coverage read-only for older runs.

## 3. Failures found and how each was fixed

In order of discovery. Every replayer patch lives in `scripts/fossilize-patches/`, is applied to a clean copy of `lib/Fossilize` at `0968a978` by `scripts/build_fossilize_tcc.sh`, and installs `build/install/bin/fossilize-replay-tcc` with `build/fossilize-tcc/BUILD.json` (patch and binary hashes). The stock replayer is never modified.

| # | Symptom | Cause | Fix | Evidence |
|---|---|---|---|---|
| 1 | Sol Cesto replayed 211 of 1,820 graphics pipelines, silently | replayer intersects device features with the *recorded* ones; old captures lack descriptor-buffer features | patch **0001** promotes descriptor buffer when unrecorded | 410/410 shared executables identical to stock |
| 2 | onimusha 27,814 of 28,750 refused; SPIR-V 1.5/1.6 modules rejected | device built from the lowest-hash app record (Vulkan 1.1, no FSR) | patch **0002** promotes API version and FSR when unrecorded | RADV compile path reads neither |
| 3 | r6siege 0 rows: one RADV abort killed the replay | single process | `--master-process` (children restart past a crash/timeout) | — |
| 4 | one slow compile cost ~470 pipelines (007: 6,338 lost) | upstream masks every module of the culprit in restarted children | patch **0003** stops masking on restart | 007 recovered |
| 5 | 007 lost 8,498 replayed pipelines in runs ending at each restart | restarted child reopened its stats file with OverWrite | patch **0004** appends; `replay_stats` refuses stale fragments instead of deleting | contiguous losses vanished |
| 6 | restart cascades on vkd3d titles | 30 s per-pipeline timeout | timeout 300 s | — |
| 7 | cs2 at 12.1%: 14 layouts rejected, ~1.3 M pipelines lost | Source 2 sets MESH/TASK bits in every binding; recorded apps lack mesh features | patch **0005** promotes mesh/task when unrecorded | `mesh_shader_queries` is GFX10_3-only |
| 8 | A1.1 crashed after its 30-min null check | `payload_pipeline_hashes` treated `CompletedProcess` as text; the test mocked a string | use `.stdout`; test mocks the real type | — |
| 9 | armoredcore6/control rejected as "non-deterministic" | duplicate guard keyed on (hash, stage); ray tracing emits several executables per stage | collapse only exact repeats | — |
| 10 | every sweep row labelled precache | provenance looked up under the session game "corpus" | look up by replayed title | — |
| 11 | every denominator +1 | `Total size` trailer parsed as a pipeline named "Total" | regex that only matches payload lines | — |
| 12 | cs2 52.5%, sottr 54.7%, re6 77.4%, kh3 78.1% raw with ~99.7% of what the GPU can build | denominator counted pipelines no replayer can build here | `fozgraph` device-eligible denominator (§4) | no replayed pipeline ever classified ineligible |
| 13 | peak 84.7% raw, ~86% eligible | 4,529 modules declare `RawAccessChainsNV` (vkd3d emits it only on NVIDIA) | scanner v2 judges SPIR-V capabilities by the extension that provides them | peak 98.8% eligible |
| 14 | run-recorded counts wrong for most titles (kh3 83,288 → 5) | `collect.classify` called everything under `steamapprun_*/` local, including Steam's download | classify by the file's own basename; `tcc corpus reindex` | no local recording holds a D24 pipeline; the downloads hold 193k (re6) |
| 15 | D24 pipelines (re6 379k, cs2 309k, sottr 37k, kh3 15k, helldivers2 37k) never replayed | RDNA3 exposes no D24 format; the replayer refuses them | patch **0006** (opt-in) replays D24 as the aspect-equivalent D32 format | 78/78 cs2 twin pairs code-identical (§5) |
| 16 | 007firstlight 97.9% raw in the 10-09 run (100% before); nondeterministic | a child timed out on a thread that was not compiling, reported no progress, and the master abandoned its whole remaining range ("Cannot continue") — up to 1/15 of a title | patch **0007** retries the same range up to twice before giving up | `scripts/check_replayer_restart.sh`: child SIGSEGV'd at start — unpatched 2,741 of 5,367 rows, patched 5,367 with identical statistics; no effect without a death |

## 4. The device-eligibility classifier (`src/shader_extractor/fozgraph.py`)

A pipeline is ineligible only when the database or the device proves it cannot be built:

| Reason | Meaning |
|---|---|
| `missing-parent` | a linked library part or derivative base is not in the database (or is hash-only) |
| `missing-render-pass` / `missing-layout` / `missing-module` | a referenced object is absent or hash-only |
| `unsupported-format-render-pass` / `-dynamic-rendering` | a depth/stencil attachment format the device cannot attach (unless remapped, §5) |
| `unsupported-capability-module` | a shader module declares a judged capability whose extension the device does not expose |
| `via-library` | the pipeline links a part that is itself blocked |

The rule is one-sided: what cannot be proven unbuildable stays eligible and counts as loss. Only ten vendor-specific capabilities are judged (`CAPABILITY_EXTENSIONS`: float8, NV invocation reorder, NV raw access chains, NV cooperative-matrix-2); colour formats, device features and other extensions are never judged. Device limits come from `vulkaninfo` under the control arm's ICD (`device_limits`), recorded in the manifest's `replay_device`. The module parser decodes only the leading OpCapability/OpExtension section of each module's varint SPIR-V (at most 64 KB decompressed).

`fozgraph.subset(foz, out, hashes)` writes a self-contained database of chosen pipelines plus everything they reference, copied byte for byte. `fossilize-prune` cannot do this on library-based titles: it keeps every library pipeline (372k of cs2's 1.5 M). The subset tool is what made the patch-0006 proof a 600 KB, one-minute replay instead of a five-hour one.

## 5. Patch 0006 — the D24 remap, and why it is legitimate

RDNA3 has no D24 depth format (`vulkaninfo`: D16, D16S8, D32, D32S8, S8 only). Games that ran on NVIDIA recorded D24; on this GPU the same games create D32 (vkd3d-proton and DXVK substitute it; native titles choose it). cs2 shows both variants side by side: 359 D24S8 fragment-output libraries and 315 D32S8 ones.

**Patch.** With `FOSSILIZE_TCC_REMAP_D24=1`, the parser turns `D24_UNORM_S8_UINT` into `D32_SFLOAT_S8_UINT` and `X8_D24_UNORM_PACK32` into `D32_SFLOAT` in render-pass attachments and `VkPipelineRenderingCreateInfo`. Aspects are preserved (depth+stencil stays depth+stencil), which is the only property the Vulkan runtime derives from the format. Without the variable the binary behaves exactly as before.

**Why the code cannot change.** In the pinned Mesa (`6e3d805`) RADV's graphics pipeline reads the depth/stencil format only through `radv_pipeline_has_ds_attachments` (is there one at all) and the runtime only through whether the format has a stencil aspect. Neither differs between D24S8 and D32S8.

**Proof.** cs2 has 78 shader-bearing pipelines whose create-info is identical to another pipeline's except the depth/stencil format. `fozgraph.subset` extracted the 156 pipelines and their dependencies; the patched replayer compiled them:

| Check | Result |
|---|---|
| remap off: D24 members rejected, twins compiled | 78 rejected, 149 rows |
| remap on: everything compiled | 0 rejected, 298 rows |
| each D24 member vs its D32 twin, 27 statistics (VGPRs, SGPRs, code size, instructions, VOPD, latency, …) | **78/78 identical** |
| RADV's executable `Hash` column | **78/78 identical** |
| new binary with remap off vs the installed replayer | 149/149 rows identical (neutral) |

**What it adds.** Pipelines whose D32 twin is not in the corpus become new data: the code the game produces on this GPU. Where the twin is present (cs2: 134,684 of 302,081 D24-linked pipelines), the remapped pipeline duplicates it. Every remapped row is therefore flagged `format_remapped` in the observations (from `fozgraph`'s eligibility table), so analyses can include it, exclude it, or deduplicate by executable hash.

**Status (2026-10-09).** Installed: `fossilize-replay-tcc` with 0001–0006, binary `d7ca74f4…`, and `replay_remap_d24 = true`. The proof is a command now, run against the installed binary: `tcc corpus remap-check --game cs2` (owner `shader_extractor/remap_check.py`) passed 78/78 with no D24 member compiling when the remap is off; record `data/verification/d24-remap.cs2.d7ca74f471fa.json`. Any rebuilt replayer needs the check again. Guard: `foz.remap_d24_active` (config switch **and** 0006 in `BUILD.json`, otherwise an error).

## 6. Where each title stands

Raw and eligible coverage from A1.1 run `20261007-150554` (replayer with patches 0001–0005; cyberpunk2077, mechabellum and remnant2 still on their August corpora, since rebuilt). Projected raw ceiling with the remap = eligible-with-remap ÷ payload, before replay losses (which run 0–3%).

| Title | Payload | Raw | Eligible cov. | Raw ceiling now | Raw ceiling with remap | What still limits it |
|---|---:|---:|---:|---:|---:|---|
| 007firstlight | 38,356 | 100.0% | 100.0% | 100% | 100% | — |
| armoredcore6 | 8,688 | 99.5% | 99.7% | 99.9% | 99.9% | — |
| control | 774 | 99.7% | 99.7% | 100% | 100% | — |
| **cs2** | 1,527,003 | **52.5%** | 99.7% | 52.7% | **72.9%** | 414,124 linked pipelines missing their fragment-output library (§7) |
| cyberpunk2077 | 26,225 | 99.5% | 99.9% | 99.5% | 99.5% | 123 float8 modules |
| eldenring | 27,508 | 99.8% | 100.0% | 99.8% | 99.8% | — |
| guardians-galaxy | 1,866 | 100.0% | 100.0% | 100% | 100% | — |
| helldivers2 | 671,388 | 93.0% | 99.7% | 93.3% | 98.6% | 6,934 missing parents |
| kh3 | 83,366 | 78.1% | 99.0% | 78.9% | 96.7% | missing parents/modules |
| marvelrivals | 630,150 | 99.9% | 100.0% | 99.9% | ~99.9% | — |
| mechabellum | 27,482 | 96.5% | 98.4% | 98.0% | ~98% | — |
| metro-ee | 708,310 | 99.9% | 100.0% | 99.9% | 99.9% | — |
| onimusha | 28,749 | 100.0% | 100.0% | 100% | 100% | — |
| **peak** | 40,537 | **84.7%** | 98.8% | 85.8% | **85.8%** | 3,189 NVIDIA-only modules + 1,855 linking them (§7) |
| pragmata | 90,362 | 95.6% | 100.0% | 95.6% | 95.6% | 3,810 missing modules |
| r6siege | 121,321 | 99.3% | 99.3% | 100% | 100% | — |
| re6 | 1,700,930 | 77.4% | 99.9% | 77.4% | 99.5% | 7,101 missing modules |
| remnant2 | 13,126 → 43,595 | 100.0% | 100.0% | 99.5% (new corpus) | 99.5% | 218 missing modules |
| slaythespire2 | 2,814 | 100.0% | 100.0% | 100% | 100% | — |
| solcesto | 1,685 | 95.6% | 96.9% | 98.6% | ~99% | — |
| sottr | 81,659 | 54.7% | 100.0% | 54.7% | 98.4% | 1,264 missing layouts |
| wukong | 53,097 | 99.9% | 99.9% | 100% | 100% | — |

With patch 0006 installed, every title except **cs2** and **peak** is expected at or above 90% raw.

**Measured, A1.1 run `20261009-120625` (replayer 0001–0006, remap on, finished 2026-10-09 19:09, status RECORDED — no gate failure):**

| Raw coverage | Titles |
|---|---|
| 99–100% | armoredcore6 99.5, control 99.7, cyberpunk2077 99.4, eldenring 99.8, guardians-galaxy 100.0, marvelrivals 99.9, metro-ee 99.9, onimusha 100.0, r6siege 99.3, re6 **99.4** (was 77.4), remnant2 99.5, slaythespire2 100.0, wukong 99.9 |
| 95–99% | 007firstlight 97.9 (one abandoned range, §3 #16), helldivers2 **98.4** (was 93.0), kh3 **95.8** (was 78.1), mechabellum 97.2, pragmata 95.6, solcesto 96.1, sottr **98.4** (was 54.7) |
| below 90% | **cs2 72.7** (was 52.5; missing fragment-output libraries, §7), **peak 84.7** (NVIDIA-only modules, §7) |

Eligible coverage 96.8–100% for all 22. 20 of 22 titles are at or above 90% raw; the two below are bounded by data absent from this machine, not by the replay.

## 6b. Replay throughput and dispatch efficiency (2026-10-09)

`tcc experiment progress A1.1` (owner `src/experiment/progress.py`) reports, without touching the replay: a 2.5%-granularity bar for the run and the current title (pipelines counted from the children's live stats fragments against the eligibility table), the measured rate between samples, ETA, live children versus threads, timeouts/crash-restarts/abandoned ranges, and per finished title its throughput and **compile efficiency** = Σ RADV `PSO duration` (once per pipeline) ÷ (threads × wall time). `scripts/progress_logger.sh` appends a report every 10 minutes to `data/run-logs/progress.<exp>.<run>.txt` while the runner lives.

First reading (run `20261009-120625`, 15 threads, 14 titles):

| Title | Wall | Pipelines/s | Efficiency | Reading |
|---|---:|---:|---:|---|
| cs2 | 292 min | 63 | **34%** | dispatch waste: ~190 min of thread time not compiling |
| marvelrivals | 62 min | 171 | 98% | compile-bound |
| helldivers2 | 31 min | 353 | 84% | compile-bound |
| metro-ee | 22 min | 526 | 94% | compile-bound |
| 007firstlight | 14 min | 45 | 94% | compile-bound (heavy vkd3d shaders) |
| onimusha | 3.3 min | 146 | 94% | compile-bound |
| mechabellum / kh3 / peak | 0.8–2 min | 370–680 | 49–67% | fixed start-up cost of short titles |

Only cs2 is worth a dispatch rewrite; the slow vkd3d titles are compile-bound and a faster dispatch cannot help them. cs2 is the one graphics-pipeline-library title: the replayer compiles parent libraries before linked pipelines with a synchronisation between the phases, and master mode gives each child a fixed range, so each child probably recompiles the libraries its range links and waits at the phase barrier. To measure before rewriting: replay a `fozgraph.subset` of cs2 (linked pipelines plus their libraries) (a) as today, 15 single-threaded children; (b) one process with 15 threads; (c) ranges grouped by shared library set; compare wall time, efficiency and duplicated library compiles (the same library hash in several children's fragments), with identical statistics required.

## 7. The two titles that cannot reach 90% raw from the data on this machine

**cs2 — missing fragment-output libraries.** 413,554 of the 414,124 blocked pipelines lack only their fragment-output library part, and just **15 distinct** fragment-output libraries are missing (240 missing parents in total). A fragment-output part holds colour formats, blend state, sample count and depth format, which RADV uses to generate the fragment shader's exports, so it cannot be guessed. A search of all 1,174 `.foz` files on the machine (every Steam library's shadercache, replay caches, whitelists, the archive) found only 3 of the 240 hashes, as hash-only whitelist entries. Steam's download for cs2 simply lacks them. Ways they could appear: a Steam precache update for cs2, or playing cs2 on this machine (local recordings are complete, but they are AMD variants with different hashes, so they add pipelines rather than complete the existing ones).

**peak — NVIDIA-only shader modules.** `RawAccessChainsNV` (SPIR-V 5414) comes from `VK_NV_raw_access_chains`. Mesa's SPIR-V front end declares `OpRawAccessChainNV` in its headers but has no implementation, so RADV cannot compile these modules even with the replayer's filter removed. Rewriting them into ordinary access chains would produce a shader the game never runs on AMD (vkd3d-proton emits different SPIR-V there) and is rejected as fabrication. Playing peak on this machine would record the AMD variants locally.

**User decision (2026-10-09): accept the ceilings.** cs2 and peak stay in the corpus. For these two titles, data usability is judged by device-eligible coverage (cs2 99.7%, peak 98.8%), with raw coverage (72.7%, 84.7%) always reported beside it and the cause cited from this section. The 90% raw target applies to every other title, all of which meet it. Steam's current caches for both were checked against the archive the same day and are identical, so no newer data exists locally. Revisit if Steam ships new precache data or the titles are played more on this machine.

## 8. Options considered and rejected

| Option | Why not |
|---|---|
| Split a database per application | recovers nothing, loses every pipeline without an application link |
| Synthesize missing fragment-output libraries | invents state that changes generated code |
| Lower `OpRawAccessChainNV` / float8 in SPIR-V | produces shaders the game never runs on this GPU; float8 is GFX12-only in RADV |
| Count only remapped pipelines that have no twin | possible later in analysis via `format_remapped` + executable hash; the replay itself stays complete |
| Override a failed gate with feedback | forbidden by the result-use definition; a new run is the remedy |

## 9. Procedures and tools

**Resumable runs (2026-10-09).** The machine was shut down during two ten-hour censuses (10-07 21:41, two minutes after the sweep; 10-09 08:34, during cs2). `tcc experiment run <id> --resume <run_id>` continues an unfinished run in its own session, keeping completed (title, arm) pairs and the passed gates. It refuses when the replayer binary, Mesa commit, definition/profile hashes, device limits, games, arms or session differ, or when the gates had not finished. Retried pairs replay under `<label>.rN` so stale fragments are never merged, and a crash inside an observations append is repaired from the manifest's `pending_append` marker (`results.drop_rows`).

| Task | How |
|---|---|
| Rebuild the replayer (all patches in `scripts/fossilize-patches/`) | `bash scripts/build_fossilize_tcc.sh` — never while an experiment runs |
| Coverage of a recorded run, read-only | `tcc experiment coverage <id> --run <run>` |
| Re-label provenance after a classify change | `tcc corpus reindex [--game a,b]` (refuses when the archive changed: rebuild instead) |
| Rebuild stale corpora | `tcc corpus build --game a,b --force` |
| Why does the replayer reject X? | throwaway diagnostic build logging the `__LINE__` of every `return false` in `fossilize_feature_filter.cpp`; run single-process (master-mode children log quietly) |
| Small exact replay for a patch check | `fozgraph.subset(...)`, then the candidate binary from a separate build dir, compared against the installed one |
| Prove the D24 remap on the installed binary | `tcc corpus remap-check --game cs2` |
| Prove a replayer survives an early child death | `bash scripts/check_replayer_restart.sh [replayer]` (must PASS for the installed one) |
| Continue an interrupted run | `tcc experiment run A1.1 --resume <run_id>` |
| Watch a run: bars, rate, ETA, busy children, efficiency | `tcc experiment progress A1.1 [--run <id>]`; `setsid nohup bash scripts/progress_logger.sh A1.1 <run> <runner pid> 600 &` |
| Device limits | `fozgraph.device_limits(env, remap_d24=...)` |

## 10. Rules this work established

- A result that looks complete is not evidence of coverage; measure it against the corpus (#1, #12).
- Exclude from a denominator only what is proven unbuildable, from the database and the device; everything else counts as loss.
- Never invent pipeline state or rewrite shaders to raise coverage.
- Every replayer patch gets a neutrality check (shared output identical) before use; a substitution patch also needs a positive proof (twins).
- Never replace a binary or a provenance index under a running experiment.
- Provenance is decided by the file's own name, and checked against a device fact (no local D24).
- Measure parsing speed before choosing a library: without pyarrow, pandas `.str` methods were 4× slower than plain Python on 1.5 M lines.

## 11. Next steps

1. Done 2026-10-09: replayer rebuilt with 0001–0006, remap checked and enabled, A1.1 relaunched with it (session `20261009-090625_corpus_experiment-a1-1`, log `data/run-logs/A1.1-20261009-090625.log`). If the machine stops it, `tcc experiment run A1.1 --resume <run_id>`.
2. Done 2026-10-09 19:10: replayer rebuilt with 0001–0007 (binary `a1061f01`); `scripts/check_replayer_restart.sh` PASS and `tcc corpus remap-check --game cs2` 78/78 on it. Only 007firstlight had an abandoned range in the census; re-run alone on `a1061f01` (run `20261009-221213`, gates passed): **raw 100.0%**, eligible 100.0%, no abandoned range.
3. Report raw coverage both with and without `format_remapped` rows, and the twin-duplicate share per title.
4. cs2 and peak: ask the user whether to play them on this machine (local recordings) or accept their raw ceilings (≈73% and ≈86%) as documented limits.
5. pragmata (3,810 missing modules) and re6 (7,101): check whether the modules exist in other archived files or a newer Steam download before the next collect.
