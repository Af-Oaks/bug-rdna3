# Plan: A1.2 re-run and telemetry-recorded timing (2026-10-24)

Written at the user's direction: do step 1 (re-run A1.2) and step 2 (timing) without
waiting for the root clock grant. Instead, record per second what the clock, the
engine and the caches did, and read every duration next to them. The pinned path
stays in place, optional. The grant is no longer a precondition for producing timing
data; it remains the precondition for a frozen-rule verdict.

## Step 1: A1.2, static A/B/C across five titles

| | |
|---|---|
| What | `tcc experiment run A1.2`: stock (A) vs wave32 (B) vs wave32-without-VOPD (C) on solcesto, mechabellum, remnant2, sottr, 007firstlight. Every pipeline is recompiled; nothing executes |
| Why again | The 2026-10-06 run was rejected because replay coverage was broken (0.2–100% per title). Coverage is fixed (patched replayer, D24 remap, A1.1 ≥95.6% raw) and two of the five corpora grew today |
| Answers | Per title: how much is wave64 by default (no VOPD possible), what moves 64→32 under B, how many pairs form, and what B costs in VGPRs, occupancy and spills |
| Use | Only after `tcc experiment review A1.2 --run <id> ...` records its cross-checks |

## Step 2: timing with telemetry instead of a pin

### What is recorded, per timed repetition

| Signal | Source | Root? | Meaning |
|---|---|---|---|
| GPU duration | Vulkan timestamp queries around a serialized batch of dispatches | no | Time per dispatch |
| Clock (MHz), ~400 samples/s | sysfs `gpu_metrics` v1.3, `core/gputelemetry.py` | no | What the clock did during that window; `clock_cv` shows whether it held still |
| Estimated core cycles | ∫ clock dt over the window | no | Duration with the clock divided out. Valid when the clock is steady; a ramp inside the window is weighted by time held |
| Graphics / memory-controller activity %, power, hotspot, throttle bits | same table | no | How busy the engine and memory were, and whether the firmware limited anything |
| Occupancy the compiler allocated for | RADV statistic `Subgroups per SIMD` (with VGPRs/SGPRs) | no | The quantity ACO's scheduler protects: waves per SIMD the register allocation permits |
| Waves, instructions, VALU/SALU busy, L0/L1/L2 cache hit ratio, VRAM bytes | `VK_KHR_performance_query`, telemetry-only RADV build (`scripts/build_mesa_perf.sh`) | no | What the hardware counted for one dispatch |

The pinned RADV (6e3d805) exposes the performance query only on GFX10.3. The
telemetry build enables it on GFX11, corrects the one select that moved
(TCP REQ_MISS, taken from Mesa's own GFX11 SPM table) and guards a NULL `select1`
on GFX11's SQ blocks that segfaulted. It is used only for counter passes.
**Status 2026-10-25:** passes complete. Each counter is now judged by its own
known-answer test (`counter_check`, MB-007).
- GPU active cycles is valid as relative work only.
- VRAM write bytes are valid after ÷1.5.
- The L0/L1/L2 hit ratios do not rise on a warm L2 re-read, so they are not used.
- VRAM read bytes and the SQ counters read 0.

Cache behavior therefore comes from timing, through a working-set sweep in VRAM, or from SPM/RGP. Two checks are applied before any counter is used: the code it compiles
must be byte-identical to the stock driver's, and the wave counter must equal the
exact launched wave count.

### The mutation matrix

`tcc microbench fp32-vopd --mode explore` (definition: `src/microbench/fp32_vopd/explore.json`).

- **Profiles (compiler mutations):** stock (wave64), stock-novopd, stock-nosched,
  stock-llvm, stock-wave32 (reference), stock-wave32-novopd, -noilp, -nosched,
  -presched-only, -forcewait.
- **Cases (occupancy sweep):** 8, 120, 480 and 1,920 wave32 waves on 120 SIMDs. This
  runs from no latency hiding up to the 16 waves/SIMD the allocation permits.
  Batches are sized so a repetition lasts about 100 ms (25 ms was tried first; the
  clock ramp and the firmware table's 5–7 ms lag spoiled a quarter of each window).
- **Design:** 8 blocks. Every block runs every profile plus an A/A twin of the
  reference in rotated order, 3 warmups and 5 timed repetitions each.

### How a reading is made

1. **Identical code is a null control.** The ISA digest is compared with the reference. Same code means any difference is noise.
2. **The A/A twin is the noise floor.** The reference runs twice per block in separate processes. A profile "moves" only when its block-ratio 95% interval excludes both 1 and the twin's interval.
3. **Time ratio and cycle ratio are read together.** If they agree, the clock did not confound the comparison. If only the time ratio moves, the clock did.
4. **Counters say why.** For example: VALU busy rises when pairs are formed, cache hit ratios differ, or instructions per wave-iteration drop with VOPD.

### What these results can and cannot mean

- They can point at which mutation moves time, in which occupancy regime, and with which counter signature. They are leads for the pinned experiment and choose its cases.
- They are not frozen-rule verdicts (`equivalent` / `practical_improvement` in `experiment.json`). They are not game effects. They are not "VOPD is worth X%": the specimen is two add chains.

## Order of execution

1. Collect Armored Core VI and rebuild its corpus. *(Done 2026-10-24: graphics 9,018 → 9,028.)*
2. Run A1.2 in the background at 15 threads. *(Done 2026-10-25: run `20261025-023843`,
   ACCEPTED; results in `docs/findings/rdna3-behavior/INCREMENTS.md` MB-005.)*
3. After A1.2 releases the CPU, run `bash scripts/build_mesa_perf.sh 15` (telemetry RADV), then `tcc microbench fp32-vopd --mode build` (the runner changed, so there is a new build digest).
4. Shakedown: `--mode explore --profiles stock-wave32,stock-wave32-novopd --cases w8 --blocks 2`.
5. Full explore run; read `summary.csv` and `counters.csv`; record an MB increment.
   *(Done 2026-10-25: run x1, MB-006.)* What it showed:
   - The specimen's loop is 6 instructions, 1 of them VALU. At low occupancy each instruction costs exactly one cycle: VOPD is −4%, and stock ACO's in-loop `s_waitcnt` is +4%.
   - At full occupancy VOPD does nothing, and wave64 is 33% fewer cycles, because loop control is shared across 64 lanes.
   - So the specimen measures loop overhead. Step 6 is now the priority.
   - *Correction (MB-007):* x1's buffers sat in system RAM, so its full-occupancy rows include PCIe traffic.
6a. *(Done 2026-10-25, MB-007.)* The unroll ladder (`--unroll 4|16|32`), the counter known-answer check and buffer placement (`--memory vram`).
   - With U=32 in VRAM, VOPD saves 1.77–1.88× in cycles and 1.58–1.70× in energy once the VALU is the bottleneck. ACO's model says 1.99×.
   - The firmware clocks the slower code 20% higher, so time shows only 1.5×.
   - wave64 equals wave32+VOPD.
   - No cache-hit counter passes its known-answer test on gfx1101.
6b. *(Done 2026-10-25, MB-008.)* Cache behavior from time: `--mode cache-sweep`.
   - Steps fall at the L0/GL1/L2/MALL capacities.
   - gpu_metrics UMC activity is validated as the DRAM-miss signal.
   - Static census: 39–84% of A1.2 stages are VALU-dense.
   - Next: a mixed-opcode wave32+VOPD vs wave64 ladder.
6c. *(Done 2026-10-25, MB-009.)* Opcode ladder (`--mix 1..4`) and the UMC-derived on-chip hit rate.
   - wave64 ≥ wave32+VOPD except on transcendentals.
   - Next: the transcendental share of VALU-dense stages per title (Track A), then replay chosen real pipelines.
6d. *(Done 2026-10-25, MB-010.)* Counters and corpus.
   - L0/L1/L2 counters are validated, and MB-007's verdict is corrected.
   - Whole-run ledger: `--mode report --label a,b`.
   - 22-title transcendental census: 3–8% of dense VALU.
   - Prediction: forced wave32 does not beat the default except possibly slaythespire2.
   - Next: replay real pipelines under A/B.
6e. *(Done 2026-10-25, MB-011.)* Armored Core VI end to end.
   - A1.2 and A1.3 run on AC6 and ACCEPTED.
   - AC6's dense mix timed under 7 profiles (`--mix 5`): wave64 is 0.62–0.64× forced wave32 in cycles, which calibrates ACO's model (0.639).
   - Next: a memory-bearing AC6-profile kernel.
6f. *(Done 2026-10-25, MB-012.)* AC6 with memory traffic (`--mix 6 --wset 16|20|24 --memory vram`).
   - Cache hits summed per benchmark: ≥99.8% / ≥99.6% / 50% on-chip.
   - Regime-dependent sign flips of wave64, `force-waitcnt` and the scheduler.
   - Remaining: executing AC6's real pipelines (user decision: GPU-hang risk), and the pinned grant.
6. **Next specimens.** Mutations only matter where the code gives them something to act on. In order:
   - an unroll/ILP-width ladder: independent FP32 chains of growing width per iteration, so the VALU, not loop control, dominates. This gives the VOPD opportunity curve and the wave32+VOPD vs wave64 crossover;
   - a register-pressure kernel, where B's 25–43% VGPR growth (A1.2) costs occupancy;
   - a memory-bound kernel, where cache behavior moves (needs working counters or another cache signal);
   - a Track A corpus count of loop bodies that start with a wait for pre-loop memory operations (the `force-waitcnt` lead).
7. **Pinned path.** If the user installs the grant, the same cases run through `timed_contrast` with the frozen rules. The exploratory results choose which contrasts are worth that time.
