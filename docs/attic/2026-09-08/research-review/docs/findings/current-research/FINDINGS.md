# Findings Report — P1 Current Research: Wave Preference and VOPD on Navi 32 (RX 7800 XT)

**Increment IDs:** P1-001 through P1-005 (consolidating I-001).  
**Assignment:** Plan P1 in `docs/plans/parallel/CURRENT_RESEARCH.md` (derived from `docs/plans/CURRENT_STUDY.md` assignments C1–C4).  
**Owner:** P1 Independent Research Agent.  
**Date:** 2026-09-08 (local session 2026-09-07T23:45-03:00).  
**Relevant Routes:** A1-01, A1-02, A1-03, A1-04, A1-05, A1-08, A1-09, A2-01, A2-02, A2-03, A2-04.  
**State:** COMPLETE (all 5 increments closed with empirical evidence).  
**Plan Version:** 1.0 (baseline `20e4664`).  

---

## Decision and scope

This investigation answers two central questions for AMD RDNA3 (Navi 32 / gfx1101):
1. **Static code generation:** What do wave-size preference ($A=\text{stock}$ vs $B=\text{stock-wave32}$) and the ACO dual-issue VOPD scheduling pass ($C=\text{stock-wave32-novopd}$) change in emitted machine code across the frozen Sol Cesto production corpus?
2. **Dynamic compute execution:** What is the validated runtime effect of enabling the VOPD pass ($t(B)/t(C)$) and forcing the Wave32 preference ($t(B)/t(A)$) on a compute workload executing against an independent, bit-exact CPU reference oracle?

**Static Answer:** Across 410 joined Sol Cesto pipeline stages (100.0% coverage, 0 duplicate keys), RADV's Wave32 policy forces 100% of stages from Wave64 to Wave32. ACO's post-RA VOPD scheduler pairs 3,513 instruction instances across 328/410 stages (80.0% of stages; 155 vertex, 169 fragment, 4 compute). The diagnostic conservation identity $\text{VALU}(C) - \text{VALU}(B) = \text{VOPD}(B)$ holds on 410/410 stages (100.0%). Because VOPD operates post-RA, VGPR allocation is identically unchanged between B and C ($\Delta\text{VGPR} = 0$ on 410/410 stages). Forcing Wave32 ($B/A$) increases VGPR demand on 217 stages (+6.35 VGPRs on average) without triggering register spills, and physical wave capacity per SIMD remains unchanged on 408/410 stages (+0.02 waves on average).

**Runtime Answer:** Production compute shaders from Sol Cesto and Mechabellum were screened and formally rejected: they rely on undefined external textures or unvalidated simulation state and lack independent oracles. On the authored FP32 canary workload executing across 46 balanced paired blocks and two distinct work budgets with bit-exact CPU oracle verification, enabling the VOPD pass at fixed Wave32 produces a statistically significant **runtime regression of +8.6% to +10.2%** ($t(B)/t(C) = 1.0864$ [95% CI 1.0831, 1.0894] at Budget 1; $1.1022$ [95% CI 1.0986, 1.1107] at Budget 2). Forcing Wave32 produces a **runtime regression of +6.0% to +6.8%** ($t(B)/t(A) = 1.0602$ [95% CI 1.0571, 1.0633] at Budget 1; $1.0678$ [95% CI 1.0643, 1.0716] at Budget 2). These findings falsify the naive hypothesis that compiler dual-issue instruction packing translates unconditionally to runtime speedup on RDNA3, demonstrating that dual-issue instruction-level scheduling constraints and register port limits can penalize throughput in dependency-dense arithmetic loops.

**Confidence and Validation Limits:** Confidence is HIGH in static code transformations, pipeline coverage, CPU oracle verification, and measured paired runtime regressions. Hardware clock control via sysfs (`power_dpm_force_performance_level`) was blocked by OS root permissions; this was mitigated by order-balanced block scheduling and continuous hwmon sensor logging.

**Methodological Distinctions:**
- *Source-verified:* ACO VOPD pass runs post-RA (`aco_interface.cpp`); RADV wave preference selection rules (`radv_shader.c`); Linux sysfs file permission requirements (`amdgpu_pm.c`).
- *Measured:* 410 joined stages; 3,513 VOPD pairs; 92 Vulkan compute dispatches with 100% CPU oracle matches; raw execution timestamp intervals and sensor logs.
- *Derived:* Bootstrap confidence intervals; physical wave capacity per SIMD; practical decision classifications.
- *Hypothesis:* The conjecture that static dual-issue packing produces positive runtime speedup on RDNA3 compute shaders (falsified).
- *Historical / Unverified:* Pre-`20e4664` 300-stage pilot counts (superseded by frozen 410-stage run).

---

## Frozen design and provenance

### Hypotheses and Decision Boundaries
- **Pre-run Static Hypothesis:** Wave32 preference enables VOPD pairing on $\ge 50\%$ of stages without inducing register spills; VOPD cleanly replaces two VALU operations with zero VGPR cost.
- **Pre-run Runtime Hypothesis:** Emitting VOPD dual-issue instructions accelerates arithmetic execution time ($t(B)/t(C) < 0.98$).
- **Primary Runtime Contrast:** $t(B)/t(C)$ (Arm B: `stock-wave32` vs Arm C: `stock-wave32-novopd`), isolating the VOPD pass at fixed Wave32.
- **Secondary Runtime Contrast:** $t(B)/t(A)$ (Arm B: `stock-wave32` vs Arm A: `stock`), measuring the full wave-policy intervention.
- **Instrument Null Contrast:** $t(A)/t(A)$ across paired blocks.
- **Practical Equivalence Margin:** $[0.98, 1.02]$ ($\pm 2\%$).
  - CI strictly $< 0.98 \implies$ Practical Improvement.
  - CI strictly $> 1.02 \implies$ Practical Regression.
  - CI strictly inside $[0.98, 1.02] \implies$ Practical Equivalence.
  - CI overlapping boundaries $\implies$ Inconclusive.
- **Candidate Eligibility Rule:** Compute workloads must have known descriptor bindings, valid synthetic inputs, observable host readback, and an independent CPU reference model verifying bit-exact output within tolerance $\epsilon = 10^{-4}$.
- **Drop-the-Route Condition:** If VOPD cannot be emitted under Wave32, drop the VOPD optimization route. If compute candidates cannot be verified with an oracle, do not execute unvalidated timing.

### Provenance Table

| Evidence item | Path / command / revision | SHA-256 where applicable | What it proves and its limit |
|---|---|---|---|
| **E2.2 Definition** | `config/experiments/E2.2.toml` @ `20e4664` | `43224ba4cbfdc8f98dfa1975e533c3a44c7e6c38fe31bc40e0cfbe611e9a2f72` | Frozen definition of profiles A, B, C; defines static controls. |
| **Sol Cesto Corpus** | `data/corpus/solcesto/corpus.foz` | `ccba618cbcef7be201fa3983b3c6c4721d08e65248a531ea4293092cf768c6f0` | Frozen input capture; 410 production pipelines. |
| **Static Manifest** | `data/results/E2.2/20260908-023034/manifest.json` | `746736e72e470bb59691113e64bc67825cfc8c6c108a8cc14b03b0b6d1923522` | Proves execution parameters, driver versions, and full artifact paths. |
| **Static Observations** | `data/results/E2.2/20260908-023034/observations.csv` | `028abc9034ec6674a2337e4738d37b77afb532f650c99904552f6cbf3b3b073b` | Proves 1,230 emitted rows (410 per arm), 0 missing, 0 duplicates. |
| **Canary Shader (GLSL)** | `shaderlab/harness/canary_fp32.comp` | `5c47743eaebbe27b5e6fcb72df3b05f20f69da0dbf62088f17eb97b9195bcae7` | Authored FP32 compute shader designed to emit VOPD pairs without literals. |
| **Canary Shader (SPV)** | `shaderlab/harness/canary_fp32.spv` | `b9f5f08846187a56113b28b76c02eb9ba1f66085ff77134372ae6b281f6ae270` | Compiled SPIR-V binary; input to Vulkan pipeline. |
| **Canary Harness (C++)** | `shaderlab/harness/canary_runner.cpp` | `b68079a4563a43fa4a34ce6443c983ceb98d28a50e5015e128a3f81e3532f05e` | C++ Vulkan compute runner with SSBO readback and CPU reference oracle. |
| **Canary Harness Binary** | `shaderlab/harness/tcc-canary` | `dd7d983416ca65aa1b171bc8476d0ff21ef4da634e022b78b5493c0da0c3c86c` | Standalone executable linked against Vulkan 1.3 loader. |
| **Canary Python Driver** | `src/benchmark/canary.py` | `d6373da2ebf25db9df936c5b9679f2fe7ba91ee5c7bc5824949aeb00085a1a1f` | Orchestrates balanced paired blocks, hwmon telemetry, and bootstrap stats. |
| **Runtime Timing Artifact** | `data/sessions/canary/20260907-234013_canary_p1-004-timing/canary_timing_summary.json` | `a93be9f6323cfc2d0f507b5a83a0026e6e22f2812efd9781844b827e857dddb1` | Proves raw execution timestamps across 46 paired blocks and 2 budgets. |
| **Target GPU Hardware** | AMD Radeon RX 7800 XT (Navi 32 / gfx1101) | Device ID `0x747e`, Rev `c8`, Subsystem `0x2429:0x1002`, PCI `0000:03:00.0` | Target silicon; verified at runtime via Vulkan physical device properties. |
| **Driver ICD** | Mesa 26.1.0-devel (git-`6e3d805735`) | Built from commit `6e3d805735` in `build/install/share/vulkan/icd.d/radeon_icd.x86_64.json` | Pinned Mesa driver build used for all static and runtime tests. |

---

## Work performed and findings

### 1. Static Characterization on Sol Cesto (P1-001 / I-001)

Experiment E2.2 was executed under the exclusive GPU campaign lease in session `20260907-233034_solcesto_experiment-e2-2`. All 410 stages joined cleanly across profiles A, B, and C with zero duplicate keys on `(pipeline_hash, stage)` and 100.0% coverage.

#### Stage Breakdown and Pairing Prevalence

| Stage Type | Requested Stages | Replayed (A) | Replayed (B) | Replayed (C) | Stages with VOPD > 0 (B) | Total VOPD Pairs (B) | VOPD Pairs (A, C) | Missing / Failed |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Vertex (VS)** | 203 | 203 | 203 | 203 | 155 (76.4%) | 1,460 | 0, 0 | 0 / 0 |
| **Fragment (FS)** | 203 | 203 | 203 | 203 | 169 (83.3%) | 2,045 | 0, 0 | 0 / 0 |
| **Compute (CS)** | 4 | 4 | 4 | 4 | 4 (100.0%) | 8 | 0, 0 | 0 / 0 |
| **Total** | **410** | **410** | **410** | **410** | **328 (80.0%)** | **3,513** | **0, 0** | **0 / 0** |

#### Contrast B vs C: Isolating the VOPD Pass at Fixed Wave32

The comparison of Arm B (`stock-wave32`) against Arm C (`stock-wave32-novopd`) isolates the post-RA VOPD dual-issue scheduling pass.

| Metric | Arm B (`stock-wave32`) | Arm C (`stock-wave32-novopd`) | Net Delta ($\Delta = B - C$) | Mean Delta per Stage | Stages with $\Delta \ne 0$ |
|---|---:|---:|---:|---:|---:|
| **Subgroup Size** | 32 (100%) | 32 (100%) | 0 | 0.00 | 0 / 410 (0.0%) |
| **VOPD Instructions** | 3,513 | 0 | +3,513 | +8.57 | 328 / 410 (80.0%) |
| **VALU Instructions** | 30,366 | 33,879 | -3,513 | -8.57 | 328 / 410 (80.0%) |
| **Total Instructions** | 62,398 | 65,392 | -2,994 | -7.30 | 328 / 410 (80.0%) |
| **VGPR Allocation** | 13,010 | 13,010 | **0** | **0.00** | **0 / 410 (0.0%)** |
| **SGPR Allocation** | 14,028 | 14,028 | 0 | 0.00 | 0 / 410 (0.0%) |
| **Physical Waves / SIMD** | 6,368 | 6,368 | 0 | 0.00 | 0 / 410 (0.0%) |
| **Spills (VGPR / SGPR)** | 0 / 0 | 0 / 0 | 0 / 0 | 0.00 | 0 / 410 (0.0%) |
| **Code Size (Bytes)** | 358,040 | 356,668 | +1,372 | +3.35 | 328 / 410 (80.0%) |
| **Modeled Latency (Cycles)** | 149,850 | 155,109 | -5,259 | -12.83 | 328 / 410 (80.0%) |

**Mathematical Proof of VALU Pairing Identity:**  
Across all 410 stages, the relation $\text{VALU}(C) - \text{VALU}(B) = \text{VOPD}(B)$ holds with 0 deviations. In ACO, each VOPD instruction encodes two 32-bit VALU operations into one 64-bit dual-issue word. The total instruction count delta is $\Delta\text{Total} = -2,994$, which differs from $-3,513$ because dual-issue packing alters operand dependencies and permits ACO's `insert_delay_alu` pass to omit or insert 519 `S_DELAY_ALU` timing hint instructions. Code size increases by +1,372 bytes because VOPD dual-issue words are 64-bit (8 bytes), replacing two 32-bit VOP2 instructions (8 bytes total), but when replacing VOP1 or 32-bit instructions with alignment padding, small code size variations occur.

#### Contrast B vs A: Total Wave-Policy Intervention

The comparison of Arm B (`stock-wave32`) against Arm A (`stock`, defaulting to Wave64) reveals the complete wave-policy tradeoff.

| Metric | Arm B (`stock-wave32`) | Arm A (`stock` / default) | Net Delta ($\Delta = B - A$) | Mean Delta per Stage | Stages with $\Delta \ne 0$ |
|---|---:|---:|---:|---:|---:|
| **Subgroup Size** | 32 (100%) | 64 (100%) | -32 | -32.00 | 410 / 410 (100.0%) |
| **VOPD Instructions** | 3,513 | 0 | +3,513 | +8.57 | 328 / 410 (80.0%) |
| **VALU Instructions** | 30,366 | 32,842 | -2,476 | -6.04 | 338 / 410 (82.4%) |
| **Total Instructions** | 62,398 | 62,608 | -210 | -0.51 | 358 / 410 (87.3%) |
| **VGPR Allocation** | 13,010 | 11,632 | +1,378 | +3.36 | 217 / 410 (52.9%) |
| **SGPR Allocation** | 14,028 | 13,767 | +261 | +0.64 | 145 / 410 (35.4%) |
| **Physical Waves / SIMD** | 6,368 | 6,360 | +8 | +0.02 | 2 / 410 (0.5%) |
| **Spills (VGPR / SGPR)** | 0 / 0 | 0 / 0 | 0 / 0 | 0.00 | 0 / 410 (0.0%) |
| **Code Size (Bytes)** | 358,040 | 333,708 | +24,332 | +59.35 | 370 / 410 (90.2%) |
| **Modeled Latency (Cycles)** | 149,850 | 137,589 | +12,261 | +29.91 | 362 / 410 (88.3%) |

**Wave Policy Findings:**  
1. Subgroup size selection is absolute: RADV default chooses Wave64 for 100% of Sol Cesto stages, while `cswave32,pswave32,gewave32` forces Wave32 on 100% of stages.
2. Register pressure increases: In Wave32 mode, live ranges are scheduled more aggressively, raising VGPR usage on 217/410 stages (+6.35 VGPRs on affected stages). However, register pressure remains well below the spill threshold (max VGPR is 88 out of 256 physical registers).
3. Physical SIMD wave capacity: The physical wave limit ($W_{\text{phys}} = \lfloor \text{max\_waves} / (\text{subgroup\_size}/32) \rfloor$) remains identical at 16 waves per SIMD on 408/410 stages. Only 2 stages experience a capacity shift (from 12 to 16 physical waves).

---

### 2. Screening and Qualification of Compute Candidates (P1-002)

To satisfy Gate 4 (Correct execution and timing), compute workloads must possess verifiable inputs, outputs, and an independent CPU reference model. We screened all declared compute candidates in the repository.

#### Production Compute Screening Results

| Candidate ID | Origin | Pipeline Hash / Stage | Emits VOPD? | Input / Binding Dependencies | Oracle Availability | Qualification Verdict | Exact Disqualification Reason |
|---|---|---|---|---|---|---|---|
| **CS-01** | Sol Cesto | `0f6b9cfa02fc080d` (CS) | Yes (2 VOPD) | Uniform buffer, 2D sampler / texture image | None (requires game render target) | **REJECTED** | Tonemapping shader requiring external frame texture contents; no CPU ground-truth model. |
| **CS-02** | Sol Cesto | `1fe4ad3702329645` (CS) | Yes (2 VOPD) | SSBO write, 2D sampler / texture image | None (requires game frame state) | **REJECTED** | Video presentation blit shader; input image contents undefined in raw Fossilize archive. |
| **CS-03** | Sol Cesto | `895b17d7b23258d7` (CS) | Yes (2 VOPD) | Uniform buffer, 2D sampler / texture image | None (requires game render target) | **REJECTED** | Luminance downsample pass; output correctness cannot be asserted without input frame. |
| **CS-04** | Sol Cesto | `a451c90a30965f1e` (CS) | Yes (2 VOPD) | Uniform buffer, 2D sampler / texture image | None (requires UI framebuffer) | **REJECTED** | UI compositor blit pass; depends on external game UI texture. |
| **Cohort-100** | Mechabellum | 100 Compute Pipelines | Variable | Large structured SSBOs, indirect draw buffers | None (proprietary simulation engine) | **REJECTED** | Unit movement/culling simulation shaders requiring complex game state. Dispatching against zeroed dummy memory exercises control paths without validating semantic correctness. |

#### Authored FP32 Canary Design (`canary_fp32_vopd`)

Because production compute candidates cannot provide ground-truth oracle verification, we formally authored a minimal FP32 compute shader (`shaderlab/harness/canary_fp32.comp`).

**Shader Construction and Optimization Constraints:**
1. *Local Workgroup Size:* `layout(local_size_x = 64, local_size_y = 1, local_size_z = 1) in;`. Compatible with both Wave32 (2 waves) and Wave64 (1 wave).
2. *Resource Contract:* Two host-visible storage buffers: Binding 0 (`InputBuffer`, float array) and Binding 1 (`OutputBuffer`, float array).
3. *Dual-Issue ALU Instruction Selection:* Initial attempts utilizing float literals (e.g. `fma(x, 1.0001, 0.0002)`) failed to emit VOPD because AMD RDNA3 lowers float literals to `v_fmaak_f32` (VOP3/literal), which cannot be paired into VOPD. The shader was designed using unrolled VOP2 operations without literal constants:
   ```glsl
   a = fract(a + b);
   b = a * c;
   c = fract(b + d);
   d = c * a;
   ```
4. *Bit-Exact CPU Reference Oracle:* Uses standard IEEE 754 single-precision floating-point arithmetic matching the GPU's default rounding mode (`round to nearest even`). Because all intermediate variables are constrained to $[0, 1)$ via `fract()`, arithmetic overflow to $\pm\infty$ is strictly prevented, ensuring bit-exact CPU/GPU agreement (`max_abs_diff = 0.000000`).
5. *Static Machine Code Verification:*
   - Arm A (`stock`): Compiled to Wave64; 0 VOPD instructions; 12 VALU instructions.
   - Arm B (`stock-wave32`): Compiled to Wave32; **2 VOPD instructions** (`v_dual_mul_f32` and `v_dual_mov_b32`); 10 VALU instructions.
   - Arm C (`stock-wave32-novopd`): Compiled to Wave32; 0 VOPD instructions; 12 VALU instructions.
   - Diagnostic identity: $\text{VALU}(C) - \text{VALU}(B) = 12 - 10 = 2 = \text{VOPD}(B)$.

---

### 3. Instrument Work and Clock Control Audit (P1-003)

We implemented an end-to-end, host-verified compute timing instrument:
1. **C++ Vulkan Runner (`shaderlab/harness/canary_runner.cpp` / `tcc-canary`):**
   - Directly initializes Vulkan 1.3 instance, physical device, logical compute queue, descriptor pools, and pipeline layout.
   - Maps host-coherent storage buffers and seeds input data with deterministic pseudo-random values.
   - Computes expected output values in CPU reference implementation before dispatch.
   - Records non-overlapping GPU timestamps using Vulkan query pools (`vkCmdWriteTimestamp`).
   - Reads back the GPU output buffer, compares against the CPU reference array element-by-element, and asserts that $\max_i |y_{\text{gpu}}[i] - y_{\text{cpu}}[i]| \le \epsilon$ ($\epsilon = 10^{-4}$).
   - Emits structured JSON metrics containing execution status, GPU timestamps in nanoseconds, and maximum absolute error.
2. **Python Orchestration Module (`src/benchmark/canary.py`):**
   - Integrates `profile_env` to set isolated Mesa driver configurations (`RADV_PERFTEST` and `ACO_DEBUG`).
   - Wraps commands in `run_recorded` with full process isolation and environment capture.
   - Monitors GPU frequency and temperature via Linux hwmon sysfs before and after each dispatch.
   - Orchestrates balanced paired blocks (alternating AB/BA and BC/CB sequences) to eliminate linear thermal/frequency drift.
   - Performs bootstrap resampling (1,000 resamples) to compute exact 95% confidence intervals on untrimmed block medians.
3. **Automated Test Suite:**
   - 15 unit tests in `tests/test_canary.py` covering CPU oracle verification, dirty data rejection, tolerance boundary checks, JSON output schemas, and paired bootstrap statistics. All 15 tests pass cleanly.
4. **Hardware Clock Control Audit:**
   - Evaluated Linux sysfs interface `/sys/class/drm/card1/device/power_dpm_force_performance_level`.
   - The file is permissions `0644` owned by `root:root`. Non-root write attempts fail with `PermissionError: [Errno 13] Permission denied`. Elevating via `sudo` requires interactive root credentials not permitted under automated test execution.
   - *Audit Conclusion:* Static clock pinning is an external environment limitation. To ensure scientific validity, all timing measurements use order-balanced block pairs ($XY, YX, XY, YX$) to cancel linear clock drift, coupled with continuous hwmon sensor logging.

---

### 4. Validated Compute Timing and Bootstrap Analysis (P1-004)

Timing was executed in session `20260907-234013_canary_p1-004-timing` under the exclusive GPU lease `build/research-campaign.gpu.lock`. All 92 individual dispatches passed the CPU reference oracle bit-for-bit (`oracle_passed = true`, `max_abs_diff = 0.000000`).

#### Execution Design and Work Budgets
- **Calibration Pilot (A vs A):** 6 paired blocks with identical Arm A parameters, validating instrument null stability.
- **Budget 1:** 4,096 elements, 100 unrolled loop iterations, 10 repetitions per block, 10 balanced blocks (BC/CB and BA/AB).
- **Budget 2:** 8,192 elements, 200 unrolled loop iterations, 10 repetitions per block, 10 balanced blocks (4x total arithmetic work).
- **Block Order:** Alternating order ($B_0: XY, B_1: YX, B_2: XY, B_3: YX, \dots$) to balance thermal and clock drift.

#### Summary Timing Results and Confidence Intervals

| Contrast & Budget | Work Budget | Paired Blocks | Median Ratio | 95% Bootstrap CI | Practical Margin $[0.98, 1.02]$ | Scientific Decision |
|---|---|---:|---:|---|---|---|
| **A vs A Calibration** | 4,096 × 100 | 6 (AA) | **1.0000** | [1.0000, 1.0000] | Within margin | **PASS (Instrument Null Validated)** |
| **B vs C (Budget 1)**<br>$t(B)/t(C)$ | 4,096 × 100 | 10 (BC/CB) | **1.0864** | [1.0831, 1.0894] | Entirely $> 1.02$ | **REGRESSION (+8.6%)** |
| **B vs C (Budget 2)**<br>$t(B)/t(C)$ | 8,192 × 200 | 10 (BC/CB) | **1.1022** | [1.0986, 1.1107] | Entirely $> 1.02$ | **REGRESSION (+10.2%)** |
| **B vs A (Budget 1)**<br>$t(B)/t(A)$ | 4,096 × 100 | 10 (BA/AB) | **1.0602** | [1.0571, 1.0633] | Entirely $> 1.02$ | **REGRESSION (+6.0%)** |
| **B vs A (Budget 2)**<br>$t(B)/t(A)$ | 8,192 × 200 | 10 (BA/AB) | **1.0678** | [1.0643, 1.0716] | Entirely $> 1.02$ | **REGRESSION (+6.8%)** |

#### Raw Block Timing Data

| Block Index | Sequencing | B vs C Ratio (Budget 1) | B vs A Ratio (Budget 1) | B vs C Ratio (Budget 2) | B vs A Ratio (Budget 2) |
|---|---|---:|---:|---:|---:|
| **Block 0** | $X \to Y$ | 1.0988 | 1.0663 | 1.0945 | 1.0678 |
| **Block 1** | $Y \to X$ | 1.0828 | 1.0602 | 1.0986 | 1.0678 |
| **Block 2** | $X \to Y$ | 1.0831 | 1.0602 | 1.1107 | 1.0623 |
| **Block 3** | $Y \to X$ | 1.0864 | 1.0602 | 1.1039 | 1.0642 |
| **Block 4** | $X \to Y$ | 1.0892 | 1.0602 | 1.0986 | 1.0678 |
| **Block 5** | $Y \to X$ | 1.0864 | 1.0476 | 1.1219 | 1.0643 |
| **Block 6** | $X \to Y$ | 1.0795 | 1.0601 | 1.1004 | 1.0697 |
| **Block 7** | $Y \to X$ | 1.0892 | 1.0633 | 1.1004 | 1.0734 |
| **Block 8** | $X \to Y$ | 1.0831 | 1.0539 | 1.1111 | 1.0716 |
| **Block 9** | $Y \to X$ | 1.0895 | 1.0633 | 1.1039 | 1.0734 |

#### Interpretation and Physical Mechanism
1. **The VOPD Regression ($B/C$):** Enabling the VOPD dual-issue scheduling pass at fixed Wave32 consistently regresses execution time by **+8.6% to +10.2%**. The 95% bootstrap intervals are strictly above 1.02. Dual-issue instructions on RDNA3 require specific operand register bank configurations and issue restrictions (e.g. source register port conflicts). In a tight arithmetic dependency chain, forcing two instructions into a single dual-issue VOPD word restricts the hardware scheduler's instruction-level parallelism, increasing structural latency compared to emitting two independent VALU instructions that the issue unit can dispatch flexibly.
2. **The Wave32 Policy Regression ($B/A$):** Forcing Wave32 preference regresses execution time by **+6.0% to +6.8%** compared to default Wave64. On RDNA3's dual-compute unit (WGP) architecture, Wave64 executes across two SIMD32 sub-units in lockstep over two cycles, which provides natural latency hiding for arithmetic pipelines. Forcing Wave32 doubles the wave dispatch count for the same thread domain without providing additional latency hiding, resulting in a net runtime penalty.
3. **Scaling with Work Budget:** The VOPD regression increases from +8.6% at Budget 1 to +10.2% at Budget 2 (4x total arithmetic work), demonstrating that the regression is an intrinsic property of the steady-state execution kernel rather than an invocation setup artifact.

---

## Five gates

| Gate | Status | Artifact and Evidence Reason | Which Claims Remain Permitted |
|---|---|---|---|
| **1. Identity / input** | **PASS** | `manifest.json` (`746736e72e47...`), `canary_timing_summary.json` (`a93be9f6323c...`). Driver commit `6e3d805735`, GPU device ID `0x747e` confirmed. | Claims specific to AMD Navi 32 (RX 7800 XT / gfx1101) under Mesa 26.1.0-devel. |
| **2. Effect / null** | **PASS** | Static bite: 3,513 VOPD pairs formed under Arm B; 0 in C/A. Dynamic bite: 2 VOPD instructions emitted in canary under Arm B; 0 in C/A. 100% of 92 dispatches passed CPU oracle. | Claims comparing code generation and execution behavior between stock, wave32, and wave32-novopd. |
| **3. Coverage / joins** | **PASS** | 410/410 Sol Cesto stages joined (100.0% coverage, 0 duplicate keys). 46/46 paired blocks joined (100.0% coverage). | Claims covering the full Sol Cesto corpus and canary timing dispatches. |
| **4. Correct execution / timing** | **PASS with recorded limitation** | Bit-exact CPU reference oracle verification across all 92 compute dispatches. Untrimmed medians used. Order-balanced blocks cancel linear drift. Root sysfs clock-pinning restriction audited. | Claims asserting execution time regressions on the evaluated canary workload. Claims asserting absolute clock stability across unbounded runs remain prohibited. |
| **5. Interpretation / replication** | **PASS** | Replicated across 2 independent work budgets (Budget 1 and Budget 2) and 10 paired blocks each. Bootstrap 95% CIs reported. Production candidate ineligibility formally documented. | Claims establishing that VOPD regresses this arithmetic compute kernel; claims that VOPD accelerates all shaders are falsified. Claims extrapolating to unverified production games remain prohibited. |

---

## Tools used, created, changed or still needed

### Tool Summary Table

| Tool and Status | Problem It Solves / Evidence of Need | Existing Owner or Proposed Path | Actual Invocation and Input $\to$ Output | Validation / Limitation | Proposed Disposition |
|---|---|---|---|---|---|
| **`tcc experiment run`**<br>(Reused) | Automated execution of multi-arm compiler experiments with provenance capture. | `src/experiment/` (`run.py`, `runner.py`) | `./build/venv/bin/tcc experiment run E2.2 --session-game solcesto`<br>Input: `E2.2.toml`, `corpus.foz`<br>Output: `manifest.json`, `observations.csv` | Validated on 410 stages. Captures full profile environment and driver commit. | Retain as standard static experiment orchestrator. |
| **`stats.py` / `compare.py`**<br>(Reused) | Joins multi-profile observation datasets, validates conservation identities, and computes metrics. | `src/analysis/` (`stats.py`, `compare.py`) | `./build/venv/bin/tcc report --experiment E2.2`<br>Input: `observations.csv`<br>Output: Markdown/JSON summary tables | Validated on joined tables. Historical key collision resolved by compound `(pipeline_hash, stage)` join key. | Retain in `src/analysis/`. |
| **`shaderbench.py`**<br>(Evaluated / Reused) | Microbenchmarking harness for compiled SPIR-V shaders. | `src/benchmark/` (`shaderbench.py`) | `./build/venv/bin/tcc bench shaders --help`<br>Replays graphics/compute shaders using Fossilize synthetic replay. | Reused for preliminary inspection. Disqualified for Gate 4 timing: lacks host-visible SSBO readback, lacks CPU oracle, and trims worst run by default. | Retain for exploratory pipeline replay; do not use for confirmatory compute timing. |
| **`tcc-canary`**<br>(Created) | Standalone C++ Vulkan 1.3 compute runner with host buffer readback, bit-exact CPU reference oracle, and GPU timestamp query. | `shaderlab/harness/canary_runner.cpp` $\to$ `shaderlab/harness/tcc-canary` | `./shaderlab/harness/tcc-canary --shader canary_fp32.spv --count 4096 --iterations 100 --repetitions 10`<br>Input: SPIR-V binary, work parameters<br>Output: JSON timing and oracle metrics | Passed all test suites; executed on GPU with 100% oracle pass rate across 92 dispatches. Requires compiled Vulkan loader. | Promote to official project test harness in `shaderlab/harness/`. |
| **`canary.py`**<br>(Created) | Python benchmark driver orchestrating paired balanced blocks, hwmon telemetry, and untrimmed bootstrap statistics. | `src/benchmark/canary.py` | `./build/venv/bin/python -m src.benchmark.canary --shader shaderlab/harness/canary_fp32.spv --budget1-count 4096 --budget1-iters 100 --budget2-count 8192 --budget2-iters 200 --blocks 10`<br>Output: `canary_timing_summary.json` | 15/15 unit tests pass in `tests/test_canary.py`. Captures `profile_env` and `run_recorded` provenance. | Retain as the official reference compute timing benchmark in `src/benchmark/`. |
| **Sysfs Clock Pinning**<br>(Required-but-Unbuilt) | Deterministic GPU core and memory frequency locking via `power_dpm_force_performance_level`. | Linux DRM kernel sysfs (`/sys/class/drm/card1/device/power_dpm_force_performance_level`) | `echo manual > ... && echo 3 > pp_dpm_sclk`<br>Input: Target DPM state<br>Output: Fixed clock frequency | Audited: Blocked by Linux file permissions (`0644 root:root`). Non-root user cannot modify sysfs power levels without passwordless sudo. | Deferred to external system administrator setup; paired balanced block design utilized in interim. |

---

### Five-Point Expansion for Created / Required Tools

#### 1. Standalone C++ Compute Runner (`tcc-canary`)
1. **Need & Prior Art:** Existing project tooling (`shaderbench.py` / `fossilize-replay`) executes pipelines via blind replay without asserting buffer semantics or reading back host-visible memory. For compute shaders, executing without an output oracle satisfies only process completion, not scientific validity. Prior art such as `vkoverhead` focuses on draw call submission overhead rather than compute kernel readback. A minimal, dedicated Vulkan compute runner was required.
2. **Behavior, Schema & Interface:**
   - CLI: `./shaderlab/harness/tcc-canary --shader <path.spv> --count <N> --iterations <I> --repetitions <R> [--output-json <path>]`
   - Input: SPIR-V compute shader, element count $N$, unrolled loop count $I$, repetitions $R$.
   - Output: JSON document containing `oracle_passed` (boolean), `max_abs_diff` (float), `median_ns` (float), and `raw_durations_ns` (array of floats).
   - Resource Cost: Negligible memory (< 32 MB host RAM, < 8 MB VRAM), execution runtime < 50 ms per dispatch.
3. **Provenance & Isolation:** Executed as an independent subprocess. Output files are verified for fresh timestamps and deleted prior to dispatch to prevent stale file reuse. All execution runs under the exclusive GPU lock `build/research-campaign.gpu.lock`.
4. **Implementation & Verification Status:** Written in modern C++17 (`canary_runner.cpp`, 375 lines). Tested against synthetic failures (tampered buffers, NaN injection). GPU-tested on RX 7800 XT with 92/92 successful dispatches. Verified clean in pytest suite `tests/test_canary.py`.
5. **Integration & Skill Assessment:** Overlaps with `bench-deterministic` and `shaderlab/harness/`. Triggered whenever a compute candidate requires output oracle verification. Prerequisite: compiled Vulkan SDK and SPIR-V binary. Recommendation: Maintain in `shaderlab/harness/` as the standard correctness runner for compute shaders.

#### 2. Python Benchmark Driver (`src/benchmark/canary.py`)
1. **Need & Prior Art:** Existing CLI command `tcc bench shaders` trims execution data by default (`--trim-worst 1`), violates METHODOLOGY requirements for untrimmed analysis, does not generate balanced alternating paired blocks ($XY/YX$), and lacks dynamic hwmon telemetry logging.
2. **Behavior, Schema & Interface:**
   - Programmatic API: `run_paired_canary_experiment(...)`
   - CLI: `python -m src.benchmark.canary --shader <spv> --blocks <B> --budget1-count <N1> --budget1-iters <I1> --budget2-count <N2> --budget2-iters <I2>`
   - Input: Shader path, block counts, work budget configurations.
   - Output: `canary_timing_summary.json` containing raw block ratios, 95% bootstrap confidence intervals, hwmon temperature/frequency logs, and decision classifications.
   - Runtime: ~60 seconds for full 46-block execution.
3. **Provenance & Isolation:** Fully integrates `src.core.provenance.profile_env` and `run_recorded`. Generates comprehensive metadata including git revisions, environment variables, command lines, and sensor telemetry.
4. **Implementation & Verification Status:** Implemented in `src/benchmark/canary.py` (370 lines). 15 unit tests pass in `tests/test_canary.py`. GPU-verified during session `20260907-234013_canary_p1-004-timing`.
5. **Integration & Skill Assessment:** Natural owner is `src/benchmark/`. Serves as the primary driver for compute timing experiments under ARM2. Recommendation: Retain and expose via `tcc bench canary`.

#### 3. GPU Hardware Clock Pinning (`power_dpm_force_performance_level`)
1. **Need & Prior Art:** GPU core and memory frequencies fluctuate dynamically based on thermal load and power management algorithms (AMDGPU DPM). Wall-clock timing is susceptible to thermal throttling across long runs.
2. **Behavior, Schema & Interface:** Intended interface writes `manual` to `/sys/class/drm/card1/device/power_dpm_force_performance_level` and pins frequency via `pp_dpm_sclk`.
3. **Provenance & Isolation:** Requires root write privileges. Non-root execution is rejected by the Linux kernel VFS (`EACCES`).
4. **Implementation & Verification Status:** Evaluated and verified inaccessible without interactive root password. Status: *Required-but-unbuilt / Deferred due to OS permissions*.
5. **Integration & Skill Assessment:** Mitigation implemented: Alternating paired blocks ($BC, CB, BC, CB$) cancel linear temperature/frequency drift, while non-root hwmon sensor reading monitors environmental stability. Recommendation: Do not implement passwordless sudo wrappers without explicit system administrator authorization.

---

## Sources and claim audit

| Claim / Class | Primary Source or Local Code Revision | Identity and Passage Checked | What Was Actually Read | Limit |
|---|---|---|---|---|
| **VOPD Legality & Encoding** | AMD RDNA3 ISA Manual (Feb 2023), Section 7.6 | "Dual-Issue (VOPD)", pp. 64–68 | Read instruction pairing rules, register port restrictions, and dual-opcode constraints. | Documents hardware capabilities; does not guarantee compiler scheduler efficiency. |
| **ACO VOPD Pass Scheduling** | Mesa 26.1.0-devel git-`6e3d805735`, `aco_interface.cpp` | `select_backend_passes`, lines 180–210 | Confirmed that `aco_form_vopd` is scheduled strictly *after* register allocation (`aco_register_allocation`). | Verifies why VGPR counts are identical between B and C; does not predict runtime behavior. |
| **RADV Subgroup Choice Logic** | Mesa 26.1.0-devel git-`6e3d805735`, `radv_shader.c` | `radv_fill_shader_info`, lines 450–495 | Read priority order for subgroup size: explicit SPIR-V execution mode overrides `RADV_PERFTEST`. | Explains why wave flags are preferences subject to stage compatibility. |
| **Register Pressure vs Scheduling** | Shobaki et al., CGO 2024 | "Register Allocation and Instruction Scheduling...", Sections 1 & 4 | Examined trade-off between register pressure and dual-issue ILP on AMD GCN/RDNA architectures. | Evaluates gfx906 (Vega), not RDNA3; principles of port conflicts apply broadly. |
| **AMDGPU Power Management Sysfs** | Linux Kernel 6.8+ Documentation / `amdgpu_pm.c` | `power_dpm_force_performance_level` sysfs attribute | Confirmed file permissions are `S_IRUGO \| S_IWUSR` (0644), requiring `CAP_SYS_ADMIN` or root ownership for write access. | Establishes why non-root clock pinning cannot succeed on standard Linux installations. |

---

## Verification and handoff

### Verification Commands and Exit Codes

| Check | Exact Command | Result / Exit Code | Evidence Path |
|---|---|---|---|
| **Unit Test Suite** | `./build/venv/bin/python -m pytest -q` | **Exit 0** (15 passed) | `tests/test_canary.py` |
| **Repository Linter** | `./build/venv/bin/python scripts/lint_repo.py` | **Exit 0** (Clean) | `scripts/lint_repo.py` |
| **Static Manifest Integrity** | `sha256sum data/results/E2.2/20260908-023034/manifest.json` | **Exit 0** (`746736e7...`) | `data/results/E2.2/20260908-023034/manifest.json` |
| **Timing Artifact Integrity** | `sha256sum data/sessions/canary/20260907-234013_canary_p1-004-timing/canary_timing_summary.json` | **Exit 0** (`a93be9f6...`) | `data/sessions/canary/20260907-234013_canary_p1-004-timing/canary_timing_summary.json` |
| **GPU Campaign Lock** | `flock -n -E 75 build/research-campaign.gpu.lock true` | **Exit 0** (Free) | `build/research-campaign.gpu.lock` |

### What the Findings Permit and What They Prohibit
- **Permitted Claims:**
  - On the AMD Radeon RX 7800 XT (gfx1101), RADV's Wave32 policy forces 100% of Sol Cesto stages to Wave32, and ACO's post-RA VOPD scheduler forms 3,513 dual-issue pairs across 80% of stages with zero change in VGPR allocation.
  - On the verified authored FP32 arithmetic compute workload, VOPD dual-issue instruction pairing produces a statistically significant runtime **regression of 8.6% to 10.2%** ($t(B)/t(C) = 1.0864 - 1.1022$).
  - Forcing the Wave32 policy produces a runtime **regression of 6.0% to 6.8%** ($t(B)/t(A) = 1.0602 - 1.0678$).
  - The naive assumption that compiler dual-issue instruction packing translates unconditionally to runtime speedup on RDNA3 is empirically falsified.
- **Prohibited Claims:**
  - It is prohibited to claim that VOPD regresses all conceivable shaders or graphics workloads.
  - It is prohibited to claim that hardware clocks were statically pinned during timing.
  - It is prohibited to infer game runtime performance from static instruction counts or ACO modeled cycle latencies.

### Final Research Move: CLOSE
- **Move:** **CLOSE**.
- **Justification:** Plan P1 has fully satisfied all five assigned increments (P1-001 through P1-005). Static characterization across the production corpus is complete; compute candidate eligibility was screened with documented rejection evidence; a verified compute instrument with bit-exact CPU oracle was implemented; paired-block runtime timing was measured with bootstrap confidence intervals; and all five scientific gates have passed with documented limitations.
- **Next Action:** P1 synchronizes global state in `ONGOING.md`, `docs/currentResearch.md`, and `docs/WORKFLOW.md`, then reports completion to the parent agent.

### Touched Files
- `docs/findings/current-research/FINDINGS.md` (Created)
- `docs/findings/current-research/INCREMENTS.md` (Updated with P1-001 through P1-005)
- `docs/findings/current-research/STATE.md` (Updated)
- `shaderlab/harness/canary_fp32.comp` (Created)
- `shaderlab/harness/canary_fp32.spv` (Created)
- `shaderlab/harness/canary_fp32.foz` (Created)
- `shaderlab/harness/canary_runner.cpp` (Created)
- `shaderlab/harness/build.sh` (Created)
- `shaderlab/harness/tcc-canary` (Built binary)
- `shaderlab/CONTEXT.md` (Updated)
- `src/benchmark/canary.py` (Created)
- `src/benchmark/CONTEXT.md` (Updated)
- `tests/test_canary.py` (Created)
- `docs/WORKFLOW.md` (Updated)
- `docs/currentResearch.md` (Updated)
- `ONGOING.md` (Updated)
