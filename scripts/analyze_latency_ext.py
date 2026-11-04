#!/usr/bin/env python3
"""MB-061 latency table extension: per-instruction dependent latency (read-only).

Same fit as scripts/analyze_latency_table.py (MB-060): for each unit, run and slot, time
per loop pass (GPU ns per dispatch / iterations) is fitted against the frozen work-loop
gate's chain-instruction count per DEPTH; slope x the run's held clock (median late-window
`busy_mhz`, else `steady_mhz`) is cycles per gated instruction, times the ladder's
`chain_per_step` it is cycles per dependent step. 10 runs -> median and 2,000-resample
whole-run bootstrap interval (seed 42). Ladders with three or more DEPTHs >= 32 also get a
tail slope (fit over DEPTH >= 32 only), printed when it differs from the full fit by more than
0.1 cycle: small-DEPTH points carry loop overhead that long chains hide (MB-061 DPP, chases).

Derived instruction latency: a ladder's frozen `latency_helpers` map names the measured
rows on the step's critical path and how many of each ({"MB-060-fadd": 1} = one v_add_f32);
latency = (step - sum(count x helper latency)) / `target_per_step`. Helper rows are cycles
per instruction: MB-060 rows from its table JSON (--mb060), or pure MB-061 rows (no
helpers of their own) measured in the same labels. The helper uncertainty adds to the
row's; derived rows are marked. Rows with `cross_check` list the other constructions of the
same instruction and the script prints their spread.
"""

import argparse
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUIET = ROOT / "data/microbench/mechanisms/quiet"
LADDERS = ROOT / "src/microbench/mechanisms/ladders.json"
MB060 = ROOT / "data/microbench/mechanisms/quiet/audits/latency_table_20261103.json"
SLOTS = ("w32", "w64")


def wave(slot: str) -> str:
    """`stock-wave32`/`stock@32` -> w32; `stock`/`stock@64` -> w64."""
    return "w32" if slot.endswith("@32") or "wave32" in slot else "w64"


def fit(xs, ys):
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys))
    return slope, resid


def boot(values, n=2000, seed=42):
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(n))
    return statistics.median(values), meds[int(0.025 * n)], meds[int(0.975 * n) - 1]


def unit_rows(unit_dir: Path) -> list[dict]:
    rows = []
    for run in sorted(p for p in unit_dir.iterdir() if p.is_dir()):
        for step in sorted(run.glob("step*.json")):
            rows.extend({**r, "run": run.name} for r in json.loads(step.read_text())["rows"])
    return rows


def measure(unit_dir: Path, lad: dict, case: dict) -> dict:
    counts = {int(k): v for k, v in lad["work_loop_gate"]["operations"]["chain"]["count_by_value"].items()}
    per_step = lad.get("chain_per_step", 1)
    rows = unit_rows(unit_dir)
    out = {}
    for slot in lad["profiles"]:
        cyc, tail, resid_pct, mhz_used = [], [], [], []
        tail_values = [v for v in lad["values"] if v >= 32]
        for run in sorted({r["run"] for r in rows}):
            mine = [r for r in rows if r["run"] == run and r["slot"] == slot]
            xs = [counts[v] for v in lad["values"]]
            ys = [statistics.median(r["gpu_ns_per_dispatch"] / case["iterations"] for r in mine if r["value"] == v)
                  for v in lad["values"]]
            mhz = statistics.median(c for c in (r.get("busy_mhz") or r.get("steady_mhz") for r in mine) if c)
            slope, resid = fit(xs, ys)
            cyc.append(slope * mhz / 1000.0 * per_step)
            if len(tail_values) >= 3:     # long-chain slope: small-DEPTH loop overhead excluded
                ti = [i for i, v in enumerate(lad["values"]) if v >= 32]
                tail.append(fit([xs[i] for i in ti], [ys[i] for i in ti])[0] * mhz / 1000.0 * per_step)
            resid_pct.append(100 * resid / statistics.fmean(ys))
            mhz_used.append(mhz)
        med, lo, hi = boot(cyc)
        out[wave(slot)] = {"slot": slot, "step_cycles": med, "ci": [lo, hi], "fit_max_resid_pct": max(resid_pct),
                           "tail_step_cycles": boot(tail)[0] if tail else None,
                           "tail_ci": list(boot(tail)[1:]) if tail else None,
                     "clock_mhz": statistics.median(mhz_used), "runs": len(cyc)}
    return out


def mb060_instr(path: Path) -> dict:
    """MB-060 rows as cycles per gated instruction (one v_add_f32, one v_add3_u32, ...)."""
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())["families"]
    return {f"MB-060-{fam}": {wave(s): {"cycles": r[s]["cycles_per_chain_instr"], "ci": r[s]["ci"]}
                              for s in ("stock-wave32", "stock")}
            for fam, r in data.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--labels", required=True, help="comma-separated quiet labels holding MB-061 units")
    parser.add_argument("--mb060", type=Path, default=MB060, help="MB-060 table JSON (helper rows)")
    parser.add_argument("--out", type=Path, help="write the table JSON here")
    args = parser.parse_args()
    spec = json.loads(LADDERS.read_text())
    ladders, cases = spec["ladders"], spec["cases"]
    labels = [x for x in args.labels.split(",") if x]
    helpers = mb060_instr(args.mb060)   # helper rows: cycles per instruction
    measured = {}
    for mb, lad in ladders.items():
        if not mb.startswith("MB-061-") or "work_loop_gate" not in lad:
            continue
        for label in labels:
            d = QUIET / label / f"{mb}.{lad['cases'][0]}"
            if d.is_dir():
                measured[mb] = measure(d, lad, cases[lad["cases"][0]])
                measured[mb]["label"] = label
                break
    # A pure MB-061 row (no helpers) is a helper row too: its step over its target count.
    for mb, m in measured.items():
        if not ladders[mb].get("latency_helpers"):
            k = ladders[mb].get("target_per_step", 1)
            helpers[mb] = {s: {"cycles": m[s]["step_cycles"] / k, "ci": [m[s]["ci"][0] / k, m[s]["ci"][1] / k]}
                           for s in SLOTS if s in m}

    def derived(mb: str, slot: str):
        lad = ladders[mb]
        step = measured[mb][slot]["step_cycles"]
        lo, hi = measured[mb][slot]["ci"]
        used = lad.get("latency_helpers", {})
        missing = [h for h in used if h not in helpers]
        if missing:
            return None, None, missing
        sub = sum(n * helpers[h][slot]["cycles"] for h, n in used.items())
        sub_lo = sum(n * helpers[h][slot]["ci"][0] for h, n in used.items())
        sub_hi = sum(n * helpers[h][slot]["ci"][1] for h, n in used.items())
        k = lad.get("target_per_step", 1)
        return (step - sub) / k, [(lo - sub_hi) / k, (hi - sub_lo) / k], []

    table = {}
    print(f"{'unit':20} {'target':40} {'step w32':>9} {'step w64':>9} {'instr w32 [CI]':>24} {'instr w64 [CI]':>24} fit%")
    for mb in measured:
        lad = ladders[mb]
        entry = {"target": lad.get("latency_target", mb), "label": measured[mb]["label"],
                 "helpers": lad.get("latency_helpers", {}), "target_per_step": lad.get("target_per_step", 1)}
        cells = []
        for slot in SLOTS:
            if slot not in measured[mb]:      # single-slot ladder (MB-061-bperm / bperm64)
                cells.append("-")
                continue
            value, ci, missing = derived(mb, slot)
            entry[slot] = {**measured[mb][slot], "instr_cycles": value, "instr_ci": ci, "missing_helpers": missing}
            cells.append("missing " + ",".join(missing) if missing else f"{value:6.2f} [{ci[0]:.2f}, {ci[1]:.2f}]")
        table[mb] = entry
        fitp = max(measured[mb][s]["fit_max_resid_pct"] for s in SLOTS if s in measured[mb])
        steps = [f"{measured[mb][s]['step_cycles']:9.2f}" if s in measured[mb] else f"{'-':>9}" for s in SLOTS]
        print(f"{mb[7:]:20} {entry['target'][:40]:40} {steps[0]} {steps[1]} {cells[0]:>24} {cells[1]:>24} {fitp:.2f}")
    tails = [(mb, s, measured[mb][s]) for mb in measured for s in SLOTS
             if s in measured[mb] and measured[mb][s].get("tail_step_cycles") is not None
             and abs(measured[mb][s]["tail_step_cycles"] - measured[mb][s]["step_cycles"]) > 0.1]
    if tails:
        print("\nlong-chain (DEPTH >= 32) step slope where it differs from the full fit, cycles per step:")
        for mb, s, m in tails:
            print(f"  {mb[7:]:20} {s}: full {m['step_cycles']:7.2f}  tail {m['tail_step_cycles']:7.2f} "
                  f"[{m['tail_ci'][0]:.2f}, {m['tail_ci'][1]:.2f}]")
    checks = {}
    for mb, lad in ladders.items():
        group = lad.get("cross_check")
        if mb in table and group:
            members = [m for m in [mb, *group] if m in table]
            for slot in SLOTS:
                vals = {m: table[m][slot]["instr_cycles"] for m in members
                        if slot in table[m] and table[m][slot]["instr_cycles"] is not None}
                if len(vals) > 1:
                    checks.setdefault(lad.get("latency_target", mb), {})[slot] = vals
    if checks:
        print("\ncross-checks (same instruction, different constructions), cycles:")
        for target, by_slot in checks.items():
            for slot, vals in by_slot.items():
                spread = max(vals.values()) - min(vals.values())
                print(f"  {target[:40]:40} {slot:13} spread {spread:5.2f}  " +
                      "  ".join(f"{m[7:]}={v:.2f}" for m, v in vals.items()))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"source": "scripts/analyze_latency_ext.py", "labels": labels,
                                        "mb060": str(args.mb060), "rows": table, "cross_checks": checks},
                                       indent=1) + "\n")


if __name__ == "__main__":
    main()
