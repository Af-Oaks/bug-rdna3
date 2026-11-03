"""Check the address-unique probe used by the MB-050 fault control."""

import struct

import pytest

from microbench.mechanisms import oracle, run, scalar_density_fault, scalar_density_impulse


@pytest.mark.parametrize("loads", scalar_density_fault.VALUES)
@pytest.mark.parametrize("iteration", [0, 32])
def test_each_probe_fault_changes_the_expected_word_pair(loads, iteration):
    words = [(i ^ 0xA5A5A5A5) for i in range(scalar_density_fault.PROBE_BYTES // 4)]
    for j in range(loads):
        index = ((iteration // 32) * 40503 + j * 977 + scalar_density_fault.ITERATIONS) & 255
        expected = (index * 4 ^ 0xA5A5A5A5, (index * 4 + 1) ^ 0xA5A5A5A5)
        assert tuple(words[4 * index:4 * index + 2]) == expected
        wrong = index ^ 1
        assert tuple(words[4 * wrong:4 * wrong + 2]) != expected


@pytest.mark.parametrize("pattern", ["impulse:-1", "impulse:01", "impulse:256", "impulse:"])
def test_impulse_pattern_fails_closed_before_dispatch(pattern, tmp_path):
    with pytest.raises(run.MechanismsError, match=r"probe|impulse"):
        run.dispatch(None, "stock", "invalid", tmp_path / "shader.spv", 64, 64, mode="validate",
                     probe_bytes=4096, probe_pattern=pattern)


def test_impulse_probe_is_never_timed(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "_EXPLORE_ACTIVE", True)
    with pytest.raises(run.MechanismsError, match="untimed"):
        run.dispatch(None, "stock", "invalid", tmp_path / "shader.spv", 64, 64, mode="time",
                     probe_bytes=4096, probe_pattern="impulse:0")


@pytest.mark.parametrize("loads", scalar_density_impulse.VALUES)
@pytest.mark.parametrize("iterations", [64, 128])
def test_impulse_indices_are_unique_across_both_passes(loads, iterations):
    indices = scalar_density_impulse.addresses(loads, iterations)
    assert len(indices) == 2 * loads == len(set(indices))
    assert all(0 <= index < 256 for index in indices)


@pytest.mark.parametrize("iterations", [64, 128])
def test_impulse_output_requires_one_exact_increment_in_each_component(tmp_path, iterations):
    path = tmp_path / "output.bin"
    values = [oracle.expected(i, iterations) for i in range(64)]
    path.write_bytes(b"".join(struct.pack("=4f", x + 1, y + 1, z, w) for x, y, z, w in values))
    scalar_density_impulse.verify_impulse_output(path, iterations)
    x, y, z, w = values[63]
    path.write_bytes(path.read_bytes()[:-16] + struct.pack("=4f", x + 2, y + 1, z, w))
    with pytest.raises(run.MechanismsError, match="unexpected impulse output"):
        scalar_density_impulse.verify_impulse_output(path, iterations)
