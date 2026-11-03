# `benchmark/` — what the player actually sees

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/benchmark/` updates this file in
> the same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists

**Metric 2: frames per second in a real game.** It is the least deterministic of
the three measurements and the only one that answers the question anyone outside
the thesis actually cares about. A compiler change that shrinks register usage
by 8% and moves no frames is a finding about compilers, not about games.

It is also the metric that needs a human. Menu-triggered benchmarks cannot be
automated away without per-game input scripting. The design accepts this
honestly: everything *around* the human step is automated and recorded, and the
human step is printed as explicit instructions read from the game's TOML.

## The one command

`tcc bench run --game X --profile P` is the whole capture flow:

```
preflight                   (refuse: game running, Steam launch options without the
                             wrapper, --capture on an `excluded` anti-cheat title)
session (new, or reuse --session)
  → foz snapshot "before"
  → arm the profile          (launcher/arm.py writes ~/.tcc/armed.{json,env})
  → launch                    (steam -applaunch; the wrapper applies the profile)
  → [human plays or triggers the in-game benchmark]
  → wait for the game process to disappear
  → foz snapshot "after" + delta
  → parse MangoHud CSVs → bench_summary.json
```

Every step is recorded into the session, so a run that goes wrong halfway is
still diagnosable, and the failure modes that are expected — no shader cache
yet, benchmark never triggered, MangoHud logging never toggled — degrade into a
printed note plus a session note rather than an exception.

`--no-wait` exists because "wait up to two hours for a process" is the wrong
behaviour when you are going to play for an hour and finish the collection by
hand; it prints the exact three commands to run afterwards.

## GPU telemetry during a game run (added 2026-10-25)

`tcc bench run` samples sysfs gpu_metrics at 100 Hz from launch to exit, with no root,
into `bench/telemetry.<start>.csv`. It writes `bench/telemetry_ledger.<start>.json`
(`core.gputelemetry.session_ledger`), which holds whole-session, busy-time
(activity ≥ 50%) and per-second figures:
- engine-active cycles (clock × utilization);
- DRAM traffic (UMC above the session's idle baseline × 624 GB/s);
- energy, and the mean clock, activity, UMC and power.

This is the real-workload counterpart of the microbenchmark ledger (MB-010/012).
It has no cache-hit *rate*: that needs request counts, which only in-dispatch
counters see. The sampler stops in a `finally`, so an interrupted wait cannot
leave it running. `--no-wait` records no telemetry.

`--capture rgp|gfxr` (2026-10-25) adds the capture overlays of `launcher/capture.py`. For a Steam title,
a `stock` profile's driver is replaced by the container-safe telemetry build, whose code is identical
(see `launcher/CONTEXT.md`). After exit, `captures/<kind>/manifest.*.json` lists the files and hotkey marks.

## `game_bench.py` — the FPS parser worth understanding

MangoHud writes a CSV per run: two system-information rows, a column header row
containing `frametime`, then one row per frame in milliseconds. The parser finds
the header by scanning the first ten lines rather than assuming a fixed offset,
because the layout differs slightly across MangoHud 0.6 and 0.7.

**`PAUSE_FRAMETIME_MS = 200` is a heuristic filter, not a validity guarantee.**
With `autostart_log=1`, logging begins when the Vulkan app comes up — which
means menus, load screens, and the pause between benchmark runs are all recorded
as single enormous "frames". One 57-minute frame destroys every mean, sum and
max while leaving percentiles intact, which is the worst kind of wrong: plausible
output. Frames slower than 200 ms (a 5 fps floor) are dropped before aggregating
and the count of dropped frames is reported, not hidden.

The summary reports average FPS, 1% and 0.1% lows, the frametime distribution,
and the system metadata MangoHud recorded. Proven on Metro EE: 52.8 fps average,
37.4 / 34.3 lows, 5,810 frames over 110 seconds.

## `shaderbench.py` + `ledger.py` — Metric 3 and where the metrics meet

See `DOMAIN.md` § "Metric 3" for the mechanism and the SB-0 scope limit. What
this module owns is the *orchestration*, and its shape is dictated by two ways
the work can die:

- A **GPUVM fault** destroys the Vulkan device, losing every pipeline after it.
- **RADV aborts outright** on SPIR-V capabilities it does not implement
  (observed: `SpvCapabilityRawAccessChainsNV`), killing the process.

So work runs one process per batch under `gpuguard`, and a batch that dies is
retried **one pipeline per process** — a single poison shader then costs one
measurement instead of twenty-five. Every requested hash always appears in the
output with a status, because a silently shrinking denominator looks exactly
like an improvement.

Drivers alternate **at batch granularity**, not one-driver-then-the-other: GPU
nanoseconds drift with clock and temperature over minutes by more than the
compiler effect being measured, so alternating makes the drift hit both sides.
A delta is only ever claimed within one invocation.

## What this package is currently missing

- **Stage 2 of the harness (graphics pipelines).** Metric 3 is compute-only, so
  a graphics-heavy title like Metro EE (102,393 graphics / 213 compute) is
  effectively uncovered. See [shaderlab/CONTEXT.md](../../shaderlab/CONTEXT.md).
- **Calibration.** `ledger.py` collects the columns to regress Δstatic against
  Δbench_ns and Δfps, but nothing regresses them yet — so "does the static
  metric predict measured cost" remains an open question the ledger is merely
  ready to answer.

## `canary.py` — the BK-001 specimen owner (outputs qualified, timing gated)

One module owns the whole path for the authored FP32 ADD canary: a source-addressed build (`build/canary/<hash of the four sources>/`, refusing to reuse a partial directory), compile-only, validation, qualification and timing. Every dispatch goes through `run_recorded` with the profile's environment, hashes the ICD and its library, records sensors before/after and scans dmesg for a reset, and registers every output file with the session, including failures. Tags cannot contain path separators and existing artifacts are never overwritten.

**What "qualified" means here.** `qualify_canary` runs, per profile in the fixed order `stock-wave32, stock-wave32-novopd`, a normal 65×7 case, three deliberate failures (zero-work skips the dispatch, partial-write leaves the last invocation unwritten, corrupt-output flips one result before validation) and the 4096×100 budget case, all untimed. The runner must report exact outputs on every readback for the normal cases, exit 3 with a failed oracle for every control, actual subgroup size 32, and `VOPD` 1 versus 0 between the two profiles. That was done on the device on 2026-09-08 (session `20260908-181115_canary_bk002-qualification`) and rechecked offline by `docs/findings/rdna3-behavior/audit_bk002.py`.

**Timing is gated in code, not in prose.** `run_timed_contrast` refuses to run without a qualification summary whose source, orchestration, binary, SPIR-V, driver-file and raw-artifact hashes still match; B/C additionally needs an A/A calibration with ≥20 blocks whose interval sits inside [0.98, 1.02]. Only inside `gpuclock.pinned()` with `_TIMING_ACTIVE` set does `run_canary_dispatch` accept `mode="time"`. Pairing uses distinct x/y slots even for A/A, alternating order, untrimmed repetitions and a whole-block bootstrap. None of this has executed on the GPU: the clock pin is refused for this user (gate 4 unmet).

Historical P1 A/A was invalid because both calls shared a profile key and filename; nothing here validates those old measurements.

## Timing entry point (added 2026-09-08)

`canary.run_timed_contrast()` is the only supported way to time: it wraps
`run_paired_blocks()` in `core.gpuclock.pinned()`, so lease, pin, verification and
restore are recorded around every block. While the in-process lease is held,
`run_canary_dispatch()` reuses it instead of taking another. CLI: `tcc bench canary`.
Qualification of outputs is not qualification of timing resolution or overhead; the
pilot and A/A calibration are still owed before any B/C ratio is believed.

## Ground rules a future change must not break

- Real gameplay launches keep the warm shader cache (`force_nocache=False`).
  Forcing `nocache` here would measure first-compile stutter, not steady-state
  frame rate. That is the opposite of the rule that governs `analysis/`.
- The human step stays visible. Instructions come from the game TOML and get
  printed; do not bury them.
- Every launch goes through the armed profile, never through per-experiment
  Steam launch options.

## Known problems, costs, and things I would flag

1. **Re-running a bench in the same session silently merges the runs.** `run()`
   checks whether *new* CSVs appeared since it started, but then calls
   `summarize()`, which parses **every** CSV in `bench/`. A second run in the
   same session produces a summary containing both runs as separate entries with
   nothing marking which was which, and the first run's numbers are re-reported
   as if fresh. Either summarize only the new files, or stamp each run.
2. **The 200 ms pause floor is a hardcoded constant, and it deletes data.** It
   can remove genuine slow frames from a heavy scene or shader-compilation
   stutter, and the only evidence would be the
   `pause_frames_dropped` count that nobody reads. It belongs in the game TOML
   as a per-title value, and the summary should flag when the drop count is
   more than a fraction of a percent.
3. **`fps_1pct_low` is not the "1% low" most reviewers publish.** It is computed
   as `1000 / p99(frametime)` — the frametime at the 99th percentile. The
   commonly published figure is the *average* of the slowest 1% of frames. Both
   are defensible and they are not the same number; the thesis has to state
   which it uses or the comparison to published benchmarks is invalid.
4. **Nothing verifies the armed profile was actually applied.** `preflight()` now
   refuses a Steam game whose launch options lack the wrapper (2026-10-25), and
   `run()` checks afterwards whether the profile went unconsumed and prints a note, which is
   good — but if the game bypassed the wrapper, the FPS numbers were collected
   under the wrong driver and are still written to `bench_summary.json` as if
   valid. The armed-profile consumption state should land *in* the summary, so a
   later reader cannot mistake an uncontrolled run for a controlled one.
5. **`run()` returns a `Session` and communicates everything else by printing.**
   There is no structured return, so a caller that is not a human at a terminal
   has to go read the files to find out what happened.
6. **Every number here depends on an external tool whose version is not
   recorded.** MangoHud (`/usr/bin/mangohud`, distro-installed) produces the CSV
   this package parses, and the parser is explicitly tolerant of 0.6-versus-0.7
   layout differences — which means the layout matters. The summary records the
   system metadata MangoHud chose to write, but not the MangoHud version itself,
   so a future re-parse cannot tell which layout produced a given log.

7. **`orchestration_identity()` hashes this file, so editing `canary.py` invalidates
   every existing qualification summary.** That is intentional (a changed gate must be
   re-run), but it means the 2026-09-08 qualification is tied to the exact code that
   produced it; a later refactor requires a fresh `--mode qualify` on the device.
8. **The loop-body shape limits what B/C timing can resolve.** The specimen's loop
   issues three or four instructions per iteration, so the pair removes one VALU issue
   from a scalar-dominated body; see the BK-003 prediction before choosing a budget.
