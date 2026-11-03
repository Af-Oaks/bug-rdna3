#!/usr/bin/env python3
"""Orchestrator for the RDNA3 microbenchmark quiet-run battery (.rules/GPU_CLOCKS.md).

Executes the quiet-run battery of microbenchmarks (10 valid runs per unit):
1. Verifies prerequisites and quiet-run health via `gpu_quiet_run.py --dry-run`.
2. Measures under-load clock calibration under `profile_standard` if reference.json is missing.
3. Generates the frozen execution plan (`tcc microbench mechanisms --mode quiet-plan ...`).
4. Iteratively executes the 10 quiet runs for each unit via `gpu_quiet_run.py`.
5. Compiles and displays the statistical summary report (`tcc microbench mechanisms --mode quiet-report ...`).

Usage:
    # Dry-run check:
    python3 scripts/run_quiet_battery.py --dry-run
    # Or with helper shell script:
    ./scripts/run_quiet_battery.sh --dry-run

    # Execute battery as your user; only the gpu_quiet_run.py calls use sudo:
    ./scripts/run_quiet_battery.sh --label battery01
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
RUN_OVERHEAD_S = 10.0   # close apps, watchdog, console switch, settle + idle check, restore
BAR_WIDTH = 30
DEFAULT_LABEL = "quiet_battery01"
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


class Progress:
    """Battery-level progress and ETA, computed on the CPU between runs (display only).

    The ETA uses the mean wall time of the attempts so far (failed ones included, since they
    cost the same time) times the runs still needed; before the first attempt it uses the
    battery's step budget, an upper bound."""

    def __init__(self, total: int, est_run_s: float):
        self.total, self.done, self.est_run_s = total, 0, est_run_s
        self.attempts: list[float] = []
        self.t0 = time.monotonic()

    def run_s(self) -> float:
        return sum(self.attempts) / len(self.attempts) if self.attempts else self.est_run_s

    def eta_end(self) -> float:
        return time.time() + max(0, self.total - self.done) * self.run_s()

    def line(self) -> str:
        left = max(0, self.total - self.done) * self.run_s()
        end = time.strftime("%H:%M", time.localtime(time.time() + left))
        return (f"battery {bar(self.done / self.total if self.total else 1.0)}  {self.done}/{self.total} runs"
                f"  elapsed {format_duration(time.monotonic() - self.t0)}  ETA {end} (in {format_duration(left)})")

    def json(self, title: str, expected_step_s: float | None) -> str:
        return json.dumps({"title": title, "done": self.done, "total": self.total,
                           "eta_end": self.eta_end(), "expected_step_s": expected_step_s})


def last_step_durations(run_label: str) -> list[float]:
    """Step durations of the newest quiet run with this label (data/gpu_quiet/runs/*-LABEL)."""
    found = sorted(QUIET_RUNS_DIR.glob(f"*-{run_label}/result.json"), key=lambda q: q.stat().st_mtime)
    if not found:
        return []
    try:
        steps = json.loads(found[-1].read_text(encoding="utf-8")).get("steps", [])
    except (OSError, ValueError):
        return []
    return [float(st["duration_s"]) for st in steps if st.get("duration_s")]


def check_calibration(dry_run: bool = False) -> tuple[bool, dict | None]:
    if REFERENCE_JSON.is_file():
        try:
            ref = json.loads(REFERENCE_JSON.read_text(encoding="utf-8"))
            return True, ref
        except Exception:
            return False, None
    return False, None


def keep_args(keep: list[str]) -> list[str]:
    return [a for k in keep for a in ("--keep-client", k)]


def calibrate(session: Session, python_bin: str, keep: list[str]) -> bool:
    print("\n[CALIBRATE] No reference clock found in data/gpu_quiet/reference.json.")
    print("            Running 10s load under profile_standard to calibrate...")
    load_cmd = [python_bin, "-m", "cli", "microbench", "mechanisms",
                "--session", session.session_id, "--mode", "quiet-load", "--seconds", "10"]
    prog = json.dumps({"title": "calibration: 10 s saturating load under profile_standard",
                       "expected_step_s": 12.0})
    argv = [*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT),
            "--calibrate", "--label", "ref", "--yes", "--progress", prog, *keep_args(keep), "--", *load_cmd]
    res = run_cmd(argv, check=False)
    if res.returncode != 0 or not REFERENCE_JSON.is_file():
        print(f"[CALIBRATE] Error: calibration failed with returncode {res.returncode}")
        return False
    ref = json.loads(REFERENCE_JSON.read_text(encoding="utf-8"))
    print(f"[CALIBRATE] Success: reference clock sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz")
    return True


def plan_battery(session: Session, label: str, units_filter: list[str] | None = None) -> dict:
    plan_path = quiet.root(label) / "plan.json"
    if plan_path.is_file():
        return quiet.load_plan(label)
    print(f"\n[PLAN] Generating execution plan for battery '{label}'...")
    data = quiet.plan(session, label, only=units_filter)
    print(f"[PLAN] Plan generated with {len(data['units'])} unit(s) at {plan_path}")
    return data


def format_duration(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m}m {s}s" if h > 0 else f"{m}m {s}s" if m > 0 else f"{s}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default=DEFAULT_LABEL, help=f"Battery label (default: {DEFAULT_LABEL})")
    parser.add_argument("--units", default=None, help="Comma-separated unit IDs (e.g. MB-039.full,MB-036.full)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help=f"Valid runs per unit (default: {DEFAULT_RUNS})")
    parser.add_argument("--dry-run", action="store_true", help="Print plan, verify quiet-run health and exit")
    parser.add_argument("--skip-calibration", action="store_true", help="Skip calibration step")
    parser.add_argument("--calibrate-only", action="store_true", help="Run only clock calibration and exit")
    parser.add_argument("--report-only", action="store_true", help="Compile and display report from existing runs")
    parser.add_argument("--session", default=None, help="Reuse or specify an existing session ID")
    parser.add_argument("--keep-client", action="append", default=[], metavar="COMM",
                        help="forwarded to gpu_quiet_run.py: a GPU client you judged harmless")
    parser.add_argument("--max-retries", type=int, default=3, help="Max retry attempts per unit on quiet-run abort")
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

    # Handle report-only mode
    if args.report_only:
        print(f"\n[REPORT] Compiling battery summary for '{args.label}'...")
        rep = quiet.report(args.label)
        print(f"\nSummary written to: {quiet.root(args.label) / 'report' / 'summary.json'}")
        print(f"CSV written to:     {quiet.root(args.label) / 'report' / 'summary.csv'}")
        print(f"Reported units: {len(rep['units'])}, Reported rows: {len(rep['rows'])}")
        return 0

    # Ensure Session
    if args.session:
        session = Session.load(args.session)
    else:
        # Check if plan already exists with a session
        plan_path = quiet.root(args.label) / "plan.json"
        if plan_path.is_file():
            try:
                p_data = json.loads(plan_path.read_text(encoding="utf-8"))
                session = Session.load(p_data["session"])
            except Exception:
                session = Session.create("microbench", f"quiet-{args.label}", note=f"Quiet battery {args.label}")
        else:
            session = Session.create("microbench", f"quiet-{args.label}", note=f"Quiet battery {args.label}")
    print(f"Active session: {session.session_id}")

    # Handle calibrate-only mode
    if args.calibrate_only:
        ok = calibrate(session, python_bin, args.keep_client)
        return 0 if ok else 1

    # Check / perform calibration
    has_cal, ref = check_calibration(dry_run=args.dry_run)
    if has_cal and ref:
        print(f"Clock calibration reference: sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz (run: {ref.get('run_id')})")
    elif not args.dry_run and not args.skip_calibration:
        if not calibrate(session, python_bin, args.keep_client):
            return 1
    elif not has_cal:
        print("Note: data/gpu_quiet/reference.json is not present (will be required for quiet runs).")

    # Load or generate plan
    spec = explore.definition()
    bat = quiet.battery()
    blocks = len(bat["rotation"])

    if args.dry_run:
        plan_path = quiet.root(args.label) / "plan.json"
        if plan_path.is_file():
            plan_data = quiet.load_plan(args.label)
        else:
            cand = quiet.units(spec, bat)
            if units_filter:
                cand = [u for u in cand if u["id"] in units_filter]
            plan_data = {"units": cand, "battery": bat}

        print("\n=== DRY-RUN PREFLIGHT ===")
        # Run gpu_quiet_run.py dry-run
        # Under sudo so root-owned GPU clients are classified, as in the real run.
        res = subprocess.run([*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT), "--dry-run", "--profiles", "standard,standard",
                              *keep_args(args.keep_client), "--", "true"],
                             cwd=REPO, capture_output=True, text=True)
        print(res.stdout)
        if res.returncode != 0:
            print(res.stderr)
            print("Quiet-run dry-run preflight: BLOCKED")
        else:
            print("Quiet-run dry-run preflight: READY")

        print(f"\nTarget Battery Label: '{args.label}'")
        print(f"Target Valid Runs:    {args.runs} per unit")
        print(f"Step Rotation:        {bat['rotation']} ({blocks} steps per run)")
        print(f"Step Budget:          {bat['step_budget_s']}s max per step")

        print("\nPlanned Units Status:")
        print(f"{'Unit ID':<22} {'Ladder':<16} {'Case':<10} {'Valid Runs':<12} {'Remaining':<10}")
        print("-" * 72)
        total_remaining_runs = 0
        for u in plan_data["units"]:
            good, _bad = quiet.collect(args.label, u, blocks=blocks)
            valid_cnt = len(good)
            rem = max(0, args.runs - valid_cnt)
            total_remaining_runs += rem
            print(f"{u['id']:<22} {u.get('ladder', '-'):<16} {u.get('case', '-'):<10} {valid_cnt:<12} {rem:<10}")

        est_time_s = total_remaining_runs * (float(bat["step_budget_s"]) * blocks + 6.0)
        print("-" * 72)
        print(f"Total units: {len(plan_data['units'])}, Total remaining runs: {total_remaining_runs}")
        print(f"Estimated benchmark time: ~{format_duration(est_time_s)} (excluding app shutdown / VT transitions)")
        print("\nDry-run complete. Run without --dry-run to start execution.")
        return 0

    # Real Execution: Ensure Plan Exists
    plan_data = plan_battery(session, args.label, units_filter=units_filter)
    eligible_units = [u for u in plan_data["units"] if u.get("status") == "ok"]
    if not eligible_units:
        print("Error: No eligible units with status 'ok' in plan.", file=sys.stderr)
        return 1

    print(f"\nStarting battery execution for {len(eligible_units)} unit(s) ({args.runs} runs each)...")
    start_time = time.monotonic()
    need = {u["id"]: max(0, args.runs - len(quiet.collect(args.label, u, blocks=blocks)[0]))
            for u in eligible_units}
    prog = Progress(sum(need.values()), blocks * (float(bat["step_budget_s"]) + 3.0) + RUN_OVERHEAD_S)
    expected_step: dict[str, float | None] = {}
    print(prog.line())

    for u_idx, unit in enumerate(eligible_units, 1):
        u_id = unit["id"]
        print(f"\n[{u_idx}/{len(eligible_units)}] Processing unit: {u_id}")

        good, _bad = quiet.collect(args.label, unit, blocks=blocks)
        valid_cnt = len(good)

        if valid_cnt >= args.runs:
            print(f"  Unit {u_id} already has {valid_cnt}/{args.runs} valid runs. Skipping.")
            continue

        retries = 0
        while valid_cnt < args.runs:
            run_num = valid_cnt + 1
            run_label = f"q_{u_id.replace('.', '_')}_{run_num:02d}"
            print(f"\n  >> Unit {u_id}: Launching run {run_num}/{args.runs} (label: {run_label})...")
            print(f"  unit    {bar(valid_cnt / args.runs)}  {valid_cnt}/{args.runs} valid")
            print(f"  {prog.line()}")
            title = f"unit {u_idx}/{len(eligible_units)} {u_id}: run {run_num}/{args.runs}"

            step_cmd = [python_bin, "-m", "cli", "microbench", "mechanisms",
                        "--session", session.session_id, "--mode", "quiet-step",
                        "--label", args.label, "--unit", u_id]

            argv = [*_sudo_cmd(), python_bin, "-I", str(QUIET_RUN_SCRIPT),
                    "--profiles", ",".join(bat["rotation"]),
                    "--label", run_label, "--yes", "--progress", prog.json(title, expected_step.get(u_id)),
                    *keep_args(args.keep_client), "--", *step_cmd]

            t0 = time.monotonic()
            proc = run_cmd(argv, check=False)
            dt = time.monotonic() - t0
            prog.attempts.append(dt)
            durs = last_step_durations(run_label)
            if durs:
                expected_step[u_id] = sum(durs) / len(durs)

            # Re-check collected runs
            new_good, new_bad = quiet.collect(args.label, unit, blocks=blocks)
            if len(new_good) > valid_cnt:
                prog.done += len(new_good) - valid_cnt
                valid_cnt = len(new_good)
                retries = 0
                print(f"  [PASS] Unit {u_id} run {run_num}/{args.runs} verified in {dt:.1f}s ({valid_cnt}/{args.runs} valid runs).")
            else:
                retries += 1
                reason = new_bad[-1]["reason"] if new_bad else f"process exit {proc.returncode}"
                print(f"  [FAIL] Run {run_num} was rejected/aborted: {reason} (attempt {retries}/{args.max_retries})")
                if retries >= args.max_retries:
                    print(f"  [ABORT] Unit {u_id} failed {args.max_retries} consecutive times. Moving to next unit.")
                    prog.total -= args.runs - valid_cnt
                    break
                print("  Settle pause before retry...")
                time.sleep(3)

    elapsed = time.monotonic() - start_time
    print(prog.line())
    print(f"\nAll units processed in {format_duration(elapsed)}.")

    # Generate Report
    print(f"\n[REPORT] Compiling battery summary for '{args.label}'...")
    rep = quiet.report(args.label)
    summary_path = quiet.root(args.label) / "report" / "summary.json"
    csv_path = quiet.root(args.label) / "report" / "summary.csv"
    print("\n=== BATTERY COMPLETE ===")
    print(f"Summary JSON: {summary_path}")
    print(f"Summary CSV:  {csv_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
