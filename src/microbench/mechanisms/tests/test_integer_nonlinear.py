"""Independent uint32 fixtures and negative controls for MB-035."""

import struct

import pytest

from microbench.mechanisms import explore, oracle, run


def scalar(gid, iterations, serial, shift=16):
    seed = gid * 5 + 1
    states = [seed, seed + 17, seed + 37, seed + 71]
    for _ in range(iterations if serial else iterations // 4):
        for lane in range(1 if serial else 4):
            old = states[lane]
            states[lane] = ((1664525 * old + 1013904223) & 0xFFFFFFFF) ^ (old >> shift)
    return states


@pytest.mark.parametrize("serial", [False, True])
def test_independent_numpy_oracle_matches_scalar_and_rejects_wrong_shift(serial):
    count, iterations = 64, 64
    expected = oracle.integer_chain_buffer(count, iterations, serial)
    reference = b"".join(struct.pack("<4I", *scalar(gid, iterations, serial)) for gid in range(count))
    bad = b"".join(struct.pack("<4I", *scalar(gid, iterations, serial, shift=15)) for gid in range(count))
    assert expected == reference
    assert oracle.integer_chain_mismatches(expected, count, iterations, serial) == []
    assert oracle.integer_chain_mismatches(bad, count, iterations, serial) == list(range(count))
    with pytest.raises(oracle.MechOracleError, match="bytes"):
        oracle.integer_chain_mismatches(expected[:-1], count, iterations, serial)


def test_oracle_selection_and_timing_gate():
    ladder = explore.definition()["ladders"]["MB-035"]
    assert explore._output_oracle(ladder, 0) == "u32-independent"
    assert explore._output_oracle(ladder, 1) == "u32-serial"
    with pytest.raises(run.MechanismsError, match="no output oracle"):
        explore._output_oracle(ladder, 2)
    with pytest.raises(run.MechanismsError, match="timing blocked"):
        explore.explore(None, "MB-035", "must-not-run", timing=True)
