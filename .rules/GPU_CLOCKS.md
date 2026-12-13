# GPU clocks, in-kernel counting and quiet runs

User requirements of 2026-11-02. Rationale, sources and examples:
[GPU quiet run and clocks plan](../docs/plans/GPU_QUIET_RUN_AND_CLOCKS.md). Owner:
`scripts/gpu_quiet_run.py`. Agents may run `--self-test`, `--dry-run` and
`scripts/clock/<profile>.sh`. The last runs only through the root-owned helper the user
installed (`scripts/install_gpu_clock_helper.sh`, passwordless for exactly `--set
<profile>`). Agents never type or request a password or install, refresh or revoke the
helper. They start quiet runs only through `run_quiet_battery.sh`, only when the user installed
the helper with `--allow-quiet-runs` (user permission 2026-11-02, battery in batches of 3–5
units) and its pinned copy matches the repository; otherwise starting a quiet run is the
user's action. A skill, plan or this file is not authorization.

`--set` (and `scripts/clock/*.sh`) leaves a profile applied for exploration and logs it
to `data/gpu_quiet/manual-set.jsonl`. Timings taken that way are exploratory only. Return
to `auto` (`scripts/clock/auto.sh`, or `--for SECONDS` when setting) before a quiet run.

## Quiet run: how a timed microbenchmark is executed

1. One invocation runs at most **120 s** of benchmark work (`MAX_RUN_S`). Design every
   timed unit so its whole profile rotation fits with ≥30% margin; never raise the limit.
2. Before anything changes, the script refuses if: a game runs (never killed), an
   unrecognized GPU client exists, the level is not `auto`, the lease is held, junction is
   within 25 °C of its limit, a previous run is unrestored, or a needed reference or
   OverDrive is missing.
3. It closes the user's network applications (`CLOSE_APPS`: Steam via `steam -shutdown`,
   Discord, Telegram, sync clients…) after confirmation. Browsers (librewolf) and editors
   stay. Adding a name to either list is a recorded decision, not a way to pass a run.
4. It arms an independent systemd timer, then switches to text console 9: logind
   deactivates the graphical session and the compositor stops rendering. Detachment is
   verified (`Active=no`, active VT), otherwise the run aborts.
5. Per step: set the clock profile, flush dirty pages (`sync`), settle 2 s, require idle
   (median busy ≤3%), run the command **as the user** with `TCC_QUIET_RUN`,
   `TCC_CLOCK_PROFILE`, `TCC_CLOCK_TARGET_MHZ` and `TCC_QUIET_DEADLINE_S`, sample telemetry
   every 100 ms into memory. The clock is verified from the command's **in-window evidence**
   (`<run_dir>/stepNN.clock.json`: gpu_metrics current clocks read inside its timed windows,
   ≥20 samples); hwmon is the fallback and stays recorded. Under `manual` the GPU drops its
   clock in host gaps between repetitions, so 100 ms hwmon averages read low although the
   timed work ran at the target (quiet_battery02: hwmon 2000–2164 MHz, in-window 2265–2269).
6. Abort on: budget overrun (process group killed), non-zero exit, console switched,
   junction within 10 °C of its limit, any write failure. Restore always runs: kill the
   benchmark, OD reset, level `auto`, original console, timer stopped.
7. The watchdog restores at most budget + 30 s after detaching even if the script hangs
   or dies. Emergency return is Ctrl+Alt+F<original VT>, which invalidates the run.
8. A run is valid only if `result.json` has `valid: true`: no abort, every step exited 0
   and passed clock verification. A killed or aborted step's artifacts are never data.

## Clock profiles

| Profile | Setting | Purpose |
|---|---|---|
| `max` | `manual` + `pp_dpm_sclk`/`pp_dpm_mclk` masked to the top DPM level (2213/1218 MHz on the RX 7800 XT) | stock maximum without the firmware boost above it (`auto` boosts to ~2.6 GHz); **reference** |
| `both6` | `manual` + OverDrive min=max at ×≤1.06 of the reference, shader and memory together | combined clock sensitivity |

User decision 2026-11-02: only these two. The user runs the same battery once per profile
(`run_quiet_battery.sh --profile max|both6`), on different days; `max-od`, `sclk6` and
`mclk6` were removed.

- The reference is **measured**, never assumed: `--calibrate` runs a load under `max` and
  records the median in-window sclk/mclk (≥20 samples) in `data/gpu_quiet/reference.json`
  (2267/1218 MHz from hwmon on 2026-11-02, superseded; a reference from another signal or
  profile is refused). Recalibrate after any kernel, firmware or driver
  change; the script refuses a reference from another kernel or another profile.
- `standard` (`profile_standard`, ~1534 MHz here) stays available to `--set` only. User
  decision 2026-11-02: it is too low to be useful and is not a quiet-run step.
- Never more than +6% over the reference, never outside `OD_RANGE`; targets are floored.
  Only frequency is written: never voltage, power limit or fan. Restore is `auto` + OD reset.
- OD profiles need OverDrive (`amdgpu.ppfeaturemask` bit `0x4000`, a kernel parameter and
  reboot). It is off by default; enabling it is the user's decision. Until then only
  `max` can run. An unverified `pp_od_clk_voltage` layout is refused, not guessed.
- First use of each OD profile is a ≤10 s smoke step before any real campaign.
- `max` against `both6` is an unpaired, cross-battery comparison: report each battery's
  own A/A noise floor and run-level CIs, and compare medians with a run-resampled interval.
  Without an OD-at-reference control, a `both6` difference includes any OverDrive-mechanism
  effect; say so.

## Nothing perturbs the measurement

User requirement 2026-11-02: while timed work runs, nothing else writes, parses or stalls.
- Telemetry is held in memory (`gputelemetry.Sampler(buffered=True)`, the quiet run's own
  sampler) and written after the step; telemetry is joined to rows after timing.
- Dirty pages are flushed before each step's settle, so writeback of earlier output never
  lands inside timed work. Output files are written only between timed regions.
- Reports, summaries and CSVs are built only after the battery (or a unit's 10 runs), never
  between steps. Sampling is as slow as its purpose allows (hwmon 10 Hz; gpu_metrics every 10 ms,
  keeping only refreshed tables, so each 50-100 ms repetition gets 5-10 readings). Each
  gpu_metrics read is an SMU table fetch costing ~0.5-0.8 ms CPU (driver cache ~5-6 ms);
  faster polling buys resolution, not accuracy, and is for diagnostic batches.
- Under `max` the engine deep-sleeps in the host gap before each timed repetition; the
  wake-up costs <= ~0.2 ms per repetition (qf01_diag_preroll02, runner `--preroll`), the
  same in every slot. Telemetry summaries use `busy_mhz` (readings >= 500 MHz and >= 50%
  activity), so naps and averaged ramps do not count as the clock of the timed work.
  `profile_standard`/`profile_peak` disable deep sleep but not the load-dependent 1-2.5%
  clock reduction; `pp_features` is read-only and OverDrive is off at boot on this card.
- New perturbation sources found in a run are fixed in the owner and named here.
  quiet_core01_max found two: the session registry was rewritten and validated after every
  runner dispatch (steps grew 0.2 s per run; `Session.deferred_saves()` now saves once per
  step and per planned unit), and the runner read its uncached output mapping element by
  element (700 ms host gap per `vram` repetition, in which the clock fell to deep sleep; it
  now copies the buffer once and checks host memory).

## Work that yields insight, not volume

User requirement 2026-11-02 ("best compute per second"): every timed second must buy a
statistic or a question's answer. No long loops repeated for their own sake unless a cited
source shows the length is needed.
- Size a unit from its purpose: the clock check needs ≥20 in-window samples (2 s of timed
  work per step, ≥3 repetitions); the statistics need 10 runs. More needs a written reason.
- Pack units into one quiet run when their steps fit (≤80% of the step limit, run ≤84 s);
  each unit keeps its own palindromic A/A. Report time estimates before a battery
  (`run_quiet_battery.sh --dry-run`). A pack that overruns its step budget is split, not
  retried unchanged; the ETA learns only from passing runs.
- Size batches at the reference clock, not the rehearsal's boost clock.
- A case whose time is dominated by something other than its question (for example loop
  overhead in a latency case) is flagged in its report and queued for redesign, not lengthened.
  The battery still runs every eligible unit with its full ladder (user decision 2026-11-02:
  no consolidated subset; a full battery must fit 4 h).
- Prefer slope designs (two loop lengths) over long single lengths when launch/drain cost
  could be confused with the effect.

## Counting clocks correctly

- **In-kernel cycles:** GLSL `clock2x32ARB()` (`GL_ARB_shader_clock`, Vulkan
  `shaderSubgroupClock`). On gfx11 ACO emits `s_getreg_b32 hwreg(HW_REG_SHADER_CYCLES,0,20)`:
  a **20-bit** count of graphics-core clocks, not synchronized across SIMDs (RDNA3 ISA
  §3.4.10). Use deltas within one wave only; Δ = (end − start) mod 2²⁰. The read costs about
  8 cycles (SALU).
- **In-kernel real time:** `clockRealtime2x32EXT()` (`GL_EXT_shader_realtime_clock`,
  `shaderDeviceClock`) → `s_sendmsg_rtn_b64 REALTIME`: 64-bit, constant frequency
  ("typically 100 MHz", independent of shader/memory clocks). Calibrate its frequency
  per session against Vulkan timestamps; do not assume 100 MHz.
- Store raw start/end of **both** counters per wave (one elected lane), never only deltas.
- A measured region must stay below 2¹⁹ cycles at the highest tested clock; reject a sample
  whose calibrated REALTIME interval, including a validated resolution bound, implies more (wrap). Prove in the final ISA that the reads bracket
  exactly the measured instructions, with start REALTIME completion before cycle reads and waits consuming final results.
- Effective clock per wave = Δcycles ÷ Δrealtime-seconds. It must match the profile target
  within 2%; otherwise the sample's clock state is unverified.
- Subtract only the median of a same-dispatch, same-profile empty region (two adjacent
  reads); report raw and corrected values. Cycles include time a resident wave does not
  issue: latency claims use one wave per SIMD and report min/median/p90.
- Dispatch time comes from Vulkan timestamps × `timestampPeriod` with valid-bit checks.
  Never convert dispatch time to cycles with a nominal clock.
- sysfs/hwmon (`freq1_input` sclk, `freq2_input` mclk, `gpu_busy_percent`) is telemetry that
  verifies state; a level/pp_dpm readback is a request, not proof of the under-load clock.
- Busy/idle comes from DRM fdinfo engine time (`drm-engine-*`), not `gpu_busy_percent` or
  gpu_metrics `average_gfx_activity`: both read a constant ~100% under `profile_standard` on
  the idle RX 7800 XT (Navi 32, measured 2026-11-02), so they cannot show idle or load under a profile.

## Cycle counter as a required control

Every timed microbenchmark has a **clocked twin**: the same source compiled with `CLOCK=1`,
bracketing its measured loop with the reads above. The timed arm is `CLOCK=0`. The twin
qualifies only if all of these hold:
- outputs pass both oracles;
- the work-loop ISA equals the `CLOCK=0` arm apart from the bracket reads, and the reads
  surround the measured loop;
- every wave's effective clock is within 2% of the profile target;
- the paired dispatch-time ratio `CLOCK=1 / CLOCK=0` is inside the frozen equivalence
  margin.

A case whose twin fails any of these is not timed confirmatorily. The procedure per owner
is in the [cycle counter plan](../docs/plans/CYCLE_COUNTER_INSTRUMENTATION.md).

## Repetition and noise (at least 10 runs)

- Every reported timing, exploratory or confirmatory, uses **≥ 10 independent runs** per
  case and profile. A run is one complete invocation: its own process, pipeline creation
  and full profile rotation. Repetitions or batches inside a run are not runs.
- Report per case and profile: n, median, mean, SD, CV %, MAD, min, max. Also report the
  median paired ratio with its 95% bootstrap interval, resampling whole runs. The
  palindromic rotation gives two paired blocks per profile per run, so 10 runs are the 20
  blocks METHODOLOGY recommends.
- Noise floor: the within-run A/A (the two occurrences of one profile in the palindrome)
  and the across-run CV of the reference. An effect smaller than twice the A/A interval
  half-width is reported as within noise. If the reference CV exceeds 2%, the case is
  `unresolved` until the noise source is found.
- For the clocked twin, also report the per-wave cycle spread (min, median, p90, CV) per run.
- Never drop or trim runs. An invalid run (`valid: false`) is listed and replaced by an
  additional run. Freeze n before data; do not add runs to rescue a borderline interval.

## Bottleneck attribution from the profiles

Combined elasticity e_b = ln(T_max / T_both6) / ln(1.06), from the two batteries'
run-level medians. e_b ≈ 1: bound by the core/memory clocks; e_b ≈ 0: insensitive (fabric,
fixed latency or launch cost). With both clocks raised together, sclk-bound and mclk-bound
cannot be told apart; that needs separate profiles, removed by user decision. Classify only
if the ratio's 95% interval is within ±1%; otherwise `unresolved`. The fabric clock is not
controlled: record it where exposed. A power-limited step fails clock verification instead of being attributed.

## Order and blocks

Each invocation runs two steps of one profile; step 1 reverses the order of the packed units
and of their combinations (palindrome), so drift cancels within the unit. Repeat
invocations for the block budget in METHODOLOGY; every invocation is a complete unit.
Timing claims still need every METHODOLOGY gate; the quiet run supplies clock control
and isolation evidence, not correctness, A/A calibration or review.
