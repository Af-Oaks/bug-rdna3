# `layer/` — VK_LAYER_TCC_drawtime: GPU time per draw in a replayed frame

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/layer/` updates this file in the same commit,
> then `bash scripts/build_layer.sh` (the build record refuses stale sources).
> Plan: [JOIN_TOOLING_PLAN](../../docs/plans/JOIN_TOOLING_PLAN.md) (T1; T4 and T5 extend it).

## Why it exists

A replay gives frame time per compiler profile, but RGP files from this driver cannot be
decoded per draw (no GFX11 SQTT decoder, `analysis/rgp.py`). Without per-draw time a slower
frame cannot be pinned to the pipeline that caused it, and the latency table and corpus
cannot be tied to real cost. This layer adds GPU timestamps around every draw, dispatch and
ray dispatch of a GFXReconstruct replay (or any Vulkan app) and records each pipeline's
RADV statistics, including the **Driver pipeline hash**, which equals RGP's `api_pso_hash`
(`radv_sqtt_layer.c`) and the `pipeline_hash` of a replay inventory (`pipelines.csv`).

## Files

| File | Role |
|---|---|
| `tcc_drawtime.cpp` | The layer (C++17, `vk_layer.h`; loader interface v2) |
| `tests/draw_app.cpp`, `tests/draw.vert`, `tests/draw.frag` | Headless graphics test app: N fullscreen draws of known cost (fragment loop count) through a render pass, dynamic rendering and a secondary command buffer |
| `scripts/build_layer.sh` | Builds both into `build/tcc_layer/` with a manifest and `BUILD.json` (source and artifact hashes) |
| `src/launcher/drawlayer.py` | Environment for one run; refuses a stale build |
| `src/analysis/drawtime.py` | Reads the output: attribution, per-pipeline table, join |
| `scripts/validate_layer.py` | Tool validation (compute, graphics, amplify, amplify-replay, replay) |

Use: `tcc capture drawtime --session S --file X.gfxr --profile P --label L [--mode overlap|serial|off]
[--frames a-b] [--top first|all] [--amplify <hash>:<K>] [--inventory-label L0]`, then
`tcc capture drawtime-report` to re-analyse.

## How it measures

- Hooks `vkCmdDraw*`, `vkCmdDispatch*`, `vkCmdTraceRaysKHR`; writes a BOTTOM_OF_PIPE timestamp
  after each action, and a TOP_OF_PIPE before it: before every action with `TCC_DRAWTIME_TOP=all`
  (serial mode), else only before a command buffer's first action (`first`, the overlap default).
  Bottom-of-pipe ends are ordered per queue, so an action's start is the previous end; the
  analysis computes **increments** (`t1 − max(t0, previous t1)`) that sum to the queue's busy
  span. `first` halves the driver calls; on the AC6 replay it changed the 20 costliest pipelines'
  shares by ≤ 0.18 percentage points against `all`, while idle gaps inside a command buffer fall
  to the next action (frame busy 4.80 vs 4.69 ms).
- `serial` = `RADV_DEBUG=syncshaders`: RADV waits for idle after every draw, so each action's span
  is its isolated time. The difference between serial and overlap busy is the frame's overlap.
- Per command buffer: timestamp query pools of 4,096, host-reset (`hostQueryReset` is enabled at
  device creation). No fences and no extra submissions: results are read when the app re-records,
  resets or frees the command buffer (its execution is then complete) or, at each present, when
  the queries report availability. Records are binary (104 bytes, format in `meta.json`).
- Frames: the present count **at submission** (apps record command buffers frames ahead); layer
  frame k = replay frame k (validated: 717 actions in layer frame 41 = RGP's capture of replay
  frame 41). `TCC_DRAWTIME_FRAMES=a-b` instruments recordings from a−8 and writes submissions of
  frames a..b.
- Pipelines: `VK_KHR_pipeline_executable_properties` is enabled and
  `VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR` added (also in a `VkPipelineCreateFlags2CreateInfo`
  chain); statistics are written per executable to `pipelines.jsonl`. Deferred ray-tracing
  creation is recorded without statistics.
- `TCC_AMPLIFY=<hash>:<K>`: every action of the pipeline with that driver hash is issued K times
  in place, inside one timestamp pair (T5), with no barrier between repeats: under `serial`
  (`syncshaders`) the time is K × the isolated cost; in `overlap` a small dispatch's repeats run
  concurrently (its throughput cost). At `auto` the extra load can move the clock, so compare
  amplified runs at equal load or at a fixed clock profile.
- `TCC_COUNTERS=<group>` (`--counters`, T4): counter mode instead of timestamps. `VK_KHR_performance_query`
  (and its feature) is enabled, the queue family's counters are split greedily into groups that need
  one pass each (`counters.json`), the profiling lock is held for the device's life, and each primary
  command buffer (or each action with `TCC_COUNTERS_SCOPE=draw`, optionally only
  `TCC_COUNTERS_PIPELINES`) gets one query; results go to `counters.jsonl`. Only command buffers of
  the general queue family are counted and only its submissions carry the pass index (RADV asserts
  `qf == RADV_QUEUE_GENERAL` otherwise, AC6's compute/transfer queues). RADV hides the extension while
  RGP tracing is armed, so `capture.replay` drops `MESA_VK_TRACE*` for counter replays (AC6 replays
  without it, ray-tracing pipelines included). Counter readback waits at each present (performance
  queries cannot be polled for availability).
- `TCC_DRAWTIME_ISA=1` (`--isa`): graphics and compute pipelines are also created with
  `CAPTURE_INTERNAL_REPRESENTATIONS` and each executable's "Assembly" text is written to
  `isa/<id>_<executable>.txt` (the cost model's input, T2). Ray-tracing pipelines are excluded: the
  flag changes them and the replay's recorded shader-group handles then fail
  (`VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS`), and querying representations of a pipeline created
  without it crashed RADV (both seen on AC6, 2026-11-04).

## Validation (2026-11-04, exploratory runs at `auto`; records in `data/layer_validation/`)

| Test | Result |
|---|---|
| compute (mechanisms runner) | per-submission span = runner's own query timing within 0.001% (batch 8); single-dispatch duration within 0.008% (batch 1) |
| graphics (draw_app, serial, per repeat) | draw time linear in loop count for render pass, dynamic rendering and secondary: median max residual ≤ 1.1% |
| amplify (syncshaders) | draw_app: slope −1.7% vs the single draw; runner (K × batch = 8 per submission): −0.97% |
| amplify-replay (AC6, serial, frames 36–44) | target ×1.99 / ×3.97 at K = 2 / 4; 30 costliest other pipelines within the A/A spread (median 0.23% / 0.45% vs 0.27%); no GPU reset |
| replay (AC6 164251, stock, frames 36–44) | 100% of 5,463 events joined to the inventory; same events overlap vs serial; serial busy ≥ overlap; host frame-time overhead +2.75% (A/A between two no-layer replays 1.38%) |

## Limits

- **RADV flushes after queries.** Any command buffer that wrote a timestamp ends with a partial
  flush and an L2/vector-cache invalidation (`radv_query.c` `active_query_flush_bits`, applied in
  `radv_EndCommandBuffer`). Instrumented command buffers therefore cannot overlap the next one and
  start with invalidated caches; per-draw times carry that perturbation. Not removable without a
  Mesa change; quantify before comparing small effects.
- CPU overhead: replays here are CPU-bound (host frame ≈ 20 ms, GPU busy ≈ 4.7 ms). The layer adds
  ~3% host frame time on instrumented frames and ~0 elsewhere (a loaded but inactive layer: none).
- Inside multiview render passes RADV writes one query per view; the layer assumes one (no
  multiview seen in the captures so far).
- A secondary executed by several primaries before it is read keeps only its last results.
- Indirect draws record the draw count argument, not the GPU-side counts.
- Standalone extraction of a replayed dispatch is not possible on the vkd3d captures (T5 negative
  result, `data/layer_validation/20261104_extraction_ac6/verdict.json`): GFXReconstruct's
  dump-resources does not track `vkCopyDescriptorSets` or mutable-descriptor heaps. Amplification
  is the way to measure one real shader.
- Timestamps at `auto` clocks measure what ran; clock changes between submissions are visible in
  the times (the graphics validation fits each submission on its own for that reason).
