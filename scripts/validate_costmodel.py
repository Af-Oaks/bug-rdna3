#!/usr/bin/env python3
"""Tool validation for the static cost model (join tooling T2; docs/plans/JOIN_TOOLING_PLAN.md).

Reads recorded data only (no GPU). Each check writes `data/costmodel_validation/<UTC>_<check>.json`.

  coverage     share of instructions in the worst-title corpus samples (Elden Ring, SOTTR,
               Cyberpunk 2077 repeat-audit ISA dumps) that only a catch-all rule classifies
               (default latency, no explicit rule): <= 1% per title, top unknown mnemonics listed.
  ratios       out of sample: model vs measured serial/independent loops of MB-036u.low (long
               dispatch: steady state) and MB-037u.fp16_low (256 iterations: a per-dispatch fixed cost,
               one per wave size, fitted as the mean of the two arms' residuals): ratio within 10%.
  correlation  report (no gate): Spearman rank between the model's per-wave cost of each replayed
               pipeline's fragment/compute executable and its measured GPU time in a drawtime replay
               captured with --isa.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from analysis import costmodel, drawtime, isa_structure  # noqa: E402

OUT = REPO / "data" / "costmodel_validation"
DUMPS = {
    "eldenring": "data/sessions/eldenring/20261103-081021_eldenring_qf01-repeat-full/logs/isa_repeat_eldenring_repeat_full.stderr.log",
    "sottr": "data/sessions/sottr/20261104-102451_sottr_costmodel-coverage/logs/isa_repeat_sottr_costmodel.stderr.log",
    "cyberpunk2077": "data/sessions/cyberpunk2077/20261103-080902_cyberpunk2077_qf01-repeat-archive/logs/isa_repeat_cyberpunk_repeat_archive.stderr.log",
}


def save(check: str, result: dict) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = OUT / f"{stamp}_{check}.json"
    n = 1
    while path.exists():
        n += 1
        path = OUT / f"{stamp}_{check}_{n}.json"
    path.write_text(json.dumps({"check": check, **result}, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"{check}: {'PASS' if result.get('passed', True) else 'FAIL'} -> {path}")
    return path


def check_coverage(_args) -> bool:
    ops = costmodel.load_ops()
    titles = {}
    for game, rel in DUMPS.items():
        path = REPO / rel
        if not path.is_file():
            raise SystemExit(f"missing ISA dump for {game}: {path}")
        text = path.read_text(encoding="utf-8", errors="replace")
        total, unknown, shaders = 0, {}, 0
        for _stage, body in isa_structure.split_shaders(text):
            shaders += 1
            for _label, instrs in costmodel.parse(body, ops):
                for ins in instrs:
                    for g in (ins, *ins.pair):
                        total += 1
                        if g.op.get("catch_all"):
                            unknown[g.mnemonic] = unknown.get(g.mnemonic, 0) + 1
        share = sum(unknown.values()) / total if total else 1.0
        titles[game] = {"dump": rel, "shaders": shaders, "instructions": total, "unknown_share": share,
                        "top_unknown": sorted(unknown.items(), key=lambda kv: -kv[1])[:15]}
        print(f"  {game}: {shaders} shaders, {total} instructions, unknown {share:.2%}; top {titles[game]['top_unknown'][:5]}")
    passed = all(t["unknown_share"] <= 0.01 for t in titles.values())
    save("coverage", {"passed": passed, "titles": titles,
                      "criteria": "instructions classified only by a catch-all rule <= 1% per title"})
    return passed


def _unit_rows(label: str, unit: str) -> list[dict]:
    rows = []
    for run in (REPO / "data/microbench/mechanisms/quiet" / label / unit).iterdir():
        if run.is_dir():
            for st in run.glob("step*.json"):
                rows.extend(json.loads(st.read_text())["rows"])
    return rows


def check_ratios(_args) -> bool:
    spec = json.loads((REPO / "src/microbench/mechanisms/ladders.json").read_text())
    runs = REPO / "data/microbench/mechanisms/runs"
    ops = costmodel.load_ops()
    units = {"MB-036u.low": ("qf01_b16", "qqf01_b16"), "MB-037u.fp16_low": ("qf01_b17", "qqf01_b17")}
    results, passed = [], True
    for unit, (label, static_label) in units.items():
        mb, case = unit.split(".")
        c, step = spec["cases"][case], spec["ladders"][mb]["step"]
        passes = c["iterations"] / step
        rows = _unit_rows(label, unit)
        for slot in ("stock", "stock-wave32"):
            wave = 32 if "32" in slot else 64
            meas, model = {}, {}
            for v in (0, 1):
                m = [r for r in rows if r["slot"] == slot and r["value"] == v]
                ns = statistics.median(r["gpu_ns_per_dispatch"] for r in m)
                mhz = statistics.median(x for x in ((r.get("busy_mhz") or r.get("steady_mhz")) for r in m) if x)
                meas[v] = ns * mhz / 1000.0                                    # cycles per dispatch
                body = (runs / f"{static_label}_{unit}_static_v{v}_{slot}" / "result.json.ir2.txt").read_text().splitlines()
                model[v] = costmodel.analyse(body, wave=wave, ops=ops)["loops"][0]["cycles_per_iteration"] * passes
            if unit.startswith("MB-037u"):
                # Short dispatch: one fixed per-dispatch cost per wave size, the mean of both arms' residuals.
                fixed = statistics.fmean(meas[v] - model[v] for v in (0, 1))
                pred = {v: model[v] + fixed for v in (0, 1)}
            else:
                fixed, pred = 0.0, model
            ratio_m, ratio_p = meas[1] / meas[0], pred[1] / pred[0]
            err = ratio_p / ratio_m - 1
            passed &= abs(err) <= 0.10
            results.append({"unit": unit, "slot": slot, "measured_cycles": meas, "model_cycles": model,
                            "fixed_cycles_per_dispatch": fixed, "measured_ratio": ratio_m, "predicted_ratio": ratio_p,
                            "ratio_error": err})
            print(f"  {unit:18} {slot:13} measured {ratio_m:.3f} predicted {ratio_p:.3f} ({err:+.1%}); fixed {fixed:,.0f} cycles")
    save("ratios", {"passed": passed, "results": results,
                    "criteria": "serial/independent time ratio within 10%; MB-037u (256 iterations) with one shared per-dispatch fixed cost"})
    return passed


def _spearman(xs: list[float], ys: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for rank, i in enumerate(order):
            r[i] = rank
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else 0.0


def check_correlation(args) -> bool:
    out = Path(args.replay) / "drawtime"
    data = drawtime.load(out)
    rows = drawtime.attribute(data["events"], float(data["meta"]["timestamp_period_ns"]))
    table = drawtime.per_pipeline(rows, data["pipelines"])
    ops = costmodel.load_ops()
    points = []
    for a in table:
        files = sorted((out / "isa").glob(f"{a['pipeline']}_*.txt"))
        if not files:
            continue
        # The executable that runs per pixel / per invocation: the last one (fragment for graphics).
        text = files[-1].read_text(errors="replace").splitlines()
        wave = 32 if "subgroup 32" in text[0] else 64
        rep = costmodel.analyse(text[1:], wave=wave, ops=ops)
        cost = sum(b["cycles"] for b in rep["blocks"]) + sum(lp["cycles_per_iteration"] for lp in rep["loops"])
        points.append({"pipeline": a["pipeline"], "driver_hash": a["driver_hash"], "events": a["events"],
                       "measured_ns": a["incr_ns"], "model_cycles": cost, "unknown_share": rep["unknown_share"]})
    rho = _spearman([p["model_cycles"] for p in points], [p["measured_ns"] / p["events"] for p in points]) if len(points) > 2 else None
    save("correlation", {"replay": str(args.replay), "pipelines": len(points), "spearman_per_action": rho, "points": points,
                         "note": "report, not a gate: static per-wave cost ignores invocation counts and occupancy"})
    print(f"  {len(points)} pipelines with ISA; Spearman(model per-wave cost, measured time per action) = {rho}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="check", required=True)
    sub.add_parser("coverage").set_defaults(func=check_coverage)
    sub.add_parser("ratios").set_defaults(func=check_ratios)
    p = sub.add_parser("correlation")
    p.add_argument("--replay", required=True, help="replay directory of a `tcc capture drawtime --isa` run")
    p.set_defaults(func=check_correlation)
    args = ap.parse_args()
    return 0 if args.func(args) else 1


if __name__ == "__main__":
    sys.exit(main())
