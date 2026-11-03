# GPU clocks, in-kernel counting and quiet runs

User requirements of 2026-11-02. Rationale, sources and examples:
[GPU quiet run and clocks plan](../docs/plans/GPU_QUIET_RUN_AND_CLOCKS.md). Owner:
`scripts/gpu_quiet_run.py`. Agents may run `--self-test`, `--dry-run` and
`scripts/clock/<profile>.sh`. The last runs only through the root-owned helper the user
installed (`scripts/install_gpu_clock_helper.sh`, passwordless for exactly `--set
<profile>`). Agents never type or request a password, install or edit the helper, or start
a quiet run; those are the user's actions. A skill, plan or this file is not authorization.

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
5. Per step: set the clock profile, settle 2 s, require idle (median busy ≤3%), run the
   command **as the user** with `TCC_QUIET_RUN`, `TCC_CLOCK_PROFILE`,
   `TCC_CLOCK_TARGET_MHZ` and `TCC_QUIET_DEADLINE_S`, sample telemetry every 100 ms.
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
| `standard` | `profile_standard` (amdgpu: fixed per-ASIC level, clock/power gating off) | AMD's documented profiling state; reference |
| `standard-od` | `manual` + OverDrive min=max at the measured reference | control: the OD mechanism alone must not change time |
| `sclk6` | shader clock ×≤1.06, memory at reference | shader-clock sensitivity |
| `mclk6` | memory clock ×≤1.06, shader at reference | memory-clock sensitivity |
| `both6` | both ×≤1.06 | interaction |

- The reference is **measured**, never assumed: `--calibrate` runs a load under
  `profile_standard` and records median under-load sclk/mclk (≥20 samples with busy ≥90%)
  in `data/gpu_quiet/reference.json`. Recalibrate after any kernel, firmware or driver
  change; the script refuses a reference from another kernel.
- Never more than +6% over the reference, never outside `OD_RANGE`; targets are floored.
  Only frequency is written: never voltage, power limit or fan. Restore is `auto` + OD reset.
- OD profiles need OverDrive (`amdgpu.ppfeaturemask` bit `0x4000`, a kernel parameter and
  reboot). It is off by default; enabling it is the user's decision. Until then only
  `standard` can run. An unverified `pp_od_clk_voltage` layout is refused, not guessed.
- First use of each OD profile is a ≤10 s smoke step before any real campaign.
- `standard` and `standard-od` must agree (paired ratio within the frozen equivalence
  margin) before any +6% result is interpreted.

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
  whose REALTIME interval implies more (wrap). Prove in the final ISA that the reads bracket
  exactly the measured instructions, including the wait that consumes the last result.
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

Elasticity e = ln(T_ref / T_profile) / ln(f_profile / f_ref) per clock, from paired
per-block ratios. e ≈ 1: bound by that clock; e ≈ 0: insensitive. The categories
`sclk-bound` (e_s ≥ 0.8), `mclk-bound` (e_m ≥ 0.8), `neither` (both < 0.2) and `mixed`
are judgments frozen before data. Classify only if each ratio's 95% interval is within
±1%; otherwise `unresolved`. `both6` checks additivity (e_b ≈ e_s + e_m). The fabric
clock is not controlled: record it where exposed and name it as an alternative for
`neither`. A power-limited step fails clock verification instead of being attributed.

## Order and blocks

Use a palindromic rotation inside each invocation (for example `standard-od,sclk6,mclk6,
both6,both6,mclk6,sclk6,standard-od`) so drift cancels within the unit. Repeat
invocations for the block budget in METHODOLOGY; every invocation is a complete unit.
Timing claims still need every METHODOLOGY gate; the quiet run supplies clock control
and isolation evidence, not correctness, A/A calibration or review.
