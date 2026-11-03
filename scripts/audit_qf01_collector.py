#!/usr/bin/env python3
"""Check stricter collection against the preserved b01/b02 corrected reports."""

import hashlib
import json
from pathlib import Path

from microbench.mechanisms import quiet


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


manifest = Path("data/verification/qf01_b01_b02_integrity01.json")
inputs = json.loads(manifest.read_text())["inputs"]
for name, expected in inputs.items():
    path = Path(name)
    if not path.is_file() or sha(path) != expected:
        raise SystemExit(f"input changed or missing: {path}")

for label in ("qf01_b01", "qf01_b02"):
    root = quiet.root(label)
    old_path = root / "report_aa_fix02" / "summary.json"
    old = json.loads(old_path.read_text())
    revised = quiet.report(label, out_name="report_integrity03")
    if json.loads(json.dumps(revised)) != old:
        raise SystemExit(f"{label}: report changed; inspect the retained output")
    out = root / "report_integrity03"
    source = Path(quiet.__file__).read_bytes()
    (out / "quiet_source.py").write_bytes(source)
    info = {"input_manifest_sha256": sha(manifest), "prior_summary_sha256": sha(old_path),
            "summary_sha256": sha(out / "summary.json"), "quiet_source_sha256": hashlib.sha256(source).hexdigest(),
            "audit_source_sha256": sha(Path(__file__)), "unchanged": True}
    (out / "audit.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"{label}: {len(revised['units'])} units and {len(revised['rows'])} rows unchanged; "
          f"summary_sha256={info['summary_sha256']}")
