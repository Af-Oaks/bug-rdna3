"""MB-065 whole-natural-loop comparison, separate from runtime equivalence."""
from __future__ import annotations

import re

from . import cfg, isa

_REG = re.compile(r'\b[sv]\[\d+:\d+\]|\b[sv]\d+\b')


def _description(assembly: str) -> dict:
    blocks = cfg.basic_blocks(isa._expand(assembly))
    loop, = cfg.natural_loops(blocks)
    by_name = {b['name']: b for b in blocks}
    indices = {name: index for index, name in enumerate(loop['body'])}
    exits = {target for name in loop['body'] for target in by_name[name]['succ'] if target not in indices}
    if len(exits) > 1:
        raise ValueError('multiple loop exits need separate proof')
    lines, edges = [], []
    for name in loop['body']:
        block = by_name[name]
        edges.append([indices.get(target, 'exit') for target in block['succ']])
        for line in block['lines']:
            branch = cfg._BRANCH.match(line)
            if branch:
                line = f'{branch[1]} TARGET{indices.get(branch[2], "exit")}'
            lines.append(line)
    return {'header': indices[loop['header']], 'edges': edges, 'lines': lines}


def audit(plain: str, clocked: str, pattern: int, chains: int) -> dict:
    """Require matched work and CFG; scalar renames still need live-in proof.

    This cannot prove incoming values, code upload, output or timing equivalence.
    The caller must retain and compare runtime evidence independently.
    """
    work = [isa.audit(text, pattern, chains) for text in (plain, clocked)]
    if not all(row['passed'] for row in work):
        return {'structural_match': False, 'reason': 'work shape differs', 'work_audits': work}
    try:
        left, right = (_description(text) for text in (plain, clocked))
    except (ValueError, KeyError, IndexError) as exc:
        return {'structural_match': False, 'reason': f'unsupported CFG: {exc}'}
    if left['header'] != right['header'] or left['edges'] != right['edges']:
        return {'structural_match': False, 'reason': 'natural-loop control flow differs'}
    if len(left['lines']) != len(right['lines']):
        return {'structural_match': False, 'reason': 'loop instruction count differs'}
    forward, reverse = {}, {}
    for index, (a, b) in enumerate(zip(left['lines'], right['lines'], strict=True)):
        if _REG.split(a) != _REG.split(b):
            return {'structural_match': False, 'reason': f'opcode or non-register operand differs at {index}'}
        for source, target in zip(_REG.findall(a), _REG.findall(b), strict=True):
            aa, bb = (sorted(isa._dest_registers(reg), key=lambda item: int(item[1:]))
                      for reg in (source, target))
            if len(aa) != len(bb):
                return {'structural_match': False, 'reason': 'register range width differs'}
            for x, y in zip(aa, bb, strict=True):
                if x[0] != y[0] or forward.get(x, y) != y or reverse.get(y, x) != x:
                    return {'structural_match': False, 'reason': 'inconsistent register mapping'}
                forward[x], reverse[y] = y, x
    scalar = {a: b for a, b in forward.items() if a != b and a.startswith('s')}
    vector = {a: b for a, b in forward.items() if a != b and a.startswith('v')}
    return {'structural_match': True, 'instruction_count': len(left['lines']), 'edges': left['edges'],
            'scalar_renames': scalar, 'vector_renames': vector,
            'same_physical_vgprs': not vector, 'livein_values_proven': False,
            'scope': 'reported loop structure only; incoming values and runtime equivalence need separate proof'}


def record(session, label: str, plain_path, clocked_path, pattern: int, chains: int) -> dict:
    """Retain a diagnostic with the exact compared listings and audit identities."""
    from pathlib import Path

    from core import paths, provenance, util

    from .build import FmaOperandError

    if not isinstance(label, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', label):
        raise FmaOperandError('comparison needs a fresh simple label')
    out = paths.data_dir() / 'microbench/fma_operand/comparisons' / f'{label}.json'
    if out.exists():
        raise FmaOperandError(f'refusing to overwrite comparison: {out}')
    files = [Path(path).resolve() for path in (plain_path, clocked_path)]
    try:
        result = audit(*(path.read_text(encoding='utf-8') for path in files), pattern, chains)
    except OSError as exc:
        raise FmaOperandError(f'cannot read compared assembly: {exc}') from exc
    payload = {'kind': 'MB-065 reported whole-loop comparison', 'pattern': pattern, 'chains': chains,
               'listings': [{'path': str(path), 'sha256': provenance.sha256_file(path)} for path in files],
               'audit_sources': {name: provenance.sha256_file(Path(__file__).with_name(name))
                                 for name in ('loop_compare.py', 'isa.py', 'cfg.py')}, 'result': result}
    out.parent.mkdir(parents=True, exist_ok=True)
    util.write_json(out, payload)
    session.record_artifact(out, kind='fma_operand_loop_comparison', producer='microbench.fma_operand.loop_compare')
    return payload
