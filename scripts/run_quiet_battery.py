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
    ./scripts/run_quiet_battery.sh                                # full battery at `max`
    ./scripts/run_quiet_battery.sh --profile both6                # the same at OverDrive +6% (another day)
    ./scripts/run_quiet_battery.sh --units MB-039.full,MB-039.low --label NAME
Run it as your user; only the gpu_quiet_run.py calls use sudo. Exit 3: some units were
refused or packs were dropped. A matching plan may resume missing valid runs; a refused
unit needs its cause addressed and a fresh plan.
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
from microbench.mechanisms import explore, quiet, run  # noqa: E402

REFERENCE_JSON = paths.data_dir() / "gpu_quiet" / "reference.json"
QUIET_RUN_SCRIPT = REPO / "scripts" / "gpu_quiet_run.py"
QUIET_RUNS_DIR = REPO / "data" / "gpu_quiet" / "runs"
RUN_LIMIT_S = 84.0        # 30% margin under gpu_quiet_run's 120 s (battery() enforces it too)
PACK_MARGIN = 0.8         # packs fill at most 80% of the step limit: estimates can be 20% low
CALIBRATION_S = 25.0      # quiet run around the 10 s calibration load
PLAN_FIXED_S = 10.0       # build, negative controls (measured: quiet_battery02 plan phase)
PLAN_PER_COMBO_S = 2.0    # static compile, sizing, exact validation per (value, slot): 2.33 s in quiet_core01_max
                          # (107 combinations, with the since-fixed per-save session cost)
BAR_WIDTH = 30
PROFILES = ("max", "both6")      # user decision 2026-11-02: one battery per profile, run by the user
DEFAULT_LABEL = "quiet_full01"    # every eligible unit; the profile is appended: quiet_full01_max
DEFAULT_RUNS = 10


def _get_python() -> str:
    venv_python = REPO / "build" / "venv" / "bin" / "python"
    return str(venv_python) if venv_python.is_file() else sys.executable


PINNED_QUIET_RUN = Path("/usr/local/libexec/tcc-gpu/gpu_quiet_run.py")   # install_gpu_clock_helper.sh
PIN_LINE = "# TCC-REPO-LINE"


def _same_as_repo(pinned: Path, repo_copy: Path) -> bool:
    """The root-owned copy differs from the repository script only in its pinned REPO line."""
    try:
        a = pinned.read_text(encoding="utf-8").splitlines()
        b = repo_copy.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return len(a) == len(b) and all(x == y or (y.startswith("REPO = ") and PIN_LINE in y and x.startswith("REPO = "))
                                    for x, y in zip(a, b, strict=True))


def passwordless(mode: str, listing: str | None = None) -> bool:
    """True when sudo lists a NOPASSWD rule for `<pinned copy> <mode> *`.

    `sudo -l CMD` is no test: it succeeds for any command the user may run, with a password
    too ((ALL : ALL) ALL)."""
    if listing is None:
        res = subprocess.run(["sudo", "-n", "-l"], capture_output=True, text=True)
        listing = res.stdout if res.returncode == 0 else ""
    want = f"/usr/bin/python3 -I {PINNED_QUIET_RUN} {mode} *"
    for line in listing.splitlines():
        _, sep, cmds = line.partition("NOPASSWD:")
        if sep and want in (c.strip() for c in cmds.split(",")):
            return True
    return False


def quiet_run_argv(python_bin: str, mode: str = "--profiles") -> list[str]:
    """How to start gpu_quiet_run.py as root.

    With `install_gpu_clock_helper.sh --allow-quiet-runs` (user decision 2026-11-02), the
    root-owned pinned copy runs without a password, also from an agent without a terminal; it
    is used only while it matches the repository script. Otherwise sudo asks for the password
    (the wrapper's `sudo -v`)."""
    if os.geteuid() == 0:
        return [python_bin, "-I", str(QUIET_RUN_SCRIPT)]
    pinned = ["/usr/bin/python3", "-I", str(PINNED_QUIET_RUN)]
    if PINNED_QUIET_RUN.is_file() and _same_as_repo(PINNED_QUIET_RUN, QUIET_RUN_SCRIPT):
        if passwordless(mode):
            return ["sudo", "-n", *pinned]
    return ["sudo", python_bin, "-I", str(QUIET_RUN_SCRIPT)]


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
    """A unit's share of a step: a planned unit's own estimate (rehearsal overhead + timed work
    at the reference clock), else the fitted model (quiet.estimate_step_s) without the per-step
    fixed cost, which a pack pays once (pack_step_s)."""
    if unit.get("est_step_s"):
        return float(unit["est_step_s"])
    return quiet.estimate_step_s(bat, combos(spec, unit), int(spec["cases"][unit["case"]]["count"])) \
        - quiet.STEP_FIXED_S


def pack_step_s(steps: dict[str, float], ids: list[str]) -> float:
    return quiet.STEP_FIXED_S + sum(steps[i] for i in ids) if ids else 0.0


def pack_limit_s(bat: dict) -> float:
    blocks = len(bat["rotation"])
    return min(float(bat["step_budget_s"]), (RUN_LIMIT_S - quiet.RUN_OVERHEAD_S) / blocks) * PACK_MARGIN


def make_packs(units: list[dict], steps: dict[str, float], limit_s: float) -> list[list[dict]]:
    """First fit in plan order: consecutive ladders share a run when their steps fit."""
    packs: list[list[dict]] = []
    for u in units:
        for pk in packs:
            if pack_step_s(steps, [x["id"] for x in pk] + [u["id"]]) <= limit_s:
                pk.append(u)
                break
        else:
            packs.append([u])
    return packs


def split_pack(pack: list[dict], steps: dict[str, float]) -> tuple[list[dict], list[dict]]:
    """Two contiguous halves of a pack, as even as the estimated steps allow."""
    total = sum(steps[u["id"]] for u in pack)
    best, acc, cut = None, 0.0, 1
    for k in range(1, len(pack)):
        acc += steps[pack[k - 1]["id"]]
        if best is None or abs(acc - total / 2) < best:
            best, cut = abs(acc - total / 2), k
    return pack[:cut], pack[cut:]


def estimate_plan_s(spec: dict, bat: dict, units: list[dict]) -> float:
    return PLAN_FIXED_S + sum(0.9 * est_step(spec, bat, u) + PLAN_PER_COMBO_S * combos(spec, u) for u in units)


class Progress:
    """Battery progress and ETA, computed on the CPU between runs (display only).

    A run's estimate = blocks x (STEP_FIXED_S + its live units' step shares) + run overhead.
    Passing runs teach it: each unit's measured step time (its quiet step files) replaces its
    estimate, units not yet run scale by measured/estimated over the units that have, and the
    run overhead becomes the measured remainder. Failed runs teach nothing: quiet_core01_max's
    aborted runs (44 s against a 70 s estimate) pulled the old global factor to x0.63."""

    def __init__(self, packs: list[list[dict]], need: dict[str, int], steps: dict[str, float], bat: dict):
        self.packs, self.need, self.steps, self.bat = packs, dict(need), steps, bat
        self.blocks = len(bat["rotation"])
        self.total = sum(need.values())
        self.done = 0
        self.measured: dict[str, list[float]] = {}
        self.overheads: list[float] = []
        self.dropped: dict[str, int] = {}    # unit -> valid runs still missing when its pack was dropped
        self.t0 = time.monotonic()

    def factor(self) -> float:
        est = sum(self.steps[u] for u in self.measured)
        got = sum(sum(v) / len(v) for v in self.measured.values())
        return min(3.0, max(0.33, got / est)) if est else 1.0

    def unit_step(self, uid: str) -> float:
        got = self.measured.get(uid)
        return sum(got) / len(got) if got else self.steps[uid] * self.factor()

    def overhead(self) -> float:
        if self.overheads:
            return sum(self.overheads) / len(self.overheads)
        return self.blocks * quiet.STEP_FIXED_S + quiet.RUN_OVERHEAD_S

    def est_run(self, pack: list[dict]) -> float:
        live = [u["id"] for u in pack if self.need[u["id"]] > 0]
        return self.blocks * sum(self.unit_step(i) for i in live) + self.overhead() if live else 0.0

    def remaining_s(self) -> float:
        left = 0.0
        for pk in self.packs:
            # later runs carry only the units still short; approximate with the current set
            left += max((self.need[u["id"]] for u in pk), default=0) * self.est_run(pk)
        return left

    def record(self, pack: list[dict], seconds: float, gained: dict[str, int],
               unit_steps: dict[str, list[float]] | None = None) -> None:
        """A finished attempt. `unit_steps` (per unit, the elapsed time of each of its steps)
        is given for passing runs only."""
        if unit_steps:
            for uid, blocks in unit_steps.items():
                self.measured.setdefault(uid, []).append(sum(blocks) / len(blocks))
            self.overheads.append(max(0.0, seconds - sum(sum(b) for b in unit_steps.values())))
        for uid, n in gained.items():
            self.need[uid] = max(0, self.need[uid] - n)
            self.done += n

    def drop(self, pack: list[dict]) -> None:
        for u in pack:
            if self.need[u["id"]]:
                self.dropped[u["id"]] = self.need[u["id"]]
            self.total -= self.need[u["id"]]
            self.need[u["id"]] = 0

    def line(self) -> str:
        left = self.remaining_s()
        end = time.strftime("%H:%M", time.localtime(time.time() + left))
        return (f"battery {bar(self.done / self.total if self.total else 1.0)}  {self.done}/{self.total} unit-runs"
                f"  elapsed {format_duration(time.monotonic() - self.t0)}  ETA {end} (in {format_duration(left)})"
                f"  [steps x{self.factor():.2f} vs plan, {len(self.measured)} units measured]")

    def json(self, title: str, expected_step_s: float | None) -> str:
        return json.dumps({"title": title, "done": self.done, "total": self.total,
                           "eta_end": time.time() + self.remaining_s(), "expected_step_s": expected_step_s})


# --------------------------------------------------------------------------- quiet-run helpers

def result_paths(run_label: str) -> set[Path]:
    return set(QUIET_RUNS_DIR.glob(f"*-{run_label}/result.json"))


def new_result(run_label: str, before: set[Path]) -> tuple[Path | None, dict | None]:
    """Only associate an artifact created by this invocation, never an earlier label reuse."""
    found = result_paths(run_label) - before
    if len(found) != 1:
        return None, None
    path = found.pop()
    try:
        return path, json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None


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


OVERRUN_MARK = "would overrun"


def step_error(result_path: Path | None) -> str | None:
    """The runner's own error line from this invocation, if a step failed."""
    if result_path is None:
        return None
    for log in sorted(result_path.parent.glob("step*.out.log")):
        try:
            lines = [ln.strip() for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()]
        except OSError:
            continue
        errors = [ln for ln in lines if ln.startswith("error:") or "Error" in ln]
        if errors:
            return errors[-1]
    return None


def unit_step_times(label: str, run_id: str, ids: list[str]) -> dict[str, list[float]]:
    """Per unit, the measured elapsed time of each of its steps in one quiet run."""
    out: dict[str, list[float]] = {}
    for uid in ids:
        for path in sorted((quiet.root(label) / uid / run_id).glob("step*.json")):
            try:
                out.setdefault(uid, []).append(float(json.loads(path.read_text(encoding="utf-8"))["elapsed_s"]))
            except (OSError, ValueError, KeyError):
                pass
    return out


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
    argv = [*quiet_run_argv(python_bin, "--calibrate"),
            "--calibrate", "--label", "ref", "--yes", "--progress", prog, *keep_args(keep), "--", *load_cmd]
    prior_results = result_paths("ref")
    res = run_cmd(argv, check=False)
    if res.returncode != 0 or not check_calibration()[0]:
        _, result = new_result("ref", prior_results)
        print(f"[CALIBRATE] Error: calibration failed ({failure_reason(result, res.returncode)})")
        return False
    ref = json.loads(REFERENCE_JSON.read_text(encoding="utf-8"))
    print(f"[CALIBRATE] Success: reference clock sclk={ref.get('sclk_mhz')} MHz, mclk={ref.get('mclk_mhz')} MHz "
          f"({ref.get('load_samples')} in-window samples)")
    return True


def check_plan_units(data: dict, units_filter: list[str] | None, profile: str, runs: int) -> None:
    """An explicit resume request must agree with every unit in the frozen plan."""
    rotation = data["battery"]["rotation"]
    if not rotation or any(value != profile for value in rotation):
        raise run.MechanismsError(f"requested profile {profile!r} does not match frozen rotation {rotation}")
    if data["battery"]["runs_per_unit"] != runs:
        raise run.MechanismsError(f"requested {runs} runs do not match frozen plan "
                                  f"({data['battery']['runs_per_unit']})")
    if units_filter is None:
        return
    if not units_filter or any(not u for u in units_filter) or len(set(units_filter)) != len(units_filter):
        raise run.MechanismsError("unit selection must contain distinct nonempty IDs")
    planned = [u["id"] for u in data["units"]]
    if len(planned) != len(set(planned)) or set(planned) != set(units_filter):
        raise run.MechanismsError(f"requested units do not match frozen plan: requested={sorted(units_filter)}, "
                                  f"planned={sorted(planned)}")


def plan_battery(session: Session, label: str, units_filter: list[str] | None = None, profile: str = "max",
                 runs: int = DEFAULT_RUNS) -> dict:
    if units_filter is not None and (not units_filter or any(not u for u in units_filter)
                                     or len(set(units_filter)) != len(units_filter)):
        raise run.MechanismsError("unit selection must contain distinct nonempty IDs")
    plan_path = quiet.root(label) / "plan.json"
    if plan_path.is_file():
        data = quiet.load_plan(label)
        check_plan_units(data, units_filter, profile, runs)
        return data
    print(f"\n[PLAN] Generating execution plan for battery '{label}'...")
    data = quiet.plan(session, label, only=units_filter, profile=profile, runs_per_unit=runs)
    check_plan_units(data, units_filter, profile, runs)
    print(f"[PLAN] Plan generated with {len(data['units'])} unit(s) at {plan_path}")
    return data


# --------------------------------------------------------------------------- main

def quiet_preflight(python_bin: str, rotation: list[str], keep: list[str], *, calibrate_first: bool = False) -> tuple[bool, list[str]]:
    """Run the root-visible read-only check before any calibration or plan rehearsal."""
    mode = ["--calibrate"] if calibrate_first else ["--profiles", ",".join(rotation)]
    res = subprocess.run([*quiet_run_argv(python_bin, "--dry-run"), "--dry-run", *mode, *keep_args(keep), "--", "true"],
                         cwd=REPO, capture_output=True, text=True)
    try:
        payload, _ = json.JSONDecoder().raw_decode(res.stdout.lstrip())
        if not isinstance(payload, dict) or not isinstance(payload.get("blockers"), list):
            raise ValueError("missing blocker list")
        blockers = payload["blockers"]
        if any(not isinstance(item, str) for item in blockers):
            raise ValueError("invalid blocker list")
    except (ValueError, TypeError):
        tail = (res.stderr or res.stdout).strip().splitlines()
        return False, [f"preflight output invalid or unavailable: {tail[-1] if tail else f'exit {res.returncode}'}"]
    if res.returncode != 0 and not blockers:
        tail = (res.stderr or res.stdout).strip().splitlines()
        blockers = [f"preflight did not run: {tail[-1] if tail else f'exit {res.returncode}'}"]
    return res.returncode == 0 and not blockers, blockers


def announce_preflight(python_bin: str, rotation: list[str], keep: list[str], *, calibrate_first: bool = False) -> bool:
    ready, blockers = quiet_preflight(python_bin, rotation, keep, calibrate_first=calibrate_first)
    print("Quiet-run preflight:", "READY" if ready else "BLOCKED")
    for blocker in blockers:
        print(f"  - {blocker}")
    return ready


def dry_run(args, spec: dict, bat: dict, python_bin: str, units_filter: list[str] | None, has_cal: bool) -> int:
    blocks = len(bat["rotation"])
    plan_path = quiet.root(args.label) / "plan.json"
    planned = plan_path.is_file()
    if planned:
        data = quiet.load_plan(args.label)
        check_plan_units(data, units_filter, args.profile, args.runs)
        units = [u for u in data["units"] if u.get("status") == "ok"]
    else:
        units = quiet.units(spec, bat)
        if units_filter:
            if any(not u for u in units_filter) or len(set(units_filter)) != len(units_filter):
                raise run.MechanismsError("unit selection must contain distinct nonempty IDs")
            unknown = set(units_filter) - {u["id"] for u in units}
            if unknown:
                raise run.MechanismsError(f"unknown or excluded units {sorted(unknown)}")
            units = [u for u in units if u["id"] in units_filter]
    print("\n=== DRY-RUN PREFLIGHT ===")
    ready = announce_preflight(python_bin, bat["rotation"], args.keep_client)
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
        st = pack_step_s(steps, [u["id"] for u in pk])
        rn = quiet.estimate_run_s(bat, st)
        runs = max(need[u["id"]] for u in pk)
        total += runs * rn
        names = ",".join(u["id"] for u in pk)
        print(f"{i:<5} {names[:56]:<56} {st:>7.1f} {rn:>6.1f} {runs:>5}")
    extra = (0.0 if has_cal else CALIBRATION_S) + (0.0 if planned else estimate_plan_s(spec, bat, units))
    unpacked = sum(need[u["id"]] * quiet.estimate_run_s(bat, pack_step_s(steps, [u["id"]])) for u in units)
    print(f"\nQuiet runs: {sum(max(need[u['id']] for u in pk) for pk in packs)} "
          f"(unpacked would be {sum(need.values())})")
    print(f"Estimated quiet-run time: {format_duration(total)} (unpacked: {format_duration(unpacked)})")
    print(f"Calibration + plan phase: {format_duration(extra)}; total ≈ {format_duration(total + extra)}")
    print("Estimates come from the plan's rehearsals (else the step model refitted on quiet_core01_max); "
          "the ETA replaces them with measured step times as runs pass.")
    print("Dry-run complete. Run without --dry-run to start." if ready else "Dry-run blocked; address the listed blockers.")
    return 0 if ready else 1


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
    quiet_root = quiet_run_argv(python_bin)
    units_filter = [u.strip() for u in args.units.split(",")] if args.units else None
    args.label = args.label or f"{DEFAULT_LABEL}_{args.profile}"
    spec, bat = explore.definition(), quiet.battery()
    bat = {**bat, "rotation": [args.profile] * len(bat["rotation"]), "runs_per_unit": args.runs}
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

    needs_calibration = args.calibrate_only or (not has_cal and not args.skip_calibration)
    if not has_cal and args.skip_calibration and not args.calibrate_only:
        print("Error: no usable clock reference and calibration was skipped.", file=sys.stderr)
        return 1
    if not announce_preflight(python_bin, bat["rotation"], args.keep_client, calibrate_first=needs_calibration):
        return 1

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
        if not announce_preflight(python_bin, bat["rotation"], args.keep_client):
            return 1

    plan_data = plan_battery(session, args.label, units_filter=units_filter, profile=args.profile, runs=args.runs)
    units = [u for u in plan_data["units"] if u.get("status") == "ok"]
    refused = [u for u in plan_data["units"] if u.get("status") != "ok"]
    for u in refused:
        print(f"  plan refused {u['id']}: {u.get('reason')}")
    if not units:
        print("Error: no eligible units with status 'ok' in plan.", file=sys.stderr)
        quiet.report(args.label)
        return 3

    steps = {u["id"]: est_step(spec, bat, u) for u in units}
    packs = [[u] for u in units] if args.no_pack else make_packs(units, steps, pack_limit_s(bat))
    need = {u["id"]: max(0, args.runs - len(quiet.collect(args.label, u, blocks=blocks)[0])) for u in units}
    prog = Progress(packs, need, steps, bat)
    print(f"\nStarting battery: {len(units)} unit(s) in {len(packs)} pack(s), {args.runs} valid runs each.")
    print(prog.line())

    p_idx = 0
    while p_idx < len(packs):
        pack = packs[p_idx]
        p_idx += 1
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
            expected = (prog.est_run(live) - prog.overhead()) / blocks + quiet.STEP_FIXED_S
            step_cmd = [python_bin, "-m", "cli", "microbench", "mechanisms", "--session", session.session_id,
                        "--mode", "quiet-step", "--label", args.label, "--unit", ",".join(ids)]
            argv = [*quiet_root, "--profiles", ",".join(bat["rotation"]),
                    "--label", run_label, "--yes", "--progress", prog.json(title, expected),
                    *keep_args(args.keep_client), "--", *step_cmd]
            prior_results = result_paths(run_label)
            t0 = time.monotonic()
            proc = run_cmd(argv, check=False)
            dt = time.monotonic() - t0
            gained = {u["id"]: len(quiet.collect(args.label, u, blocks=blocks)[0]) - before[u["id"]] for u in live}
            result_path, result = new_result(run_label, prior_results)
            if any(gained.values()):
                failures = 0
                run_id = (result or {}).get("run_id", "")
                prog.record(live, dt, gained, unit_step_times(args.label, run_id, ids) if run_id else None)
                print(f"  [PASS] {title} in {dt:.1f}s")
                continue
            prog.record(live, dt, gained)
            err = step_error(result_path)
            reason = failure_reason(result, proc.returncode) + (f" -- {err}" if err else "")
            if err and OVERRUN_MARK in err and len(live) > 1:
                # Deterministic: the same pack overruns again. Split it instead of retrying.
                first, second = split_pack(live, steps)
                packs[p_idx - 1:p_idx] = [first, second]
                pack = first
                print(f"  [SPLIT] {reason}\n          continuing as packs of "
                      f"{len(first)} + {len(second)} unit(s)")
                continue
            failures += 1
            print(f"  [FAIL] {reason} (attempt {failures}/{args.max_retries})")
            if failures >= args.max_retries:
                print(f"  [DROP] pack {p_idx} failed {failures} consecutive runs; its units stay incomplete.")
                prog.drop(live)
                break
            time.sleep(3)

    print(f"\n{prog.line()}")
    print(f"\n[REPORT] Compiling battery summary for '{args.label}'...")
    rep = quiet.report(args.label)
    complete = sum(1 for u in units if prog.need[u["id"]] == 0 and u["id"] not in prog.dropped)
    incomplete = bool(prog.dropped or refused)
    print("\n=== BATTERY COMPLETE ===" if not incomplete else "\n=== BATTERY INCOMPLETE ===")
    print(f"Units with {args.runs} valid runs: {complete}/{len(plan_data['units'])}")
    for u in refused:
        print(f"  INCOMPLETE {u['id']}: plan refused ({u.get('reason')})")
    for uid, missing in prog.dropped.items():
        print(f"  INCOMPLETE {uid}: {args.runs - missing}/{args.runs} valid runs (pack dropped)")
    if prog.dropped:
        print("Rerun the same command to resume: units keep their valid runs and only the missing ones run.")
    print(f"Summary JSON: {quiet.root(args.label) / 'report' / 'summary.json'}")
    print(f"Summary CSV:  {quiet.root(args.label) / 'report' / 'summary.csv'}")
    print(f"Reported units: {len(rep['units'])}")
    return 3 if incomplete else 0


if __name__ == "__main__":
    raise SystemExit(main())
