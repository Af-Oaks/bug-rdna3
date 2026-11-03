"""Independent stamp arithmetic and failure controls; no GPU is exercised."""

import pytest

from microbench.mechanisms.clock_stamps import ROW, ClockStampError, analyze
from microbench.mechanisms.run import MechanismsError, dispatch


def row(c0=100, c1=2100, r0=10, r1=110, width=32):
    return ROW.pack(c0, c1, r0, 0, r1, 0, width, 0)


def test_clock_stamp_frequency_overhead_and_wrap():
    result = analyze(row(), 1, 32, 100e6, 2.1e9, 2e9, [8, 10, 12])
    assert result["all_clocks_verified"]
    assert result["waves"][0]["cycles_corrected"] == 1990
    wrapped = analyze(row(c0=(1 << 20) - 100, c1=1900), 1, 32, 100e6, 2.1e9, 2e9, [10])
    assert wrapped["waves"][0]["cycles_raw"] == 2000


def test_clock_stamp_rejects_missing_wrong_width_and_wrap_risk():
    with pytest.raises(ClockStampError, match="poisoned"):
        analyze(row(c0=0xFFFFFFFF), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="subgroup"):
        analyze(row(width=64), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="wrap guard"):
        analyze(row(r1=30000), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="did not advance"):
        analyze(row(r1=10), 1, 32, 100e6, 2.1e9, 2e9, [10])


def test_clock_dispatch_rejects_partial_or_unspecified_subgroup_before_build(tmp_path):
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 65, 64, clock=True, required_subgroup=32)
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 64, 64, clock=True)
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 65, 64,
                 full_subgroups=True, required_subgroup=32)
