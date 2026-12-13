#!/usr/bin/env python3
"""Latency table re-read in counted cycles (plan step 1.6; read-only).

For every MB-060/MB-061 `*_twin` unit measured in the given quiet batteries,
`clock_twin.counted_fit` fits the dependent chain in counted shader cycles (the twin's
SHADER_CYCLES stamps, empty-twin overhead removed) and, from the same unit's plain arm, in
time x held clock. Each is multiplied by the ladder's `chain_per_step` (cycles per dependent
step, the quantity the published table fits), and compared with the published step cycles
(`latency_table_20261103.json` for MB-060, `latency_table_ext_20261103.json` for MB-061, both
time x clock from the qf01_lat batteries). Writes a JSON next to the published tables and
prints one row per ladder and wave size.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from microbench.mechanisms import clock_twin, quiet  # noqa: E402

AUDITS = ROOT / "data/microbench/mechanisms/quiet/audits"


def wave(slot: str) -> str:
    return "w32" if slot.endswith("@32") or "wave32" in slot else "w64"


def published() -> dict[tuple[str, str], float]:
    out = {}
    t = json.loads((AUDITS / "latency_table_20261103.json").read_text())
    for fam, rows in t["families"].items():
        for slot in ("stock", "stock-wave32"):
            if slot in rows:
                out[(f"MB-060-{fam}", wave(slot))] = rows[slot]["per_step_cycles"]
    e = json.loads((AUDITS / "latency_table_ext_20261103.json").read_text())
    for lad, row in e["rows"].items():
        for w in ("w32", "w64"):
            if isinstance(row.get(w), dict) and row[w].get("step_cycles") is not None:
                out[(lad, w)] = row[w]["step_cycles"]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--labels", required=True, help="comma-separated quiet battery labels")
    ap.add_argument("--out", type=Path, default=AUDITS / "latency_table_counted.json")
    args = ap.parse_args()
    if args.out.exists():
        ap.error(f"refusing to overwrite {args.out}; provide a fresh --out path")
    pub = published()
    rows = []
    for label in [x for x in args.labels.split(",") if x]:
        plan = json.loads((quiet.root(label) / "plan.json").read_text())
        for unit in plan["units"]:
            uid = unit["id"]
            if not (unit.get("twin") and unit.get("status") == "ok" and uid.startswith(("MB-060", "MB-061"))):
                continue
            fit = clock_twin.counted_fit(label, uid)
            for slot, r in fit["slots"].items():
                k = r["chain_per_step"]
                c = [x * k for x in r["counted_cycles_per_chain_instr"]]
                t = [x * k for x in r["time_x_clock_cycles_per_chain_instr"]]
                p = pub.get((fit["ladder"], wave(slot)))
                rows.append({"ladder": fit["ladder"], "unit": uid, "label": label, "wave": wave(slot),
                             "qualified": r["qualified"], "qualification": r["qualification"],
                             "counted_step_cycles": c, "time_x_clock_step_cycles": t,
                             "published_step_cycles": p, "counted_minus_published": None if p is None else c[0] - p,
                             "counted_over_time": r["counted_over_time"], "fit_max_resid_pct": r["fit_max_resid_pct"],
                             "runs": r["runs"]})
    rows.sort(key=lambda r: (r["ladder"], r["wave"]))
    print("Exploratory counted fits: per-session REALTIME calibration and per-cell twin qualification are not established.")
    print(f"{'ladder':24} {'wave':4} {'counted [95% CI]':26} {'time×clk':9} {'published':9} {'Δ pub':7} fit%")
    for r in rows:
        c = r["counted_step_cycles"]
        pub_s = f"{r['published_step_cycles']:9.2f}" if r["published_step_cycles"] is not None else "        -"
        d = f"{r['counted_minus_published']:+7.2f}" if r["counted_minus_published"] is not None else "      -"
        print(f"{r['ladder']:24} {r['wave']:4} {c[0]:7.2f} [{c[1]:.2f}, {c[2]:.2f}]{'':4} "
              f"{r['time_x_clock_step_cycles'][0]:9.2f} {pub_s} {d} {r['fit_max_resid_pct']:.2f}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"source": "scripts/analyze_counted_latency.py", "labels": args.labels,
                                    "rows": rows}, indent=1) + "\n")
    print(f"{len(rows)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
