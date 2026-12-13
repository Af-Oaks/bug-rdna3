"""Repeat-aware static mnemonic multisets, with one row per game and mnemonic.

A corpus is SPIR-V, not final ISA. Inputs here are recorded, single-threaded ACO
assembly replays; the input scope and identity must accompany every inventory.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from analysis import costmodel
from core.errors import TccError

REPEAT = re.compile(r'^\(then repeated (\d+) times\)$')
OP = re.compile(r'^\s*([a-z][a-z0-9_]*)\b')
LABEL = re.compile(r'^\s*BB\w+:\s*$')
ENCODING = re.compile(r'_e(?:32|64)$')


class InventoryError(TccError):
    """The input cannot support a trustworthy instruction inventory."""


# Conservative mapping: exact tested mnemonic only, including helper-derived rows.
# A match does not establish the same operand, cache, wave or twin qualification.
BASE = {
    'v_add_f32': 'MB-060-fadd', 'v_mul_f32': 'MB-060-fmul', 'v_fma_f32': 'MB-060-ffma',
    'v_add_f16': 'MB-060-hadd', 'v_add3_u32': 'MB-060-iadd', 'v_xor3_b32': 'MB-060-ixor',
    'v_lshlrev_b32': 'MB-060-ishl', 'v_mul_lo_u32': 'MB-060-imul',
    'v_sqrt_f32': 'MB-060-sqrt', 'v_rsq_f32': 'MB-060-rsq',
    's_add_u32': 'MB-060-sadd', 'v_subrev_f32': 'MB-061-fsub',
    'v_subrev_nc_u32': 'MB-061-isub',
}


def measured_map():
    from core.paths import repo_root

    root = repo_root()
    result = dict(BASE)
    table = json.loads((root / 'data/microbench/mechanisms/quiet/audits/latency_table_ext_20261103.json').read_text())
    for row, record in table['rows'].items():
        target = record['target']
        # Only descriptions of a single instruction, excluding operand-specific DPP,
        # composite pairs and alternatives; no broad class rules.
        if any(s in target for s in ('->', ' / ', ' + ', ' then ', 'DPP', '64-bit', 'alternates', 'emitted as')):
            continue
        m = re.match(r'^([vs]_[a-z0-9_]+|ds_[a-z0-9_]+|buffer_[a-z0-9_]+)\b', target)
        if m:
            result.setdefault(m.group(1), row)
    return result


def count_dump(path: Path) -> tuple[Counter, dict]:
    """Stream a single-thread replay, expand repeat counts and retain unknown opcodes."""
    counts: Counter[str] = Counter()
    sha = hashlib.sha256()
    in_body = False
    previous: list[str] | None = None
    shaders = 0
    with path.open('rb') as stream:
        for number, raw in enumerate(stream, 1):
            sha.update(raw)
            line = raw.decode('utf-8', errors='strict').strip()
            if not in_body:
                if line == 'disasm:':
                    in_body = True
                    shaders += 1
                    previous = None
                continue
            if not line:
                in_body = False
                previous = None
                continue
            if LABEL.fullmatch(line.split(';', 1)[0].strip()):
                previous = None
                continue
            if line.startswith('(then repeated'):
                m = REPEAT.fullmatch(line)
                if not m or previous is None or int(m.group(1)) > 4096:
                    raise InventoryError(f'{path}:{number}: invalid repeat marker')
                for mnemonic in previous:
                    counts[mnemonic] += int(m.group(1))
                continue
            code = line.split(';', 1)[0].split('//', 1)[0].strip()
            if not code:
                continue
            previous = []
            for part in code.split('::'):
                if part.strip() == '(invalid instruction)':
                    previous.append('invalid_instruction')
                    counts['invalid_instruction'] += 1
                    continue
                m = OP.match(part)
                if not m:
                    raise InventoryError(f'{path}:{number}: malformed instruction: {line[:120]}')
                previous.append(m.group(1))
                counts[m.group(1)] += 1
    if in_body:
        raise InventoryError(f'{path}: truncated shader body')
    if not shaders or not counts:
        raise InventoryError(f'{path}: no usable shader bodies')
    return counts, {'sha256': sha.hexdigest(), 'shader_bodies': shaders, 'static_operations': sum(counts.values())}


def evidence(mnemonic: str, measured: dict, ops: dict) -> tuple[str, str, str]:
    """Name-level evidence, never a proof that the particular context qualified."""
    if mnemonic == 'invalid_instruction':
        return 'invalid_disassembly', '', 'disassembler could not decode this instruction'
    op = costmodel.classify(ops, mnemonic)
    base = ENCODING.sub('', mnemonic)
    if base in measured:
        return 'measured_mnemonic_conditions_apply', measured[base], op.get('note', '')
    if op.get('catch_all'):
        return 'unknown_catch_all', '', op.get('note', '')
    if op.get('latency') is None:
        return 'control_or_no_result', '', op.get('note', '')
    return 'family_model_or_proxy', op.get('source') or '', op.get('note', '')


def inventory(games: dict[str, Counter], measured: dict) -> pd.DataFrame:
    rows = [{'game': game, 'mnemonic': mn, 'count': count}
            for game, freq in games.items() for mn, count in freq.items() if count > 0]
    if not rows:
        raise InventoryError('no instruction counts')
    frame = pd.DataFrame.from_records(rows)
    if frame.duplicated(['game', 'mnemonic']).any():
        raise InventoryError('duplicate game/mnemonic')
    totals = frame.groupby('game', sort=False)['count'].transform('sum')
    frame['game_total'] = totals
    frame['game_percent'] = frame['count'].div(totals).mul(100)
    aggregate = frame.groupby('mnemonic', sort=False)['count'].sum()
    frame['aggregate_count'] = frame['mnemonic'].map(aggregate)
    frame['aggregate_percent'] = frame['aggregate_count'].div(frame['count'].sum()).mul(100)
    ops = costmodel.load_ops()
    mapping = {mn: evidence(mn, measured, ops) for mn in frame['mnemonic'].unique()}
    frame[['latency_evidence', 'latency_source', 'latency_note']] = pd.DataFrame(
        [mapping[mn] for mn in frame['mnemonic']], index=frame.index)
    return frame.sort_values(['game', 'count', 'mnemonic'], ascending=[True, False, True], kind='stable').reset_index(drop=True)


def write_inventory(frame: pd.DataFrame, out: Path, provenance: dict) -> None:
    """Write a fresh snapshot, refusing to overwrite a previous inventory."""
    out.mkdir(parents=True, exist_ok=False)
    frame.to_csv(out / 'per-game.csv', index=False, float_format='%.8f')
    aggregate = frame.groupby('mnemonic', as_index=False, sort=False)['count'].sum()
    labels = frame[['mnemonic', 'latency_evidence', 'latency_source', 'latency_note']].drop_duplicates()
    aggregate = aggregate.merge(labels, on='mnemonic', validate='one_to_one')
    aggregate = aggregate.sort_values(['count', 'mnemonic'], ascending=[False, True], kind='stable')
    aggregate['percent'] = aggregate['count'].div(aggregate['count'].sum()).mul(100)
    aggregate.to_csv(out / 'aggregate.csv', index=False, float_format='%.8f')
    aggregate.head(10).to_csv(out / 'top10.csv', index=False, float_format='%.8f')
    frame.groupby('game', sort=False).head(5).to_csv(out / 'top5-by-game.csv', index=False, float_format='%.8f')
    (out / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf-8')


def request_corpus_inventory(game: str, corpus_index: Path, root: Path) -> Path:
    """Record a corpus build needing a recorded ISA replay, without claiming completion."""
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', game):
        raise InventoryError(f'invalid game slug: {game!r}')
    index = json.loads(corpus_index.read_text(encoding='utf-8'))
    digest = index.get('sha256', '')
    if index.get('slug') != game or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise InventoryError(f'{corpus_index}: invalid corpus identity')
    directory = root / game
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{digest}.json'
    request = {'game': game, 'corpus_sha256': digest, 'corpus_index': str(corpus_index),
               'status': 'waiting_for_recorded_isa', 'reason': 'a merged corpus does not contain final machine ISA'}
    if path.exists():
        if json.loads(path.read_text(encoding='utf-8')) != request:
            raise InventoryError(f'conflicting inventory request: {path}')
    else:
        with path.open('x', encoding='utf-8') as stream:
            json.dump(request, stream, indent=2)
            stream.write('\n')
    return path
