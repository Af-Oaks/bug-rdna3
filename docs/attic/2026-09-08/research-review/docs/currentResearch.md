# Current research — wave-size policy and VOPD

**Updated: 2026-09-08. Status: P1 investigation COMPLETE. Full findings delivered in [FINDINGS.md](findings/current-research/FINDINGS.md).**

Parallel campaign: P1 has completed all five increments (P1-001 through P1-005) under [the campaign contract](PARALLEL_RESEARCH.md). P2 (A1-11 delay hints) and P3 (A1-14 LLVM coverage) maintain their independent investigations in their respective findings directories.

Delegation: [current-study assignments](plans/CURRENT_STUDY.md) C1–C4 are fulfilled. See [INCREMENTS.md](findings/current-research/INCREMENTS.md) and [STATE.md](findings/current-research/STATE.md).

## The answered question

**On the RX 7800 XT (gfx1101), when does enabling wave32 VOPD improve execution time, and when do the other effects of changing wave size outweigh that benefit?**

### Static Findings (E2.2 on Sol Cesto, 410 joined stages):
- **Wave32 selection:** RADV default selects Wave64 for 100% of stages (410/410). Forcing Wave32 (`cswave32,pswave32,gewave32`) successfully selects Wave32 on 100% of stages.
- **VOPD pairing prevalence:** ACO's post-RA scheduler pairs 3,513 instructions across 328/410 stages (80.0% of stages; 155 vertex, 169 fragment, 4 compute). Arm C (`novopd`) emits 0 VOPD.
- **VALU conservation identity:** $\text{VALU}(C) - \text{VALU}(B) = \text{VOPD}(B)$ holds on 410/410 stages (100.0%).
- **Register allocation:** Post-RA VOPD pairing has zero effect on VGPRs ($VGPR(B) == VGPR(C)$ on all 410 stages). Wave32 policy ($B/A$) increases VGPR demand by +6.35 avg on 52.9% of stages without causing spills. Physical wave capacity per SIMD is unchanged on 99.5% of stages.

### Compute Case Qualification & Instrument:
- All 4 Sol Cesto compute candidates and 100 Mechabellum candidates were rejected: they require undefined external textures or proprietary game state and lack independent oracles.
- Authored FP32 canary (`canary_fp32_vopd`) was designed and verified with an independent bit-exact CPU reference oracle.
- Built Vulkan C++ harness `tcc-canary` and Python driver `benchmark/canary.py`. Audited sysfs clock pinning (`power_dpm_force_performance_level` requires root); mitigated via order-balanced blocks.

### Dynamic Compute Timing Findings (46 paired blocks, 2 budgets, 100% oracle pass):
- **A vs A Calibration:** Median ratio 1.0000 [1.0000, 1.0000] (instrument null validated).
- **Primary Contrast B vs C ($t(B)/t(C)$, VOPD effect at fixed Wave32):**
  - Budget 1 (4,096 × 100): Median 1.0864 (95% CI [1.0831, 1.0894]) $\implies$ **REGRESSION (+8.6%)**.
  - Budget 2 (8,192 × 200, 4x work): Median 1.1022 (95% CI [1.0986, 1.1107]) $\implies$ **REGRESSION (+10.2%)**.
- **Secondary Contrast B vs A ($t(B)/t(A)$, wave policy effect):**
  - Budget 1: Median 1.0602 (95% CI [1.0571, 1.0633]) $\implies$ **REGRESSION (+6.0%)**.
  - Budget 2: Median 1.0678 (95% CI [1.0643, 1.0716]) $\implies$ **REGRESSION (+6.8%)**.
- **Scientific Conclusion:** Falsifies the naive assumption that compiler dual-issue instruction packing unconditionally speeds up GPU execution. On RDNA3, dual-issue instructions impose register port and issue constraints that can penalize execution time in tightly scheduled arithmetic loops.

Full report: [docs/findings/current-research/FINDINGS.md](findings/current-research/FINDINGS.md).

