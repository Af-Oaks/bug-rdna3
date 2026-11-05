#!/usr/bin/env python3
"""Final-ISA LDS address/dataflow audit over the retained MB-044/045/046 sweeps (plan step 1.4).

For every compile listing of the frozen sweeps, checks the listing's recorded SHA-256, then runs
`microbench.mechanisms.lds_audit.audit` (per-lane addresses and values of the LDS accesses in the
work loop; loaded values reaching the output). Writes
data/analysis/suite-backend-audit/lds-final-isa-<date>.json.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from microbench.mechanisms import explore, lds_audit  # noqa: E402

SWEEPS = {   # summary label -> (kind, stride source)
    "mb044barrier01": ("private", "fixed"),
    "mb044stride0": ("private", "value"),
    "mb044stride1": ("private", "value"),
    "mb045stride01": ("exchange", "value"),
    "mb046stride01": ("exchange", "value"),
}


def main() -> int:
    spec = explore.definition()
    out = {"kind": "lds_final_isa_audit", "date": time.strftime("%Y-%m-%d"), "sweeps": {}}
    total = passed = 0
    for label, (kind, stride_from) in SWEEPS.items():
        summary_path = REPO / "data/microbench/mechanisms/backend_compare" / label / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        lad = spec["ladders"][summary["ladder"]]
        rows = []
        for r in summary["results"]:
            listing = Path(r["runs"]["compile"]) / "result.json.ir2.txt"
            text = listing.read_text(encoding="utf-8", errors="replace")
            if hashlib.sha256(listing.read_bytes()).hexdigest() != r["assembly_sha256"]:
                rows.append({"slot": r["slot"], "value": r["value"], "passed": False, "problems": ["listing hash mismatch"]})
                continue
            stride = int(r["value"]) if stride_from == "value" else int(lad["fixed"]["STRIDE"])
            gate = explore.work_loop_gate_for_value(summary["ladder"], lad, int(r["value"]))
            a = lds_audit.audit(text, gate, stride, kind)
            rows.append({"slot": r["slot"], "value": r["value"], "stride": stride, "listing": str(listing),
                         "assembly_sha256": r["assembly_sha256"], **a})
        ok = sum(1 for x in rows if x["passed"])
        total += len(rows)
        passed += ok
        out["sweeps"][label] = {"ladder": summary["ladder"], "kind": kind, "passed": ok, "cases": len(rows),
                                "summary_sha256": hashlib.sha256(summary_path.read_bytes()).hexdigest(), "rows": rows}
        print(f"{label} ({summary['ladder']}, {kind}): {ok}/{len(rows)} pass")
        for x in rows:
            if not x["passed"]:
                print(f"   FAIL {x['slot']} v{x['value']}: {x['problems'][:2]}")
    out["passed"], out["cases"] = passed, total
    dest = REPO / "data/analysis/suite-backend-audit" / f"lds-final-isa-{time.strftime('%Y%m%d')}.json"
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"total {passed}/{total} -> {dest}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
