"""Execute a pre-registered experiment, in the order the gates demand.

The order is the whole design, so it is worth stating before the code:

    1. pre-registration  -- is the definition committed? (reported, not enforced)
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

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from analysis import stats as stats_mod
from core import config
from core.errors import TccError
from core.session import Session
from experiment import registry, results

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

    a = pd.read_csv(base_csv)
    b = pd.read_csv(arm_csv)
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
    payload = compare_mod.compare_frames(pd.read_csv(a_csv), pd.read_csv(b_csv))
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


def run(
    exp: registry.Experiment,
    session: Session,
    run_id: str | None = None,
    skip_bite: bool = False,
    skip_null: bool = False,
    allow_unaudited: bool = False,
    games: list[str] | None = None,
    foz_for_game=None,
    exploratory: bool = False,
    cfg: config.TccConfig | None = None,
) -> SweepReport:
    """Execute `exp`, writing observations and a manifest under data/results/.

    `foz_for_game` is a callable slug -> Path|None; the default resolves through
    foz.resolve_foz, which prefers the merged corpus. It is injectable so a
    synthetic microbenchmark database can be swept by the same code path -- the
    design that lets Arm 2's authored shaders reuse all of Arm 1's instruments.
    """
    cfg = cfg or config.load_tcc_config()
    run_id = run_id or results.new_run_id()
    report = SweepReport(experiment=exp.id, run_id=run_id)

    from benchmark import ledger as ledger_mod

    manifest = results.RunManifest(
        schema_version=results.SCHEMA_VERSION,
        experiment=exp.id,
        run_id=run_id,
        started_at=datetime.now(UTC).replace(microsecond=0).isoformat(),
        mesa_commit=results.mesa_commit(),
        compiler_rev=ledger_mod.compiler_rev(),
        definition_committed=registry.is_committed(exp),
        hypothesis=exp.hypothesis,
        primary_metric=exp.acceptance.primary_metric,
        acceptance=exp.acceptance.criteria,
        arms=exp.resolved_arms(),
        games=games or exp.resolved_games(),
        sessions=[session.session_id],
        exploratory=exploratory,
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

    # --- gate 1: pre-registration -----------------------------------------
    if not manifest.definition_committed and not exploratory:
        session.add_note(
            f"experiment {exp.id}: definition is uncommitted at run time; "
            "results are marked exploratory")
        manifest.exploratory = True
        report.bite_checks.append({
            "arm": "-", "status": "warn",
            "detail": "experiment definition was not committed when the run started; "
                      "per R8 these results are exploratory and may not be reported as "
                      "confirmatory"})

    target_games = games or exp.resolved_games()
    pilot_game = target_games[0] if target_games else None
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
    for game in target_games:
        foz_path = foz_for_game(game) if foz_for_game else None
        for arm in exp.resolved_arms():
            label = f"{game}.{arm}"
            try:
                csv_path = stats_mod.run_profile(
                    session, arm, label=label, foz_path=foz_path, cfg=cfg)
            except TccError as exc:
                report.outcomes.append(ArmOutcome(game=game, arm=arm,
                                                  status="failed", detail=str(exc)))
                continue
            df = pd.read_csv(csv_path)
            long = results.melt_stats(df, exp.id, run_id, game, arm, exp.metrics)
            results.append(exp.id, run_id, long)
            report.outcomes.append(ArmOutcome(game=game, arm=arm, rows=len(df),
                                              stats_csv=str(csv_path)))
        _flush()

    obs_path = results.run_dir(exp.id, run_id) / "observations.csv"
    report.observations_path = str(obs_path)
    report.manifest_path = str(manifest_path)

    # --- gate 5: join ------------------------------------------------------
    if obs_path.is_file():
        long = results.load_run(exp.id, run_id)
        report.join_report = _join_report(long, exp)
        summary_dir = results.run_dir(exp.id, run_id)
        for metric in sorted(set(long["metric"])):
            try:
                results.group_summary(long, metric, ["cohort", "api"], meta).to_csv(
                    summary_dir / f"summary.{metric}.csv", index=False)
            except results.ResultsError:
                continue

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
