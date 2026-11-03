"""Describe five frozen live final executables; archive bundles are a separate unit."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from delay_decoder import analyze_assembly


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new output directory")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    review = json.loads((root / "docs/findings/review-2026-09-08/evidence.json").read_text())
    selected = [r for r in review["P2"]["records"] if r["cohort"].startswith("live_")]
    if len(selected) != 5:
        parser.error("The frozen live sample must contain exactly five files")
    rows = []
    for record in selected:
        path = root / record["identity"]
        data = path.read_bytes()
        parts = path.name.split(".")
        # The first hash identifies SPIR-V; the third is the pipeline identity.
        result = analyze_assembly(data.decode(), pipeline_hash=parts[2], stage=parts[3],
                                  file_path=str(path.relative_to(root)))
        row = result.to_dict()
        row.update(cohort=record["cohort"], input_sha256=hashlib.sha256(data).hexdigest(),
                   spirv_hash=parts[0], entry_point=parts[1], unit="final executable")
        rows.append(row)
    # Never replace the historical CSV or a previous analysis, even on a partial rerun.
    args.out.mkdir(parents=True, exist_ok=False)
    output = args.out / "live_metrics.json"
    output.write_text(json.dumps(rows, indent=2) + "\n")
    print(f"Wrote {len(rows)} final-executable records to {output}")


if __name__ == "__main__":
    main()
