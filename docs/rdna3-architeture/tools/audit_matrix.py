#!/usr/bin/env python3
"""CLI utility to query, validate, and summarize the RDNA3 architecture behavior audit.

Usage:
  python3 docs/rdna3-architeture/tools/audit_matrix.py --summary
  python3 docs/rdna3-architeture/tools/audit_matrix.py --query <keyword>
  python3 docs/rdna3-architeture/tools/audit_matrix.py --validate
  python3 docs/rdna3-architeture/tools/audit_matrix.py --export-markdown
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path


DEFAULT_CSV = Path("docs/rdna3-architeture/rdna3_behavior_audit.csv")

EXPECTED_COLUMNS = [
    "what_is_being_observed",
    "amd_declaration",
    "valve_declaration",
    "our_findings",
    "probable_explanation",
    "what_can_be_fixed",
]


def load_audit(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.is_file():
        raise FileNotFoundError(f"Audit CSV not found at {csv_path}")
    with csv_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader)


def validate_audit(rows: list[dict[str, str]]) -> bool:
    print(f"Validating {len(rows)} audit entries...")
    valid = True
    observed_keys = set()

    for idx, row in enumerate(rows, start=1):
        for col in EXPECTED_COLUMNS:
            if col not in row or not row[col].strip():
                print(f"ERROR: Row {idx} missing or empty column '{col}'", file=sys.stderr)
                valid = False

        key = row.get("what_is_being_observed", "")
        if key in observed_keys:
            print(f"WARNING: Duplicate observed key '{key}' at row {idx}", file=sys.stderr)
            valid = False
        observed_keys.add(key)

        # Syntax check on key identifier
        if not re.match(r"^[A-Z0-9_]+$", key):
            print(f"WARNING: Row {idx} key '{key}' does not match UPPER_SNAKE_CASE", file=sys.stderr)

    if valid:
        print(f"Validation PASSED: {len(rows)} items checked, 0 errors.")
    else:
        print("Validation FAILED with errors.", file=sys.stderr)
    return valid


def summarize_audit(rows: list[dict[str, str]]) -> None:
    categories = {
        "VOPD & Dual-Issue": 0,
        "Delay Hints (S_DELAY_ALU)": 0,
        "Hardware Hazards & Waitcnts": 0,
        "Cache & Memory Hierarchy": 0,
        "Register File & Wavefronts": 0,
        "Matrix Math & WMMA": 0,
        "Driver, Pipeline & Tooling": 0,
        "Other Architecture Logic": 0,
    }

    for row in rows:
        key = row["what_is_being_observed"]
        if "VOPD" in key:
            categories["VOPD & Dual-Issue"] += 1
        elif "DELAY_HINT" in key or "S_DELAY_ALU" in key:
            categories["Delay Hints (S_DELAY_ALU)"] += 1
        elif "HAZARD" in key or "DEPCTR" in key or "DPP" in key:
            categories["Hardware Hazards & Waitcnts"] += 1
        elif "CACHE" in key or "CLAUSE" in key or "LDS" in key or "SMEM" in key:
            categories["Cache & Memory Hierarchy"] += 1
        elif "WAVE" in key or "RA_" in key:
            categories["Register File & Wavefronts"] += 1
        elif "WMMA" in key:
            categories["Matrix Math & WMMA"] += 1
        elif "FOSSILIZE" in key or "EXPORT" in key or "SUBVECTOR" in key:
            categories["Driver, Pipeline & Tooling"] += 1
        else:
            categories["Other Architecture Logic"] += 1

    print("==================================================================")
    print(f"  RDNA3 Architecture Behavior Audit Summary (Total: {len(rows)} entries)")
    print("==================================================================")
    for cat, count in categories.items():
        bar = "█" * count
        print(f"  {cat:<32} : {count:>2}  {bar}")
    print("==================================================================")


def query_audit(rows: list[dict[str, str]], keyword: str) -> None:
    kw_lower = keyword.lower()
    matches = []
    for row in rows:
        found = False
        for col, val in row.items():
            if kw_lower in val.lower():
                found = True
                break
        if found:
            matches.append(row)

    print(f"Found {len(matches)} matches for query '{keyword}':\n")
    for idx, m in enumerate(matches, start=1):
        print(f"[{idx}] {m['what_is_being_observed']}")
        print(f"    AMD:      {m['amd_declaration'][:120]}...")
        print(f"    Valve:    {m['valve_declaration'][:120]}...")
        print(f"    Findings: {m['our_findings'][:120]}...")
        print(f"    Fix:      {m['what_can_be_fixed'][:120]}...")
        print()


def export_markdown(rows: list[dict[str, str]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        f.write("# RDNA3 Architectural Declarations vs Reality Audit Matrix\n\n")
        f.write("Systematic comparison between AMD architectural specifications, Valve Mesa ACO backend implementations, and empirical benchmark findings.\n\n")
        f.write("| Observed Target | AMD Declaration | Valve ACO Implementation | Our Findings | Probable Explanation | Actionable Fix / Intervention |\n")
        f.write("|---|---|---|---|---|---|\n")
        for r in rows:
            obs = f"**`{r['what_is_being_observed']}`**"
            amd = r["amd_declaration"].replace("|", "\\|").replace("\n", " ")
            valve = r["valve_declaration"].replace("|", "\\|").replace("\n", " ")
            ours = r["our_findings"].replace("|", "\\|").replace("\n", " ")
            expl = r["probable_explanation"].replace("|", "\\|").replace("\n", " ")
            fix = r["what_can_be_fixed"].replace("|", "\\|").replace("\n", " ")
            f.write(f"| {obs} | {amd} | {valve} | {ours} | {expl} | {fix} |\n")
    print(f"Exported markdown table with {len(rows)} entries to {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="RDNA3 Architecture Behavior Audit Tool")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="Path to audit CSV")
    parser.add_argument("--summary", action="store_true", help="Print breakdown summary")
    parser.add_argument("--validate", action="store_true", help="Validate CSV schema and integrity")
    parser.add_argument("--query", type=str, help="Search for keyword across all columns")
    parser.add_argument("--export-markdown", type=Path, help="Export as GitHub-flavored Markdown table")

    args = parser.parse_args()
    try:
        rows = load_audit(args.csv)
    except Exception as e:
        print(f"Error loading CSV: {e}", file=sys.stderr)
        return 1

    if args.validate:
        ok = validate_audit(rows)
        return 0 if ok else 1

    if args.query:
        query_audit(rows, args.query)
        return 0

    if args.export_markdown:
        export_markdown(rows, args.export_markdown)
        return 0

    # Default action: summary
    summarize_audit(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
