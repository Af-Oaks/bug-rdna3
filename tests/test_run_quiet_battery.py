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
    assert all(sum(steps[u["id"]] for u in pk) <= 28.8 or len(pk) == 1 for pk in packs)
    assert rqb.pack_limit_s(BAT) == pytest.approx(min(36.0, (84 - 8) / 2) * 0.8)


def test_progress_learns_actual_over_estimate():
    pack = [{"id": "A"}, {"id": "B"}]
    prog = rqb.Progress([pack], {"A": 10, "B": 10}, {"A": 10.0, "B": 10.0}, BAT)
    est = prog.est_run(pack)                       # 2 steps x 20 s + 8 s overhead
    assert est == pytest.approx(48.0)
    assert prog.remaining_s() == pytest.approx(10 * est)
    prog.record(pack, 2 * est, {"A": 1, "B": 1})   # took twice the estimate
    assert prog.factor() == pytest.approx(2.0)
    assert prog.done == 2 and prog.remaining_s() == pytest.approx(9 * est * 2.0)
    prog.drop(pack)
    assert prog.remaining_s() == 0 and prog.total == 2


def test_failure_reason_names_the_clock_state():
    result = {"aborted": None, "valid": False, "steps": [
        {"index": 0, "profile": "max", "clock": "mismatch", "exit_code": 0, "target_mhz": [2267, 1218],
         "load": {"sclk_mhz": 2029.0, "signal": "hwmon", "load_samples": 51}},
        {"index": 1, "profile": "max", "clock": "ok", "exit_code": 0, "load": {}}]}
    reason = rqb.failure_reason(result, 1)
    assert "step 0 max: clock=mismatch sclk=2029.0" in reason and "step 1" not in reason
    assert rqb.failure_reason(None, 2) == "no result.json (exit 2)"
