"""Per-draw GPU time from VK_LAYER_TCC_drawtime output (join tooling T1, docs/plans/JOIN_TOOLING_PLAN.md).

Input: a layer output directory (`meta.json`, `pipelines.jsonl`, `events.bin` — fixed binary
records whose struct format and field names `meta.json` gives — written by
src/layer/tcc_drawtime.cpp). Each event is one draw/dispatch/trace with a TOP_OF_PIPE (t0) and a
BOTTOM_OF_PIPE (t1) timestamp in ticks of `timestamp_period_ns`.

Attribution. A bottom-of-pipe timestamp is written when all earlier work on the queue has
finished, so end times are monotonic per queue, while a draw's start can precede the previous
draw's end (overlap). Each event gets
  duration  = t1 - t0                          (its span; overlapping spans double-count)
  increment = t1 - max(t0, previous t1)        (the time it added to the queue's busy span)
Increments sum exactly to the queue's busy span (gaps excluded), so they are the per-draw cost
used for shares; under RADV_DEBUG=syncshaders (`serial` mode) draws do not overlap and
increment = duration = the draw's isolated time.

Layer frame k counts the presents before the submission (not the recording: apps record
command buffers frames ahead). The mapping to gfxrecon replay frames is checked against RGP
captures by scripts/validate_layer.py (`replay`), which records it.

Join. RADV's "Driver pipeline hash" statistic is the RGP `api_pso_hash` (radv_sqtt_layer.c),
the `pipeline_hash` column of a replay's `pipelines.csv` (analysis.replay_inventory).
"""

from __future__ import annotations

import csv
import json
import struct
from collections import defaultdict
from pathlib import Path

from core.errors import TccError


class DrawtimeError(TccError):
    pass


def load(directory: Path) -> dict:
    directory = Path(directory)
    meta_path = directory / "meta.json"
    if not meta_path.is_file():
        raise DrawtimeError(f"no layer output in {directory} (meta.json missing)")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    pipes = {}
    with open(directory / "pipelines.jsonl", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                pipes[row["id"]] = row
    fields = meta["event_fields"].split(",")
    kinds = meta["kinds"].split(",")
    fmt = struct.Struct(meta["event_record"])
    data = (directory / "events.bin").read_bytes()
    if len(data) % fmt.size:
        raise DrawtimeError(f"events.bin size {len(data)} is not a multiple of the {fmt.size}-byte record")
    events = []
    for rec in fmt.iter_unpack(data):
        e = dict(zip(fields, rec))
        e["kind"] = kinds[e["kind"]]
        e["p"] = [e.pop("p0"), e.pop("p1"), e.pop("p2"), e.pop("p3")]
        e.pop("pad")
        events.append(e)
    return {"meta": meta, "pipelines": pipes, "events": events}


def attribute(events: list[dict], period_ns: float) -> list[dict]:
    """Add `dur_ns` and `incr_ns` (see module doc); execute-commands markers carry no time.

    t0 = 0 means no top-of-pipe timestamp was written (layer TCC_DRAWTIME_TOP=first: only a
    command buffer's first action has one): the start is the previous end on the queue and
    `dur_ns` is None."""
    timed = [e for e in events if e["kind"] != "execute_commands" and e["t1"]]
    out = []
    by_queue = defaultdict(list)
    for e in timed:
        by_queue[e.get("queue", 0)].append(e)
    for queue_events in by_queue.values():
        queue_events.sort(key=lambda e: (e["t1"], e["t0"]))
        prev = None
        for e in queue_events:
            has_top = bool(e["t0"])
            if has_top and e["t1"] < e["t0"]:
                raise DrawtimeError(f"end before start in event {e}")
            if has_top:
                start = e["t0"] if prev is None else max(e["t0"], prev)
            else:
                start = e["t1"] if prev is None else min(prev, e["t1"])
            out.append({**e, "dur_ns": (e["t1"] - e["t0"]) * period_ns if has_top else None,
                        "incr_ns": (e["t1"] - start) * period_ns})
            prev = e["t1"] if prev is None else max(prev, e["t1"])
    return out


def frame_summary(rows: list[dict]) -> dict[int, dict]:
    """Per layer frame: events, busy span (sum of increments) per queue and in total."""
    out: dict[int, dict] = {}
    for r in rows:
        f = out.setdefault(r["frame"], {"events": 0, "busy_ns": 0.0, "queues": defaultdict(float)})
        f["events"] += 1
        f["busy_ns"] += r["incr_ns"]
        f["queues"][r.get("queue", 0)] += r["incr_ns"]
    for f in out.values():
        f["queues"] = dict(f["queues"])
    return out


def pipeline_hashes(pipes: dict) -> dict[int, str]:
    return {pid: p.get("driver_hash", "0" * 16) for pid, p in pipes.items()}


def read_inventory(path: Path) -> dict[str, list[dict]]:
    """pipelines.csv rows grouped by pipeline_hash (one row per hardware stage)."""
    groups: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            groups[r["pipeline_hash"].lower().zfill(16)].append(r)
    return dict(groups)


def per_pipeline(rows: list[dict], pipes: dict, frames: set[int] | None = None) -> list[dict]:
    """Per pipeline over the selected frames: events, summed increments and durations, share."""
    hashes = pipeline_hashes(pipes)
    agg: dict[int, dict] = {}
    total = 0.0
    for r in rows:
        if frames is not None and r["frame"] not in frames:
            continue
        a = agg.setdefault(r["pipeline"], {"pipeline": r["pipeline"], "driver_hash": hashes.get(r["pipeline"], ""),
                                           "kind": pipes.get(r["pipeline"], {}).get("kind", "unbound"),
                                           "events": 0, "incr_ns": 0.0, "dur_ns": 0.0})
        a["events"] += 1
        a["incr_ns"] += r["incr_ns"]
        a["dur_ns"] += r["dur_ns"] or 0.0
        total += r["incr_ns"]
    out = sorted(agg.values(), key=lambda a: -a["incr_ns"])
    for a in out:
        a["share"] = a["incr_ns"] / total if total else 0.0
    return out


def join(table: list[dict], inventory: dict[str, list[dict]]) -> dict:
    """Attach inventory columns per pipeline and report the join rate by events and by time."""
    joined_events = joined_time = all_events = all_time = 0.0
    for a in table:
        rows = inventory.get(a["driver_hash"])
        all_events += a["events"]
        all_time += a["incr_ns"]
        if rows:
            joined_events += a["events"]
            joined_time += a["incr_ns"]
            a["stages"] = "+".join(sorted({r["hw_stage"] for r in rows}))
            a["vgpr_max"] = max(int(r["vgpr_count"] or 0) for r in rows)
            a["wave_size"] = "/".join(sorted({r["wave_size"] for r in rows}))
            a["n_total"] = sum(int(r["n_total"] or 0) for r in rows)
            a["n_smem"] = sum(int(r["n_smem"] or 0) for r in rows)
            a["n_vmem"] = sum(int(r["n_vmem"] or 0) for r in rows)
            a["n_trans"] = sum(int(r["n_trans"] or 0) for r in rows)
            a["n_s_waitcnt"] = sum(int(r["n_s_waitcnt"] or 0) for r in rows)
    return {"events_joined": joined_events / all_events if all_events else 0.0,
            "time_joined": joined_time / all_time if all_time else 0.0}


def report(directory: Path, inventory_csv: Path | None = None, frames: set[int] | None = None) -> dict:
    """Load, attribute, aggregate and (optionally) join; the dict `write` saves."""
    data = load(directory)
    period = float(data["meta"]["timestamp_period_ns"])
    rows = attribute(data["events"], period)
    table = per_pipeline(rows, data["pipelines"], frames)
    result = {"meta": data["meta"], "events": len(rows), "pipelines_created": len(data["pipelines"]),
              "frames": {str(k): {kk: vv for kk, vv in v.items()} for k, v in sorted(frame_summary(rows).items())},
              "table": table, "rows": rows}
    if inventory_csv is not None:
        result["join"] = join(table, read_inventory(Path(inventory_csv)))
    return result


def write(result: dict, out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir)
    paths = []
    p = out_dir / "drawtime_pipelines.csv"
    cols = ["pipeline", "driver_hash", "kind", "events", "incr_ns", "dur_ns", "share", "stages", "vgpr_max",
            "wave_size", "n_total", "n_smem", "n_vmem", "n_trans", "n_s_waitcnt"]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(result["table"])
    paths.append(p)
    p = out_dir / "drawtime_events.csv"
    ecols = ["frame", "queue", "submit", "cb", "parent", "seq", "kind", "pipeline", "repeats", "t0", "t1", "dur_ns", "incr_ns"]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ecols, extrasaction="ignore")
        w.writeheader()
        w.writerows(result["rows"])
    paths.append(p)
    p = out_dir / "drawtime_summary.json"
    summary = {k: v for k, v in result.items() if k not in ("rows", "table")}
    summary["top"] = result["table"][:25]
    p.write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
    paths.append(p)
    return paths
