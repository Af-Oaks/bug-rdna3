# Quiet battery `qf01` — batches of 3–5 units (agent-run, `max`)

User goal 2026-11-02: run the full battery in batches of 3–5 units, analyse each batch, fix
microbenchmarks that are set up wrong, and add corpus-derived microbenchmarks (best, worst
and middle uplift titles). Permission: the agent runs `scripts/run_quiet_battery.sh` itself
through the pinned helper (`install_gpu_clock_helper.sh --allow-quiet-runs`, installed
2026-11-03). Results: `data/microbench/mechanisms/quiet/qf01_bNN/report/` (local).
Analyses: `docs/findings/rdna3-behavior/INCREMENTS.md` (`qf01_bNN` sections).

## Each batch

1. `./scripts/run_quiet_battery.sh --units <ids> --label qf01_bNN </dev/null > <log> 2>&1`
   (run in the background; about 8–15 min per batch; nothing else on the GPU meanwhile).
2. Read `report/summary.json`: valid runs per unit, ratios vs reference and vs first
   value, A/A. Any `[FAIL]`/`[SPLIT]`/`[DROP]` in the log: read the runner line it prints.
3. A unit whose timing answers a different question than its ladder asks (e.g. MB-039.low
   timed its loop) gets a new ladder with a static audit
   (`tcc microbench mechanisms --session S --mode static --ladder MB-x --label ...`), not an
   edit to a qualified kernel.
4. Append a `qf01_bNN` section to INCREMENTS; commit.
5. If `scripts/gpu_quiet_run.py` changed, the user must re-run
   `sudo bash scripts/install_gpu_clock_helper.sh --allow-quiet-runs` first (the battery
   falls back to a password otherwise).

## Status

| Batch | Units | Status |
|---|---|---|
| b01 | MB-013c.full, MB-016.low, MB-039.low, MB-033-medium.low, MB-028.stride_full | 20/20 runs valid; integrity checked; MB-039.low loop-bound → MB-039u; A/A corrected per value |
| b02 | MB-048.full, MB-048.low, MB-048c.full, MB-049.full, MB-039u.low | 50/50 valid and integrity checked; A/A corrected per value; MB-049 LIVE=32 wave contrast within noise |
| b03 | MB-048b.full, MB-048b.low, MB-048c.low, MB-049.low, MB-039u.full | original 0/10 (console switched), retry01 refused (GPU client); **retry02 50/50 valid**, integrity checked; MB-049.low wave32 lead → MB-049v |
| b04 | MB-013a.full, MB-013b.full, MB-014.full, MB-014.low, MB-015.full | 50/50 valid, integrity checked; MB-013a bandwidth null (MB-013c replaces); MB-015 wave contrast confounded by wave64 barrier elision |
| b05 | MB-016.full, MB-017.low, MB-017.full, MB-017b.full, MB-018.low | 50/50 valid, integrity checked; MB-018 VOPD not denser (static re-audit matches timed hashes) |
| b06 | MB-018.full_ic, MB-019.full, MB-020.full, MB-023.full, MB-023.low | 50/50 valid, integrity checked; MB-020 QUAL values compile to identical code (null by construction) |
| b07 | MB-023b.full, MB-023b.low, MB-023c.full, MB-023c.low, MB-024.full | 50/50 valid, integrity checked; wave64 mask cost survives removal of all depctr waits (MB-023b); maskvcc partial |
| b08 | MB-024.low, MB-024b.full, MB-024b.low, MB-025.full, MB-025.low | 50/50 valid, integrity checked; hand-filled TransUse gap undone by the scheduler (MB-024b) |
| b09 | MB-025b.full, MB-025b.low, MB-039.full, MB-037.fp16_full, MB-037.fp16_low | 50/50 valid, integrity checked; MB-037 launch/loop-bound → MB-037u (static gate passed) |
| b10 | MB-036.full, MB-036.low, MB-033-small.full, MB-033-small.low, MB-033-medium.full | 50/50 valid, integrity checked; MB-036 loop-bound → MB-036u; 1 MiB dependent reads faster at full |
| b11 | MB-033-large.full, MB-033-large.low, MB-032-small.full, MB-032-small.low, MB-032-large.full | 50/50 valid, integrity checked; MB-032-small.full dependent 0.47–0.50× (static: code as designed; memory-system effect) |
| b12 | MB-032-large.low, MB-031.full, MB-031.low, MB-030.full, MB-030.low | 50/50 valid, integrity checked; MB-030 non-monotonic, 2 cells unresolved (CV/A/A); MB-031 flat |
| b13 | MB-029.stride_full, MB-029.stride_low, MB-028.stride_low, MB-027.full, MB-027.low | 50/50 valid, integrity checked; stride-16 peak replicated (MB-028/029); MB-027.low 2 cells unresolved |
| b14 | MB-026.full, MB-026.low, MB-025c.full, MB-025c.low | 40/40 valid, integrity checked; fixed-index heap control flat (loop-varying index carries MB-025) |
| b15 | MB-051.full, MB-051.low, MB-050.full, MB-050.low | 40/40 valid (frozen protocol), integrity checked; wave-size gap only at MB-050 LOADS 8 full (0.91), absent in MB-051 |
| b16 | MB-049v.low, MB-049v.full, MB-036u.low | 30/30 valid, integrity checked; novopd reproduces the whole wave64 gap at low occupancy (VOPD); MB-036u.low 1.97–2.49× |
| b17 | MB-036u.full, MB-037u.fp16_full, MB-037u.fp16_low | 30/30 valid, integrity checked; chains hidden at full (1.03–1.04×), FP16 exposed at low (1.49–1.70×, short dispatch) |
| b18 | MB-052.stride_full, MB-052.stride_low | 40/40 valid, integrity and per-cell clocks checked; odd lane spacing 0.45–0.83× power-of-two at full occupancy (alignment) |
| diag | MB-030.full, MB-031.full, MB-049v.full, MB-049v.low (`qf01_diag_clock01` full-resolution, `qf01_diag_clock02` 10 ms telemetry) | 40/40 + 40/40 valid; every cell holds its clock once sampled per refresh; not part of the battery tally |
| diag | MB-030.full, MB-031.full, MB-037u.fp16_low, MB-049v.low, MB-049v.full (`qf01_diag_preroll02`, 5 ms pre-roll) | 50/50 valid; deep-sleep wake-up ≤ ~0.2 ms per repetition; pre-roll off in the battery |
| lat01–04 | MB-060-{fadd,fmul,ffma,iadd,ixor,ishl,imul,cvtu,hadd,sadd,sqrt,rsq,exp,log}.lat, MB-060-{lds,smem,vmem}.lat_mem | 170/170 valid, integrity and per-cell clocks checked; per-instruction latency table ([LATENCY_TABLE](../findings/rdna3-behavior/LATENCY_TABLE.md)) |
| lat05–12 | MB-061-* (88 families: FP32/FP16/FP64/INT/SALU/conversion/cross-lane/LDS/memory-level ladders), 11 per batch | 880/880 valid, integrity and per-cell clocks checked; latency table part 2 |
| lat13 | MB-061-{dpp,permx16,sshl,sbcnt,bperm,chase_l2,schase_l2}-d7, MB-061-vglc1 (seven DEPTHs 8–128) | 80/80 valid, integrity and per-cell clocks checked; DPP/permlane 6 cycles (long chain), L2 ≈231–244 |
| join_t3_smoke01 | MB-062-fadd.lat, MB-063-vmem.hide (T3 tool smoke) | 20/20 valid, integrity and per-cell clocks checked; queued next: the remaining 23 MB-062/063 units (throughput and hiding campaign) |

## Frozen b15 comparison

Run the four units with the same `max,max` quiet protocol, 10 independent valid runs
per unit, the full 1/2/4/8 LOADS ladders and stock/stock-wave32 slots. Require the
recorded actual subgroups to be 64/32 respectively before using the contrast. Primary
exploratory reading: wave64/wave32 time ratio at each LOADS within each ladder and
occupancy case; secondary: each LOADS value relative to LOADS=1 within the same
ladder, case and slot. Report whole-run intervals, A/A, CV, invalid runs and the
emitted-code/resource differences. If reference CV exceeds 2%, mark unresolved;
effects below twice the A/A interval half-width are within noise. Do not directly
interpret MB-050/MB-051 absolute time ratios: they use different useful-work and
loop budgets. Increased LOADS also changes address arithmetic and probe additions,
so this is not an isolated scalar-load cost. The static whole-listing density
analogy is descriptive, not a game-workload or dynamic-instruction match. Clocked
twins remain unqualified, so this batch is exploratory.

## Status after b18 (2026-11-03)

All 81 eligible units have 10 valid `max` runs (b01–b18; b03 as `qf01_b03_retry02`).
Unresolved cells, noise sources diagnosed ([record](../findings/rdna3-behavior/INCREMENTS.md#qf01-unresolved-cells--noise-sources-and-a-per-cell-clock-audit-2026-11-03)):
MB-030.full RANGE 0 (clock not held), MB-030.low RANGE 8 wave32 and MB-027.low STRIDE 64
(bistable workload), MB-027.low STRIDE 8 (block-order shift, source unknown). MB-052 (b18)
shows power-of-two lane alignment drives the full-occupancy stride costs. Open follow-ups:
- separate which structure the aligned addresses conflict in (L0/L1 sets, L2 channels,
  DRAM banks), e.g. spacings that are odd multiples of 64/128/256 B;
- per-cell clock: resolved — the 20 Hz telemetry caused the low readings; the battery now
  samples every 10 ms keeping refreshed tables only (`qf01_diag_clock01/02`: every cell held);
- clock-normalized ratios (`cycles_steady_per_dispatch`) where effects are ≤2%: under `max`
  the clock still drops up to 2.5% with ALU load;
- a two-wave wave64 LDS control (needs `LOCAL_SIZE` != 64 in the runner) for MB-015;
- a policy-changing store for MB-020 (qualifiers emit identical code);
- the wave64 lane-mask cost that survives removal of all depctr waits (MB-023b);
- clocked-twin qualification and a `both6` battery (TCC2 schedule).

## Corpus-derived follow-ups (from b01–b02 readings)

- MB-048 showed wave32 paying ~2× wave64 for in-loop scalar loads at full occupancy. Next
  candidates: scalar-load density with a descriptor (MB-025-style) vs constant source; the
  same at intermediate occupancy (LDS-set, as MB-013) to find where the wave-size penalty
  starts; an explicitly calibrated middle-title density. Control's sampled compute
  median is 3.718 loads/100 instructions; Metro EE is 1.038 but has only two sampled
  compute executables. The existing ladder's values are not calibrated to these
  ratios ([audit](../findings/rdna3-behavior/INCREMENTS.md#qf01-middle-title-density-audit-2026-11-03)).
  MB-050 is an untimed longer-loop candidate with a passing per-value
  static work gate. An unchanged-shader impulse control observes the 60 individual
  load contributions in its short validation run.
  Recorded single-thread replays reproduce the historical compute count pairs and
  leave the Control/Cyberpunk/Elden Ring medians at 3.718/2.207/4.390 after repeat
  expansion. MB-051 adds a lower-density companion and passes its own 60 impulse
  checks; both are queued for exploratory timing in b15
  ([record](../findings/rdna3-behavior/INCREMENTS.md#mb-050--corpus-density-calibration-candidate-2026-11-03)).
- MB-049 couples ILP and register demand; occupancy alone comes from MB-013b (b04). A
  spill-only contrast (same ILP, forced spill) is open.
- Pixel-shader load-to-use distance (best 16.5 vs worst 28–42 instructions) has no
  compute analogue yet.
