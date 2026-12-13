"""tcc command-line interface.

Every subcommand here is implemented. Planned-but-unwritten commands used to
exist as stub parsers that printed "not implemented yet"; they were deleted
2026-08-03 because `--help` advertising six command groups that all exit 2 is
worse than a short help listing. The planned surface lives in docs/, not in
argparse.

Handlers stay thin: parse, call one module function, print. Logic belongs in
the package that owns the concept. Every user-facing failure is a TccError and
is turned into one `error: ...` line by main().
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

from analysis import chart as chart_mod
from analysis import compare as compare_mod
from analysis import isa as isa_mod
from analysis import mine as mine_mod
from analysis import pairing as pairing_mod
from analysis import stats as stats_mod
from benchmark import canary as canary_mod
from benchmark import game_bench as bench_mod
from benchmark import ledger as ledger_mod
from benchmark import shaderbench as sb_mod
from core import __version__, toolchain
from core import config as config_mod
from core import gpuclock as gpuclock_mod
from core import gpuenv as gpuenv_mod
from core import paths as paths_mod
from core import session as session_mod
from core.errors import TccError
from experiment import registry as exp_registry
from experiment import results as exp_results
from experiment import review as exp_review
from experiment import runner as exp_runner
from launcher import arm as arm_mod
from launcher import steam as steam_mod
from microbench.fp32_vopd import cache_sweep as fp32_vopd_cache_sweep
from microbench.fp32_vopd import explore as fp32_vopd_explore
from microbench.fp32_vopd import report as fp32_vopd_report
from microbench.fp32_vopd import run as fp32_vopd_mod
from shader_extractor import collect as collect_mod
from shader_extractor import corpus as corpus_mod
from shader_extractor import foz as foz_mod
from shader_extractor import fozgraph as fozgraph_mod
from shader_extractor import generator as generator_mod

# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


def cmd_doctor(args: argparse.Namespace) -> int:
    checks = toolchain.doctor()
    if args.json:
        print(json.dumps([vars(c) for c in checks], indent=2))
    else:
        for c in checks:
            line = f"[{c.status:>7}] {c.name}: {c.detail}"
            if c.remedy:
                line += f"\n           remedy: {c.remedy}"
            print(line)
    return 1 if any(c.status == "missing" for c in checks) else 0


# ---------------------------------------------------------------------------
# session
# ---------------------------------------------------------------------------


def cmd_session_new(args: argparse.Namespace) -> int:
    session = session_mod.Session.create(args.game, args.scene, note=args.note)
    print(session.session_id)
    return 0


def cmd_session_list(args: argparse.Namespace) -> int:
    rows = session_mod.list_sessions(game=args.game)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"{row['session_id']}  [{row['status']}]  {row['game']}/{row['scene']}")
    return 0


def cmd_session_show(args: argparse.Namespace) -> int:
    try:
        session = session_mod.Session.load(args.ref)
    except session_mod.SessionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        manifest = session.to_manifest()
        manifest["artifacts"] = session.artifacts
        print(json.dumps(manifest, indent=2))
    else:
        print(f"session_id: {session.session_id}")
        print(f"game/scene: {session.game}/{session.scene}")
        print(f"status:     {session.status}")
        print(f"created_at: {session.created_at}")
        print(f"root:       {session.root}")
        print(f"steps={len(session.steps)} notes={len(session.notes)} artifacts={len(session.artifacts)}")
    return 0


def cmd_session_note(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.ref)
    session.add_note(args.text)
    return 0


def cmd_session_close(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.ref)
    session.close()
    print(f"closed {session.session_id}")
    return 0


# ---------------------------------------------------------------------------
# argument parser
# ---------------------------------------------------------------------------


def _add_session_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_session = sub.add_parser("session", help="session lifecycle")
    session_sub = p_session.add_subparsers(dest="session_action", required=True)

    p = session_sub.add_parser("new", parents=[common])
    p.add_argument("--game", required=True)
    p.add_argument("--scene", required=True)
    p.add_argument("--note", default=None)
    p.set_defaults(func=cmd_session_new)

    p = session_sub.add_parser("list", parents=[common])
    p.add_argument("--game", default=None)
    p.set_defaults(func=cmd_session_list)

    p = session_sub.add_parser("show", parents=[common])
    p.add_argument("ref", help="full session id, unique substring, or @last")
    p.set_defaults(func=cmd_session_show)

    p = session_sub.add_parser("note", parents=[common])
    p.add_argument("ref")
    p.add_argument("text")
    p.set_defaults(func=cmd_session_note)

    p = session_sub.add_parser("close", parents=[common])
    p.add_argument("ref")
    p.set_defaults(func=cmd_session_close)


def cmd_foz_snapshot(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    for path in foz_mod.snapshot(session, session.game, args.label):
        print(path)
    return 0


def cmd_foz_delta(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    counts = foz_mod.delta(session, before=args.before, after=args.after)
    if args.json:
        print(json.dumps(counts, indent=2))
    else:
        for name in counts["new"]:
            print(f"{name}: {counts['new'][name]} new hash(es), "
                  f"{counts['run_created'][name]} created by this run")
    return 0


def cmd_foz_extract(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    hashes = None
    if args.hashes:
        hashes = [line.strip() for line in Path(args.hashes).read_text().splitlines() if line.strip()]
    print(foz_mod.extract(session, hashes=hashes))
    return 0


def cmd_foz_import(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    print(foz_mod.import_foz(session, args.game, Path(args.path)))
    return 0


def cmd_stats_run(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    foz_path = Path(args.foz) if args.foz else None
    print(stats_mod.run(session, args.driver, foz_path=foz_path))
    return 0


def cmd_stats_show(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    df = stats_mod.load_session_stats(session, driver=args.driver)
    if args.sort:
        df = df.sort_values(args.sort, ascending=False)
    if args.top:
        df = df.head(args.top)
    print(df.to_json(orient="records", indent=2) if args.json else df.to_string(index=False))
    return 0


def cmd_mine(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    top_df = mine_mod.rank(session, driver=args.driver, top=args.top, rank_by=args.rank)
    print(top_df.to_json(orient="records", indent=2) if args.json else top_df.to_string(index=False))
    return 0


def _add_foz_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_foz = sub.add_parser("foz", parents=[common])
    foz_sub = p_foz.add_subparsers(dest="foz_action", required=True)

    p = foz_sub.add_parser("snapshot", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--label", required=True,
                   help="phase name: before/after, or menu/loaded/done for phased capture")
    p.set_defaults(func=cmd_foz_snapshot)

    p = foz_sub.add_parser("delta", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--before", default="before", help="earlier phase label")
    p.add_argument("--after", default="after", help="later phase label")
    p.set_defaults(func=cmd_foz_delta)

    p = foz_sub.add_parser("extract", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--hashes", default=None, help="text file, one pipeline hash per line")
    p.set_defaults(func=cmd_foz_extract)

    p = foz_sub.add_parser("import", parents=[common])
    p.add_argument("--session", default="@last")
    p.add_argument("--game", required=True)
    p.add_argument("path")
    p.set_defaults(func=cmd_foz_import)


def _add_stats_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_stats = sub.add_parser("stats", parents=[common])
    stats_sub = p_stats.add_subparsers(dest="stats_action", required=True)

    p = stats_sub.add_parser("run", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--driver", choices=["system", "stock", "custom"], required=True)
    p.add_argument("--foz", default=None)
    p.set_defaults(func=cmd_stats_run)

    p = stats_sub.add_parser("show", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--driver", default=None)
    p.add_argument("--sort", default=None)
    p.add_argument("--top", type=int, default=None)
    p.set_defaults(func=cmd_stats_show)


def _add_mine_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_mine = sub.add_parser("mine", parents=[common])
    p_mine.add_argument("--session", required=True)
    p_mine.add_argument("--driver", default=None)
    p_mine.add_argument("--top", type=int, default=25)
    p_mine.add_argument("--rank", choices=["waves", "vgprs", "spill", "code_size", "score"], default="score")
    p_mine.set_defaults(func=cmd_mine)


def cmd_compare(args: argparse.Namespace) -> int:
    """Metric 1: diff two stats tables. --a/--b are driver labels resolved
    inside the session's stats/ dir, or explicit CSV paths."""
    session = session_mod.Session.load(args.session) if args.session else None

    def resolve(spec: str) -> tuple[Path, str]:
        p = Path(spec)
        if p.is_file():
            return p, p.stem.replace("stats.", "")
        if session is None:
            raise SystemExit(f"error: '{spec}' is not a file and no --session given")
        return session.subdir("stats") / f"stats.{spec}.csv", spec

    path_a, label_a = resolve(args.a)
    path_b, label_b = resolve(args.b)
    out_dir = Path(args.out) if args.out else (
        session.subdir("stats") if session else Path.cwd())

    result = compare_mod.run(session, path_a, path_b, label_a, label_b, out_dir)
    print(compare_mod.render_markdown(result, label_a, label_b))
    return 0


_STATUS_LABEL = {
    "current": "CURRENT",
    "archived": "ARCHIVED",
    "no_cache": "NO CACHE",
    "stale": "STALE",
    "not_collected": "NOT COLLECTED",
    "error": "ERROR",
}


def _human_bytes(n: int) -> str:
    if n <= 0:
        return "--"
    for unit, scale in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if n >= scale:
            return f"{n / scale:.1f} {unit}"
    return f"{n} B"


def cmd_collect_check(args: argparse.Namespace) -> int:
    """Report which games still hold shader data that is not safely copied.
    Exit 1 if any game would lose data on uninstall, so this can gate a script."""
    slugs = args.game.split(",") if args.game else None
    rows = collect_mod.check_all(slugs=slugs, deep=args.deep)

    if args.json:
        print(json.dumps([vars(r) for r in rows], indent=2))
    else:
        print(f"{'slug':<20} {'installed':<10} {'collected':>10} {'live':>10}  status")
        for r in sorted(rows, key=lambda r: (r.safe_to_uninstall, r.slug)):
            print(f"{r.slug:<20} {'yes' if r.installed else 'no':<10} "
                  f"{_human_bytes(r.collected_bytes):>10} {_human_bytes(r.live_bytes):>10}  "
                  f"{_STATUS_LABEL[r.status]}")

    at_risk = [r for r in rows if not r.safe_to_uninstall and r.status != "error"]
    errors = [r for r in rows if r.status == "error"]
    if not args.json:
        counts = {}
        for r in rows:
            counts[r.status] = counts.get(r.status, 0) + 1
        print("\n" + " · ".join(f"{n} {_STATUS_LABEL[s].lower()}" for s, n in sorted(counts.items())))
        for r in errors:
            print(f"  {r.slug}: {r.detail}")
        if at_risk:
            print(f"\n⚠ {len(at_risk)} game(s) hold shader data that is NOT saved — do not uninstall:")
            for r in at_risk:
                print(f"    {r.slug:<20} {r.detail}")
            print(f"\n  tcc collect --game {','.join(r.slug for r in at_risk)}")
        else:
            print("\n✅ every live shadercache is collected — safe to uninstall any of them.")
    return 1 if at_risk else 0


def cmd_collect(args: argparse.Namespace) -> int:
    """Copy recorded pipeline caches out of the Steam shadercache into data/foz/."""
    if args.check:
        return cmd_collect_check(args)

    slugs = args.game.split(",") if args.game else None
    result = collect_mod.collect_all(slugs=slugs, skip_whitelist=args.skip_whitelist)

    total = 0
    for slug, man in sorted(result["collected"].items()):
        c = man["counts"]
        total += man["total_bytes"]
        print(f"{slug:18} {man['total_bytes']/1e6:9.1f} MB  "
              f"run={c['run_recorded']} precache={c['steam_precache']} whitelist={c['whitelist']}")
    for slug, why in sorted(result["skipped"].items()):
        print(f"{slug:18} SKIPPED  {why}")
    print(f"{'TOTAL':18} {total/1e9:9.2f} GB collected, verified by sha256")
    return 0


def cmd_corpus_build(args: argparse.Namespace) -> int:
    """Merge every collected .foz for a game into one deduplicated corpus."""
    if getattr(args, 'inventory_batches', 0) < 0:
        raise TccError('--inventory-batches must be nonnegative')
    slugs = args.game.split(",") if args.game else [
        d.name for d in sorted((paths_mod.data_dir() / "foz").iterdir())
        if d.is_dir()
    ]
    results, failures = [], {}
    inventory_failed = False
    for slug in slugs:
        try:
            result = corpus_mod.build(slug, force=args.force)
            results.append(result)
            from analysis.instruction_inventory import request_corpus_inventory

            request = request_corpus_inventory(
                slug, result.index_path, paths_mod.data_dir() / 'analysis' / 'instruction_inventory' / 'requests'
            )
            print(f'{slug}: ISA instruction inventory requested; recorded replay pending ({request})')
            if getattr(args, 'inventory_batches', 0):
                from analysis.foz_instruction_worker import process

                inventory_session = session_mod.Session.create(slug, 'corpus-instruction-inventory')
                try:
                    progress = process(inventory_session, result.foz_path,
                                       paths_mod.data_dir() / 'analysis/instruction_inventory/compiled',
                                       max_batches=args.inventory_batches)
                    print(f'{slug}: ISA inventory {progress}')
                except TccError as exc:
                    inventory_failed = True
                    failures[slug] = f'corpus built; instruction inventory remains pending: {exc}'
                finally:
                    inventory_session.close()
        except corpus_mod.CorpusError as exc:
            failures[slug] = str(exc)

    for r in results:
        merged, best = r.gain("graphics")
        extra = merged - best
        pct = f"+{extra / best * 100:.1f}%" if best else "n/a"
        print(f"{r.slug:<18} {r.source_count} file(s) -> {merged:,} graphics "
              f"(best single {best:,}, {pct}) {r.foz_path}")
    for slug, why in sorted(failures.items()):
        print(f"{slug:<18} SKIPPED  {why}", file=sys.stderr)
    return 1 if inventory_failed or (failures and not results) else 0


def cmd_corpus_reindex(args: argparse.Namespace) -> int:
    """Recompute provenance indexes after a `collect.classify` change; no re-merge."""
    slugs = args.game.split(",") if args.game else [r["slug"] for r in corpus_mod.list_built()]
    failed = False
    for slug in slugs:
        try:
            change = corpus_mod.reindex(slug)
        except corpus_mod.CorpusError as exc:
            print(f"{slug:<18} SKIPPED  {exc}", file=sys.stderr)
            failed = True
            continue
        print(f"{slug:<18} run_recorded " + "  ".join(
            f"{tag} {old:,} -> {new:,}" for tag, (old, new) in change.items()))
    return 1 if failed else 0


def cmd_corpus_remap_check(args: argparse.Namespace) -> int:
    """Prove the installed replayer's D24 remap leaves generated code unchanged."""
    from shader_extractor import remap_check as remap_check_mod

    record = remap_check_mod.check(args.game, corpus_mod.corpus_foz(args.game),
                                   max_pairs=args.pairs)
    print(json.dumps({k: record[k] for k in ("game", "pairs", "identical", "different",
                                              "remap_off_d24_rows", "passed",
                                              "replayer_sha256")}, indent=2))
    return 0 if record["passed"] else 1


def cmd_corpus_iteration_set(args: argparse.Namespace) -> int:
    """Build iteration whitelists from a finished full census."""
    from experiment import iteration as iteration_mod

    exp_id, run_id = args.source.split("/", 1)
    games = args.game.split(",") if args.game else None
    budget = None if args.budget <= 0 else args.budget
    total = 0
    for r in iteration_mod.build(exp_id, run_id, _corpus_foz_for, games=games, budget_core_s=budget):
        total += r["sampled_core_s"]
        print(f"{r['game']:<18} {r['whitelisted']:>9,} of {r['pipelines']:>9,} pipelines "
              f"({r['whitelisted'] / r['pipelines']:6.1%})  cover sampled {r['sample_fraction']:6.1%}  "
              f"~{r['sampled_core_s']:>7,} core-s")
    print(f"predicted compile: {total:,} core-s (~{total / 13 / 60:.0f} min at ~13 effective cores)")
    return 0


def cmd_corpus_show(args: argparse.Namespace) -> int:
    rows = corpus_mod.list_built()
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print("no corpus built yet; run `tcc corpus build --game <slug>`")
        return 0
    print(f"{'slug':<18} {'size':>9} {'graphics':>10} {'run_rec':>9} {'precache':>9}  built")
    for r in rows:
        g = r["counts"].get("graphics", {})
        print(f"{r['slug']:<18} {r['size_bytes'] / 1e6:>8.1f}M {g.get('total', 0):>10,} "
              f"{g.get('run_recorded', 0):>9,} {g.get('steam_precache', 0):>9,}  {r['built_at']}")
    return 0



# ---------------------------------------------------------------------------
# experiment -- the pre-registered sweep
# ---------------------------------------------------------------------------


def _corpus_foz_for(game: str):
    """Resolve one game's database for a sweep.

    The sweep spans games, so it cannot lean on the session's own game the way
    `resolve_foz` does. Precedence mirrors it: merged corpus first, then the
    largest archived file. Never by mtime.
    """
    candidate = corpus_mod.corpus_foz(game)
    if candidate.is_file():
        return candidate
    archive = sorted((paths_mod.data_dir() / "foz" / game).glob("*.foz"))
    if not archive:
        return None
    return max(archive, key=lambda p: p.stat().st_size)


def cmd_experiment_list(args: argparse.Namespace) -> int:
    ids = exp_registry.list_experiments()
    if args.json:
        print(json.dumps(ids, indent=2))
        return 0
    if not ids:
        print("no experiments defined; add config/experiments/<id>.toml")
        return 0
    for eid in ids:
        e = exp_registry.load(eid)
        runs = len(exp_results.list_runs(eid))
        print(f"{e.id:<8} {len(e.resolved_arms())} arms  {len(e.resolved_games()):>2} games  "
              f"{runs} run(s)  {e.title}")
    return 0


def cmd_experiment_show(args: argparse.Namespace) -> int:
    e = exp_registry.load(args.id)
    if args.json:
        print(json.dumps({"id": e.id, "title": e.title, "arms": e.resolved_arms(),
                          "games": e.resolved_games(), "metrics": e.metrics,
                          "primary_metric": e.acceptance.primary_metric,
                          "identity": exp_registry.definition_identity(e)}, indent=2))
        return 0
    print(f"{e.id} -- {e.title}")
    identity = exp_registry.definition_identity(e)
    print(f"join key: {e.join_key}   min join rate: {e.min_join_rate:.0%}")
    print(f"identity: HEAD {identity['git_head'][:12]}   uncommitted inputs: "
          f"{', '.join(identity['uncommitted']) or 'none'}")
    print(f"\narms:  {', '.join(e.resolved_arms())}   (control: {e.control})")
    for arm in e.resolved_arms():
        spec = exp_registry.load_bite_spec(arm)
        desc = "NO [bite] BLOCK - unaudited" if spec is None else \
            f"{spec.metric} {spec.change} vs {spec.baseline} (>= {spec.min_fraction:.0%})"
        print(f"       {arm:<24} {desc}")
    print(f"\ngames: {len(e.resolved_games())} -- {', '.join(e.resolved_games())}")
    print(f"\nhypothesis:\n{e.hypothesis.strip()}")
    print(f"\nprimary metric: {e.acceptance.primary_metric}")
    print(f"acceptance:\n{e.acceptance.criteria.strip()}")
    if e.acceptance.falsified_if:
        print(f"\nfalsified if:\n{e.acceptance.falsified_if.strip()}")
    if e.notes:
        print(f"\nnotes:\n{e.notes.strip()}")
    runs = exp_results.list_runs(e.id)
    print("\nruns:" + ("" if runs else " (none)"))
    for _, run_id in runs:
        print(f"  {run_id}  {exp_review.status_of(e.id, run_id)['status']}")
    return 0


def cmd_experiment_run(args: argparse.Namespace) -> int:
    e = exp_registry.load(args.id)
    games = args.games.split(",") if args.games else None
    if args.resume:
        previous = exp_results.load_manifest(e.id, args.resume)
        games = games or previous.get("games")
        session = session_mod.Session.load(previous["sessions"][-1])
    else:
        session = (session_mod.Session.load(args.session) if args.session
                   else session_mod.Session.create(game=args.session_game or "corpus",
                                                   scene=f"experiment-{e.id}",
                                                   note=f"{e.id}: {e.title}"))
    report = exp_runner.run(
        e, session, games=games, skip_bite=args.skip_bite, skip_null=args.skip_null,
        allow_unaudited=args.allow_unaudited,
        foz_for_game=_corpus_foz_for, resume=args.resume, iteration=args.iteration,
    )
    if args.json:
        print(json.dumps({"experiment": report.experiment, "run_id": report.run_id,
                          "aborted": report.aborted, "bite": report.bite_checks,
                          "null": report.null_check, "join": report.join_report,
                          "outcomes": [vars(o) for o in report.outcomes]}, indent=2, default=str))
    else:
        print(exp_runner.render(report, e))
    return 1 if report.aborted else 0


def cmd_experiment_review(args: argparse.Namespace) -> int:
    entry = exp_review.add_feedback(
        args.id, args.run, "positive" if args.positive else "negative", args.check,
        evidence=args.evidence, note=args.note, supersedes=args.supersedes)
    status = exp_review.status_of(args.id, args.run)
    print(json.dumps({"recorded": entry, "status": status} if args.json else
                     {"feedback_id": entry["id"], "status": status["status"]}, indent=2))
    return 0


def cmd_experiment_status(args: argparse.Namespace) -> int:
    runs = [args.run] if args.run else [r for _, r in exp_results.list_runs(args.id)]
    rows = {run_id: exp_review.status_of(args.id, run_id) for run_id in runs}
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print(f"{args.id}: no runs")
    for run_id, s in rows.items():
        print(f"{args.id}/{run_id}: {s['status'].upper()}")
        for label in ("gate_failures", "negative", "positive"):
            for item in s[label]:
                print(f"    {label:<14} {item}")
    return 0


def cmd_experiment_coverage(args: argparse.Namespace) -> int:
    manifest = exp_results.load_manifest(args.id, args.run)
    rows = exp_runner.posthoc_coverage(manifest, _corpus_foz_for,
                                       fozgraph_mod.device_limits())
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{args.id}/{args.run}: device-eligible coverage, recomputed post hoc "
          "(read-only; the manifest's gate is unchanged)")
    for r in rows:
        print(f"  {r['game']:<18} {r['arm']:<24} recorded {r['recorded_status'] or '-':<5} "
              f"raw {r['raw']:>6.1%}   eligible {r['eligible_replayed']:>9,}/"
              f"{r['eligible']:<9,} = {r['eligible_coverage']:.1%}")
    return 0


def cmd_experiment_progress(args: argparse.Namespace) -> int:
    """Progress bars, rates, ETA and dispatch health of a running (or finished) sweep."""
    from experiment import progress as progress_mod

    run_id = args.run or max(r for _, r in exp_results.list_runs(args.id))
    sample = progress_mod.snapshot(args.id, run_id, _corpus_foz_for,
                                   threads=config_mod.load_tcc_config().defaults.replay_threads)
    print(progress_mod.render(sample))
    return 0


def _lifecycle_plan(args):
    from experiment import lifecycle

    infos = lifecycle.inventory()
    summaries = {i.key: lifecycle.title_summary(i) for i in infos}
    plan = lifecycle.evaluate(infos, summaries, tolerance=args.tolerance)
    return lifecycle, infos, summaries, plan


def cmd_data_plan(args: argparse.Namespace) -> int:
    """Evaluate every run and show the planned action (never changes anything)."""
    lifecycle, infos, summaries, plan = _lifecycle_plan(args)
    done = lifecycle.apply(plan, infos, lifecycle.archive_dir_default(), dry_run=True)
    out = lifecycle.master_index(done, summaries, paths_mod.data_dir() / "results" / "_master")
    cols = ["run", "mode", "class", "action", "results_gb", "session_gb", "bulk_removed_gb",
            "deviation", "duplicate_of", "reason"]
    print(done[cols].to_string(index=False))
    print(f"\nwould free ~{done.bulk_removed_gb.sum():.1f} GB locally; master index: {out}")
    return 0


def cmd_data_apply(args: argparse.Namespace) -> int:
    """Carry out the plan: archive to the archive drive, drop duplicate bulk."""
    lifecycle, infos, summaries, plan = _lifecycle_plan(args)
    archive_dir = lifecycle.archive_dir_default()
    if not args.yes:
        print("dry run; pass --yes to archive and remove bulk (see `tcc data plan`)")
        return 1
    needed = plan.loc[plan.action == "archive", ["results_gb", "session_gb"]].sum().sum()
    if lifecycle.free_gb(archive_dir.parent) < needed + 20:
        print(f"refusing: {archive_dir.parent} lacks room for ~{needed:.1f} GB plus a 20 GB margin")
        return 1
    done = lifecycle.apply(plan, infos, archive_dir, dry_run=False)
    out = lifecycle.master_index(done, summaries, paths_mod.data_dir() / "results" / "_master")
    print(done[["run", "class", "action", "bulk_removed_gb", "archive_path"]].to_string(index=False))
    print(f"\nfreed {done.bulk_removed_gb.sum():.1f} GB; master index: {out}")
    return 0


def _add_data_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_data = sub.add_parser("data", parents=[common],
                            help="evaluate, archive and index experiment runs (experiment.lifecycle)")
    data_sub = p_data.add_subparsers(dest="data_action", required=True)
    for name, func, hlp in (("plan", cmd_data_plan, "evaluate runs and show the plan (no changes)"),
                            ("apply", cmd_data_apply, "archive / drop bulk per the plan (--yes)")):
        p = data_sub.add_parser(name, parents=[common], help=hlp)
        p.add_argument("--tolerance", type=float, default=0.005,
                       help="max relative per-title deviation for a duplicate (default 0.5%%)")
        if name == "apply":
            p.add_argument("--yes", action="store_true", help="really archive and remove bulk")
        p.set_defaults(func=func)


def _add_experiment_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_exp = sub.add_parser("experiment", parents=[common],
                           help="run a pre-registered experiment (config/experiments/*.toml)")
    exp_sub = p_exp.add_subparsers(dest="experiment_action", required=True)

    p = exp_sub.add_parser("list", parents=[common])
    p.set_defaults(func=cmd_experiment_list)

    p = exp_sub.add_parser("show", parents=[common])
    p.add_argument("id")
    p.set_defaults(func=cmd_experiment_show)

    p = exp_sub.add_parser("run", parents=[common])
    p.add_argument("id")
    p.add_argument("--games", default=None,
                   help="comma-separated slugs, overriding the experiment definition")
    p.add_argument("--session", default=None, help="reuse a session (default: create one)")
    p.add_argument("--session-game", default=None,
                   help="game slug for the created session (default: corpus)")
    p.add_argument("--skip-bite", action="store_true",
                   help="skip the per-arm 'does this knob bite' gate. Only for re-runs where "
                        "the gate already passed in the same session")
    p.add_argument("--skip-null", action="store_true",
                   help="skip the control-vs-itself null gate. Same caveat")
    p.add_argument("--allow-unaudited", action="store_true",
                   help="permit arms with no [bite] block; a null from them means nothing")
    p.add_argument("--iteration", action="store_true",
                   help="replay only each title's iteration set (every distinct executable, "
                        "~27%% of pipelines); build with `tcc corpus iteration-set`")
    p.add_argument("--resume", default=None, metavar="RUN_ID",
                   help="continue an unfinished run (same replayer, Mesa, definition, device "
                        "and session, or it is refused)")
    p.set_defaults(func=cmd_experiment_run)

    p = exp_sub.add_parser("review", parents=[common],
                           help="record a cross-check as positive/negative feedback on a run")
    p.add_argument("id")
    p.add_argument("--run", required=True, help="run_id under data/results/<id>/")
    sign = p.add_mutually_exclusive_group(required=True)
    sign.add_argument("--positive", action="store_true", help="the cross-check agrees")
    sign.add_argument("--negative", action="store_true", help="the cross-check contradicts")
    p.add_argument("--check", required=True, help="what was cross-checked, in one line")
    p.add_argument("--evidence", default="", help="path or reference to the evidence")
    p.add_argument("--note", default="", help="why; required with --supersedes")
    p.add_argument("--supersedes", type=int, default=None,
                   help="feedback id this entry withdraws")
    p.set_defaults(func=cmd_experiment_review)

    p = exp_sub.add_parser("status", parents=[common],
                           help="usage status of every run: recorded / accepted / rejected")
    p.add_argument("id")
    p.add_argument("--run", default=None)
    p.set_defaults(func=cmd_experiment_status)

    p = exp_sub.add_parser("progress", parents=[common],
                           help="progress bars, rate, ETA and dispatch health of a sweep")
    p.add_argument("id")
    p.add_argument("--run", default=None, help="run id (default: the newest)")
    p.set_defaults(func=cmd_experiment_progress)

    p = exp_sub.add_parser("coverage", parents=[common],
                           help="recompute a recorded run's device-eligible coverage (read-only)")
    p.add_argument("id")
    p.add_argument("--run", required=True)
    p.set_defaults(func=cmd_experiment_coverage)


def cmd_profile_audit(args: argparse.Namespace) -> int:
    """Prove a profile changes the emitted code, standalone."""
    session = (session_mod.Session.load(args.session) if args.session
               else session_mod.Session.create(game=args.game, scene="profile-audit",
                                               note=f"bite check: {args.profile}"))
    foz = _corpus_foz_for(args.game)
    verdict = exp_runner.check_bite(session, args.profile, foz_path=foz)
    if args.json:
        print(json.dumps(verdict, indent=2))
    else:
        print(f"profile   {verdict['arm']}")
        print(f"verdict   {verdict['status'].upper()}")
        for k in ("baseline", "metric", "change", "observed_fraction",
                  "baseline_fraction", "required_fraction", "joined_rows"):
            if k in verdict:
                print(f"{k:<19} {verdict[k]}")
        if verdict.get("detail"):
            print(f"\n{verdict['detail']}")
    return 0 if verdict["status"] == "pass" else 1


def _add_profile_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_prof = sub.add_parser("profile", parents=[common],
                            help="audit a profile: prove its knob changes the emitted code")
    prof_sub = p_prof.add_subparsers(dest="profile_action", required=True)
    p = prof_sub.add_parser("audit", parents=[common])
    p.add_argument("profile")
    p.add_argument("--game", default="solcesto",
                   help="corpus to pilot against (default: solcesto -- small, and its "
                        "numbers under stock are already on record)")
    p.add_argument("--session", default=None)
    p.set_defaults(func=cmd_profile_audit)


def cmd_corpus_api_detect(args: argparse.Namespace) -> int:
    """Read each game's SPIR-V generator out of its corpus.

    `api` is "unknown" in most game TOMLs and A1.1 cannot stratify without it.
    This never guesses: a generator that does not identify an API is reported
    unresolved rather than mapped.
    """
    slugs = args.game.split(",") if args.game else [
        d.name for d in sorted((paths_mod.data_dir() / "foz").iterdir()) if d.is_dir()]
    detections, failures = [], {}
    for slug in slugs:
        try:
            detections.append(generator_mod.detect(slug, sample=args.sample))
        except TccError as exc:
            failures[slug] = str(exc)
    if args.json:
        print(json.dumps([vars(d) for d in detections], indent=2))
    else:
        print(generator_mod.render(detections))
    written = []
    if args.write:
        for d in detections:
            if d.api and d.confidence in ("exact", "strong"):
                generator_mod.write_api(d.game, d.api)
                written.append(f"{d.game}={d.api}")
        print(f"\nwrote api for {len(written)}: {', '.join(written) or '(none)'}")
        weak = [d.game for d in detections if d.api and d.confidence == "weak"]
        if weak:
            print(f"NOT written (weak, mixed toolchains -- decide by hand): {', '.join(weak)}")
    for slug, why in sorted(failures.items()):
        print(f"{slug:<18} SKIPPED  {why}", file=sys.stderr)
    return 0


def _add_corpus_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_corpus = sub.add_parser("corpus", parents=[common],
                              help="merge all collected .foz per game into one database")
    corpus_sub = p_corpus.add_subparsers(dest="corpus_action", required=True)

    p = corpus_sub.add_parser("build", parents=[common])
    p.add_argument("--game", default=None, help="comma-separated slugs (default: everything collected)")
    p.add_argument("--force", action="store_true", help="rebuild an existing corpus")
    p.add_argument('--inventory-batches', type=int, default=1,
                   help='bounded ISA compilation batches per game after build (default 1; 0 queues only)')
    p.set_defaults(func=cmd_corpus_build)

    p = corpus_sub.add_parser("show", parents=[common])
    p.set_defaults(func=cmd_corpus_show)

    p = corpus_sub.add_parser("iteration-set", parents=[common],
                              help="build per-title iteration whitelists from a finished census")
    p.add_argument("--from", dest="source", required=True, metavar="EXP/RUN",
                   help="finished full census, e.g. A1.1/20261009-120625")
    p.add_argument("--game", default=None, help="comma-separated slugs (default: all in the run)")
    p.add_argument("--budget", type=float, default=35000,
                   help="compile budget in census core-seconds (default 35000 = ~45 min at 15 "
                        "threads); 0 keeps every title's full cover")
    p.set_defaults(func=cmd_corpus_iteration_set)

    p = corpus_sub.add_parser("remap-check", parents=[common],
                              help="prove the D24->D32 remap is code-identical on twin pipelines")
    p.add_argument("--game", default="cs2", help="corpus holding D24/D32 twins (default cs2)")
    p.add_argument("--pairs", type=int, default=200, help="maximum twin pairs to replay")
    p.set_defaults(func=cmd_corpus_remap_check)

    p = corpus_sub.add_parser("reindex", parents=[common],
                              help="recompute provenance indexes without re-merging")
    p.add_argument("--game", default=None, help="comma-separated slugs (default: every built corpus)")
    p.set_defaults(func=cmd_corpus_reindex)

    p = corpus_sub.add_parser("api-detect", parents=[common],
                              help="identify each game's shader toolchain from its SPIR-V generator")
    p.add_argument("--game", default=None, help="comma-separated slugs (default: everything collected)")
    p.add_argument("--sample", type=int, default=generator_mod.DEFAULT_SAMPLE,
                   help=f"modules to sample per game (default {generator_mod.DEFAULT_SAMPLE})")
    p.add_argument("--write", action="store_true",
                   help="write confidently-detected values into config/games/<slug>.toml")
    p.set_defaults(func=cmd_corpus_api_detect)


def _add_collect_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p = sub.add_parser("collect", parents=[common],
                       help="copy Steam-recorded pipeline caches into data/foz/<game>/")
    p.add_argument("--game", default=None, help="comma-separated slugs (default: all configured)")
    p.add_argument("--skip-whitelist", action="store_true",
                   help="omit Valve's steam_pipeline_cache_whitelist.foz files")
    p.add_argument("--check", action="store_true",
                   help="don't copy: report which games still hold unsaved shader data "
                        "(exit 1 if any). Run before uninstalling anything.")
    p.add_argument("--deep", action="store_true",
                   help="with --check, re-hash every live file instead of comparing sizes "
                        "(reads the whole live cache; slow)")
    p.set_defaults(func=cmd_collect)


def cmd_arm(args: argparse.Namespace) -> int:
    if args.arm_action == "show":
        payload = arm_mod.show()
        if payload is None:
            print("nothing armed")
            return 0
        print(json.dumps(payload, indent=2))
        return 0
    if not args.profile:
        print("error: --profile is required (or use `tcc arm show`)", file=sys.stderr)
        return 2
    session = session_mod.Session.load(args.session) if args.session else None
    extra_env = dict(kv.split("=", 1) for kv in (args.env or []))
    payload = arm_mod.arm(
        args.profile,
        session=session,
        game=args.game,
        ttl_min=args.ttl,
        sticky=args.sticky,
        exe_override=args.exe_override,
        exe_match=args.exe_match,
        extra_env=extra_env or None,
    )
    print(f"armed profile={payload['profile']} driver={payload['driver']} "
          f"game={payload['game'] or 'any'} one_shot={payload['one_shot']} "
          f"expires_epoch={payload['expires_epoch']}")
    return 0


def cmd_disarm(args: argparse.Namespace) -> int:
    print("disarmed" if arm_mod.disarm() else "nothing was armed")
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session) if args.session else None
    game_slug = args.game or (session.game if session else None)
    if not game_slug:
        print("error: pass --game or --session", file=sys.stderr)
        return 2
    game_cfg = config_mod.load_game_config(game_slug)
    extra = shlex.split(args.args) if args.args else []
    proc = steam_mod.launch(game_cfg, extra_args=extra)
    if session:
        session.record_step("launch", ["tcc", "launch", game_slug, *extra], 0)
    if game_cfg.game.kind == "steam":
        print(f"launched via steam -applaunch {game_cfg.game.appid}")
        if args.wait:
            result = steam_mod.wait_for_exit(game_cfg.game.appid)
            if session:
                session.record_step("wait_for_exit", [str(game_cfg.game.appid)], 0, **result)
            print(f"appeared={result['appeared']} exited={result['exited']} "
                  f"elapsed_s={result['elapsed_s']}")
    elif proc is not None and args.wait:
        print(f"exited with code {proc.wait()}")
    return 0


def cmd_bench_run(args: argparse.Namespace) -> int:
    bench_mod.run(
        args.game,
        args.profile,
        session_ref=args.session,
        scene=args.scene,
        wait=not args.no_wait,
        do_foz=not args.no_foz,
        ttl_min=args.ttl,
        extra_args=args.args,
        exe_override=args.exe_override,
        exe_match=args.exe_match,
        capture=args.capture,
        capture_frames=args.capture_frames,
        rgp_every=args.rgp_every,
        no_dxr=args.no_dxr,
    )
    return 0


def cmd_bench_attach(args: argparse.Namespace) -> int:
    bench_mod.attach(args.session, capture=args.capture)
    return 0


def cmd_bench_summarize(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    out = bench_mod.summarize(session)
    print(out)
    if args.json:
        print(Path(out).read_text(encoding="utf-8"))
    return 0


def _add_arm_launch_parsers(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_arm = sub.add_parser("arm", parents=[common], help="arm a profile for the next launch")
    p_arm.add_argument("--session", default=None)
    p_arm.add_argument("--profile", default=None)
    p_arm.add_argument("--game", default=None, help="game slug (sets TCC_APPID guard)")
    p_arm.add_argument("--ttl", type=int, default=240, help="minutes until the armed profile goes stale")
    p_arm.add_argument("--sticky", action="store_true", help="survive multiple launches (default: one-shot)")
    p_arm.add_argument("--exe-override", default=None, help="substitute exe in %%command%% (e.g. Metro Benchmark.exe)")
    p_arm.add_argument("--exe-match", default=None, help="original exe basename to replace")
    p_arm.add_argument("--env", action="append", default=None, metavar="KEY=VAL")
    arm_sub = p_arm.add_subparsers(dest="arm_action")
    arm_sub.add_parser("show", parents=[common]).set_defaults(func=cmd_arm, arm_action="show")
    p_arm.set_defaults(func=cmd_arm, arm_action=None)

    sub.add_parser("disarm", parents=[common]).set_defaults(func=cmd_disarm)

    p_launch = sub.add_parser("launch", parents=[common], help="launch a game (armed profile applies via wrapper)")
    p_launch.add_argument("--session", default=None)
    p_launch.add_argument("--game", default=None)
    p_launch.add_argument("--wait", action="store_true")
    p_launch.add_argument("--args", default=None)
    p_launch.set_defaults(func=cmd_launch)


def cmd_capture_replay(args: argparse.Namespace) -> int:
    from launcher import capture as capture_mod
    session = session_mod.Session.load(args.session)
    record = capture_mod.replay(session, Path(args.file), args.profile, args.label, rgp_frame=args.rgp_frame,
                                loop_frame=args.loop_frame, loop_count=args.loop_count,
                                rgp_every=args.rgp_every, rgp_frames=args.rgp_frames,
                                screenshots=args.screenshots)
    t = (record["ledger"] or {}).get("whole") or {}
    print(f"replay {args.label}: rc={record['returncode']} screenshots={record['screenshots']} "
          f"rgp={len(record['rgp_files'])} | {t.get('held_s', 0):.1f} s, "
          f"{(t.get('engine_active_cycles') or 0) / 1e9:.1f} G engine-active cycles, "
          f"UMC {t.get('mean_umc_activity') or 0:.1f}%, ~{(t.get('dram_bytes') or 0) / 1e9:.1f} GB DRAM, "
          f"{t.get('energy_j') or 0:.0f} J")
    return 0


def cmd_capture_compare(args: argparse.Namespace) -> int:
    from launcher import capture as capture_mod
    result = capture_mod.compare_screenshots(Path(args.a), Path(args.b))
    for r in result["frames"]:
        if r["status"] == "compared":
            print(f"{r['frame_file']}: {100 * r['pixels_differing']:.4f}% pixels differ, max delta {r['max_channel_delta']}")
        else:
            print(f"{r['frame_file']}: {r['status']}")
    print(f"{result['compared']} frame(s) compared; identical={result['identical']}")
    return 0


def cmd_capture_replay_batch(args: argparse.Namespace) -> int:
    from launcher import capture as capture_mod
    session = session_mod.Session.load(args.session)
    files = ([Path(f) for f in args.scenes.split(",")] if args.scenes
             else sorted(Path(session.root).glob("captures/combo/gfxr/*.gfxr")))
    if not files:
        print(f"no combo recordings in {session.root}/captures/combo/gfxr")
        return 1
    profiles = [p for p in args.profiles.split(",") if p]
    if args.detach:
        import time as time_mod

        from core import provenance
        log = Path(session.root) / "logs" / f"replay-batch.{time_mod.strftime('%Y%m%d-%H%M%S')}.log"
        pid = provenance.spawn_detached([a for a in sys.argv if a != "--detach"], log)
        print(f"detached: pid {pid}, {len(files)} recording(s) x {len(profiles)} profile(s); log {log}")
        return 0
    results = capture_mod.replay_batch(session, files, profiles, rgp_every=args.rgp_every,
                                       screenshots=args.screenshots, cooldown_s=args.cooldown, tag=args.tag)
    print(json.dumps(results, indent=2) if args.json else
          "\n".join(f"{r['label']}: {r['state']}" + (" (ran)" if r.get("ran") else "") for r in results))
    return 0 if all(r["state"] == "done" for r in results) else 1


def cmd_capture_inventory(args: argparse.Namespace) -> int:
    from analysis import replay_inventory
    from core import paths as paths_mod
    session = session_mod.Session.load(args.session)
    out = Path(session.root) / "captures" / "replay" / args.label
    record = json.loads((out / "replay.json").read_text(encoding="utf-8"))
    convert = paths_mod.repo_root() / "build/install_gfxr/bin/gfxrecon-convert"
    scan = replay_inventory.scene_scan(session, Path(record["capture"]), convert)
    inv = replay_inventory.inventory(session, out, scan)
    json_path, csv_path = replay_inventory.write(inv, out)
    session.record_artifact(json_path, kind="replay_inventory", producer="analysis.replay_inventory")
    session.record_artifact(csv_path, kind="replay_inventory", producer="analysis.replay_inventory")
    if args.json:
        print(json.dumps({k: v for k, v in inv.items() if k != "rows"}, indent=2, default=str))
        return 0
    for c in inv["captures"]:
        print(f"{c['file']}: replay frame {c['replay_frame']}, join {'OK' if c['join_accepted'] else 'REFUSED'} "
              f"({c['rgp_pipelines']} vs {c['gfxr_alive']}, {c['internal_code_objects']} internal), "
              f"{c['draws']} draws {c['dispatches']} dispatches, submits rgp {c['rgp_cmdbuf_submits']} / "
              f"recording {c['recording_submitted_cbs']}, GPU busy {c['gpu_busy_ms']:.2f} ms")
    sm = inv["summary"]
    print(f"{sm['pipelines_used_in_captured_frames']} of {sm['pipelines_live']} live pipelines ran in the captured frames")
    print("command share: " + ", ".join(f"{k} {v:.1%}" for k, v in sm["feature_command_share"].items() if v is not None))
    print(f"wrote {json_path} and {csv_path}")
    return 0 if all(c["join_accepted"] for c in inv["captures"]) else 1


def cmd_capture_inventory_compare(args: argparse.Namespace) -> int:
    from analysis import replay_inventory
    session = session_mod.Session.load(args.session)
    base = Path(session.root) / "captures" / "replay"
    invs, recs = [], []
    for label in (args.a, args.b):
        inv_meta = json.loads((base / label / "inventory.json").read_text(encoding="utf-8"))
        with open(base / label / "pipelines.csv", encoding="utf-8") as f:
            import csv
            rows = []
            for r in csv.DictReader(f):
                rows.append({k: (int(v) if v.lstrip("-").isdigit() else (None if v == "" else v)) for k, v in r.items()})
        invs.append({**inv_meta, "rows": rows})
        recs.append(json.loads((base / label / "replay.json").read_text(encoding="utf-8")))
    cmp = replay_inventory.compare(invs[0], invs[1], recs[0], recs[1])
    out = base / args.b / f"compare_vs_{args.a}.json"
    out.write_text(json.dumps(cmp, indent=2, default=str), encoding="utf-8")
    session.record_artifact(out, kind="replay_compare", producer="analysis.replay_inventory.compare")
    if args.json:
        print(json.dumps({k: v for k, v in cmp.items() if k != "rows"}, indent=2, default=str))
        return 0
    print(f"{args.b} / {args.a}: {cmp['pipelines_compared']} pipelines, {cmp['commands']} commands in the captured frames")
    print("command-weighted static ratios: " + ", ".join(f"{k} {v:.3f}" for k, v in cmp["command_weighted_ratio"].items() if v))
    print(f"commands whose pipeline changed wave size: {cmp['wave_changed_commands']:.1%}; lower VGPR capacity: "
          f"{cmp['capacity_lower_commands']:.1%}")
    for f in cmp["frames"]:
        tag = "" if f["same_frame"] else f" (B captured frame {f['frame_b']})"
        ratio = f"{f['ratio']:.3f}" if f["ratio"] else "not compared"
        print(f"  frame {f['replay_frame']}: GPU busy {f['busy_ms_a']:.2f} -> {f['busy_ms_b']:.2f} ms ({ratio}){tag}")
    print("frame-window ledger B/A: " + ", ".join(f"{k} {v:.3f}" for k, v in cmp["frame_window_ratio"].items() if v))
    print(f"wrote {out}")
    return 0


def cmd_capture_games(args: argparse.Namespace) -> int:
    from launcher import capture as capture_mod
    rows = capture_mod.games_status(args.min_scenes)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{'game':16} {'api':7} {'inst':5} {'wrap':5} {'policy':9} {'scenes':>6} {'replays':>7}  todo")
    for r in rows:
        todo = ("excluded: " + r["anticheat"] if r["policy"] == "excluded"
                else "install" if not r["installed"]
                else "set launch options" if not r["wrapper"]
                else f"record {r['needs_scenes']} scene(s)" if r["needs_scenes"] else "replay/analyse")
        print(f"{r['game']:16} {r['api']:7} {'yes' if r['installed'] else '-':5} {'yes' if r['wrapper'] else '-':5} "
              f"{r['policy']:9} {r['scenes']:>6} {r['clean_replays']:>7}  {todo}")
    return 0


def _drawtime_report(session, label: str, inventory_label: str | None, frames: str | None) -> dict:
    from analysis import drawtime
    out = Path(session.root) / "captures" / "replay" / label
    inv = None
    if inventory_label:
        inv = Path(session.root) / "captures" / "replay" / inventory_label / "pipelines.csv"
        if not inv.is_file():
            raise SystemExit(f"no inventory {inv}; run `tcc capture inventory` for {inventory_label}")
    sel = None
    if frames:
        a, b = (int(x) for x in frames.split("-"))
        sel = set(range(a, b + 1))
    result = drawtime.report(out / "drawtime", inv, sel)
    for p in drawtime.write(result, out / "drawtime"):
        session.record_artifact(p, kind="drawtime", producer="analysis.drawtime")
    fr = result["frames"]
    busy = [v["busy_ns"] for v in fr.values()]
    print(f"{label}: {result['events']} events in {len(fr)} frame(s), {result['pipelines_created']} pipelines created; "
          f"median frame busy {sorted(busy)[len(busy) // 2] / 1e6:.2f} ms" if busy else f"{label}: no events")
    if "join" in result:
        j = result["join"]
        print(f"join to {inventory_label}/pipelines.csv: {j['events_joined']:.1%} of events, {j['time_joined']:.1%} of time")
    print(f"{'share':>6} {'ms':>8} {'events':>6}  hash              kind      stages        vgpr wave")
    for a in result["table"][:15]:
        print(f"{a['share']:6.1%} {a['incr_ns'] / 1e6:8.3f} {a['events']:6}  {a['driver_hash']:16}  {a['kind']:9} "
              f"{a.get('stages', '-'):13} {a.get('vgpr_max', '-'):>4} {a.get('wave_size', '-')}")
    return result


def _publish_replay_instructions(session, label: str) -> Path:
    from analysis.replay_instruction_inventory import publish

    replay_root = Path(session.root) / 'captures' / 'replay' / label
    snapshot = publish(replay_root / 'drawtime', session.game, label,
                       replay_root / 'instruction-inventory')
    for path in snapshot.iterdir():
        session.record_artifact(path, kind='replay_instruction_inventory',
                                producer='analysis.replay_instruction_inventory')
    print(f'replay-only instruction CSV: {snapshot / "replay-instructions.csv"}')
    return snapshot


def cmd_capture_instruction_inventory(args: argparse.Namespace) -> int:
    _publish_replay_instructions(session_mod.Session.load(args.session), args.label)
    return 0


def cmd_capture_drawtime(args: argparse.Namespace) -> int:
    from launcher import capture as capture_mod
    session = session_mod.Session.load(args.session)
    layer = {"mode": args.mode, "frames": args.frames, "amplify": args.amplify, "top": args.top, "isa": args.isa}
    if args.counters is not None:
        layer.update(counters=args.counters, counters_scope=args.counters_scope,
                     counters_pipelines=args.counters_pipelines)
    capture_mod.replay(session, Path(args.file), args.profile, args.label, screenshots=args.screenshots, layer=layer)
    if args.counters is not None:
        from analysis import replay_counters
        g = replay_counters.load_group(Path(session.root) / "captures" / "replay" / args.label / "drawtime")
        print(f"{args.label}: counter group {g['group']} ({', '.join(g['names'])}): {len(g['rows'])} query rows")
        return 0
    _drawtime_report(session, args.label, args.inventory_label, args.report_frames)
    if args.isa:
        _publish_replay_instructions(session, args.label)
    return 0


def cmd_capture_drawtime_report(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    _drawtime_report(session, args.label, args.inventory_label, args.report_frames)
    return 0


def _add_capture_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_cap = sub.add_parser("capture", parents=[common],
                           help="option B: replay GFXReconstruct captures under compiler profiles")
    cap_sub = p_cap.add_subparsers(dest="capture_action", required=True)
    p = cap_sub.add_parser('instruction-inventory', parents=[common],
                          help='feed the separate instruction CSV from an existing --isa scene replay')
    p.add_argument('--session', required=True)
    p.add_argument('--label', required=True)
    p.set_defaults(func=cmd_capture_instruction_inventory)
    p = cap_sub.add_parser("replay", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--file", required=True, help=".gfxr capture (e.g. from `tcc bench run --capture gfxr`)")
    p.add_argument("--profile", required=True)
    p.add_argument("--label", required=True, help="fresh name under <session>/captures/replay/")
    p.add_argument("--rgp-frame", type=int, default=None, help="also write an RGP capture of this replay frame")
    p.add_argument("--rgp-every", type=int, default=None,
                   help="RGP burst from the first frame, every N frames (matches a combo capture's links)")
    p.add_argument("--rgp-frames", type=int, default=None, help="burst length in frames (default 200)")
    p.add_argument("--screenshots", default=None,
                   help="frames to screenshot, e.g. 1,41,81,121,161,200 (default: every frame)")
    p.add_argument("--loop-frame", type=int, default=None)
    p.add_argument("--loop-count", type=int, default=None)
    p.set_defaults(func=cmd_capture_replay)
    p = cap_sub.add_parser("compare", parents=[common], help="pixel agreement of two replays' screenshots")
    p.add_argument("--a", required=True, help="screenshots dir of the first replay")
    p.add_argument("--b", required=True, help="screenshots dir of the second replay")
    p.set_defaults(func=cmd_capture_compare)
    p = cap_sub.add_parser("replay-batch", parents=[common],
                           help="replay every recording x profile, resumable, stops on a GPU reset")
    p.add_argument("--session", required=True)
    p.add_argument("--scenes", default=None, help="comma-separated .gfxr files (default: all combo recordings)")
    p.add_argument("--profiles", default="stock,stock,stock-wave32",
                   help="repeat a profile for an A/A pair (default stock,stock,stock-wave32)")
    p.add_argument("--rgp-every", type=int, default=40)
    p.add_argument("--screenshots", default="1,41,81,121,161,200")
    p.add_argument("--cooldown", type=float, default=60)
    p.add_argument("--tag", default="", help="label suffix for a batch under a changed replay configuration")
    p.add_argument("--detach", action="store_true", help="run in a new session, logging to <session>/logs/")
    p.set_defaults(func=cmd_capture_replay_batch)
    p = cap_sub.add_parser("inventory", parents=[common],
                           help="per pipeline of a replay: compiled code stats and commands per frame (RGP + recording)")
    p.add_argument("--session", required=True)
    p.add_argument("--label", required=True)
    p.set_defaults(func=cmd_capture_inventory)
    p = cap_sub.add_parser("inventory-compare", parents=[common],
                           help="B/A for two inventoried replays of one recording: code deltas, GPU busy, frame ledger")
    p.add_argument("--session", required=True)
    p.add_argument("--a", required=True, help="baseline replay label")
    p.add_argument("--b", required=True, help="treatment replay label")
    p.set_defaults(func=cmd_capture_inventory_compare)
    p = cap_sub.add_parser("games", parents=[common],
                           help="per game: installed, wrapper, anti-cheat policy, scenes recorded, clean replays")
    p.add_argument("--min-scenes", type=int, default=3)
    p.set_defaults(func=cmd_capture_games)
    p = cap_sub.add_parser("drawtime", parents=[common],
                           help="replay with VK_LAYER_TCC_drawtime: per-draw GPU time joined to the pipeline inventory")
    p.add_argument("--session", required=True)
    p.add_argument("--file", required=True, help=".gfxr capture")
    p.add_argument("--profile", required=True)
    p.add_argument("--label", required=True, help="fresh name under <session>/captures/replay/")
    p.add_argument("--mode", choices=("overlap", "serial", "off"), default="overlap",
                   help="overlap: as the frame runs; serial: RADV_DEBUG=syncshaders (isolated draws); off: layer loaded, no timestamps")
    p.add_argument("--frames", default=None, help="layer frames a-b to instrument (layer frame k = replay frame k+1)")
    p.add_argument("--amplify", default=None, help="<driver pipeline hash>:<K>: re-issue that pipeline's draws K times")
    p.add_argument("--top", choices=("first", "all"), default=None,
                   help="top-of-pipe timestamps: first action per command buffer (overlap default) or every action (serial)")
    p.add_argument("--isa", action="store_true", help="also capture every pipeline's ACO assembly into drawtime/isa/ (cost model)")
    p.add_argument("--counters", type=int, default=None,
                   help="counter mode: record performance-counter group N (one pass; see drawtime/counters.json)")
    p.add_argument("--counters-scope", choices=("command_buffer", "draw"), default="command_buffer")
    p.add_argument("--counters-pipelines", default=None, help="with --counters-scope draw: only these driver hashes")
    p.add_argument("--screenshots", default="1", help="replay frames to screenshot (default 1)")
    p.add_argument("--inventory-label", default=None, help="replay label whose pipelines.csv to join")
    p.add_argument("--report-frames", default=None, help="layer frames a-b for the per-pipeline table")
    p.set_defaults(func=cmd_capture_drawtime)
    p = cap_sub.add_parser("drawtime-report", parents=[common], help="re-analyse a drawtime replay")
    p.add_argument("--session", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--inventory-label", default=None)
    p.add_argument("--report-frames", default=None)
    p.set_defaults(func=cmd_capture_drawtime_report)


def _add_bench_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_bench = sub.add_parser("bench", parents=[common], help="benchmark capture flow")
    bench_sub = p_bench.add_subparsers(dest="bench_action", required=True)

    p = bench_sub.add_parser("run", parents=[common])
    p.add_argument("--game", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--session", default=None, help="reuse an existing session (default: create one)")
    p.add_argument("--scene", default=None)
    p.add_argument("--ttl", type=int, default=240)
    p.add_argument("--args", default=None, help="extra launch args")
    p.add_argument("--exe-override", default=None)
    p.add_argument("--exe-match", default=None)
    p.add_argument("--no-wait", action="store_true", help="don't block on game exit")
    p.add_argument("--no-foz", action="store_true", help="skip foz before/after snapshots")
    p.add_argument("--capture", choices=["rgp", "gfxr", "combo"], default=None,
                   help="what Ctrl+Shift+F9 captures: rgp = the frame on screen; gfxr = a replayable "
                        "recording of --capture-frames frames; combo = both, with an RGP capture every "
                        "--rgp-every frames inside the recording (launcher/capture.py)")
    p.add_argument("--capture-frames", type=int, default=None,
                   help="frames recorded per press (default 30 for gfxr, 200 for combo)")
    p.add_argument("--rgp-every", type=int, default=40, help="combo: RGP capture every N frames of the recording")
    p.add_argument("--no-dxr", action="store_true",
                   help="hide D3D12 ray tracing (VKD3D_CONFIG=nodxr); prefer turning RT off in the game's settings")
    p.set_defaults(func=cmd_bench_run)

    p = bench_sub.add_parser("attach", parents=[common],
                             help="re-attach to a running game from an earlier bench run: telemetry until exit, "
                                  "then collect its captures")
    p.add_argument("--session", required=True)
    p.add_argument("--capture", choices=["rgp", "gfxr", "combo"], default=None)
    p.set_defaults(func=cmd_bench_attach)

    p = bench_sub.add_parser("shaders", parents=[common],
                             help="Metric 3: run the corpus as a GPU workload (native-Vulkan titles)")
    p.add_argument("--session", required=True)
    p.add_argument("--game", required=True)
    p.add_argument("--compilers", default="stock,custom", help="comma-separated driver labels")
    p.add_argument("--top", type=int, default=None, help="limit to N pipelines")
    p.add_argument("--warmup", type=int, default=50)
    p.add_argument("--iterations", type=int, default=200)
    p.add_argument("--repetitions", type=int, default=4)
    p.add_argument("--invocations", type=int, default=1 << 20)
    p.add_argument("--arena-mb", type=int, default=256)
    p.add_argument("--batch", type=int, default=25,
                   help="pipelines per process; a GPU fault costs one batch, not the run")
    p.set_defaults(func=cmd_bench_shaders)

    p = bench_sub.add_parser("summarize", parents=[common])
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_bench_summarize)

    p = bench_sub.add_parser("canary", parents=[common],
                             help="build, compile, validate, qualify or time the BK-001 ADD canary")
    p.add_argument("--session", required=True)
    p.add_argument("--arms", required=True, help="numerator,denominator profile labels")
    p.add_argument("--contrast", required=True, help="fresh artifact label")
    p.add_argument("--mode", choices=["build", "compile", "validate", "qualify", "time"], default="time")
    p.add_argument("--control", choices=["normal", "zero-work", "partial-write", "corrupt-output"], default="normal")
    p.add_argument("--qualification", type=Path)
    p.add_argument("--calibration", type=Path)
    p.add_argument("--blocks", type=int, default=10, help="even number of order-balanced blocks")
    p.add_argument("--count", type=int, default=4096)
    p.add_argument("--iterations", type=int, default=100)
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--repetitions", type=int, default=10)
    p.set_defaults(func=cmd_bench_canary)


def cmd_isa_extract(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    if args.hash:
        hashes = list(args.hash)
    else:
        top = mine_mod.rank(session, driver=args.driver, top=args.top, rank_by="score")
        hashes = list(dict.fromkeys(top["pipeline_hash"].astype(str)))
    print(f"disassembling {len(hashes)} shader(s) under {args.driver}...")
    print(isa_mod.extract(session, args.driver, hashes))
    return 0


def cmd_isa_repeat_audit(args: argparse.Namespace) -> int:
    from analysis import isa_repeat_audit

    session = session_mod.Session.load(args.session)
    print(json.dumps(isa_repeat_audit.audit(session, args.label, Path(args.stats), args.sample_size, args.seed,
                                           Path(args.corpus) if args.corpus else None), indent=2))
    return 0


def cmd_isa_inventory_ingest(args: argparse.Namespace) -> int:
    from analysis.compiled_instruction_inventory import ingest
    from analysis.foz_compile_index import job_identity
    from analysis.instruction_inventory import measured_map

    identity = job_identity(args.foz, args.replayer, args.compiler, args.profile,
                            args.selection, args.environment,
                            paths_mod.repo_root() / 'src/analysis/instruction_inventory.py')
    result = ingest(args.root, args.game, identity, args.dump, args.stats, args.coverage,
                    measured_map(), replace_game=args.replace_game, cleanup=args.cleanup_staging)
    print(json.dumps(result, indent=2))
    return 0


def cmd_isa_inventory_build(args: argparse.Namespace) -> int:
    from analysis.foz_instruction_worker import process

    session = session_mod.Session.load(args.session)
    corpus = args.foz if args.foz else corpus_mod.corpus_foz(session.game)
    print(json.dumps(process(session, corpus, args.root, batch_size=args.batch_size,
                             max_batches=args.max_batches, selection=args.selection), indent=2))
    return 0


def cmd_isa_metrics(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    rows = isa_mod.parse_dir(session.subdir("isa") / args.driver)
    summary = isa_mod.summarize(rows)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        for k, v in summary.items():
            print(f"{k:24} {v}")
    return 0


def cmd_isa_diff(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    out = isa_mod.diff_dirs(session, args.a, args.b)
    payload = json.loads(Path(out).read_text(encoding="utf-8"))
    print(f"compared {payload['shaders_compared']} shader(s); "
          f"{payload['shaders_changed']} changed instruction mix")
    print(f"⚠️  {payload['caveat']}")
    print(out)
    return 0


def cmd_isa_costmodel(args: argparse.Namespace) -> int:
    import csv as csv_mod

    from analysis import costmodel
    ops = costmodel.load_ops()
    if args.file:
        rep = costmodel.analyse(Path(args.file).read_text(errors="replace").splitlines(), wave=args.wave,
                                level=args.level, ops=ops)
        if args.json:
            print(json.dumps(rep, indent=2, default=str))
            return 0
        for lp in rep["loops"]:
            print(f"loop {lp['from']}..{lp['to']}: {lp['instructions']} instr, {lp['cycles_per_iteration']:.1f} cycles/iteration "
                  f"({lp['bound']}-bound, issue {lp['issue_cycles']}); critical path: {' '.join(lp['critical_path'][:16])}")
        for b in rep["blocks"]:
            print(f"block {b['label']}: {b['instructions']} instr, {b['cycles']:.1f} cycles")
        print(f"unknown opcodes: {rep['unknown_share']:.2%} {rep['unknown']}")
        return 0
    if args.dump:
        rows = costmodel.report_dump(Path(args.dump).read_text(errors="replace"), level=args.level, ops=ops)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        cols = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("index", "stage", "wave"), k))
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv_mod.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        loops = [r for r in rows if r.get("loops")]
        bound = {}
        for r in loops:
            bound[r["worst_loop_bound"]] = bound.get(r["worst_loop_bound"], 0) + 1
        print(f"{len(rows)} shaders, {len(loops)} with loops ({bound}); wrote {out}")
        return 0
    raise SystemExit("give --file or --dump")


def cmd_isa_pairing(args: argparse.Namespace) -> int:
    """Counterfactual VOPD pairing: why did each eligible pair fail to form?

    Reads a directory of `--target isa` dumps -- either a session's
    <session>/isa/<driver>/ or an explicit --dir -- and re-runs ACO's own
    legality test over adjacent independent VALU pairs.
    """
    if args.dir:
        isa_dir = Path(args.dir)
    else:
        session = session_mod.Session.load(args.session)
        isa_dir = session.subdir("isa") / args.driver
    rows = pairing_mod.analyse_dir(isa_dir)
    if args.json:
        print(json.dumps(pairing_mod.summarize(rows), indent=2))
    else:
        print(pairing_mod.render(rows))
    if args.out:
        print(f"\n{pairing_mod.write_report(Path(args.out), rows)}")
    return 0


def cmd_chart(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    out = chart_mod.generate(session, driver=args.driver)
    print(out)
    print("open it in a browser: weights, terms and grouping are all client-side, "
          "so re-scoring never needs another replay.")
    return 0


def cmd_bench_shaders(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    opts = sb_mod.BenchOptions(
        warmup=args.warmup, iterations=args.iterations, repetitions=args.repetitions,
        invocations=args.invocations, arena_mb=args.arena_mb, batch=args.batch)
    out = sb_mod.run(session, args.game, args.compilers.split(","), opts, top=args.top)
    payload = json.loads(Path(out).read_text(encoding="utf-8"))
    for d, info in payload["drivers"].items():
        print(f"{d:8} coverage={info['coverage']} batches_faulted={info['batches_faulted']}")
    if payload["deltas"]:
        pcts = [x["delta_pct"] for x in payload["deltas"]]
        print(f"delta over {len(pcts)} stable shader(s): "
              f"mean {sum(pcts)/len(pcts):+.3f}%  median {sorted(pcts)[len(pcts)//2]:+.3f}%")
    else:
        print("no stable shader ran under every driver — see coverage above")
    print(f"⚠️  {payload['caveat']}")
    print(out)
    return 0


def cmd_ledger_add(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    stats_dir = session.subdir("stats")
    cmp_json = next(iter(sorted(stats_dir.glob("compare.*.json"))), None)
    sb_json = session.subdir("bench") / f"shaderbench.{args.game}.json"
    bench_json = session.subdir("bench") / "bench_summary.json"
    row = ledger_mod.build_row(session, args.game, compare_json=cmp_json,
                               shaderbench_json=sb_json, bench_summary=bench_json,
                               notes=args.note or "")
    print(ledger_mod.append(row))
    return 0


def cmd_ledger_show(args: argparse.Namespace) -> int:
    rows = ledger_mod.load()
    print(json.dumps(rows, indent=2) if args.json else ledger_mod.render(rows))
    return 0


def _add_ledger_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_l = sub.add_parser("ledger", parents=[common],
                         help="one row per (workload, compiler revision)")
    ls = p_l.add_subparsers(dest="ledger_action", required=True)
    p = ls.add_parser("add", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--game", required=True)
    p.add_argument("--note", default=None)
    p.set_defaults(func=cmd_ledger_add)
    p = ls.add_parser("show", parents=[common])
    p.set_defaults(func=cmd_ledger_show)


def _add_chart_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p = sub.add_parser("chart", parents=[common],
                       help="self-contained offender chart with live re-scoring")
    p.add_argument("--session", required=True)
    p.add_argument("--driver", default=None, help="one driver, or omit for all")
    p.set_defaults(func=cmd_chart)


def _add_isa_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p_isa = sub.add_parser("isa", parents=[common],
                           help="disassemble shaders and count instruction classes")
    isa_sub = p_isa.add_subparsers(dest="isa_action", required=True)

    p = isa_sub.add_parser('inventory-build', parents=[common],
                          help='compile bounded Fossilize batches and resume the static instruction CSV')
    p.add_argument('--session', required=True)
    p.add_argument('--foz', type=Path, default=None)
    p.add_argument('--selection', type=Path, default=None)
    p.add_argument('--batch-size', type=int, default=16)
    p.add_argument('--max-batches', type=int, default=1)
    p.add_argument('--root', type=Path, default=paths_mod.data_dir() / 'analysis/instruction_inventory/compiled')
    p.set_defaults(func=cmd_isa_inventory_build)

    p = isa_sub.add_parser('inventory-ingest', parents=[common],
                          help='hash and ingest an already compiled Fossilize batch into the static CSV')
    p.add_argument('--game', required=True)
    for name in ('foz', 'replayer', 'compiler', 'profile', 'selection', 'environment', 'dump', 'stats', 'coverage'):
        p.add_argument(f'--{name}', type=Path, required=True)
    p.add_argument('--root', type=Path,
                   default=paths_mod.data_dir() / 'analysis' / 'instruction_inventory' / 'compiled')
    p.add_argument('--replace-game', action='store_true', help='activate a changed corpus/compiler epoch for this game')
    p.add_argument('--cleanup-staging', action='store_true', help='remove only marked job staging after publication')
    p.set_defaults(func=cmd_isa_inventory_ingest)

    p = isa_sub.add_parser("extract", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--driver", required=True, choices=["system", "stock", "custom"])
    p.add_argument("--hash", action="append", default=None, help="explicit hash (repeatable)")
    p.add_argument("--top", type=int, default=25, help="or: top N by offender score")
    p.set_defaults(func=cmd_isa_extract)

    p = isa_sub.add_parser("repeat-audit", parents=[common], help="record a bounded, repeat-aware corpus ISA sample")
    p.add_argument("--session", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--stats", required=True, help="recorded per-pipeline stats CSV")
    p.add_argument("--corpus", default=None, help="explicit frozen corpus, otherwise the session game's corpus")
    p.add_argument("--sample-size", type=int, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(func=cmd_isa_repeat_audit)

    p = isa_sub.add_parser("metrics", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--driver", required=True)
    p.set_defaults(func=cmd_isa_metrics)

    p = isa_sub.add_parser("diff", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.set_defaults(func=cmd_isa_diff)

    p = isa_sub.add_parser("costmodel", parents=[common],
                           help="static cost model: critical path, loop steady state and bound per shader (join tooling T2)")
    p.add_argument("--file", default=None, help="one shader's ACO assembly (runner *.ir2.txt or drawtime isa/*.txt)")
    p.add_argument("--dump", default=None, help="a RADV_DEBUG=asm dump (e.g. a repeat-audit stderr log): per-shader CSV")
    p.add_argument("--out", default=None, help="CSV path for --dump")
    p.add_argument("--wave", type=int, choices=(32, 64), default=64)
    p.add_argument("--level", choices=("L0", "L0_1line", "GL1", "L2", "IC", "VRAM"), default="L0",
                   help="cache level assumed for VMEM loads")
    p.set_defaults(func=cmd_isa_costmodel)
    p = isa_sub.add_parser("pairing", parents=[common],
                           help="why each VOPD-eligible pair did or did not form")
    p.add_argument("--session", default=None)
    p.add_argument("--driver", default="stock")
    p.add_argument("--dir", default=None, help="an ISA dump directory, instead of a session")
    p.add_argument("--out", default=None, help="write the full JSON report here")
    p.set_defaults(func=cmd_isa_pairing)


def _add_compare_parser(sub: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    p = sub.add_parser("compare", parents=[common], help="diff two stats tables (Metric 1)")
    p.add_argument("--session", default=None)
    p.add_argument("--a", required=True, help="driver label or path to stats CSV")
    p.add_argument("--b", required=True, help="driver label or path to stats CSV")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_compare)


# ---------------------------------------------------------------------------
# gpu clock control and canary timing (core.gpuclock / benchmark.canary)
# ---------------------------------------------------------------------------


def cmd_gpu_clock_status(args: argparse.Namespace) -> int:
    dev = gpuclock_mod.find_amd_device()
    state = gpuclock_mod.read_state(dev)
    state["lease"] = str(gpuclock_mod.lease_path())
    if args.json:
        print(json.dumps(state, indent=2))
    else:
        active = state["sclk"]["active_index"]
        print(f"{dev.card} {dev.device_id}: level={state['level']} writable={state['writable']} "
              f"active_sclk={state['sclk']['states'][active]['clock'] if active is not None else '?'} "
              f"temp={state.get('edge_temp_c')}C")
        if not state["writable"]:
            print("gate 4 (clock control) is unmet for this user: run `tcc gpu clock setup --print`")
    return 0 if state["writable"] else 1


def cmd_gpu_clock_check(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    record = gpuclock_mod.check(session)
    print(json.dumps(record if args.json else {"card": record["card"],
          "pinned_level": record["pinned"]["level"],
          "restored_level": record["restored"]["level"]}, indent=2))
    return 0


def cmd_gpu_clock_setup(args: argparse.Namespace) -> int:
    print(gpuclock_mod.setup_text(), end="")
    return 0


def cmd_gpu_env(args: argparse.Namespace) -> int:
    """Preflight the machine, and optionally prove the pin holds.

    Exit 1 when the machine is not fit to time on. That is the point: this is
    meant to gate a script, not to be read and ignored.
    """
    dev = gpuclock_mod.find_amd_device()
    report = gpuenv_mod.preflight(dev)
    proof = None
    if args.prove:
        if not args.session:
            raise TccError("--prove records device state changes and needs --session")
        if not report.passed:
            raise TccError("refusing to pin: the read-only preflight failed "
                           f"({', '.join(g.id for g in report.failed)}); fix those first")
        session = session_mod.Session.load(args.session)
        proof = gpuenv_mod.prove_control(session, dev, dwell_s=args.dwell,
                                        samples=args.samples)
        path = session.subdir("bench") / "gpuenv" / f"control-proof-{args.label or 'proof'}.json"
        if path.exists():
            raise TccError(f"refusing to overwrite an existing proof: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"preflight": report.to_dict(), "proof": proof}
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        session.record_artifact(path, kind="gpu_control_proof", producer="tcc gpu env",
                                confidence="exact")
        proof["artifact_path"] = str(path)
    if args.json:
        print(json.dumps({"preflight": report.to_dict(), "proof": proof}, indent=2))
    else:
        print(gpuenv_mod.format_report(report, proof))
    if not report.passed:
        return 1
    return 0 if proof is None or proof["held"] else 1


def _add_gpu_parser(sub, common) -> None:
    p_gpu = sub.add_parser("gpu", parents=[common], help="recorded GPU device/clock control")
    gpu_sub = p_gpu.add_subparsers(dest="gpu_command")
    p_clock = gpu_sub.add_parser("clock", parents=[common])
    clock_sub = p_clock.add_subparsers(dest="clock_command")
    clock_sub.add_parser("status", parents=[common],
                         help="device, level, active sclk, sensors, and whether pinning is possible"
                         ).set_defaults(func=cmd_gpu_clock_status)
    p = clock_sub.add_parser("check", parents=[common],
                             help="pin, verify and restore once, recording both steps")
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_gpu_clock_check)
    p = clock_sub.add_parser("setup", parents=[common],
                             help="print (never run) the one-time privilege grant for gate 4")
    p.add_argument("--print", action="store_true",
                   help="default and only behavior; this command never applies the grant")
    p.set_defaults(func=cmd_gpu_clock_setup)
    p = gpu_sub.add_parser("env", parents=[common],
                           help="is this machine fit to time on right now? (gates E1-E9)")
    p.add_argument("--check", action="store_true",
                   help="default and only read-only behavior; changes nothing on the device")
    p.add_argument("--prove", action="store_true",
                   help="additionally pin, hold and sample the clock, then restore (needs --session)")
    p.add_argument("--session", help="required with --prove; records pin/dwell/restore")
    p.add_argument("--label", help="artifact name for the recorded proof")
    p.add_argument("--dwell", type=float, default=gpuenv_mod.DWELL_S,
                   help="seconds to hold the pin while sampling")
    p.add_argument("--samples", type=int, default=gpuenv_mod.DWELL_SAMPLES,
                   help="sclk samples taken during the dwell")
    p.set_defaults(func=cmd_gpu_env)


def cmd_bench_canary(args: argparse.Namespace) -> int:
    session = session_mod.Session.load(args.session)
    arms = [a.strip() for a in args.arms.split(",")]
    if len(arms) != 2 or not all(arms):
        raise TccError("--arms takes two explicit profile labels")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.contrast):
        raise TccError("--contrast must be a simple artifact name")
    out = session.subdir("bench") / "canary" / f"{args.contrast}_summary.json"
    if out.exists():
        raise TccError(f"refusing to overwrite an existing summary: {out}")
    if args.mode == "build":
        result = canary_mod.build_canary(session)
    elif args.mode == "qualify":
        result = canary_mod.qualify_canary(session, arms, args.contrast)
    else:
        cfg = canary_mod.CanaryConfig(count=args.count, iterations=args.iterations,
                                      warmup=args.warmup, repetitions=args.repetitions,
                                      mode=args.mode, control=args.control)
        if args.mode == "time":
            result = canary_mod.run_timed_contrast(session, arms[0], arms[1], args.contrast,
                        num_blocks=args.blocks, cfg=cfg, qualification=args.qualification,
                        calibration=args.calibration)
        else:
            result = {"mode": args.mode, "records": [
                canary_mod.run_canary_dispatch(session, profile, f"{args.contrast}_{i}", cfg)
                for i, profile in enumerate(arms)]}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    session.record_artifact(out, kind="canary_summary", producer="tcc bench canary", confidence="exact")
    print(json.dumps({"mode": args.mode, "summary": str(out),
                      **{k: result[k] for k in ("correctness_passed", "effect_passed", "median_ratio")
                         if k in result}}, indent=2))
    return 1 if result.get("effect_passed") is False else 0


# ---------------------------------------------------------------------------
# microbenchmarks (src/microbench/<name>/): each one owns its shader, oracle,
# runner and gates. This router only dispatches into the folder; it must never
# grow benchmark logic, and it must never call another benchmark's code.
# ---------------------------------------------------------------------------


def _add_microbench_parser(sub, common) -> None:
    p_mb = sub.add_parser("microbench", parents=[common],
                          help="self-contained microbenchmarks (one folder each)")
    mb_sub = p_mb.add_subparsers(dest="microbench")
    p = mb_sub.add_parser("fma-operand", parents=[common],
                          help="MB-065 independent runner build and target ISA compile")
    p.add_argument("--session", required=True)
    p.add_argument("--mode", required=True, choices=["build", "compile", "validate", "compare-loops", "calibration-fit"])
    p.add_argument("--label", help="fresh compile artifact label")
    p.add_argument("--compile-record", type=Path, help="passing compile record for validation")
    p.add_argument("--plain-isa", type=Path, help="compare-loops: retained plain shader assembly")
    p.add_argument("--clocked-isa", type=Path, help="compare-loops: retained instrumented assembly")
    p.add_argument("--calibration-records", type=Path, help="calibration-fit: JSON blocks of timed record directories")
    p.add_argument("--fault", action="store_true", help="validate the injected extra-FMA control")
    p.add_argument("--control", choices=("normal", "zero-work", "partial-write", "corrupt-output"), default="normal",
                   help="validate: output-oracle negative control")
    p.add_argument("--pattern", type=int, choices=(0, 1, 2), default=0)
    p.add_argument("--chains", type=int, choices=(1, 2, 4, 8, 16), default=8)
    p.add_argument("--subgroup-size", type=int, choices=(32, 64), default=32)
    p.add_argument("--clock", type=int, choices=(0, 8), default=0)
    p.set_defaults(func=cmd_microbench_fma_operand)
    p = mb_sub.add_parser("vopd-operands", parents=[common],
                          help="A1 VOPD operand fixtures and exact-output kernel qualification")
    p.add_argument("--session", required=True)
    p.add_argument("--mode", choices=["audit-fixtures", "generate", "qualify", "validate", "explore", "compare-backends", "bank-probe"], required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--qualification", type=Path)
    p.add_argument("--profile", default="stock-wave32")
    p.add_argument("--subgroup-size", type=int, choices=(32,), default=32)
    p.add_argument("--qualifications", help="explore: profile=report,... (first profile is the reference)")
    p.add_argument("--cases", help="explore: comma-separated manifest cases")
    p.add_argument("--profiles", help="compare-backends: profile slots with @32")
    p.add_argument("--geometries", default="full,low", help="explore: full,low")
    p.add_argument("--blocks", type=int, default=6)
    p.set_defaults(func=cmd_microbench_vopd_operands)
    p = mb_sub.add_parser("pattern-attack", parents=[common],
                          help="corpus-informed exact-oracle kernels (compile/validate; exploratory timing via explore)")
    p.add_argument("--session", required=True)
    p.add_argument("--mode", required=True, choices=["spec", "generate", "qualify", "validate", "explore", "compare-backends"])
    p.add_argument("--label", required=True, help="fresh simple artifact label")
    p.add_argument("--spec", type=Path, help="frozen descriptive pattern spec for generate")
    p.add_argument("--manifest", type=Path, help="generated kernel manifest")
    p.add_argument("--qualification", type=Path, help="compile-only qualification for validate")
    p.add_argument("--profile", default="stock-wave32")
    p.add_argument("--subgroup-size", type=int, choices=(32, 64), default=0)
    p.add_argument("--qualifications", help="explore: profile@N=report,... (first slot is the reference)")
    p.add_argument("--cases", help="explore: comma-separated manifest cases")
    p.add_argument("--profiles", help="compare-backends: profile slots with @32 or @64")
    p.add_argument("--geometries", default="full,low")
    p.add_argument("--blocks", type=int, default=6)
    p.set_defaults(func=cmd_microbench_pattern_attack)
    p = mb_sub.add_parser("mechanisms", parents=[common],
                          help="MB-013..020 mechanism ladders (exploratory, telemetry, A/A twin)")
    p.add_argument("--session", default=None)
    p.add_argument("--mode", choices=["build", "list", "static", "explore", "compare-backends", "select-fault", "address-fault", "address-observe", "probe-fault", "probe-fault-volatile", "scalar-density-fault", "scalar-density-impulse", "pointer-fault", "permutation-fault", "integer-fault", "nonlinear-fault", "fp32-chain-fault", "fp16-chain-fault", "fma-chain-fault", "transuse-fault", "transuse-gap-fault", "transuse-marker-fault", "lds-private-fault", "lds-ordered-fault", "lds-exchange-fault", "lds-fixed-fault", "branch-select-fault", "clock-twin-pilot", "clock-twin-fault", "quiet-plan", "quiet-step", "quiet-load", "quiet-report"], default="explore",
                   help="static: compile, signature gate, controls and exact validation, no timing")
    p.add_argument("--ladder", default=None, help="ladder id from src/microbench/mechanisms/ladders.json")
    p.add_argument("--label", default=None)
    p.add_argument("--blocks", type=int, default=None)
    p.add_argument("--profiles", help="compare-backends and fault checks: profile slots, optionally @32 or @64")
    p.add_argument("--values", help="compare-backends: comma-separated subset of ladder values")
    p.add_argument("--validation-iterations", type=int, help="compare-backends: untimed iterations, divisible by ladder step")
    p.add_argument("--unit", default=None, help="quiet-step: unit id, or a comma-separated pack run in one quiet run (e.g. MB-039.full,MB-039.low)")
    p.add_argument("--units", default=None, help="quiet-plan: comma-separated unit ids")
    p.add_argument("--seconds", type=float, default=10.0, help="quiet-load: load duration in seconds")
    p.set_defaults(func=cmd_microbench_mechanisms)
    p = mb_sub.add_parser("fp32-vopd", parents=[common],
                          help="two independent FP32 add chains: build, qualify or time B/C")
    p.add_argument("--session", required=True)
    p.add_argument("--mode", required=True,
                   choices=["build", "compile", "validate", "qualify", "pilot",
                            "calibrate", "time", "explore", "cache-sweep", "report", "compare-backends"])
    p.add_argument("--label", help="fresh artifact label; required except for --mode build")
    p.add_argument("--case", default="primary", help="frozen case name from experiment.json")
    p.add_argument("--control", default="normal",
                   choices=["normal", "zero-work", "partial-write", "corrupt-output"])
    p.add_argument("--arm", help="single profile for compile/validate/pilot/calibrate")
    p.add_argument("--qualification", type=Path, help="recorded qualification JSON")
    p.add_argument("--calibration", type=Path, help="recorded independent A/A JSON")
    p.add_argument("--blocks", type=int, default=20,
                   help="even number of order-balanced blocks (explore: default from explore.json)")
    p.add_argument("--profiles", help="explore: subset of explore.json profiles; compare-backends: two or more profiles")
    p.add_argument("--cases", help="explore: comma-separated subset of explore.json cases")
    p.add_argument("--unroll", type=int, default=1,
                   help="explore: loop body written out U times (kernel_unroll.comp; 1 = kernel.comp)")
    p.add_argument("--mix", type=int, choices=[1, 2, 3, 4, 5, 6],
                   help="explore: opcode ladder kernel_mix.comp (1 fma, 2 mul, 3 int, 4 trans, "
                        "5 Armored Core VI's dense mix, 6 the same with its memory share)")
    p.add_argument("--wset", type=int,
                   help="explore --mix 6: log2 of the probe working set in vec4 (16 B) elements")
    p.add_argument("--memory", choices=["host", "vram"], default="host",
                   help="explore: buffer placement (host = system RAM over PCIe, as qualified)")
    p.set_defaults(func=cmd_microbench_fp32_vopd)


def cmd_microbench_fma_operand(args: argparse.Namespace) -> int:
    from microbench.fma_operand import build, calibration, compile, loop_compare, validate
    session = session_mod.Session.load(args.session)
    if args.mode == "build":
        result = build.build(session)
    elif args.mode == "compile":
        result = compile.case(session, args.label, args.pattern, args.chains, args.subgroup_size, args.clock)
    elif args.mode == "compare-loops":
        if args.plain_isa is None or args.clocked_isa is None:
            raise build.FmaOperandError("compare-loops requires --plain-isa and --clocked-isa")
        result = loop_compare.record(session, args.label, args.plain_isa, args.clocked_isa, args.pattern, args.chains)
    elif args.mode == "calibration-fit":
        if args.calibration_records is None:
            raise calibration.CalibrationError("calibration-fit requires --calibration-records")
        result = calibration.record_fit(session, args.label, args.calibration_records)
    else:
        if args.compile_record is None:
            raise build.FmaOperandError("validation requires --compile-record")
        result = validate.case(session, args.label, args.compile_record, args.fault, args.control)
    print(json.dumps(result, indent=2))
    return 0


def cmd_microbench_mechanisms(args: argparse.Namespace) -> int:
    from microbench.mechanisms import explore as mech_explore
    from microbench.mechanisms import run as mech_run
    if args.validation_iterations is not None and args.mode != "compare-backends":
        raise mech_run.MechanismsError("--validation-iterations requires --mode compare-backends")
    if args.mode == "list":
        for k, v in mech_explore.definition()["ladders"].items():
            print(f"{k}: {v['question']}")
        return 0
    if args.mode in ("quiet-plan", "quiet-step", "quiet-load", "quiet-report"):
        from microbench.mechanisms import quiet
        if args.mode == "quiet-report":
            if not args.label:
                raise mech_run.MechanismsError("quiet-report requires --label")
            res = quiet.report(args.label)
            print(json.dumps({"units": len(res["units"]), "rows": len(res["rows"]), "output": str(quiet.root(args.label) / "report" / "summary.json")}, indent=2))
            return 0
        if not args.session:
            raise mech_run.MechanismsError(f"{args.mode} requires --session")
        session = session_mod.Session.load(args.session)
        if args.mode == "quiet-plan":
            if not args.label:
                raise mech_run.MechanismsError("quiet-plan requires --label")
            only = [u.strip() for u in args.units.split(",")] if args.units else None
            res = quiet.plan(session, args.label, only=only)
            print(json.dumps({"planned": len(res["units"]), "output": str(quiet.root(args.label) / "plan.json")}, indent=2))
            return 0
        if args.mode == "quiet-step":
            if not args.label or not args.unit:
                raise mech_run.MechanismsError("quiet-step requires --label and --unit")
            res = quiet.step(session, args.label, args.unit)
            print(json.dumps({"units": res["units"], "block": res["block"], "elapsed_s": res["elapsed_s"], "rows": len(res["rows"])}, indent=2))
            return 0
        if args.mode == "quiet-load":
            res = quiet.load(session, float(args.seconds))
            print(json.dumps(res, indent=2))
            return 0
    if not args.session:
        raise mech_run.MechanismsError(f"{args.mode} requires --session")
    session = session_mod.Session.load(args.session)
    if args.mode == "build":
        print(json.dumps(mech_run.build(session), indent=2))
        return 0
    if args.mode in ("clock-twin-pilot", "clock-twin-fault"):
        from microbench.mechanisms import clock_twin
        owner = clock_twin.pilot if args.mode == "clock-twin-pilot" else clock_twin.fault_pilot
        result = owner(session, args.label, [p.strip() for p in args.profiles.split(",")])
        print(json.dumps({"cases": len(result["rows"]), "timing": result["timing"]}))
        return 0
    if args.mode in ("select-fault", "address-fault", "address-observe", "probe-fault", "probe-fault-volatile", "scalar-density-fault", "scalar-density-impulse", "pointer-fault", "permutation-fault", "integer-fault", "nonlinear-fault", "fp32-chain-fault", "fp16-chain-fault", "fma-chain-fault", "transuse-fault", "transuse-gap-fault", "transuse-marker-fault", "lds-private-fault", "lds-ordered-fault", "lds-exchange-fault", "lds-fixed-fault", "branch-select-fault"):
        from microbench.mechanisms import (
            address_fault,
            address_observe,
            fp32_chain_fault,
            integer_fault,
            nonlinear_fault,
            probe_fault,
            scalar_density_fault,
            scalar_density_impulse,
            select_fault,
        )

        if not args.label or not args.profiles:
            raise mech_run.MechanismsError(f"{args.mode} needs --label and --profiles")
        owner = {"select-fault": select_fault, "address-fault": address_fault,
                 "address-observe": address_observe, "probe-fault": probe_fault,
                 "probe-fault-volatile": probe_fault, "scalar-density-fault": scalar_density_fault, "scalar-density-impulse": scalar_density_impulse, "pointer-fault": probe_fault,
                 "permutation-fault": probe_fault, "integer-fault": integer_fault,
                 "nonlinear-fault": nonlinear_fault, "fp32-chain-fault": fp32_chain_fault,
                 "fp16-chain-fault": fp32_chain_fault, "fma-chain-fault": fp32_chain_fault,
                 "transuse-fault": fp32_chain_fault, "transuse-gap-fault": fp32_chain_fault,
                 "transuse-marker-fault": fp32_chain_fault, "lds-private-fault": fp32_chain_fault,
                 "lds-ordered-fault": fp32_chain_fault, "lds-exchange-fault": fp32_chain_fault,
                 "lds-fixed-fault": fp32_chain_fault, "branch-select-fault": fp32_chain_fault}[args.mode]
        slots = [p.strip() for p in args.profiles.split(",")]
        if args.mode == "scalar-density-impulse":
            result = owner.check(session, args.label, slots, ladder=args.ladder or "MB-050")
        elif args.mode == "probe-fault-volatile":
            result = owner.check(session, args.label, slots, volatile=True)
        elif args.mode == "pointer-fault":
            result = owner.check(session, args.label, slots, pointer=True)
        elif args.mode == "permutation-fault":
            result = owner.check(session, args.label, slots, permuted=True)
        elif args.mode == "fp16-chain-fault":
            result = owner.check(session, args.label, slots, fp16=True)
        elif args.mode == "fma-chain-fault":
            result = owner.check(session, args.label, slots, fma=True)
        elif args.mode == "transuse-fault":
            result = owner.check(session, args.label, slots, transuse=True)
        elif args.mode == "transuse-gap-fault":
            result = owner.check(session, args.label, slots, transuse_gap=True)
        elif args.mode == "transuse-marker-fault":
            result = owner.check(session, args.label, slots, transuse_marker=True)
        elif args.mode == "lds-private-fault":
            result = owner.check(session, args.label, slots, lds=True)
        elif args.mode == "lds-ordered-fault":
            result = owner.check(session, args.label, slots, lds_ordered=True)
        elif args.mode == "lds-exchange-fault":
            result = owner.check(session, args.label, slots, lds_exchange=True)
        elif args.mode == "lds-fixed-fault":
            result = owner.check(session, args.label, slots, lds_fixed=True)
        elif args.mode == "branch-select-fault":
            result = owner.check(session, args.label, slots, branch=True)
        else:
            result = owner.check(session, args.label, slots)
        print(json.dumps(result, indent=2) if args.json else json.dumps({
            "output": str(mech_run.artifacts_root() / args.mode.replace("-", "_") / args.label / "summary.json"),
            "cases": len(result["results"]), "timing": result["timing"]}, indent=2))
        return 0
    if not args.ladder or not args.label:
        raise mech_run.MechanismsError("explore needs --ladder and --label")
    if args.mode == "compare-backends":
        from microbench.mechanisms import backend_compare

        if not args.profiles:
            raise mech_run.MechanismsError("compare-backends needs --profiles")
        try:
            values = [int(v) for v in args.values.split(",")] if args.values else None
        except ValueError as exc:
            raise mech_run.MechanismsError("--values must contain integers") from exc
        result = backend_compare.compare(session, args.ladder, args.label,
                                         [p.strip() for p in args.profiles.split(",")], values,
                                         validation_iterations=args.validation_iterations)
        headline = {
            "output": str(mech_run.artifacts_root() / "backend_compare" / args.label / "summary.json"),
            "cases": len(result["results"]),
            "signatures_passed": sum(row["signature_passed"] for row in result["results"]),
            "timing": result["timing"],
        }
        if any("work_loop_passed" in row for row in result["results"]):
            headline["work_loops_passed"] = sum(bool(row.get("work_loop_passed")) for row in result["results"])
        print(json.dumps(result, indent=2) if args.json else json.dumps(headline, indent=2))
        return 0
    result = mech_explore.explore(session, args.ladder, args.label, blocks=args.blocks,
                                  timing=args.mode == "explore")
    print(json.dumps(result, indent=2, default=str) if args.json else mech_explore.format_summary(result))
    return 0


def cmd_microbench_pattern_attack(args: argparse.Namespace) -> int:
    from microbench.pattern_attack import command

    print(json.dumps(command.execute(args), indent=2))
    return 0


def cmd_microbench_vopd_operands(args: argparse.Namespace) -> int:
    from microbench.vopd_operands import command

    print(json.dumps(command.execute(args), indent=2))
    return 0


def cmd_microbench_fp32_vopd(args: argparse.Namespace) -> int:
    if args.mode == "report":
        # Read-only over recorded runs; --label is a comma-separated list.
        if not args.label:
            raise TccError("--label names the recorded run(s) to report")
        print(fp32_vopd_report.format_report([fp32_vopd_report.report(x) for x in args.label.split(",")]))
        return 0
    session = session_mod.Session.load(args.session)
    if args.mode == "build":
        result = fp32_vopd_mod.build(session)
    else:
        if not args.label:
            raise TccError("--label is required for every mode except build")
        summary = fp32_vopd_mod.artifacts_root() / "summaries" / f"{args.label}.json"
        if summary.exists():
            raise TccError(f"refusing to overwrite an existing summary: {summary}")
        arm_b, arm_c = fp32_vopd_mod.arms()
        if args.mode == "compare-backends":
            from microbench.fp32_vopd import backend_compare

            if not args.profiles:
                raise TccError("compare-backends requires --profiles with at least two profile names")
            result = backend_compare.compare(session, args.label, args.case,
                                             [p.strip() for p in args.profiles.split(",")])
        elif args.mode == "cache-sweep":
            result = fp32_vopd_cache_sweep.sweep(session, args.label)
            print(fp32_vopd_cache_sweep.format_summary(result))
        elif args.mode == "explore":
            result = fp32_vopd_explore.explore(
                session, args.label,
                profiles=args.profiles.split(",") if args.profiles else None,
                cases=args.cases.split(",") if args.cases else None,
                blocks=args.blocks if args.blocks != 20 else None, unroll=args.unroll, memory=args.memory, mix=args.mix,
                wset_log2=args.wset)
            print(fp32_vopd_explore.format_summary(result))
        elif args.mode == "qualify":
            result = fp32_vopd_mod.qualify(session, args.label)
        elif args.mode in ("compile", "validate"):
            count, iterations = fp32_vopd_mod.case(args.case)
            result = fp32_vopd_mod.dispatch(session, args.arm or arm_b, args.label, count,
                                            iterations, mode=args.mode, control=args.control)
        elif args.mode == "pilot":
            count, iterations = fp32_vopd_mod.case(args.case)
            timing = fp32_vopd_mod.experiment()["timing"]
            result = fp32_vopd_mod.pilot(session, args.arm or arm_b, args.label, count,
                                         iterations, timing["warmup"], timing["repetitions"])
        elif args.mode == "calibrate":
            arm = args.arm or arm_b
            result = fp32_vopd_mod.timed_contrast(session, arm, arm, args.label, args.blocks,
                                                  qualification=args.qualification)
        else:
            result = fp32_vopd_mod.timed_contrast(session, arm_b, arm_c, args.label, args.blocks,
                                                  qualification=args.qualification,
                                                  calibration=args.calibration)
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        session.record_artifact(summary, kind="fp32_vopd_summary",
                                producer="tcc microbench fp32-vopd", confidence="exact")
        result["summary_path"] = str(summary)
    headline = {"mode": args.mode, **{k: result[k] for k in
                ("summary_path", "correctness_passed", "effect_passed", "resolution_ok")
                if k in result}}
    if "statistics" in result and isinstance(result["statistics"], dict):
        headline.update({k: result["statistics"][k] for k in
                         ("median_ratio", "ci_95_lower", "ci_95_upper", "verdict")
                         if k in result["statistics"]})
    print(json.dumps(headline, indent=2))
    return 1 if result.get("effect_passed") is False else 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    parser = argparse.ArgumentParser(prog="tcc")
    parser.add_argument("--version", action="version", version=f"tcc {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_doctor = sub.add_parser("doctor", parents=[common], help="environment/toolchain health check")
    p_doctor.set_defaults(func=cmd_doctor)

    _add_session_parser(sub, common)
    _add_foz_parser(sub, common)
    _add_stats_parser(sub, common)
    _add_mine_parser(sub, common)
    _add_collect_parser(sub, common)
    _add_gpu_parser(sub, common)
    _add_corpus_parser(sub, common)
    _add_experiment_parser(sub, common)
    _add_data_parser(sub, common)
    _add_profile_parser(sub, common)
    _add_arm_launch_parsers(sub, common)
    _add_bench_parser(sub, common)
    _add_capture_parser(sub, common)
    _add_microbench_parser(sub, common)
    _add_ledger_parser(sub, common)
    _add_chart_parser(sub, common)
    _add_isa_parser(sub, common)
    _add_compare_parser(sub, common)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except TccError as exc:
        # One base class, caught once. The explicit tuple this replaced was
        # edited from a distance and went stale twice -- CompareError and
        # CollectError both reached users as tracebacks.
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
