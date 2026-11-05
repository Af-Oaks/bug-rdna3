#!/usr/bin/env python3
"""Control-flow-aware MB-047 loop audit over the retained branch/select sweeps (plan step 1.4).

Replaces the 2026-11-02 textual census (six LLVM branch cases unverified). For each retained compile
listing (hash checked), `microbench.mechanisms.cfg_audit.mb047_audit` finds the natural loop and
counts scalar FMA slots per basic block. Writes data/analysis/suite-backend-audit/mb047-cfg-<date>.json.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from microbench.mechanisms import cfg_audit  # noqa: E402

SWEEPS = {"mb047brancha01": "branch", "mb047select01": "select"}


def main() -> int:
    out = {"kind": "mb047_cfg_audit", "date": time.strftime("%Y-%m-%d"), "sweeps": {}}
    ok_all = n_all = 0
    for label, mode in SWEEPS.items():
        path = REPO / "data/microbench/mechanisms/backend_compare" / label / "summary.json"
        summary = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for r in summary["results"]:
            listing = Path(r["runs"]["compile"]) / "result.json.ir2.txt"
            if hashlib.sha256(listing.read_bytes()).hexdigest() != r["assembly_sha256"]:
                rows.append({"slot": r["slot"], "value": r["value"], "passed": False, "reason": "listing hash mismatch"})
                continue
            try:
                a = cfg_audit.mb047_audit(listing.read_text(encoding="utf-8", errors="replace"), mode)
            except ValueError as exc:
                a = {"passed": False, "reason": str(exc)}
            rows.append({"slot": r["slot"], "value": r["value"], "listing": str(listing),
                         "assembly_sha256": r["assembly_sha256"], **a})
        ok = sum(1 for x in rows if x["passed"])
        ok_all, n_all = ok_all + ok, n_all + len(rows)
        out["sweeps"][label] = {"ladder": summary["ladder"], "mode": mode, "passed": ok, "cases": len(rows),
                                "summary_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": rows}
        print(f"{label} ({summary['ladder']}, {mode}): {ok}/{len(rows)}")
    out["passed"], out["cases"] = ok_all, n_all
    dest = REPO / "data/analysis/suite-backend-audit" / f"mb047-cfg-{time.strftime('%Y%m%d')}.json"
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"total {ok_all}/{n_all} -> {dest}")
    return 0 if ok_all == n_all else 1


if __name__ == "__main__":
    sys.exit(main())
