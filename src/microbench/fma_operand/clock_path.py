"""MB-065 independent conservative CFG, wait and relative store-address checks for CLOCK=8 ISA.

This accepts only a small explicit instruction subset. It does not establish the
descriptor's runtime binding, physical GPU execution or uploaded machine code.
"""
from __future__ import annotations

import re
from itertools import pairwise

from . import cfg, clock_packing, isa

_ALLOWED = frozenset({
    's_branch', 's_cbranch_scc0', 's_cbranch_execz', 's_getreg_b32', 's_sendmsg_rtn_b64',
    's_mov_b32', 's_add_u32', 's_delay_alu', 'v_fma_f32', 's_cmp_ge_u32', 's_and_b64',
    's_and_saveexec_b64', 's_set_inst_prefetch_distance', 'v_cmp_le_f32_e32', 'v_cmp_le_f32_e64',
    'buffer_store_b128', 's_ctz_i32_b64', 's_load_b128', 's_lshl_b64', 's_waitcnt',
    's_and_b32', 's_bfe_u32', 's_clause', 's_lshl_b32', 's_mul_i32', 's_or_b32',
    'v_mov_b32_e32', 's_endpgm',
    's_and_saveexec_b32', 's_ctz_i32_b32', 's_lshr_b32', 's_nor_b32',
    'v_add_f32_e32', 'v_cmp_eq_i32_e32', 'v_cmp_eq_i32_e64', 'v_sub_f32_e32', 'v_and_or_b32',
    's_or_b64', 's_nor_b64', 's_nop', 's_waitcnt_depctr',
    's_cmp_eq_u32', 's_cmp_lg_u32', 's_cbranch_scc1',
    's_cmp_eq_i32', 's_cmp_lg_i32',
})
_NO_REGISTER_WRITE = frozenset({
    's_branch', 's_cbranch_scc0', 's_cbranch_execz', 's_cmp_ge_u32', 's_delay_alu',
    's_set_inst_prefetch_distance', 'buffer_store_b128', 's_waitcnt', 's_clause', 's_endpgm',
    's_nop', 's_waitcnt_depctr',
    's_cmp_eq_u32', 's_cmp_lg_u32', 's_cbranch_scc1',
    's_cmp_eq_i32', 's_cmp_lg_i32',
})
_WAIT = re.compile(r'\blgkmcnt\(0\)')


def _written(line: str) -> set[str]:
    op = isa._OP.match(line)
    if not op or op.group(1) in _NO_REGISTER_WRITE:
        return set()
    operand = line[op.end():].strip().split(',', 1)[0].strip()
    return set(clock_packing._registers(operand))


def audit(assembly: str, subgroup: int, *, extended: bool = False) -> dict:
    """Check clock dominance, unchanged incoming registers and waited REALTIME reads."""
    flow = clock_packing.audit(assembly, subgroup, extended=extended)
    if not flow['matched']:
        return {'matched': False, 'reason': 'packed bit-flow check failed', 'packed_bitflow': flow}
    try:
        lines = [line.partition(';')[0].split('//', 1)[0].strip()
                 for line in isa._expand(assembly).splitlines()]
        cycles = [i for i, line in enumerate(lines)
                  if line.startswith('s_getreg_b32') and clock_packing._CLOCK in line]
        if len(cycles) != 4:
            return {'matched': False, 'reason': 'unexpected cycle-read count'}
        waits = [line for line in lines[cycles[0] + 1:cycles[1]] if line.startswith('s_waitcnt')]
        if waits:
            return {'matched': False, 'reason': 'wait inside measured cycle bracket',
                    'measured_bracket_waits': waits}
        blocks = cfg.basic_blocks(isa._expand(assembly))
        by_name = {b['name']: b for b in blocks}
        dom = cfg.dominators(blocks)
        reads, stores = [], []
        for block in blocks:
            if block['name'] not in dom:
                continue
            for i, line in enumerate(block['lines']):
                op = isa._OP.match(line).group(1)
                if ((op.startswith(('s_cbranch', 's_branch')) and
                     (op not in _ALLOWED or not cfg._BRANCH.match(line)))
                        or op.startswith(('s_setpc', 's_swappc', 's_call', 's_rfe', 's_trap'))):
                    return {'matched': False, 'reason': f'unsupported control transfer: {op}'}
                if op == 's_getreg_b32' and clock_packing._CLOCK in line:
                    regs = clock_packing._registers(line.split(None, 1)[1].split(',', 1)[0].strip())
                    reads.append((block['name'], i, regs, False))
                elif op == 's_sendmsg_rtn_b64' and clock_packing._REALTIME in line:
                    regs = clock_packing._registers(line.split(None, 1)[1].split(',', 1)[0].strip())
                    reads.append((block['name'], i, regs, True))
                store = clock_packing._STORE.match(line)
                if store:
                    offset = re.search(r'\boffset:(\d+)\b', store[2])
                    address = re.sub(r'\s+offset:\d+\b', '', store[2])
                    if address == flow['store_address']:
                        stores.append((block['name'], i, int(offset[1]) if offset else 0))
        read_count, store_count = (8, 4) if extended else (6, 2)
        if len(reads) != read_count or len(stores) != store_count:
            return {'matched': False, 'reason': 'unexpected reachable clock or stamp-store count'}
        expected_order = ([True, False, False, True, True, False, False, True] if extended
                          else [True, False, False, True, False, False])
        if [real for _name, _index, _regs, real in reads] != expected_order:
            return {'matched': False, 'reason': 'unexpected clock-read order'}
        for previous, current in pairwise(reads):
            pname, pi = previous[:2]
            cname, ci = current[:2]
            if pname not in dom[cname] or (pname == cname and pi >= ci):
                return {'matched': False, 'reason': 'clock reads do not dominate in recorded order'}
        target, first, _offset = stores[0]
        if (any(name != target or index != first + i or offset != i * 16
                for i, (name, index, offset) in enumerate(stores))):
            return {'matched': False, 'reason': 'stamp stores are not adjacent in one block at expected offsets'}
        all_regs = [reg for _, _, regs, _ in reads for reg in regs]
        expected_regs = 12 if extended else 8
        if len(all_regs) != expected_regs or len(set(all_regs)) != expected_regs:
            return {'matched': False, 'reason': 'clock read destinations overlap or are malformed'}
        for name, index, _regs, _real in reads:
            if name not in dom[target] or name == target:
                return {'matched': False, 'reason': f'clock read at {name}:{index} does not dominate packing block'}
        # Keep only paths that can reach the stores; an early exit need not wait or store.
        predecessors = {name: set() for name in by_name}
        for block in blocks:
            for successor in block['succ']:
                predecessors[successor].add(block['name'])
        reaching, pending = set(), [target]
        while pending:
            name = pending.pop()
            if name not in reaching:
                reaching.add(name)
                pending.extend(predecessors[name])
        for read_number, (start, index, regs, real) in enumerate(reads):
            boundary = reads[read_number + 1][:2] if read_number in ((0, 4) if extended else (0,)) else None
            todo, seen, reached = [(start, index + 1, False)], set(), False
            while todo:
                name, begin, waited = todo.pop()
                state = (name, begin, waited)
                if state in seen or name not in reaching:
                    continue
                seen.add(state)
                if name == target:
                    reached = True
                    if real and not waited:
                        return {'matched': False, 'reason': 'REALTIME result can reach packing without lgkmcnt(0)'}
                    continue
                block = by_name[name]
                for instruction_index, line in enumerate(block['lines'][begin:], start=begin):
                    if boundary == (name, instruction_index) and not waited:
                        return {'matched': False, 'reason': 'REALTIME start not completed before cycle bracket'}
                    op = isa._OP.match(line).group(1)
                    if op not in _ALLOWED:
                        return {'matched': False, 'reason': f'unsupported instruction on clock-to-store path: {op}'}
                    if _WAIT.search(line) and op == 's_waitcnt':
                        waited = True
                    referenced = {reg for token in clock_packing._REG_TOKEN.findall(line)
                                  for reg in clock_packing._registers(token)}
                    if real and not waited and referenced.intersection(regs):
                        return {'matched': False, 'reason': 'REALTIME result used before lgkmcnt(0)'}
                    if _written(line).intersection(regs):
                        return {'matched': False, 'reason': f'clock destination overwritten before packing at {name}'}
                todo.extend((succ, 0, waited) for succ in block['succ'])
            if not reached:
                return {'matched': False, 'reason': 'clock read has no path to packing block'}
        # Loads to store-address SGPRs must have completed before the first store.
        address = re.fullmatch(r'off,\s*(s\[\d+:\d+\]),\s*(s\d+)', flow['store_address'])
        if not address or len(clock_packing._registers(address[1])) != 4:
            return {'matched': False, 'reason': 'unsupported stamp-store addressing mode'}
        address_regs = {*clock_packing._registers(address[1]), address[2]}
        pending_loads: set[str] = set()
        defined: set[str] = set()
        for line in by_name[target]['lines'][:first]:
            op = isa._OP.match(line).group(1)
            if op not in _ALLOWED:
                return {'matched': False, 'reason': f'unsupported packing-block instruction: {op}'}
            if op == 's_load_b128':
                pending_loads.update(_written(line))
            defined.update(_written(line))
            if op == 's_waitcnt' and _WAIT.search(line):
                pending_loads.clear()
        if not address_regs or not address_regs <= defined:
            return {'matched': False, 'reason': 'store-address live-ins are not established in the packing block'}
        if pending_loads.intersection(address_regs):
            return {'matched': False, 'reason': 'store-address load may not have completed'}
        # Re-run the bit model with only the six read definitions and the one
        # packing block. This prevents a textually preceding but unexecuted
        # branch from supplying an apparent value to the store.
        read_lines = [by_name[name]['lines'][i] for name, i, _regs, _real in reads]
        scoped = clock_packing.audit('\n'.join(read_lines + by_name[target]['lines']), subgroup, extended=extended)
        if not scoped['matched'] or scoped['store_address'] != flow['store_address']:
            return {'matched': False, 'reason': 'packed bits depend on values outside the proven block'}
        return {'matched': True, 'packing_block': target, 'clock_reads': len(reads),
                'store_indices': [index for _name, index, _offset in stores], 'store_address': flow['store_address'],
                'scope': 'reported ISA only; runtime binding, uploaded code and GPU execution not proven'}
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        return {'matched': False, 'reason': f'invalid or unsupported CFG: {exc}'}
