"""Execute a pre-registered experiment, in the order the gates demand.

The order is the whole design, so it is worth stating before the code:

    1. identity          -- hash the definition and every arm profile it runs under
    2. bite check        -- does each arm actually change the emitted code?
    3. null check        -- does the control compared against ITSELF come out zero?
    4. the sweep         -- every (game, arm), each replay through run_recorded
    5. join check        -- did the arms actually join, or did the sample shrink?
    6. report            -- against the criteria written before the run

Each gate exists because its absence already cost this project something:

  * Two of six profiles were silently inert -- `RADV_DEBUG=novopd` names a token
    that exists nowhere in Mesa, and parse_debug_string ignores unknown tokens
    without a warning. Their null results would have read as "this pass does not
    matter". Gate 2 is that rule made executable.
  * The M1 and M3 null verdicts are what license trusting any later non-zero.
    They were run by hand, once. Gate 3 runs the same check every time.
  * Joining an ablation on the shader `Hash` kept 13 of 300 stages -- a 96%
    silent sample loss that looks like a clean result. Gate 5 refuses a join
    below a declared floor rather than reporting the survivors.

Nothing here talks to the GPU directly: every replay goes through
analysis.stats.run_profile -> foz.replay_stats -> provenance.run_recorded, so
each one carries the environment the child actually received. That is the only
machine-checkable record of which compiler produced a number.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from analysis import stats as stats_mod
from core import config
from core.errors import TccError
from core.session import Session
from experiment import iteration as iteration_mod
from experiment import registry, results
from shader_extractor import foz as foz_mod
from shader_extractor import fozgraph

# The pilot replay used for the bite and null gates. Small enough to be cheap,
# large enough that a pass which fires on a minority of shaders still shows up.
PILOT_PIPELINE_LIMIT = 400


class RunnerError(TccError):
    pass


@dataclass
class ArmOutcome:
    game: str
    arm: str
    rows: int = 0
    stats_csv: str = ""
    status: str = "ok"      # ok | failed | skipped
    detail: str = ""
    payload_pipelines: int = 0
    replayed_pipelines: int = 0
    pipeline_coverage: float = 0.0          # raw: replayed / every payload pipeline
    eligible_pipelines: int = 0
    eligible_replayed: int = 0
    eligible_coverage: float = 0.0          # gated: replayed / buildable on this device
    ineligible: dict = field(default_factory=dict)   # reason -> pipelines (fozgraph)
    coverage_status: str = ""   # pass | fail, judged on eligible_coverage


@dataclass
class SweepReport:
    experiment: str
    run_id: str
    manifest_path: str = ""
    observations_path: str = ""
    outcomes: list[ArmOutcome] = field(default_factory=list)
    bite_checks: list[dict] = field(default_factory=list)
    null_check: dict = field(default_factory=dict)
    join_report: list[dict] = field(default_factory=list)
    aborted: str = ""

    def ok(self) -> bool:
        return not self.aborted and any(o.status == "ok" for o in self.outcomes)


# ---------------------------------------------------------------------------
# gates
# ---------------------------------------------------------------------------


def _fraction(series: pd.Series, change: str, other: pd.Series | None = None) -> float:
    if change == "zero":
        return float((series == 0).mean())
    if change == "nonzero":
        return float((series > 0).mean())
    if change == "differs":
        if other is None:
            raise RunnerError("change='differs' needs a baseline series")
        return float((series != other).mean())
    raise RunnerError(f"unknown change kind {change!r}")


def check_bite(session: Session, arm: str, foz_path: Path | None = None,
               cfg: config.TccConfig | None = None) -> dict:
    """Gate 2. Replay a pilot under `arm` and its declared baseline and assert
    the profile changed what it claims to change.

    Returns a verdict dict rather than raising, so the caller can report every
    arm's status in one place instead of stopping at the first bad one.
    """
    spec = registry.load_bite_spec(arm)
    if spec is None:
        return {"arm": arm, "status": "unaudited",
                "detail": "profile declares no [bite] block; "
                          "REPOCONTEXT forbids trusting a null from an unaudited profile"}
    try:
        base_csv = stats_mod.run_profile(session, spec.baseline, label=f"bite-base-{arm}",
                                         foz_path=foz_path, cfg=cfg)
        arm_csv = stats_mod.run_profile(session, arm, label=f"bite-arm-{arm}",
                                        foz_path=foz_path, cfg=cfg)
    except TccError as exc:
        return {"arm": arm, "status": "error", "detail": str(exc)}

    a = stats_mod.read_stats_table(base_csv)
    b = stats_mod.read_stats_table(arm_csv)
    if spec.metric not in b.columns:
        return {"arm": arm, "status": "error",
                "detail": f"metric {spec.metric!r} is not a column of the stats table"}

    key = registry.DEFAULT_JOIN_KEY
    merged = (a.groupby(key, as_index=False).first()
              .merge(b.groupby(key, as_index=False).first(), on=key, suffixes=("_a", "_b")))
    if merged.empty:
        return {"arm": arm, "status": "error", "detail": "bite pilot produced no joined rows"}

    frac = _fraction(merged[f"{spec.metric}_b"], spec.change,
                     merged.get(f"{spec.metric}_a"))
    verdict = {
        "arm": arm,
        "status": "pass" if frac >= spec.min_fraction else "fail",
        "baseline": spec.baseline,
        "metric": spec.metric,
        "change": spec.change,
        "observed_fraction": round(frac, 4),
        "required_fraction": spec.min_fraction,
        "joined_rows": len(merged),
        "detail": spec.note,
    }

    # A check that cannot fail proves nothing, and that is precisely the shape of
    # the bug this gate exists for: `RADV_DEBUG=novopd` was inert, and on wave64
    # content -- where the driver emits no VOPD at all -- "VOPD is zero" holds
    # whether or not the knob works. So for the absolute assertions, require that
    # the BASELINE does not already satisfy them.
    if spec.change in ("zero", "nonzero"):
        base_frac = _fraction(merged[f"{spec.metric}_a"], spec.change)
        verdict["baseline_fraction"] = round(base_frac, 4)
        if base_frac >= spec.min_fraction:
            verdict["status"] = "vacuous"
            verdict["detail"] = (
                f"baseline {spec.baseline!r} already satisfies "
                f"'{spec.metric} {spec.change}' on {base_frac:.1%} of stages, so this "
                "assertion cannot tell a working knob from a broken one. "
                "Pick a baseline where the metric moves.")
    return verdict


def check_null(session: Session, control: str, foz_path: Path | None = None,
               cfg: config.TccConfig | None = None) -> dict:
    """Gate 3. The control replayed twice against itself must produce zero delta
    on every shared numeric column.

    This is not a formality. It proves capture -> replay -> parse -> join ->
    aggregate is sound *on this machine, today* before any ablation delta is
    believed. A non-zero here is a harness fault, and every number after it in
    the same run would inherit it.
    """
    from analysis import compare as compare_mod

    a_csv = stats_mod.run_profile(session, control, label="null-a", foz_path=foz_path, cfg=cfg)
    b_csv = stats_mod.run_profile(session, control, label="null-b", foz_path=foz_path, cfg=cfg)
    payload = compare_mod.compare_frames(stats_mod.read_stats_table(a_csv), stats_mod.read_stats_table(b_csv))
    moved = [m["metric"] for m in payload.get("metrics", [])
             if float(m.get("total_delta", 0.0)) != 0.0]
    return {
        "control": control,
        "status": "pass" if not moved else "fail",
        "rows_joined": payload.get("rows_joined", 0),
        "metrics_moved": moved,
        "verdict": payload.get("verdict", ""),
    }


# ---------------------------------------------------------------------------
# the sweep
# ---------------------------------------------------------------------------


def _game_meta() -> dict[str, dict[str, str]]:
    meta: dict[str, dict[str, str]] = {}
    for slug in config.list_games():
        try:
            gc = config.load_game_config(slug)
        except config.ConfigError:
            continue
        meta[slug] = {"cohort": gc.game.cohort or "unclassified",
                      "api": gc.game.api or "unknown"}
    return meta


def _join_slice(long: pd.DataFrame, exp: registry.Experiment) -> pd.DataFrame:
    """The rows `_join_report` needs from one (game, arm): the primary metric only."""
    metric = exp.acceptance.primary_metric
    if metric not in set(long["metric"]):
        metric = sorted(set(long["metric"]))[0]
    return long.loc[long["metric"] == metric, ["game", "arm", "pipeline_hash", "stage",
                                               "metric", "value"]]


def _join_report(long: pd.DataFrame, exp: registry.Experiment) -> list[dict]:
    """Gate 5. Per game, how many stages survived the join across all arms?

    Reported per game rather than pooled, because one game failing to join is a
    corpus problem and every game failing to join is a harness problem, and the
    pooled number cannot tell them apart.
    """
    out: list[dict] = []
    metric = exp.acceptance.primary_metric
    if metric not in set(long["metric"]):
        metric = sorted(set(long["metric"]))[0]
    for game, sub in long[long["metric"] == metric].groupby("game"):
        wide = sub.pivot_table(index=["pipeline_hash", "stage"], columns="arm",
                               values="value", aggfunc="first")
        arms_present = [a for a in exp.resolved_arms() if a in wide.columns]
        if not arms_present:
            continue
        complete = int(wide[arms_present].notna().all(axis=1).sum())
        total = len(wide)
        rate = (complete / total) if total else 0.0
        out.append({
            "game": game, "metric": metric, "arms": arms_present,
            "stages_any_arm": total, "stages_all_arms": complete,
            "join_rate": round(rate, 4),
            "status": "pass" if rate >= exp.min_join_rate else "fail",
        })
    return out


def _measure_coverage(outcome: ArmOutcome, df: pd.DataFrame, payload: set[str],
                      eligible: set[str], floor: float) -> None:
    """Replayed pipelines over replayable ones, for one (game, arm).

    The join gate cannot see this: it compares arms with each other, and every arm
    loses the same pipelines when the replayer drops them.

    Two ratios are recorded. Raw coverage divides by every pipeline with a payload.
    The gate divides by the pipelines this device can build at all
    (`fozgraph.eligibility`): cs2 holds 723k pipelines whose libraries are absent
    or that need a D24 depth format RDNA3 does not have, and no replayer fix can
    recover those. Raw coverage stays in the manifest so the difference is visible.
    """
    replayed = pd.Series(foz_mod.normalize_hash_series(df["pipeline_hash"]).unique())
    hit = int(replayed.isin(payload).sum()) if payload else len(replayed)
    outcome.payload_pipelines = len(payload)
    outcome.replayed_pipelines = hit
    outcome.pipeline_coverage = round(hit / len(payload), 4) if payload else 0.0
    eligible_hit = int(replayed.isin(eligible).sum())
    outcome.eligible_pipelines = len(eligible)
    outcome.eligible_replayed = eligible_hit
    outcome.eligible_coverage = round(eligible_hit / len(eligible), 4) if eligible else 0.0
    outcome.coverage_status = "pass" if eligible and outcome.eligible_coverage >= floor else "fail"


def _replayable(foz_path: Path | None, limits: fozgraph.DeviceLimits
                ) -> tuple[set[str], set[str], dict, set[str]]:
    """(payload pipelines, device-eligible pipelines, ineligible counts by reason,
    pipelines whose depth format the replay remaps)."""
    if foz_path is None:
        return set(), set(), {}, set()
    payload = foz_mod.payload_pipeline_hashes(foz_path)
    table = fozgraph.eligibility(foz_path, limits)
    # Eligible is a subset of payload by construction; the intersection only
    # guards against the two readers ever disagreeing about a hash's spelling.
    eligible = set(table.loc[table["reason"] == "", "pipeline_hash"]) & payload
    remapped = set(table.loc[table["format_remapped"], "pipeline_hash"]) if limits.remapped else set()
    return payload, eligible, fozgraph.summarize(table)["ineligible"], remapped



def posthoc_coverage(manifest: dict, foz_for_game, limits: fozgraph.DeviceLimits) -> list[dict]:
    """Device-eligible coverage of an already recorded run, read-only.

    For runs recorded before the gate divided by eligible pipelines. It reads each
    outcome's tidy stats table and the corpus's eligibility table; it writes
    nothing and changes no status. A manifest's gate is what that run was judged
    by -- this is evidence for a reviewer, not a re-judgement.
    """
    rows = []
    for outcome in manifest.get("coverage", []):
        game, csv = outcome.get("game"), outcome.get("stats_csv")
        foz_path = foz_for_game(game) if foz_for_game else None
        if outcome.get("status") != "ok" or not csv or foz_path is None:
            continue
        table = fozgraph.eligibility(foz_path, limits)
        replayed = foz_mod.normalize_hash_series(
            pd.read_csv(csv, usecols=["pipeline_hash"], dtype=str, keep_default_na=False)
            ["pipeline_hash"]).unique()
        hit = table["pipeline_hash"].isin(set(replayed))
        eligible = table["reason"] == ""
        rows.append({
            "game": game, "arm": outcome.get("arm"),
            "recorded_status": outcome.get("coverage_status", ""),
            "raw": round(float(hit.mean()), 4) if len(table) else 0.0,
            "eligible_replayed": int((hit & eligible).sum()), "eligible": int(eligible.sum()),
            "eligible_coverage": round(float((hit & eligible).sum() / eligible.sum()), 4)
                                 if eligible.any() else 0.0,
            "ineligible": fozgraph.summarize(table)["ineligible"],
        })
    return rows


class ResumeError(RunnerError):
    """A run that cannot be continued without mixing two measurement setups."""


def _resume_state(previous: dict, manifest: results.RunManifest, report: SweepReport,
                  session: Session, games: list[str],
                  exp: registry.Experiment) -> dict[tuple[str, str], ArmOutcome]:
    """Validate that `previous` can be continued here, and restore its state.

    Refuses when anything that defines the measurement differs: replayer binary,
    Mesa tree, definition and profile hashes, device limits, games or arms, or
    the session. Restores the passed bite/null gates and returns the completed
    (game, arm) outcomes. A crash inside an append leaves `pending_append`; those
    rows are removed before that pair is replayed again.
    """
    if previous.get("finished_at"):
        raise ResumeError(f"run {previous['run_id']} already finished; start a new run")
    checks = {
        "replayer binary": (previous.get("replayer", {}).get("sha256"), manifest.replayer.get("sha256")),
        "Mesa commit": (previous.get("mesa_commit"), manifest.mesa_commit),
        "definition and profiles": (previous.get("definition_identity", {}).get("sha256"),
                                    manifest.definition_identity.get("sha256")),
        "device limits": (previous.get("replay_device"), manifest.replay_device),
        "corpus mode": (previous.get("corpus_mode", "full"), manifest.corpus_mode),
        "replay options": (previous.get("replay_options", {}), manifest.replay_options),
        "arms": (previous.get("arms"), manifest.arms),
        "games": (previous.get("games"), games),
        "session": ((previous.get("sessions") or [None])[-1], session.session_id),
    }
    changed = [name for name, (old, new) in checks.items() if old != new]
    if changed:
        raise ResumeError(f"cannot resume {previous['run_id']}: {', '.join(changed)} changed "
                          "since it started; start a new run")
    bites = previous.get("bite_checks", [])
    null = previous.get("null_check") or {}
    if any(b.get("status") != "pass" for b in bites) or null.get("status") == "fail":
        raise ResumeError(f"run {previous['run_id']} stopped at a failed gate; nothing to resume")
    # A run interrupted before its gates finished has nothing valid to continue.
    gated_arms = {a for a in exp.resolved_arms() if a != exp.control}
    if {b.get("arm") for b in bites} != gated_arms or (exp.null_arm and null.get("status") != "pass"):
        raise ResumeError(f"run {previous['run_id']} was interrupted before its bite/null gates "
                          "completed; start a new run")
    pending = previous.get("pending_append") or []
    if pending:
        removed = results.drop_rows(manifest.experiment, manifest.run_id, *pending)
        session.add_note(f"resume {manifest.run_id}: removed {removed} partial rows of {pending}")
    report.bite_checks, report.null_check = bites, null
    manifest.started_at = previous.get("started_at", manifest.started_at)
    manifest.resumes = [*previous.get("resumes", []),
                        datetime.now(UTC).replace(microsecond=0).isoformat()]
    fields = set(ArmOutcome.__dataclass_fields__)
    done: dict[tuple[str, str], ArmOutcome] = {}
    for raw in previous.get("coverage", []):
        if list(pending) == [raw.get("game"), raw.get("arm")]:
            continue
        if raw.get("status") == "ok" and not Path(raw.get("stats_csv", "")).is_file():
            continue          # its table is gone; replay it rather than trust a manifest line
        done[(raw["game"], raw["arm"])] = ArmOutcome(**{k: v for k, v in raw.items() if k in fields})
    return done


def _fresh_label(session: Session, label: str) -> str:
    """`label`, or `label.rN` when an interrupted attempt left output under it.

    `replay_stats` refuses to merge stale fragments, by design; a retry therefore
    writes under a new name instead of deleting the old attempt's evidence.
    """
    stats_dir = session.subdir("stats")
    candidate, n = label, 1
    while any(stats_dir.glob(f"_raw.{candidate}.csv*")):
        n += 1
        candidate = f"{label}.r{n}"
    return candidate


def run(
    exp: registry.Experiment,
    session: Session,
    run_id: str | None = None,
    skip_bite: bool = False,
    skip_null: bool = False,
    allow_unaudited: bool = False,
    games: list[str] | None = None,
    foz_for_game=None,
    cfg: config.TccConfig | None = None,
    resume: str | None = None,
    iteration: bool = False,
) -> SweepReport:
    """Execute `exp`, writing observations and a manifest under data/results/.

    `foz_for_game` is a callable slug -> Path|None; the default resolves through
    foz.resolve_foz, which prefers the merged corpus. It is injectable so a
    synthetic microbenchmark database can be swept by the same code path -- the
    design that lets Arm 2's authored shaders reuse all of Arm 1's instruments.

    `resume` continues an unfinished run with that id (see `_resume_state`): same
    session, same passed gates, completed (game, arm) pairs kept, the rest
    replayed. This machine has twice been shut down during a ten-hour census.
    """
    cfg = cfg or config.load_tcc_config()
    previous = results.load_manifest(exp.id, resume) if resume else None
    run_id = resume or run_id or results.new_run_id()
    report = SweepReport(experiment=exp.id, run_id=run_id)

    from benchmark import ledger as ledger_mod

    manifest = results.RunManifest(
        schema_version=results.SCHEMA_VERSION,
        experiment=exp.id,
        run_id=run_id,
        started_at=datetime.now(UTC).replace(microsecond=0).isoformat(),
        mesa_commit=results.mesa_commit(),
        compiler_rev=ledger_mod.compiler_rev(),
        definition_identity=registry.definition_identity(exp),
        replayer=foz_mod.replayer_identity(),
        hypothesis=exp.hypothesis,
        primary_metric=exp.acceptance.primary_metric,
        acceptance=exp.acceptance.criteria,
        arms=exp.resolved_arms(),
        games=games or exp.resolved_games(),
        sessions=[session.session_id],
        notes=exp.notes,
    )
    out_dir = results.run_dir(exp.id, run_id)
    manifest_path = out_dir / "manifest.json"

    def _flush(finished: bool = False) -> None:
        if finished:
            manifest.finished_at = datetime.now(UTC).replace(microsecond=0).isoformat()
        manifest.bite_checks = report.bite_checks
        manifest.null_check = report.null_check
        manifest.join_report = report.join_report
        manifest.coverage = [vars(o) for o in report.outcomes]
        manifest.save(manifest_path)

    # --- step 1: identity -------------------------------------------------
    # Recorded above in the manifest. Not a gate: every run is a result, and
    # whether it is used is decided later by cross-checks (experiment.review).
    if manifest.definition_identity.get("uncommitted"):
        session.add_note(
            f"experiment {exp.id}: ran with uncommitted inputs "
            f"{manifest.definition_identity['uncommitted']}; their exact hashes are in "
            "the manifest")

    # The device's formats and extensions decide which pipelines can be built at all.
    # Read before the first gate so a missing vulkaninfo fails in seconds, not
    # after a half-hour null check.
    control_env = config.profile_env(config.load_profile_config(exp.control), session.root,
                                     force_nocache=True, cfg=cfg)
    limits = fozgraph.device_limits(control_env, remap_d24=foz_mod.remap_d24_active(cfg))
    manifest.replay_device = {**limits.record(),
                              "source": "vulkaninfo under the control arm's ICD"}
    manifest.corpus_mode = "iteration" if iteration else "full"
    manifest.replay_options = {"shader_cache": cfg.defaults.replay_shader_cache,
                               "module_cache_mb": cfg.defaults.replay_module_cache_mb}

    done: dict[tuple[str, str], ArmOutcome] = {}
    if previous is not None:
        done = _resume_state(previous, manifest, report, session,
                             games or exp.resolved_games(), exp)
        skip_bite = skip_null = True     # restored from the manifest, already passed
        _flush()

    target_games = games or exp.resolved_games()
    pilot_game = target_games[0] if target_games else None
    if exp.pilot and exp.pilot in target_games:
        # A definition can name the title its gates were calibrated on: a bite
        # threshold is a property of the knob on that title (control's compute
        # stages are wave32 by requirement and cannot change under a wave32 knob).
        pilot_game = exp.pilot
    elif iteration and target_games and foz_for_game:
        # The bite and null gates prove the harness and the knobs, not a title: in an
        # iteration batch they run on the cheapest title instead of the first one
        # (007firstlight's null check alone took ~30 min of a 10 h census).
        pilot_game = min(target_games,
                         key=lambda g: iteration_mod.predicted_core_s(foz_for_game(g)))
    pilot_foz = foz_for_game(pilot_game) if (foz_for_game and pilot_game) else None

    # --- gate 2: does each arm bite? --------------------------------------
    if not skip_bite:
        for arm in exp.resolved_arms():
            if arm == exp.control:
                continue
            verdict = check_bite(session, arm, foz_path=pilot_foz, cfg=cfg)
            report.bite_checks.append(verdict)
            if verdict["status"] == "fail":
                report.aborted = (
                    f"arm {arm!r} failed its [bite] assertion "
                    f"({verdict['metric']} {verdict['change']} on "
                    f"{verdict['observed_fraction']:.1%} of stages, needed "
                    f"{verdict['required_fraction']:.1%}). A profile that cannot be "
                    "shown to change the emitted code must not produce a null result.")
                _flush(finished=True)
                return report
            if verdict["status"] == "unaudited" and not allow_unaudited:
                report.aborted = (
                    f"arm {arm!r} has no [bite] block. Audit it "
                    f"(`tcc profile audit {arm}`) or re-run with --allow-unaudited "
                    "and accept that a null from it means nothing.")
                _flush(finished=True)
                return report
            if verdict["status"] == "vacuous":
                report.aborted = (
                    f"arm {arm!r} has a [bite] assertion that cannot fail: "
                    f"{verdict['detail']}")
                _flush(finished=True)
                return report
            if verdict["status"] == "error":
                report.aborted = f"arm {arm!r} bite check errored: {verdict['detail']}"
                _flush(finished=True)
                return report

    # --- gate 3: null ------------------------------------------------------
    if not skip_null and exp.null_arm:
        report.null_check = check_null(session, exp.control, foz_path=pilot_foz, cfg=cfg)
        if report.null_check["status"] == "fail":
            report.aborted = (
                f"null check failed: control {exp.control!r} compared against itself "
                f"moved {report.null_check['metrics_moved']}. That is a harness fault; "
                "every delta in this run would inherit it.")
            _flush(finished=True)
            return report

    # --- gate 4: the sweep -------------------------------------------------
    meta = _game_meta()
    values = results.ValueAccumulator()
    for game in target_games:
        where = results.results_root()
        while not where.exists() and where != where.parent:
            where = where.parent          # the results root may not exist before the first run
        free_gb = shutil.disk_usage(where).free / 1024**3
        min_gb = getattr(cfg.defaults, "min_free_disk_gb", 20)
        if free_gb < min_gb:
            # The machine must keep this much free (user rule, 2026-10-10). Stop
            # before the next title; the run stays unfinished and resumable.
            report.aborted = (f"stopped before {game}: {free_gb:.1f} GB free < {min_gb} GB; "
                              f"free space, then `tcc experiment run {exp.id} --resume {run_id}`")
            _flush()
            return report
        foz_path = foz_for_game(game) if foz_for_game else None
        payload, eligible, ineligible, remapped = _replayable(foz_path, limits)
        whitelist = None
        if iteration:
            whitelist = iteration_mod.whitelist_for(foz_path) if foz_path else None
            if whitelist is None:
                raise RunnerError(f"{game}: no iteration set for its current corpus; build one "
                                  "with `tcc corpus iteration-set --from <exp>/<run>`")
            # The batch is judged against what it was asked to replay.
            listed = iteration_mod.whitelisted_pipelines(whitelist)
            payload, eligible = payload & listed, eligible & listed
        join_slices: list[pd.DataFrame] = []
        for arm in exp.resolved_arms():
            if (game, arm) in done:
                # Completed before the interruption: reuse its outcome and tidy table
                # for the join and the summary; its observations are already written.
                prior = done[(game, arm)]
                report.outcomes.append(prior)
                if prior.status == "ok":
                    df = stats_mod.read_stats_table(Path(prior.stats_csv))
                    df["format_remapped"] = foz_mod.normalize_hash_series(
                        df["pipeline_hash"]).isin(remapped)
                    long = results.melt_stats(df, exp.id, run_id, game, arm, exp.metrics)
                    values.add(game, arm, long)
                    join_slices.append(_join_slice(long, exp))
                continue
            label = _fresh_label(session, f"{game}.{arm}")
            try:
                csv_path = stats_mod.run_profile(
                    session, arm, label=label, foz_path=foz_path, cfg=cfg, game=game,
                    whitelist=whitelist)
            except TccError as exc:
                report.outcomes.append(ArmOutcome(game=game, arm=arm, status="failed",
                                                  detail=str(exc),
                                                  payload_pipelines=len(payload),
                                                  eligible_pipelines=len(eligible),
                                                  ineligible=ineligible,
                                                  coverage_status="fail"))
                _flush()
                continue
            df = stats_mod.read_stats_table(csv_path)
            # Rows compiled through the D24 -> D32 remap carry a flag: their code is
            # what the D32 variant compiles to (proven on cs2's 78 twin pairs), and
            # where the D32 twin is also in the corpus they duplicate it.
            df["format_remapped"] = foz_mod.normalize_hash_series(df["pipeline_hash"]).isin(remapped)
            long = results.melt_stats(df, exp.id, run_id, game, arm, exp.metrics)
            # Mark the append so a crash inside it is repaired on resume, not duplicated.
            manifest.pending_append = [game, arm]
            _flush()
            results.append(exp.id, run_id, long)
            values.add(game, arm, long)
            join_slices.append(_join_slice(long, exp))
            outcome = ArmOutcome(game=game, arm=arm, rows=len(df), stats_csv=str(csv_path),
                                 ineligible=ineligible)
            _measure_coverage(outcome, df, payload, eligible, exp.min_pipeline_coverage)
            report.outcomes.append(outcome)
            manifest.pending_append = []
            _flush()
        if join_slices:
            report.join_report.extend(_join_report(pd.concat(join_slices, ignore_index=True), exp))
        _flush()

    obs_path = results.run_dir(exp.id, run_id) / "observations.csv"
    report.observations_path = str(obs_path)
    report.manifest_path = str(manifest_path)

    # --- gate 5: join ------------------------------------------------------
    # Computed per game during the sweep (report.join_report), and summaries from
    # the numpy accumulator: the observations file is never re-read in full.
    if obs_path.is_file():
        summary_dir = results.run_dir(exp.id, run_id)
        for metric in values.metrics():
            values.summary(metric, meta).to_csv(summary_dir / f"summary.{metric}.csv", index=False)

    _flush(finished=True)
    session.record_artifact(manifest_path, kind="experiment_manifest",
                            producer=f"tcc experiment run {exp.id}", confidence="exact")
    if obs_path.is_file():
        session.record_artifact(obs_path, kind="experiment_observations",
                                producer=f"tcc experiment run {exp.id}", confidence="exact")
    return report


def render(report: SweepReport, exp: registry.Experiment) -> str:
    lines = [f"experiment {exp.id} -- {exp.title}", f"run_id      {report.run_id}", ""]
    if report.bite_checks:
        lines.append("bite checks (does each arm change the emitted code?)")
        for b in report.bite_checks:
            frac = f"{b['observed_fraction']:.1%}" if "observed_fraction" in b else "-"
            lines.append(f"  {b['status']:<10} {b['arm']:<20} {b.get('metric','')} "
                         f"{b.get('change','')} on {frac}")
            if b.get("detail") and b["status"] != "pass":
                lines.append(f"             {b['detail']}")
        lines.append("")
    if report.null_check:
        n = report.null_check
        lines += [f"null check   {n['status']}  ({n.get('rows_joined',0)} rows joined, "
                  f"moved: {n.get('metrics_moved') or 'nothing'})", ""]
    if report.aborted:
        lines += ["ABORTED", f"  {report.aborted}", ""]
        return "\n".join(lines)
    ok = [o for o in report.outcomes if o.status == "ok"]
    bad = [o for o in report.outcomes if o.status != "ok"]
    lines.append(f"swept {len(ok)} (game, arm) pairs; {len(bad)} failed")
    for o in bad:
        lines.append(f"  FAILED {o.game}/{o.arm}: {o.detail}")
    lines += ["", f"pipeline coverage (replayed / device-eligible, floor "
                  f"{exp.min_pipeline_coverage:.0%}; raw = over every payload pipeline)"]
    for o in report.outcomes:
        lines.append(f"  {o.coverage_status or '-':<6} {o.game:<20} {o.arm:<28} "
                     f"{o.eligible_replayed:>9,}/{o.eligible_pipelines:<9,} = "
                     f"{o.eligible_coverage:.1%}   raw {o.pipeline_coverage:.1%}")
    if report.join_report:
        lines += ["", "join rate per game (stages present in every arm)"]
        for j in report.join_report:
            lines.append(f"  {j['status']:<6} {j['game']:<20} "
                         f"{j['stages_all_arms']}/{j['stages_any_arm']} = {j['join_rate']:.1%}")
    lines += ["", f"observations  {report.observations_path}",
              f"manifest      {report.manifest_path}", "",
              "acceptance criteria, written before the run:",
              *(f"  {ln}" for ln in exp.acceptance.criteria.strip().splitlines())]
    if exp.acceptance.falsified_if:
        lines += ["", "falsified if:",
                  *(f"  {ln}" for ln in exp.acceptance.falsified_if.strip().splitlines())]
    return "\n".join(lines)
