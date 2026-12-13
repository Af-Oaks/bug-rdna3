# `analysis/` — turning compiler output into defensible numbers

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/analysis/` updates this file in
> the same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists

This is **Metric 1: what the compiler emitted**. It needs no game running; repeatability must still be checked on the frozen input and build. Identical reported counters do not imply identical code or runtime.

The data source is `fossilize-replay --enable-pipeline-stats`, which reports the
driver's own per-stage figures — VGPRs, SGPRs, spills, code size, waves per SIMD
— plus ACO's extras: VOPD, VALU/SALU/VMEM/SMEM counts, latency, pre-scheduling
pressure. The driver already knows all of this. The earlier approach of parsing
multi-GB `RADV_DEBUG=shaders` text dumps is abandoned and must not come back.

## The files

### `stats.py` — replay, parse, save

Runs the replayer under a driver profile (`system`/`stock`/`custom` map to
`baseline`/`stock`/`custom` profiles), then parses the CSV into a tidy table at
`<session>/stats/stats.<driver>.csv`. One row per pipeline **stage**, not per
pipeline — a graphics pipeline contributes a vertex row and a fragment row.

`_classify_column()` is the interesting part and its tolerance is deliberate:
columns are matched by *substring*, so a Fossilize version that renames a header
degrades into the `extra` JSON column instead of breaking the parse. Two ordering
rules inside it are load-bearing, and one of them was a real bug caught during
verification: `Driver pipeline hash` contains the substring `pipeline hash`, so
it must be tested first, or every row's `pipeline_hash` silently becomes the
driver's internal `0x`-prefixed hash and joins against `fossilize-list` output
fail. Likewise `Pre-Sched VGPRs` contains `vgpr` and must be excluded before the
VGPR check, or scheduling-time pressure gets recorded as final register usage.

`subgroup_size` (wave32 vs wave64) is promoted deliberately rather than left in
`extra`: VOPD is only emitted for wave32, so it is the strongest covariate for
dual-issue and neither `compare.py` nor `mine.py` can see inside the `extra`
blob. Each row also carries `provenance` (`run_recorded` / `steam_precache`),
joined from the corpus index — merging every `.foz` for a game buys coverage but
erases the file boundary that distinguished them, so it is reattached here.

**Replay speed options (2026-10-10).** `run_profile` honours `replay_shader_cache` (a fresh
`MESA_SHADER_CACHE_DIR` per label instead of `nocache`, deleted afterwards; proven
stat-identical on sottr), `replay_module_cache_mb` (`--shader-cache-size`) and
`replay_single_process_games` (one multithreaded process for library titles like cs2), and
passes an iteration whitelist through to `foz.replay_stats`. See docs/REPLAY_PIPELINE.md.

**Parsing is vectorized (2026-10-07).** cs2 alone yields over a million stage
rows, so the loader is pandas end to end: one C-engine `read_csv` with the
identifier columns forced to `str` and every numeric column parsed natively,
provenance mapped through `foz.normalize_hash_series`, the unclassified columns
serialized to `extra` in one `to_json(lines=True)` call, and exact repeats
dropped with `DataFrame.duplicated`. Only columns the C parser left as text fall
back to the per-value `_coerce`. It produced byte-identical tables to the old
per-row loader on cyberpunk2077 (49,286 rows) and cs2 (265,025 rows) and is
3.5–3.7x faster. A short row is refused (`StatsError`) rather than padded with NaN.
Exact repeats (a restarted replay child writing the same executable twice) are
collapsed; two different rows for one `(pipeline_hash, stage)` are kept, because
ray-tracing pipelines legitimately emit several executables of the same stage.

### `mix.py` — what each title's code is made of (2026-10-10)

Per title and stage, from census tidy tables: VALU/SALU/VMEM/SMEM/branch/copy shares of
instructions (ratios of sums), wave64 and VOPD shares, register pressure, occupancy
(`max_waves`, share under 8), spills, scratch, LDS, and ACO's own latency/throughput model
per instruction. Two weightings: `prevalence` (every compiled executable) and `distinct`
(identical statistics collapse). `contrast()` compares a low-uplift group with a
high-uplift group for the uplift dissection. Static: what was emitted, not what ran.

### `isa_mix.py` — the VALU split RADV's counters cannot see (2026-10-10)

RADV counts VALU as one number; RDNA3 only doubled **32-bit float** VALU issue. This
classifies every final-ISA instruction of a sampled set of pipelines into f32, integer/bitwise,
transcendental, conversion, move/select, compare, packed/16-bit, dot/WMMA, image, buffer/global,
LDS, scalar, branch, wait/delay and VOPD (encoding suffixes `_e32/_e64/_dpp` stripped first).
`sample_title()` replays a seeded per-title sample through a hash-only whitelist with
`RADV_DEBUG=asm` on **one** thread (parallel dumps interleave) and parses the dump; upstream
`fossilize-disasm` segfaults on cyberpunk2077 and writes nothing until it ends, so it is not used.

### `isa_structure.py` — how each shader is organized (2026-10-10)

Per shader of the same `RADV_DEBUG=asm` dump: basic blocks (`BBn:`), branches and
which go backward (loops), `s_cbranch_execz` and exec writes (divergence handling),
`s_waitcnt` by counter and full `vmcnt(0)` drains, `s_clause`, `s_delay_alu` by
dependency kind, VMEM/SMEM loads, interpolation, lane moves, DPP, VOPD, exports, the
`isa_mix` classes, and the **load-to-use distance** (instructions from each VMEM load
to the first wait on vmcnt). `per100()` adds densities per the shader's own length.
`sample_structure()` samples and replays exactly like `isa_mix.sample_title`. Every
count is static (a loop body counts once); every column exists in every row
(`COUNTS`), so titles concatenate.
As of 2026-11-03 `features()` expands RADV repeated-instruction markers before
counting instructions, classes and load-to-wait distances, and rejects malformed
markers. The older `n1000` CSVs were produced before this correction; their
original dumps were discarded, so the size of any effect on those tables is not
established. `isa_mix` has separate parsing paths that do not yet expand markers.
`isa_repeat_audit.py` freezes a seeded sample and records a one-thread stock replay,
retains its listing and compares old versus repeat-aware counts on the same rows;
parsing is capped at 128 MiB and the underlying replay log scan streams. Pilot
Control/Cyberpunk/Elden Ring compute multisets reproduced the old count pairs;
row identity and missing-stage bias remain unresolved.
`loop_pointer_loads` (2026-10-26, Track A3) counts `s_load*` pointer/descriptor loads (not
`s_buffer_load` data) in blocks between a backward branch's target and the branch: invariant
descriptor loads that `nir_opt_licm` left in a top-tested loop body. Tables written before that
date lack the column. The stock vs `stock-licm` census is in
`data/analysis/isa_structure/loop_reload/` with the script that wrote it.

### `weakspot_join.py` — Track A weak spots in replayed pipelines (2026-10-27)

Join prep for docs/plans/REPLAY_MICROBENCH_GOAL.md. For one replay directory, it disassembles
every distinct RGP code object with llvm-objdump and tags each `pipelines.csv` stage, joined by
(pipeline_hash, entry_point), with:
- `loop_pointer_loads` and `top_tested_loops` (A3);
- `s_waitcnt_depctr` waits decoded by field (`va_vcc` in wave64 is MB-023's lane-mask wait);
- `at_allocation_step` (MB-021's squeeze candidates; a candidate only).

`summarize()` gives stage counts and the share of recorded commands per signature. Commands are
draws + dispatches, never time. Results and the script that wrote them are in
`data/analysis/weakspot_join/`.

### `mine.py` — who are the worst offenders

`score = z(vgprs) + z(-max_waves) + z(code_size) + 3·z(spilled_vgprs)`

Z-scored per **(driver, stage)**. Stage because a compute shader's code-size
distribution has nothing to say about a fragment shader's; driver because the
pooled default concatenates every `stats.*.csv` in the session, and without it
each shader would be z-scored against a population containing its own duplicate.
Spills carry triple weight because a spill is qualitatively different from high
register usage — the compiler ran out and went to memory.

Its purpose is to pick the top-N shaders worth disassembling. Full ISA parsing
of every pipeline is not affordable; ranked offenders make it affordable.

### `chart.py` — re-score without re-running

The offender score is a hypothesis, not a measurement, and baking it into a
static image would freeze an uncalibrated guess into every figure. So the page
ships the raw rows and recomputes z-scores in the browser: move a weight, add
`vopd` or any other counter as a term, regroup, and the ranking updates. A
replay costs ~70 s per driver and the data does not change — only the question
does.

Everything is inlined (no CDN, no fetch), the diverging stacked bars show *why*
each shader scores where it does, and the methodology plus the "this is not a
severity measure" disclaimer are rendered on the page rather than in a footnote.
Verified against `mine.py`: identical top-3 ranking to four decimal places.

### `isa.py` — the machine code, not the driver's self-report

Everything else in this package is RADV describing its own output. `isa.py`
reads the instructions. It parses **only** the `Final Assembly` section of
`fossilize-disasm --target isa` and raises if it is absent — counting mnemonics
out of the NIR or ACO IR sections would produce plausible numbers that mean
nothing.

`stall_ratio` is the hypothesis-1 signal: RDNA3 removed the hardware interlocks
RDNA2 used for VALU hazards, so ACO must emit `s_delay_alu`, which computes
nothing. Verified on a real Remnant II compute shader — 142 `s_delay_alu`,
matching an independent grep, with the wait distances decoded — giving a
**12.85% stall ratio** for that shader.

**A count is not a cost**, and the module says so in its own output: an
`s_delay_alu` on a path already stalled on memory is free. That caveat is
written into `isa_diff.*.json` so it travels with the number.

### `pairing.py` — the counterfactual: *why* did a pair not form

Everything above counts what the compiler emitted. This counts what it did
**not**, and attributes each miss to a rule.

`isa.py` reads mnemonics; this reads operands. It re-implements ACO's own
legality test — `get_vopd_info`, `is_vopd_compatible`, `are_src_banks_compatible`
from `aco_scheduler_ilp.cpp` — over the physical register numbers in the Final
Assembly, and for every adjacent independent VOPD-eligible pair reports whether
it paired and, if not, which rule stopped it: destination parity, a literal
conflict, both operations being OPY-only, or a source **(port, bank)** collision.

That last one is the point. Arm 2's central claim is that ACO allocates
registers with no knowledge of VOPD, so pairs lost to bank conflicts are lost by
accident rather than by decision. That is a structural argument about code, and
its own "known problems" section admits it has no magnitude. This module is the
magnitude, and it needs no compiler patch — the disassembly already exists.

**Two things it found immediately, on one Sol Cesto shader pair**, both of which
change what to expect from the bank-conflict hypothesis:

- Six consecutive `v_fmamk_f32` were ineligible for a reason that has nothing to
  do with banks: **an instruction may not use both an SGPR and a literal**
  (`aco_scheduler_ilp.cpp:211-212`). Multiplying a uniform by a constant is
  ubiquitous in shader code and is structurally excluded from dual-issue.
- Sixteen `v_mul_f32_e64` were ineligible because they read **two** SGPRs, which
  forces VOP3 encoding, and ACO only considers VOP1/VOP2. Uniform-by-uniform
  arithmetic cannot dual-issue at all.

Neither is a compiler failure. Both are ISA constraints that a bank-aware
allocator could not recover — so they lower the ceiling on what §2.1 of
ARM2_COMPILER can be worth, before any patch is written. Finding that out from a
static analysis rather than from a semester of compiler work is the whole
argument for building this first.

**The scope is deliberately narrow: adjacent pairs only.** Proving ACO *could*
have paired two instructions further apart would mean re-deriving its 16-node
window and its dependence graph, and being wrong there would inflate the
headline. So every "lost" number is a **lower bound**, and `summarize()` writes
that caveat into its own output so it cannot be quoted without it.

### `compare.py` — the A/B, and the null verdict

Joins two stats tables on `(pipeline_hash, stage)` and diffs every shared
numeric column. Both sides replayed byte-identical input, so every difference is
attributable to the compiler.

The first result that mattered was not a finding — it was a **zero**. Stock
versus custom, with the custom ACO overlay still unmodified, must come out
`identical`. That zero is what licenses trusting any later non-zero: it proves
capture → replay → parse → join → aggregate is sound before the compiler ever
diverges. It passed on 2026-07-28: 17,719 joined rows, all 18 metrics at zero
delta, with strace confirming the two ICDs loaded genuinely different binaries
rather than silently falling back to the same one.

Direction is explicit, not assumed, and has three cases rather than two:
`LOWER_IS_BETTER` for cost metrics, `HIGHER_IS_BETTER` for occupancy and
`vopd_ratio`, and `NEUTRAL` for `subgroup_size` — where a *change* is the signal
and neither direction is "better". VOPD is compared as a **ratio to VALU**, never
as a raw count, because a raw count rises when a shader merely gets bigger. When
wave size moves the report prints a dedicated warning, since VOPD only exists on
wave32 and any ratio movement must be read against that first.

Duplicate `(hash, stage)` rows are collapsed to force a 1:1 join, and the count
is **reported** — if the two sides collapse different amounts the comparison is
not like-for-like, and that has to be visible.

### `rgp.py`, `gfxr_frames.py`, `replay_inventory.py` — what a replayed scene ran (2026-10-25)

The replay-first decision (docs/plans/REPLAY_MICROBENCH_GOAL.md) needs to know which
pipelines a recorded scene actually runs and what the compiler made of them.

- `rgp.py` reads the RGP files RADV writes during a replay. It parses the chunk table,
  one ELF per live pipeline (code plus PAL metadata: VGPR/SGPR, LDS, scratch, wave
  size), the PSO-correlation names, the per-submission GPU timestamps and the
  counters-over-time table (cache hits, LDS bank conflicts, memory busy).
  Instruction counts come from `llvm-objdump --mcpu=gfx1101` and reuse
  `isa.classify`, plus extra families: transcendental, barrier, lane exchange,
  lane read, VMEM load/store, atomic, sample, clause. **The SQTT stream is not
  decoded**: no GFX11 decoder exists here, so there is no per-draw GPU time.
- `gfxr_frames.py` streams `gfxrecon-convert` JSONL and never writes it to disk. It
  records pipeline creation and destruction in file order (library-linked
  pipelines take their libraries' stages) and counts binds, draws and dispatches
  per handle. A command buffer's commands count in the frame where it is
  submitted, not where it was recorded.
- `join_rgp` maps recording handles to RGP code objects **by position**, because
  RADV's identifiers (pointers, internal hashes) appear nowhere in the
  recording. It accepts the join only on full element-by-element agreement of
  kind and stage set. Three adjustments are made, each from a measured case:
  - driver meta pipelines are set aside, named `radv-internal` by perf-build
    patch 0005 (AC6: 28 of 3,302);
  - consecutive ray-tracing records are collapsed into one pipeline;
  - a vertex shader merged into hull or geometry is not compared.
- `replay_inventory.py` caches the scan beside the recording
  (`<recording>.scan.json`, keyed by recording size and mtime, converter hash and
  scanner hash). It writes per pipeline stage (`pipelines.csv`) and per capture
  (`inventory.json`): join verdict, draws and dispatches, GPU busy time (the union
  of submission intervals), and counter means. `compare` gives B/A for two
  replays of one recording, with command-weighted code ratios, wave and capacity
  changes, busy-time ratios and the frame-window ledger.

Weights are recorded commands, never time.

## What this package is currently missing

`hazards.py` (the RAW-dependency DAG, for theoretical stall cycles where
scheduled distance is below instruction latency) is designed and not written.
The formula is recoverable from `git show a7f0d75:_attic/prototypes/hazards.py`;
it used `networkx`, which is no longer a declared dependency.

Also missing: the statistics layer METHODOLOGY promises. With 18 metrics across
22 games, uncorrected p-values will manufacture findings. Benjamini-Hochberg FDR
across the metric family and clustered inference for shaders nested in titles
are both specified in the docs and implemented nowhere.

## Ground rules a future change must not break

- A/B replays always run with `nocache` and an isolated shader cache. That is
  enforced centrally in `config.profile_env()` — do not build environments here.
- Unrecognised CSV columns go to `extra`, never get dropped.
- A verdict is a summary, not a conclusion. `net-improvement` means the counts
  moved; it does not mean the frame got faster. Only Metric 2 can say that.

## Known problems, costs, and things I would flag

- **Replay inventory frame mapping is assumed, not proven per capture.** RGP labels
  its queue events with RADV's frame counter, and the inventory maps it to
  gfxrecon-convert frame `frame_index - 1` (the vkcube self-test offset).
  Submission counts cannot confirm it: neighbouring frames differ by only 1–3
  command buffers, and the capture window spans two presents. Neighbouring
  frames' draw counts are nearly equal, so the weights barely move under a
  one-frame shift.
- **The position join depends on the replayer creating nothing through the API.**
  Driver meta pipelines are named by patch 0005. An unnamed extra creation would
  make the join refuse, never mis-map.

1. **The offender-score weights are a judgement call with no calibration.** The
   `3×` on spills and the equal weighting of the other three terms are
   reasonable priors, not measured. Nothing has yet checked whether high-score
   shaders correlate with anything Metric 2 sees. Until that check exists, the
   score ranks candidates for inspection and must not be described as a severity
   measure. This is the one to fix with data, not code.
2. **Static population and runtime conclusions are separate.** The current raw Sol Cesto A/B/C result covers 410 emitted executables; it is not full requested-corpus coverage or measured performance. See the September 8 review.
3. **`vopd_ratio` is an encoded fraction.** `D/VALU` does not measure the fraction of all legally pairable opportunities captured; use the shared metrics definition.
4. **`mine.py` writes the full ranked table to `offenders.csv` every run**,
   which for the merged corpus is 17k+ rows — the top-N is only what gets
   returned for display. Harmless, but the file name implies a shortlist.
5. **`isa.py` covers only what was disassembled.** Disassembly is per-shader and
   slow, so it runs on the top-N offenders — which means ISA metrics describe a
   biased sample by construction (the worst shaders), never the corpus. Say
   "of the 25 ranked offenders" wherever those numbers appear.
6. **`chart.py` embeds the whole table in the HTML** — 2.1 MB for 17,736 rows.
   Fine locally; it is not something to attach to an email, and above ~20,000
   rows it truncates to the worst-scoring rows rather than the first N.

## September 8 parser correction

`stats.load_stats_csv()` reads hash fields and executable names as strings (`_is_text_column`) before numeric conversion. `stats.read_stats_table()` owns string-preserving tidy reloads, used by session loading, comparison and experiment readers. This prevents scientific-notation-looking and leading-zero identifiers from changing across serialization.

`isa.py` now recognizes image/global/flat/scratch/tbuffer/buffer/LDS/export families in its mnemonic denominator. These remain static counts of the selected final assembly, not execution frequencies or stall costs. The separate P2 decoder is a research tool, not an integrated hint optimizer. Its incomplete proposed metric patch was not adopted.

## `drawtime.py` — per-draw GPU time from the drawtime layer (join tooling T1, 2026-11-04)

Reads `src/layer` output (`meta.json`, `pipelines.jsonl`, binary `events.bin`). `attribute()` gives
each action an **increment** `t1 − max(t0, previous t1)` per queue: increments sum to the busy span,
so they are the per-draw cost used for shares (a span `t1 − t0` double-counts overlap; `t0 = 0` means
no top-of-pipe was written and the start is the previous end). `per_pipeline()` aggregates over
frames; `join()` attaches `pipelines.csv` columns by the RADV **Driver pipeline hash** (= RGP
`api_pso_hash` = inventory `pipeline_hash`) and reports the join rate by events and by time;
`write()` saves `drawtime_pipelines.csv`, `drawtime_events.csv`, `drawtime_summary.json` next to the
layer output. Validation and limits: [src/layer/CONTEXT.md](../layer/CONTEXT.md).

## `costmodel.py` — static cost model from the measured latency tables (join tooling T2, 2026-11-04)

Reads one shader's ACO assembly (runner `*.ir2.txt`, a `RADV_DEBUG=asm` dump body, or a drawtime
`isa/*.txt`) and simulates one wave issuing in order: each instruction waits for its sources;
result latencies come from `costmodel_ops.json` (generated by `scripts/build_costmodel_ops.py` from
the MB-060/061 tables, each rule naming its source row; MB-063 floor, VMEM levels, fitted branch
cost and named gaps included). Loops (a branch to its own or an earlier block) get a steady-state
cycles per iteration from three simulated passes with the taken back-edge's fetch redirect
(38 cycles, fitted on the MB-060/061/064 per-pass intercepts). `exposed()` turns a critical path
into per-wave cost at W waves (latency / W down to the issue cost or the measured VMEM floor).
`tcc isa costmodel --file|--dump`. Validation (`scripts/validate_costmodel.py`, `tests/test_costmodel.py`):
known answers 200/203 MB-060/061 ladder-slots within 5% (the wave64 conversion pair is the named
gap); MB-036u/037u serial/independent ratios within 10% out of sample; unknown opcodes 0.00–0.85%
of the worst-title samples; Spearman 0.27 against per-pipeline time in the AC6 replay (report:
per-wave static cost ignores invocation counts). Limits: one wave, no occupancy unless `exposed()`
is applied, loads at one assumed cache level, no divergence or trip counts.

## `replay_counters.py` — hardware counters on replays (join tooling T4, 2026-11-04)

Two sources. (1) The drawtime layer's counter mode (`tcc capture drawtime --counters <group>
[--counters-scope draw]`): one `VK_KHR_performance_query` query per primary command buffer or per
action; the layer splits counters into one-pass groups (`counters.json`) because a replay submits
each command buffer once, and `join_groups()` joins runs of different groups on (frame, queue,
submit, cb, scope, seq), refusing runs whose keys differ. `per_pipeline()` sums additive counters
and weights ratios by GPU-active cycles. On gfx1101 with this RADV the SQ counters (waves,
instructions, VALU/SALU busy) read 0 — RADV programs SQ with GFX10 selects, GFX11 counts in SQ_WGP —
so the functional set is GPU-active cycles, VRAM read/write bytes and L0/L1/L2 hit ratios.
(2) `spm_by_submission()` attributes an RGP capture's derived SPM samples to its command-buffer
executions (queue events, same GPU tick clock); sums partition the totals exactly. Validation
`scripts/validate_counters.py` (records in `data/counters_validation/`).

## Instruction inventory (2026-11-09)

`instruction_inventory.py` streams recorded, single-thread ACO assembly logs and expands
repeat markers and VOPD halves without retaining each occurrence. It preserves invalid
instruction markers and fails on malformed or incomplete shader bodies. `inventory()`
uses pandas to build a multiset with one `(game, mnemonic)` row, game-relative and pooled
percentages, plus conservative measured-mnemonic versus family/proxy evidence labels.
`scripts/update_instruction_inventory.py` consumes the explicit input list and writes a
fresh immutable snapshot; [the report](../../docs/findings/instruction-coverage/MULTISET.md)
names scope, provenance and use. A successful `tcc corpus build` creates a hash-bound
`waiting_for_recorded_isa` request; building SPIR-V does not itself supply ISA and does
not launch a replay. `tests/test_instruction_inventory.py` checks markers, pairs, unknowns,
percentages, fresh snapshots and request creation. No full-corpus automation is claimed.

## Known problems, costs, and things I would flag

Existing inputs are samples and some replay coverage is incomplete; static frequency is
not runtime frequency. Onimusha's replay exceeded the existing audit's size limit, so its
streamed snapshot is provisional. The corpus-build request does not yet automatically
run, validate and ingest a complete replay. Mnemonic matching ignores encoding suffixes
and does not establish operand, cache, wave-size or twin qualification.

## Replay instruction inventory and Fossilize job identity (2026-11-09)

`replay_instruction_inventory.py` joins drawtime action pipeline IDs to their recorded
per-executable ISA and emits separate static and command-weighted mnemonic distributions,
missing-executable coverage, and hashes for the original ordered listings. Its command
weight is not dynamic instruction execution. `scripts/replay_instruction_inventory.py`
creates immutable snapshots. `foz_compile_index.py` content-addresses a `.foz`, replayer,
actual driver library, profile, device/environment and pipeline selection; it indexes
only separately validated sample/batch coverage, checks retained artifact hashes and can
remove only explicitly created, marked job staging after a receipt. The index is not a
Fossilize runner or full-corpus automation. Fixtures check counts, coverage and cleanup.
[Replay result and limits](../../docs/findings/instruction-coverage/REPLAY_MULTISET.md).

## Known problems, costs, and things I would flag

The pipeline-ID join covers recorded actions, not shader invocations, executed branches
or loop trips. Full `.foz` processing and automatic receipt creation still need a bounded
runner with pipeline identity accounting; no real full-corpus receipt has been produced.

## Already compiled batch ingestion and automatic replay CSV (2026-11-09)

`compiled_instruction_inventory.py` connects checked existing Fossilize output to the
static table through `tcc isa inventory-ingest`. It checks assembly/stats hashes against
the supplied compilation receipt, exact string pipeline IDs and body/row denominators.
The existing FOZ index hashes compiler, replayer, corpus, profile, selection, environment
and reader; ingestion keeps compressed ordered assembly and coverage outside marked
scratch. Repeats reuse verified counts, overlapping batches fail, and an explicit game
replacement selects a changed compilation epoch. Pandas builds immutable per-game and
aggregate snapshots; a locked, atomic pointer selects the active snapshot. Cleanup runs
only after publication. Historical samples lacking the context remain unindexed.

`instruction_inventory.measured_map()` now owns name-level evidence classification for
both production paths and the older scripts. New `capture drawtime --isa` reports feed
the separate replay distribution automatically. `capture instruction-inventory` processes
an existing scene offline and records its artifacts. It retains ordered listing hashes
and coverage, adds a command-weighted top ten, and reuses a content-addressed snapshot.
The retained AC6 scene was processed via this CLI: 203 active pipelines, 391 ISA files,
zero missing expected files. No new scene GPU replay ran. A fresh SOTTR compiler pilot
processed one pipeline / two emitted bodies, published 406 operations in 83 mnemonic
rows and removed its marked scratch; a repeat invocation compiled zero batches.
`foz_instruction_worker.py` now consumes unprocessed payload IDs in bounded stock
Fossilize batches, produces coverage receipts and resumes through verified jobs.
Corpus builds trigger one batch by default; the explicit worker CLI advances more.
See [ingestion protocol](../../docs/findings/instruction-coverage/INGESTION.md).

## Known problems, costs, and things I would flag

The direct reader accepts externally recorded coverage; the new worker produces it
through the existing Fossilize/provenance owners. It enforces a 20 GiB floor, a 120 s
batch timeout and a clean reset scan. Failed attempts stay pending and are preserved.
The actual pilot covers 1/81,659 SOTTR payload pipelines; full-corpus processing has
not run. Equal body/stat-row counts are batch accounting, not individual executable
identity proof. Replay weights omit amplification, invocations and branch trips.
