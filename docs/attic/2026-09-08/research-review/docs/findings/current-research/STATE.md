# STATE — P1 Current Research State

**Updated:** 2026-09-08 (local session 2026-09-07T23:41).
**Owner:** P1 agent (`CURRENT_RESEARCH.md` / `PARALLEL_RESEARCH.md`).
**Branch:** `main`, reviewed baseline `20e4664`.

---

## Active Question

**On the RX 7800 XT (gfx1101), what do wave preference and the VOPD pass change in emitted code and validated compute time?**
- Contrast B vs C (`stock-wave32` vs `stock-wave32-novopd`): Isolates VOPD pass at fixed Wave32.
- Contrast B vs A (`stock-wave32` vs `stock`): Measures total wave-policy intervention.
- Primary timing ratio: $t(B)/t(C)$. Secondary timing ratio: $t(B)/t(A)$.

---

## Increment Progress

| Increment | Title | Status | Primary Artifact / Finding |
|---|---|---|---|
| **P1-001 / I-001** | Static characterization on Sol Cesto | **DONE** | Session `20260907-233034_solcesto_experiment-e2-2`, 410/410 stages joined (100%), 3,513 VOPD pairs formed under B, 0 in C/A. Diagnostic identity `VALU(C)-VALU(B)==VOPD(B)` holds 100%. |
| **P1-002** | Compute case screening and eligibility | **DONE** | Screened 4 Sol Cesto candidates + Mechabellum cohort; all rejected (missing textures/semantics/oracle). Specified minimal authored FP32 canary (`canary_fp32_vopd`). |
| **P1-003** | Instrument work (oracle, readback, provenance) | **DONE** | Built `tcc-canary` C++ harness with host readback & bit-exact CPU oracle; built Python `benchmark/canary.py`; passed 15/15 tests; audited clock-control limitation. |
| **P1-004** | Timing, calibration, and interpretation | **DONE** | Session `20260907-234013_canary_p1-004-timing`. A/A null: 1.0000 [1.0000, 1.0000]. B vs C: 1.0864 [1.0831, 1.0894] (B1) and 1.1022 [1.0986, 1.1107] (B2) -> **REGRESSION (+8.6% to +10.2%)**. B vs A: 1.0602 [1.0571, 1.0633] (B1) and 1.0678 [1.0643, 1.0716] (B2) -> **REGRESSION (+6.0% to +6.8%)**. |
| **P1-005** | Final synthesis & comprehensive report | **DONE** | Compiled `FINDINGS.md`, full tool inventory (6 tools evaluated across 5 points), row-by-row acceptance audit, and global state synchronization. |

---

## Usable Evidence

- **Static Experiment E2.2:**
  - Manifest: `data/results/E2.2/20260908-023034/manifest.json` (SHA-256: `746736e72e470bb59691113e64bc67825cfc8c6c108a8cc14b03b0b6d1923522`).
  - Observations: `data/results/E2.2/20260908-023034/observations.csv` (SHA-256: `028abc9034ec6674a2337e4738d37b77afb532f650c99904552f6cbf3b3b073b`).
  - Session: `20260907-233034_solcesto_experiment-e2-2`.
- **Compute Timing Experiment:**
  - Summary: `data/sessions/canary/20260907-234013_canary_p1-004-timing/canary_timing_summary.json` (SHA-256: `a93be9f6323cfc2d0f507b5a83a0026e6e22f2812efd9781844b827e857dddb1`).
  - Session: `20260907-234013_canary_p1-004-timing`.
  - Binary: `shaderlab/harness/tcc-canary`.
  - Shader: `shaderlab/harness/canary_fp32.spv`.
- **Final Report:**
  - Report: `docs/findings/current-research/FINDINGS.md`.
- **Target Device:** AMD Radeon RX 7800 XT (RADV NAVI32, `0x747e`, gfx1101, Mesa 26.1.0-devel `6e3d805735`).

---

## Acceptance Criteria Status

| Criterion | Status | Evidence Path / Reason |
|---|---|---|
| Input & intervention identity | **COMPLETE** | Frozen hashes in E2.2 manifest & canary summary, device/driver confirmed, bite/null passed |
| Static characterization | **COMPLETE** | 410 stages joined, 0 duplicate keys, full stage/VOPD/VGPR/model deltas |
| Compute validity | **COMPLETE** | Production candidates screened/rejected with documented evidence; authored FP32 case verified with bit-exact CPU oracle across all profiles |
| Timing, when applicable | **COMPLETE with recorded limitation** | Paired blocks, A/A null validated (1.0000), untrimmed bootstrap intervals computed across 2 work budgets; clock control root restriction audited |
| Findings and tools | **COMPLETE** | Comprehensive report written in `FINDINGS.md`, full tool inventory with 5-point evaluation |

---

## Final Research Move: CLOSE

Plan P1 is empirically and contractually complete. All 5 increments are closed with reproducible evidence. Synchronize global research state across `ONGOING.md`, `docs/currentResearch.md`, and `docs/WORKFLOW.md`, and hand off findings to parent agent.
