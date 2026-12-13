"""Independent closed-form input and output for MB-065 (no shader-loop model)."""
from __future__ import annotations

import struct

from core.errors import TccError

ROW = struct.Struct('<4f')
COUNT_MAX = 65536
ITERATIONS_MAX = 1048576
WORK_MAX = 268435456


class OperandOracleError(TccError):
    """The case or output violates the MB-065 oracle contract."""


def validate(count: int, iterations: int) -> None:
    if (type(count) is not int or type(iterations) is not int or not 1 <= count <= COUNT_MAX
            or not 1 <= iterations <= ITERATIONS_MAX or count * iterations > WORK_MAX
            or 253 + 5 * iterations >= 1 << 24):
        raise OperandOracleError('case outside the exact integer/work bounds')


def input_row(index: int) -> tuple[int, int, int, int]:
    return 1 + index % 251, 3 + 17 * index % 251, 1 + index % 3, 1 + 7 * index % 5


def input_bytes(count: int, iterations: int) -> bytes:
    validate(count, iterations)
    return b''.join(ROW.pack(*input_row(i)) for i in range(count))


def expected_bytes(count: int, iterations: int) -> bytes:
    validate(count, iterations)
    out = bytearray()
    for i in range(count):
        x, y, z, w = input_row(i)
        out.extend(ROW.pack(x + iterations * z, y + iterations * w, z, w))
    return bytes(out)


def mismatches(raw: bytes, count: int, iterations: int) -> list[int]:
    expected = expected_bytes(count, iterations)
    if len(raw) != len(expected):
        raise OperandOracleError('readback byte length does not match the case')
    return [i for i in range(count) if raw[i * ROW.size:(i + 1) * ROW.size] != expected[i * ROW.size:(i + 1) * ROW.size]]
