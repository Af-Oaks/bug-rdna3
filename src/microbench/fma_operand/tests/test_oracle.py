"""MB-065 closed-form oracle checks, independent of GPU execution."""
import pytest

from microbench.fma_operand import oracle


def test_known_answer_and_bitwise_mismatch():
    raw = oracle.expected_bytes(2, 7)
    assert oracle.ROW.unpack_from(raw, 0) == (8.0, 10.0, 1.0, 1.0)
    assert oracle.ROW.unpack_from(raw, oracle.ROW.size) == (16.0, 41.0, 2.0, 3.0)
    assert oracle.mismatches(raw, 2, 7) == []
    corrupted = bytearray(raw)
    corrupted[-1] ^= 1
    assert oracle.mismatches(bytes(corrupted), 2, 7) == [1]


@pytest.mark.parametrize('count,iterations', [(0, 1), (64, 0), (True, 1), (65537, 1), (65536, 1048576)])
def test_rejects_out_of_bounds_cases(count, iterations):
    with pytest.raises(oracle.OperandOracleError):
        oracle.expected_bytes(count, iterations)


def test_rejects_truncated_readback():
    with pytest.raises(oracle.OperandOracleError, match='length'):
        oracle.mismatches(b'', 1, 4)
