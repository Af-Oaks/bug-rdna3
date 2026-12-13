"""MB-065 local reported-ISA gate for exact FMA source classes and chain shape."""
from __future__ import annotations

import re
from collections import Counter

from core.errors import TccError

from . import cfg

_OP = re.compile(r'^([a-z][a-z0-9_]*)\b')
_REG = re.compile(r'^[sv]\d+$')
_REG_RANGE = re.compile(r'^([sv])\[(\d+):(\d+)\]$')
_REPEAT = re.compile(r'^\(then repeated (\d+) times\)$')
_FMA = re.compile(r'^v_fma_f32(?:_e(?:32|64))?$')


class OperandISAError(TccError):
    """Reported assembly cannot establish the frozen MB-065 work shape."""


def _dest_registers(operand: str) -> set[str]:
    if _REG.fullmatch(operand):
        return {operand}
    match = _REG_RANGE.fullmatch(operand)
    if match:
        start, end = int(match[2]), int(match[3])
        if end < start or end - start > 255:
            raise OperandISAError('invalid destination register range')
        return {f'{match[1]}{i}' for i in range(start, end + 1)}
    return set()


def _expand(assembly: str) -> str:
    lines, previous = [], None
    for raw in assembly.splitlines():
        stripped = raw.strip()
        if stripped.startswith('(then repeated'):
            match = _REPEAT.fullmatch(stripped)
            if not match or previous is None or int(match[1]) > 4096:
                raise OperandISAError('invalid or excessive assembly repetition')
            lines.extend([previous] * int(match[1]))
            continue
        plain = raw.partition(';')[0].split('//', 1)[0].strip()
        previous = raw if plain and _OP.match(plain) else None
        lines.append(raw)
    return '\n'.join(lines)


def audit(assembly: str, pattern: int, chains: int) -> dict:
    """Check one mandatory work block, count and independent FMA dataflow.

    A match covers reported static assembly only, not runtime, descriptor values,
    uploaded bytes or clock-twin qualification. Unsupported forms fail closed.
    """
    if type(pattern) is not int or pattern not in (0, 1, 2) or type(chains) is not int or chains not in (1, 2, 4, 8, 16):
        raise OperandISAError('invalid pattern or chain count')
    try:
        blocks = cfg.basic_blocks(_expand(assembly))
        for block in blocks:
            for line in block['lines']:
                op = _OP.match(line).group(1)
                if op.startswith(('s_setpc', 's_swappc', 's_call', 's_rfe', 's_trap')):
                    return {'passed': False, 'reason': 'unsupported control transfer'}
                if op.startswith(('s_cbranch', 's_branch')) and not cfg._BRANCH.match(line):
                    return {'passed': False, 'reason': 'unsupported branch target'}
        loops = cfg.natural_loops(blocks)
        if len(loops) != 1:
            return {'passed': False, 'reason': f'expected one natural loop, found {len(loops)}'}
        loop = loops[0]
        by_name = {block['name']: block for block in blocks}
        fma_blocks = [name for name in loop['body'] if any('fma' in op for op in by_name[name]['ops'])]
        outside = [op for block in blocks if block['name'] not in loop['body'] for op in block['ops'] if 'fma' in op]
        if len(fma_blocks) != 1 or outside:
            return {'passed': False, 'reason': 'FMA work must occur in one loop block and nowhere else'}
        work = fma_blocks[0]
        dom = cfg.dominators(blocks)
        if any(work not in dom[latch] for latch in loop['latches']):
            return {'passed': False, 'reason': 'FMA block does not dominate every loop latch'}
        records = []
        for line in by_name[work]['lines']:
            opcode = _OP.match(line).group(1)
            if 'fma' not in opcode:
                continue
            if not _FMA.fullmatch(opcode) or '::' in line:
                return {'passed': False, 'reason': f'unsupported or paired FMA opcode {opcode}'}
            args = [part.strip() for part in line[len(opcode):].split(',')]
            if len(args) != 4 or any(not _REG.fullmatch(arg) for arg in args) or not args[0].startswith('v'):
                return {'passed': False, 'reason': 'FMA has unsupported destination or operand form'}
            dest, a, b, add = args
            if (a == dest) == (b == dest) or add == dest:
                return {'passed': False, 'reason': 'FMA is not a single multiplicand-accumulated chain'}
            multiplier = b if a == dest else a
            external = (multiplier, add)
            if sum(reg.startswith('s') for reg in external) != 2 - pattern or multiplier == add:
                return {'passed': False, 'reason': 'FMA source-register classes do not match the selected pattern'}
            records.append((dest, external))
        counts = Counter(dest for dest, _external in records)
        externals = {external for _dest, external in records}
        if len(records) != 16 * chains or len(counts) != chains or set(counts.values()) != {16} or len(externals) != 1:
            return {'passed': False, 'reason': 'FMA count, chain depth, or shared operand identity differs'}
        external = next(iter(externals))
        if set(external) & set(counts):
            return {'passed': False, 'reason': 'an external operand aliases a chain destination'}
        for name in loop['body']:
            for line in by_name[name]['lines']:
                op = _OP.match(line).group(1)
                if '::' in line:
                    return {'passed': False, 'reason': 'paired instruction in the work loop'}
                if _FMA.fullmatch(op) or op.startswith(('s_cmp', 's_cbranch', 's_branch', 's_wait',
                                                        's_delay', 's_clause', 's_nop')):
                    continue
                dest = line[len(op):].strip().split(',', 1)[0].strip()
                if _dest_registers(dest) & set(external):
                    return {'passed': False, 'reason': 'an external FMA operand is rewritten inside the loop'}
        return {'passed': True, 'pattern': pattern, 'scalar_operands': 2 - pattern, 'chains': chains,
                'fma_count': len(records), 'fmas_per_chain': 16, 'work_block': work,
                'operand_registers': list(external), 'chain_registers': sorted(counts),
                'scope': 'reported static ISA only; no GPU correctness or timing qualification'}
    except (KeyError, ValueError, IndexError) as exc:
        raise OperandISAError(f'unsupported assembly CFG: {exc}') from exc


def audit_fault(assembly: str, pattern: int, chains: int) -> dict:
    """Require exactly one extra, distinct FMA in the normal mandatory work block."""
    expanded = _expand(assembly)
    lines = expanded.splitlines()
    candidates = []
    for index, raw in enumerate(lines):
        line = raw.partition(';')[0].split('//', 1)[0].strip()
        op = _OP.match(line)
        if not op or not _FMA.fullmatch(op.group(1)):
            continue
        args = [part.strip() for part in line[len(op.group(1)):].split(',')]
        if len(args) != 4 or any(not _REG.fullmatch(arg) for arg in args):
            continue
        rest = '\n'.join(lines[:index] + lines[index + 1:])
        result = audit(rest, pattern, chains)
        if not result['passed'] or args[0] not in result['chain_registers']:
            continue
        if args[0] not in args[1:3] or args[3] == args[0]:
            continue
        multiplier = args[2] if args[1] == args[0] else args[1]
        if [multiplier, args[3]] == result['operand_registers']:
            continue
        blocks = cfg.basic_blocks(expanded)
        work = next((b for b in blocks if b['name'] == result['work_block']), None)
        if work is None or sum(item == line for item in work['lines']) != 1:
            continue
        candidates.append({'extra_instruction': line, 'base_audit': result})
    if len(candidates) != 1:
        return {'passed': False, 'reason': f'expected one distinguishable extra work FMA, found {len(candidates)}'}
    return {'passed': True, **candidates[0],
            'scope': 'reported static ISA only; fault must still be rejected by both output oracles'}
