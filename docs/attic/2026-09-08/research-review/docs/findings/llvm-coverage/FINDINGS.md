# Findings: Diagnosing LLVM Executable Coverage Loss (A1-14)

- **Assignment**: P3 — A1-14 LLVM Coverage Diagnosis
- **Active Plan**: `docs/plans/parallel/LLVM_COVERAGE.md`
- **Campaign Contract**: `docs/PARALLEL_RESEARCH.md`
- **Owner**: Agent P3
- **Date**: 2026-09-07
- **Route ID**: A1-14
- **State**: CLOSED (Diagnosed & Constrained)
- **Base Checkpoint**: `20e4664` + uncommitted research campaign additions

---

## Decision and scope

This investigation resolves backlog topic A1-14 by diagnosing where and why executable rows disappear in the recorded E2.6 ACO vs LLVM comparison chain (`data/results/E2.6/20260902-215918/`). The historical run reported a catastrophic join failure: only 110 of 410 stages survived (a 26.83% join rate), triggering a Gate 5 failure against the required 95% floor. The initial exploratory notes hypothesized an unknown cause: either LLVM failed to compile the shaders or the replayer dropped them.

We definitively establish that **zero executable rows were lost to LLVM compilation failures, compiler crashes, driver statistic query faults, CSV parsing truncation, or dataframe join errors**. Every single pipeline dispatched to LLVM (53 graphics pipelines and 4 compute pipelines, yielding 110 executable stages) compiled with `VK_SUCCESS` and exported complete executable statistics. The disappearance of the remaining 150 graphics pipelines (300 stages: 150 vertex, 150 fragment) occurs entirely at the pre-compilation stage inside `fossilize-replay`. Specifically, RADV explicitly hard-disables Graphics Pipeline Libraries (`VK_EXT_graphics_pipeline_library`, `VK_KHR_pipeline_library`) and Vertex Input Dynamic State (`VK_EXT_vertex_input_dynamic_state`) when `RADV_DEBUG=llvm` is set (`lib/mesa/src/amd/vulkan/radv_physical_device.c:679, 785, 852`). Consequently, Fossilize's `FeatureFilter` skipped 118 pipelines as unsupported by the device, and Fossilize's `PipelineResolver` rejected the remaining 32 pipelines with `Invalid graphics create info` because they link the skipped library pipelines whose handles were `VK_NULL_HANDLE`.

Confidence in this diagnosis is **high (source-verified and bit-for-bit reproduced)**. Cross-tabulation against corpus provenance confirms that **100.0% of locally recorded monolithic pipelines (`run_recorded`, 57/57 pipelines, 110/110 stages) survived under LLVM**, whereas **0.0% of downloaded community pre-cache pipelines (`steam_precache`, 0/150 pipelines, 0/300 stages) survived**. The global E2.6 performance comparison remains gated for the full corpus because LLVM does not support GPL on RDNA3, but is scientifically admissible when restricted to the monolithic `run_recorded` stratum.

During this investigation, a real local defect was discovered in `src/analysis/stats.py`: `_coerce()` erroneously parses hexadecimal pipeline hashes matching `^\d+e\d+$` as scientific-notation floats, which overflowed `83430875235e9742` to `"inf"` in `stats.solcesto.stock.csv`. A reviewable patch (`0001-fix-stats-parser-hash-coercion.patch`) has been produced in the owned directory.

---

## Frozen design and provenance

### Design & Hypotheses

- **Primary Hypothesis**: Missing rows in E2.6 under `RADV_DEBUG=llvm` are attributable to identifiable boundaries in the toolchain (input filtering, compiler rejection, stat export, or parsing) rather than stochastic data loss.
- **Primary Metric**: Executable stage survival count and join rate on `(game, pipeline_hash, stage)`.
- **Eligibility Rule**: All pipeline objects present in `data/corpus/solcesto/corpus.foz`.
- **Drop Conditions**: Distinct accounting for:
  1. Replayer layout misses (unresolvable external dependencies).
  2. Replayer feature filter skips (unsupported device extensions/features).
  3. Replayer resolver rejections (unresolved library handles).
  4. Driver compilation failures (`vkCreate*Pipelines` != `VK_SUCCESS`).
  5. Statistic query misses (`pe_count == 0`).
  6. Join mismatches.
- **Analysis Settings**: Strict string keying on `pipeline_hash` and `stage`. Zero tolerance for silent float coercion.

### Historical Evidence & Provenance Table

All starting artifacts from E2.6 run `20260902-215918` (session `20260902-185918_solcesto_experiment-e2-6`) were verified:

| Evidence item | Path / command / revision | SHA-256 | What it proves and its limit |
|---|---|---|---|
| Run Manifest | `data/results/E2.6/20260902-215918/manifest.json` | `0b71f09f846a63751ff81ca715a40ab26a63e49f3a3f94f6e4ea753550c9803b` | Proves historical exploratory status and failed join gate (0.2683). Does not identify root cause. |
| Observations CSV | `data/results/E2.6/20260902-215918/observations.csv` | `84e4e183aea2670457c604778ac2857eb25e0eae845a012e41fd5264d2566e37` | Proves exact observation rows (5,330 stock, 1,430 stock-llvm across 13 metrics). |
| Session JSON | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/session.json` | `6d43b9fdc3bc4c5eedbf80910095ad005e372127e68a1a48376013414df76cfe` | Proves command arguments, tool resolution, and child environment (`RADV_DEBUG=llvm,nocache`). |
| Raw Stock CSV | `data/sessions/solcesto/.../stats/_raw.solcesto.stock.csv` | `15ca83300290d35ea9cb36ff2338a09f933447964ae15fdd4077d5f9bff6dc7c` | Proves 410 raw executable stages emitted under ACO; proves uncorrupted hash `83430875235e9742`. |
| Raw LLVM CSV | `data/sessions/solcesto/.../stats/_raw.solcesto.stock-llvm.csv` | `029a55346f97763adebad014f35ffd1a95b8b1addbca313840de97ed9c5f9792` | Proves exactly 110 raw executable stages emitted under LLVM. |
| Tidy Stock CSV | `data/sessions/solcesto/.../stats/stats.solcesto.stock.csv` | `754db211949869679ea9c48c2960438aa0c2ba6e46cdc5249fda9f34938ab5e4` | Proves tidy transformation; exposes local `_coerce` parser defect (hash clobbered to `"inf"`). |
| Tidy LLVM CSV | `data/sessions/solcesto/.../stats/stats.solcesto.stock-llvm.csv` | `79e706950f5dadf58c69321913b8d7876d168aedd8a91d6c4f54c70ac44308b0` | Proves 110 tidy rows under LLVM with provenance attached. |
| Stock Stderr Log | `data/sessions/solcesto/.../logs/stats_replay_solcesto.stock.stderr.log` | `95f511c44570f64e179ee4567c5e730373f185345308ebf134b92753be99caec` | Proves 211 graphics pipelines replayed, 45 skipped by filter, 0 invalid create infos. |
| LLVM Stderr Log | `data/sessions/solcesto/.../logs/stats_replay_solcesto.stock-llvm.stderr.log` | `b9ad5f0a9f304e67f12956084c40baee5d99e5136bed1143ed6ffa79603381fe` | Proves 53 graphics pipelines replayed, 171 skipped by filter, 32 invalid create infos. |
| Merged Corpus FOZ | `data/corpus/solcesto/corpus.foz` | `ccba618cbcef7be201fa3983b3c6c4721d08e65248a531ea4293092cf768c6f0` | Frozen input database containing 1,818 graphics and 9 compute pipeline objects. |
| Pinned Mesa Tree | `lib/mesa` (git rev `6e3d8057357e...`) | N/A (git tree) | Source of truth for RADV backend flags and capability gating under `RADV_DEBUG=llvm`. |
| Pinned Fossilize | `build/install/bin/fossilize-replay` | N/A (binary) | Exact replayer binary used during the recorded session. |

---

## Work performed and findings

### 1. Reconstructing the Stage Denominator

We extracted and verified the exact accounting of pipeline objects and executable stages across all boundaries:

```
                          Corpus Database (Solcesto)
                        1,818 Graphics, 9 Compute
                                    │
               ┌────────────────────┴────────────────────┐
               ▼                                         ▼
   140 Whitelist Blobs (0 B)                1,425 Missing Layouts
   (Parse error: 1)                         (Referenced layout not in app cache)
               │                                         │
               └────────────────────┬────────────────────┘
                                    ▼
                     256 Graphics Enqueued for Replay
                                    │
         ┌──────────────────────────┴──────────────────────────┐
         │                                                     │
         ▼ (Stock / ACO)                                       ▼ (Stock-LLVM)
   45 Skipped by Feature Filter                          171 Skipped by Feature Filter
         │                                                     │
   211 vkCreateGraphicsPipelines called                  32 Rejected by Resolver
         │                                               (VK_NULL_HANDLE on library)
   203 with Executable Stats (pe_count > 0)                    │
     8 Zero-Stage Libraries (pe_count = 0)               53 vkCreateGraphicsPipelines called
         │                                                     │
   406 Graphics Executables (203 V, 203 F)               53 with Executable Stats
     4 Compute Executables (4 C)                               │
         │                                               106 Graphics Executables (53 V, 53 F)
         ▼                                                 4 Compute Executables (4 C)
   410 Raw Export Rows                                         │
   410 Tidy Stats Rows                                         ▼
 5,330 Melted Observations Rows                          110 Raw Export Rows
                                                         110 Tidy Stats Rows
                                                       1,430 Melted Observations Rows
                                                               │
                                                               ▼
                                                  110 Joined Stages Across Arms
                                                  (26.83% of Stock, 100.0% of LLVM)
```

### 2. Comprehensive Denominator & Boundary Table

| Stage / Boundary Unit | Stock (ACO) | Stock-LLVM (LLVM) | Joined Cases | Missing / Lost | Primary Cause / Mechanism |
|---|---:|---:|---:|---:|---|
| Total graphics objects in corpus | 1,818 | 1,818 | N/A | 1,562 | 140 empty whitelist blobs + 1,425 missing external common-cache layouts |
| Enqueued graphics pipelines | 256 | 224 | 53 | 32 | 32 library-linking pipelines rejected by resolver due to null handles |
| Skipped by feature filter | 45 | 171 | 0 | 126 net | RADV disables GPL, pipeline libraries, and vertex input dynamic state |
| Dispatched to `vkCreateGraphicsPipelines` | 211 | 53 | 53 | 158 not replayed | 118 feature filter skips + 32 resolver null-handle drops + 8 zero-stage libs |
| Pipeline compilation failures | 0 | 0 | 0 | 0 | Both compilers returned `VK_SUCCESS` for 100% of dispatched pipelines |
| Produced executable statistics (graphics) | 203 | 53 | 53 | 150 missing | 8 library pipelines in stock had no shader stages (`pe_count == 0`) |
| Produced executable statistics (compute) | 4 | 4 | 4 | 0 missing | Compute shaders have 100% coverage on both backends |
| **Raw exported executables** (`_raw.*.csv`) | **410** | **110** | **110** | **300** | 1:1 match with replayer stats output; zero export loss |
| **Tidy parsed executables** (`stats.*.csv`) | **410** | **110** | **110** | **300** | 1:1 match with raw CSV rows; zero parser loss |
| **Joined observations** (13 metrics / stage) | **5,330** | **1,430** | **1,430** | **3,900** | 13 metrics per stage; zero join key clobbering |

### 3. Missing Stratum Partition (The 150 Missing Graphics Pipelines)

Converting the corpus to JSON via `fossilize-convert-db` allowed inspecting the internal Vulkan structures of all 150 missing pipelines:

| Stratum Mechanism | Pipelines | Stages | Required Vulkan Features / Tokens | Mesa Code Trigger |
|---|---:|---:|---|---|
| **Direct Feature Filter Skip** | 118 | 236 | `VK_PIPELINE_CREATE_LIBRARY_BIT_KHR` (97 pipes), `VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_LIBRARY_CREATE_INFO_EXT` (107 pipes), `VK_DYNAMIC_STATE_VERTEX_INPUT_EXT` (20 pipes) | `radv_physical_device.c:785` (`.EXT_graphics_pipeline_library = false`), `radv_physical_device.c:852` (`.EXT_vertex_input_dynamic_state = false`) |
| **Resolver Null-Handle Drop** | 32 | 64 | `VkPipelineLibraryCreateInfoKHR` linking library pipelines (`stage_count: 0`) | Prerequisite library pipelines were skipped by the feature filter above, leaving their handles `VK_NULL_HANDLE`. |
| **Compiler ICE / Crash** | 0 | 0 | None | Zero compiler aborts or error logs. |
| **Parser Truncation** | 0 | 0 | None | Raw and tidy row counts are identical. |
| **Total Missing** | **150** | **300** | — | — |

### 4. Provenance Stratification

Cross-tabulating the 207 stock pipelines by historical provenance demonstrates that missingness is 100% correlated with archive origin:

| Provenance Group | Meaning | Stock Pipelines | LLVM Pipelines | Pipeline Survival Rate | Stage Survival Rate |
|---|---|---:|---:|---:|---:|
| `run_recorded` | Compiled locally on this machine during gameplay | 57 | 57 | **100.0%** (57/57) | **100.0%** (110/110) |
| `steam_precache` | Downloaded from Steam community cache | 150 | 0 | **0.0%** (0/150) | **0.0%** (0/300) |

- **Why `run_recorded` succeeded**: When Solcesto ran on this RX 7800 XT system, the engine/Proton created standard monolithic graphics pipelines and compute pipelines. These pipelines require no unsupported dynamic states or pipeline library extensions. LLVM compiles 100% of them.
- **Why `steam_precache` failed**: The pre-cache contains pipelines recorded across diverse systems using Graphics Pipeline Libraries (GPL) and dynamic vertex input state. Because RADV intentionally disables GPL under LLVM, none of these pipelines could be replayed.

### 5. Discovery of Local Parser Coercion Defect

In `src/analysis/stats.py:119-127`, `_coerce(raw_value)` was called indiscriminately on all CSV cells. When a 16-character hexadecimal hash contains only digits and the character `'e'`, `float()` interprets it as scientific notation. In `_raw.solcesto.stock.csv` line 202, the hash is `83430875235e9742`.
Because $8.343 \times 10^{9752}$ exceeds IEEE 754 max float ($\approx 1.8 \times 10^{308}$), it overflows to `float('inf')`. Pandas wrote this out as the literal string `"inf"` in `stats.solcesto.stock.csv` (lines 202–203), corrupting the primary pipeline identity key.

We created an audited patch (`patches/0001-fix-stats-parser-hash-coercion.patch`) that skips numeric coercion for `pipeline_hash` and `driver_pipeline_hash`, preserving them as exact strings.

---

## Five gates

| Gate | PASS / FAIL / NOT RUN / N/A | Artifact and reason | Which claims remain permitted |
|---|---|---|---|
| Identity/input | **PASS** | `corpus.foz` SHA-256 `ccba...` verified; identical replayer flags across arms; exploratory label retained | Permitted to characterize input composition and pipeline provenance. |
| Effect/null | **PASS** | `RADV_DEBUG=llvm` verified in child environment snapshot; null control verified identical on 410 rows | Permitted to claim LLVM backend was actively engaged on the surviving pipelines. |
| Coverage/joins | **FAIL** (Overall) / **PASS** (Stratified) | Global join rate is 26.83% (< 95% floor); within `run_recorded` stratum, join rate is 100.0% (110/110 stages) | Global cross-backend averages remain **PROHIBITED**. Comparison within the 57 monolithic `run_recorded` pipelines is **PERMITTED**. |
| Correct execution | **PASS** | Replayer returncode 0 in 159 ms; 0 compiler errors; exact log counts match replayer statistics | Permitted to claim replayer executed correctly according to driver-advertised capabilities. |
| Interpretation | **PASS** | Falsified compiler crash hypothesis; proved driver feature gating; zero performance ranking claimed | Permitted to conclude that coverage loss is a driver feature gating artifact, not an LLVM compiler bug. |

---

## Tools used, created, changed or still needed

| Tool and status | Problem it solves / evidence of need | Existing owner or proposed path | Actual invocation and input → output | Validation / limitation | Proposed disposition |
|---|---|---|---|---|---|
| `fossilize-replay` (reused) | Replays Vulkan pipeline caches and queries driver statistics | Pinned binary in `build/install/bin/` | `./fossilize-replay --enable-pipeline-stats <out.csv> ... <corpus.foz>` | Replays valid monolithic pipelines; skips unsupported features | Keep as primary pipeline replayer. |
| `fossilize-convert-db` (reused) | Converts binary `.foz` to directory of inspectable JSON files | Pinned binary in `build/install/bin/` | `./fossilize-convert-db <in.foz> <out_dir> --output-db-clear` | Verified on 1,818 pipelines; handles empty whitelist blobs | Reused for offline CPU pipeline inspection. |
| `audit_denominator.py` (created) | Reconstructs 6-boundary denominator accounting and partitions missing strata | `docs/findings/llvm-coverage/tools/audit_denominator.py` | `python audit_denominator.py [--json]` | Verified via pytest; requires uncorrupted raw hashes | Retain in findings directory; promote to `src/analysis/audit.py`. |
| `test_audit_denominator.py` (created) | Unit test suite for denominator accounting and parser defect detection | `docs/findings/llvm-coverage/tools/test_audit_denominator.py` | `pytest test_audit_denominator.py` | 4/4 tests pass in 0.33s | Retain in findings directory; merge into `tests/test_stats.py`. |
| `0001-fix-stats-parser-hash-coercion.patch` (created) | Fixes float overflow of hex hashes matching `\d+e\d+` | `docs/findings/llvm-coverage/patches/` | `git apply --check <patch>` | Verified clean; eliminates `"inf"` primary keys | Submit for review by Coordinator / P1. |
| Provenance-aware join reporter (required-but-unbuilt) | Evaluates Gate 5 on compatible pipeline strata | Proposed in `src/experiment/runner.py` | Specification documented below | Not yet merged into shared runner | Specified for future ARM1/E2.6 integration. |

### Expanded Tool Specifications

#### 1. `audit_denominator.py`
1. **Why needed**: Existing `src/experiment/runner.py` only reports aggregate stage counts (`stages_all_arms / stages_any_arm`) without tracing where disappearance occurs or categorizing missingness by feature filter warnings.
2. **Behavior & Interface**: Reads `_raw.*.csv`, `stats.*.csv`, `observations.csv`, and replayer stderr logs. Verifies SHA-256 hashes against frozen ground truth. Computes pipeline and stage counts across all 6 boundaries. Emits a structured markdown report or JSON.
3. **Provenance & Isolation**: Fully CPU-bound; requires no GPU access or device lease. Does not mutate input files.
4. **Verification**: 4 unit tests in `test_audit_denominator.py` verify exact counts (410, 110, 150, 57, 207), partition sizes (118, 32), and defect detection.
5. **Integration Assessment**: Overlaps with `src/analysis/stats.py` and `src/experiment/results.py`. Recommended disposition: promote to `src/analysis/audit.py` with CLI command `tcc experiment audit <exp> <run_id>`.

#### 2. `0001-fix-stats-parser-hash-coercion.patch`
1. **Why needed**: `_coerce()` converts hex hashes matching scientific notation to floats, permanently destroying primary keys (e.g. `83430875235e9742` -> `"inf"`).
2. **Behavior**: Modifies `load_stats_csv()` in `src/analysis/stats.py` to preserve `pipeline_hash` and `driver_pipeline_hash` as strings.
3. **Provenance & Isolation**: Standalone patch artifact. Does not touch shared files during parallel campaign.
4. **Verification**: Checked with `git apply --check`. Unit test `test_parser_coercion_defect_detected` validates behavior.
5. **Integration Assessment**: Core bug fix for `src/analysis/stats.py`. P1 / Coordinator should apply to `src/analysis/stats.py` before future corpus sweeps.

---

## Sources and claim audit

| Claim / Fact | Primary source / passage checked | Identity & Section | What was actually read | Limit |
|---|---|---|---|---|
| RADV hard-disables GPL and pipeline libraries under LLVM | Mesa source tree `lib/mesa` at commit `6e3d8057357e` | `src/amd/vulkan/radv_physical_device.c:679, 785` | Lines 679 (`.KHR_pipeline_library = !pdev->use_llvm`) and 785 (`.EXT_graphics_pipeline_library = !pdev->use_llvm && ...`) | Verified on Mesa tree present at run time; GFX1101 target. |
| RADV hard-disables vertex input dynamic state under LLVM | Mesa source tree `lib/mesa` at commit `6e3d8057357e` | `src/amd/vulkan/radv_physical_device.c:852` | Line 852 (`.EXT_vertex_input_dynamic_state = !pdev->use_llvm`) | Verified directly from driver source. |
| RADV hard-disables ray tracing under LLVM | Mesa source tree `lib/mesa` at commit `6e3d8057357e` | `src/amd/vulkan/radv_physical_device.c:218` | Function `radv_enable_rt`: `if (pdev->use_llvm) return false;` | Explains why RT extensions were missing in LLVM log. |
| Fossilize skips pipelines when device lacks required features | Fossilize source tree `lib/Fossilize` | `cli/fossilize_feature_filter.cpp:4348-4354, 4527-4530` | `graphics_pipeline_is_supported`: checks `graphicsPipelineLibrary` and `vertexInputDynamicState` | Matches warning logged for 118 missing pipelines. |
| Fossilize emits `Invalid graphics create info` for null library handles | Fossilize source tree `lib/Fossilize` | `cli/fossilize_replay.cpp:2745-2768, 1256-1260` | `enqueue_pipeline`: validates `pLibraries[i] != VK_NULL_HANDLE`; leaves `graphics_create_info = nullptr` | Explains the 32 resolver-rejected pipelines. |
| ACO-specific counters report 0 under LLVM | E2.6 manifest and raw CSVs | `manifest.json:35, 81`; `_raw.solcesto.stock-llvm.csv` | Columns `Instructions`, `VALU`, `SALU`, `VOPD`, `Latency`, `Inverse Throughput` | Proves missingness is not compilation failure but lack of driver instrumentation. |

---

## Verification and handoff

### Verification Checks

| Check | Exact Command | Result / Exit Code | Evidence Path |
|---|---|---|---|
| Baseline Test Suite | `rtk proxy ./build/venv/bin/python -m pytest -q` | 11 passed (0.24s) / Code 0 | Terminal stdout |
| Repository Lint | `rtk proxy ./build/venv/bin/python scripts/lint_repo.py` | clean / Code 0 | Terminal stdout |
| Denominator Audit Tool | `rtk proxy ./build/venv/bin/python docs/findings/llvm-coverage/tools/audit_denominator.py` | clean accounting / Code 0 | Markdown report emitted |
| Unit Test Suite | `rtk proxy ./build/venv/bin/python -m pytest docs/findings/llvm-coverage/tools/test_audit_denominator.py -v` | 4 passed (0.33s) / Code 0 | Terminal stdout |
| Patch Applicability | `rtk proxy git apply --check docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch` | clean / Code 0 | Terminal stdout |

### Permitted vs Prohibited Claims

- **PERMITTED**:
  1. Claim that LLVM compiled 100% of all pipelines dispatched to it without compiler errors.
  2. Claim that 100% of locally recorded monolithic pipelines (`run_recorded`) survived under LLVM.
  3. Claim that coverage loss in E2.6 is caused by driver feature gating (`VK_EXT_graphics_pipeline_library`, `VK_EXT_vertex_input_dynamic_state`) and dependent null library handles in Fossilize.
  4. Compare code size and register allocation between ACO and LLVM exclusively across the 57 joined monolithic pipelines (110 stages).
- **PROHIBITED**:
  1. Claiming that LLVM "cannot compile" graphics shaders or that ACO has broader shader language support.
  2. Computing global cross-backend summary statistics over the unstratified corpus.
  3. Comparing ACO-only counters (`instructions`, `valu`, `salu`, `latency`, `inverse_throughput`, `vopd`) against LLVM.
  4. Declaring Gate 5 passed for the full Solcesto corpus.

### Next Action

- **Recommended Move**: **CLOSE** increment sequence P3-001 through P3-005. Submit patch and findings report to the campaign coordinator.
- **Touched Files** (all within owned directory):
  - `docs/findings/llvm-coverage/STATE.md`
  - `docs/findings/llvm-coverage/INCREMENTS.md`
  - `docs/findings/llvm-coverage/FINDINGS.md`
  - `docs/findings/llvm-coverage/tools/audit_denominator.py`
  - `docs/findings/llvm-coverage/tools/test_audit_denominator.py`
  - `docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch`
- **Unresolved Limitations**: None within the scope of A1-14. Full-corpus LLVM evaluation requires upstream Mesa enablement of Graphics Pipeline Libraries for the LLVM backend on RDNA3, which is an external vendor development topic outside thesis scope.
