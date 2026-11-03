"""Whole-run telemetry ledger: clock x utilization x cache, summed over a benchmark.

    tcc microbench fp32-vopd --session <id> --mode report --label <run>[,<run>...]

Why (2026-10-25, user goal): read every recorded run, explore or cache sweep,
as one set of sums over its whole duration: engine-active cycles (the clock of
each window times its graphics activity), DRAM traffic and the share of memory
requests served on-chip. It works from a run's artifacts alone (reps.csv,
telemetry.csv, explore.json or sweep.json), so it applies to runs recorded
before it existed.

* DRAM bytes: UMC activity above the run's own idle baseline (the median UMC of
  samples taken while graphics activity was 0, between dispatch processes)
  times explore.DRAM_PEAK_BYTES_PER_S, integrated over each repetition window.
* Requested lines: every specimen's memory requests are known exactly. Each
  invocation reads one vec4 of input and writes one of output (8 invocations
  per 128-byte line, so count / 4 lines per dispatch); the cache sweep adds one
  random probe load per iteration, each its own line.
* On-chip hit = 1 - (DRAM bytes / 128) / requested lines, defined only when the
  buffers were in VRAM: in system RAM the traffic crosses PCIe, which the UMC
  does not see.

Validated on cache sweep c1 against the 64 MB capacity model (MB-008/MB-009).
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

from . import explore, run
from .run import Fp32VopdError

LINE_BYTES = 128
# Below this mean UMC activity above baseline the DRAM estimate is noise: x6-ac6
# moved ~1 GB/s (0.03-0.17% UMC) and its "on-chip share" scattered 30-64% across
# identical-memory profiles (2026-10-25). The share is then reported as unresolved.
UMC_RESOLUTION_PCT = 1.0


def _floats(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        try:
            out[key] = float(value) if value not in ("", "None") else None
        except ValueError:
            out[key] = value
    return out


def idle_umc(telemetry_csv: Path) -> float:
    """Median UMC activity while the graphics engine was idle; 0 when never idle."""
    idle = []
    with telemetry_csv.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["gfx_activity"] not in ("", "None") and r["umc_activity"] not in ("", "None") \
                    and float(r["gfx_activity"]) == 0:
                idle.append(float(r["umc_activity"]))
    return statistics.median(idle) if idle else 0.0


def requested_lines(kind: str, count: int, iterations: int, batch: int, probe_loads: int = 0) -> float:
    """Line requests of one repetition: input and output, plus scattered probe loads.

    `probe_loads` is per iteration step (explore `--mix 6`: 2); the cache sweep
    always issues one. Each scattered probe load is its own line.
    """
    lines = count / 4                       # input + output vec4s, 8 per line each
    if kind == "fp32_vopd_cache_sweep":
        probe_loads = 1
    lines += count * iterations * probe_loads
    return lines * batch


def ledger(rows: list[dict], baseline_umc: float, vram: bool) -> dict:
    """Sums over rows that carry gpu_ns_per_dispatch (whole batch), window, telemetry and lines."""
    window_s = sum(r["host_window_ns"] for r in rows) * 1e-9
    gpu_s = sum(r["gpu_ns_whole"] for r in rows) * 1e-9
    engine = sum(r["effective_mhz"] * 1e6 * r["gfx_activity_mean"] / 100 * r["host_window_ns"] * 1e-9
                 for r in rows if r.get("effective_mhz") is not None and r.get("gfx_activity_mean") is not None)
    dram = sum(max(0.0, r["umc_activity_mean"] - baseline_umc) / 100 * explore.DRAM_PEAK_BYTES_PER_S
               * r["host_window_ns"] * 1e-9 for r in rows if r.get("umc_activity_mean") is not None)
    lines = sum(r["requested_lines"] for r in rows)
    energy = sum(r["power_mean_w"] * r["host_window_ns"] * 1e-9 for r in rows if r.get("power_mean_w") is not None)
    def weighted(key: str) -> float | None:
        pairs = [(r[key], r["host_window_ns"]) for r in rows if r.get(key) is not None]
        w = sum(x for _, x in pairs)
        return sum(v * x for v, x in pairs) / w if w else None
    above = (weighted("umc_activity_mean") or 0.0) - baseline_umc
    resolved = above >= UMC_RESOLUTION_PCT
    hit = max(0.0, 1.0 - (dram / LINE_BYTES) / lines) if vram and lines and resolved else None
    # Unresolved traffic is still bounded: DRAM moved less than the resolution's
    # worth of bytes, which bounds the on-chip share from below.
    floor = UMC_RESOLUTION_PCT / 100 * explore.DRAM_PEAK_BYTES_PER_S * window_s
    hit_floor = max(0.0, 1.0 - (floor / LINE_BYTES) / lines) if vram and lines and not resolved else None
    return {"repetitions": len(rows), "window_s": window_s, "gpu_s": gpu_s,
            "engine_active_cycles": engine, "mean_clock_mhz": weighted("effective_mhz"),
            "mean_gfx_activity": weighted("gfx_activity_mean"), "mean_umc_activity": weighted("umc_activity_mean"),
            "dram_bytes": dram, "requested_bytes": lines * LINE_BYTES, "on_chip_hit": hit,
            "umc_resolved": resolved, "on_chip_hit_at_least": hit_floor, "energy_j": energy}


def report(label: str) -> dict:
    out_dir = run.artifacts_root() / "explore" / label
    meta_path = next((p for p in (out_dir / "explore.json", out_dir / "sweep.json") if p.is_file()), None)
    if meta_path is None or not (out_dir / "reps.csv").is_file():
        raise Fp32VopdError(f"{out_dir} is not a recorded explore or cache-sweep run")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    kind = meta["kind"]
    with (out_dir / "reps.csv").open(newline="", encoding="utf-8") as f:
        rows = [_floats(r) for r in csv.DictReader(f)]
    if kind == "fp32_vopd_cache_sweep":
        vram = True
        for r in rows:
            c = meta["cases"][r["case"]]
            r["gpu_ns_whole"] = r["gpu_ns_per_dispatch"] * r["batch"]
            r["requested_lines"] = requested_lines(kind, c["count"], c["iterations"], int(r["batch"]))
        groups = sorted({r["case"] for r in rows})
        key = "case"
    else:
        vram = meta.get("memory", "host") == "vram"
        cases = meta["definition"]["cases"]
        for r in rows:
            c = cases[r["case"]]
            r["gpu_ns_whole"] = r["gpu_ns_per_dispatch"] * int(c["batch"])
            r["requested_lines"] = requested_lines(kind, int(c["count"]), int(c["iterations"]), int(c["batch"]),
                                                   int(meta["definition"].get("probe_loads_per_iteration", 0)))
        groups = list(dict.fromkeys(r["slot"] for r in rows))
        key = "slot"
    baseline = idle_umc(out_dir / "telemetry.csv")
    return {"label": label, "kind": kind, "memory": "vram" if vram else "host", "idle_umc": baseline,
            "run": ledger(rows, baseline, vram),
            "groups": {g: ledger([r for r in rows if r[key] == g], baseline, vram) for g in groups}}


def format_report(results: list[dict]) -> str:
    head = (f"{'run':16} {'part':28} {'window s':>8} {'G eng-cyc':>9} {'MHz':>5} {'act%':>5} "
            f"{'UMC%':>5} {'DRAM GB':>8} {'req GB':>8} {'on-chip':>7} {'J':>6}")
    lines = [head, "(req GB counts each scattered probe load as one 128-byte line)"]
    for res in results:
        for name, t in [("(whole run)", res["run"]), *res["groups"].items()]:
            if t["on_chip_hit"] is not None:
                hit = f"{100 * t['on_chip_hit']:.2f}%"
            elif t.get("on_chip_hit_at_least"):
                hit = f">={100 * t['on_chip_hit_at_least']:.1f}%"
            else:
                hit = "n/a" if res["memory"] != "vram" else "<UMC res"
            lines.append(f"{res['label']:16} {name:28} {t['window_s']:>8.1f} {t['engine_active_cycles'] / 1e9:>9.1f} "
                         f"{t['mean_clock_mhz'] or 0:>5.0f} {t['mean_gfx_activity'] or 0:>5.1f} "
                         f"{t['mean_umc_activity'] or 0:>5.2f} {t['dram_bytes'] / 1e9:>8.2f} "
                         f"{t['requested_bytes'] / 1e9:>8.2f} {hit:>7} {t['energy_j']:>6.0f}")
        if res["memory"] != "vram":
            lines.append(f"{'':16} buffers in system RAM: PCIe traffic is invisible to UMC, on-chip hit not defined")
    return "\n".join(lines)
