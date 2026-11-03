"""CPU tests for quiet-run battery definition and statistical aggregation."""

import pytest

from microbench.mechanisms import explore, quiet, run


def test_battery_configuration():
    bat = quiet.battery()
    assert int(bat["runs_per_unit"]) >= 10
    assert len(bat["rotation"]) >= 2
    assert float(bat["step_budget_s"]) * len(bat["rotation"]) + 3 * len(bat["rotation"]) <= 84


def test_units_filter_and_override():
    spec = explore.definition()
    bat = quiet.battery()
    units = quiet.units(spec, bat)
    ids = {u["id"] for u in units}
    # Blocked for substantive reasons remain excluded
    assert "MB-015b.full" not in ids
    assert "MB-034.full" not in ids
    # Overridden timing-protocol ladders are included
    assert "MB-039.full" in ids
    assert "MB-036.full" in ids
    assert "MB-037.fp16_full" in ids


def test_quiet_env_fails_closed_outside_quiet_run(monkeypatch):
    monkeypatch.delenv("TCC_QUIET_RUN", raising=False)
    monkeypatch.delenv("TCC_QUIET_DEADLINE_S", raising=False)
    with pytest.raises(run.MechanismsError, match="TCC_QUIET_RUN unset"):
        quiet.quiet_env()


def test_describe_statistics():
    vals = [10.0, 11.0, 12.0, 13.0, 14.0]
    st = quiet._describe(vals)
    assert st["n"] == 5
    assert st["median"] == 12.0
    assert st["mean"] == 12.0
    assert st["min"] == 10.0
    assert st["max"] == 14.0


def test_battery_drops_profile_standard():
    bat = quiet.battery()
    assert "standard" not in bat["rotation"] and set(bat["rotation"]) <= {"max", "max-od", "sclk6", "mclk6", "both6"}


def test_size_for_reference_scales_boost_rehearsal_to_reference_clock():
    bat = {"target_rep_ns": 100e6, "repetitions": 5, "warmup": 1, "min_load_s": 4.0}
    # quiet_battery01 MB-039.full v0 stock: 104.8 us at ~2566 MHz boost; reference 2213 MHz
    rows = [{"value": 0, "slot": "stock", "gpu_ns_per_dispatch": 104800.0, "steady_mhz": 2566.0}] * 3
    sized = quiet.size_for_reference(rows, bat, 2213.0)
    per = sized["per_dispatch_ns"]["0|stock"]
    assert per == pytest.approx(104800.0 * 2566.0 / 2213.0)
    assert sized["batch"]["0|stock"] == round(100e6 / per)
    assert sized["est_timed_s"] >= 4.0          # warmup included, as in the original sizing
    no_clock = quiet.size_for_reference([{**rows[0], "steady_mhz": None}], bat, 2213.0)
    assert no_clock["clock_scale"]["0|stock"] == 1.0


def test_reference_must_be_measured_under_max(tmp_path, monkeypatch):
    monkeypatch.setattr(quiet.paths, "data_dir", lambda: tmp_path)
    with pytest.raises(run.MechanismsError, match="calibrate first"):
        quiet.reference()
    (tmp_path / "gpu_quiet").mkdir()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"level": "profile_standard", "sclk_mhz": 1534}')
    with pytest.raises(run.MechanismsError, match="recalibrate"):
        quiet.reference()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"profile": "max", "sclk_mhz": 2267}')
    with pytest.raises(run.MechanismsError, match="recalibrate"):   # hwmon-derived (quiet_battery02)
        quiet.reference()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"profile": "max", "signal": "in-window", "sclk_mhz": 2267}')
    assert quiet.reference()["sclk_mhz"] == 2267 and quiet.reference_ok()


def test_clock_evidence_keeps_only_in_window_samples():
    from core.gputelemetry import Sample
    def smp(t, f):
        return Sample(host_ns=t, gfxclk_mhz=f, gfxclk_avg_mhz=f, uclk_mhz=1218, gfx_activity=0, umc_activity=0,
                      power_w=0, edge_c=0, hotspot_c=0, throttle_status=0, indep_throttle_status=0)
    samples = [smp(5, 0), smp(10, 2267), smp(15, 2266), smp(20, 1500), smp(30, 2268), smp(40, 40)]
    ev = quiet.clock_evidence([(28, 35), (9, 16)], samples)
    assert ev["sclk_mhz"] == [2267, 2266, 2268] and ev["mclk_mhz"] == [1218] * 3 and ev["windows"] == 2


def test_battery_runs_every_eligible_unit_with_full_ladders():
    """User decision 2026-11-02 (after quiet_core01_max): no consolidated subset; every eligible
    (ladder, case) with every value and slot. An explicit `units` list still validates."""
    spec, bat = explore.definition(), quiet.battery()
    assert "units" not in bat
    units = quiet.units(spec, bat)
    ids = [u["id"] for u in units]
    assert len(ids) == len(set(ids)) == 69
    assert {"MB-039.low", "MB-013a.full", "MB-020.full", "MB-033-medium.low"} <= set(ids)
    # corpus-derived ladders (2026-11-02): scalar-load density, its control, live accumulators
    assert {"MB-048.full", "MB-048.low", "MB-048b.full", "MB-048c.full", "MB-049.full", "MB-049.low"} <= set(ids)
    assert not any(i.startswith(("MB-034", "MB-038", "MB-015b")) for i in ids)
    assert all("values" not in u and "slots" not in u for u in units)   # the plan takes the ladder's
    broken = {**bat, "units": [{"unit": "MB-039.full", "values": [0, 1], "slots": ["stock"]}]}
    with pytest.raises(run.MechanismsError, match="reference slot"):
        quiet.units(spec, broken)
    with pytest.raises(run.MechanismsError, match="blocked"):
        quiet.units(spec, {**bat, "units": [{"unit": "MB-034.full"}]})
