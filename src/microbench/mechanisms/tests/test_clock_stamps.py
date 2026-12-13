"""Independent stamp arithmetic and failure controls; no GPU is exercised."""

import json

import pytest

from core import provenance
from microbench.mechanisms import explore, quiet
from microbench.mechanisms.clock_stamps import (
    EXTENDED_ROW,
    ROW,
    SAME_DISPATCH_MARKER,
    ClockStampError,
    analyze,
    decode_same_dispatch,
    fit_realtime_frequency,
)
from microbench.mechanisms.run import HERE, MechanismsError, _validate_clock_abi, dispatch


def row(c0=100, c1=2100, r0=10, r1=110, width=32):
    return ROW.pack(c0, c1, r0, 0, r1, 0, width, 0)


def test_clock_stamp_frequency_overhead_and_wrap():
    result = analyze(row(), 1, 32, 100e6, 2.1e9, 2e9, [8, 10, 12])
    assert result["all_clocks_verified"]
    assert result["waves"][0]["cycles_corrected"] == 1990
    wrapped = analyze(row(c0=(1 << 20) - 100, c1=1900), 1, 32, 100e6, 2.1e9, 2e9, [10])
    assert wrapped["waves"][0]["cycles_raw"] == 2000


def test_clock_stamp_rejects_missing_wrong_width_and_wrap_risk():
    with pytest.raises(ClockStampError, match="poisoned"):
        analyze(row(c0=0xFFFFFFFF), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="subgroup"):
        analyze(row(width=64), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="wrap guard"):
        analyze(row(r1=30000), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="did not advance"):
        analyze(row(r1=10), 1, 32, 100e6, 2.1e9, 2e9, [10])
    with pytest.raises(ClockStampError, match="20 bits"):
        analyze(row(c0=1 << 20), 1, 32, 100e6, 2.1e9, 2e9, [10])


@pytest.mark.parametrize('start,end', [(0, 0), (1, 17), ((1 << 20) - 3, 2), ((1 << 20) - 1, (1 << 20) - 1)])
def test_same_dispatch_stamp_round_trip_preserves_both_raw_empty_endpoints(start, end):
    raw = EXTENDED_ROW.pack(1, 3, 10, 0, 110, 0, 32, 0,
                            start, end, 120, 0, 130, 0, 32, SAME_DISPATCH_MARKER)
    measured, pairs = decode_same_dispatch(raw, 32)
    assert measured == row(c0=1, c1=3)
    assert pairs == [(start, end, 120, 130)]
    assert ((end - start) & ((1 << 20) - 1)) == ((pairs[0][1] - pairs[0][0]) & ((1 << 20) - 1))


def test_same_dispatch_stamp_rejects_legacy_poison_and_wrong_wave():
    with pytest.raises(ClockStampError, match='length'):
        decode_same_dispatch(row(), 32)
    with pytest.raises(ClockStampError, match='poison'):
        decode_same_dispatch(bytes([255]) * 64, 32)
    with pytest.raises(ClockStampError, match='subgroup'):
        decode_same_dispatch(EXTENDED_ROW.pack(1, 3, 10, 0, 110, 0, 64, 0,
                                              1, 3, 120, 0, 130, 0, 64, SAME_DISPATCH_MARKER), 32)
    with pytest.raises(ClockStampError, match='empty-region realtime'):
        decode_same_dispatch(EXTENDED_ROW.pack(1, 3, 10, 0, 110, 0, 32, 0,
                                              1, 3, 120, 0, 119, 0, 32, SAME_DISPATCH_MARKER), 32)


def test_tick_bounds_cover_quantizer_phase_and_do_not_assign_zero_duration():
    from fractions import Fraction

    from microbench.mechanisms.clock_stamps import tick_delta_bounds

    for phase in range(100):
        for duration in (0, 1, 2, 99, 100, 101, 250):
            start = Fraction(phase, 100)
            elapsed = Fraction(duration, 100)
            delta = (start + elapsed).__floor__() - start.__floor__()
            low, high = tick_delta_bounds(delta)
            assert low <= elapsed <= high
    assert tick_delta_bounds(0) == (0, 1)
    assert tick_delta_bounds(0, 2) == (0, 2)
    # A counter advancing in steps of two must use a two-unit bound.
    assert tick_delta_bounds(4, 2) == (2, 6)
    # A step-two counter can retain one value over 1.5 numerical tick units.
    # Observing equal endpoints therefore cannot justify a unit-tick bound.
    assert Fraction(3, 2) > tick_delta_bounds(0, 1)[1]
    assert Fraction(3, 2) < tick_delta_bounds(0, 2)[1]
    with pytest.raises(ClockStampError):
        tick_delta_bounds(0, 0)
    with pytest.raises(ClockStampError):
        tick_delta_bounds(-1)
    # The extra tick must tighten the wrap test even when the old point bound fits.
    with pytest.raises(ClockStampError, match='wrap guard'):
        analyze(row(r0=0, r1=17476), 1, 32, 100e6, 3e9, 2e9, [8])
    with pytest.raises(ClockStampError, match='resolution'):
        analyze(row(r0=0, r1=1), 1, 32, 100e6, 3e9, 2e9, [8])


def test_clock_dispatch_rejects_partial_or_unspecified_subgroup_before_build(tmp_path):
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 65, 64, clock=True, required_subgroup=32)
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 64, 64, clock=True)
    with pytest.raises(MechanismsError, match="explicit subgroup size and full workgroups"):
        dispatch(None, "unused", "unused", tmp_path / "unused.spv", 65, 64,
                 full_subgroups=True, required_subgroup=32)


def test_extended_shader_requests_64_byte_runner_rows(tmp_path):
    ladder = {'kernel': 'kernel_fma_multiplicand.comp', 'variable': 'CLOCK'}
    assert explore.clock_stamps(ladder, 0) is False
    assert explore.clock_stamps(ladder, 6) is True
    assert explore.clock_stamps(ladder, 8) == 2
    assert quiet._kwargs(ladder, 8)['clock'] == 2
    with pytest.raises(MechanismsError, match='clock must be'):
        dispatch(None, 'unused', 'unused', tmp_path / 'unused', 64, 64, clock=3)


def test_extended_shader_abi_cannot_use_legacy_stamp_allocation(tmp_path):
    spv = tmp_path / 'variant.spv'
    spv.write_bytes(b'spirv')
    manifest = {'source': str(HERE / 'kernel_fma_multiplicand.comp'),
                'identity': {'defines': {'CLOCK': 8},
                             'source_sha256': provenance.sha256_file(HERE / 'kernel_fma_multiplicand.comp')},
                'spv_sha256': provenance.sha256_file(spv)}
    spv.with_suffix('.json').write_text(json.dumps(manifest))
    _validate_clock_abi(spv, 2)
    with pytest.raises(MechanismsError, match='64-byte'):
        _validate_clock_abi(spv, True)
    manifest['identity']['source_sha256'] = 'obsolete'
    spv.with_suffix('.json').write_text(json.dumps(manifest))
    with pytest.raises(MechanismsError, match='64-byte'):
        _validate_clock_abi(spv, True)
    manifest['identity']['source_sha256'] = provenance.sha256_file(HERE / 'kernel_fma_multiplicand.comp')
    spv.with_suffix('.json').write_text(json.dumps(manifest))
    spv.write_bytes(b'changed')
    with pytest.raises(MechanismsError, match='64-byte'):
        _validate_clock_abi(spv, 2)


def test_realtime_fit_does_not_assume_vulkan_timestamp_frequency():
    # Vulkan timestamp period is 10 ns (100 MHz), but the shader counter here
    # runs at 50 MHz and begins 5 us after the timestamp bracket starts.
    blocks = [[{'work': work, 'duration_ns': ns, 'realtime_ticks': (ns - 5000) / 20}
               for work, ns in ((1, 25_000), (2, 45_000), (3, 85_000))] for _ in range(10)]
    result = fit_realtime_frequency(blocks, 10)
    assert result['frequency_hz'] == pytest.approx(50e6)
    assert result['ci95_hz'] == pytest.approx([50e6, 50e6])
    assert result['qualification'].startswith('arithmetic_only')
    assert result['resolution_bound_ticks'] is None


def test_realtime_fit_rejects_small_range_and_nonlinear_counter():
    blocks = [[{'work': i, 'duration_ns': i * 20_000, 'realtime_ticks': i * 1000}
               for i in (1, 2, 3)] for _ in range(10)]
    short = [[{**sample, 'duration_ns': sample['duration_ns'] / 100} for sample in block] for block in blocks]
    with pytest.raises(ClockStampError, match='range'):
        fit_realtime_frequency(short, 10)
    nonlinear = [[{**sample, 'realtime_ticks': sample['realtime_ticks'] + (500 if sample['work'] == 2 else 0)}
                  for sample in block] for block in blocks]
    with pytest.raises(ClockStampError, match='nonlinear'):
        fit_realtime_frequency(nonlinear, 10)
    with pytest.raises(ClockStampError, match='ten independent'):
        fit_realtime_frequency(blocks[:9], 10)
