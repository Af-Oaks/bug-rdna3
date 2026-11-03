#!/usr/bin/env python3
"""Per-instruction dependent-issue latency on gfx1101 from the MB-060 quiet batches (read-only).

For each MB-060 unit, run and slot: time per loop pass (GPU ns per dispatch / iterations)
at DEPTH 16/32/64 is fitted against the number of chain instructions per pass that the
frozen work-loop gate counted. The slope is ns per dependent chain instruction; times the
run's held clock (median late-window `busy_mhz`, else `steady_mhz`, of that slot's rows)
it is cycles. The 10 runs give a median and a 2,000-resample whole-run bootstrap interval
(seed 42). Loop control and the per-pass accumulation are in the intercept, not the slope.

Derived rows subtract the separately measured helper instructions a step needs:
  exp step = v_mul_f32 + v_exp_f32; log step = v_log_f32 + v_add_f32;
  cvtu step = v_cvt_f32_u32 + v_add_f32 + v_cvt_u32_f32;
  lds step = v_and_b32 + v_lshlrev_b32 + ds_load_b32 (and taken as lshl);
  smem step = s_lshl_b32 + s_buffer_load_b32 (s_lshl taken as s_add);
  vmem step = v_add_lshl_u32 + buffer_load_b32 (add_lshl taken as v_add3).
Helper subtraction adds the helpers' own uncertainty; derived rows are marked.
"""

import argparse
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUIET = ROOT / "data/microbench/mechanisms/quiet"
LADDERS = ROOT / "src/microbench/mechanisms/ladders.json"

# family -> (instruction shown, chain instructions per step from the gate)
FAMILIES = {
    "fadd": "v_add_f32", "fmul": "v_mul_f32", "ffma": "v_fma_f32", "iadd": "v_add3_u32",
    "ixor": "v_xor3_b32", "ishl": "v_lshlrev_b32", "imul": "v_mul_lo_u32", "hadd": "v_add_f16",
    "sadd": "s_add_u32", "sqrt": "v_sqrt_f32 (+ depctr)", "rsq": "v_rsq_f32 (+ depctr)",
    "exp": "step: v_mul_f32 + v_exp_f32 (+ depctr)", "log": "step: v_log_f32 + v_add_f32 (+ depctr)",
    "cvtu": "step: v_cvt_f32_u32 + v_add_f32 + v_cvt_u32_f32", "lds": "step: v_and + v_lshl + ds_load_b32",
    "smem": "step: s_lshl_b32 + s_buffer_load_b32", "vmem": "step: v_add_lshl_u32 + buffer_load_b32 (L0 hit)",
}


# Families whose step holds helper instructions: their row is cycles per step, and the
# instruction of interest is derived below; every other row is cycles per emitted instruction.
STEP_FAMILIES = {"exp", "log", "cvtu", "lds", "smem", "vmem"}


def fit(xs, ys):
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys))
    return slope, my - slope * mx, resid


def boot(values, n=2000, seed=42):
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(n))
    return statistics.median(values), meds[int(0.025 * n)], meds[int(0.975 * n) - 1]


def unit_rows(label: str, unit: str) -> list[dict]:
    rows = []
    for run in sorted(p for p in (QUIET / label / unit).iterdir() if p.is_dir()):
        for step in sorted(run.glob("step*.json")):
            for r in json.loads(step.read_text())["rows"]:
                rows.append({**r, "run": run.name})
    return rows


def measure(label: str, family: str, ladders: dict, cases: dict) -> dict:
    lad = ladders[f"MB-060-{family}"]
    case = cases[lad["cases"][0]]
    counts = {int(k): v for k, v in lad["work_loop_gate"]["operations"]["chain"]["count_by_value"].items()}
    per_step = lad.get("chain_per_step", 1)
    rows = unit_rows(label, f"MB-060-{family}.{lad['cases'][0]}")
    out = {}
    for slot in lad["profiles"]:
        cyc, ns_slope, resid_pct, mhz_used = [], [], [], []
        for run in sorted({r["run"] for r in rows}):
            mine = [r for r in rows if r["run"] == run and r["slot"] == slot]
            xs, ys = [], []
            for v in lad["values"]:
                t = [r["gpu_ns_per_dispatch"] / case["iterations"] for r in mine if r["value"] == v]
                xs.append(counts[v])
                ys.append(statistics.median(t))
            clocks = [r.get("busy_mhz") or r.get("steady_mhz") for r in mine]
            mhz = statistics.median(c for c in clocks if c)
            slope, icpt, resid = fit(xs, ys)
            ns_slope.append(slope)
            cyc.append(slope * mhz / 1000.0)
            resid_pct.append(100 * resid / statistics.fmean(ys))
            mhz_used.append(mhz)
        med, lo, hi = boot(cyc)
        out[slot] = {"cycles_per_chain_instr": med, "ci": [lo, hi], "per_step_cycles": med * per_step,
                     "per_step_ci": [lo * per_step, hi * per_step], "ns_per_chain_instr": statistics.median(ns_slope),
                     "fit_max_resid_pct": max(resid_pct), "clock_mhz": statistics.median(mhz_used), "runs": len(cyc)}
    return out


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--labels", required=True, help="comma-separated qf01_lat* labels holding MB-060 units")
parser.add_argument("--out", type=Path, help="write the table JSON here")
args = parser.parse_args()
spec = json.loads(LADDERS.read_text())
ladders, cases = spec["ladders"], spec["cases"]
labels = [x for x in args.labels.split(",") if x]
table = {}
for fam in FAMILIES:
    for label in labels:
        if (QUIET / label / f"MB-060-{fam}.{ladders[f'MB-060-{fam}']['cases'][0]}").is_dir():
            table[fam] = measure(label, fam, ladders, cases)
            table[fam]["label"] = label
            break


def shown(fam, slot):
    """(value, ci) shown for a family: per step for helper families, else per instruction."""
    r = table[fam][slot]
    if fam in STEP_FAMILIES:
        return r["per_step_cycles"], r["per_step_ci"]
    return r["cycles_per_chain_instr"], r["ci"]


def lat(fam, slot):
    return shown(fam, slot)[0] if fam in table else None


derived = {}
for slot in ("stock-wave32", "stock"):
    d = {}
    if "exp" in table and "fmul" in table:
        d["v_exp_f32"] = lat("exp", slot) - lat("fmul", slot)
    if "log" in table and "fadd" in table:
        d["v_log_f32"] = lat("log", slot) - lat("fadd", slot)
    if "cvtu" in table and "fadd" in table:
        d["v_cvt pair (u32->f32->u32)"] = lat("cvtu", slot) - lat("fadd", slot)
    if "lds" in table and "ishl" in table:
        d["ds_load_b32 (LDS)"] = lat("lds", slot) - 2 * lat("ishl", slot)
    if "smem" in table and "sadd" in table:
        d["s_buffer_load_b32 (scalar cache)"] = lat("smem", slot) - lat("sadd", slot)
    if "vmem" in table and "iadd" in table:
        d["buffer_load_b32 (L0 hit)"] = lat("vmem", slot) - lat("iadd", slot)
    derived[slot] = d

print(f"{'family':6} {'instruction':52} {'wave32 cycles [95% CI]':28} {'wave64 cycles [95% CI]':28} fit%")
for fam, name in FAMILIES.items():
    if fam not in table:
        continue
    cells = []
    for slot in ("stock-wave32", "stock"):
        value, ci = shown(fam, slot)
        cells.append(f"{value:6.2f} [{ci[0]:.2f}, {ci[1]:.2f}]")
    fitp = max(table[fam][s]["fit_max_resid_pct"] for s in ("stock-wave32", "stock"))
    print(f"{fam:6} {name:52} {cells[0]:28} {cells[1]:28} {fitp:.2f}")
print("\nderived (step minus measured helpers), cycles: wave32 | wave64")
for key in derived["stock-wave32"]:
    print(f"  {key:36} {derived['stock-wave32'][key]:7.2f} | {derived['stock'][key]:7.2f}")
if args.out:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"source": "scripts/analyze_latency_table.py", "labels": labels,
                                    "families": table, "derived": derived}, indent=1) + "\n")
