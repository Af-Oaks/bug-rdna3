"""Recheck MB-027 recorded load widths and final outputs; no GPU execution."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from microbench.mechanisms import oracle

ROOT = Path(__file__).resolve().parents[3]
SUMMARY = ROOT / "data/microbench/mechanisms/backend_compare/suite-lane-stride/summary.json"
OP = re.compile(r"^\s*(buffer_load_b128|buffer_load_b64)\b")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    if data["ladder"] != "MB-027" or len(data["results"]) != 28:
        raise ValueError("unexpected ladder or case count")
    expected = {(p, v) for p in data["profiles"] for v in data["values"]}
    rows = data["results"]
    if len(expected) != 28 or {(r["slot"], r["value"]) for r in rows} != expected:
        raise ValueError("missing or duplicate profile/value case")
    evidence = []
    for row in rows:
        comp = json.loads((Path(row["runs"]["compile"]) / "record.json").read_text())
        val_dir = Path(row["runs"]["validate"])
        val = json.loads((val_dir / "record.json").read_text())
        asm = [x for x in comp["raw"]["representations"] if x["name"] == "Assembly" and x["is_text"]]
        if len(asm) != 1:
            raise ValueError("missing final assembly")
        asm_path = Path(asm[0]["file"])
        counts = {"buffer_load_b128": 0, "buffer_load_b64": 0}
        for line in asm_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if match := OP.match(line):
                counts[match.group(1)] += 1
        if counts != {"buffer_load_b128": 1, "buffer_load_b64": 4}:
            raise ValueError(f"unexpected emitted load counts: {row['slot']} {row['value']} {counts}")
        if (comp["identity"]["spv_sha256"] != row["identity"]["spv_sha256"]
                or val["identity"]["spv_sha256"] != row["identity"]["spv_sha256"]
                or comp["returncode"] != 0 or val["returncode"] != 0
                or val["raw"]["readbacks_checked"] != 2 or not val["raw"]["oracle_passed"]):
            raise ValueError("identity or runner output mismatch")
        output = val_dir / "result.json.output.bin"
        if oracle.mismatches(output.read_bytes(), val["count"], val["iterations"]):
            raise ValueError("Python oracle rejects output")
        evidence.append({"slot": row["slot"], "stride": row["value"], "assembly_sha256": sha(asm_path),
                         "output_sha256": sha(output), "counts": counts})
    print(json.dumps({"summary_sha256": sha(SUMMARY), "source_sha256": sha(Path(__file__)),
                      "cases": len(evidence), "evidence": evidence}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
