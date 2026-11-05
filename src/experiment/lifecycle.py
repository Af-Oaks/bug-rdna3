"""Data lifecycle of experiment runs: evaluate, archive, collapse duplicates, index.

Added 2026-10-10 at the user's direction: the local disk must keep 20 GB free,
and superseded runs held ~21 GB. Every run is first *evaluated*; only then is it
kept, archived or reduced, and every run stays listed in one master index.

Classes (one per run):

* ``rejected``      a gate failed or the run did not finish (`review.gate_failures`);
* ``ground_truth``  finished full-corpus run with no gate failure: valid to compare
                    against;
* ``iteration``     finished iteration batch (a budgeted sample of distinct
                    executables, `experiment.iteration`);
* ``duplicate``     same experiment, arms, mode and titles as a kept run, with every
                    per-title metric mean within `tolerance` of it.

Actions:

* ``keep_local``  the newest non-rejected run per (experiment, mode): current
                  analyses read it;
* ``archive``     pack results + sessions into `<archive_dir>/<exp>/<run>.tar.zst`,
                  verify it (listing, size, sha256), then remove the local bulk;
* ``drop_bulk``   duplicates: remove the local bulk without archiving (the user
                  authorised this for near-zero-deviation repeats, 2026-10-10).

Bulk is `observations.csv` plus each session's `stats/` tables. Manifests,
`review.jsonl`, `summary.*.csv`, session JSON and logs always stay. A session
shared by several runs is only reduced when none of them is kept local.
Nothing is changed unless `apply(..., dry_run=False)`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from core import paths
from experiment import results, review

#: Metrics summarised per (run, title, arm) in the master index.
METRICS = ("vopd", "valu", "instructions", "vgprs", "max_waves", "code_size",
           "inverse_throughput", "latency", "spilled_vgprs")
DEFAULT_TOLERANCE = 0.005          # 0.5% relative deviation on every per-title mean
BULK_SESSION_DIR = "stats"


@dataclass
class RunInfo:
    experiment: str
    run_id: str
    manifest: dict
    gate_failures: list[str]
    status: str
    mode: str
    sessions: list[Path] = field(default_factory=list)
    results_bytes: int = 0
    session_bytes: int = 0

    @property
    def key(self) -> str:
        return f"{self.experiment}/{self.run_id}"


def _bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _session_dir(session_id: str) -> Path | None:
    hits = sorted((paths.data_dir() / "sessions").glob(f"*/{session_id}"))
    return hits[0] if hits else None


def inventory() -> list[RunInfo]:
    """Every run under data/results with its status, mode, sessions and sizes."""
    infos = []
    for exp_dir in sorted(results.results_root().iterdir()) if results.results_root().is_dir() else []:
        if not exp_dir.is_dir():
            continue
        for run_dir in sorted(exp_dir.iterdir()):
            man_path = run_dir / "manifest.json"
            if not man_path.is_file():
                continue
            manifest = json.loads(man_path.read_text(encoding="utf-8"))
            status = review.status_of(exp_dir.name, run_dir.name)
            sessions = [s for s in (_session_dir(sid) for sid in manifest.get("sessions", [])) if s]
            infos.append(RunInfo(
                experiment=exp_dir.name, run_id=run_dir.name, manifest=manifest,
                gate_failures=status["gate_failures"], status=status["status"],
                mode=manifest.get("corpus_mode", "full"), sessions=sessions,
                results_bytes=_bytes(run_dir), session_bytes=sum(_bytes(s) for s in sessions)))
    return infos


def title_summary(info: RunInfo) -> pd.DataFrame:
    """Per (title, arm): executables, coverage and the mean/median of each metric."""
    rows = []
    for o in info.manifest.get("coverage", []):
        if o.get("status") != "ok" or not o.get("stats_csv"):
            continue
        row = {"experiment": info.experiment, "run_id": info.run_id, "game": o["game"],
               "arm": o["arm"], "pipeline_coverage": o.get("pipeline_coverage"),
               "eligible_coverage": o.get("eligible_coverage")}
        path = Path(o["stats_csv"])
        if path.is_file():
            df = pd.read_csv(path, usecols=lambda c: c in METRICS)
            row["executables"] = len(df)
            for m in METRICS:
                if m in df:
                    col = pd.to_numeric(df[m], errors="coerce")
                    row[f"{m}_mean"], row[f"{m}_median"] = col.mean(), col.median()
        rows.append(row)
    return pd.DataFrame(rows)


def deviation(a: pd.DataFrame, b: pd.DataFrame) -> tuple[float, int]:
    """Largest relative deviation of per-title metric means between two runs, and
    the number of (title, arm) pairs compared. inf when nothing is comparable."""
    if a.empty or b.empty:
        return float("inf"), 0
    means = [c for c in a.columns if c.endswith("_mean") and c in b.columns]
    j = a.merge(b, on=["game", "arm"], suffixes=("_a", "_b"))
    if j.empty or not means:
        return float("inf"), 0
    worst = 0.0
    for c in means:
        x, y = j[f"{c}_a"].astype(float), j[f"{c}_b"].astype(float)
        scale = x.abs().where(x.abs() > 1e-12, 1.0)
        worst = max(worst, float(((x - y).abs() / scale).max()))
    return worst, len(j)


def evaluate(infos: list[RunInfo], summaries: dict[str, pd.DataFrame],
             tolerance: float = DEFAULT_TOLERANCE) -> pd.DataFrame:
    """Class and planned action for every run, with the reason."""
    plan = {}
    for i in infos:
        finished = bool(i.manifest.get("finished_at"))
        if i.gate_failures or not finished:
            cls = "rejected"
        elif i.mode == "iteration":
            cls = "iteration"
        else:
            cls = "ground_truth"
        plan[i.key] = {"run": i.key, "experiment": i.experiment, "run_id": i.run_id, "mode": i.mode,
                       "class": cls, "action": "archive", "reason": "; ".join(i.gate_failures) or cls,
                       "duplicate_of": "", "deviation": None,
                       "results_gb": round(i.results_bytes / 1e9, 2),
                       "session_gb": round(i.session_bytes / 1e9, 2)}
    # Newest non-rejected run per (experiment, mode, set of titles) stays local: a
    # one-title re-run (007firstlight, 2026-10-09) must not displace the 22-title
    # census. Earlier good runs over the same titles and arms that match it within
    # tolerance are duplicates.
    groups: dict[tuple, list[RunInfo]] = {}
    for i in infos:
        if plan[i.key]["class"] != "rejected":
            titles = tuple(sorted(i.manifest.get("games", [])))
            groups.setdefault((i.experiment, i.mode, titles), []).append(i)
    for runs in groups.values():
        runs.sort(key=lambda r: r.run_id)
        newest = runs[-1]
        plan[newest.key]["action"] = "keep_local"
        plan[newest.key]["reason"] += "; newest of its experiment, mode and titles"
        for older in runs[:-1]:
            same_shape = (sorted(older.manifest.get("arms", [])) == sorted(newest.manifest.get("arms", []))
                          and sorted(older.manifest.get("games", [])) == sorted(newest.manifest.get("games", [])))
            dev, n = deviation(summaries.get(older.key, pd.DataFrame()),
                               summaries.get(newest.key, pd.DataFrame()))
            plan[older.key]["deviation"] = None if n == 0 else round(dev, 6)
            if same_shape and n and dev <= tolerance:
                plan[older.key].update(**{"class": "duplicate", "action": "drop_bulk",
                                          "duplicate_of": newest.key,
                                          "reason": f"max per-title deviation {dev:.4%} <= {tolerance:.2%}"})
    return pd.DataFrame(plan.values())


def _bulk_files(info: RunInfo) -> list[Path]:
    files = [results.run_dir(info.experiment, info.run_id) / "observations.csv"]
    for s in info.sessions:
        stats = s / BULK_SESSION_DIR
        if stats.is_dir():
            files += [p for p in stats.rglob("*") if p.is_file()]
    return [f for f in files if f.exists()]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def archive_run(info: RunInfo, archive_dir: Path) -> dict:
    """Pack the run's results and sessions into one verified .tar.zst."""
    data = paths.data_dir()
    dest = Path(archive_dir) / info.experiment / f"{info.run_id}.tar.zst"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(f"{dest} already exists; refusing to overwrite an archive")
    members = [str(results.run_dir(info.experiment, info.run_id).relative_to(data))]
    members += [str(s.relative_to(data)) for s in info.sessions]
    tmp = dest.with_suffix(".zst.partial")
    subprocess.run(["tar", "--zstd", "-cf", str(tmp), "-C", str(data), *members], check=True,
                   capture_output=True, timeout=6 * 3600)
    listing = subprocess.run(["tar", "--zstd", "-tf", str(tmp)], check=True, capture_output=True,
                             text=True, timeout=3600).stdout.splitlines()
    missing = [m for m in members if not any(line.startswith(m) for line in listing)]
    if missing:
        tmp.unlink()
        raise RuntimeError(f"archive of {info.key} is missing {missing}")
    tmp.replace(dest)
    return {"archive_path": str(dest), "archive_bytes": dest.stat().st_size,
            "archive_sha256": _sha256(dest), "archive_entries": len(listing)}


def prior_archive(info: RunInfo) -> dict | None:
    """The run's earlier archive when its LIFECYCLE.json names one that still exists with the
    recorded sha256 and lists its entries; None otherwise. A second `apply` (2026-11-05) re-planned
    runs archived on 2026-10-10 and stopped on `archive_run`'s refusal to overwrite."""
    note = results.run_dir(info.experiment, info.run_id) / "LIFECYCLE.json"
    if not note.exists():
        return None
    rec = json.loads(note.read_text(encoding="utf-8"))
    path = Path(rec.get("archive_path") or "")
    if not rec.get("archive_path") or not path.is_file() or _sha256(path) != rec.get("archive_sha256"):
        return None
    listing = subprocess.run(["tar", "--zstd", "-tf", str(path)], check=True, capture_output=True,
                             text=True, timeout=3600).stdout.splitlines()
    return {"archive_path": str(path), "archive_bytes": path.stat().st_size,
            "archive_sha256": rec["archive_sha256"], "archive_entries": len(listing),
            "listing": {line.rstrip("/") for line in listing}}


def apply(plan: pd.DataFrame, infos: list[RunInfo], archive_dir: Path,
          dry_run: bool = True) -> pd.DataFrame:
    """Carry out the plan. Returns one row per run with what was (or would be) done."""
    by_key = {i.key: i for i in infos}
    kept_sessions = {s for i in infos if plan.set_index("run").loc[i.key, "action"] == "keep_local"
                     for s in i.sessions}
    done = []
    for row in plan.to_dict("records"):
        info = by_key[row["run"]]
        record = {**row, "bulk_removed_gb": 0.0, "archive_path": "", "archive_sha256": ""}
        if row["action"] in ("archive", "drop_bulk"):
            bulk = [f for f in _bulk_files(info)
                    if not any(s in f.parents for s in kept_sessions)]
            record["bulk_removed_gb"] = round(sum(f.stat().st_size for f in bulk) / 1e9, 2)
            if not dry_run:
                if row["action"] == "archive":
                    prior = prior_archive(info)
                    if prior:
                        # only bulk the verified archive holds may go; anything newer stays
                        data = paths.data_dir()
                        listing = prior.pop("listing")
                        made = Path(prior["archive_path"]).stat().st_mtime_ns
                        bulk = [f for f in bulk if str(f.relative_to(data)) in listing
                                and f.stat().st_mtime_ns <= made]
                        record["bulk_removed_gb"] = round(sum(f.stat().st_size for f in bulk) / 1e9, 2)
                        record.update(prior)
                    else:
                        record.update(archive_run(info, archive_dir))
                for f in bulk:
                    f.unlink()
                note = results.run_dir(info.experiment, info.run_id) / "LIFECYCLE.json"
                note.write_text(json.dumps({k: record[k] for k in (
                    "class", "action", "reason", "duplicate_of", "archive_path", "archive_sha256",
                    "bulk_removed_gb")}, indent=2) + "\n", encoding="utf-8")
        done.append(record)
    return pd.DataFrame(done)


def master_index(plan_done: pd.DataFrame, summaries: dict[str, pd.DataFrame], out_dir: Path) -> Path:
    """Write master.csv (one row per run x title x arm) and a per-experiment SVG chart."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for row in plan_done.to_dict("records"):
        s = summaries.get(row["run"], pd.DataFrame())
        base = {k: row.get(k) for k in ("experiment", "run_id", "mode", "class", "action", "duplicate_of",
                                         "archive_path", "results_gb", "session_gb")}
        base["bulk_path"] = str(results.run_dir(row["experiment"], row["run_id"]))
        frames.append(s.assign(**base) if len(s) else pd.DataFrame([base]))
    master = pd.concat(frames, ignore_index=True)
    path = out_dir / "master.csv"
    master.to_csv(path, index=False)
    for exp, part in master.groupby("experiment"):
        _svg_chart(part, out_dir / f"{exp}.svg", exp)
    return path


def _svg_chart(df: pd.DataFrame, path: Path, title: str, metric: str = "valu_mean") -> None:
    """Horizontal bars of a metric per (run, title, arm): a dependency-free overview."""
    if metric not in df or df[metric].dropna().empty:
        return
    d = df.dropna(subset=[metric]).sort_values(["game", "run_id", "arm"])
    vmax = float(d[metric].max()) or 1.0
    h, w, left = 14, 760, 330
    rows = []
    for k, r in enumerate(d.itertuples()):
        y = 30 + k * h
        bw = (w - left - 60) * float(getattr(r, metric)) / vmax
        rows.append(f'<text x="4" y="{y + 10}" font-size="10">{r.game} · {r.arm} · {r.run_id}</text>'
                    f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="{h - 3}" fill="#4c78a8"/>'
                    f'<text x="{left + bw + 4:.1f}" y="{y + 10}" font-size="10">{getattr(r, metric):.1f}</text>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{40 + len(d) * h}">'
           f'<text x="4" y="16" font-size="13" font-weight="bold">{title}: {metric} per title, arm and run</text>'
           + "".join(rows) + "</svg>")
    path.write_text(svg, encoding="utf-8")


def archive_dir_default() -> Path:
    """`[paths] archive_dir` in tcc.toml (default /mnt/SataSSD/tcc-archive)."""
    from core import config
    return config.load_tcc_config().paths.archive_dir


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1024**3
