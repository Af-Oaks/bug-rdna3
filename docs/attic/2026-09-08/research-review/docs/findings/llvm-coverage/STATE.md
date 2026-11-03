# P3 State — A1-14 LLVM Coverage Diagnosis

- Date: 2026-09-07
- Commit / checkpoint: `20e4664` + uncommitted research campaign additions
- Active Plan: `docs/plans/parallel/LLVM_COVERAGE.md`
- Increments Status: P3-001 through P3-005 CLOSED (complete)
- Owned directory: `docs/findings/llvm-coverage/`

## Current Status & Summary of Evidence

- Test suite: 15/15 passed (11 baseline + 4 diagnostic unit tests). Repo lint clean (`scripts/lint_repo.py`).
- Frozen historical run: E2.6 (`20260902-215918`), session `20260902-185918_solcesto_experiment-e2-6`.
- Verified artifact SHA-256 hashes for all 11 relevant files.
- Denominator accounting & disappearance boundary localized:
  - 150 missing pipelines (300 stages) under LLVM disappear strictly at pre-compilation filtering inside `fossilize-replay`.
  - 118 pipelines skipped by `FeatureFilter::graphics_pipeline_is_supported` due to features/extensions disabled under `RADV_DEBUG=llvm` (`VK_EXT_graphics_pipeline_library`, `VK_KHR_pipeline_library`, `VK_EXT_vertex_input_dynamic_state`).
  - 32 pipelines rejected by `PipelineResolver` with `Fossilize ERROR: Invalid graphics create info` because they link the skipped library pipelines (`VK_NULL_HANDLE`).
  - 0 pipelines lost to compiler errors, ICEs, export truncation, CSV parsing, or dataframe joins.
- Provenance stratification:
  - `run_recorded`: 57/57 pipelines survived (100.0% survival; 110/110 stages).
  - `steam_precache`: 0/150 pipelines survived (0.0% survival; 0/300 stages).
- Local parser defect discovered & patched:
  - `src/analysis/stats.py:119-127` `_coerce` numeric overflow on hex hashes matching `\d+e\d+` (`83430875235e9742` -> `"inf"` in `stats.solcesto.stock.csv`).
  - Reviewable patch: `docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch`.
- Admissible comparison scope established: comparison valid only over monolithic `run_recorded` stratum; ACO-only counters must be excluded. Full findings documented in `docs/findings/llvm-coverage/FINDINGS.md`.

## Built vs Tested vs Missing

- Built:
  - `docs/findings/llvm-coverage/tools/audit_denominator.py` (CLI & audit generator)
  - `docs/findings/llvm-coverage/tools/test_audit_denominator.py` (unit test suite)
  - `docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch` (reviewable fix)
  - `docs/findings/llvm-coverage/INCREMENTS.md` (P3-001 through P3-005 records)
  - `docs/findings/llvm-coverage/FINDINGS.md` (complete final report)
- Tested: All 4 diagnostic tests pass; baseline 11/11 tests pass; patch checked with `git apply --check`.
- GPU-tested: None required; CPU reproductions proved replayer filter boundaries and source driver gating.
- Missing: None for P3. Ready for coordinator review.

## Single Next Command

```bash
rtk proxy ./build/venv/bin/python docs/findings/llvm-coverage/tools/audit_denominator.py
```
Expected result: emits complete markdown denominator audit and missingness partition report.
