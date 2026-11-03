"""Live progress of an experiment sweep, read from what the replay writes anyway.

Added 2026-10-09 at the user's request: a ten-hour census gave no sign of whether
it was healthy until it ended. Nothing here touches the replay. Sources:

* the manifest: finished (title, arm) pairs, saved after every pair;
* each replay child's stats fragment (`_raw.<label>.csv.<n>.__tmp.foz`): one
  entry per replayed pipeline, so counting entries (seek only, milliseconds)
  is exact progress;
* the eligibility table: how many pipelines the title should yield;
* the replay's log files: start time (the empty stdout log's mtime), end time
  (the tidy table's mtime), and timeouts / crashes / abandoned ranges;
* the process table: how many replay children are alive right now.

The last one is the dispatch-health signal. Master mode splits a title into one
fixed range per child; children that finish early leave cores idle until the
slowest range is done. `busy_children` well below the thread count late in a
title is load imbalance, which a dynamic dispatcher would remove.

Each call appends a sample to `data/run-logs/progress.<exp>.<run>.jsonl`, so the
current rate is measured between calls, not guessed.
"""

from __future__ import annotations

import json
import struct
import time
from pathlib import Path

import numpy as np
import pandas as pd

from core import paths
from experiment import results
from shader_extractor import fozgraph

_ENTRY_HEAD = 56
BAR_WIDTH = 40          # 2.5% per cell
SINGLE_PROCESS = -2     # `_replay_children` sentinel: one multithreaded replay process


def count_fragment_pipelines(fragments: list[Path]) -> int:
    """Distinct pipeline entries across a replay's live stats fragments."""
    keys: set[bytes] = set()
    for fragment in fragments:
        try:
            with open(fragment, "rb") as fh:
                fh.read(16)
                while True:
                    head = fh.read(_ENTRY_HEAD)
                    if len(head) < _ENTRY_HEAD:
                        break
                    size = struct.unpack("<I", head[40:44])[0]
                    if int(head[:24], 16) in fozgraph.PIPELINE_TAGS:
                        keys.add(head[24:40])
                    fh.seek(size, 1)
        except (OSError, ValueError):
            continue        # a fragment being written or merged away right now
    return len(keys)


def bar(fraction: float, width: int = BAR_WIDTH) -> str:
    fraction = min(max(fraction, 0.0), 1.0)
    filled = round(fraction * width)
    return "[" + "#" * filled + "." * (width - filled) + f"] {fraction:6.1%}"


def _eligible_count(game: str, foz_for_game, mode: str = "full") -> tuple[int, int]:
    """(eligible, payload) from the cached eligibility table; (0, 0) if absent.

    In an iteration batch the target is the title's iteration set, not its corpus.
    """
    foz = foz_for_game(game) if foz_for_game else None
    if foz is None:
        return 0, 0
    if mode == "iteration":
        man = Path(foz).with_name("iteration.json")
        if man.is_file():
            n = int(json.loads(man.read_text()).get("whitelisted", 0))
            return n, n
    table = Path(foz).with_name(f"{Path(foz).stem}.eligibility.csv")
    if not table.is_file():
        return 0, 0
    reason = pd.read_csv(table, usecols=["reason"], dtype=str, keep_default_na=False)["reason"]
    return int((reason == "").sum()), len(reason)


def _replay_children(label_fragment: str) -> int:
    """Live replay workers for a title: processes whose command line names its stats
    output and whose parent is the master with the same command line (children are
    forks, so they share it). Read from /proc; -1 when unreadable."""
    try:
        procs: dict[int, int] = {}
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmd = (entry / "cmdline").read_bytes()
                if b"fossilize-replay-tcc" not in cmd or label_fragment.encode() not in cmd:
                    continue
                ppid = int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])
                procs[int(entry.name)] = ppid
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        return -1
    children = sum(1 for ppid in procs.values() if ppid in procs)
    # A replay with no children is a single-process replay (one process, many
    # threads; `replay_single_process_games`), not one whose children all finished.
    return SINGLE_PROCESS if procs and not children else children


def _log_events(log: Path) -> dict[str, int]:
    if not log.is_file():
        return {}
    text = log.read_text(encoding="utf-8", errors="replace")
    return {"timeouts": text.count("Timed out replaying pipelines"),
            "crash_restarts": text.count("crashed, but will retry"),
            "no_progress_retries": text.count("Retrying the same range"),
            "abandoned_ranges": text.count("Cannot continue")}


_EFFICIENCY_CACHE: dict[tuple[str, float], float] = {}


def _compile_efficiency(tidy: Path, wall_seconds: float, threads: int) -> float:
    """Share of the replay's thread-time spent compiling pipelines.

    Sum of RADV's per-pipeline `PSO duration (ns)` (once per pipeline; the raw CSV
    repeats it per executable) over `threads x wall time`. Near 1: compile-bound,
    only a faster compiler helps. Well below 1: the dispatch wasted the threads
    (parsing, restarts, idle children after their range ended).
    """
    raw = tidy.with_name("_raw." + tidy.name.removeprefix("stats."))
    if not raw.is_file() or threads <= 0:
        return float("nan")
    # Summing cs2's raw table takes ~30 s, so the compile seconds of a finished
    # table are cached on disk keyed by path and mtime.
    cache_file = paths.data_dir() / "run-logs" / "progress-compile-seconds.json"
    if not _EFFICIENCY_CACHE and cache_file.is_file():
        try:
            _EFFICIENCY_CACHE.update({tuple(json.loads(k)): v for k, v in
                                      json.loads(cache_file.read_text()).items()})
        except ValueError:
            pass
    key = (str(raw), raw.stat().st_mtime)
    if key not in _EFFICIENCY_CACHE:
        try:
            df = pd.read_csv(raw, usecols=["Pipeline hash", "PSO duration (ns)"],
                             dtype={"Pipeline hash": str}, skipinitialspace=True)
        except (ValueError, OSError):
            return float("nan")
        per_pipeline = df.drop_duplicates("Pipeline hash")["PSO duration (ns)"].to_numpy(dtype="float64")
        _EFFICIENCY_CACHE[key] = float(np.nansum(per_pipeline)) / 1e9
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps({json.dumps(list(k)): v for k, v in _EFFICIENCY_CACHE.items()}))
    return _EFFICIENCY_CACHE[key] / (threads * wall_seconds)


def title_timings(session_root: Path, outcomes: list[dict], threads: int = 15) -> pd.DataFrame:
    """Duration, throughput and compile efficiency of every finished (title, arm)."""
    rows = []
    for o in outcomes:
        if o.get("status") != "ok" or not o.get("stats_csv"):
            continue
        tidy = Path(o["stats_csv"])
        label = tidy.name.removeprefix("stats.").removesuffix(".csv")
        start_log = session_root / "logs" / f"stats_replay_{label}.stdout.log"
        if not (tidy.is_file() and start_log.is_file()):
            continue
        seconds = max(tidy.stat().st_mtime - start_log.stat().st_mtime, 1.0)
        replayed = int(o.get("replayed_pipelines", 0))
        rows.append({"game": o["game"], "arm": o["arm"], "minutes": seconds / 60,
                     "replayed": replayed, "per_second": replayed / seconds,
                     "efficiency": _compile_efficiency(tidy, seconds, threads)})
    df = pd.DataFrame(rows, columns=["game", "arm", "minutes", "replayed", "per_second",
                                     "efficiency"])
    if len(df):
        median = float(np.median(df["per_second"]))
        df["vs_median"] = df["per_second"] / median if median else np.nan
    return df


def snapshot(experiment_id: str, run_id: str, foz_for_game, threads: int) -> dict:
    """One progress sample for a run; appended to its progress log."""
    manifest = results.load_manifest(experiment_id, run_id)
    session_root = _session_root(manifest)
    done_pairs = {(o["game"], o["arm"]) for o in manifest.get("coverage", [])}
    arms = manifest.get("arms", [])
    pending = [(g, a) for g in manifest.get("games", []) for a in arms if (g, a) not in done_pairs]
    now = time.time()
    sample: dict = {"time": now, "run_id": run_id, "finished": bool(manifest.get("finished_at")),
                    "pairs_done": len(done_pairs), "pairs_total": len(done_pairs) + len(pending)}
    if pending and session_root is not None and not manifest.get("finished_at"):
        game, arm = pending[0]
        stats_dir = session_root / "stats"
        fragments = sorted(stats_dir.glob(f"_raw.{game}.{arm}*.__tmp.foz"))
        logs = sorted((session_root / "logs").glob(f"stats_replay_{game}.{arm}*.stdout.log"),
                      key=lambda p: p.stat().st_mtime)
        started = logs[-1].stat().st_mtime if logs else None
        eligible, payload = _eligible_count(game, foz_for_game, manifest.get("corpus_mode", "full"))
        sample["current"] = {
            "game": game, "arm": arm, "replayed": count_fragment_pipelines(fragments),
            "eligible": eligible, "payload": payload, "started": started,
            "busy_children": _replay_children(f"_raw.{game}.{arm}"),
            **_log_events(Path(str(logs[-1]).replace(".stdout.log", ".stderr.log")) if logs else Path()),
        }
    # Whole-run denominators: eligible pipelines of every title in the definition.
    totals = {g: _eligible_count(g, foz_for_game, manifest.get("corpus_mode", "full"))[0]
              for g in manifest.get("games", [])}
    finished_replayed = sum(int(o.get("eligible_replayed", o.get("replayed_pipelines", 0)))
                            for o in manifest.get("coverage", []))
    sample["run_replayed"] = finished_replayed + sample.get("current", {}).get("replayed", 0)
    sample["run_eligible"] = sum(totals.values()) * max(len(arms), 1)
    log = progress_log(experiment_id, run_id)
    previous = _last_sample(log)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(sample) + "\n")
    sample["previous"] = previous
    sample["threads"] = threads
    sample["timings"] = title_timings(session_root, manifest.get("coverage", []), threads) \
        if session_root else pd.DataFrame()
    return sample


def progress_log(experiment_id: str, run_id: str) -> Path:
    path = paths.data_dir() / "run-logs" / f"progress.{experiment_id}.{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _last_sample(log: Path) -> dict | None:
    if not log.is_file():
        return None
    lines = [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(lines[-1]) if lines else None


def _session_root(manifest: dict) -> Path | None:
    sessions = manifest.get("sessions") or []
    if not sessions:
        return None
    hits = sorted((paths.data_dir() / "sessions").glob(f"*/{sessions[-1]}"))
    return hits[0] if hits else None


def _duration(seconds: float) -> str:
    seconds = int(max(seconds, 0))
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


def render(sample: dict) -> str:
    """Human-readable report: bars, rates, ETA, dispatch health, slow titles."""
    lines = [f"run {sample['run_id']}   {'FINISHED' if sample['finished'] else 'running'}   "
             f"titles {sample['pairs_done']}/{sample['pairs_total']}"]
    run_frac = sample["run_replayed"] / sample["run_eligible"] if sample["run_eligible"] else 0.0
    lines.append(f"  run      {bar(run_frac)}  {sample['run_replayed']:,}/{sample['run_eligible']:,} eligible pipelines")
    cur = sample.get("current")
    if cur:
        frac = cur["replayed"] / cur["eligible"] if cur["eligible"] else 0.0
        elapsed = sample["time"] - cur["started"] if cur["started"] else 0.0
        avg = cur["replayed"] / elapsed if elapsed > 0 else 0.0
        prev = sample.get("previous") or {}
        prev_cur = prev.get("current") or {}
        now_rate = None
        if prev_cur.get("game") == cur["game"] and sample["time"] > prev.get("time", 0):
            now_rate = (cur["replayed"] - prev_cur.get("replayed", 0)) / (sample["time"] - prev["time"])
        rate = now_rate if now_rate and now_rate > 0 else avg
        eta = (cur["eligible"] - cur["replayed"]) / rate if rate > 0 else float("nan")
        lines.append(f"  {cur['game']:<8} {bar(frac)}  {cur['replayed']:,}/{cur['eligible']:,}"
                     f"  elapsed {_duration(elapsed)}")
        lines.append(f"           rate now {now_rate if now_rate is not None else float('nan'):,.1f}/s"
                     f"   avg {avg:,.1f}/s   ETA {_duration(eta) if eta == eta else '?'}")
        busy, threads = cur.get("busy_children", -1), sample.get("threads", 0)
        if busy == SINGLE_PROCESS:
            health, busy = "single-process replay", threads
        elif busy >= threads:
            health = "OK"
        elif busy >= 0:
            health = f"IDLE CORES: {threads - busy} of {threads} children finished their range"
        else:
            health = "unknown"
        lines.append(f"           children busy {busy}/{threads}  [{health}]   timeouts {cur.get('timeouts', 0)}"
                     f"  crash-restarts {cur.get('crash_restarts', 0)}"
                     f"  abandoned ranges {cur.get('abandoned_ranges', 0)}")
    timings = sample.get("timings")
    if timings is not None and len(timings):
        lines.append("  finished titles   (rate vs median, SLOW < 0.5x; efficiency = compile time /"
                     " (threads x wall), < 50% = dispatch waste)")
        for _, t in timings.iterrows():
            flag = "  SLOW" if t.get("vs_median", 1) < 0.5 else ""
            eff = t.get("efficiency", float("nan"))
            waste = "  DISPATCH-WASTE" if eff == eff and eff < 0.5 else ""
            lines.append(f"    {t['game']:<18} {t['minutes']:7.1f} min  {t['replayed']:>10,}  "
                         f"{t['per_second']:8.1f}/s  {t.get('vs_median', float('nan')):5.2f}x"
                         f"  eff {eff:6.1%}{flag}{waste}")
    return "\n".join(lines)
