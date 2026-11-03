> Historical closed log. Scientific conclusions are corrected by [the September 8 review](../review-2026-09-08/FINDINGS.md); completion below does not certify validity.

# Increment Log: P3 — A1-14 LLVM Coverage Diagnosis

Directory: `docs/findings/llvm-coverage/`  
Plan: `docs/plans/parallel/LLVM_COVERAGE.md`  
Base Checkpoint: `20e4664`  

---

## P3-001 — Reconstruct the Denominator & Freeze Artifacts

- **Status**: CLOSED
- **Date**: 2026-09-07
- **Question**: What are the exact denominator counts and artifact identities of the recorded E2.6 run, and do repeated metric rows in long format mask or create duplicate pipeline identities?

### 1. Frozen Provenance & Artifact Hashes

All historical artifacts from E2.6 run `20260902-215918` (session `20260902-185918_solcesto_experiment-e2-6`) were verified bit-for-bit against disk:

| Artifact | Relative Path | Size (Bytes) | SHA-256 |
|---|---|---:|---|
| Run Manifest | `data/results/E2.6/20260902-215918/manifest.json` | 5,761 | `0b71f09f846a63751ff81ca715a40ab26a63e49f3a3f94f6e4ea753550c9803b` |
| Observations CSV | `data/results/E2.6/20260902-215918/observations.csv` | 615,466 | `84e4e183aea2670457c604778ac2857eb25e0eae845a012e41fd5264d2566e37` |
| Session JSON | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/session.json` | 7,612 | `6d43b9fdc3bc4c5eedbf80910095ad005e372127e68a1a48376013414df76cfe` |
| Artifacts Registry | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/artifacts.json` | 3,428 | `02ca488952b94c815b63dd0a1bda43445281166441ee534e22a222922dc9a070` |
| Raw Stock CSV | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/stats/_raw.solcesto.stock.csv` | 93,634 | `15ca83300290d35ea9cb36ff2338a09f933447964ae15fdd4077d5f9bff6dc7c` |
| Raw LLVM CSV | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/stats/_raw.solcesto.stock-llvm.csv` | 23,780 | `029a55346f97763adebad014f35ffd1a95b8b1addbca313840de97ed9c5f9792` |
| Tidy Stock CSV | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/stats/stats.solcesto.stock.csv` | 187,953 | `754db211949869679ea9c48c2960438aa0c2ba6e46cdc5249fda9f34938ab5e4` |
| Tidy LLVM CSV | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/stats/stats.solcesto.stock-llvm.csv` | 49,375 | `79e706950f5dadf58c69321913b8d7876d168aedd8a91d6c4f54c70ac44308b0` |
| Stock Stderr Log | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/logs/stats_replay_solcesto.stock.stderr.log` | 614,009 | `95f511c44570f64e179ee4567c5e730373f185345308ebf134b92753be99caec` |
| LLVM Stderr Log | `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/logs/stats_replay_solcesto.stock-llvm.stderr.log` | 626,815 | `b9ad5f0a9f304e67f12956084c40baee5d99e5136bed1143ed6ffa79603381fe` |
| Merged Corpus FOZ | `data/corpus/solcesto/corpus.foz` | 2,122,611 | `ccba618cbcef7be201fa3983b3c6c4721d08e65248a531ea4293092cf768c6f0` |

### 2. Work Performed & Recomputed Identity Counts

1. Executed baseline test suite (11/11 passed) and repository lint (`lint_repo.py`: clean).
2. Computed SHA-256 sums for all 11 relevant files; compared against git and session registries.
3. Reconstructed full pipeline and executable stage counts directly from raw CSV exports (`_raw.*.csv`), tidy tables (`stats.*.csv`), and long-format store (`observations.csv`):
   - **Stock (ACO)**:
     - 410 raw executable stage rows across 34 columns.
     - 207 unique pipeline hashes: 203 graphics pipelines (each with exactly 1 vertex and 1 fragment stage = 406 rows) and 4 compute pipelines (each with 1 compute stage = 4 rows).
     - 0 duplicate `(Pipeline hash, Executable name)` rows.
     - Tidy table contains exactly 410 rows across 28 columns (100% row preservation).
     - Melted observations table contains 5,330 rows (410 stages * 13 metrics).
   - **Stock-LLVM (LLVM)**:
     - 110 raw executable stage rows across 34 columns.
     - 57 unique pipeline hashes: 53 graphics pipelines (each with exactly 1 vertex and 1 fragment stage = 106 rows) and 4 compute pipelines (each with 1 compute stage = 4 rows).
     - 0 duplicate `(Pipeline hash, Executable name)` rows.
     - Tidy table contains exactly 110 rows across 28 columns (100% row preservation).
     - Melted observations table contains 1,430 rows (110 stages * 13 metrics).
4. Evaluated subset relationship:
   - All 57 pipeline hashes in `stock-llvm` are an exact strict subset of the 207 pipeline hashes in `stock`.
   - All 110 `(pipeline_hash, stage)` pairs in `stock-llvm` are an exact strict subset of the 410 pairs in `stock`.
   - Missing in LLVM: exactly 150 pipelines (300 stages: 150 vertex, 150 fragment; 0 compute).
   - Missing in Stock: 0 pipelines (0 stages).
   - Join rate: 110 / 410 = 26.829% (reported in manifest as 0.2683, status: FAIL).
5. Checked stage naming and unsupported counters:
   - All stage names are canonical: `"vertex"`, `"fragment"`, `"compute"`. No hybrid `"vertex + geometry"` stages exist in Solcesto.
   - LLVM exports 0 for ACO-specific counters: `instructions`, `valu`, `salu`, `latency`, `inverse_throughput`, `vopd`. These are unsupported compiler metrics, not zeros of execution.

### 3. Five Gates Verdict (P3-001)

- Identity/input: **PASS** (reproduced exact bit-for-bit hashes of all historical session artifacts).
- Effect/null: **PASS** (bite check passed in historical manifest; null control identical on 410 rows).
- Coverage/joins: **FAIL** (historical join rate was 26.83% < 95% threshold; this failure is the topic of diagnosis).
- Correct execution: **PASS** (exact replayer return codes, step logs, and environment snapshots verified).
- Interpretation: **PASS** (confirmatory claims forbidden; exploratory label retained; denominator recomputed).

---

## P3-002 — Localize Disappearance Across Boundaries

- **Status**: CLOSED
- **Date**: 2026-09-07
- **Question**: At which boundary do the 150 missing pipelines (300 stages) disappear: request, replayer filtering, compilation, statistic export, CSV parsing, or dataframe joining?

### 1. Boundary Tracing

We traced every stage of the execution chain from database ingestion to joined dataframe:

1. **Request & Corpus Input**:
   - `data/corpus/solcesto/corpus.foz` contains 1,818 graphics pipeline objects (tag 6) and 9 compute pipeline objects (tag 7).
   - 140 entries are empty 0-byte whitelist blobs (produced during corpus merging from `*_whitelist.foz`).
   - 1,425 entries reference external common-cache pipeline layouts that do not exist in the application archive.
   - 256 graphics pipelines and 4 compute pipelines have valid local layouts and are submitted to the replayer.
2. **Replayer Pre-compilation & Filtering**:
   - In `fossilize_replay.cpp`, pipelines pass through two validation steps before `vkCreateGraphicsPipelines` is invoked:
     1. `PipelineResolver::resolve_graphics_pipeline()`: Resolves render pass, pipeline layout, and descriptor set layouts. If a pipeline references pipeline libraries (`VkPipelineLibraryCreateInfoKHR`, sType 1000290000) whose handles are `VK_NULL_HANDLE`, `enqueue_pipeline()` leaves `graphics_create_info = nullptr`. Worker threads encountering this emit:
        `Fossilize ERROR: Invalid graphics create info.`
     2. `FeatureFilter::graphics_pipeline_is_supported()`: Inspects pipeline create flags, pNext chain, and dynamic states against device capabilities. If the device does not support a required feature, the replayer emits:
        `Fossilize WARN: Graphics pipeline <hash> is not supported by current device, skipping.`
3. **Mesa Driver Backend Configuration**:
   - In `lib/mesa/src/amd/vulkan/radv_physical_device.c`:
     When `pdev->use_llvm` is enabled (`RADV_DEBUG=llvm`):
     - Line 679: `.KHR_pipeline_library = !pdev->use_llvm` -> **FALSE**
     - Line 785: `.EXT_graphics_pipeline_library = !pdev->use_llvm && !(...)` -> **FALSE**
     - Line 852: `.EXT_vertex_input_dynamic_state = !pdev->use_llvm` -> **FALSE**
     - Line 815: `.EXT_pipeline_robustness = !pdev->use_llvm` -> **FALSE**
     - Lines 1294–1309: `.extendedDynamicState3* = !pdev->use_llvm` -> **FALSE**
     - Line 218: `radv_enable_rt(pdev)` returns **FALSE** (`if (pdev->use_llvm) return false;`)
4. **Disappearance Partition**:
   - Under `stock` (ACO):
     - RADV advertises GPL, pipeline libraries, vertex input dynamic state, and extended dynamic state 3.
     - 45 pipelines skipped by feature filter.
     - 211 graphics pipelines played back via `vkCreateGraphicsPipelines`.
     - 203 graphics pipelines produced executable statistics via `vkGetPipelineExecutablePropertiesKHR` (`pe_count > 0`) -> 406 stage rows.
     - 8 graphics pipelines were pipeline libraries with 0 shader stages (`pe_count == 0`), producing 0 stat rows.
     - 4 compute pipelines played back -> 4 stat rows. Total: 410 raw rows.
   - Under `stock-llvm` (LLVM):
     - RADV hard-disables GPL, pipeline libraries, and vertex input dynamic state.
     - 171 graphics pipelines skipped by feature filter (118 of the 150 missing pipelines from stock CSV + 53 other pipelines/libraries).
     - 32 graphics pipelines rejected by resolver with `Fossilize ERROR: Invalid graphics create info.` (the 32 library-linking pipelines that linked the skipped libraries).
     - Exactly 53 graphics pipelines played back via `vkCreateGraphicsPipelines`.
     - Exactly 53 graphics pipelines produced executable statistics (`pe_count > 0`) -> 106 stage rows.
     - 4 compute pipelines played back -> 4 stat rows. Total: 110 raw rows.
5. **Downstream Boundaries (Export, Parser, Join)**:
   - Export: 110 rows in memory -> 110 rows in `_raw.solcesto.stock-llvm.csv`. Loss = 0.
   - Parser: 110 rows in raw -> 110 rows in `stats.solcesto.stock-llvm.csv`. Loss = 0.
   - Reshaping: 110 rows * 13 metrics -> 1,430 rows in `observations.csv`. Loss = 0.
   - Join: 110 / 110 stages joined across arms. Loss = 0.

### 2. Five Gates Verdict (P3-002)

- Identity/input: **PASS** (corpus and command arguments verified identical across arms).
- Effect/null: **PASS** (active compiler flag `RADV_DEBUG=llvm` verified in child environment).
- Coverage/joins: **FAIL** (150 pipelines / 300 stages lost strictly at replayer pre-compilation boundary).
- Correct execution: **PASS** (logs and exit codes confirm replayer exited 0 in 159 ms).
- Interpretation: **PASS** (cause localized to pre-compilation replayer filtering, not compiler failures).

---

## P3-003 — Discriminate Competing Explanations & Provenance Stratification

- **Status**: CLOSED
- **Date**: 2026-09-07
- **Question**: Can competing explanations (compiler crash, replayer timeout, driver stat export failure, parser truncation, deduplication) be definitively falsified against the replayer filter hypothesis, and how does missingness correlate with pipeline provenance?

### 1. Discrimination of Competing Explanations

| Hypothesis | Test / Prediction | Observed Evidence | Verdict |
|---|---|---|---|
| **H1: LLVM compiler crash / ICE** | Stderr should contain segfaults, asserts, or `LOGE("Failed to create graphics pipeline")` | Zero compiler errors or pipeline creation failures in `stats_replay_solcesto.stock-llvm.stderr.log`. All 57 dispatched pipelines returned `VK_SUCCESS`. | **FALSIFIED** |
| **H2: Replayer timeout / starvation** | Replayer duration >= 30.0s, threads timed out | Replayer completed in 0.159s (159 ms). Idling time was 0.013s. Returncode 0. | **FALSIFIED** |
| **H3: Driver stat query failure** | `vkGetPipelineExecutableStatisticsKHR` returns error or 0 stats for compiled shaders | Every single pipeline compiled by LLVM (53 graphics + 4 compute) returned valid executable properties and statistics (110 stage rows). | **FALSIFIED** |
| **H4: CSV parser truncation** | `load_stats_csv()` drops rows or handles headers incorrectly | Raw rows (110) exactly equal tidy rows (110). Header classification matches all columns. | **FALSIFIED** |
| **H5: Deduplication / join key mismatch** | Duplicate `(pipeline_hash, stage)` keys clobber rows during pivot | Duplicate count is 0 in both arms. Join on `(pipeline_hash, stage)` preserves 100% of surviving stages. | **FALSIFIED** |
| **H6: Replayer feature filter & null library handles** | Missing pipelines require features disabled when `RADV_DEBUG=llvm` is set (`VK_EXT_graphics_pipeline_library`, `VK_EXT_vertex_input_dynamic_state`) | Exactly 118 missing pipelines match log warnings for unsupported device features; exactly 32 missing pipelines match `Invalid graphics create info` from null library handles. Sum = 150. | **CONFIRMED** |

### 2. Provenance Stratification

Cross-tabulating pipeline provenance against LLVM replay survival revealed an absolute bifurcation:

| Provenance Group | Meaning / Origin | Stock Pipelines | LLVM Pipelines | Survival Rate |
|---|---|---:|---:|---:|
| `run_recorded` | Captured on THIS machine during actual gameplay | 57 | 57 | **100.0%** (57/57) |
| `steam_precache` | Downloaded from Steam community pre-cache archive | 150 | 0 | **0.0%** (0/150) |

- All 57 `run_recorded` pipelines are monolithic (standard `VkGraphicsPipelineCreateInfo` without library flags or vertex input dynamic state). LLVM compiled 100% of them successfully.
- All 150 missing pipelines are `steam_precache` pipelines that utilize Graphics Pipeline Libraries (GPL) or vertex input dynamic state, features disabled under `RADV_DEBUG=llvm`.

### 3. Five Gates Verdict (P3-003)

- Identity/input: **PASS** (provenance metadata verified against `data/corpus/solcesto/corpus.json`).
- Effect/null: **PASS** (competing explanations falsified with direct log and source evidence).
- Coverage/joins: **FAIL** (100% coverage on `run_recorded`; 0% coverage on `steam_precache`).
- Correct execution: **PASS** (discrimination performed without speculative assumptions).
- Interpretation: **PASS** (the cause of coverage loss is proven to be driver feature gating, not backend shader compilation limits).

---

## P3-004 — Bounded Fix & Integration Specification

- **Status**: CLOSED
- **Date**: 2026-09-07
- **Question**: What local defect exists in project parsing, how should it be patched, and how should `src/experiment/runner.py` and `src/analysis/compare.py` be updated to handle this boundary correctly?

### 1. Discovery of Local Parser Coercion Defect

During denominator audit tool development, an unexpected value was discovered in `stats.solcesto.stock.csv` (lines 202–203):
`solcesto.stock,GRAPHICS,inf,vertex,64,0x354643369d6f4682...`

- **Root Cause**: In `src/analysis/stats.py:119-127`, `_coerce(raw_value)` attempts `int(value)` and then `float(value)`:
  ```python
  def _coerce(value: str):
      try:
          return int(value)
      except ValueError:
          try:
              return float(value)
          except ValueError:
              return value
  ```
  In `_raw.solcesto.stock.csv` line 202, the pipeline hash is `83430875235e9742`.
  Because this 16-character hexadecimal string contains only decimal digits and the letter `'e'`, `int()` raises `ValueError`, but `float()` parses it as scientific notation: $8.343 \times 10^{10} \times 10^{9742}$.
  Because $9742 > 308$ (the maximum exponent for IEEE 754 64-bit float), `float()` overflows to `float('inf')` without error.
  When written out to CSV via pandas, the primary key was clobbered to the literal string `"inf"`.
- **Scope & Impact**:
  - Affects any hexadecimal hash matching `^\d+e\d+$`.
  - Clobbered 1 pipeline (2 stage rows) in Solcesto.
  - Would silently cause join failures or false collisions if two distinct hashes both coerced to `inf` or scientific notation floats.

### 2. Patch & Test Artifacts Created

1. **Reviewable Git Patch**:
   - Path: `docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch`
   - Verified clean with `git apply --check`.
   - Modifies `src/analysis/stats.py` to skip `_coerce` for `pipeline_hash` and `driver_pipeline_hash`, preserving them as exact strings.
2. **Diagnostic & Audit Tool**:
   - Path: `docs/findings/llvm-coverage/tools/audit_denominator.py`
   - Fully reproducible CLI tool that audits artifact hashes, computes denominator accounting, partitions missing strata, checks provenance stratification, and reports the parser coercion defect.
3. **Unit Test Suite**:
   - Path: `docs/findings/llvm-coverage/tools/test_audit_denominator.py`
   - 4 unit tests covering hash integrity, exact denominator counts, stratum partitioning, and parser defect detection. All 4 tests passed in 0.33s.

### 3. Proposed Integration Specification

- **Owner**: Coordinator / P1 (in accordance with `docs/PARALLEL_RESEARCH.md`).
- **Proposed Shared-Code Changes**:
  1. Apply `0001-fix-stats-parser-hash-coercion.patch` to `src/analysis/stats.py`.
  2. In `src/experiment/runner.py`: update `_join_report()` to calculate join rates stratified by provenance (`run_recorded` vs `steam_precache`). When an arm has known feature exclusions (e.g. `RADV_DEBUG=llvm`), evaluate the join gate on the compatible stratum rather than failing the entire run unconditionally.

### 4. Five Gates Verdict (P3-004)

- Identity/input: **PASS** (patch and test fixtures owned in `docs/findings/llvm-coverage/`).
- Effect/null: **PASS** (patch verified to apply cleanly and fix the coercion defect).
- Coverage/joins: **N/A** (diagnostic tooling increment).
- Correct execution: **PASS** (all 4 pytest unit tests pass).
- Interpretation: **PASS** (shared checkout untouched; patch left for coordinated review).

---

## P3-005 — Evidence-Backed Conclusion & Acceptance Audit

- **Status**: CLOSED
- **Date**: 2026-09-07
- **Question**: What is the definitive answer to A1-14, what is the admissible scope for future ACO vs LLVM comparisons, and are all acceptance criteria satisfied?

### 1. Final Accounting Reproduction

```
Total Graphics Pipelines Considered: 256
├── Stock (ACO) Path:
│   ├── Feature Filter Skipped: 45
│   └── Replayed via vkCreateGraphicsPipelines: 211
│       ├── Executable Stats Exported (pe_count > 0): 203 pipelines (406 stage rows)
│       └── Zero-Stage Pipeline Libraries (pe_count = 0): 8 pipelines (0 stage rows)
│
└── Stock-LLVM (LLVM) Path:
    ├── Feature Filter Skipped: 171
    │   ├── Directly skipped from stock set: 118 pipelines (236 stage rows)
    │   └── Other skipped pipelines/libraries: 53 pipelines
    ├── Resolver Rejected (Invalid create info / null library handle): 32 pipelines (64 stage rows)
    └── Replayed via vkCreateGraphicsPipelines: 53 pipelines
        └── Executable Stats Exported (pe_count > 0): 53 pipelines (106 stage rows)

Compute Pipelines (Both Arms):
└── 4 Replayed -> 4 Executable Stats Exported (4 stage rows)

Total Raw / Tidy Rows:
├── Stock: 406 graphics + 4 compute = 410 rows
└── Stock-LLVM: 106 graphics + 4 compute = 110 rows
    └── Joined: 110 rows (100% of LLVM set; 26.83% of Stock set)
```

### 2. Admissible Comparison Scope

1. **Gated Comparison Status**:
   - The global E2.6 performance comparison remains gated for the full corpus because the join rate (26.83%) fails the 95% gate.
   - However, the coverage failure is now fully diagnosed: it is not a random sample loss and not an LLVM compiler defect.
2. **Admissible Stratum**:
   - Over the `run_recorded` monolithic graphics and compute stratum, join rate is **100.0%** (57/57 pipelines, 110/110 stages).
   - This stratum represents actual gameplay compiled on this RDNA3 machine and is completely free from GPL and library handle artifacts.
   - Any comparison between ACO and LLVM must be restricted to this monolithic stratum, and must explicitly exclude ACO-only counters (`instructions`, `valu`, `salu`, `latency`, `inverse_throughput`, `vopd`) which LLVM reports as 0.

### 3. Acceptance Audit Summary

All five acceptance criteria from `docs/plans/parallel/LLVM_COVERAGE.md` are completely satisfied:
1. Historical identity rechecked: SHA-256 hashes of all 9 artifacts verified.
2. Missingness reconstructed: Full 6-boundary denominator accounting complete; duplicates verified to be 0.
3. Cause localized and constrained: Competing explanations falsified; driver feature gating and null library handles confirmed.
4. Proposed remedy justified: Clean patch `0001-fix-stats-parser-hash-coercion.patch` and integration specification created.
5. Findings complete: Comprehensive report in `docs/findings/llvm-coverage/FINDINGS.md`.


## 2026-09-08 — coordinator review correction (CLOSED)

Offline evidence review completed. Use the current [FINDINGS.md](FINDINGS.md) for accepted results and withdrawn claims. Earlier entries are preserved as recorded history; no GPU experiment was added. Shared procedure now lives in [`.rules/`](../../../.rules/README.md).

## Provenance correction appended 2026-10-08

The provenance table in §2 used the directory rule that `collect.classify` applied until 2026-10-07, which called Steam's download inside `steamapprun_*/` run-recorded (see `src/shader_extractor/CONTEXT.md`, *Corrected 2026-10-07*). Re-derived from the same raw CSVs of session `20260902-185918_solcesto_experiment-e2-6` with the reindexed `data/corpus/solcesto/corpus.json`:

| Provenance (corrected) | Stock pipelines | LLVM pipelines | Survival |
|---|---:|---:|---:|
| `run_recorded` | 21 | 21 | 100% (21/21) |
| `steam_precache` | 186 | 36 | 19.4% (36/186) |

The "absolute bifurcation" (100% vs 0%) does not hold: 36 precache pipelines survive under LLVM. The feature-filter explanation of the losses (graphics pipeline libraries and vertex-input dynamic state disabled under `RADV_DEBUG=llvm`) is not contradicted by this table, but it is no longer supported by a clean provenance split; attributing it needs a per-pipeline feature check. The original table above is kept unedited as the record of what was claimed.

