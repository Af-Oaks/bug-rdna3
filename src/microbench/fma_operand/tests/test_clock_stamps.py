"""Layout validation is not frequency calibration or timing qualification."""
import pytest

from microbench.fma_operand import clock_stamps


def test_same_dispatch_stamp_layout_and_rejections():
    words = [1, 2, 10, 0, 20, 0, 64, 0, 3, 4, 21, 0, 22, 0, 64, 0xa5c30001]
    raw = clock_stamps.ROW.pack(*words)
    result = clock_stamps.decode(raw, 1, 64)
    assert result[0]['work_realtime'] == [10, 20]
    assert result[0]['empty_realtime'] == [21, 22]
    equal = words.copy()
    equal[12] = equal[10]
    decoded = clock_stamps.decode(clock_stamps.ROW.pack(*equal), 1, 64)[0]
    assert decoded['empty_subtick'] and decoded['empty_realtime_tick_bounds'] is None
    assert decoded['empty_realtime_delta_ticks'] == 0
    assert 'calibrated' in decoded['interpretation']
    for index, value in ((0, 1 << 20), (4, 10), (10, 19), (14, 32), (15, 0), (8, 0xffffffff)):
        corrupt = words.copy()
        corrupt[index] = value
        with pytest.raises(clock_stamps.StampError):
            clock_stamps.decode(clock_stamps.ROW.pack(*corrupt), 1, 64)
    with pytest.raises(clock_stamps.StampError):
        clock_stamps.decode(raw, 2, 64)
