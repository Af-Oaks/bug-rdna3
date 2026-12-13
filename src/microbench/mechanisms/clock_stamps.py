"""Validate raw clock-twin stamp rows and derive per-wave measurements.

This owner-local analysis requires independently measured realtime frequency and
does not enable clocks, dispatch a shader, or qualify its instruction bracket.
"""

from __future__ import annotations

import math
import random
import struct
from itertools import pairwise
from statistics import fmean, median

from core.errors import TccError

ROW = struct.Struct("<8I")
EXTENDED_ROW = struct.Struct("<16I")
POISON = 0xFFFFFFFF
CYCLE_MASK = (1 << 20) - 1
MAX_UNAMBIGUOUS_CYCLES = 1 << 19
SAME_DISPATCH_MARKER = 0xA5C30001


class ClockStampError(TccError):
    """A stamp buffer or its calibration cannot support interpretation."""


def tick_delta_bounds(delta: int, quantum_ticks: int = 1) -> tuple[int, int]:
    """Conservative duration bounds in ticks for two quantized counter reads.

    For Q(t)=q*floor((f*t+phase)/q), d bounds f*duration by d±q.
    The default is a synthetic unit-tick model, not a hardware assertion.
    Hardware analysis must supply an independently established upper bound q.
    """
    if type(delta) is not int or delta < 0 or type(quantum_ticks) is not int or quantum_ticks < 1:
        raise ClockStampError('nonnegative integer tick difference required')
    return max(0, delta - quantum_ticks), delta + quantum_ticks


def decode(raw: bytes, subgroup: int) -> list[tuple[int, int, int, int]]:
    """Validate every raw row before returning cycle and REALTIME endpoints."""
    if subgroup not in (32, 64) or not raw or len(raw) % ROW.size:
        raise ClockStampError("invalid subgroup or stamp buffer length")
    decoded = []
    for index, (c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved) in enumerate(ROW.iter_unpack(raw)):
        if any(x == POISON for x in (c0, c1, r0lo, r0hi, r1lo, r1hi, width)):
            raise ClockStampError(f"wave {index}: missing or ambiguous poisoned stamp")
        if width != subgroup or reserved != 0:
            raise ClockStampError(f"wave {index}: subgroup or reserved field mismatch")
        if c0 > CYCLE_MASK or c1 > CYCLE_MASK:
            raise ClockStampError(f"wave {index}: cycle stamp exceeds 20 bits")
        r0, r1 = r0lo | r0hi << 32, r1lo | r1hi << 32
        if r1 <= r0:
            raise ClockStampError(f"wave {index}: realtime did not advance")
        decoded.append((c0, c1, r0, r1))
    return decoded


def decode_same_dispatch(raw: bytes, subgroup: int) -> tuple[bytes, list[tuple[int, int, int, int]]]:
    """Decode experimental CLOCK=8 rows; this does not prove ISA placement or dataflow.

    Each 64-byte row stores both raw cycle pairs and their separate REALTIME
    pairs. Legacy 32-byte rows are rejected rather than reinterpreted as data.
    """
    if subgroup not in (32, 64) or not raw or len(raw) % EXTENDED_ROW.size:
        raise ClockStampError("invalid subgroup or same-dispatch stamp length")
    measured, empty_pairs = bytearray(), []
    for i, words in enumerate(EXTENDED_ROW.iter_unpack(raw)):
        c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved, e0, e1, er0lo, er0hi, er1lo, er1hi, ewidth, marker = words
        if any(x == POISON for x in (*words[:7], *words[8:15])):
            raise ClockStampError(f"wave {i}: missing or ambiguous poisoned stamp")
        if width != subgroup or ewidth != subgroup or reserved != 0 or marker != SAME_DISPATCH_MARKER:
            raise ClockStampError(f"wave {i}: subgroup or same-dispatch marker mismatch")
        if e0 > CYCLE_MASK or e1 > CYCLE_MASK:
            raise ClockStampError(f"wave {i}: empty cycle stamp exceeds 20 bits")
        er0, er1 = er0lo | er0hi << 32, er1lo | er1hi << 32
        if er1 < er0:
            raise ClockStampError(f"wave {i}: empty-region realtime reversed")
        if er0 < (r1lo | r1hi << 32):
            raise ClockStampError(f"wave {i}: empty REALTIME bracket precedes work end")
        measured.extend(ROW.pack(c0, c1, r0lo, r0hi, r1lo, r1hi, width, 0))
        empty_pairs.append((e0, e1, er0, er1))
    decode(bytes(measured), subgroup)
    return bytes(measured), empty_pairs


def fit_realtime_frequency(blocks: list[list[dict]], timestamp_period_ns: float, *,
                           resamples: int = 2000, seed: int = 42) -> dict:
    """Estimate REALTIME Hz from independently timestamped, variable-length dispatches.

    Every independent block supplies the same >=3 work levels, each a single
    dispatch's Vulkan timestamp duration in ns and its shader REALTIME tick span.
    The fitted intercept absorbs constant dispatch/bracket overhead. Whole-block
    bootstrap gives the 95% interval. This arithmetic alone does not verify the
    raw records, quiet-run isolation, shader identity or timing gates.
    """
    if len(blocks) < 10 or not math.isfinite(timestamp_period_ns) or timestamp_period_ns <= 0:
        raise ClockStampError("at least ten independent blocks and a positive timestamp period required")
    if resamples < 100:
        raise ClockStampError("at least 100 bootstrap resamples required")
    slopes, residuals, levels = [], [], None
    for block in blocks:
        try:
            samples = sorted(block, key=lambda item: item['work'])
            work = [item['work'] for item in samples]
            xs = [float(item['duration_ns']) for item in samples]
            ys = [float(item['realtime_ticks']) for item in samples]
        except (KeyError, TypeError, ValueError) as exc:
            raise ClockStampError("malformed calibration observation") from exc
        if (len(work) < 3 or any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in work)
                or len(set(work)) != len(work) or (levels is not None and work != levels)):
            raise ClockStampError("blocks require the same three or more distinct positive work levels")
        levels = work
        if any(not math.isfinite(x) or x <= 0 for x in xs + ys):
            raise ClockStampError("calibration observations must be positive and finite")
        if any(b <= a for a, b in pairwise(xs)) or any(b <= a for a, b in pairwise(ys)):
            raise ClockStampError("duration and realtime ticks must increase with work")
        span = xs[-1] - xs[0]
        if span < 1000 * timestamp_period_ns:
            raise ClockStampError("calibration duration range is too small for timestamp resolution")
        mx, my = fmean(xs), fmean(ys)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum((x - mx) ** 2 for x in xs)
        residual = max(abs(y - (my + slope * (x - mx))) for x, y in zip(xs, ys, strict=True)) / (ys[-1] - ys[0])
        if slope <= 0 or residual > 0.01:
            raise ClockStampError("calibration fit is nonlinear by more than 1% of its measured range")
        slopes.append(slope * 1e9)
        residuals.append(residual)
    rng = random.Random(seed)
    boots = sorted(median(rng.choices(slopes, k=len(slopes))) for _ in range(resamples))
    low, high = boots[int(0.025 * resamples)], boots[int(0.975 * resamples) - 1]
    estimate = median(slopes)
    return {"frequency_hz": estimate, "ci95_hz": [low, high], "blocks": len(blocks),
            "resolution_bound_ticks": None, "resolution_status": "not_established_by_frequency_fit",
            "work_levels": levels, "max_fit_residual_pct": max(residuals) * 100,
            "interval_width_pct": (high - low) / estimate * 100,
            "resamples": resamples, "seed": seed,
            "qualification": "arithmetic_only_requires_raw_provenance_and_quiet_run_validation"}


def analyze(raw: bytes, waves: int, subgroup: int, realtime_hz: float,
            max_clock_hz: float, target_hz: float, empty_cycles: list[int], *, quantum_ticks: int = 1) -> dict:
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
    for i, (c0, c1, r0, r1) in enumerate(decode(raw, subgroup)):
        dr = r1 - r0
        tick_low, tick_high = tick_delta_bounds(dr, quantum_ticks)
        if tick_high / realtime_hz * max_clock_hz >= MAX_UNAMBIGUOUS_CYCLES:
            raise ClockStampError(f"wave {i}: wrap guard failed")
        if tick_low == 0:
            raise ClockStampError(f"wave {i}: work interval has insufficient realtime resolution")
        cycles = (c1 - c0) & CYCLE_MASK
        effective = cycles * realtime_hz / dr
        bounds = [cycles * realtime_hz / tick_high, cycles * realtime_hz / tick_low]
        rows.append({"wave": i, "cycle_start": c0, "cycle_end": c1,
                     "realtime_start": r0, "realtime_end": r1, "cycles_raw": cycles,
                     "cycles_corrected": cycles - overhead, "effective_hz": effective,
                     "realtime_tick_bounds": [tick_low, tick_high], "effective_hz_bounds": bounds,
                     "clock_verified": all(abs(hz / target_hz - 1) <= 0.02 for hz in bounds)})
    return {"waves": rows, "empty_median_cycles": overhead, "quantum_ticks_model": quantum_ticks,
            "all_clocks_verified": all(row["clock_verified"] for row in rows)}
