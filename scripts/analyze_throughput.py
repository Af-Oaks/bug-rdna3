#!/usr/bin/env python3
"""MB-062 throughput, MB-063 latency hiding and MB-064 operand/interleave latency from quiet-run
units (join tooling T2/T3; read-only).

Inputs are quiet-battery unit directories (`data/microbench/mechanisms/quiet/<label>/<unit>/`),
read as scripts/analyze_latency_ext.py reads them: per run and slot, the median GPU ns per
dispatch of each ladder value and the run's held clock (median late-window `busy_mhz`, else
`steady_mhz`). 10 runs -> median and a 2,000-resample whole-run bootstrap interval (seed 42).

MB-062 (variable CHAINS, chain instructions per pass G = CHAINS x DEPTH; the frozen gate checks the
compiled count, which for fadd also includes the two per-pass accumulator adds):
  case `lat`  (one 64-invocation workgroup): workgroup cycles per instruction
              = ns per pass x MHz / 1000 / G. CHAINS 1 is the dependent latency plus the per-pass
              loop overhead; `issue_cycles` is the marginal cost per instruction between the two
              largest chain counts (one wave64, or two wave32 waves that may run on two SIMDs).
  case `full` (count invocations): SIMD cycles per wave-instruction
              = ns per dispatch x MHz / 1000 x SIMDS / (waves x G x iterations),
              waves = count / wave size; the issue cost per wave-instruction when the GPU is full.
MB-063 (variable LDS_BYTES): per-wave cycles per chain step
              = ns per dispatch x MHz / 1000 x SIMDS / (waves x DEPTH x iterations),
  with the LDS-limited occupancy = min(16, (128 KiB / LDS_BYTES) x waves per workgroup / 4)
  waves per SIMD (4 SIMD32 per WGP); 0 = no LDS limit. `hidden` = 1 - cost / cost at the lowest
  occupancy.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUIET = ROOT / "data/microbench/mechanisms/quiet"
LADDERS = ROOT / "src/microbench/mechanisms/ladders.json"
SIMDS = 120                 # RX 7800 XT (gfx1101): 60 CUs x 2 SIMD32
WGP_LDS = 128 * 1024        # bytes of LDS per WGP (RDNA3)
SIMDS_PER_WGP = 4


def boot(values: list[float], n: int = 2000, seed: int = 42) -> tuple[float, float, float]:
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(n))
    return statistics.median(values), meds[int(0.025 * n)], meds[int(0.975 * n) - 1]


def wave_size(slot: str) -> int:
    return 32 if slot.endswith("@32") or "wave32" in slot else 64


def lds_waves_per_simd(lds_bytes: int, wave: int) -> float | None:
    """Occupancy the LDS allocation allows (None = no LDS limit)."""
    if not lds_bytes:
        return None
    workgroups = WGP_LDS // lds_bytes
    return min(16.0, workgroups * (64 // wave) / SIMDS_PER_WGP)


def unit_rows(unit_dir: Path) -> list[dict]:
    rows = []
    for run in sorted(p for p in unit_dir.iterdir() if p.is_dir()):
        for step in sorted(run.glob("step*.json")):
            rows.extend({**r, "run": run.name} for r in json.loads(step.read_text())["rows"])
    return rows


def per_run(rows: list[dict], slot: str, values: list[int]) -> dict[str, dict]:
    """run -> {"mhz": held clock, "ns": {value: median ns per dispatch}}."""
    out = {}
    for run in sorted({r["run"] for r in rows}):
        mine = [r for r in rows if r["run"] == run and r["slot"] == slot]
        if not mine:
            continue
        clocks = [c for c in (r.get("busy_mhz") or r.get("steady_mhz") for r in mine) if c]
        out[run] = {"mhz": statistics.median(clocks),
                    "ns": {v: statistics.median(r["gpu_ns_per_dispatch"] for r in mine if r["value"] == v) for v in values}}
    return out


def analyse_operand(unit_dir: Path, lad: dict, case: dict) -> dict:
    """MB-064: cycles per dependent step = slope of per-pass cycles over DEPTH (PAT 4's loop
    advances DEPTH per pass, so it runs iterations / DEPTH passes; the others run iterations)."""
    rows = unit_rows(unit_dir)
    values = [int(v) for v in lad["values"]]
    it = int(case["iterations"])
    out = {}
    for slot in lad["profiles"]:
        runs = per_run(rows, slot, values)
        slopes = []
        for r in runs.values():
            ys = [r["ns"][v] * r["mhz"] / 1000.0 / (it / v if lad["fixed"].get("PAT") == 4 else it) for v in values]
            mx, my = statistics.fmean(values), statistics.fmean(ys)
            slopes.append(sum((x - mx) * (y - my) for x, y in zip(values, ys)) / sum((x - mx) ** 2 for x in values))
        med, lo, hi = boot(slopes)
        out[slot] = {"wave": wave_size(slot), "runs": len(runs), "series": {}, "cycles_per_step": med, "ci": [lo, hi]}
    return out


def analyse_unit(unit_dir: Path, lad: dict, case_name: str, case: dict) -> dict:
    if lad.get("kernel") == "kernel_operand.comp":
        return analyse_operand(unit_dir, lad, case)
    rows = unit_rows(unit_dir)
    values = [int(v) for v in lad["values"]]
    depth = int(lad["fixed"].get("DEPTH", 16))
    it, count = int(case["iterations"]), int(case["count"])
    out = {}
    for slot in lad["profiles"]:
        runs = per_run(rows, slot, values)
        if not runs:
            continue
        w = wave_size(slot)
        waves = count / w
        series = {}
        for v in values:
            per = []
            for r in runs.values():
                cycles = r["ns"][v] * r["mhz"] / 1000.0
                chain = v * depth            # CHAINS x DEPTH chain instructions (the gate may count extra adds)
                if lad["variable"] == "CHAINS" and case_name == "lat":
                    per.append(cycles / it / chain)
                elif lad["variable"] == "CHAINS":
                    per.append(cycles * SIMDS / (waves * chain * it))
                else:
                    per.append(cycles * SIMDS / (waves * depth * it))
            med, lo, hi = boot(per)
            series[v] = {"cycles": med, "ci": [lo, hi]}
        entry = {"wave": w, "runs": len(runs), "series": series}
        if lad["variable"] == "CHAINS":
            # Cycles per instruction include the per-pass loop overhead (amortized over CHAINS x DEPTH).
            # The issue interval is the marginal cost between the two largest chain counts:
            # (per-pass cycles(Cn) - per-pass cycles(Cn-1)) / ((Cn - Cn-1) x DEPTH).
            a_, b_ = values[-2], values[-1]
            per_pass = {v: series[v]["cycles"] * v * depth for v in values}
            entry["ch1_cycles_incl_overhead"] = series[values[0]]["cycles"]
            entry["issue_cycles"] = (per_pass[b_] - per_pass[a_]) / ((b_ - a_) * depth)
            entry["per_pass_cycles"] = per_pass
        else:
            low = series[values[0]]["cycles"]
            for v in values:
                series[v]["waves_per_simd_lds"] = lds_waves_per_simd(v, w)
                series[v]["hidden"] = 1.0 - series[v]["cycles"] / low
        out[slot] = entry
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", required=True, help="comma-separated quiet labels")
    ap.add_argument("--quiet-root", type=Path, default=QUIET)
    ap.add_argument("--ladders", type=Path, default=LADDERS)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    spec = json.loads(args.ladders.read_text())
    result = {}
    for mb, lad in spec["ladders"].items():
        if not mb.startswith(("MB-062-", "MB-063-", "MB-064-")) or "work_loop_gate" not in lad:
            continue
        for case_name in lad["cases"]:
            for label in args.labels.split(","):
                d = args.quiet_root / label / f"{mb}.{case_name}"
                if d.is_dir():
                    result[f"{mb}.{case_name}"] = {"label": label, **analyse_unit(d, lad, case_name, spec["cases"][case_name])}
                    break
    for unit, r in result.items():
        for slot, e in r.items():
            if slot == "label":
                continue
            if "cycles_per_step" in e:
                print(f"{unit:24} {slot:13} {e['cycles_per_step']:.2f} cycles per dependent step "
                      f"[{e['ci'][0]:.2f}, {e['ci'][1]:.2f}]")
                continue
            curve = "  ".join(f"{v}:{s['cycles']:.2f}" + (f"(W{s['waves_per_simd_lds']:g})" if s.get("waves_per_simd_lds") else "")
                              for v, s in e["series"].items())
            print(f"{unit:24} {slot:13} {curve}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"source": "scripts/analyze_throughput.py", "labels": args.labels,
                                        "simds": SIMDS, "units": result}, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
