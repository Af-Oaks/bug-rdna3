"""Index probe and locality layout contracts, independent of Vulkan."""

import pytest

from microbench.mechanisms import explore, probe_fault, run


def test_index_probe_is_unique_and_detects_neighbor_fault():
    # XOR is bijective on uint32; test boundary and representative buffer words.
    word = lambda k: k ^ 0xA5A5A5A5  # noqa: E731
    for index in (0, 1, 63, 4095, (1 << 20) - 2, (1 << 20) - 1):
        expected = (word(4 * index), word(4 * index + 1))
        wrong = index ^ 1
        assert expected != (word(4 * wrong), word(4 * wrong + 1))
        assert all(0 <= value < (1 << 32) for value in expected)
    assert probe_fault.PROBE_BYTES == (16 << 20)


def test_locality_periods_and_lane_addresses():
    ladder = explore.definition()["ladders"]["MB-030"]
    assert ladder["values"] == [0, 2, 4, 8] and ladder["probe_pattern"] == "index"
    for log2 in ladder["values"]:
        period = 1 << log2
        for gid in (0, 1, 63, 65535):
            indices = [(gid * 64 + (i & (period - 1)) * 4096) & ((1 << 20) - 1)
                       for i in range(period)]
            assert len(set(indices)) == period
        for iteration in (0, 1, 63, 255):
            indices = [(gid * 64 + (iteration & (period - 1)) * 4096) & ((1 << 20) - 1)
                       for gid in range(64)]
            assert len(set(indices)) == 64


def test_unknown_or_unbound_probe_patterns_fail_before_dispatch(tmp_path):
    with pytest.raises(run.MechanismsError, match="probe pattern"):
        run.dispatch(None, "stock", "missing-probe", tmp_path / "kernel.spv", 64, 64, probe_pattern="index")
    with pytest.raises(run.MechanismsError, match="probe pattern"):
        run.dispatch(None, "stock", "bad-pattern", tmp_path / "kernel.spv", 64, 64, probe_bytes=4096,
                     probe_pattern="garbage")


def test_volatile_shader_changes_only_memory_qualifier():
    ordinary = (run.HERE / probe_fault.KERNEL).read_text(encoding="utf-8")
    volatile = (run.HERE / probe_fault.VOLATILE_KERNEL).read_text(encoding="utf-8")
    before = "binding = 2) readonly buffer Probe"
    after = "binding = 2) volatile readonly buffer Probe"
    assert ordinary.count(before) == 1 and volatile == ordinary.replace(before, after)
