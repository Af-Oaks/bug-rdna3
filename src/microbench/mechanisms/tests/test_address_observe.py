"""The swapped-address control demonstrates aggregate cancellation."""

from microbench.mechanisms import address_observe, oracle


def test_swapped_addresses_cancel_but_per_read_values_expose_fault():
    for stride in (1, 2, 4, 8, 16, 32, 64):
        for gid in range(64):
            residual = [0, 0]
            mismatches = 0
            for iteration in range(64):
                index = (gid * stride + iteration * 67) & 63
                expected = oracle.inputs(index)[2:]
                actual = oracle.inputs(index ^ 1)[2:]
                mismatches += actual != expected
                for component in range(2):
                    residual[component] += actual[component] - expected[component]
            assert residual == [0, 0]
            assert mismatches > 0


def test_observation_has_known_value_aliases():
    # Input values have period 15; not all address faults produce a mismatch.
    assert oracle.inputs(0)[2:] == oracle.inputs(15)[2:]
    assert address_observe.COUNT == 64 and address_observe.ITERATIONS == 64
