"""Independent integer closed form shared by every mechanisms kernel (copied from fp32_vopd 2026-10-25, owned here).

This module is deliberately a second, separate implementation of the same
mathematics the C++ runner checks internally. Two independent oracles are the
point: a single oracle that shares code with the thing it validates cannot
detect a defect in the shared part. Nothing here imports the runner, the
canary, or any sibling microbenchmark.

The closed form is evaluated in Python integers and converted to float32 once.
It never runs the shader's iteration loop -- a shared loop shape could share a
defect (study step 2 in the MN-001 findings).

Exactness argument, which is what licenses bitwise comparison:

    x = (1 + i mod 251) + n * (1 + i mod 3)   <= 251 + 3 * 1048576 = 3145979
    y = (3 + (17i) mod 251) + n * (1 + (7i) mod 5) <= 253 + 5 * 1048576 = 5243133

Both bounds are below 2**24 = 16777216, the largest integer above which float32
stops representing every integer. Every intermediate of the shader's repeated
addition is a positive integer under the same bound, so each FP32 add is exact
and host and device must agree bit for bit. Outside these bounds the comparison
would have to become a tolerance, so the bounds are enforced, not documented.
"""

from __future__ import annotations

import numpy as np

from core.errors import TccError

COUNT_MIN, COUNT_MAX = 1, 65536
ITERATIONS_MIN, ITERATIONS_MAX = 1, 1048576
WORK_BUDGET_MAX = 268435456
LOCAL_SIZE = 64
EXACT_INTEGER_LIMIT = 1 << 24
COMPONENTS = 4


class MechOracleError(TccError):
    """Case bounds or readback comparison failures."""


def validate_case(count: int, iterations: int) -> None:
    """Reject any case whose arithmetic would leave the exactly-representable range."""
    for name, value in (("count", count), ("iterations", iterations)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise MechOracleError(f"{name} must be a plain integer, got {value!r}")
    if not COUNT_MIN <= count <= COUNT_MAX:
        raise MechOracleError(f"count {count} outside [{COUNT_MIN},{COUNT_MAX}]")
    if not ITERATIONS_MIN <= iterations <= ITERATIONS_MAX:
        raise MechOracleError(
            f"iterations {iterations} outside [{ITERATIONS_MIN},{ITERATIONS_MAX}]")
    if count * iterations > WORK_BUDGET_MAX:
        raise MechOracleError(
            f"count*iterations {count * iterations} exceeds the frozen budget {WORK_BUDGET_MAX}")
    largest = max_intermediate(count, iterations)
    if largest >= EXACT_INTEGER_LIMIT:
        raise MechOracleError(
            f"largest intermediate {largest} reaches {EXACT_INTEGER_LIMIT}; FP32 would round")


def max_intermediate(count: int, iterations: int) -> int:
    """The largest integer any lane holds, over both chains and every invocation."""
    values = [max(chain_x(i, iterations), chain_y(i, iterations)) for i in range(count)]
    return max(values)


def start_x(i: int) -> int:
    return 1 + i % 251


def start_y(i: int) -> int:
    return 3 + (17 * i) % 251


def step_z(i: int) -> int:
    return 1 + i % 3


def step_w(i: int) -> int:
    return 1 + (7 * i) % 5


def chain_x(i: int, n: int) -> int:
    return start_x(i) + n * step_z(i)


def chain_y(i: int, n: int) -> int:
    return start_y(i) + n * step_w(i)


def inputs(i: int) -> tuple[int, int, int, int]:
    """The four integers invocation i reads: (x0, y0, z, w)."""
    return start_x(i), start_y(i), step_z(i), step_w(i)


def expected(i: int, n: int) -> tuple[int, int, int, int]:
    """Closed form of what invocation i must write after n iterations."""
    return chain_x(i, n), chain_y(i, n), step_z(i), step_w(i)


def useful_additions(count: int, iterations: int) -> int:
    """Two chains, one addition each, per iteration per invocation.

    This counts additions, not FLOPs of some other shape: two adds are not two
    FMAs, and a VOPD encoding is not a denominator. Initialization, the buffer
    load, the store and the scalar loop are outside this number but inside the
    measured dispatch time.
    """
    return 2 * count * iterations


def input_buffer(count: int) -> bytes:
    """The exact bytes the runner must upload: count * vec4, float32, tightly packed."""
    validate_case(count, ITERATIONS_MIN)
    table = np.array([inputs(i) for i in range(count)], dtype=np.int64)
    return _to_float32_bytes(table)


def expected_buffer(count: int, iterations: int) -> bytes:
    """The exact bytes a correct dispatch must produce."""
    validate_case(count, iterations)
    table = np.array([expected(i, iterations) for i in range(count)], dtype=np.int64)
    return _to_float32_bytes(table)


def integer_chain_buffer(count: int, iterations: int, serial: bool) -> bytes:
    """Exact uint32 nonlinear-chain output, independently computed on the host."""
    validate_case(count, iterations)
    if iterations % 4:
        raise MechOracleError("integer-chain iterations must be divisible by four")
    seeds = np.arange(count, dtype=np.uint64) * 5 + 1
    state = np.stack([seeds, seeds + 17, seeds + 37, seeds + 71], axis=1)
    updates = iterations if serial else iterations // 4
    width = 1 if serial else 4
    for _ in range(updates):
        prior = state[:, :width].copy()
        state[:, :width] = ((prior * 1664525 + 1013904223) & 0xFFFFFFFF) ^ (prior >> 16)
    return state.astype("<u4").tobytes()


def integer_chain_mismatches(raw: bytes, count: int, iterations: int, serial: bool) -> list[int]:
    expected = integer_chain_buffer(count, iterations, serial)
    if len(raw) != len(expected):
        raise MechOracleError(f"readback is {len(raw)} bytes, expected {len(expected)}")
    actual_words = np.frombuffer(raw, dtype="<u4").reshape(count, COMPONENTS)
    expected_words = np.frombuffer(expected, dtype="<u4").reshape(count, COMPONENTS)
    return np.flatnonzero(np.any(actual_words != expected_words, axis=1)).tolist()


def _to_float32_bytes(table: np.ndarray) -> bytes:
    """One conversion from exact integers to float32; no arithmetic in float space."""
    if table.ndim != 2 or table.shape[1] != COMPONENTS:
        raise MechOracleError(f"expected an N x {COMPONENTS} integer table")
    if table.size and int(table.max()) >= EXACT_INTEGER_LIMIT:
        raise MechOracleError("table holds a value float32 cannot represent exactly")
    converted = table.astype(np.float32)
    if not np.array_equal(converted.astype(np.int64), table):
        raise MechOracleError("float32 conversion was not exact")
    return converted.tobytes()


def read_vec4_buffer(raw: bytes, count: int) -> np.ndarray:
    """Interpret a readback as count * vec4 float32, refusing any wrong length."""
    wanted = count * COMPONENTS * 4
    if len(raw) != wanted:
        raise MechOracleError(f"readback is {len(raw)} bytes, expected {wanted}")
    return np.frombuffer(raw, dtype="<f4").reshape(count, COMPONENTS)


def mismatches(raw: bytes, count: int, iterations: int) -> list[int]:
    """Indices of invocations whose readback is not bitwise equal to the closed form.

    Bitwise, not approximate: the bounds above guarantee exactness, so any
    difference at all is a real defect. NaN and infinity therefore also fail,
    which is deliberate -- a poisoned buffer that was never written must not
    pass, and NaN != NaN would make an equality test silently vacuous.
    """
    got = read_vec4_buffer(raw, count)
    want = read_vec4_buffer(expected_buffer(count, iterations), count)
    differing = got.view("<u4") != want.view("<u4")
    return [int(i) for i in np.flatnonzero(differing.any(axis=1))]


def workgroups(count: int) -> int:
    """Dispatch geometry. 65 invocations at local size 64 is two workgroups, which is
    why the shader needs its `gid >= count` tail guard: the second workgroup starts
    63 invocations that must write nothing."""
    return (count + LOCAL_SIZE - 1) // LOCAL_SIZE
