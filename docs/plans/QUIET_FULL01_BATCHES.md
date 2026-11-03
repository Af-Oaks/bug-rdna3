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
| b01 | MB-013c.full, MB-016.low, MB-039.low, MB-033-medium.low, MB-028.stride_full | 20/20 runs valid; MB-039.low loop-bound → MB-039u |
| b02 | MB-048.full, MB-048.low, MB-048c.full, MB-049.full, MB-039u.low | 50/50 valid; wave32 scalar-load penalty, spill cliff |
| b03 | MB-048b.full, MB-048b.low, MB-048c.low, MB-049.low, MB-039u.full | started 2026-11-03 ~00:30; check its log/report |
| b04 | MB-013a.full, MB-013b.full, MB-014.full, MB-014.low, MB-015.full | todo |
| b05 | MB-016.full, MB-017.low, MB-017.full, MB-017b.full, MB-018.low | todo |
| b06 | MB-018.full_ic, MB-019.full, MB-020.full, MB-023.full, MB-023.low | todo |
| b07 | MB-023b.full, MB-023b.low, MB-023c.full, MB-023c.low, MB-024.full | todo |
| b08 | MB-024.low, MB-024b.full, MB-024b.low, MB-025.full, MB-025.low | todo |
| b09 | MB-025b.full, MB-025b.low, MB-039.full, MB-037.fp16_full, MB-037.fp16_low | todo |
| b10 | MB-036.full, MB-036.low, MB-033-small.full, MB-033-small.low, MB-033-medium.full | todo |
| b11 | MB-033-large.full, MB-033-large.low, MB-032-small.full, MB-032-small.low, MB-032-large.full | todo |
| b12 | MB-032-large.low, MB-031.full, MB-031.low, MB-030.full, MB-030.low | todo |
| b13 | MB-029.stride_full, MB-029.stride_low, MB-028.stride_low, MB-027.full, MB-027.low | todo |
| b14 | MB-026.full, MB-026.low, MB-025c.full, MB-025c.low | todo |

## Corpus-derived follow-ups (from b01–b02 readings)

- MB-048 showed wave32 paying ~2× wave64 for in-loop scalar loads at full occupancy. Next
  candidates: scalar-load density with a descriptor (MB-025-style) vs constant source; the
  same at intermediate occupancy (LDS-set, as MB-013) to find where the wave-size penalty
  starts; a middle-title density (Control/Metro sit between 2.2 and 4–6 loads per 100).
- MB-049 couples ILP and register demand; occupancy alone comes from MB-013b (b04). A
  spill-only contrast (same ILP, forced spill) is open.
- Pixel-shader load-to-use distance (best 16.5 vs worst 28–42 instructions) has no
  compute analogue yet.
