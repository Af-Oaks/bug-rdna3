"""CPU tests for the quiet battery orchestrator's packing and ETA (scripts/run_quiet_battery.py)."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_quiet_battery", ROOT / "scripts" / "run_quiet_battery.py")
rqb = importlib.util.module_from_spec(spec)
sys.modules["run_quiet_battery"] = rqb
spec.loader.exec_module(rqb)

BAT = {"rotation": ["max", "max"], "step_budget_s": 36.0, "target_rep_ns": 100e6, "repetitions": 3,
       "warmup": 1, "min_load_s": 2.0}


def test_packs_respect_the_step_limit_and_keep_every_unit_once():
    units = [{"id": f"U{i}"} for i in range(7)]
    steps = {"U0": 20.0, "U1": 8.0, "U2": 15.0, "U3": 5.0, "U4": 29.0, "U5": 1.0, "U6": 9.0}
    packs = rqb.make_packs(units, steps, 28.8)
    assert sorted(u["id"] for pk in packs for u in pk) == sorted(steps)
    assert all(rqb.pack_step_s(steps, [u["id"] for u in pk]) <= 28.8 or len(pk) == 1 for pk in packs)
    assert rqb.pack_limit_s(BAT) == pytest.approx(min(36.0, (84 - 8) / 2) * 0.8)


def test_packs_pay_the_step_fixed_cost_once():
    steps = {"A": 13.0, "B": 13.0, "C": 13.0}
    packs = rqb.make_packs([{"id": k} for k in steps], steps, 28.8)
    assert [[u["id"] for u in pk] for pk in packs] == [["A", "B"], ["C"]]   # 1.5 + 26 fits, 1.5 + 39 does not
    assert rqb.pack_step_s(steps, ["A", "B"]) == pytest.approx(rqb.quiet.STEP_FIXED_S + 26.0)


def test_split_pack_is_contiguous_and_even():
    pack = [{"id": k} for k in "ABCD"]
    first, second = rqb.split_pack(pack, {"A": 10.0, "B": 2.0, "C": 3.0, "D": 9.0})
    assert [u["id"] for u in first] == ["A", "B"] and [u["id"] for u in second] == ["C", "D"]
    first, second = rqb.split_pack(pack[:2], {"A": 1.0, "B": 30.0})
    assert len(first) == 1 and len(second) == 1


def test_progress_learns_measured_steps_from_passing_runs_only():
    pack = [{"id": "A"}, {"id": "B"}]
    other = [{"id": "C"}]
    prog = rqb.Progress([pack, other], {"A": 10, "B": 10, "C": 10}, {"A": 10.0, "B": 10.0, "C": 10.0}, BAT)
    fixed = 2 * rqb.quiet.STEP_FIXED_S + rqb.quiet.RUN_OVERHEAD_S
    assert prog.est_run(pack) == pytest.approx(2 * 20.0 + fixed)
    # a failed attempt teaches nothing (it ended early)
    prog.record(pack, 5.0, {"A": 0, "B": 0})
    assert prog.factor() == 1.0 and prog.est_run(pack) == pytest.approx(2 * 20.0 + fixed)
    # a passing run: A and B took 15 s per step, the run 70 s -> overhead 70 - 60 = 10 s
    prog.record(pack, 70.0, {"A": 1, "B": 1}, {"A": [15.0, 15.0], "B": [15.0, 15.0]})
    assert prog.factor() == pytest.approx(1.5)
    assert prog.overhead() == pytest.approx(10.0)
    assert prog.est_run(pack) == pytest.approx(70.0)
    assert prog.est_run(other) == pytest.approx(2 * 15.0 + 10.0)    # C scaled by the factor
    assert prog.done == 2 and prog.remaining_s() == pytest.approx(9 * 70.0 + 10 * 40.0)
    prog.drop(pack)
    assert prog.remaining_s() == pytest.approx(10 * 40.0) and prog.total == 12
    assert prog.dropped == {"A": 9, "B": 9}           # the final summary names them


def test_failure_reason_names_the_clock_state():
    result = {"aborted": None, "valid": False, "steps": [
        {"index": 0, "profile": "max", "clock": "mismatch", "exit_code": 0, "target_mhz": [2267, 1218],
         "load": {"sclk_mhz": 2029.0, "signal": "hwmon", "load_samples": 51}},
        {"index": 1, "profile": "max", "clock": "ok", "exit_code": 0, "load": {}}]}
    reason = rqb.failure_reason(result, 1)
    assert "step 0 max: clock=mismatch sclk=2029.0" in reason and "step 1" not in reason
    assert rqb.failure_reason(None, 2) == "no result.json (exit 2)"


def test_step_error_reads_the_runner_line(tmp_path, monkeypatch):
    run = tmp_path / "20261102-221012-p04_r02"
    run.mkdir()
    (run / "step00-max.out.log").write_text("noise\nerror: MB-033-large.low block 0: 1|stock-wave32 "
                                             "would overrun the 7 s step budget\n")
    monkeypatch.setattr(rqb, "QUIET_RUNS_DIR", tmp_path)
    err = rqb.step_error("p04_r02")
    assert err.startswith("error: MB-033-large.low") and rqb.OVERRUN_MARK in err
    assert rqb.step_error("p09_r01") is None


def test_pinned_copy_counts_only_when_identical_but_for_its_repo_line(tmp_path):
    repo = tmp_path / "gpu_quiet_run.py"
    repo.write_text('import os\nREPO = SELF.parent.parent  # TCC-REPO-LINE: pinned\nX = 1\n')
    pinned = tmp_path / "pinned.py"
    pinned.write_text('import os\nREPO = Path("/home/u/repo")  # pinned by install_gpu_clock_helper.sh\nX = 1\n')
    assert rqb._same_as_repo(pinned, repo)
    pinned.write_text('import os\nREPO = Path("/home/u/repo")  # pinned\nX = 2\n')     # stale copy
    assert not rqb._same_as_repo(pinned, repo)
    assert not rqb._same_as_repo(tmp_path / "missing.py", repo)


def test_passwordless_needs_a_nopasswd_entry_not_just_permission():
    pinned = rqb.PINNED_QUIET_RUN
    only_password = "User u may run the following commands on h:\n    (ALL : ALL) ALL\n"
    assert not rqb.passwordless("--profiles", only_password)
    sets_only = f"    (root) NOPASSWD: /usr/bin/python3 -I {pinned} --set max, /usr/bin/python3 -I {pinned} --set auto\n"
    assert not rqb.passwordless("--profiles", only_password + sets_only)
    quiet = (f"    (root) NOPASSWD: /usr/bin/python3 -I {pinned} --set max, "
             f"/usr/bin/python3 -I {pinned} --profiles *, /usr/bin/python3 -I {pinned} --dry-run *\n")
    assert rqb.passwordless("--profiles", only_password + quiet)
    assert rqb.passwordless("--dry-run", quiet) and not rqb.passwordless("--calibrate", quiet)
