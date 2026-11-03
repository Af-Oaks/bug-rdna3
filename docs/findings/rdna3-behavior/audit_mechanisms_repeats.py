"""Recompute historical mechanisms comparison digests with repeat expansion."""

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(base, output, manifest=None):
    reports = []
    expected_hashes = {}
    if manifest:
        previous = json.loads(Path(manifest).read_text())
        paths = [Path(item["summary"]) for item in previous["reports"]]
        expected_hashes = {item["summary"]: item["summary_sha256"] for item in previous["reports"]}
    else:
        paths = sorted(Path(base).glob("*/summary.json"))
    for path in paths:
        if expected_hashes and sha(path) != expected_hashes[str(path)]:
            raise ValueError(f"summary changed since manifest: {path}")
        summary = json.loads(path.read_text())
        if summary.get("kind") != "mechanisms_backend_comparison":
            raise ValueError(f"unexpected summary type: {path}")
        groups = defaultdict(set)
        affected = []
        for row in summary["results"]:
            record = json.loads((Path(row["runs"]["compile"]) / "record.json").read_text())
            asm_path = Path(next(r["file"] for r in record["raw"]["representations"] if r["name"] == "Assembly"))
            if sha(asm_path) != row["assembly_sha256"]:
                raise ValueError(f"assembly hash mismatch: {asm_path}")
            assembly = asm_path.read_text(errors="replace")
            revised = explore.code_digest(assembly)
            groups[(row["code_sha256"], row["identity"]["subgroup_size"])].add(revised)
            if revised != row["code_sha256"]:
                affected.append({"slot": row["slot"], "value": row["value"], "old": row["code_sha256"],
                                 "revised": revised, "assembly_sha256": sha(asm_path)})
        collisions = [{"old": old, "subgroup_size": wave, "revised_count": len(values)}
                      for (old, wave), values in groups.items() if len(values) > 1]
        reports.append({"summary": str(path), "summary_sha256": sha(path), "rows": len(summary["results"]),
                        "changed_rows": affected, "within_summary_collisions": collisions})
    Path(output).write_text(json.dumps({"reports": reports}, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
