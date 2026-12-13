"""MB-065 independent structural decoder for extended same-dispatch stamps.

No cycle-frequency, wrap, bracket-placement or timing claims follow from this.
"""
import struct

from core.errors import TccError

ROW = struct.Struct('<16I')


class StampError(TccError):
    """A stamp buffer does not match the MB-065 extended layout."""


def decode(raw: bytes, waves: int, subgroup: int) -> list[dict]:
    if (type(waves) is not int or waves < 1 or type(subgroup) is not int or subgroup not in (32, 64)
            or len(raw) != waves * ROW.size):
        raise StampError('invalid wave count, subgroup or stamp length')
    result = []
    for index, words in enumerate(ROW.iter_unpack(raw)):
        c0, c1, r0lo, r0hi, r1lo, r1hi, width, reserved, e0, e1, er0lo, er0hi, er1lo, er1hi, ew, marker = words
        if any(value == 0xffffffff for value in (*words[:7], *words[8:15])):
            raise StampError(f'wave {index}: poisoned stamp')
        if width != subgroup or ew != subgroup or reserved != 0 or marker != 0xa5c30001:
            raise StampError(f'wave {index}: width or marker mismatch')
        if any(value >= 1 << 20 for value in (c0, c1, e0, e1)):
            raise StampError(f'wave {index}: cycle stamp exceeds 20 bits')
        r0, r1, er0, er1 = (r0lo | r0hi << 32, r1lo | r1hi << 32,
                             er0lo | er0hi << 32, er1lo | er1hi << 32)
        if not (r0 < r1 <= er0 <= er1):
            raise StampError(f'wave {index}: REALTIME stamps are unordered')
        result.append({'work_cycles': [c0, c1], 'work_realtime': [r0, r1],
                       'empty_cycles': [e0, e1], 'empty_realtime': [er0, er1],
                       'empty_realtime_delta_ticks': er1 - er0, 'empty_realtime_tick_bounds': None,
                       'empty_subtick': er1 == er0,
                       'interpretation': 'raw quantized ticks; calibrated frequency/resolution and wrap gates required'})
    return result
