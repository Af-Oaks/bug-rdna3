# `fp32_vopd/tests/` — the CPU gate

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change here updates this file in the same change.

These are this benchmark's own regressions. They are collected because
`pyproject.toml` names this directory in `testpaths`; adding a nested folder
without naming it there produces tests that never run, which is worse than none.

Nothing here touches the GPU. Every test either exercises a pure function or
stops `run.py` at a guard that fires before any subprocess starts.

| file | what it holds the line on |
|---|---|
| `test_oracle.py` | The closed form equals the recurrence it replaces; every intermediate stays under 2^24; bounds and malformed arguments are refused; the tail-workgroup geometry; zero-work, corruption, poisoned and partial-write readbacks are all caught |
| `test_analyze.py` | Dual-issue parsing with physical registers, destination parity and source banks; the effect gate fails in *both* directions; verdict vocabulary and the A/A calibration rule |
| `test_cache_sweep.py` | Working-set bands follow the published Navi 32 capacities; the summary reports each size's step from the previous one per case; sizes off the sweep and the probe buffer outside the exploratory entry point are refused; the UMC-derived on-chip hit fraction reproduces c1's 128 MB plateau (about 54%) |
| `test_report.py` | The ledger counts input, output and probe requests exactly; it subtracts the run's idle UMC baseline, integrates engine-active cycles, and defines the on-chip hit share only for VRAM placement; the idle baseline is the median UMC while graphics is idle |
| `test_explore.py` | Batch, counters, another shader, VRAM placement and a driver override stay exploratory-only; unpinned time is refused outside both entry points; every block holds every profile and the A/A twin in rotated order; the code digest ignores comments but not instructions; identical code reads as a null control, but the same instruction text at another wave size does not; a change inside the twin's spread is not reported as an effect; the counter known-answer verdicts reproduce the gfx1101 readings of 2026-10-25 (active cycles linear, VRAM write factor 1.5, L0/L1/L2 passing the within-dispatch working-set test, waves and VRAM reads failing) and fail a cache ratio that ignores the working set; run totals sum whole batches and weight by window; the unroll must be on the ladder and divide every case; the opcode ladder names its ops and does not stack on an unroll; totals integrate engine-active cycles and DRAM bytes |
| `test_run.py` | `experiment.json` and `oracle.py` cannot drift apart; the reserved case stays unexecuted; build identity and overwrite refusals; A/A keeps four distinct slots; a failed or foreign qualification cannot authorize timing |
| `test_backend_compare.py` | Distinct per-profile records, absent backend counters, mismatched SPIR-V and changes to driver identity are handled without a GPU |

The one that matters most is `test_paired_blocks_keep_four_distinct_slots_in_an_aa_null`.
Comparing one measurement with itself is a null that always passes and means
nothing; the x and y slots must be independent executions with independent
artifact paths even when both arms name the same profile.

## Known problems, costs, and things I would flag

1. **These tests cannot qualify anything on the device.** They establish that the
   CPU-side arithmetic, gates and refusals behave. Wave32, the readback, the
   negative controls and the emitted pair are stage-2 GPU evidence, recorded
   separately as MB-001; a green suite here is not that evidence.
2. **`test_run.py` reaches two private helpers** (`_check_result_identity`,
   `_verify_qualification`). They are where the gates actually live, and testing
   them through a public entry point would need a GPU. The coupling is deliberate
   and will break loudly if those helpers are renamed.
