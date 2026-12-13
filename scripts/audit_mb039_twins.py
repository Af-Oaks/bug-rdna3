#!/usr/bin/env python3
"""Re-audit retained MB-039 clock brackets against their recorded code identity."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from core import provenance  # noqa: E402
from microbench.mechanisms import cfg_audit, clock_twin, explore, run  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("refusing to overwrite an existing audit")
    label = "mb039twin01"
    plan_path = ROOT / "data/microbench/mechanisms/quiet" / label / "plan.json"
    runs = ROOT / "data/microbench/mechanisms/runs"
    plan = json.loads(plan_path.read_text())
    ladder_hash = provenance.sha256_file(Path(explore.__file__).with_name("ladders.json"))
    if plan["identity"]["ladders_sha256"] != ladder_hash:
        raise SystemExit("recorded ladder definition differs from current definition")
    cells = []
    for unit in plan["units"]:
        lad = explore.definition()["ladders"][unit["ladder"]]
        for slot in unit["slots"]:
            paths = [runs / f"q{label}_{unit['id']}_static_v{v}_{slot.replace('@', '-w')}"
                     / "result.json.ir2.txt" for v in (0, 6)]
            row = {"unit": unit["id"], "slot": slot, "files": [str(p) for p in paths]}
            if any(not p.is_file() for p in paths):
                cells.append({**row, "status": "missing_static_isa"})
                continue
            assembly = [p.read_text(encoding="utf-8") for p in paths]
            if any(explore.code_digest(text) != unit["code_sha256"].get(f"{v}|{slot}")
                   for text, v in zip(assembly, (0, 6), strict=True)):
                cells.append({**row, "status": "code_identity_mismatch"})
                continue
            try:
                audit = clock_twin.bracket_audit(assembly[0], assembly[1], lad["work_loop_gate"],
                                                 int(lad["fixed"]["SERIAL"]))
                status = "pass" if audit["passed"] else "fail"
                reason = audit.get("reason")
            except (run.MechanismsError, ValueError, KeyError) as exc:
                status, reason = "audit_error", str(exc)
            cells.append({**row, "status": status, "reason": reason,
                          "isa_sha256": [provenance.sha256_file(p) for p in paths]})
    summary = {s: sum(c["status"] == s for c in cells) for s in sorted({c["status"] for c in cells})}
    result = {"kind": "mb039_twin_cfg_reaudit", "plan_sha256": provenance.sha256_file(plan_path),
              "definition_sha256": ladder_hash, "audit_script_sha256": provenance.sha256_file(Path(__file__)),
              "twin_code_sha256": provenance.sha256_file(Path(clock_twin.__file__)),
              "cfg_code_sha256": provenance.sha256_file(Path(cfg_audit.__file__)),
              "scope": "static bracket only; no clock calibration or timing qualification",
              "summary": summary, "cells": cells}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print("cells", len(cells), summary, "->", args.out)


if __name__ == "__main__":
    main()
