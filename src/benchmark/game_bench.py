"""Benchmark-run orchestration + MangoHud CSV summarization (Phase 6 slice).

`tcc bench run --game X --profile P` is the one-command capture flow:

  session (new or --session) -> foz snapshot before -> arm profile ->
  launch -> [human plays / triggers the benchmark per the game TOML] ->
  wait for exit -> foz snapshot after + delta -> register MangoHud CSVs ->
  bench_summary.json
From launch to exit the sysfs gpu_metrics table is sampled at 100 Hz into
bench/telemetry.<start>.csv, and bench/telemetry_ledger.<start>.json holds the
whole-session and per-second sums (core.gputelemetry.session_ledger): engine-
active cycles (clock x utilization), DRAM traffic from UMC activity, energy, and
the same over the busy time only. Added 2026-10-25 so a game run under each
compiler profile carries the telemetry the microbenchmarks carry.

Human steps are unavoidable for menu-triggered benchmarks and manual
scenes; everything around them is automated and recorded in the session.

MangoHud CSV layout (tolerant parser -- verified format for 0.6/0.7:
two system-info rows, then a column-header row containing "frametime",
then per-frame rows; frametime is in milliseconds).
"""

from __future__ import annotations

import shlex
import time
from pathlib import Path
from typing import Any

import pandas as pd

from core import config, gputelemetry, util
from core.errors import TccError
from core.session import Session
from launcher import arm as arm_mod
from launcher import capture as capture_mod
from launcher import steam
from shader_extractor import foz


class BenchError(TccError):
    pass


# ---------------------------------------------------------------------------
# MangoHud CSV parsing / summary
# ---------------------------------------------------------------------------


# Frametimes slower than this are pauses, not rendered frames: menu-in,
# load screens, the between-run pause and the results screen that bracket a
# menu-triggered benchmark under autostart_log. A single 57-minute "frame"
# poisons every sum/mean/max stat while percentiles stay intact, so we drop
# them before aggregating and report how many were removed. 200 ms == a 5 fps
# floor; no real RDNA3 benchmark frame is that slow.
PAUSE_FRAMETIME_MS = 200.0


def parse_mangohud_csv(path: Path, pause_ms: float = PAUSE_FRAMETIME_MS) -> dict[str, Any]:
    """Summary metrics for one MangoHud log. Raises BenchError if the file
    doesn't look like a MangoHud log."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    header_idx = next(
        (i for i, line in enumerate(lines[:10]) if "frametime" in line.lower()), None
    )
    if header_idx is None:
        raise BenchError(f"{path}: no 'frametime' column header found; not a MangoHud log?")

    df = pd.read_csv(path, skiprows=header_idx)
    df.columns = [c.strip().lower() for c in df.columns]
    if "frametime" not in df.columns or df.empty:
        raise BenchError(f"{path}: empty or missing frametime column")

    ft_raw = pd.to_numeric(df["frametime"], errors="coerce").dropna()
    if ft_raw.empty:
        raise BenchError(f"{path}: frametime column is non-numeric")

    ft = ft_raw[ft_raw <= pause_ms]
    dropped = int(len(ft_raw) - len(ft))
    if ft.empty:
        raise BenchError(
            f"{path}: every frametime exceeds the {pause_ms:.0f}ms pause floor; "
            "no rendered frames?"
        )

    meta: dict[str, str] = {}
    if header_idx >= 2:  # two system-info rows precede the column header
        keys = [k.strip() for k in lines[0].split(",")]
        vals = [v.strip() for v in lines[1].split(",")]
        # strict=False is correct here: MangoHud's two system-information rows
        # are not guaranteed to have equal cell counts across 0.6/0.7, and the
        # pairs that do line up are all we want. Truncation is the behaviour.
        meta = {k: v for k, v in zip(keys, vals, strict=False) if k and v}

    duration_s = float(ft.sum()) / 1000.0
    summary = {
        "file": str(path),
        "frames": len(ft),
        "raw_frames": len(ft_raw),
        "pause_frames_dropped": dropped,
        "pause_floor_ms": pause_ms,
        "duration_s": round(duration_s, 2),
        "fps_avg": round(len(ft) / duration_s, 2) if duration_s > 0 else None,
        "fps_1pct_low": round(1000.0 / float(ft.quantile(0.99)), 2),
        "fps_01pct_low": round(1000.0 / float(ft.quantile(0.999)), 2),
        "frametime_ms": {
            "avg": round(float(ft.mean()), 3),
            "p50": round(float(ft.quantile(0.50)), 3),
            "p95": round(float(ft.quantile(0.95)), 3),
            "p99": round(float(ft.quantile(0.99)), 3),
            "p999": round(float(ft.quantile(0.999)), 3),
            "max": round(float(ft.max()), 3),
        },
        "system": meta,
    }
    return summary


def summarize(session: Session, only: list[Path] | None = None) -> Path:
    """Parse MangoHud CSVs in <session>/bench/ into bench/bench_summary.json.

    `only` scopes the summary to one run's files. Without it, a second bench in
    the same session folded the previous run's frames into the same summary
    with nothing marking which was which."""
    bench_dir = session.subdir("bench")
    # MangoHud writes a companion <name>_summary.csv next to each log; it has
    # no frametime rows, so it is metadata noise here, not a run.
    csvs = sorted(only) if only is not None else sorted(
        p for p in bench_dir.glob("*.csv") if not p.name.endswith("_summary.csv"))
    if not csvs:
        raise BenchError(f"No CSV files in {bench_dir}; was MangoHud logging toggled during the run?")

    runs = []
    errors = []
    for csv_path in csvs:
        try:
            runs.append(parse_mangohud_csv(csv_path))
            session.record_artifact(csv_path, kind="mangohud_csv", producer="mangohud", confidence="exact")
        except BenchError as exc:
            errors.append(str(exc))

    payload = {"session_id": session.session_id, "runs": runs, "parse_errors": errors}
    out_path = bench_dir / "bench_summary.json"
    util.write_json(out_path, payload)
    session.record_artifact(out_path, kind="bench_summary", producer="tcc bench summarize", confidence="exact")
    return out_path


# ---------------------------------------------------------------------------
# the one-command capture flow
# ---------------------------------------------------------------------------


def _pick_scene(game_cfg: config.GameConfig, scene: str | None) -> str:
    if scene:
        return scene
    for s in game_cfg.scenes:
        if s.kind == "benchmark":
            return s.id
    if game_cfg.scenes:
        return game_cfg.scenes[0].id
    return "adhoc"


def _print_instructions(game_cfg: config.GameConfig, scene_id: str) -> None:
    print("=" * 66)
    print(f"{game_cfg.game.name} -- scene '{scene_id}' "
          f"({game_cfg.benchmark.type}, trigger: {game_cfg.benchmark.trigger})")
    if game_cfg.benchmark.duration_hint_s:
        print(f"expected benchmark duration: ~{game_cfg.benchmark.duration_hint_s}s")
    text = game_cfg.benchmark.instructions.strip()
    if text:
        print("-" * 66)
        print(text)
    for s in game_cfg.scenes:
        if s.id == scene_id and s.protocol_doc:
            print(f"scene protocol: {s.protocol_doc}")
    print("=" * 66)


def _launch_env(game_cfg: config.GameConfig, profile_name: str, capture: str | None, capture_frames: int,
                rgp_every: int, session: Session, no_dxr: bool = False) -> dict[str, str] | None:
    """Overlay for the launch: the container-safe ICD for Steam games, then any capture."""
    env: dict[str, str] = {}
    if game_cfg.game.kind == "steam":
        env.update(capture_mod.container_driver_env(config.load_profile_config(profile_name).driver))
    if capture:
        env.update(capture_mod.capture_env(capture, session.root, capture_frames, rgp_every, no_dxr))
    return env or None


def _write_ledger(session: Session, sampler: gputelemetry.Sampler, telemetry_csv: Path, stamp: str) -> None:
    """Whole-session telemetry sums next to the MangoHud logs; never fatal to the run."""
    try:
        ledger = gputelemetry.session_ledger(sampler.samples)
    except gputelemetry.TelemetryError as exc:
        print(f"telemetry ledger: {exc}")
        return
    # Epoch minus monotonic at write time: bin/tcc-mark.sh logs epoch ns, the
    # samples are CLOCK_MONOTONIC, so a mark's telemetry second is recoverable.
    ledger["epoch_minus_monotonic_ns"] = time.time_ns() - time.monotonic_ns()
    out = session.subdir("bench") / f"telemetry_ledger.{stamp}.json"
    util.write_json(out, ledger)
    for path in (telemetry_csv, out):
        session.record_artifact(path, kind="gpu_telemetry", producer="tcc bench run", confidence="exact")
    for name in ("whole", "busy"):
        t = ledger[name]
        if t:
            print(f"telemetry {name}: {t['held_s']:.0f} s, {t['engine_active_cycles'] / 1e9:.0f} G engine-active "
                  f"cycles, {t['mean_gfxclk_mhz']:.0f} MHz, {t['mean_gfx_activity']:.0f}% activity, "
                  f"UMC {t['mean_umc_activity']:.1f}% (~{t['dram_bytes'] / 1e9:.0f} GB from DRAM, "
                  f"{t['dram_gb_per_s']:.1f} GB/s), {t['energy_j']:.0f} J")


def attach(session_ref: str, capture: str | None = None) -> Session:
    """Re-attach to a game launched by an earlier `bench run` that stopped watching.

    Records telemetry from now until the game exits, then writes the ledger and
    collects that run's captures (the window starts at the session's creation, so
    presses made before attaching are included). Added 2026-10-25, when a launch
    hand-over made `bench run` finish 9 s after launching while the armed game kept
    running."""
    session = Session.load(session_ref)
    game_cfg = config.load_game_config(session.game)
    appid = game_cfg.game.appid
    if appid is None or not steam.is_running(appid):
        raise BenchError(f"{session.game} is not running; nothing to attach to")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    telemetry_csv = session.subdir("bench") / f"telemetry.{stamp}.csv"
    since_ns = int(time.mktime(time.strptime(session.session_id[:15], "%Y%m%d-%H%M%S")) * 1e9)
    print(f"attached to {session.game} (session {session.session_id}); waiting for it to exit")
    sampler = gputelemetry.Sampler(telemetry_csv, interval_s=0.01).__enter__()
    try:
        result = steam.wait_for_exit(appid)
        session.record_step("attach_wait_for_exit", [str(appid)], 0, **result)
        print(f"game exited after {result['elapsed_s']}s of attachment")
    finally:
        sampler.__exit__(None, None, None)
        _write_ledger(session, sampler, telemetry_csv, stamp)
    if capture:
        made = capture_mod.collect(capture, session.root, since_ns, time.time_ns())
        for f in made["files"]:
            session.record_artifact(Path(f["path"]), kind=f"capture_{capture}", producer="tcc bench attach",
                                    confidence="exact")
        print(f"capture {capture}: {len(made['files'])} file(s), {len(made['marks'])} mark(s) pressed, "
              f"{len(made.get('links', []))} RGP capture(s) linked")
    return session


def preflight(game_cfg, capture: str | None) -> None:
    """Refuse a launch that would record nothing or put the user's account at risk."""
    slug = game_cfg.game.slug
    if game_cfg.game.kind == "steam" and game_cfg.game.appid is not None:
        if not steam.wrapper_set(game_cfg.game.appid):
            raise BenchError(f"{slug}: Steam launch options do not route through the tcc wrapper, so the "
                             "armed profile and captures would not reach the game. In Steam -> Properties -> "
                             f"Launch Options, put `{steam.wrapper_launch_option()}` (other KEY=value "
                             "variables may precede it).")
    if capture and game_cfg.capture.policy == "excluded":
        raise BenchError(f"{slug}: capture refused, {game_cfg.capture.anticheat or 'anti-cheat'}: "
                         f"{game_cfg.capture.note}")


def run(
    game_slug: str,
    profile_name: str,
    session_ref: str | None = None,
    scene: str | None = None,
    wait: bool = True,
    do_foz: bool = True,
    ttl_min: int = arm_mod.DEFAULT_TTL_MIN,
    extra_args: str | None = None,
    exe_override: str | None = None,
    exe_match: str | None = None,
    capture: str | None = None,
    capture_frames: int | None = None,
    rgp_every: int = capture_mod.COMBO_RGP_EVERY_DEFAULT,
    no_dxr: bool = False,
) -> Session:
    game_cfg = config.load_game_config(game_slug)
    scene_id = _pick_scene(game_cfg, scene)
    if game_cfg.game.kind == "steam" and game_cfg.game.appid is not None and steam.is_running(game_cfg.game.appid):
        raise BenchError(f"{game_slug} is already running. Quit it first: a new launch only focuses the "
                         "running game, so the armed profile and captures would not reach it.")
    preflight(game_cfg, capture)
    if capture_frames is None:
        capture_frames = (capture_mod.COMBO_FRAMES_DEFAULT if capture == "combo"
                          else capture_mod.GFXR_FRAMES_DEFAULT)

    if session_ref:
        session = Session.load(session_ref)
    else:
        session = Session.create(game_slug, scene_id)
        print(f"session: {session.session_id}")
    print(f"session dir: {session.root}")

    # -- foz before ---------------------------------------------------------
    if do_foz and game_cfg.foz.cache_glob and game_cfg.game.appid is not None:
        try:
            copied = foz.snapshot(session, game_slug, "before")
            print(f"foz before: {len(copied)} file(s) snapshotted")
        except foz.FozError as exc:
            print(f"foz before: skipped ({exc})")
            session.add_note(f"foz before-snapshot skipped: {exc}")

    # -- arm ---------------------------------------------------------------
    # Benchmark-type games get autostarted MangoHud logging (hotkeys are
    # unreliable under Wayland/pressure-vessel); manual scenes stay
    # toggle-only (Shift_L+F2) so free play isn't logged wall-to-wall.
    autostart = game_cfg.benchmark.type in ("builtin", "standalone", "cli")
    payload = arm_mod.arm(
        profile_name,
        session=session,
        game=game_slug,
        ttl_min=ttl_min,
        exe_override=exe_override,
        exe_match=exe_match,
        mangohud_autostart=autostart,
        extra_env=_launch_env(game_cfg, profile_name, capture, capture_frames, rgp_every, session, no_dxr),
    )
    print(f"armed: profile={payload['profile']} driver={payload['driver']} "
          f"one_shot={payload['one_shot']} ttl_min={ttl_min}")

    _print_instructions(game_cfg, scene_id)
    if capture == "rgp":
        print("capture rgp: press Ctrl+Shift+F9 when the scene is on screen; each press captures the "
              "next frame into captures/rgp/. Mesa's F1 also captures.")
    elif capture == "gfxr":
        print(f"capture gfxr: press Ctrl+Shift+F9 (or {capture_mod.GFXR_TRIGGER_KEY} in the game) when the "
              f"scene starts; it records {capture_frames} frames into captures/gfxr/. vkd3d descriptor "
              "buffers are off for this launch.")
    elif capture == "combo":
        print(f"capture combo: press Ctrl+Shift+F9 when the scene starts: {capture_frames} frames are recorded "
              f"(captures/combo/gfxr/) and an RGP capture is taken every {rgp_every} frames "
              "(captures/combo/rgp/). vkd3d descriptor buffers are off for this launch.")

    # -- launch --------------------------------------------------------------
    args = shlex.split(extra_args) if extra_args else []
    if capture and game_cfg.capture.policy == "offline":
        args += [a for a in game_cfg.capture.args if a not in args]
        print(f"capture policy offline ({game_cfg.capture.anticheat}): {game_cfg.capture.note}")
    started_epoch = time.time()
    started_ns = time.time_ns()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    telemetry_csv = session.subdir("bench") / f"telemetry.{stamp}.csv"
    sampler = None
    if wait:
        try:
            sampler = gputelemetry.Sampler(telemetry_csv, interval_s=0.01).__enter__()
        except gputelemetry.TelemetryError as exc:
            print(f"telemetry: not recorded ({exc})")
            session.add_note(f"gpu telemetry not recorded: {exc}")
    try:
        proc = steam.launch(game_cfg, extra_args=args)
        session.record_step("launch", ["steam-or-wrapper", game_slug, *args], 0)

        if game_cfg.game.kind == "steam":
            print(f"launched via steam -applaunch {game_cfg.game.appid}; "
                  "waiting for the game process (Ctrl-C to stop waiting; the "
                  "session stays usable -- finish later with `tcc bench summarize`).")
            if not wait:
                print("--no-wait: run the benchmark, quit the game, then run:\n"
                      f"  tcc foz snapshot --session {session.session_id} --label after\n"
                      f"  tcc foz delta --session {session.session_id}\n"
                      f"  tcc bench summarize --session {session.session_id}")
                return session
            result = steam.wait_for_exit(game_cfg.game.appid)
            session.record_step("wait_for_exit", [str(game_cfg.game.appid)], 0, **result)
            if not result["appeared"]:
                print("warning: game process never appeared (launch canceled? Steam "
                      "not running?); continuing with post-run collection anyway.")
            else:
                print(f"game exited after {result['elapsed_s']}s")
        elif proc is not None:
            returncode = proc.wait()
            session.record_step("native_run", [game_slug, *args], returncode)
            print(f"exited with code {returncode}")

    finally:
        # Also on Ctrl-C: the samples taken so far still get their ledger.
        if sampler is not None:
            sampler.__exit__(None, None, None)
            _write_ledger(session, sampler, telemetry_csv, stamp)
    if capture:
        made = capture_mod.collect(capture, session.root, started_ns, time.time_ns())
        for f in made["files"]:
            session.record_artifact(Path(f["path"]), kind=f"capture_{capture}", producer="tcc bench run",
                                    confidence="exact")
        print(f"capture {capture}: {len(made['files'])} file(s), {len(made['marks'])} mark(s) pressed")

    # -- post-run collection ---------------------------------------------------
    if do_foz and game_cfg.foz.cache_glob and game_cfg.game.appid is not None:
        try:
            copied = foz.snapshot(session, game_slug, "after")
            print(f"foz after: {len(copied)} file(s) snapshotted")
            counts = foz.delta(session)
            print("foz delta (new): " + ", ".join(f"{k}={v}" for k, v in counts["new"].items()))
            print("foz delta (run-created): "
                  + ", ".join(f"{k}={v}" for k, v in counts["run_created"].items()))
        except foz.FozError as exc:
            print(f"foz after/delta: skipped ({exc})")
            session.add_note(f"foz after/delta skipped: {exc}")

    new_csvs = [p for p in sorted(session.subdir("bench").glob("*.csv"))
                if p.stat().st_mtime >= started_epoch - 5]
    if new_csvs:
        try:
            out = summarize(session, only=new_csvs)
            print(f"bench summary: {out}")
        except BenchError as exc:
            print(f"bench summary: {exc}")
    else:
        print("no new MangoHud CSVs in bench/ (profile without mangohud, or "
              "logging never toggled).")

    leftover = arm_mod.show()
    if leftover and not leftover.get("stale"):
        print("note: armed profile was NOT consumed (game bypassed the wrapper? "
              "launch options not set?). `tcc disarm` to clear it.")

    print(f"\nnext: tcc stats run --session {session.session_id} --driver stock")
    return session
