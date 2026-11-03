# Domain — what is measured, how, and what the words mean

The mechanism, end to end. Per-package detail is in `src/**/CONTEXT.md`; project
rules are in [.rules/](.rules/README.md); live status is
[ONGOING.md](ONGOING.md); the work queue is [TODO.md](TODO.md).

## Framing

Measure how wave-size policy, VOPD formation and resource usage condition the
execution-time effect of controlled scheduling interventions on RX 7800 XT,
Navi 32, gfx1101. Historical generational reviews motivate the question;
this bench has no documented RDNA2 device. The active definitions and evidence
limits are in [.rules/METRICS.md](.rules/METRICS.md) and
[.rules/METHODOLOGY.md](.rules/METHODOLOGY.md).

Stack: Linux, Vulkan, Mesa RADV/ACO, with Steam/Proton inputs where applicable.

## Three measurements, one ledger

| | measures | deterministic | needs game |
|---|---|---|---|
| **M1 static** | what the compiler emitted (VGPR, VOPD, occupancy) | yes | no |
| **M3 shaderbench** | compute cost under defined synthetic inputs | controlled, noisy | no |
| **M2 game FPS** | what the player sees | no | yes |

The **ledger** is one row per (workload × compiler revision). Change the
compiler, re-run, read across: did a static win become a GPU win, and did it
survive into the frame? A static win with no frame win is still a finding — it
says the metric you optimised was not the bottleneck.

All three are built. M3's scope is limited by a measured result — see below.

## The Two Experimental Arms

Each arm now has its own document — plan, status and experiments:
**[docs/ARM1_CORPUS.md](docs/ARM1_CORPUS.md)** and
**[docs/ARM2_COMPILER.md](docs/ARM2_COMPILER.md)**. The summary below is the map;
those are the territory.

The research methodology operates along two complementary arms:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           THE TWO EXPERIMENTAL ARMS                         │
├──────────────────────────────────────┬──────────────────────────────────────┤
│ ARM 1: Production Game Corpus (.foz) │ ARM 2: Directed Microbenchmarking &  │
│                                      │        Compiler Architecture         │
├──────────────────────────────────────┼──────────────────────────────────────┤
│ • Workload: Real game SPIR-V from    │ • Workload: Authored GLSL/Vulkan     │
│   Fossilize .foz caches (18+ titles) │   microbenchmarks (shaderlab/)       │
│ • Metrics: M1 static, M2 in-game,    │ • Metrics: Isolated ALU latencies,   │
│   M3 shaderbench (native Vulkan)     │   stall cycle curves, occupancy steps│
│ • Focus: Production macro behavior,  │ • Focus: Isolating silicon limits    │
│   wave64 default impact, game ledger │   vs. compiler heuristic failures    │
│ • Surface: Driver flags, full corpus │ • Surface: ACO vs LLVM pass design,  │
│   mining, title-grouped regression   │   pre- vs post-RA, bank conflict math│
└──────────────────────────────────────┴──────────────────────────────────────┘
```

## Compiler scheduling background

RDNA3 retains hardware dependency handling and adds optional ALU timing hints.
VOPD encoding is wave32-only, but its presence alone does not establish throughput
or recoverable performance. RADV chooses subgroup size before backend generation,
and the pinned ACO VOPD pass operates after physical register allocation.

The former “three hardwalls” narrative mixed verified facts with unmeasured
causes. The source-checked statement is in [PREMISE](docs/PREMISE.md); the
mechanism experiments and LLVM version comparison are in [ARM2](docs/ARM2_COMPILER.md).
Do not transfer NVIDIA area estimates or later AMD ISA claims to this device.

## What a `.foz` is

A Fossilize database: tagged, content-addressed records of Vulkan object
creation. Steam's own Fossilize layer writes one for every Proton game, with no
instrumentation from us — **playing the game is the capture step**.

| tag | object | remnant2 | metro-ee |
|---:|---|---:|---:|
| 2 | descriptor set layout | 15 | 19 |
| 3 | pipeline layout | 165 | 102 |
| 4 | shader module (SPIR-V) | 12,307 | 44,647 |
| 5 | render pass | 0 (dynamic rendering) | 6 |
| 6 | graphics pipeline | 5,035 | 102,393 |
| 7 | compute pipeline | 8,088 | 213 |

**It contains** the SPIR-V, the full create-infos, descriptor set layouts,
pipeline layouts and render passes — everything needed to *create* a pipeline.

**It does not contain** draws, dispatches, resource contents, descriptor
bindings, push-constant values, or any scene/frame structure. It records
pipeline **creation**, never use.

Two consequences that constrain every claim:

1. A pipeline in the database was compiled at some point. It was **not**
   necessarily drawn. Establish scene use through frame capture or runtime profiling.
2. Pipeline creation collapses after first encounter. Three sequential runs of
   the same Metro EE benchmark created **63,699 → 2,526 → 1,178** graphics
   pipelines. By the time FPS is steady the hot shaders are already compiled and
   cached, so a "constant-FPS window" captures the leftovers, not the hot set.
   Scene hotness needs RenderDoc or SQTT; the `.foz` cannot answer it.

## The chain

```
play the game            Steam's Fossilize layer records into the shadercache
  ↓ tcc collect          copy out + sha256 verify, before Steam wipes it
  ↓ tcc collect --check  what would I lose by uninstalling? (exits 1 if at risk)
  ↓ tcc corpus build     merge every .foz for the game, keep provenance
  ↓ tcc stats run        replay under a driver → per-stage compiler stats
  ↓ tcc mine             rank offenders worth disassembling
  ↓ tcc compare          diff two compilers over identical input
```

### Replay recompiles; it does not execute

`fossilize-replay` hands the recorded SPIR-V and state back to RADV, which
**compiles it again** — SPIR-V → NIR → ACO → gfx1101 machine code. Nothing is
drawn, nothing is dispatched, no shader runs on the GPU.

Static code metrics should repeat under identical inputs and compiler conditions;
compile duration is noisy. M1 needs no running game and cannot establish a frame-time
improvement. Historical replay-rate examples are not current performance guarantees.

`--enable-pipeline-stats` makes the driver report on itself via
`VK_KHR_pipeline_executable_properties`: one CSV row per pipeline **executable**.
Preserve the complete executable name rather than collapsing it into a coarse stage.

### Merging is a union, not a concatenation

Content addressing means merging N databases deduplicates by construction.
Analysing one arbitrarily-chosen file discarded up to 52% of a game's data;
`tcc corpus build` merges all of them. Measured: cyberpunk2077 19,316 → 23,365
graphics pipelines (+21.0%), kh3 83,283 → 99,493 (+19.5%).

Merging erases the file boundary between `run_recorded` and `steam_precache`, so
the hash→provenance index is built **before** the merge and rejoined as a
`provenance` column.

### Three file classes, not interchangeable as evidence

- **`run_recorded`** (`steamapprun_*`) — capture-source classification associated
  with an application run; retain independent environment and run provenance.
- **`steam_precache`** — may be Steam's downloaded community cache. Shader
  material, never evidence of what ran here.
- **`whitelist`** — Valve's curated set.

Steam can download its pre-cache *mid-session* (observed: 142 MB landing during
a Metro EE run), which is why `delta()` reports `new` and `run_created`
separately and analysis uses `run_created`.

## Metrics vocabulary

From `fossilize-replay --enable-pipeline-stats`, all first-class columns:

- `vgprs`, `sgprs` — reported register counts; allocation rounding and active
  limiters determine whether reducing VGPR demand increases capacity.
- `max_waves` (raw: "Subgroups per SIMD") — wave32-equivalent capacity slots.
- `spilled_vgprs/sgprs` — spill counters; inspect the implementation and emitted
  code before interpreting where values were stored.
- `code_size`, `lds`, `scratch` — footprint.
- `subgroup_size` — **wave32 or wave64**. Load-bearing: VOPD is only emitted for
  wave32.
- ACO counters: `instructions`, `copies`, `branches`, `latency`,
  `inverse_throughput`, `vmem_clause`, `smem_clause`, `valu`, `salu`, `vmem`,
  `smem`, `vopd`.
- `vopd_ratio` = `vopd / valu`, derived in `compare.py`: encoded-instruction
  fraction, not pairing efficiency. Report counts and denominators together.
- `provenance` — `run_recorded` / `steam_precache`, joined from the corpus index.

From `fossilize-disasm --target isa`, parsed by `analysis/isa.py` (top-N offenders only):

- Three sections per file: NIR, ACO IR, and **Final Assembly** — the real RDNA3
  ISA with `s_`/`v_` mnemonics.
- `stall_ratio` = (`s_delay_alu` + `s_waitcnt`/`s_wait_*` + `s_nop`) / total.
  This is an instruction-density label in the current parser, not measured stalls.
  RDNA3 retains hardware dependency handling; `s_delay_alu` is optional for correctness.

Runtime: MangoHud frametime CSVs. The parser drops frames above 200 ms, which
can remove real stutters as well as menus/pauses. Retain raw data and define scene
boundaries independently. The reported 1% low uses `1000/p99(frametime)`;
it is not the mean of the slowest 1%. See [METRICS](.rules/METRICS.md).

## Metric 3 — shaderbench, and the scope limit SB-0 found

`shaderlab/harness/tcc-shaderbench` replays a corpus through Fossilize's
`StateCreatorInterface`, creates the real Vulkan objects, then supplies
everything the `.foz` never recorded — dummy descriptors, an arena buffer whose
device address is pattern-filled into every uniform slot, zeroed push constants
— and dispatches each compute shader with a fixed invocation budget, timed with
GPU timestamp queries.

**Historical SB-0 report, 2026-08-03; raw results not revalidated in this audit:**

| title | API | ran | outcome |
|---|---|---:|---|
| Remnant II | vkd3d-proton (DX12) | **0 of 8** | GPUVM fault, e.g. `0x800044800000`, `CLIENT_ID SQC (data)` |
| mechabellum | native Vulkan | **4 of 6** | cv 0.098%–0.263% |

The arena pointer-fill mitigation was insufficient for the tested translated D3D12
shaders. The recorded explanation is that those shaders read
raw 64-bit pointers out of constant buffers *and read their offsets from the
same buffers*. Filling every 8-byte word with the arena address makes the
pointer valid and the offset enormous, so `base + huge` lands outside the
allocation. Nothing distinguishes a pointer word from an index word, so no
single fill pattern satisfies both.

The initial candidate scope is native-Vulkan **compute**, with explicit input/output
validation. Neither the API label nor a completed dispatch proves correct execution.
The reported failures constrain this synthetic-resource harness, not every possible
way to isolate a translated shader. M1/M2 remain available for suitable D3D12 inputs.

Two further failure modes are recorded rather than hidden. RADV aborts outright
on SPIR-V capabilities it does not implement (`SpvCapabilityRawAccessChainsNV`),
which kills the whole batch process; and a GPU fault destroys the device, losing
every pipeline after it. So work runs **one process per batch** under
`core.gpuguard`, and a batch that dies is retried **one pipeline per process**
so a single poison shader costs one measurement instead of twenty-five. Every
hash always appears in the output with a status — `ok`, `unstable`,
`create_failed`, `no_dispatch`, `faulted`, `batch_died` — because a shrinking
denominator would otherwise look like an improvement.

Timing: the executor timestamps a batch and divides elapsed time by dispatch
iterations. The Python layer drops the slowest repetition by default and averages
the rest. Order alternation can reduce drift confounding but does not prove its
cancellation; one-sided trimming can bias relative effects too. Use untrimmed paired
results as primary under [METHODOLOGY](.rules/METHODOLOGY.md).

**Historical null report:** stock vs custom on Mechabellum, six stable shaders,
mean −0.186%, median −0.008%. Re-establish timing calibration for each new study;
identical compiler code does not require an exactly zero timing difference.

## The ledger

`data/ledger/ledger.csv` joins measurement summaries by workload and compiler label.
A revision label alone does not establish binary identity: retain source/dirty state,
build artifacts, complete profiles and session provenance for each comparison.

Read across a row:

- static win + GPU win + frame win → a real improvement, fully traced
- static win + no GPU win → the metric you optimised was not the cost
- static + GPU win + no frame win → investigate scene relevance, dilution and measurement precision

All three are publishable; the third is what a single metric would have called
a success. The matrix is sparse by design — a shader from a new game has no
history before its first run, and every comparison is a per-shader, within-run
pair, never an average across time.

## Research status

The live question and next command are in [currentResearch](docs/currentResearch.md).
ARM1 compares default policy, wave32 preference and wave32 without VOPD on one
frozen corpus first. ARM2 validates compute output/timing before any compiler patch.

The old Sol Cesto 300-stage observations used a different input from the recorded
E2.6 snapshot (410 ACO stages, four compute). They are historical static observations,
not measured timing gains. E2.6 joined only 110/410 stages; its coverage failure
precludes a whole-game ACO/LLVM conclusion. See [ARM1](docs/ARM1_CORPUS.md).

`max_waves` counts wave32-equivalent capacity in this RADV revision;
`inverse_throughput` is already wave64-normalized and is a compiler model.
[METRICS](.rules/METRICS.md) owns those definitions. No new GPU measurements
were made during the September 7 consolidation.

## The modification

`custom_mesa_layer/` is an 82-file overlay of ACO. `scripts/build_custom_aco.sh`
rsyncs it into `lib/mesa/` and builds into `build/install_custom/`.

**Currently zero files differ from stock** — verified by
`diff -rq custom_mesa_layer/src/amd/compiler lib/mesa/src/amd/compiler`. The two
`.so` files have different sha256 only because RADV bakes its install path in;
a hash difference does **not** prove a functional difference. The null A/B is
what proves they are functionally identical, and it passes: 17,725 joined rows,
19 metrics, zero deltas.

Driver selection is by ICD manifest: `system` (distro Mesa 25.2.8), `stock`
(`build/install`, reports Mesa 26.1.0-devel), `custom` (`build/install_custom`).
`config.profile_env()` is the single place `VK_ICD_FILENAMES`, `RADV_DEBUG` and
`MESA_SHADER_CACHE_DIR` are computed.

## Getting a modified compiler into a real game

Steam launches the game inside Proton inside pressure-vessel; you cannot pass it
environment variables from outside. So:

Launch options are set **once** per game to `bin/tcc-launch.sh %command%`.
Per-experiment state goes to `~/.tcc/armed.{json,env}` — under `$HOME` because
pressure-vessel mounts `$HOME` but not `/tmp`. The wrapper exports the variables,
logs the launch, and consumes the profile. One-shot by default plus a TTL: two
independent guards, because a contaminated A/B looks exactly like a real result.

Its contract: **never break a launch.** Every failure path ends in `exec "$@"`.

## The session model

Everything is session-scoped:
`data/sessions/<game>/<YYYYMMDD-HHMMSS>_<game>_<scene>/` with `session.json`
(schema-validated manifest, step log, **tool resolution**, **per-step
environment snapshot naming the ICD**) and `artifacts.json` (sha256 + a
`confidence` label of `exact`/`strong`/`weak`/`unresolved`).

## Honesty rules

- Exact pipeline hashes are the join key end to end. Heuristic linkage is
  labelled, never implied as exact.
- A/B runs are cache-clean: `RADV_DEBUG=nocache` + isolated
  `MESA_SHADER_CACHE_DIR`, enforced in `config.profile_env()`.
- `scene.foz` from `fossilize-prune --filter` is a **superset** — it retains
  ~77–87 unrelated pipelines regardless of what was requested. Never call it
  "the scene's pipelines"; filter the stats table by the hash list instead.
- Confirm which driver actually loaded before trusting a comparison. The
  recorded `env_snapshot` names the ICD; the version strings differ (26.1.0-devel
  local vs 25.2.8 system).
- Report failures with counts — replay timeouts, skipped RT pipelines, collapsed
  duplicate rows — never silently drop.
