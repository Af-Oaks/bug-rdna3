"""Validate raw clock-twin stamp rows and derive per-wave measurements.

This owner-local analysis requires independently measured realtime frequency and
does not enable clocks, dispatch a shader, or qualify its instruction bracket.
"""

from __future__ import annotations

import math
import struct
from statistics import median

from core.errors import TccError

ROW = struct.Struct("<8I")
POISON = 0xFFFFFFFF
CYCLE_MASK = (1 << 20) - 1
MAX_UNAMBIGUOUS_CYCLES = 1 << 19


class ClockStampError(TccError):
    """A stamp buffer or its calibration cannot support interpretation."""


def analyze(raw: bytes, waves: int, subgroup: int, realtime_hz: float,
            max_clock_hz: float, target_hz: float, empty_cycles: list[int]) -> dict:
    if waves < 1 or subgroup not in (32, 64) or len(raw) != waves * ROW.size:
        raise ClockStampError("invalid wave count, subgroup, or stamp buffer length")
    if any(not math.isfinite(x) or x <= 0 for x in (realtime_hz, max_clock_hz, target_hz)):
        raise ClockStampError("positive finite calibrated and target frequencies required")
    if target_hz > max_clock_hz:
        raise ClockStampError("target exceeds the wrap-guard maximum")
    if not empty_cycles or any(not isinstance(x, int) or not 0 <= x <= CYCLE_MASK for x in empty_cycles):
        raise ClockStampError("valid same-profile empty-region samples required")
    overhead = median(empty_cycles)
    rows = []
    for i in range(waves):
        c0, c1, r0lo, r0hi, r1lo, r1hi, width, _reserved = ROW.unpack_from(raw, i * ROW.size)
        if any(x == POISON for x in (c0, c1, r0lo, r0hi, r1lo, r1hi, width)):
            raise ClockStampError(f"wave {i}: missing or ambiguous poisoned stamp")
        if width != subgroup:
            raise ClockStampError(f"wave {i}: subgroup mismatch")
        r0, r1 = r0lo | r0hi << 32, r1lo | r1hi << 32
        if r1 <= r0:
            raise ClockStampError(f"wave {i}: realtime did not advance")
        dr = r1 - r0
        if dr / realtime_hz * max_clock_hz >= MAX_UNAMBIGUOUS_CYCLES:
            raise ClockStampError(f"wave {i}: wrap guard failed")
        cycles = (c1 - c0) & CYCLE_MASK
        effective = cycles * realtime_hz / dr
        rows.append({"wave": i, "cycle_start": c0, "cycle_end": c1,
                     "realtime_start": r0, "realtime_end": r1, "cycles_raw": cycles,
                     "cycles_corrected": cycles - overhead, "effective_hz": effective,
                     "clock_verified": abs(effective / target_hz - 1) <= 0.02})
    return {"waves": rows, "empty_median_cycles": overhead,
            "all_clocks_verified": all(row["clock_verified"] for row in rows)}
