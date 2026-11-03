"""CPU tests for the quiet battery orchestrator's packing and ETA (scripts/run_quiet_battery.py)."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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


def test_refused_plan_unit_keeps_batch_incomplete(tmp_path, monkeypatch, capsys):
    accepted = {"id": "A", "status": "ok", "est_step_s": 1.0}
    refused = {"id": "B", "status": "refused", "reason": "work gate failed"}
    monkeypatch.setattr(rqb.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb, "announce_preflight", lambda *_a, **_k: True)
    monkeypatch.setattr(rqb.explore, "definition", lambda: {})
    monkeypatch.setattr(rqb.quiet, "battery", lambda: BAT)
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(rqb.quiet, "collect", lambda *_a, **_k: ({str(i): {} for i in range(10)}, []))
    monkeypatch.setattr(rqb.quiet, "report", lambda _label: {"units": [accepted, refused]})
    monkeypatch.setattr(rqb.Session, "load", lambda _id: SimpleNamespace(session_id="fixture"))
    monkeypatch.setattr(rqb, "check_calibration", lambda: (True, {"sclk_mhz": 1, "mclk_mhz": 1}))
    monkeypatch.setattr(rqb, "plan_battery", lambda *_a, **_k: {"units": [accepted, refused]})
    assert rqb.main(["--session", "fixture", "--label", "test"]) == 3
    output = capsys.readouterr().out
    assert "BATTERY INCOMPLETE" in output and "1/2" in output
    assert "INCOMPLETE B: plan refused (work gate failed)" in output


def test_all_refused_still_writes_report_and_returns_incomplete(tmp_path, monkeypatch):
    monkeypatch.setattr(rqb.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb, "announce_preflight", lambda *_a, **_k: True)
    monkeypatch.setattr(rqb.explore, "definition", lambda: {})
    monkeypatch.setattr(rqb.quiet, "battery", lambda: BAT)
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(rqb.Session, "load", lambda _id: SimpleNamespace(session_id="fixture"))
    monkeypatch.setattr(rqb, "check_calibration", lambda: (True, {"sclk_mhz": 1, "mclk_mhz": 1}))
    monkeypatch.setattr(rqb, "plan_battery", lambda *_a, **_k: {"units": [{"id": "R", "status": "refused"}]})
    reports = []
    monkeypatch.setattr(rqb.quiet, "report", reports.append)
    assert rqb.main(["--session", "fixture", "--label", "test"]) == 3
    assert reports == ["test"]


def test_blocked_preflight_stops_before_session_and_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rqb.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb.explore, "definition", lambda: {})
    monkeypatch.setattr(rqb.quiet, "battery", lambda: BAT)
    monkeypatch.setattr(rqb, "check_calibration", lambda: (True, {"sclk_mhz": 1, "mclk_mhz": 1}))
    monkeypatch.setattr(rqb, "quiet_preflight", lambda *_a, **_k: (False, ["unrecognized GPU client"]))
    monkeypatch.setattr(rqb.Session, "create", lambda *_a, **_k: pytest.fail("session must not start"))
    monkeypatch.setattr(rqb, "plan_battery", lambda *_a, **_k: pytest.fail("plan must not run"))
    assert rqb.main(["--label", "blocked"]) == 1
    assert "unrecognized GPU client" in capsys.readouterr().out


def test_quiet_preflight_fails_closed_on_invalid_output(monkeypatch):
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb.subprocess, "run", lambda *_a, **_k: SimpleNamespace(returncode=0, stdout="garbage", stderr=""))
    ready, blockers = rqb.quiet_preflight("python", ["max", "max"], [])
    assert not ready and "invalid or unavailable" in blockers[0]
    monkeypatch.setattr(rqb.subprocess, "run", lambda *_a, **_k: SimpleNamespace(
        returncode=0, stdout='{"blockers": ["client"]}\ndry-run', stderr=""))
    ready, blockers = rqb.quiet_preflight("python", ["max", "max"], [])
    assert not ready and blockers == ["client"]


def test_quiet_preflight_checks_calibration_mode_when_needed(monkeypatch):
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    commands = []
    def execute(argv, **_kwargs):
        commands.append(argv)
        return SimpleNamespace(returncode=0, stdout='{"blockers": []}\ndry-run: READY', stderr="")
    monkeypatch.setattr(rqb.subprocess, "run", execute)
    assert rqb.quiet_preflight("python", ["both6", "both6"], [], calibrate_first=True) == (True, [])
    assert "--calibrate" in commands[0] and "--profiles" not in commands[0]


def test_blocked_dry_run_returns_nonzero(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(rqb.quiet, "units", lambda _spec, _bat: [{"id": "U", "est_step_s": 1.0}])
    monkeypatch.setattr(rqb, "announce_preflight", lambda *_a, **_k: False)
    monkeypatch.setattr(rqb, "estimate_plan_s", lambda *_a, **_k: 1.0)
    args = SimpleNamespace(label="dry", profile="max", runs=10, keep_client=[])
    assert rqb.dry_run(args, {}, BAT, "python", None, True) == 1
    assert "Dry-run blocked" in capsys.readouterr().out


def test_calibration_is_rechecked_for_requested_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(rqb.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb.explore, "definition", lambda: {})
    monkeypatch.setattr(rqb.quiet, "battery", lambda: BAT)
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(rqb, "check_calibration", lambda: (False, None))
    monkeypatch.setattr(rqb.Session, "load", lambda _id: SimpleNamespace(session_id="fixture"))
    monkeypatch.setattr(rqb, "calibrate", lambda *_a, **_k: True)
    calls = []
    def check(_python, _rotation, _keep, *, calibrate_first=False):
        calls.append(calibrate_first)
        return calibrate_first
    monkeypatch.setattr(rqb, "announce_preflight", check)
    monkeypatch.setattr(rqb, "plan_battery", lambda *_a, **_k: pytest.fail("plan must not run"))
    assert rqb.main(["--session", "fixture", "--label", "test", "--profile", "both6"]) == 1
    assert calls == [True, False]


def test_skip_calibration_without_reference_stops_before_preflight(monkeypatch):
    monkeypatch.setattr(rqb.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(rqb, "quiet_run_argv", lambda *_a, **_k: ["quiet"])
    monkeypatch.setattr(rqb.explore, "definition", lambda: {})
    monkeypatch.setattr(rqb.quiet, "battery", lambda: BAT)
    monkeypatch.setattr(rqb, "check_calibration", lambda: (False, None))
    monkeypatch.setattr(rqb, "announce_preflight", lambda *_a, **_k: pytest.fail("must stop first"))
    assert rqb.main(["--label", "test", "--skip-calibration"]) == 1


def test_resumed_plan_must_match_explicit_selection(tmp_path, monkeypatch):
    data = {"battery": {"rotation": ["max", "max"], "runs_per_unit": 10},
            "units": [{"id": "A", "status": "ok"}, {"id": "B", "status": "refused"}]}
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(rqb.quiet, "load_plan", lambda _label: data)
    (tmp_path / "plan.json").write_text("{}")
    assert rqb.plan_battery(None, "existing", ["B", "A"]) == data
    assert rqb.plan_battery(None, "existing") == data
    with pytest.raises(rqb.run.MechanismsError, match="do not match frozen plan"):
        rqb.plan_battery(None, "existing", ["A"])
    with pytest.raises(rqb.run.MechanismsError, match="does not match frozen rotation"):
        rqb.plan_battery(None, "existing", ["A", "B"], profile="both6")
    with pytest.raises(rqb.run.MechanismsError, match="do not match frozen plan"):
        rqb.plan_battery(None, "existing", ["A", "B"], runs=20)
    for bad in (["A", "A"], ["A", ""], []):
        with pytest.raises(rqb.run.MechanismsError, match="distinct nonempty"):
            rqb.plan_battery(None, "existing", bad)


def test_new_plan_freezes_requested_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(rqb.quiet, "root", lambda _label: tmp_path)
    seen = {}
    def fake_plan(_session, _label, only, profile, runs_per_unit):
        seen.update(only=only, profile=profile, runs_per_unit=runs_per_unit)
        return {"battery": {"rotation": [profile, profile], "runs_per_unit": runs_per_unit},
                "units": [{"id": "A", "status": "ok"}]}
    monkeypatch.setattr(rqb.quiet, "plan", fake_plan)
    result = rqb.plan_battery(None, "new", ["A"], profile="both6", runs=20)
    assert seen == {"only": ["A"], "profile": "both6", "runs_per_unit": 20}
    assert result["battery"]["rotation"] == ["both6", "both6"]


def test_step_error_reads_the_runner_line(tmp_path, monkeypatch):
    run = tmp_path / "20261102-221012-p04_r02"
    run.mkdir()
    (run / "step00-max.out.log").write_text("noise\nerror: MB-033-large.low block 0: 1|stock-wave32 "
                                             "would overrun the 7 s step budget\n")
    monkeypatch.setattr(rqb, "QUIET_RUNS_DIR", tmp_path)
    err = rqb.step_error(run / "result.json")
    assert err.startswith("error: MB-033-large.low") and rqb.OVERRUN_MARK in err
    assert rqb.step_error(None) is None


def test_preflight_refusal_cannot_reuse_old_result_or_step_error(tmp_path, monkeypatch):
    monkeypatch.setattr(rqb, "QUIET_RUNS_DIR", tmp_path)
    old = tmp_path / "20261103-003037-p01_r01"
    old.mkdir()
    (old / "result.json").write_text('{"aborted": "console switched"}')
    (old / "step00.out.log").write_text("error: would overrun\n")
    before = rqb.result_paths("p01_r01")
    path, result = rqb.new_result("p01_r01", before)
    assert path is None and result is None
    assert rqb.step_error(path) is None
    assert rqb.failure_reason(result, 2) == "no result.json (exit 2)"
    new = tmp_path / "20261103-080000-p01_r01"
    new.mkdir()
    (new / "result.json").write_text('{"aborted": "new failure"}')
    path, result = rqb.new_result("p01_r01", before)
    assert path == new / "result.json" and result["aborted"] == "new failure"
    assert rqb.step_error(path) is None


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
