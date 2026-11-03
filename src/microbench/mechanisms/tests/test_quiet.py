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
