"""Independent CPU fixtures for MB-034's affine state check."""

import pytest

from microbench.mechanisms import explore, run

MASK = (1 << 32) - 1
A = 1664525
C = 1013904223


def advance(seed, n):
    mul, add, factor, increment = 1, 0, A, C
    while n:
        if n & 1:
            mul, add = factor * mul & MASK, (factor * add + increment) & MASK
        factor, increment = factor * factor & MASK, (factor * increment + increment) & MASK
        n >>= 1
    return (mul * seed + add) & MASK


def test_affine_reference_matches_naive_and_rejects_wrong_multiplier():
    for gid in range(64):
        for offset in (0, 17, 37, 71):
            seed = gid * 5 + 1 + offset
            good = bad = seed
            for n in range(257):
                assert advance(seed, n) == good
                if n in (16, 64, 256):
                    assert good != bad
                good = (good * A + C) & MASK
                bad = (bad * 1664527 + C) & MASK


def test_integer_ladder_has_both_modes_and_fault_disabled():
    ladder = explore.definition()["ladders"]["MB-034"]
    assert ladder["values"] == [0, 1]
    assert ladder["fixed"]["FAULT"] == 0 and ladder["step"] == 4


def test_failed_loop_qualification_blocks_timing_before_environment_or_gpu():
    with pytest.raises(run.MechanismsError, match="serial updates collapsed"):
        explore.explore(None, "MB-034", "must-not-run", timing=True)
