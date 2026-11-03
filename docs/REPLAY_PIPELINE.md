# Replay pipeline — how it works, how it relates to compilers and profiles, and how to run it fast

Short and practical. The detailed history of every replay fix is in [REPLAY_COVERAGE.md](REPLAY_COVERAGE.md).

## 1. What the replay does, in one paragraph

A game records every graphics/compute pipeline it creates into Fossilize databases (`.foz`): the SPIR-V shaders plus all the state the driver needs. We merge each game's files into one corpus (`data/corpus/<game>/corpus.foz`). **Replay** feeds every pipeline of that corpus back into a Vulkan driver on this GPU, so the driver's shader compiler (ACO, inside RADV) compiles it again, and asks RADV for each compiled executable's statistics (VGPRs, VOPD count, instructions, code size, ...). Nothing is drawn; the GPU only provides the device. The output is one row per compiled executable, which is the raw material of every compiler comparison in this thesis.

```
game play ──► Steam/Fossilize .foz ──► tcc collect ──► data/foz/<game>/   (archive, verified)
                                             tcc corpus build ──► data/corpus/<game>/corpus.foz
                                                                   + corpus.json (provenance)
                                                                   + corpus.eligibility.csv (fozgraph)
tcc experiment run ─► per game, per profile ─► fossilize-replay-tcc ─► RADV (driver of the profile)
                                                                        └─ ACO compiles, reports stats
                    ─► stats CSV ─► observations.csv + manifest.json (gates, coverage, provenance)
```

## 2. Compilers and profiles

| Piece | What it is |
|---|---|
| **driver `stock`** | `build/install`: Mesa pinned at commit `6e3d805`, unmodified. The reference compiler. |
| **driver `custom`** | `build/install_custom`: the same Mesa with our ACO changes (`scripts/build_custom_aco.sh`). Where compiler patches are tested. |
| **driver `system`** | the distro's Mesa; only for comparison with what users run. |
| **profile** (`config/profiles/*.toml`) | a driver **plus** knobs: `RADV_DEBUG` (e.g. `llvm`), `RADV_PERFTEST` (e.g. `cswave32,pswave32,gewave32` = force wave32), and `[env]` such as `ACO_DEBUG=nosched-vopd` (turn off VOPD pairing). Each profile has a `[bite]` assertion proving its knob really changes the emitted code. |
| **experiment** (`config/experiments/*.toml`) | which profiles (arms), which games, which metrics, and the gates (bite, null, join, coverage). |

The replay never changes between profiles: same corpus, same replayer, same GPU. Only the compiler (driver binary + knobs) changes, so every difference in the statistics is the compiler's.

**Replayer.** `fossilize-replay-tcc` is upstream Fossilize plus seven patches (`scripts/fossilize-patches/`): promote unrecorded features (0001, 0002, 0005), keep work across child restarts (0003, 0004, 0007), and replay D24 depth formats as D32, which RDNA3 requires (0006, opt-in, proven code-identical). It is rebuilt by `scripts/build_fossilize_tcc.sh`, and two checks must pass on the installed binary: `tcc corpus remap-check --game cs2` and `scripts/check_replayer_restart.sh`.

## 3. Where the time goes (measured on the 2026-10-09 census, 22 games, 15 threads)

| | Census (`A1.1/20261009-120625`) |
|---|---|
| wall time | ~10 h (09:06 → 19:09, including ~30 min of gates) |
| pipelines replayed | 5,460,352 |
| executables compiled | 10,681,661 |
| **distinct executables** | **1,566,951** — 85% of compiles repeat code already compiled elsewhere |
| CPU compile time | 81.9 core-hours (5.5 h even at perfect 15-thread efficiency) |
| cs2 alone | 292 min at 34% efficiency: each master-mode child recompiles the library parts its range links (15 children played back 3.1 M pipelines for a 1.5 M title) |

Two facts follow. Dispatch alone cannot reach one hour: the compile work itself must shrink. And 85% of it is repetition our own `RADV_DEBUG=nocache` setting forced.

## 4. The fast pipeline

Four levers, each proven before use:

| Lever | What it does | Proof |
|---|---|---|
| **RADV shader cache per replay** (`replay_shader_cache = true`) | a fresh `MESA_SHADER_CACHE_DIR` per replay label instead of `nocache`: a shader compiled once is reused by every pipeline that has it; statistics are part of the cache key, so they come back with it. Fresh per label so profiles (whose `ACO_DEBUG`/`RADV_PERFTEST` knobs are not all in Mesa's cache key) and the two null-check replays never share binaries; deleted after the replay | sottr: 159,325/159,325 executables identical to the nocache census, 221 s vs 478 s |
| **Iteration set** (`tcc corpus iteration-set`, `tcc experiment run --iteration`) | per title, the greedy set of pipelines whose executables reach every distinct statistics signature, replayed through a hash-only whitelist (`--on-disk-replay-whitelist`, mask `pipeline`) | slaythespire2 644/644 distinct executables; cs2 204,662/204,665 |
| **Compile budget** (`--budget`, default 35,000 census core-seconds ≈ 45 min) | titles whose cover fits keep it whole; the rest are sampled down to a common cap (water-filling), deterministically in pipeline-hash order, with the sampled fraction recorded | 18 titles whole, cs2/re6/marvelrivals/helldivers2 capped at 4,398 core-s each; ~631k pipelines |
| **Single-process replay for library titles** (`replay_single_process_games = ["cs2"]`) and a larger module cache (`replay_module_cache_mb = 4096`) | cs2 compiles each library once inside one 15-thread process instead of once per child; the replayer's module cache stops evicting | cs2 iteration set 37.5 min single-process (no timeouts) vs a projected ~40 min with 11 timeouts in master mode |

Plus: the bite/null gates run on the cheapest title in iteration mode (they prove the harness, not a title) — the census spent ~30 min on 007firstlight's null check alone.

**Measured (run `A1.1/20261010-123950`, 2026-10-10):** 22 titles in **46 min 35 s** (09:39:50 → 10:26:25), against ~10 h for the full census — every gate passed, 96.0–100% of each iteration set replayed, 15 threads throughout. Titles whose whole cover was kept reproduce the census's distinct executables exactly: sottr 12,645/12,645, cyberpunk2077 7,584/7,584, slaythespire2 644/644.

**What an iteration batch is for.** Fast compiler comparisons over every distinct executable the census found (or a budgeted sample of them). Weighting to the full corpus uses the recorded sampling; a claim about the full corpus is confirmed on a full run, which keeps the cache and single-process gains too.

## 5. How to run

```bash
# once per census (or after corpora change): build the iteration sets
tcc corpus iteration-set --from A1.1/<finished census run> [--budget 35000]

# fast batch, 22 titles, any experiment definition (arms = profiles)
setsid nohup tcc experiment run <EXP> --iteration > data/run-logs/<EXP>-iter.log 2>&1 &
setsid nohup bash scripts/progress_logger.sh <EXP> <run_id> <runner pid> 600 &
tcc experiment progress <EXP>          # bars, rate, ETA, busy children, efficiency

# interrupted (machine shut down)? continue the same run:
tcc experiment run <EXP> --resume <run_id> [--iteration]
```

Rules that keep the machine stable: `replay_threads = 15` (one thread always free), nothing CPU-heavy alongside a replay, at least 20 GB free disk (the per-replay shader cache is deleted after each title).

## 6. Extending it

* **A new game:** play it, `tcc collect --game <g>`, `tcc corpus build --game <g>`, then a full census once, then `tcc corpus iteration-set --from <census>` to give it an iteration set.
* **A new compiler change:** build it into `build/install_custom`, add a profile with `driver = "custom"` and a `[bite]` block, `tcc profile audit <profile>`, then run an iteration batch with that profile as an arm.
* **A new metric:** RADV already reports it in the raw CSV; add the column to `stats._classify_column` and the experiment's `metrics`.
* **A new replay fix:** write the patch in `scripts/fossilize-patches/`, build it in a separate directory, prove it (neutral when off, exact when on) before `scripts/build_fossilize_tcc.sh` installs it, never while a run uses the replayer.
