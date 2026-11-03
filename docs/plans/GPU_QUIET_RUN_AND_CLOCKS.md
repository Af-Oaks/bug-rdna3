# GPU quiet runs, clock profiles and in-kernel clock counting

Status 2026-11-02: quiet_battery01 (MB-039.full/.low, 10 valid runs each) ran under
`profile_standard`. Revision the same day, by user decision: the reference profile is now
`max` (top DPM level 2213/1218 MHz, no boost), `profile_standard` is out of the battery,
`standard-od` is renamed `max-od`; telemetry is buffered in memory and dirty pages are
flushed before each step. After quiet_battery02 (same day): the clock is verified from
in-window evidence written by the step, units are packed per quiet run, and the load floor
is 2 s. Later the same day (user decision): only `max` and `both6` (OverDrive, sclk and mclk
+6% together) remain, run as separate batteries by the user; `max-od`, `sclk6` and `mclk6` are
removed, so the per-clock attribution below is historical. After quiet_core01_max (user
decision): the battery is every eligible unit with its full ladder (59 units, ≤4 h), not the
consolidated 22-unit selection. Where this plan still says `standard`, read `max`;
[.rules/GPU_CLOCKS.md](../../.rules/GPU_CLOCKS.md) is current.
Rules: [.rules/GPU_CLOCKS.md](../../.rules/GPU_CLOCKS.md). Owner:
[`scripts/gpu_quiet_run.py`](../../scripts/gpu_quiet_run.py). Skill: `gpu-quiet-run`.
This plan explains the decisions, the evidence behind each rule and what remains
unverified. No timed shader or timed region was changed by this work; after quiet_core01_max
the runner's host-side readback check copies the output once (shorter host gaps only).

## 1. User decisions recorded here (2026-11-02)

1. **HIP/ROCm is not used.** HIP cannot express the corpus shader patterns
   (texture sampling, interpolation, exports, descriptor heaps). Vulkan already exposes
   the same in-kernel clock counters (section 4), so the paper-style cycle method stays
   in the Vulkan microbenchmarks.
2. **Timed microbenchmarks run with the desktop detached from the GPU** by a script that
   closes network applications first (Discord, Steam, …). Browsers such as librewolf stay.
3. **Clock profiles:** AMD's standard profiling state, plus shader-clock, memory-clock
   and both clocks raised by **at most 6%** each. The small step avoids instability and
   shows which clock each microbenchmark depends on.
4. **No microbenchmark invocation may exceed 2 minutes.** A watchdog always terminates
   the test and returns GPU and desktop control to the user.
5. Only docs, rules and scripts are written for this step; benchmark code is unchanged.

## 2. Machine facts this design depends on (read 2026-11-02)

| Fact | Value | How it was read |
|---|---|---|
| GPU | RX 7800 XT, card1, `0x747e`, the only display adapter | `lspci -nn` |
| CPU graphics | none (Ryzen 7 5700X): the desktop must render on the 7800 XT | `rocminfo`, `lspci` |
| Desktop | GNOME on Wayland, user session on `tty2` (logind session 3) | `loginctl list-sessions` |
| Performance level | `auto`; file mode 644 root (no grant installed) | sysfs |
| Shader clock levels | deep sleep 30 MHz, 500, 2213 MHz | `pp_dpm_sclk` |
| Memory clock levels | 96, 456, 772, 1218 MHz | `pp_dpm_mclk` |
| OverDrive | **off**: `ppfeaturemask = 0xfff7bfff` (bit `0x4000` clear), no `pp_od_clk_voltage` | sysfs |
| Clock telemetry | hwmon2 `freq1_input` (sclk Hz), `freq2_input` (mclk Hz), temps labelled edge/junction/mem, junction crit 110 °C | sysfs |
| Vulkan clocks | `VK_KHR_shader_clock` with `shaderSubgroupClock` and `shaderDeviceClock` true | `vulkaninfo` (stock RADV) |
| Vulkan timestamps | `timestampPeriod = 10` ns (100 MHz), 64 valid bits on compute-capable queues; `VK_KHR_calibrated_timestamps` present | `vulkaninfo` |
| Kernel | 7.0.0-38-generic | `uname -r` |
| GPU clients now | gnome-shell, Xwayland, mutter-x11-frames, ibus-x11, librewolf (+ RDD Process), steam, steamwebhelper, Discord | `scripts/gpu_quiet_run.py --dry-run` |

Discrete DPM levels are far apart (772→1218 MHz is +58%), so a +6% step **cannot** be made
by choosing levels; it needs OverDrive frequency limits. The kernel documentation
(<https://docs.kernel.org/gpu/amdgpu/thermal.html>) states:
- the profiling levels disable clock and power gating;
- `profile_standard` "sets the clocks to a fixed clock level which varies from asic to asic";
- `profile_peak` sets all clocks to the highest levels;
- `pp_od_clk_voltage` exposes `OD_SCLK`/`OD_MCLK` minimum and maximum (and `OD_FCLK` on
  some SMU13 parts) with `OD_RANGE` limits, edited by `s`/`m` index-clock lines, committed
  by `c` and reset by `r`, after selecting `manual`.

## 3. The quiet run (what the script does)

Flow of `sudo python3 -I scripts/gpu_quiet_run.py --profiles P1,P2,... --label L -- CMD`:

1. **Preflight (read-only, also `--dry-run`).** Refuses unless all of these hold:
   - one AMD device `0x747e` at level `auto`;
   - a readable junction temperature at least 25 °C below its limit;
   - no game process (`*.exe`, wine, gamescope, pressure-vessel, Steam reaper);
   - no unrecognized GPU client;
   - a free lease;
   - no unrestored earlier run;
   - for OD profiles: OverDrive enabled, a same-kernel reference, and a parsed OD table
     whose targets lie within `OD_RANGE`.
2. **Close network applications.** It lists the user's processes in `CLOSE_APPS` and asks
   for confirmation (`--yes` skips the question).
   - Steam gets `steam -shutdown`; the others SIGTERM, then SIGKILL after 15 s.
   - It verifies that none remain. Closed applications are not restarted.
   - Games are never killed: the run refuses instead, because killing a game can lose progress.
3. **Arm the watchdog.** A transient systemd timer
   (`tcc-gpu-quiet-wd-<run-id>`) runs `--restore` at budget + 30 s. It lives outside the
   script process, so a hung or killed script still gets restored.
4. **Detach.** `chvt 9` moves the console away from the graphical session.
   - logind marks the session inactive, mutter drops DRM master and stops rendering;
     applications (librewolf, the terminal that launched the script) keep running.
   - The script verifies `Active=no` and the active VT, writes a banner on tty9 and aborts
     if detachment failed.
5. **Per profile step.**
   - Write the level (`profile_standard`, or `manual` + OD min=max).
   - Settle 2 s and require idle: median engine busy ≤ 3% over 5 samples, from DRM fdinfo
     engine time (`gpu_busy_percent` reads ~100% under `profile_standard`; .rules/GPU_CLOCKS.md).
   - While CMD runs, console 9 shows step/run/battery bars with ETA, redrawn once per second
     by the CPU (fbcon); battery numbers come from the orchestrator's `--progress` JSON and
     are display only. The engine meter rescans young processes every read, so one-call
     runner processes (<1 s) are counted.
   - Start CMD **as the user** in its own process session, with `TCC_QUIET_RUN`,
     `TCC_QUIET_RUN_DIR`, `TCC_QUIET_STEP`, `TCC_CLOCK_PROFILE`, `TCC_CLOCK_TARGET_MHZ` and
     `TCC_QUIET_DEADLINE_S`.
   - Sample hwmon and busy every 100 ms.
   - Kill the process group if the remaining budget runs out or the junction comes within
     10 °C of its limit.
6. **Verify each step.** The median under-load sclk and mclk (interior of sustained engine-activity segments, `load_rows`) must be within
   2% of the target, from at least 20 load samples. Otherwise the step reads `mismatch` or
   `unverified-*`. Exit code 0 and an unchanged console are also required.
7. **Restore (always; idempotent; serialized by a file lock).**
   - SIGTERM the main script if the watchdog is the caller, then kill the benchmark group.
   - OD `r` and `c`, then level `auto`.
   - `chvt` back to the original console.
   - Stop the timer and chown the run directory to the user.
8. **Evidence.** In `data/gpu_quiet/runs/<run-id>/`:
   - `events.log`;
   - per-step output logs and `telemetry.csv`;
   - `result.json` (preflight, closed apps, steps, clock verification, abort reason,
     restore record, `valid`).

   State lives in `/run/tcc-gpu-quiet/<run-id>.json` (root-only tmpfs). Manual recovery is
   `sudo python3 -I scripts/gpu_quiet_run.py --restore <that file>`.

**User escape hatch:** Ctrl+Alt+F2 returns to the desktop at any time; the script sees the
console change and aborts and restores. If the machine itself hangs, nothing in user
space can help; the clock steps are kept small for that reason.

## 4. Counting clocks inside a kernel

RDNA3 ISA guide, §3.4.10 "Time" (p. 27 of the Feb 2023 guide, `pdf_context/`):
- "TIME" measures cycles in graphics core clocks with a **20-bit** counter read by
  `S_GETREG ... SHADER_CYCLES`. It "is not synchronized across different SIMDs and should
  only be used to measure time-delta within one wave". The read goes through the SALU,
  with a typical latency of about 8 cycles.
- "REALTIME" is a 64-bit counter from the clock generator at a constant frequency
  ("typically 100MHz"), independent of shader or memory clocks. It is read with
  `S_SENDMSG_RTN_B64 ... REALTIME` followed by `S_WAITCNT LGKMcnt == 0`.

The Vulkan route on this driver (Mesa `6e3d8057357e`, `src/amd/compiler/instruction_selection/
aco_select_nir_intrinsics.cpp:4703`):
- the subgroup-scope `shader_clock` on GFX10.3+ becomes
  `s_getreg_b32 hwreg(HW_REG_SHADER_CYCLES, 0, 20)`, with the high word zero;
- the device scope on GFX11 becomes `s_sendmsg_rtn_b64 ... REALTIME`.

A scratch HIP compile on 2026-11-02 showed HIP's `clock64()` emits the same `s_getreg`.
HIP gives no better counter; this is one reason for decision 1.

### How a kernel reads them

```glsl
#extension GL_ARB_shader_clock : require            // clock2x32ARB  -> SHADER_CYCLES
#extension GL_EXT_shader_realtime_clock : require   // clockRealtime2x32EXT -> REALTIME
#extension GL_KHR_shader_subgroup_basic : require
uvec2 r0 = clockRealtime2x32EXT();   // outside: its lgkmcnt(0) wait must not sit in the region
uvec2 c0 = clock2x32ARB();
/* measured region: N dependent operations; its result feeds `acc` */
uvec2 c1 = clock2x32ARB();
uvec2 r1 = clockRealtime2x32EXT();
if (subgroupElect()) stamps[wave] = uvec4(c0.x, c1.x, r0.x, r1.x); // plus r*.y, acc
```

Runners must enable `VkPhysicalDeviceShaderClockFeaturesKHR` (`shaderSubgroupClock`,
`shaderDeviceClock`). That is benchmark code for a later increment.

### Host arithmetic

- Cycles: `dc = (c1 - c0) & 0xFFFFF`. A region must be shorter than 2¹⁹ = 524,288 cycles at
  the highest clock tested: 237 µs at 2,213 MHz. Check with REALTIME:
  `dr = r1 - r0` (64-bit); reject when `dr / f_rt * f_max > 2^19`.
- REALTIME frequency `f_rt`: calibrate per session. Compare the REALTIME span of a long
  dispatch with its Vulkan timestamp span (`timestampPeriod` = 10 ns), or use
  `VK_KHR_calibrated_timestamps`. Record it; never assume 100 MHz.
- Effective clock of a wave: `f_eff = dc / (dr / f_rt)`. Because r brackets c, f_eff is
  slightly low by the bracket overhead; keep regions ≥ 50,000 cycles (bias < 0.1%) or
  correct with the empty-region control. A sample whose f_eff differs from the profile
  target by more than 2% has an unverified clock state.
- Overhead: an empty region (c0 immediately followed by c1) in the same dispatch and
  profile; subtract its **median**; report raw and corrected.
- Latency per operation: `(dc - overhead) / N` with one wave per SIMD (the `low`
  geometry), reported as min/median/p90 across waves. The counter keeps running while a
  resident wave is not issuing, so contended waves inflate cycles.
- Throughput: from dispatch timestamps (operations per second), not from per-wave cycles.

### ISA proof required for each clocked kernel

In the final executable:
- `s_getreg ... SHADER_CYCLES` occurs exactly before the first and after the last measured
  instruction;
- no measured instruction was scheduled outside the bracket;
- the wait that consumes the last result is inside it;
- the REALTIME reads and their `s_waitcnt lgkmcnt(0)` lie outside the cycle bracket.

A clock read can be moved by the compiler like any SALU instruction, so this check is
mandatory (the same lesson as the papers' SASS inspection).

## 5. Clock profiles and the reference

1. **Calibrate first.** `sudo python3 -I scripts/gpu_quiet_run.py --calibrate --label ref --
   CMD`, where CMD is a GPU-saturating load lasting ≥ 5 s.
   - It runs under `profile_standard` and writes `data/gpu_quiet/reference.json` (median
     under-load sclk/mclk, sample count, kernel, run id).
   - What `profile_standard` actually gives on Navi 32 is unknown until this runs. Expect
     something below the 2,213 MHz maximum; that leaves +6% room without overclocking.
2. **Profiles.** `standard` | `standard-od` (OD pinned at the reference: the control) |
   `sclk6` | `mclk6` | `both6`.
   - Targets are `floor(1.06 × reference)`. For example a 2,000/1,218 MHz reference gives
     2,120/1,291 MHz; the script's self-test fixes that arithmetic.
   - Targets outside `OD_RANGE` are refused.
3. **Enabling OverDrive is the user's decision.** It is needed for every profile except
   `standard`:
   - add `amdgpu.ppfeaturemask=0xfff7ffff` (current mask plus `0x4000`) to the kernel
     command line (`/etc/default/grub` `GRUB_CMDLINE_LINUX_DEFAULT`, then `sudo update-grub`
     and reboot);
   - amdgpu may then mark the kernel tainted; check `/proc/sys/kernel/tainted` before and
     after, and record it.
   - Neither the script nor an agent changes boot configuration.
4. **First OD use.**
   - Run `--dry-run` and read the parsed `od_table`: OD_SCLK/OD_MCLK must list 0/1
     (min/max) and `OD_RANGE` must have SCLK and MCLK. Otherwise the script refuses.
   - Then run one ≤ 10 s smoke step per OD profile.
   - Still unverified: whether SMU13 accepts min = max for both clocks. The commit's write
     error would abort and restore.
5. **Control gate.** `standard` vs `standard-od` with the same CMD must be equivalent before
   interpreting +6% results. If not, the OD mechanism itself changes behaviour (e.g.
   gating) and only `standard-od` may serve as the baseline for the +6% profiles.

## 6. Attribution: which clock limits a microbenchmark

For each profile p and clock k, with paired per-block ratios `R = T_ref / T_p`:
`e_k = ln(R) / ln(f_p / f_ref)`. With f exactly +6%, `ln(1.06) = 0.0583`. So a fully
sclk-bound kernel gets ~5.7% faster under `sclk6` (R ≈ 1.06) and an insensitive one stays
at 1.00.

| Pattern | Reading | Example expectation (to test, not assume) |
|---|---|---|
| e_s ≈ 1, e_m ≈ 0 | shader-clock bound (ALU, LDS, on-chip caches in that domain) | MB-036/039 FP chains |
| e_s ≈ 0, e_m ≈ 1 | DRAM bound | MB-027/033 large-probe streams and chases |
| both ≈ 0 | neither: fixed latency in ns, fabric/Infinity Cache clock, launch overhead | cache-resident random access |
| between | mixed; check `both6` ≈ additive | descriptor/heap kernels (MB-025) |

- Classification requires each ratio's 95% interval to be within ±1% (one sixth of the
  largest possible effect). Otherwise the kernel is `unresolved`, and more blocks are
  needed, not a looser threshold.
- The fabric clock (`pp_dpm_fclk`; `OD_FCLK` where exposed) is not controlled; record it.
- A step that hits a power or thermal limit fails clock verification; it is not
  attributed.

## 7. Budget planning (2 minutes)

- 8 steps (a palindromic rotation of the four OD profiles) cost ~3 s each in settle and
  idle checks.
- With a 30% margin (≤ 84 s of planned work), that leaves ~7 s of benchmark per step;
  the low-occupancy ladders (~0.7–13 ms per dispatch) fit tens to hundreds of
  repetitions there.
- Blocks across invocations: repeat invocations to reach the METHODOLOGY block budget
  (20 paired blocks recommended). Each invocation is one complete rotation, so between-run
  drift cancels within it.
- The desktop returns between invocations, so the user regains control at least every
  ~2.5 minutes.

## 8. Not done yet, in order

1. User: review the script; run `--self-test` and `--dry-run`; decide on OverDrive.
2. User: `--calibrate` with a load command (any qualified `validate`-mode loop long enough
   to saturate the GPU for ≥ 5 s).
3. Code increment: teach the microbenchmark timing owners to:
   - refuse confirmatory timing outside a quiet run;
   - read `TCC_QUIET_RUN`/`TCC_CLOCK_PROFILE` and record `result.json`;
   - never pin under a quiet run;
   - run one block per step within `TCC_QUIET_DEADLINE_S`.
4. Code increment: clock-instrumented variants of qualified kernels (MB-036/037/039,
   MB-032/033), with the ISA bracket proof and the runner feature enable.
5. Possible extension: re-check `gpu_busy_percent` and clients between blocks inside a
   step (today only before each step).

Added 2026-11-02 (later the same day):
- `--set <profile>` with the wrappers `scripts/clock/{standard,standard-od,sclk6,mclk6,both6,auto}.sh`
  (exploratory, logged to `data/gpu_quiet/manual-set.jsonl`, optional `--for SECONDS`
  auto-revert);
- the optional `scripts/install_gpu_clock_helper.sh` (root-owned copy + sudoers for exactly
  those six `--set` commands);
- the ≥10-run rule and the clocked-twin control (instructions in
  [CYCLE_COUNTER_INSTRUMENTATION](CYCLE_COUNTER_INSTRUMENTATION.md)).

## 9. Known risks and limits

- Closing applications loses their unsaved state; the list is deliberately small and
  confirmation is asked. Restarting them is the user's choice.
- Detaching via VT switch relies on logind/mutter pausing rendering. The idle gate
  checks it every step. A browser playing media can still use the GPU (video decode or
  compositing in the background) and will fail the idle gate; pause it.
- hwmon clocks are instantaneous samples at 100 ms; they verify the state, not
  per-instruction behaviour. The in-kernel effective clock is the per-wave check.
- `profile_standard` and OD pinning may behave differently (gating, deep sleep); hence the
  `standard-od` control.
- The script runs as root from a user-writable repository. It is reviewed like
  `install_gpuclock_grant.sh`, and only its read-only modes are agent-runnable.
