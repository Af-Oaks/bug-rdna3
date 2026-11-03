#!/usr/bin/env python3
"""Audit per-cell clock holding in retained qf01 quiet runs without changing artifacts.

A quiet run's step-level `clock: ok` verifies the in-window clock over the whole step;
a single (unit, value, slot) cell inside it can still run below the profile target, e.g.
when its work leaves the shader engine idle and firmware lowers gfxclk. This audit reads
every retained step row and flags a cell when its clock was not held: the median of its
repetitions' late-window clocks (`steady_mhz`, the median of the samples in a window's
second half) is below (1 - TOLERANCE) x the plan's reference sclk, or more than
MAX_LOW_SHARE of its sampled repetitions are. Single low repetitions are common (the
firmware table lags the hardware by 5-7 ms, and short repetitions often have no late
sample at all), so they are counted, not flagged.
It also reports each cell's reference-time CV per block, so a flagged cell can be told
apart from one whose variability is workload-intrinsic at a held clock.
"""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

from microbench.mechanisms import quiet

TOLERANCE = 0.02   # GPU_CLOCKS: every effective clock within 2% of the profile target
MAX_LOW_SHARE = 0.25

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--labels", required=True, help="comma-separated battery labels")
parser.add_argument("--manifest", type=Path, help="write a fresh JSON manifest of inputs and flags")
args = parser.parse_args()

inputs: dict[str, str] = {}
flags = []
cells = 0
for label in [x for x in args.labels.split(",") if x]:
    root = quiet.root(label)
    plan_raw = (root / "plan.json").read_bytes()
    inputs[str(root / "plan.json")] = hashlib.sha256(plan_raw).hexdigest()
    plan = json.loads(plan_raw)
    for unit in plan["units"]:
        if unit["status"] != "ok":
            continue
        ref = float(unit["reference_sclk_mhz"])
        floor = ref * (1.0 - TOLERANCE)
        rows = []
        for run in sorted(p for p in (root / unit["id"]).iterdir() if p.is_dir()):
            for step in sorted(run.glob("step*.json")):
                raw = step.read_bytes()
                inputs[str(step)] = hashlib.sha256(raw).hexdigest()
                rows.extend(json.loads(raw)["rows"])
        for value in unit["values"]:
            for slot in unit["slots"]:
                mine = [r for r in rows if r["value"] == value and r["slot"] == slot]
                cells += 1
                # busy_mhz (2026-11-03) excludes deep-sleep and ramp readings; older rows lack it.
                steady = [r.get("busy_mhz") if r.get("busy_mhz") is not None else r.get("steady_mhz") for r in mine]
                missing = sum(s is None for s in steady)
                low = [s for s in steady if s is not None and s < floor]
                held = sorted(s for s in steady if s is not None)
                median_held = statistics.median(held) if held else None
                share = len(low) / len(held) if held else 1.0
                if held and median_held >= floor and share <= MAX_LOW_SHARE:
                    continue
                us = [r["gpu_ns_per_dispatch"] / 1e3 for r in mine]
                flags.append({
                    "label": label, "unit": unit["id"], "value": value, "slot": slot,
                    "reps": len(mine), "reps_below_floor": len(low), "reps_without_late_sample": missing,
                    "reference_sclk_mhz": ref, "floor_mhz": round(floor, 1),
                    "steady_min_mhz": held[0] if held else None,
                    "steady_median_mhz": median_held, "low_share": round(share, 3),
                    "gfx_activity_median": statistics.median(r["gfx_activity_mean"] for r in mine),
                    "time_cv_pct": 100 * statistics.pstdev(us) / statistics.fmean(us)})

manifest_sha = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
for f in flags:
    print(f"FLAG {f['label']} {f['unit']} v={f['value']} {f['slot']}: "
          f"{f['reps_below_floor']}/{f['reps']} reps below {f['floor_mhz']} MHz "
          f"(min {f['steady_min_mhz']}, median {f['steady_median_mhz']}), "
          f"{f['reps_without_late_sample']} without late sample, "
          f"activity {f['gfx_activity_median']:.0f}%, time CV {f['time_cv_pct']:.2f}%")
print(f"cells={cells} flagged={len(flags)} input_files={len(inputs)} input_manifest_sha256={manifest_sha}")
if args.manifest:
    payload = {"source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               "tolerance": TOLERANCE, "max_low_share": MAX_LOW_SHARE, "inputs_sha256": manifest_sha, "inputs": inputs,
               "cells": cells, "flags": flags}
    with args.manifest.open("x", encoding="utf-8") as output:
        json.dump(payload, output, indent=2)
        output.write("\n")
