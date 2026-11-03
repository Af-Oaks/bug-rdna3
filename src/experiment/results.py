"""The append-only, long-format results store.

Two decisions are encoded here and both were made against the way the repo
worked before 2026-09-02.

**Long format, not wide.** A per-session wide CSV (one column per metric) can
express "these two tables differ". It cannot express "group the wave64 fraction
by cohort and api across 18 games and 5 arms", which is what the corpus census
actually asks. So a row here is one *observation*:

    (experiment, run_id, game, arm, pipeline_hash, stage, metric, value)

Wide tables are a view over this, never the storage.

**Versioned and append-only.** `data/` is gitignored in full, so before this
module no measurement was under version control and any number could change
between two readings with nothing detecting it. `data/results/` is exempted from
the ignore. Re-running an experiment writes a NEW run_id; nothing is ever
overwritten, so a result that moves leaves both versions on disk and in git.

The run manifest beside each file carries what makes the numbers re-checkable
later: the Mesa commit, the compiler revision, the session, and the arms with
the environment each one actually received.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from analysis.stats import read_stats_table
from core import paths, util
from core.errors import TccError

# 2: definition_committed/exploratory replaced by definition_identity (2026-10-05).
SCHEMA_VERSION = 2
COLUMNS = ["experiment", "run_id", "game", "arm", "pipeline_hash", "stage",
           "subgroup_size", "provenance", "metric", "value"]
# Carried on every observation rather than stored as metrics of their own.
# VOPD read without the wave size is unreadable (dual-issue is wave32-only), and
# a `steam_precache` pipeline was never proven to have been compiled here.
COVARIATES = ("subgroup_size", "provenance", "format_remapped")


class ResultsError(TccError):
    pass


def results_root() -> Path:
    return paths.data_dir() / "results"


def run_dir(experiment_id: str, run_id: str) -> Path:
    return results_root() / experiment_id / run_id


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def mesa_commit() -> str:
    """The pinned compiler tree. ACO pass order is not ABI -- a Mesa bump can
    move schedule_vopd relative to register allocation and silently invalidate
    the structural claim this project rests on. Every result records which tree
    produced it."""
    mesa = paths.repo_root() / "lib" / "mesa"
    if not (mesa / ".git").exists():
        return "unknown"
    try:
        out = subprocess.run(["git", "-C", str(mesa), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=15)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


@dataclass
class RunManifest:
    schema_version: int
    experiment: str
    run_id: str
    started_at: str
    finished_at: str = ""
    mesa_commit: str = ""
    compiler_rev: str = ""
    definition_identity: dict = field(default_factory=dict)
    replayer: dict = field(default_factory=dict)
    replay_device: dict = field(default_factory=dict)
    corpus_mode: str = "full"                         # full | iteration
    replay_options: dict = field(default_factory=dict)
    hypothesis: str = ""
    primary_metric: str = ""
    acceptance: str = ""
    arms: list[str] = field(default_factory=list)
    games: list[str] = field(default_factory=list)
    bite_checks: list[dict] = field(default_factory=list)
    null_check: dict = field(default_factory=dict)
    join_report: list[dict] = field(default_factory=list)
    coverage: list[dict] = field(default_factory=list)
    sessions: list[str] = field(default_factory=list)
    resumes: list[str] = field(default_factory=list)       # timestamps of `--resume` restarts
    pending_append: list[str] = field(default_factory=list)  # [game, arm] while rows are being appended
    notes: str = ""

    def save(self, path: Path) -> None:
        util.write_json(path, asdict(self))


def melt_stats(df: pd.DataFrame, experiment: str, run_id: str, game: str, arm: str,
               metrics: list[str]) -> pd.DataFrame:
    """Wide stats table -> long observations.

    `subgroup_size` and `provenance` ride along on every row rather than being
    metrics of their own. They are the two covariates every reader needs in
    hand: VOPD exists only on wave32, so any VOPD number read without the wave
    size is unreadable; and a `steam_precache` pipeline was never proven to have
    been compiled on this machine.
    """
    keep = ["pipeline_hash", "stage"]
    for optional in COVARIATES:
        if optional in df.columns:
            keep.append(optional)

    # A covariate is carried on EVERY row, so listing it as a metric too would
    # duplicate the column and, more importantly, would make it available only
    # on its own rows -- exactly when a reader needs it attached to the VOPD row
    # instead. Covariates win; requesting one as a metric is not an error.
    present = [m for m in metrics if m in df.columns and m not in keep]
    missing = [m for m in metrics if m not in df.columns]
    if not present:
        raise ResultsError(
            f"{game}/{arm}: none of the requested metrics {metrics} exist in the stats table. "
            f"Columns present: {sorted(df.columns)}")
    long = df[keep + present].melt(id_vars=keep, value_vars=present,
                                   var_name="metric", value_name="value")
    long.insert(0, "arm", arm)
    long.insert(0, "game", game)
    long.insert(0, "run_id", run_id)
    long.insert(0, "experiment", experiment)
    for optional in COVARIATES:
        if optional not in long.columns:
            long[optional] = pd.NA
    if missing:
        # Not fatal, but never silent: a metric that vanished from the driver's
        # output between runs would otherwise just stop appearing in the store.
        long.attrs["missing_metrics"] = missing
    return long[COLUMNS]


def append(experiment_id: str, run_id: str, frame: pd.DataFrame) -> Path:
    """Append observations to this run's observations.csv.

    Append rather than write: a sweep over 18 games writes as it goes, so a run
    that dies at game 12 still leaves 11 games of usable, provenance-carrying
    data instead of nothing.
    """
    out = run_dir(experiment_id, run_id) / "observations.csv"
    util.ensure_dir(out.parent)
    frame.to_csv(out, mode="a", header=not out.exists(), index=False)
    return out


def load_run(experiment_id: str, run_id: str) -> pd.DataFrame:
    path = run_dir(experiment_id, run_id) / "observations.csv"
    if not path.is_file():
        raise ResultsError(f"No observations at {path}")
    return read_stats_table(path)


def list_runs(experiment_id: str | None = None) -> list[tuple[str, str]]:
    root = results_root()
    if not root.is_dir():
        return []
    out: list[tuple[str, str]] = []
    exps = [root / experiment_id] if experiment_id else sorted(p for p in root.iterdir() if p.is_dir())
    for e in exps:
        if not e.is_dir():
            continue
        for r in sorted(p for p in e.iterdir() if p.is_dir()):
            if (r / "observations.csv").is_file():
                out.append((e.name, r.name))
    return out


def drop_rows(experiment_id: str, run_id: str, game: str, arm: str,
              chunksize: int = 2_000_000) -> int:
    """Remove one (game, arm)'s rows from observations.csv; returns rows removed.

    Only for resuming a run that died while appending those rows. Streams the
    file in chunks (A1.1's is ~6 GB) into a sibling and replaces it atomically.
    """
    path = run_dir(experiment_id, run_id) / "observations.csv"
    if not path.is_file():
        return 0
    tmp = path.with_suffix(".csv.resume-tmp")
    removed, first = 0, True
    for chunk in pd.read_csv(path, dtype=str, keep_default_na=False, chunksize=chunksize):
        keep = ~((chunk["game"] == game) & (chunk["arm"] == arm))
        removed += int((~keep).sum())
        chunk[keep].to_csv(tmp, mode="w" if first else "a", header=first, index=False)
        first = False
    if first:                       # header-only file: nothing to rewrite
        return 0
    tmp.replace(path)
    return removed


def load_manifest(experiment_id: str, run_id: str) -> dict:
    path = run_dir(experiment_id, run_id) / "manifest.json"
    if not path.is_file():
        raise ResultsError(f"No manifest at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# reading across the store
# ---------------------------------------------------------------------------


def pivot_arms(long: pd.DataFrame, metric: str) -> pd.DataFrame:
    """One row per (game, pipeline_hash, stage), one column per arm.

    This is the join, and it is where the join-key rule bites: the key is
    (game, pipeline_hash, stage), never the shader `Hash`, because the shader
    hash changes when the ablation changes the code and joining on it keeps
    only the stages the ablation did not affect.
    """
    sub = long[long["metric"] == metric]
    if sub.empty:
        raise ResultsError(f"metric {metric!r} not present in these observations")
    return sub.pivot_table(index=["game", "pipeline_hash", "stage"],
                           columns="arm", values="value", aggfunc="first").reset_index()


def group_summary(long: pd.DataFrame, metric: str, by: list[str],
                  game_meta: dict[str, dict[str, str]] | None = None) -> pd.DataFrame:
    """Aggregate one metric per arm, grouped by any game attribute.

    `game_meta` maps slug -> {"cohort": ..., "api": ...}. It is attached here
    rather than stored on every row because it is metadata about the *game*, not
    about the observation, and because it changes (several games still carry
    api="unknown") -- freezing it into millions of rows would freeze a value
    that is expected to be corrected.
    """
    sub = long[long["metric"] == metric].copy()
    if sub.empty:
        raise ResultsError(f"metric {metric!r} not present in these observations")
    if game_meta:
        games = sub["game"].unique()
        for attr in ("cohort", "api"):
            lookup = {g: (game_meta.get(g) or {}).get(attr, "unknown") for g in games}
            sub[attr] = sub["game"].map(lookup)
    for col in by:
        if col not in sub.columns:
            raise ResultsError(f"cannot group by {col!r}: not a column of the observations")
    sub["_nonzero"] = (sub["value"] > 0).astype("int64")
    agg = sub.groupby([*by, "arm"]).agg(
        n=("value", "count"), total=("value", "sum"), mean=("value", "mean"),
        median=("value", "median"), nonzero=("_nonzero", "sum"),
    ).reset_index()
    agg["nonzero_pct"] = (agg["nonzero"] / agg["n"] * 100).round(2)
    return agg


class ValueAccumulator:
    """Metric values gathered as numpy arrays during a sweep, summarised at the end.

    Added 2026-10-07. The runner used to re-read the whole observations.csv after
    a sweep to build per-metric summaries; at full coverage A1.1 writes tens of
    millions of long-format rows (several GB of text), and loading them back into
    pandas as Python strings dominated the end of the run and risked running out
    of memory. Values are kept instead as float64 arrays per (metric, game, arm),
    a few hundred MB at most, and the summary is computed with numpy's NaN-aware
    reductions. Output columns match `group_summary`.
    """

    def __init__(self) -> None:
        self._parts: dict[tuple[str, str, str], list[np.ndarray]] = {}

    def add(self, game: str, arm: str, long: pd.DataFrame) -> None:
        for metric, sub in long.groupby("metric", sort=False):
            values = pd.to_numeric(sub["value"], errors="coerce").to_numpy(dtype=np.float64)
            self._parts.setdefault((str(metric), game, arm), []).append(values)

    def metrics(self) -> list[str]:
        return sorted({m for m, _, _ in self._parts})

    def summary(self, metric: str,
                game_meta: dict[str, dict[str, str]] | None = None) -> pd.DataFrame:
        """count / total / mean / median / nonzero per (cohort, api, arm)."""
        game_meta = game_meta or {}
        groups: dict[tuple[str, str, str], list[np.ndarray]] = {}
        for (m, game, arm), arrays in self._parts.items():
            if m != metric:
                continue
            meta = game_meta.get(game) or {}
            key = (meta.get("cohort", "unknown"), meta.get("api", "unknown"), arm)
            groups.setdefault(key, []).extend(arrays)
        if not groups:
            raise ResultsError(f"metric {metric!r} not present in these observations")
        rows = []
        for (cohort, api, arm), arrays in sorted(groups.items()):
            v = np.concatenate(arrays)
            finite = v[~np.isnan(v)]
            n = int(finite.size)
            rows.append({"cohort": cohort, "api": api, "arm": arm, "n": n,
                         "total": float(finite.sum()) if n else 0.0,
                         "mean": float(finite.mean()) if n else float("nan"),
                         "median": float(np.median(finite)) if n else float("nan"),
                         "nonzero": int((finite > 0).sum())})
        out = pd.DataFrame(rows)
        out["nonzero_pct"] = (out["nonzero"] / out["n"].where(out["n"] > 0) * 100).round(2)
        return out
