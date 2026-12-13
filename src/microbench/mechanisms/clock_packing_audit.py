"""Conservative bit-flow diagnostic for reported CLOCK=8 assembly.

This tracks the four cycle reads and the two 64-bit REALTIME reads through a
small, explicitly supported instruction subset into adjacent 16-byte stores.
It does not prove control-flow reachability, store-address register stability,
async completion, uploaded code, or physical GPU behaviour, and never grants
timing qualification on its own.
"""
from __future__ import annotations

import re

from . import analyze, explore

_REG = re.compile(r'^[sv]\d+$')
_RANGE = re.compile(r'^([sv])\[(\d+):(\d+)\]$')
_STORE = re.compile(r'^buffer_store_b128\s+(v\[\d+:\d+\]),\s*(.*)$')
_CLOCK = 'HW_REG_SHADER_CYCLES'
_REALTIME = 'MSG_RTN_GET_REALTIME'
_CLOCK_REGISTER = re.compile(r'hwreg\(HW_REG_SHADER_CYCLES,\s*0,\s*20\)')
_REG_TOKEN = re.compile(r'\b[sv]\[\d+:\d+\]|\b[sv]\d+\b')
_UNKNOWN = (None,) * 32


def _registers(token: str) -> list[str]:
    if _REG.fullmatch(token):
        return [token]
    match = _RANGE.fullmatch(token)
    if not match:
        return []
    first, last = int(match[2]), int(match[3])
    if last < first or last - first > 255:
        return []
    return [f'{match[1]}{i}' for i in range(first, last + 1)]


def _constant(value: int) -> tuple:
    return tuple((value >> bit) & 1 for bit in range(32))


def _source(token: str, state: dict) -> tuple:
    if _REG.fullmatch(token):
        return state.get(token, _UNKNOWN)
    try:
        return _constant(int(token, 0))
    except ValueError:
        return _UNKNOWN


def _binary(a: tuple, b: tuple, op: str) -> tuple:
    out = []
    for x, y in zip(a, b, strict=True):
        if op == 'and':
            value = 0 if x == 0 or y == 0 else y if x == 1 else x if y == 1 else x if x == y else None
        else:
            value = 1 if x == 1 or y == 1 else y if x == 0 else x if y == 0 else x if x == y else None
        out.append(value)
    return tuple(out)


def _tag(name: str, width: int = 32) -> tuple:
    return tuple((name, i) if i < width else 0 for i in range(32))


def _dual_moves(line: str) -> list[tuple[str, str]] | None:
    """Only a complete pair of scalar/constant or register moves is modeled."""
    parts = line.split('::')
    if len(parts) != 2:
        return None
    moves = []
    for part in parts:
        match = re.fullmatch(r'\s*v_dual_mov_b32\s+(v\d+),\s*(\S+)\s*', part)
        if not match:
            return None
        dest, source = match.groups()
        if not _REG.fullmatch(source):
            try:
                int(source, 0)
            except ValueError:
                return None
        moves.append((dest, source))
    return moves if moves[0][0] != moves[1][0] else None


def _dual_adds(line: str) -> list[tuple[str, str, str]] | None:
    parts = line.split('::')
    if len(parts) != 2:
        return None
    operations = []
    for part in parts:
        match = re.fullmatch(r'\s*v_dual_add_f32\s+(v\d+),\s*([sv]\d+),\s*([sv]\d+)\s*', part)
        if not match:
            return None
        operations.append(match.groups())
    return operations if operations[0][0] != operations[1][0] else None


def audit(assembly: str, subgroup: int, *, extended: bool = False) -> dict:
    """Compare saved stamp bits to all six raw reads in a single straight-line listing."""
    if subgroup not in (32, 64):
        return {'matched': False, 'reason': 'invalid subgroup'}
    state, stores, cycles, realtime = {}, [], 0, 0
    for raw in explore.expand_repetitions(assembly).splitlines():
        line = raw.partition(';')[0].split('//', 1)[0].strip()
        match = analyze._OPCODE.match(line)
        if not match:
            continue
        opcode = match.group(1)
        if '::' in line or opcode.startswith('v_dual_'):
            moves = _dual_moves(line)
            if moves is None:
                adds = _dual_adds(line)
                if adds is None:
                    return {'matched': False, 'reason': 'unsupported or malformed paired operation'}
                if any(any(isinstance(bit, tuple) for bit in state.get(reg, _UNKNOWN))
                       for operation in adds for reg in operation):
                    return {'matched': False, 'reason': 'paired arithmetic touches tracked clock bits'}
                for dest, _a, _b in adds:
                    state[dest] = _UNKNOWN
                continue
            # Both sources are read before either destination changes.
            updates = {dest: _source(source, state) for dest, source in moves}
            state.update(updates)
            continue
        operands = [part.strip() for part in line[match.end():].split(',')]
        if opcode in ('s_cmp_eq_i32', 's_cmp_lg_i32', 's_cmp_eq_u32', 's_cmp_lg_u32'):
            # These consume timestamp bits in the poison guard without writing
            # them; the separate CFG/wait audit proves their ordering.
            continue
        if opcode == 's_getreg_b32' and _CLOCK in line:
            dest = _registers(operands[0])
            if len(dest) != 1 or cycles >= 4 or not _CLOCK_REGISTER.search(line):
                return {'matched': False, 'reason': 'unexpected cycle-read destination or count'}
            state[dest[0]] = _tag(('c0', 'c1', 'e0', 'e1')[cycles], 20)
            cycles += 1
            continue
        if opcode == 's_sendmsg_rtn_b64' and _REALTIME in line:
            dest = _registers(operands[0])
            realtime_names = ('r0', 'r1', 'er0', 'er1') if extended else ('r0', 'r1')
            if len(dest) != 2 or realtime >= len(realtime_names):
                return {'matched': False, 'reason': 'unexpected REALTIME-read destination or count'}
            state[dest[0]] = _tag(realtime_names[realtime] + 'lo')
            state[dest[1]] = _tag(realtime_names[realtime] + 'hi')
            realtime += 1
            continue
        store = _STORE.match(line)
        if store:
            regs = _registers(store[1])
            tail = store[2]
            offset = re.search(r'\boffset:(\d+)\b', tail)
            address = re.sub(r'\s+offset:\d+\b', '', tail)
            if len(regs) == 4:
                stores.append((address, int(offset[1]) if offset else 0,
                               [state.get(reg, _UNKNOWN) for reg in regs]))
            continue
        dest = _registers(operands[0]) if operands else []
        if len(dest) == 1 and len(operands) >= 2 and opcode in ('s_mov_b32', 'v_mov_b32_e32', 'v_mov_b32_e64'):
            state[dest[0]] = _source(operands[1], state)
        elif len(dest) == 1 and len(operands) == 3 and opcode in ('s_and_b32', 's_or_b32'):
            state[dest[0]] = _binary(_source(operands[1], state), _source(operands[2], state),
                                     'and' if opcode == 's_and_b32' else 'or')
        elif len(dest) == 1 and len(operands) == 3 and opcode == 's_lshl_b32':
            source = _source(operands[1], state)
            try:
                shift = int(operands[2], 0)
            except ValueError:
                shift = -1
            state[dest[0]] = tuple(0 if i < shift else source[i - shift] for i in range(32)) if 0 <= shift < 32 else _UNKNOWN
        elif len(dest) == 1 and len(operands) == 3 and opcode == 's_bfe_u32':
            source = _source(operands[1], state)
            try:
                control = int(operands[2], 0)
                start, width = control & 0x1f, (control >> 16) & 0x7f
                state[dest[0]] = tuple(source[start + i] if i < width and start + i < 32 else 0 for i in range(32))
            except ValueError:
                state[dest[0]] = _UNKNOWN
        else:
            referenced = [reg for token in _REG_TOKEN.findall(line) for reg in _registers(token)]
            if any(any(isinstance(bit, tuple) for bit in state.get(reg, _UNKNOWN)) for reg in referenced):
                return {'matched': False, 'reason': f'unsupported operation touches a tracked value: {opcode}'}
            if not (opcode.startswith(('s_cmp', 'v_cmp', 's_cbranch', 's_branch', 's_wait', 's_delay',
                                       's_clause', 's_nop', 's_set_inst', 'buffer_store')) or opcode == 's_endpgm'):
                for reg in dest:
                    state[reg] = _UNKNOWN
    if cycles != 4 or realtime != (4 if extended else 2):
        return {'matched': False, 'reason': 'wrong clock-read count'}
    c0, c1, e0, e1 = (_tag(name, 20) for name in ('c0', 'c1', 'e0', 'e1'))
    if extended:
        expected = [c0, c1, _tag('r0lo'), _tag('r0hi'), _tag('r1lo'), _tag('r1hi'),
                    _constant(subgroup), _constant(0), e0, e1, _tag('er0lo'), _tag('er0hi'),
                    _tag('er1lo'), _tag('er1hi'), _constant(subgroup), _constant(0xA5C30001)]
    else:
        expected0 = tuple(c0[i] if i < 20 else e0[i - 20] for i in range(32))
        expected1 = tuple(c1[i] if i < 20 else e0[i - 8] if i < 28 else e1[i - 28] for i in range(32))
        marker = _constant(0xA5C30000)
        expected7 = tuple(e1[i + 4] if i < 16 else marker[i] for i in range(32))
        expected = [expected0, expected1, _tag('r0lo'), _tag('r0hi'), _tag('r1lo'), _tag('r1hi'),
                    _constant(subgroup), expected7]
    matches = []
    for address, offset, first in stores:
        if offset != 0:
            continue
        needed = 4 if extended else 2
        same = [(off, words) for addr, off, words in stores if addr == address]
        if len(same) == needed and [off for off, _words in same] == list(range(0, 16 * needed, 16)):
            words = [word for _off, group in same for word in group]
            if words == expected and same[0][1] == first:
                matches.append(address)
    if len(matches) != 1:
        return {'matched': False, 'reason': 'raw-clock bits do not match exactly one adjacent stamp-store pair'}
    return {'matched': True, 'store_address': matches[0], 'cycle_reads': cycles, 'realtime_reads': realtime,
            'scope': 'bit-flow diagnostic only; control flow, address stability, async completion and uploaded code not proven'}
