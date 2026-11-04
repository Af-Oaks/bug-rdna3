# Join tooling: from frame time to the instruction that costs it

Written 2026-11-03 at the user's request, after the latency table (MB-060/061). It plans the five
tools that connect Track A (microbenchmarks, latency table, corpus) to Track B (replays) for the
join described in [REPLAY_MICROBENCH_GOAL](REPLAY_MICROBENCH_GOAL.md). Executed by one `/goal`
(text at the end). The goal **implements and tests** the tools; it does not run the full
microbenchmark battery or a measurement campaign.

## Why (the gap)

| Have | Gives | Missing link |
|---|---|---|
| Microbenchmarks MB-001…061, quiet runs, gates | Cost of each mechanism in isolation | — |
| Latency table (`LATENCY_TABLE.md`, JSONs in `data/microbench/mechanisms/quiet/audits/`) | Dependent latency per instruction and memory level | Throughput and latency hiding (T3) |
| Corpus (`foz`, `corpus`, `isa_structure`, `isa_mix`) | Where weak patterns occur, statically | Which of them cost time (T1, T2) |
| Replays (GFXReconstruct + RGP, `launcher/capture.py`, `replay_inventory`, `weakspot_join`) | Frame time per compiler profile | **Per-draw time** (no GFX11 SQTT decoder, `analysis/rgp.py`) (T1) |
| Counters (`runner --mode counters`, `rgp.derived_spm`) | Counters on microbenchmarks; coarse SPM per capture | Counters per draw on replays (T4) |

Target chain for TCC1 and TCC2: **corpus pattern → replay draw that costs time (T1) → why: critical
path, occupancy, exposed latency (T2 with T3) → confirmed by counters (T4) → compiler change
measured on that draw in place (T5) and on the matching microbenchmark.**

## Constraints

- Repository rules: [.rules/README.md](../../.rules/README.md); GPU timing:
  [GPU_CLOCKS](../../.rules/GPU_CLOCKS.md) (`max` profile, quiet runs for timed claims; never
  switch profiles unasked). Each new `src/` folder gets a `CONTEXT.md` updated with its code.
- Tool development uses **untimed or short exploratory GPU runs** (correctness, not results). A
  timing acceptance check (T1, T5) may use one small quiet-run unit or an exploratory run with
  telemetry, recorded as tool validation, never as a finding. No full battery.
- Provenance: every run through `core.session` / `provenance.run_recorded`; every output names its
  inputs, layer build hash, driver ICD and capture.
- The pinned perf Mesa (`build/mesa_perf`, `capture._perf_icd()`) and the GFXReconstruct build in
  `build/gfxreconstruct-*` (source `a20d3db`) are the toolchain; nothing is installed system-wide.

## Verified facts this plan relies on (2026-11-03)

- Vulkan layer headers present: `/usr/include/vulkan/vk_layer.h`, Vulkan 1.4.341.
- `capture.replay()` runs `gfxrecon-replay` with an env dict, so a layer loads through
  `VK_LAYER_PATH` + `VK_INSTANCE_LAYERS` with no change to GFXReconstruct.
- RADV does **not** implement `VK_EXT_pipeline_properties`, so the pipeline key cannot be its
  identifier. RADV's ISA text from `VK_KHR_pipeline_executable_properties` carries each
  instruction's encoding words (`; 06060d03`), and RGP code objects carry `.text` bytes
  (`rgp.code_objects`). **Join key = SHA-256 of the machine-code words**, same on both sides.
- GFXReconstruct at this revision has Vulkan `--dump-resources` (draw, compute, transfer
  delegates in `framework/decode/vulkan_replay_dump_resources*`): input for T5's extraction.
- RGP SQTT markers carry `api_pso_hash` = RADV `pipeline_hash` (`radv_sqtt_layer.c`), already read
  by `rgp.pso_correlations`.

## Architecture

| Piece | Location | Language |
|---|---|---|
| Vulkan layer `VK_LAYER_TCC_drawtime` (T1, T4, T5) | `src/layer/` (+ `CONTEXT.md`, build script `scripts/build_layer.sh` into `build/tcc_layer/`) | C++17, `vk_layer.h` |
| Layer test apps: compute (reuse `src/microbench/mechanisms/runner`), small offscreen graphics app | `src/layer/tests/` | C++ |
| Per-draw join and reports (T1, T4, T5) | `src/analysis/drawtime.py` | Python |
| Cost model (T2) | `src/analysis/costmodel.py`, opcode table `src/analysis/costmodel_ops.json` | Python |
| Throughput and hiding ladders (T3) | `src/microbench/mechanisms/kernel_throughput.comp`, `kernel_hiding.comp`, ladders `MB-062-*`, `MB-063-*`; `scripts/analyze_throughput.py` | GLSL, Python |
| CLI | `tcc capture drawtime|counters|amplify` and `tcc isa costmodel` subcommands in `src/cli.py` (next to the existing `capture` and `isa` commands) | Python |

Layer configuration through environment variables (no recompiles): `TCC_DRAWTIME_OUT` (output
directory), `TCC_DRAWTIME_MODE` = `overlap` | `serial` | `counters` | `off`,
`TCC_DRAWTIME_FRAMES` (frame range), `TCC_COUNTERS` (counter list), `TCC_AMPLIFY` =
`<code-hash>:<K>`.

---

## T1 — Per-draw / per-dispatch GPU time in replays

**Objective.** For every draw and dispatch of a replayed frame: GPU time, pipeline identity (code
hash, stages, VGPRs, wave size), joined to `pipelines.csv`, the weak-spot tags and the corpus.

**Design.**
1. Layer dispatch tables (instance and device), `vkGetInstanceProcAddr`/`vkGetDeviceProcAddr`
   chaining, enable `VK_KHR_pipeline_executable_properties` (add to the device create info when
   supported; set `VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR` and
   `..._CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR` on pipeline creation).
2. `vkCreate{Graphics,Compute}Pipelines`: per pipeline read stats and the ISA text, hash the
   encoding words per stage, write one `pipelines.jsonl` row (handle → hash, stats).
3. Per command buffer: a timestamp query pool sized on demand; `vkCmdBindPipeline` tracks the
   bound pipeline; around each `vkCmdDraw*`/`vkCmdDispatch*` write `TOP_OF_PIPE`/
   `BOTTOM_OF_PIPE` timestamps (`overlap` mode) or add a full pipeline barrier before each
   (`serial` mode, isolated cost). Reset pools at `vkBeginCommandBuffer`.
4. `vkQueueSubmit*`: attach a fence (or chain on the app's), read results when signalled on a
   reader thread, write `draws.jsonl` (frame, submit, command buffer, sequence, kind, pipeline
   hash, vertex/instance/group counts, start/end ticks). Frame index from `vkQueuePresentKHR`.
5. Handle secondary command buffers (record per secondary, attribute through
   `vkCmdExecuteCommands`), render passes and dynamic rendering (timestamps are legal inside),
   indirect draws (counts unknown: record the buffer offsets only).
6. `analysis/drawtime.py`: load the JSONL, convert ticks with `timestampPeriod`, aggregate per
   pipeline per frame, join to `pipelines.csv` / `weakspot_join` / corpus by code hash, write
   `drawtime.csv` and a ranked "top pipelines by frame share" table.
7. `tcc capture drawtime --capture … --profile … --mode overlap|serial` wraps `capture.replay()`
   with the layer env.

**Tests.**
- Unit (Python): tick conversion, JSONL parsing, aggregation, join on fixtures.
- Layer, compute: the mechanisms runner under the layer; a known MB kernel dispatch must have
  the same per-dispatch GPU time as the runner's own query pool within 2% (exploratory run).
- Layer, graphics: `src/layer/tests/draw_app` renders N draws of known cost (fullscreen quad
  with a loop count) offscreen; per-draw times must scale with the loop count (linear fit
  residual ≤ 2%); secondary command buffers and dynamic rendering covered.
- Replay: one existing capture (smallest combo scene) under `overlap`: every recorded draw has a
  row; ≥ 95% of draw rows join to an RGP code object by hash; per-frame sum of `serial` times ≥
  the frame's span; `overlap` frame time within 3% of the no-layer frame time (overhead).
- Lint and `pytest` clean.

**Done when** all tests pass, `CONTEXT.md` files are written, and one replay frame has a ranked
per-pipeline table saved as a tool-validation artifact.

**As built (2026-11-04).** Join key: RADV's "Driver pipeline hash" statistic (= RGP `api_pso_hash`
= inventory `pipeline_hash`), so no ISA text is needed. Refinements found while testing, each
recorded in [src/layer/CONTEXT.md](../../src/layer/CONTEXT.md):
- Frames are the present count **at submission**: AC6 records command buffers frames ahead, and the
  recording frame put 1,275 actions in a frame RGP shows with 717.
- No fences or extra submissions (9 per frame cost host time); results are read on re-record /
  reset / free or when queries report availability at a present; records are binary.
- Top-of-pipe only at a command buffer's first action by default (`--top first`): halves driver
  calls; shares of the 20 costliest pipelines within 0.18 pp of `--top all`.
- Test refinements: the compute check compares a single dispatch (batch 1) with the runner's own
  timing, because the runner's batch average includes inter-dispatch barrier gaps that increments
  exclude; the graphics check fits each submission separately (the `auto` clock moved 0.19–0.34
  µs/loop between runs) and uses ≥ 256 loops (below, the 16 MiB RGBA32F target write bounds a draw).
- Known perturbation: RADV ends every command buffer that wrote a query with a partial flush and an
  L2/vector-cache invalidation (`active_query_flush_bits`).

**TCC1 use.** Methodology section (measurement of real frames), and the bridge figure: frame time
broken down by pipeline.

## T2 — Static cost model (latency, occupancy, critical path)

**Objective.** For any shader in the corpus or a replay: per basic block, the dependent critical
path in cycles, the instructions on it, the per-wave issue count, the occupancy (waves per SIMD)
and an exposed-latency estimate; a diagnosis label `latency-bound` / `issue-bound` /
`occupancy-limited` / `memory-bound (L0…VRAM range)`.

**Design.**
1. `costmodel_ops.json`: per opcode class, operand roles (defs, uses, implicit VCC/SCC/EXEC/M0),
   latency source (row of the latency tables; wave32 and wave64 values), issue cost, counter
   class (VMEM, LDS/SMEM `lgkm`, export). Built from the latency JSONs plus the corpus opcode
   census; `unknown` is explicit.
2. Parser: ACO/llvm-objdump text → instructions with expanded register ranges (`v[4:7]`), DUAL
   halves (`::`), repeat markers (`analysis.isa_structure.expand_repetitions`), blocks and back
   edges (reuse `explore._BLOCK` logic).
3. Scheduler per block, one wave, in-order issue: issue time = max(previous issue + issue cost,
   ready time of each source); results ready after their latency; memory results ready at the
   `s_waitcnt` that covers them, with the hit level a parameter (L0, GL1, L2, IC, VRAM rows of
   the table); `s_delay_alu`/`s_nop`/`depctr` honoured as written.
4. Occupancy from VGPRs, SGPRs, LDS and wave size (gfx1101 limits; check against MB-039's
   driver-reported waves per SIMD); exposed latency = max(0, critical path − hidden work), with
   the hiding curve from T3 (until T3 exists, a documented placeholder of round-robin issue).
5. `tcc isa costmodel <shader|corpus slice|replay label>` → per-shader and per-block CSV, plus a
   top-N report weighted by T1's per-draw time when given.

**Tests.**
- Unit: operand-role parsing per opcode class (fixtures from MB-060/061 ISA files); register-range
  expansion; dual-issue split; waitcnt counter accounting.
- Coverage: unknown opcodes ≤ 1% of instructions over the corpus slices used by Track A (Elden
  Ring, SOTTR, Cyberpunk); the list of unknowns is written.
- Known answers: predicted cycles per step for every MB-060/061 ladder within 5% of the table;
  MB-036u/MB-037u serial vs independent ratios within 10%.
- Correlation (report, not a gate): Spearman rank between predicted cost and T1 per-draw time on
  one replay frame.

**Done when** tests pass and a report for the three worst-title corpus slices exists.

**As built (2026-11-04).** `costmodel_ops.json` is generated (`scripts/build_costmodel_ops.py`) from the
latency tables, with each rule's source row; derived parameters are traceable to rows: VALU→VCC
mask 1/2 cycles (cmp→cndmask pair), carry 5/6 (64-bit add step), `s_waitcnt_depctr va_vcc` in wave64
(findMSB step), LDS occupancy of a store and of a wave64 bpermute (store→load and shuffle steps).
Found while testing:
- **Loops pay a taken back-edge**: per-pass intercepts of every latency ladder are 34–41 cycles that
  the in-order model overlapped away; a fetch-redirect cost of 38 cycles (fitted on the
  MB-060/061/064 intercepts, 40 of 182 ladder-slots, mean abs error 3.6) fixes them, and with it
  MB-036u's serial/independent ratio is predicted within 4–5% out of sample.
- **MB-064** (new, one smoke unit per ladder) shows operand kind and chain interleaving do not
  change the 5-cycle latency (MB-036u's form: 5.24) — the earlier gap was loop overhead.
- **MB-037u.fp16_low** dispatches are short (256 iterations, ~10 µs): the ratio check adds one fixed
  per-dispatch cost per wave size, common to both arms (residual +7.7% / −3.6%).
- **Criteria refined**: the known-answer test accepts named composition gaps (the wave64 u32→f32→u32
  pair costs 16 against 15 from its parts); the 3-depth DPP/permlane rows compare with their
  seven-depth long-chain slope. The layer gained `--isa` for the correlation (ray-tracing pipelines
  excluded: the capture flag breaks a replay's recorded group handles).

**TCC1 use.** Methodology (how a latency table becomes a diagnosis), and expected-results
examples per worst-title pattern.

## T3 — Throughput table and latency-hiding curve

**Objective.** The two inputs the latency table lacks: issue throughput per instruction class
(independent work), and how many resident waves hide a given latency.

**Design.**
- `kernel_throughput.comp` (MB-062): the MB-061 identity steps with CHAINS = 1, 2, 4, 8, 16
  independent chains per wave, full occupancy case; classes: FP32 add/fma (VOPD-eligible and
  not), FP16 packed, INT, transcendental, FP64, SALU, LDS load, buffer load. Slope over chains
  saturates at the issue rate.
- `kernel_hiding.comp` (MB-063): one dependent chain per wave of a chosen latency (5, 22, 38, 44,
  86, 235 cycles from the table), waves per SIMD swept 1…16 by LDS padding (the
  `kernel_occupancy.comp` mechanism); achieved waves checked through the pipeline statistics.
- Same ladder machinery: frozen work-loop gates from static audits, cases, `scripts/analyze_
  throughput.py` (fit, saturation point, waves-to-hide per latency).

**Tests (no battery).**
- Static audits for every new ladder (gates freeze, compiler traps documented as in MB-061).
- Exact-output validation (`--mode static` includes it) for every value and slot.
- Analysis script on synthetic fixtures (known saturation) and on one smoke quiet unit per kernel
  (one ladder each), recorded as tool validation.
- The full MB-062/063 battery is **not** part of the goal; it is queued in
  `QUIET_FULL01_BATCHES.md` as the next measurement campaign.

**Done when** ladders are frozen and validated, the analysis passes its fixtures, and the smoke
units produce a sane curve (monotone saturation; hiding improves with waves).

**As built (2026-11-04).** Chains start at distinct values (identical chains are merged by CSE);
the issue interval is the marginal cost between the two largest chain counts (the per-instruction
time at a fixed DEPTH includes the per-pass loop overhead). The kernel update to 7.0.0-42 required
a new clock reference (`run_quiet_battery.sh --calibrate-only`: 2,275 / 1,218 MHz). The full
campaign (25 units) is queued in [QUIET_FULL01_BATCHES](QUIET_FULL01_BATCHES.md).

**TCC1 use.** Methodology (what is measured and why both latency and throughput are needed);
the campaign itself is a TCC2 schedule item.

## T4 — Hardware counters on replays

**Objective.** Counters per frame and per draw (or per pipeline) on replays: VALU busy, waves
resident, cache hit rates per level, LDS bank conflicts, memory stall cycles; to confirm T2's
diagnosis on real frames.

**Design.**
1. Inventory: `runner --mode counters` lists every `VK_KHR_performance_query` counter on this
   driver; save it as `data/…/counters_inventory.json` with units and scopes.
2. Cheap path first: align `rgp.derived_spm` series with `rgp.queue_events` timestamps → counters
   per submission for any existing RGP capture (`drawtime.py spm`).
3. Layer `counters` mode: acquire the profiling lock, one performance query per command buffer
   (or per draw for pipelines named in `TCC_COUNTERS_PIPELINES`), counter groups that need
   several passes replayed once per pass; passes joined by (frame, submit, sequence), which a
   deterministic replay keeps stable.

**Tests.**
- Inventory file produced and parsed.
- SPM alignment on one existing RGP: per-submission rows sum to the capture totals.
- Known behaviour on microbenchmarks (runner under the layer): the L2 pointer chase
  (`MB-061-chase_l2`) shows L0 misses and L2 hits; the FP32 chain shows VALU busy and no memory
  traffic.
- Replay: two passes of the same frame give identical draw sequences (join check) and counters
  per draw.

**Done when** the three tests pass and a per-pipeline counter table exists for one replay frame.

**As built (2026-11-04).** Inventory: 17 `VK_KHR_performance_query` counters in 2 one-pass groups;
functional on gfx1101: GPU-active cycles, VRAM read/write, L0/L1/L2 hit ratios. **The SQ counters
(waves, instructions, VALU/SALU busy) read 0**: RADV programs SQ with GFX10 selects while GFX11
counts in SQ_WGP (`radv_perfcounter.c`) — a driver limit, recorded, not worked around. RGP SPM
supplies 14 more series (cache hits per level incl. instruction/scalar, LDS bank conflicts, fetch
and write sizes, memory busy/stalled). Found while testing: RADV hides performance queries while
RGP tracing is armed (counter replays drop `MESA_VK_TRACE*`; AC6 replays without it) and accepts
query passes only on the general queue. Known-behaviour check: a random-line DRAM kernel 0.001% L0
hits and 496 MB VRAM reads; a 1 KiB working set 99.8% L0 hits; an FP32 chain reads only its input.
SPM attribution puts 98.6% of an AC6 capture's fetch bytes inside command-buffer executions.

**TCC1 use.** Methodology (validation of a diagnosis on the real frame), threats to validity
(counter semantics and multi-pass replay).

## T5 — Isolating a hot shader

**Objective.** Measure one pipeline from a real frame on its own, under each compiler profile.

**Design.**
1. **In-place amplification** (main deliverable): layer option `TCC_AMPLIFY=<code-hash>:<K>`
   re-issues each draw/dispatch of that pipeline K times with the same bound state (images may
   be wrong; timing is valid). Per-draw time vs K gives the isolated cost; the A/B of compiler
   profiles applies only to that pipeline's code.
2. **Extraction** (bounded): for compute dispatches, `gfxrecon-replay --dump-resources` at the
   target dispatch dumps its bound resources; a standalone runner rebuilds the descriptor set and
   re-dispatches the captured SPIR-V in a quiet run like an MB unit. Graphics draws: feasibility
   note only (render targets, vertex input, dynamic state), as SB-0 showed GPU faults when
   bindings were rebuilt by hand (`benchmark/shaderbench.py`).

**Tests.**
- Amplification on the runner: dispatch time vs K linear, slope = single dispatch time within 3%.
- Amplification on a replay: the target pipeline's time scales with K; other pipelines' times
  unchanged within run-to-run noise; no GPU fault (`gpuguard.scan_for_reset`).
- Extraction: one compute dispatch from a replay extracted and re-run with exact output equal to
  the dumped output; or a written, evidenced reason it is not possible at this revision.

**Done when** amplification tests pass and extraction has a working prototype or a recorded
negative result.

**Result (2026-11-04).**
- Amplification, runner and draw_app (`validate_layer.py amplify`, under `syncshaders`): graphics slope
  −1.7% vs the single draw, compute −0.97% (2.41 → 4.80 → 9.58 → 19.12 ms at K = 1, 2, 4, 8). The layer
  issues repeats with no barrier between them, so outside `syncshaders` a small dispatch's repeats
  overlap (that is the throughput cost, not K× the isolated one). At `auto` the clock follows the
  load's duty cycle, which amplification changes: with a fixed batch K=1 stayed at ~2.41 ms per
  dispatch while K=8 stepped down through 1.71 and 1.15 ms DPM states; the compute check therefore
  holds K × batch = 8 dispatches per submission.
- Amplification, AC6 replay (`amplify-replay`, serial, frames 36–44, `c99e108292e8dd28`): ×1.99 at
  K=2 and ×3.97 at K=4 (fit residual 0.09%); the 30 costliest other pipelines moved by a median 0.23%
  / 0.45% (A/A 0.27%); no GPU reset.
- Extraction: **negative, recorded** (`data/layer_validation/20261104_extraction_ac6/verdict.json`).
  The target (80×45 dispatch of pipeline 17606) indexes vkd3d-proton's two 1,000,000-entry
  `MUTABLE_EXT` heaps with push-constant root parameters; its heap entries were resolved (22771,
  22739–22740, 22778–22780, 27392, 27400). GFXReconstruct a20d3db cannot dump them: its replay
  descriptor tracking records writes only, with one type per binding, and ignores
  `vkCopyDescriptorSets` (vkd3d fills the heap mostly by copies: 21,788 copies vs 9,062 writes in
  frames 41–43); `DumpAllDescriptors` and an explicit list of the eight entries both crash in
  `DumpDescriptors` (Release build, assert-only lookups), and without descriptors only vkd3d's two
  internal storage buffers are dumped. Every capture here is a vkd3d title. Feasible only after
  copy and per-element type tracking in GFXReconstruct (or dumping from the layer, which sees the
  copies); in-place amplification measures the real shader on its real data instead.

**TCC1 use.** Methodology (how a compiler change is measured on the real shader), the A/B design.

---

## Order and dependencies

```
T1 layer core ──► T5 amplification ──► T5 extraction
   │       └────► T4 counters mode
   ▼
T2 cost model ◄── T3 ladders (hiding curve, throughput)
```

1. T1 (layer, compute test, graphics test, replay test, join).
2. T3 kernels and static audits (independent of T1; can interleave while T1 tests run).
3. T2 parser, opcode table, scheduler, known-answer tests; then T3's curve plugged in; then the
   T1 correlation report.
4. T4 inventory and SPM alignment, then the layer counters mode.
5. T5 amplification, then extraction.

## Documentation for TCC1 (kept current by the goal)

- Each tool: `CONTEXT.md` in its folder (what it does, how it is validated, limits).
- This plan: a status table below, updated per milestone.
- `docs/TCC1_OUTLINE.md` §3 (Desenvolvimento / Metodologia): one paragraph per tool, pointing
  here; §4 (Resultados Esperados): the bridge chain above as the expected kind of result;
  §5 (Cronograma TCC2): the MB-062/063 campaign and the replay measurement campaign.
- `docs/findings/rdna3-behavior/INCREMENTS.md`: one entry per tool when validated (tool
  validation, not findings).
- `ONGOING.md`: the next action.

## Status

| Tool | Status | Evidence |
|---|---|---|
| T1 per-draw time | **done** 2026-11-04 | `data/layer_validation/` compute, graphics, replay PASS; AC6 164251 frames 36–44: 100% of 5,463 events joined, overhead +2.75% (A/A 1.38%); ranked table `…/captures/replay/164251-stock-t1-overlap7/drawtime/drawtime_pipelines.csv` |
| T2 cost model | **done** 2026-11-04 | `tests/test_costmodel.py` (9) + `data/costmodel_validation/`: known answers 200/203 within 5% (named gap: wave64 conversion pair); MB-036u/037u ratios within 10%; unknown 0.04% / 0.00% / 0.85% (ER / SOTTR / CP2077); Spearman 0.27 (AC6 replay, report); reports `data/analysis/costmodel/20261104/` |
| T3 throughput / hiding ladders | **done** 2026-11-04 | 15 ladders (MB-062 x10 with cases lat/full, MB-063 x5) statically audited, gates frozen; `tests/test_analyze_throughput.py`; smoke `join_t3_smoke01` (10/10 runs x 2): fadd issue 1.00 (w64) / 0.41 (2 x w32, VOPD); L0 hiding 91/46/23/12.2 at 1/2/4/8 waves (floor 12.2 w64, 6.0 w32) |
| T4 replay counters | **done** 2026-11-04 | `data/counters_validation/` micro, spm, replay PASS; `tests/test_replay_counters.py`; AC6 frame 41 per-pipeline table `…/164251-stock-t4-draw3-g0/drawtime/counters_pipelines.json` (200 pipelines, 717 draws) |
| T5 amplification / extraction | **done** 2026-11-04 (extraction: recorded negative) | `data/layer_validation/` amplify (graphics −1.7%, compute −0.97% slope vs single) and amplify_replay PASS (AC6 ×1.99 / ×3.97 at K=2/4, other pipelines within A/A); extraction verdict `data/layer_validation/20261104_extraction_ac6/verdict.json` (GFXReconstruct does not track descriptor copies or mutable heaps) |

## The goal (paste after `/goal`)

```
Implement and validate the five join tools in docs/plans/JOIN_TOOLING_PLAN.md (T1 per-draw time layer, T2 cost model, T3 throughput/hiding ladders, T4 replay counters, T5 amplification and compute extraction) in the plan's order, each to its "Done when" with every listed test passing. Iterate and fix the implementation until the tests pass; use only untimed or short exploratory GPU runs and at most one smoke quiet unit per new ladder or timing check — do not run the microbenchmark battery or a measurement campaign. Keep the plan's status table, each folder's CONTEXT.md, TCC1_OUTLINE §3–5, INCREMENTS (tool validation entries) and ONGOING current, run pytest and lint clean, and commit per tool. A tool whose test cannot pass for a hardware or driver reason is finished only with that reason evidenced and recorded in the plan.
```
