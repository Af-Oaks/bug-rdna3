"""Quiet-battery clocked-twin aggregation (clock_twin.summarize_slot, _span_ticks), CPU only."""

from microbench.mechanisms import clock_stamps, clock_twin

REALTIME_HZ = 100e6
TARGET_HZ = 2275e6


def rows(*waves):
    """waves: (cycles, realtime_start, realtime_ticks)"""
    out = b""
    for cycles, r0, dr in waves:
        r1 = r0 + dr
        out += clock_stamps.ROW.pack(100, (100 + cycles) & clock_stamps.CYCLE_MASK, r0 & 0xFFFFFFFF, r0 >> 32,
                                     r1 & 0xFFFFFFFF, r1 >> 32, 64, 0)
    return out


def measured(raw, dispatch_ns):
    a = clock_stamps.analyze(raw, len(raw) // 32, 64, REALTIME_HZ, clock_twin.WRAP_GUARD_HZ, TARGET_HZ, [40])
    a["span_ns"] = clock_twin._span_ticks(raw) / REALTIME_HZ * 1e9
    a["dispatch_ns"] = dispatch_ns
    return a


def test_span_ticks_takes_earliest_start_and_latest_end():
    raw = rows((1000, 5000, 300), (1000, 4000, 200), (1000, 4500, 900))
    assert clock_twin._span_ticks(raw) == 5400 - 4000


def test_slot_passes_when_clock_ratio_bracket_and_span_hold():
    # 45,500 cycles in 2,000 ticks (20 us) = 2,275 MHz exactly
    raw = rows((45500, 1_000_000, 2000), (45540, 1_000_010, 2000))
    m = [measured(raw, 21_000.0)]
    ratio = {"median": 1.001, "ci": [0.998, 1.004], "runs": 10, "verdict": "equivalent"}
    s = clock_twin.summarize_slot(m, [40, 40, 41], passes=1024, target_hz=TARGET_HZ, ratio=ratio,
                                  margin=[0.98, 1.02], bracket_passed=True, valid_runs=10, required_runs=10)
    assert s["passed"] and s["waves_clock_verified"] == 2
    assert s["empty_overhead_cycles"] == 40
    assert s["cycles_per_pass"] == ((45500 - 40) + (45540 - 40)) / 2 / 1024


def test_slot_fails_on_slow_wave_ratio_or_bracket():
    ok_raw = rows((45500, 0, 2000))
    slow_raw = rows((40000, 0, 2000))                      # 2,000 MHz: 12% below target
    ratio = {"verdict": "equivalent"}
    args = dict(passes=1024, target_hz=TARGET_HZ, margin=[0.98, 1.02], valid_runs=10, required_runs=10)
    assert not clock_twin.summarize_slot([measured(slow_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio={"verdict": "inconclusive"},
                                         bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=False, **args)["passed"]
    # a stamp span longer than the timed dispatch means the realtime clock is not the timestamp clock
    assert not clock_twin.summarize_slot([measured(ok_raw, 15_000.0)], [40], ratio=ratio, bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=True,
                                         **{**args, "valid_runs": 9})["passed"]


def test_loop_stride_reads_the_measured_loop_increment():
    from microbench.mechanisms import explore
    lads = explore.definition()["ladders"]
    assert clock_twin.loop_stride(lads["MB-062-fadd"], 16) == 1          # i++
    assert clock_twin.loop_stride(lads["MB-047a"], 2) == 16              # i += 16u
    assert clock_twin.loop_stride(lads["MB-044"], 1) == 4                # i += 4u
    assert clock_twin.loop_stride(lads["MB-049"], 64) == 64              # i += uint(LIVE), the variable
    assert clock_twin.loop_stride(lads["MB-064-vgpr2in"], 64) == 1       # ladder step 64 is not the stride


def test_counted_fit_helpers_recover_slope_and_interval():
    slope, icpt, resid = clock_twin._fit([16, 32, 64], [42 + 5 * 16, 42 + 5 * 32, 42 + 5 * 64])
    assert abs(slope - 5) < 1e-12 and abs(icpt - 42) < 1e-9 and resid < 1e-9
    med, lo, hi = clock_twin._boot([4.98, 4.99, 5.0, 5.0, 5.01])
    assert lo <= med <= hi and med == 5.0
