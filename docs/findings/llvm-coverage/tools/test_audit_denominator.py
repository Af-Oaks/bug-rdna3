"""Unit tests for P3 denominator accounting and missingness diagnosis."""

import sys
from pathlib import Path
import pytest

tools_dir = Path(__file__).resolve().parent
if str(tools_dir) not in sys.path:
    sys.path.insert(0, str(tools_dir))

from audit_denominator import run_audit, sha256_file, FROZEN_HASHES


def test_frozen_artifact_hashes():
    repo_root = Path(__file__).resolve().parents[4]
    for name, (rel_path, expected_hash) in FROZEN_HASHES.items():
        full_path = repo_root / rel_path
        assert full_path.is_file(), f"Missing expected artifact {rel_path}"
        actual = sha256_file(full_path)
        assert actual == expected_hash, f"Hash mismatch on {name} ({rel_path})"


def test_denominator_accounting_exact_counts():
    repo_root = Path(__file__).resolve().parents[4]
    acc = run_audit(repo_root)

    # Stock counts
    assert acc["stock"]["raw_rows"] == 410
    assert acc["stock"]["stats_rows"] == 410
    assert acc["stock"]["obs_rows"] == 5330
    assert acc["stock"]["unique_pipelines"] == 207
    assert acc["stock"]["graphics_pipelines"] == 203
    assert acc["stock"]["compute_pipelines"] == 4
    assert acc["stock"]["duplicates"] == 0

    # LLVM counts
    assert acc["stock_llvm"]["raw_rows"] == 110
    assert acc["stock_llvm"]["stats_rows"] == 110
    assert acc["stock_llvm"]["obs_rows"] == 1430
    assert acc["stock_llvm"]["unique_pipelines"] == 57
    assert acc["stock_llvm"]["graphics_pipelines"] == 53
    assert acc["stock_llvm"]["compute_pipelines"] == 4
    assert acc["stock_llvm"]["duplicates"] == 0

    # Missing counts
    assert acc["missing"]["total_pipelines"] == 150
    assert acc["missing"]["total_stages"] == 300
    assert acc["missing"]["graphics_pipelines"] == 150
    assert acc["missing"]["compute_pipelines"] == 0


def test_missing_partition_and_provenance():
    repo_root = Path(__file__).resolve().parents[4]
    acc = run_audit(repo_root)

    # Missing strata
    assert acc["missing"]["skipped_by_feature_filter"] == 118
    assert acc["missing"]["rejected_by_resolver_invalid"] == 32
    assert acc["missing"]["skipped_by_feature_filter"] + acc["missing"]["rejected_by_resolver_invalid"] == 150

    # Provenance stratification
    assert acc["stock"]["run_recorded_pipes"] == 57
    assert acc["stock_llvm"]["run_recorded_pipes"] == 57
    assert acc["missing"]["run_recorded_missing"] == 0

    assert acc["stock"]["steam_precache_pipes"] == 150
    assert acc["stock_llvm"]["steam_precache_pipes"] == 0
    assert acc["missing"]["steam_precache_missing"] == 150


def test_parser_coercion_defect_detected():
    repo_root = Path(__file__).resolve().parents[4]
    acc = run_audit(repo_root)

    assert acc["parser_defect"]["detected"] is True
    assert acc["parser_defect"]["affected_hash_raw"] == "83430875235e9742"
    assert acc["parser_defect"]["coerced_value_in_stats"] == "inf"
