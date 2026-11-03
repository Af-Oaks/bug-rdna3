"""CPU regressions for the fp32_vopd oracle: exactness, bounds and tail geometry."""

import numpy as np
import pytest

from microbench.fp32_vopd import oracle


def test_hand_checked_closed_form():
    # The worked case from the MN-001 study guide, computed by hand.
    assert oracle.expected(2, 7) == (24, 72, 3, 5)
    assert oracle.expected(0, 7) == (8, 10, 1, 1)
    assert oracle.expected(1, 7) == (16, 41, 2, 3)


def test_closed_form_agrees_with_the_recurrence_it_replaces():
    """The oracle must not run the shader's loop, but it must equal it.

    Running the loop here, in the test rather than in the oracle, is the point:
    the shipped oracle stays a closed form, and this check is what licenses it.
    """
    for i in (0, 1, 2, 64, 65, 250, 65535):
        for n in (1, 7, 13, 100, 1000):
            x, y, z, w = oracle.inputs(i)
            for _ in range(n):
                x += z
                y += w
            assert oracle.expected(i, n) == (x, y, z, w)


def test_every_intermediate_stays_exactly_representable():
    largest = oracle.max_intermediate(oracle.COUNT_MAX, oracle.ITERATIONS_MAX)
    assert largest < oracle.EXACT_INTEGER_LIMIT
    # The bound is not comfortable by accident; record how much room there is.
    assert largest == 5243133


@pytest.mark.parametrize("count,iterations", [(1, 1), (65, 7), (4096, 100), (127, 13)])
def test_valid_cases_are_accepted(count, iterations):
    oracle.validate_case(count, iterations)


@pytest.mark.parametrize("count,iterations", [
    (0, 7),
    (65537, 7),
    (65, 0),
    (65, 1048577),
    (65536, 1048576),
])
def test_out_of_range_cases_are_refused(count, iterations):
    with pytest.raises(oracle.Fp32VopdOracleError):
        oracle.validate_case(count, iterations)


@pytest.mark.parametrize("value", [1.0, "65", True, None])
def test_malformed_case_arguments_are_refused(value):
    with pytest.raises(oracle.Fp32VopdOracleError):
        oracle.validate_case(value, 7)
    with pytest.raises(oracle.Fp32VopdOracleError):
        oracle.validate_case(65, value)


def test_work_budget_is_enforced_independently_of_each_bound():
    # Both arguments are individually legal; their product is not.
    oracle.validate_case(65536, 4096)
    with pytest.raises(oracle.Fp32VopdOracleError, match="budget"):
        oracle.validate_case(65536, 4097)


def test_partial_workgroup_geometry():
    assert oracle.workgroups(64) == 1
    assert oracle.workgroups(65) == 2
    assert oracle.workgroups(4096) == 64
    assert oracle.workgroups(1) == 1


def test_useful_additions_counts_two_chains():
    assert oracle.useful_additions(65, 7) == 2 * 65 * 7
    assert oracle.useful_additions(4096, 100) == 819200


def test_expected_buffer_round_trips_exactly():
    raw = oracle.expected_buffer(65, 7)
    table = oracle.read_vec4_buffer(raw, 65)
    assert table.dtype == np.dtype("<f4")
    for i in range(65):
        assert tuple(int(v) for v in table[i]) == oracle.expected(i, 7)


def test_correct_readback_has_no_mismatches():
    assert oracle.mismatches(oracle.expected_buffer(4096, 100), 4096, 100) == []


def test_zero_work_readback_is_rejected():
    """The input buffer is what a dispatch that never ran leaves behind."""
    wrong = oracle.mismatches(oracle.input_buffer(65), 65, 7)
    # Invocation 0 has z=w=1 and starts at (1,3); after 7 iterations it must move.
    assert len(wrong) == 65


def test_single_component_corruption_is_caught():
    table = oracle.read_vec4_buffer(oracle.expected_buffer(65, 7), 65).copy()
    table[17, 3] += 1
    assert oracle.mismatches(table.tobytes(), 65, 7) == [17]


def test_poisoned_and_nonfinite_readbacks_are_rejected():
    for poison in (np.nan, np.inf, -np.inf):
        table = oracle.read_vec4_buffer(oracle.expected_buffer(65, 7), 65).copy()
        table[3, 0] = poison
        assert oracle.mismatches(table.tobytes(), 65, 7) == [3]


def test_partial_write_leaves_the_last_invocation_wrong():
    """A dispatch told to write count-1 invocations leaves the tail poisoned."""
    table = oracle.read_vec4_buffer(oracle.expected_buffer(65, 7), 65).copy()
    table[64, :] = np.nan
    assert oracle.mismatches(table.tobytes(), 65, 7) == [64]


@pytest.mark.parametrize("size", [0, 4, 65 * 16 - 4, 65 * 16 + 4])
def test_wrong_length_readback_is_refused(size):
    with pytest.raises(oracle.Fp32VopdOracleError, match="bytes"):
        oracle.mismatches(b"\0" * size, 65, 7)
