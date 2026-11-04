"""Hardware counters on replays (join tooling T4, docs/plans/JOIN_TOOLING_PLAN.md).

Two sources:

1. VK_LAYER_TCC_drawtime in counter mode (`TCC_COUNTERS=<group>`): one VK_KHR_performance_query
   query per primary command buffer (or per action, `TCC_COUNTERS_SCOPE=draw`). The layer splits
   the driver's counters into groups that need one pass each (`counters.json`), because a replay
   submits each command buffer once; one replay records one group, and groups are joined here on
   (frame, queue, submit, cb, scope, seq), which a deterministic replay keeps stable.
   On gfx1101 with this RADV the SQ counters (waves, instructions, VALU/SALU busy) read 0: RADV
   programs the SQ block with GFX10 selects while GFX11 counts in SQ_WGP (radv_perfcounter.c);
   GPU-active cycles, VRAM read/write bytes and the L0/L1/L2 hit ratios work.
2. RGP files' derived SPM counters (`analysis.rgp.derived_spm`): 14 series (cache hit rates per
   level, LDS bank conflicts, fetch/write sizes, memory busy/stalled) sampled over the capture, on
   the same GPU tick clock as the queue events; `spm_by_submission()` attributes samples to the
   command-buffer executions of the queue-event timeline.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from core.errors import TccError

ADDITIVE = {"GPU active cycles", "VRAM read size", "VRAM write size", "Waves", "Instructions", "VALU Instructions",
            "SALU Instructions", "VMEM Load Instructions", "SMEM Load Instructions", "VMEM Store Instructions",
            "LDS Instructions", "GDS Instructions"}


class ReplayCountersError(TccError):
    pass


def load_group(directory: Path) -> dict:
    """One counter-mode run: its counter descriptions, selected group and rows keyed for the join."""
    directory = Path(directory)
    meta = json.loads((directory / "counters.json").read_text(encoding="utf-8"))
    group = meta["selected_group"]
    names = [meta["counters"][i]["name"] for i in meta["groups"][group]]
    rows = {}
    with open(directory / "counters.jsonl", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            key = (r["frame"], r["queue"], r["submit"], r["cb"], r["scope"], r["seq"])
            if key in rows:
                raise ReplayCountersError(f"duplicate counter row {key} in {directory}")
            rows[key] = {"pipeline": r["pipeline"], "ok": r["ok"], "values": dict(zip(names, r["values"]))}
    return {"meta": meta, "group": group, "names": names, "rows": rows}


def join_groups(groups: list[dict]) -> dict:
    """Wide rows over every group; refuses runs whose row keys differ (a non-deterministic replay)."""
    if not groups:
        raise ReplayCountersError("no counter groups")
    keys = set(groups[0]["rows"])
    for g in groups[1:]:
        if set(g["rows"]) != keys:
            only_a, only_b = len(keys - set(g["rows"])), len(set(g["rows"]) - keys)
            raise ReplayCountersError(f"group {g['group']} rows differ from group {groups[0]['group']}: "
                                      f"{only_a} missing, {only_b} extra")
    wide = {}
    for key in sorted(keys):
        values, pipeline, ok = {}, None, True
        for g in groups:
            r = g["rows"][key]
            values.update(r["values"])
            pipeline = r["pipeline"] if pipeline is None else pipeline
            ok &= r["ok"]
        wide[key] = {"pipeline": pipeline, "ok": ok, "values": values}
    return {"groups": [g["group"] for g in groups], "rows": wide}


def per_pipeline(wide: dict, pipelines: dict | None = None) -> list[dict]:
    """Draw-scope rows aggregated per pipeline: additive counters summed, ratios weighted by GPU active cycles."""
    acc: dict[int, dict] = {}
    for (_f, _q, _s, _cb, scope, _seq), r in wide["rows"].items():
        if scope != "draw" or not r["ok"]:
            continue
        a = acc.setdefault(r["pipeline"], {"pipeline": r["pipeline"], "actions": 0, "sums": defaultdict(float),
                                           "weighted": defaultdict(float), "weights": defaultdict(float)})
        a["actions"] += 1
        w = r["values"].get("GPU active cycles") or 0.0
        for name, v in r["values"].items():
            if v is None:
                if name not in ADDITIVE:
                    a["weights"][name] += 0.0          # reported as None when no row had a value
                continue
            if name in ADDITIVE:
                a["sums"][name] += v
            else:
                a["weighted"][name] += v * w
                a["weights"][name] += w
    out = []
    for a in acc.values():
        row = {"pipeline": a["pipeline"], "actions": a["actions"], **dict(a["sums"])}
        for name, wsum in a["weights"].items():
            row[name] = a["weighted"][name] / wsum if wsum else None
        if pipelines and a["pipeline"] in pipelines:
            row["driver_hash"] = pipelines[a["pipeline"]].get("driver_hash")
        out.append(row)
    return sorted(out, key=lambda r: -(r.get("GPU active cycles") or 0.0))


def spm_by_submission(rgp_data: dict) -> dict:
    """Attribute SPM samples to the queue-event command-buffer executions that contain them.

    Each sample is given to the first execution whose [start, end] holds its timestamp (executions
    of one queue do not overlap). Additive series (sizes) are summed; rate series are averaged.
    Returns per-execution rows plus the unattributed remainder, so sums partition the totals.
    """
    spm = rgp_data["derived_spm"]
    ts = spm["timestamps"]
    execs = [e for e in rgp_data["queue_events"] if e["event"] == "cmdbuf_submit"
             and e["gpu_start_ticks"] and e["gpu_end_ticks"] > e["gpu_start_ticks"]]
    execs = sorted(execs, key=lambda e: e["gpu_start_ticks"])
    additive = {n for n in spm["counters"] if "size" in n.lower() or "bytes" in n.lower()}
    rows = [{"index": i, "cb_id": e["cb_id"], "frame_index": e["frame_index"], "start": e["gpu_start_ticks"],
             "end": e["gpu_end_ticks"], "samples": 0, "sums": defaultdict(float)} for i, e in enumerate(execs)]
    rest = {"samples": 0, "sums": defaultdict(float)}
    j = 0
    for k, t in enumerate(ts):
        while j < len(rows) and rows[j]["end"] < t:
            j += 1
        target = rows[j] if j < len(rows) and rows[j]["start"] <= t <= rows[j]["end"] else rest
        target["samples"] += 1
        for name, series in spm["counters"].items():
            target["sums"][name] += series[k]
    out = []
    for r in rows:
        vals = {n: (r["sums"][n] if n in additive else (r["sums"][n] / r["samples"] if r["samples"] else None))
                for n in spm["counters"]}
        out.append({k: v for k, v in r.items() if k != "sums"} | {"counters": vals})
    totals = {n: sum(series) for n, series in spm["counters"].items()}
    return {"executions": out, "unattributed_samples": rest["samples"], "unattributed_sums": dict(rest["sums"]),
            "attributed_sums": {n: sum(r["sums"][n] for r in rows) for n in spm["counters"]},
            "totals": totals, "samples": len(ts), "additive": sorted(additive)}
