"""What a replayed scene contains: every pipeline it ran, its compiled code, and how often it ran.

Joins three sources for one replay (`<session>/captures/replay/<label>/`):

- the recording's frame scan (`gfxr_frames.scan`, cached next to the recording):
  which pipeline handles were bound, drawn and dispatched in each frame;
- the replay's RGP captures (`rgp`): the compiled code of every live pipeline,
  per-submission GPU times and the counters-over-time table;
- llvm-objdump instruction counts over that code.

The handle-to-code-object join is positional and is used only when
`gfxr_frames.join_rgp` accepts it for that capture. Weights are recorded
commands (draws + dispatches), never time: per-draw GPU time needs the
undecoded SQTT stream. Capacity is the VGPR-only bound of .rules/METRICS.md.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from analysis import gfxr_frames, rgp
from core.errors import TccError

FEATURES = ("lds", "barrier", "trans", "lane_exchange", "lane_read", "atomic", "sample", "vopd", "scratch", "wave32")


class InventoryError(TccError):
    pass


def vgpr_capacity(vgprs: int | None, wave: int | None) -> int | None:
    """VGPR-only waves per SIMD (METRICS: g=24/1536 for wave32, g=12/768 for wave64, cap 16)."""
    if not vgprs or wave not in (32, 64):
        return None
    g, physical = (24, 1536) if wave == 32 else (12, 768)
    return min(16, physical // (g * math.ceil(vgprs / g)))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def scene_scan(session, capture_file: Path, convert_exe: Path, last_frame: int = 199) -> dict:
    """The frame scan of one recording, cached beside it and recomputed when the
    recording, the converter or the scanner source changes."""
    capture_file = Path(capture_file)
    cache = capture_file.with_suffix(".scan.json")
    key = {"capture_size": capture_file.stat().st_size, "capture_mtime_ns": capture_file.stat().st_mtime_ns,
           "convert_sha256": _sha(Path(convert_exe)), "scanner_sha256": _sha(Path(gfxr_frames.__file__)),
           "last_frame": last_frame}
    if cache.is_file():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("key") == key:
            return _int_keys(data)
    result = gfxr_frames.scan(session, capture_file, last_frame, convert_exe)
    cache.write_text(json.dumps({"key": key, **result}, default=list), encoding="utf-8")
    return _int_keys(json.loads(cache.read_text(encoding="utf-8")))


def _int_keys(data: dict) -> dict:
    frames = {}
    for k, v in data["frames"].items():
        frames[int(k)] = {key: (Counter({int(h): n for h, n in val.items()}) if key in ("binds", "draws", "dispatches")
                                else Counter(val) if key == "labels" else val) for key, val in v.items()}
    return {**data, "frames": frames}


def _busy_ns(events: list[dict]) -> float:
    """Union of the submissions' GPU intervals, so overlapping queues are not double counted."""
    spans = sorted((e["gpu_start_ticks"], e["gpu_end_ticks"]) for e in events
                   if e["event"] == "cmdbuf_submit" and e["gpu_end_ticks"] > e["gpu_start_ticks"])
    total, cur = 0, None
    for a, b in spans:
        if cur is None or a > cur[1]:
            if cur:
                total += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    if cur:
        total += cur[1] - cur[0]
    return total


def inventory(session, replay_dir: Path, scan: dict, disassemble: bool = True) -> dict:
    replay_dir = Path(replay_dir)
    rgps = sorted(replay_dir.glob("*.rgp"))
    if not rgps:
        raise InventoryError(f"no RGP captures in {replay_dir}")
    captures, code_by_handle, elf_by_handle = [], {}, {}
    for path in rgps:
        r = rgp.read(path)
        subs = [e for e in r["queue_events"] if e["event"] == "cmdbuf_submit"]
        frames = sorted({e["frame_index"] for e in subs})
        if len(frames) != 1:
            raise InventoryError(f"{path.name}: submissions span frames {frames}")
        replay_frame = frames[0]
        convert_frame = replay_frame - 1          # gfxrecon-convert counts from 0, the replay from 1
        rows = [rgp.code_object_rows(i, e) for i, e in enumerate(r["code_objects"])]
        alive = gfxr_frames.alive_at(scan["pipelines"], convert_frame)
        join = gfxr_frames.join_rgp(alive, rows, [p["name"] for p in r["pso"]])
        f = scan["frames"].get(convert_frame, {})
        tick_ns = 1e9 / r["asic"]["gpu_timestamp_frequency_hz"]
        spm = r["derived_spm"]
        captures.append({
            "file": path.name, "replay_frame": replay_frame, "convert_frame": convert_frame,
            "join_accepted": join["accepted"], "join_mismatches": join["mismatch_count"],
            "internal_code_objects": len(join["internal"]), "gfxr_alive": join["gfxr_alive"],
            "rgp_pipelines": join["rgp_pipelines"],
            # The replayer adds a screenshot copy on screenshot frames; RGP sees it, the recording does not.
            "rgp_cmdbuf_submits": len(subs), "recording_submitted_cbs": f.get("submitted_cbs"),
            "draws": sum(f.get("draws", {}).values()), "dispatches": sum(f.get("dispatches", {}).values()),
            "gpu_busy_ms": _busy_ns(subs) * tick_ns / 1e6,
            "spm_mean": {k: (sum(v) / len(v) if v else None) for k, v in (spm or {}).get("counters", {}).items()},
        })
        if join["accepted"]:
            for handle, idx in join["map"].items():
                code_by_handle.setdefault(handle, [x for i in idx for x in rows[i]])
                elf_by_handle.setdefault(handle, [r["code_objects"][i] for i in idx])
    counts = {}
    if disassemble and elf_by_handle:
        handles = list(elf_by_handle)
        flat = [(h, e) for h in handles for e in elf_by_handle[h]]
        per = rgp.instruction_counts(session, [e for _, e in flat], step=f"inventory_objdump_{replay_dir.name}")
        for (h, _), c in zip(flat, per, strict=True):
            counts.setdefault(h, {}).update(c)
    meta = {p["handle"]: p for p in scan["pipelines"]}
    frames_of_interest = [c["convert_frame"] for c in captures]
    rows_out = []
    for handle, stages in code_by_handle.items():
        p = meta[handle]
        total_draws = sum(fr["draws"].get(handle, 0) for fr in scan["frames"].values())
        total_dispatch = sum(fr["dispatches"].get(handle, 0) for fr in scan["frames"].values())
        captured = sum(scan["frames"].get(cf, {}).get("draws", Counter()).get(handle, 0)
                       + scan["frames"].get(cf, {}).get("dispatches", Counter()).get(handle, 0)
                       for cf in frames_of_interest)
        for st in stages:
            c = counts.get(handle, {}).get(st["entry_point"], Counter())
            rows_out.append({"handle": handle, "kind": p["kind"], "pipeline_stages": p["stages"], **st,
                             "vgpr_capacity": vgpr_capacity(st["vgpr_count"], st["wave_size"]),
                             "commands_captured_frames": captured, "draws_all_frames": total_draws,
                             "dispatches_all_frames": total_dispatch,
                             **{f"n_{k}": v for k, v in sorted(c.items())}})
    return {"replay": str(replay_dir), "captures": captures, "rows": rows_out,
            "objdump": rgp.objdump_tool(session) if disassemble else None, "summary": summarize(rows_out)}


def _has(row: dict, feature: str) -> bool:
    if feature == "lds":
        return bool(row.get("lds_size")) or bool(row.get("n_lds"))
    if feature == "scratch":
        return bool(row.get("scratch_bytes_per_wave"))
    if feature == "wave32":
        return row.get("wave_size") == 32
    return bool(row.get(f"n_{feature}"))


def summarize(rows: list[dict]) -> dict:
    """Command-weighted shares over the captured frames. A stage row carries its pipeline's
    command count; a feature counts for a command if any stage of the pipeline has it."""
    by_handle: dict[int, list[dict]] = {}
    for r in rows:
        by_handle.setdefault(r["handle"], []).append(r)
    total = sum(rs[0]["commands_captured_frames"] for rs in by_handle.values())
    used = {h: rs for h, rs in by_handle.items() if rs[0]["commands_captured_frames"]}
    shares = {}
    for feat in FEATURES:
        w = sum(rs[0]["commands_captured_frames"] for rs in used.values() if any(_has(r, feat) for r in rs))
        shares[feat] = w / total if total else None
    mix = Counter()
    for rs in used.values():
        for r in rs:
            for k, v in r.items():
                if k.startswith("n_") and isinstance(v, int):
                    mix[k[2:]] += v * r["commands_captured_frames"]
    cap = Counter()
    for rs in used.values():
        for r in rs:
            cap[(r["hw_stage"], r["wave_size"], r["vgpr_capacity"])] += r["commands_captured_frames"]
    return {"pipelines_live": len(by_handle), "pipelines_used_in_captured_frames": len(used),
            "commands_captured_frames": total, "feature_command_share": shares,
            "instruction_mix_command_weighted": dict(mix),
            "stage_wave_capacity_commands": [{"hw_stage": k[0], "wave": k[1], "vgpr_capacity": k[2], "commands": v}
                                             for k, v in sorted(cap.items(), key=lambda kv: -kv[1])]}


def write(inv: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    keys = sorted({k for r in inv["rows"] for k in r})
    csv_path = out_dir / "pipelines.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in inv["rows"]:
            w.writerow(r)
    json_path = out_dir / "inventory.json"
    json_path.write_text(json.dumps({k: v for k, v in inv.items() if k != "rows"}, indent=2, default=str),
                         encoding="utf-8")
    return json_path, csv_path


def compare(inv_a: dict, inv_b: dict, record_a: dict, record_b: dict) -> dict:
    """B against A for two replays of the same recording (same handles, same frames).

    Per pipeline used in the captured frames: wave size, VGPRs, VGPR-only capacity
    and instruction counts under each, summed over its stages. Frame level: GPU busy
    time per captured frame from RGP queue events, and the frame-window ledger.
    Ratios are B/A. Everything static here is what the compiler emitted; the busy
    time and ledger are measured, with the clock uncontrolled (no root grant).
    """
    # RGP's frame label jitters by one between replays of the same burst (AC6 2026-10-25:
    # first capture on frame 40, 41 or 42). Captures are paired in order; a pair more than
    # one frame apart is refused, and a pair one frame apart is kept and flagged.
    if len(inv_a["captures"]) != len(inv_b["captures"]):
        raise InventoryError("the two replays hold different numbers of RGP captures")
    if all(abs(ca["replay_frame"] - cb["replay_frame"]) > 1
           for ca, cb in zip(inv_a["captures"], inv_b["captures"], strict=True)):
        raise InventoryError("no RGP capture pair is within one frame")

    def by_handle(inv):
        out: dict[int, dict] = {}
        for r in inv["rows"]:
            d = out.setdefault(r["handle"], {"commands": r["commands_captured_frames"], "waves": set(), "vgpr": 0,
                                             "cap": [], "n": Counter(), "stages": r["pipeline_stages"]})
            d["waves"].add(r["wave_size"])
            d["vgpr"] = max(d["vgpr"], r["vgpr_count"] or 0)
            d["cap"].append(r["vgpr_capacity"])
            for k, v in r.items():
                if k.startswith("n_") and isinstance(v, int):
                    d["n"][k[2:]] += v
        return out

    a, b = by_handle(inv_a), by_handle(inv_b)
    rows = []
    for h in sorted(set(a) & set(b), key=lambda h: -a[h]["commands"]):
        if not a[h]["commands"]:
            continue
        x, y = a[h], b[h]
        rows.append({"handle": h, "stages": x["stages"], "commands": x["commands"],
                     "wave_a": "/".join(map(str, sorted(x["waves"]))), "wave_b": "/".join(map(str, sorted(y["waves"]))),
                     "vgpr_a": x["vgpr"], "vgpr_b": y["vgpr"],
                     "min_capacity_a": min((c for c in x["cap"] if c), default=None),
                     "min_capacity_b": min((c for c in y["cap"] if c), default=None),
                     "instr_a": x["n"]["total"], "instr_b": y["n"]["total"],
                     # VALU issue slots: a VOPD instruction carries two operations.
                     "valu_a": x["n"]["valu"] + 2 * x["n"]["vopd"], "valu_b": y["n"]["valu"] + 2 * y["n"]["vopd"],
                     "vopd_b": y["n"]["vopd"], "waitcnt_a": x["n"]["s_waitcnt"], "waitcnt_b": y["n"]["s_waitcnt"]})
    w = sum(r["commands"] for r in rows)

    def weighted(key_a, key_b):
        num = sum(r["commands"] * r[key_b] for r in rows)
        den = sum(r["commands"] * r[key_a] for r in rows)
        return num / den if den else None

    frames = []
    for ca, cb in zip(inv_a["captures"], inv_b["captures"], strict=True):
        near = abs(ca["replay_frame"] - cb["replay_frame"]) <= 1      # farther pairs are listed, not compared
        frames.append({"replay_frame": ca["replay_frame"], "frame_b": cb["replay_frame"],
                       "same_frame": ca["replay_frame"] == cb["replay_frame"],
                       "busy_ms_a": ca["gpu_busy_ms"], "busy_ms_b": cb["gpu_busy_ms"],
                       "ratio": cb["gpu_busy_ms"] / ca["gpu_busy_ms"] if ca["gpu_busy_ms"] and near else None})
    same = [f["ratio"] for f in frames if f["same_frame"] and f["ratio"]]

    def win(rec):
        return (((rec.get("ledger") or {}).get("windows") or {}).get("frames")) or {}

    wa, wb = win(record_a), win(record_b)
    ledger = {k: (wb[k] / wa[k] if wa.get(k) and wb.get(k) is not None else None)
              for k in ("held_s", "engine_active_cycles", "energy_j", "dram_bytes")}
    return {"pipelines_compared": len(rows), "commands": w,
            "command_weighted_ratio": {"instructions": weighted("instr_a", "instr_b"),
                                       "valu_slots": weighted("valu_a", "valu_b"),
                                       "waitcnt": weighted("waitcnt_a", "waitcnt_b")},
            "wave_changed_commands": sum(r["commands"] for r in rows if r["wave_a"] != r["wave_b"]) / w if w else None,
            "capacity_lower_commands": sum(r["commands"] for r in rows if (r["min_capacity_b"] or 0) < (r["min_capacity_a"] or 0)) / w if w else None,
            "frames": frames, "busy_ratio_same_frames": (statistics.median(same) if same else None),
            "frame_window_ratio": ledger,
            "fps": {"a": (record_a.get("frames") or {}).get("fps"), "b": (record_b.get("frames") or {}).get("fps")},
            "rows": rows}
