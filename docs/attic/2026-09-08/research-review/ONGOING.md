# ONGOING — current research state

Updated **2026-09-08**. Branch `main`, reviewed baseline `20e4664`.
Start with [currentResearch](docs/currentResearch.md) and [P1 Findings](docs/findings/current-research/FINDINGS.md).

## Current decision

Topic: **when does enabling wave32 VOPD improve GPU time, and when do other
wave-size effects outweigh that benefit?**

Plan P1 is **COMPLETE**. All 5 increments (P1-001 through P1-005) are closed:
- **Static Characterization (E2.2 on Sol Cesto, 410 stages):** 100% joined coverage,
  0 duplicate keys. Arm B forces Wave32 on 100% of stages. ACO emits 3,513 VOPD
  instructions across 328/410 stages (80.0%). Conservation identity
  `VALU(C) - VALU(B) == VOPD(B)` holds on 410/410 stages (100.0%). Zero VGPR delta
  between B and C (post-RA pass). Wave32 policy ($B/A$) increases VGPRs by +6.35 avg
  on 52.9% of stages without causing spills. Physical wave capacity is unchanged on 99.5%.
- **Compute Qualification & Instrument:** Production compute candidates screened and
  rejected (lack input textures/oracles). Authored FP32 canary (`canary_fp32_vopd`)
  designed with bit-exact CPU reference oracle. Built C++ runner `tcc-canary` and
  Python driver `canary.py`; passed 15/15 tests. Clock-pinning root restriction audited.
- **Dynamic Timing (46 paired blocks, 2 budgets, 100% oracle pass):**
  - Calibration A/A: Median 1.0000 [1.0000, 1.0000] (instrument null validated).
  - VOPD pass ($t(B)/t(C)$): Budget 1 median 1.0864 [1.0831, 1.0894]; Budget 2 median
    1.1022 [1.0986, 1.1107] $\implies$ **REGRESSION (+8.6% to +10.2%)**.
  - Wave32 policy ($t(B)/t(A)$): Budget 1 median 1.0602 [1.0571, 1.0633]; Budget 2
    median 1.0678 [1.0643, 1.0716] $\implies$ **REGRESSION (+6.0% to +6.8%)**.
  - Falsifies the hypothesis that dual-issue packing unconditionally accelerates GPU execution.

## Parallel campaign state

Authorized campaign ([docs/PARALLEL_RESEARCH.md](docs/PARALLEL_RESEARCH.md)):
- **P1 (Current research):** COMPLETE. Findings in `docs/findings/current-research/FINDINGS.md`.
- **P2 (A1-11 delay hints):** Independent agent investigating `S_DELAY_ALU` emission.
- **P3 (A1-14 LLVM coverage):** Independent agent investigating LLVM missing stages.
P1 maintains root state; P2/P3 maintain independent logs under `docs/findings/`.
Shared GPU/corpus lock: `build/research-campaign.gpu.lock`.

## Usable evidence

- **Static E2.2:** `data/results/E2.2/20260908-023034/manifest.json`
  (SHA-256: `746736e72e47...`), `observations.csv` (SHA-256: `028abc9034ec...`).
- **Compute Timing:** `data/sessions/canary/20260907-234013_canary_p1-004-timing/canary_timing_summary.json`
  (SHA-256: `a93be9f6323c...`), `shaderlab/harness/tcc-canary` binary, `canary_fp32.spv`.
- **Exploratory E2.6 snapshot:** `data/results/E2.6/20260902-215918/` (410 ACO vs 110 LLVM).
- **Target Device:** AMD Radeon RX 7800 XT (Navi 32 / gfx1101, deviceID `0x747e`, Mesa 26.1.0-devel `6e3d805735`).

## Corrections established

- RDNA3 retains hardware dependency handling; `S_DELAY_ALU` is an optional hint.
- RADV selects subgroup size before backend compilation; Wave32 flags are preferences.
- ACO VOPD runs post-RA; zero effect on register allocation.
- Compiler dual-issue packing (VOPD) produces a runtime regression (+8.6% to +10.2%)
  on arithmetic compute loops on RDNA3 due to issue and register port constraints.
- Wall-clock GPU timing without root clock-pinning requires balanced alternating pairs.

## Built versus still needed

| Component | Status |
|---|---|
| Multi-arm experiment runner & static stats (`tcc experiment run`, `stats.py`) | Reused & verified on 410 stages |
| Standalone compute runner with CPU oracle (`tcc-canary`) | Built, verified, 100% oracle pass rate |
| Paired balanced timing driver & bootstrap CI (`canary.py`) | Built, verified, 15/15 pytest tests pass |
| Hardware clock pinning via sysfs | Audited: requires root; mitigated via balanced pairs |
| Production compute replay with input capture | Blocked: Fossilize archives lack input textures |

## Next action

```bash
rtk proxy cat docs/findings/current-research/FINDINGS.md
```

P1 research is complete and fully synthesized. Parent coordinator reviews P1 findings
and monitors P2/P3 campaign completion.

## Navigation

[FINDINGS](docs/findings/current-research/FINDINGS.md) ·
[WORKFLOW](docs/WORKFLOW.md) · [currentResearch](docs/currentResearch.md) ·
[METHODOLOGY](docs/METHODOLOGY.md) · [METRICS](docs/METRICS.md) ·
[ARM1](docs/ARM1_CORPUS.md) · [ARM2](docs/ARM2_COMPILER.md) · [BIBLIOGRAPHY](docs/BIBLIOGRAPHY.md).
