#!/usr/bin/env python3
"""Recompute qf01 A/A floors without overwriting the historical reports."""

import hashlib
import json
from pathlib import Path

from microbench.mechanisms import analyze, quiet


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def key(row: dict) -> tuple:
    return row["unit"], row["value"], row["slot"]


for label in ("qf01_b01", "qf01_b02"):
    root = quiet.root(label)
    old_path = root / "report" / "summary.json"
    old = json.loads(old_path.read_text())
    revised = quiet.report(label, out_name="report_aa_fix02")
    new_path = root / "report_aa_fix02" / "summary.json"
    previous = {key(row): row for row in old["rows"]}
    current = {key(row): row for row in revised["rows"]}
    if set(previous) != set(current):
        raise SystemExit(f"{label}: report rows differ; inspect retained artifacts")
    changed = [{"unit": k[0], "value": k[1], "slot": k[2], "old": previous[k]["reading"],
                "new": current[k]["reading"]} for k in sorted(current) if previous[k]["reading"] != current[k]["reading"]]
    references = {u["id"]: u["reference"] for u in json.loads((root / "plan.json").read_text())["units"]}
    aa = [{"unit": k[0], "value": k[1], "old": previous[k]["aa_within_run"],
           "new": current[k]["aa_within_run"]} for k in sorted(current)
          if current[k]["slot"] == references[k[0]]]
    inputs = {}
    for unit in references:
        unit_dir = root / unit
        for directory in sorted(p for p in unit_dir.iterdir() if p.is_dir()) if unit_dir.is_dir() else []:
            record = quiet.paths.data_dir() / "gpu_quiet" / "runs" / directory.name / "result.json"
            for path in [record, *sorted(directory.glob("step*.json"))]:
                inputs[str(path)] = digest(path) if path.is_file() else None
    result = {"label": label, "plan_sha256": digest(root / "plan.json"), "old_summary_sha256": digest(old_path),
              "new_summary_sha256": digest(new_path), "quiet_py_sha256": digest(Path(quiet.__file__)),
              "analyze_py_sha256": digest(Path(analyze.__file__)), "audit_py_sha256": digest(Path(__file__)),
              "inputs": inputs, "reading_changes": changed, "aa_by_value": aa}
    (root / "report_aa_fix02" / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"{label}: {len(current)} rows, {len(aa)} value-level A/A checks, {len(changed)} changed readings; "
          f"old={result['old_summary_sha256']} new={result['new_summary_sha256']}")
    for row in changed:
        print(f"  {row}")
