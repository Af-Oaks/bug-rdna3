#!/usr/bin/env python3
"""Orchestrator for the RDNA3 microbenchmark quiet-run battery (.rules/GPU_CLOCKS.md).

Executes the quiet-run battery of microbenchmarks (10 valid runs per unit):
1. Verifies prerequisites and quiet-run health via `gpu_quiet_run.py --dry-run`.
2. Measures the clock reference under `max` (top DPM level, no boost) from in-window
   evidence if reference.json is missing, from another profile or from another signal.
3. Generates the frozen execution plan (`quiet.plan`: gates, rehearsal, sizing at the
   reference clock).
4. Packs units into quiet runs (each run ≤ 84 s; every unit keeps its own palindromic
   A/A inside the run) and repeats each pack until every unit has 10 valid runs.
5. Builds the report only after the last run (`quiet.report`).

Usage:
    ./scripts/run_quiet_battery.sh --dry-run                      # packs, estimate, preflight
    ./scripts/run_quiet_battery.sh                                # consolidated battery at `max`
    ./scripts/run_quiet_battery.sh --profile both6                # the same at OverDrive +6% (another day)
    ./scripts/run_quiet_battery.sh --units MB-039.full,MB-039.low --label NAME
Run it as your user; only the gpu_quiet_run.py calls use sudo.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from core import paths  # noqa: E402
from core.session import Session  # noqa: E402
from microbench.mechanisms import explore, quiet  # noqa: E402

REFERENCE_JSON = paths.data_dir() / "gpu_quiet" / "reference.json"
QUIET_RUN_SCRIPT = REPO / "scripts" / "gpu_quiet_run.py"
QUIET_RUNS_DIR = REPO / "data" / "gpu_quiet" / "runs"
RUN_LIMIT_S = 84.0        # 30% margin under gpu_quiet_run's 120 s (battery() enforces it too)
PACK_MARGIN = 0.8         # packs fill at most 80% of the step limit: estimates can be 20% low
CALIBRATION_S = 25.0      # quiet run around the 10 s calibration load
PLAN_FIXED_S = 10.0       # build, negative controls (measured: quiet_battery02 plan phase)
PLAN_PER_COMBO_S = 1.1    # static compile + exact validation per (value, slot)
BAR_WIDTH = 30
PROFILES = ("max", "both6")      # user decision 2026-11-02: one battery per profile, run by the user
DEFAULT_LABEL = "quiet_core01"    # consolidated selection; the profile is appended: quiet_core01_max
DEFAULT_RUNS = 10


def _get_python() -> str:
    venv_python = REPO / "build" / "venv" / "bin" / "python"
    return str(venv_python) if venv_python.is_file() else sys.executable


def _sudo_cmd() -> list[str]:
    return [] if os.geteuid() == 0 else ["sudo"]


def run_cmd(argv: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=REPO, check=check)


def bar(frac: float, width: int = BAR_WIDTH) -> str:
    frac = min(1.0, max(0.0, frac))
    full = int(frac * width)
    return "[" + "#" * full + "-" * (width - full) + f"] {frac * 100:3.0f}%"


def format_duration(seconds: float) -> str:
    m, s = divmod(int(max(0, seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m}m {s}s" if h > 0 else f"{m}m {s}s" if m > 0 else f"{s}s"


# --------------------------------------------------------------------------- estimates and packs

def combos(spec: dict, unit: dict) -> int:
    lad = spec["ladders"][unit["ladder"]]
    return len(unit.get("values", lad["values"])) * len(unit.get("slots", lad["profiles"]))


def est_step(spec: dict, bat: dict, unit: dict) -> float:
    """A planned unit's own estimate (rehearsal overhead + timed work at the reference clock),
    else the fitted model (quiet.estimate_step_s)."""
    if unit.get("est_step_s"):
        return float(unit["est_step_s"])
    return quiet.estimate_step_s(bat, combos(spec, unit), int(spec["cases"][unit["case"]]["count"]))


def pack_limit_s(bat: dict) -> float:
    blocks = len(bat["rotation"])
    return min(float(bat["step_budget_s"]), (RUN_LIMIT_S - quiet.RUN_OVERHEAD_S) / blocks) * PACK_MARGIN


def make_packs(units: list[dict], steps: dict[str, float], limit_s: float) -> list[list[dict]]:
    """First fit in plan order: consecutive ladders share a run when their steps fit."""
    packs: list[list[dict]] = []
    for u in units:
        for pk in packs:
            if sum(steps[x["id"]] for x in pk) + steps[u["id"]] <= limit_s:
                pk.append(u)
                break
        else:
            packs.append([u])
    return packs


def estimate_plan_s(spec: dict, bat: dict, units: list[dict]) -> float:
    return PLAN_FIXED_S + sum(0.9 * est_step(spec, bat, u) + PLAN_PER_COMBO_S * combos(spec, u) for u in units)


class Progress:
    """Battery progress and ETA, computed on the CPU between runs (display only).

    Remaining time = for each pack, the runs it still needs x its estimated run time (steps of
    the units still needing runs + quiet-run overhead), scaled by the learned factor
    actual/estimated over the attempts so far (failed attempts included: they cost the same)."""

    def __init__(self, packs: list[list[dict]], need: dict[str, int], steps: dict[str, float], bat: dict):
        self.packs, self.need, self.steps, self.bat = packs, dict(need), steps, bat
        self.total = sum(need.values())
        self.done = 0
        self.actual = self.estimated = 0.0
        self.t0 = time.monotonic()

    def factor(self) -> float:
        return min(3.0, max(0.5, self.actual / self.estimated)) if self.estimated else 1.0

    def est_run(self, pack: list[dict]) -> float:
        live = [u for u in pack if self.need[u["id"]] > 0]
        return quiet.estimate_run_s(self.bat, sum(self.steps[u["id"]] for u in live)) if live else 0.0

    def remaining_s(self) -> float:
        left = 0.0
        for pk in self.packs:
            runs = max((self.need[u["id"]] for u in pk), default=0)
            # each later run carries only the units still short; approximate with the current set
            left += runs * self.est_run(pk)
        return left * self.factor()

    def record(self, pack: list[dict], seconds: float, gained: dict[str, int]) -> None:
        self.estimated += self.est_run(pack)
        self.actual += seconds
        for uid, n in gained.items():
            self.need[uid] = max(0, self.need[uid] - n)
            self.done += n

    def drop(self, pack: list[dict]) -> None:
        for u in pack:
            self.total -= self.need[u["id"]]
            self.need[u["id"]] = 0

    def line(self) -> str:
        left = self.remaining_s()
        end = time.strftime("%H:%M", time.localtime(time.time() + left))
        return (f"battery {bar(self.done / self.total if self.total else 1.0)}  {self.done}/{self.total} unit-runs"
                f"  elapsed {format_duration(time.monotonic() - self.t0)}  ETA {end} (in {format_duration(left)})"
                f"  [x{self.factor():.2f} vs estimate]")

    def json(self, title: str, expected_step_s: float | None) -> str:
        return json.dumps({"title": title, "done": self.done, "total": self.total,
                           "eta_end": time.time() + self.remaining_s(), "expected_step_s": expected_step_s})


# --------------------------------------------------------------------------- quiet-run helpers

def newest_result(run_label: str) -> dict | None:
    found = sorted(QUIET_RUNS_DIR.glob(f"*-{run_label}/result.json"), key=lambda q: q.stat().st_mtime)
    if not found:
        return None
    try:
        return json.loads(found[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def failure_reason(result: dict | None, returncode: int) -> str:
    """Why a quiet run was invalid, from its result.json (clock state per step, abort)."""
    if result is None:
        return f"no result.json (exit {returncode})"
    if result.get("aborted"):
        return str(result["aborted"])
    parts = []
    for s in result.get("steps", []):
        load = s.get("load") or {}
        if s.get("clock") != "ok" or s.get("exit_code") != 0:
            parts.append(f"step {s.get('index')} {s.get('profile')}: clock={s.get('clock')} "
                         f"sclk={load.get('sclk_mhz')} vs {s.get('target_mhz')} ({load.get('signal')}, "
                         f"n={load.get('load_samples')}) exit={s.get('exit_code')}")
    return "; ".join(parts) or f"valid={result.get('valid')}"


def check_calibration(dry_run: bool = False) -> tuple[bool, dict | None]:
    """A reference counts only when measured under the reference profile from in-window evidence."""
    if REFERENCE_JSON.is_file():
        try:
            ref = json.loads(REFERENCE_JSON.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, None
        return quiet.reference_ok(), ref
    return False, None


def keep_args(keep: list[str]) -> list[str]:
    return [a for k in keep for a in ("--keep-client", k)]


def calibrate(session: Session, python_bin: str, keep: list[str]) -> bool:
    print(f"\n[CALIBRATE] No usable `{quiet.REFERENCE_PROFILE}` reference ({quiet.REFERENCE_SIGNAL} clock evidence).")
    print(f"            Running 10s load under `{quiet.REFERENCE_PROFILE}` to calibrate...")
    load_cmd = [python_bin, "-m", "cli", "microbench", "mechanisms",
                "--session", session.session_id, "--mode", "quiet-load", "--seconds", "10"]
    prog = json.dumps({"title": f"calibration: 10 s saturating load under {quiet.REFERENCE_PROFILE}",
                       "expected_step_s": 12.0})
    argv = [*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT),
            "--calibrate", "--label", "ref", "--yes", "--progress", prog, *keep_args(keep), "--", *load_cmd]
    res = run_cmd(argv, check=False)
    if res.returncode != 0 or not check_calibration()[0]:
        print(f"[CALIBRATE] Error: calibration failed ({failure_reason(newest_result('ref'), res.returncode)})")
        return False
    ref = json.loads(REFERENCE_JSON.read_text(encoding="utf-8"))
    print(f"[CALIBRATE] Success: reference clock sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz "
          f"({ref.get('load_samples')} in-window samples)")
    return True


def plan_battery(session: Session, label: str, units_filter: list[str] | None = None) -> dict:
    plan_path = quiet.root(label) / "plan.json"
    if plan_path.is_file():
        return quiet.load_plan(label)
    print(f"\n[PLAN] Generating execution plan for battery '{label}'...")
    data = quiet.plan(session, label, only=units_filter)
    print(f"[PLAN] Plan generated with {len(data['units'])} unit(s) at {plan_path}")
    return data


# --------------------------------------------------------------------------- main

def dry_run(args, spec: dict, bat: dict, python_bin: str, units_filter: list[str] | None, has_cal: bool) -> int:
    blocks = len(bat["rotation"])
    plan_path = quiet.root(args.label) / "plan.json"
    planned = plan_path.is_file()
    if planned:
        units = [u for u in quiet.load_plan(args.label)["units"] if u.get("status") == "ok"]
    else:
        units = quiet.units(spec, bat)
        if units_filter:
            units = [u for u in units if u["id"] in units_filter]
    print("\n=== DRY-RUN PREFLIGHT ===")
    # Under sudo so root-owned GPU clients are classified, as in the real run.
    res = subprocess.run([*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT), "--dry-run",
                          "--profiles", ",".join(bat["rotation"]), *keep_args(args.keep_client), "--", "true"],
                         cwd=REPO, capture_output=True, text=True)
    blockers = []
    try:
        blockers = json.loads(res.stdout[:res.stdout.rindex("}") + 1]).get("blockers", [])
    except ValueError:
        pass
    print("Quiet-run preflight:", "READY" if res.returncode == 0 else "BLOCKED")
    for b in blockers:
        print(f"  - {b}")
    steps = {u["id"]: est_step(spec, bat, u) for u in units}
    packs = make_packs(units, steps, pack_limit_s(bat))
    need = {u["id"]: max(0, args.runs - (len(quiet.collect(args.label, u, blocks=blocks)[0]) if planned else 0))
            for u in units}
    print(f"\nBattery '{args.label}': {len(units)} units, {args.runs} valid runs each, rotation {bat['rotation']}, "
          f"{'planned' if planned else 'NOT planned yet (model estimates)'}")
    print(f"Packs: {len(packs)} (each step ≤ {pack_limit_s(bat):.0f} s estimated, run ≤ {RUN_LIMIT_S:.0f} s)\n")
    print(f"{'pack':<5} {'units':<56} {'step s':>7} {'run s':>6} {'runs':>5}")
    total = 0.0
    for i, pk in enumerate(packs, 1):
        st = sum(steps[u["id"]] for u in pk)
        rn = quiet.estimate_run_s(bat, st)
        runs = max(need[u["id"]] for u in pk)
        total += runs * rn
        names = ",".join(u["id"] for u in pk)
        print(f"{i:<5} {names[:56]:<56} {st:>7.1f} {rn:>6.1f} {runs:>5}")
    extra = (0.0 if has_cal else CALIBRATION_S) + (0.0 if planned else estimate_plan_s(spec, bat, units))
    unpacked = sum(need[u["id"]] * quiet.estimate_run_s(bat, steps[u["id"]]) for u in units)
    print(f"\nQuiet runs: {sum(max(need[u['id']] for u in pk) for pk in packs)} "
          f"(unpacked would be {sum(need.values())})")
    print(f"Estimated quiet-run time: {format_duration(total)} (unpacked: {format_duration(unpacked)})")
    print(f"Calibration + plan phase: {format_duration(extra)}; total ≈ {format_duration(total + extra)}")
    print("Estimates come from the step model fitted on quiet_battery02; the ETA learns the real ratio "
          "after the first run.\nDry-run complete. Run without --dry-run to start.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", choices=PROFILES, default="max",
                        help="clock profile of both steps of every run (default: max; both6 needs OverDrive)")
    parser.add_argument("--label", default=None, help=f"Battery label (default: {DEFAULT_LABEL}_<profile>)")
    parser.add_argument("--units", default=None, help="Comma-separated unit IDs (default: every eligible unit)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help=f"Valid runs per unit (default: {DEFAULT_RUNS})")
    parser.add_argument("--dry-run", action="store_true", help="Preflight, packs and time estimate; changes nothing")
    parser.add_argument("--skip-calibration", action="store_true", help="Skip calibration step")
    parser.add_argument("--calibrate-only", action="store_true", help="Run only clock calibration and exit")
    parser.add_argument("--report-only", action="store_true", help="Compile and display report from existing runs")
    parser.add_argument("--no-pack", action="store_true", help="One unit per quiet run (as quiet_battery01/02)")
    parser.add_argument("--session", default=None, help="Reuse or specify an existing session ID")
    parser.add_argument("--keep-client", action="append", default=[], metavar="COMM",
                        help="forwarded to gpu_quiet_run.py: a GPU client you judged harmless")
    parser.add_argument("--max-retries", type=int, default=3, help="Consecutive failed runs before a pack is dropped")
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        print("Error: run as your user, not root: sessions and results must stay user-owned; "
              "the quiet-run calls use sudo themselves.", file=sys.stderr)
        return 2
    if args.runs < DEFAULT_RUNS:
        print(f"Error: --runs must be >= {DEFAULT_RUNS} per .rules/GPU_CLOCKS.md (repetition rule).", file=sys.stderr)
        return 1

    python_bin = _get_python()
    units_filter = [u.strip() for u in args.units.split(",")] if args.units else None
    args.label = args.label or f"{DEFAULT_LABEL}_{args.profile}"
    spec, bat = explore.definition(), quiet.battery()
    bat = {**bat, "rotation": [args.profile] * len(bat["rotation"])}
    blocks = len(bat["rotation"])

    if args.report_only:
        print(f"\n[REPORT] Compiling battery summary for '{args.label}'...")
        rep = quiet.report(args.label)
        print(f"Summary: {quiet.root(args.label) / 'report' / 'summary.json'}")
        print(f"Reported units: {len(rep['units'])}, rows: {len(rep['rows'])}")
        return 0

    has_cal, ref = check_calibration()
    if args.dry_run:
        if has_cal and ref:
            print(f"Clock reference: sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz (run {ref.get('run_id')})")
        else:
            print("No usable reference yet: the real run calibrates first.")
        return dry_run(args, spec, bat, python_bin, units_filter, has_cal)

    plan_path = quiet.root(args.label) / "plan.json"
    if args.session:
        session = Session.load(args.session)
    elif plan_path.is_file():
        session = Session.load(json.loads(plan_path.read_text(encoding="utf-8"))["session"])
    else:
        session = Session.create("microbench", f"quiet-{args.label}", note=f"Quiet battery {args.label}")
    print(f"Active session: {session.session_id}")

    if args.calibrate_only:
        return 0 if calibrate(session, python_bin, args.keep_client) else 1
    if has_cal and ref:
        print(f"Clock reference: sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz (run {ref.get('run_id')})")
    elif not args.skip_calibration:
        if not calibrate(session, python_bin, args.keep_client):
            return 1

    plan_data = plan_battery(session, args.label, units_filter=units_filter)
    units = [u for u in plan_data["units"] if u.get("status") == "ok"]
    refused = [u for u in plan_data["units"] if u.get("status") != "ok"]
    for u in refused:
        print(f"  plan refused {u['id']}: {u.get('reason')}")
    if not units:
        print("Error: no eligible units with status 'ok' in plan.", file=sys.stderr)
        return 1

    steps = {u["id"]: est_step(spec, bat, u) for u in units}
    packs = [[u] for u in units] if args.no_pack else make_packs(units, steps, pack_limit_s(bat))
    need = {u["id"]: max(0, args.runs - len(quiet.collect(args.label, u, blocks=blocks)[0])) for u in units}
    prog = Progress(packs, need, steps, bat)
    print(f"\nStarting battery: {len(units)} unit(s) in {len(packs)} pack(s), {args.runs} valid runs each.")
    print(prog.line())

    for p_idx, pack in enumerate(packs, 1):
        failures = 0
        while True:
            live = [u for u in pack if prog.need[u["id"]] > 0]
            if not live:
                break
            ids = [u["id"] for u in live]
            before = {u["id"]: len(quiet.collect(args.label, u, blocks=blocks)[0]) for u in live}
            run_no = min(before.values()) + 1
            run_label = f"p{p_idx:02d}_r{run_no:02d}"
            title = f"pack {p_idx}/{len(packs)} run {run_no}/{args.runs}: {','.join(ids)}"
            print(f"\n  >> {title}")
            for u in live:
                print(f"     {u['id']:<22} {bar(before[u['id']] / args.runs)}  {before[u['id']]}/{args.runs} valid")
            print(f"  {prog.line()}")
            expected = sum(steps[i] for i in ids) * prog.factor()
            step_cmd = [python_bin, "-m", "cli", "microbench", "mechanisms", "--session", session.session_id,
                        "--mode", "quiet-step", "--label", args.label, "--unit", ",".join(ids)]
            argv = [*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT), "--profiles", ",".join(bat["rotation"]),
                    "--label", run_label, "--yes", "--progress", prog.json(title, expected),
                    *keep_args(args.keep_client), "--", *step_cmd]
            t0 = time.monotonic()
            proc = run_cmd(argv, check=False)
            dt = time.monotonic() - t0
            gained = {u["id"]: len(quiet.collect(args.label, u, blocks=blocks)[0]) - before[u["id"]] for u in live}
            prog.record(live, dt, gained)
            if any(gained.values()):
                failures = 0
                print(f"  [PASS] {title} in {dt:.1f}s")
            else:
                failures += 1
                print(f"  [FAIL] {failure_reason(newest_result(run_label), proc.returncode)} "
                      f"(attempt {failures}/{args.max_retries})")
                if failures >= args.max_retries:
                    print(f"  [DROP] pack {p_idx} failed {failures} consecutive runs; its units stay incomplete.")
                    prog.drop(live)
                    break
                time.sleep(3)

    print(f"\n{prog.line()}")
    print(f"\n[REPORT] Compiling battery summary for '{args.label}'...")
    rep = quiet.report(args.label)
    print("\n=== BATTERY COMPLETE ===")
    print(f"Summary JSON: {quiet.root(args.label) / 'report' / 'summary.json'}")
    print(f"Summary CSV:  {quiet.root(args.label) / 'report' / 'summary.csv'}")
    print(f"Reported units: {len(rep['units'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
