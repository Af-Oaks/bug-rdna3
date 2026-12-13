"""Instruction multisets from captured replay pipeline assembly and command events.

Counts are static instructions in pipeline executables. Command weighting is a
proxy based on bound action counts, not dynamic shader instruction execution.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

from analysis import drawtime
from analysis.instruction_inventory import LABEL, OP, REPEAT, InventoryError, measured_map

HEADER = re.compile(r'^### pipeline (\d+) executable (\d+) stages (\d+) subgroup (\d+)$')


def assembly_counts(path: Path, pipeline: int, executable: int) -> tuple[Counter, dict]:
    raw = path.read_bytes()
    lines = raw.decode('utf-8', errors='strict').splitlines()
    match = HEADER.fullmatch(lines[0]) if lines else None
    if not match or int(match[1]) != pipeline or int(match[2]) != executable:
        raise InventoryError(f'{path}: missing or mismatched pipeline/executable header')
    counts: Counter[str] = Counter()
    prev: list[str] | None = None
    for number, line in enumerate(lines[1:], 2):
        code = line.split(';', 1)[0].split('//', 1)[0].strip()
        if not code or LABEL.fullmatch(code):
            if LABEL.fullmatch(code):
                prev = None
            continue
        if code.startswith('(then repeated'):
            m = REPEAT.fullmatch(code)
            if not m or prev is None or int(m[1]) > 4096:
                raise InventoryError(f'{path}:{number}: invalid repeat marker')
            for mnemonic in prev:
                counts[mnemonic] += int(m[1])
            continue
        prev = []
        for part in code.split('::'):
            if part.strip() == '(invalid instruction)':
                name = 'invalid_instruction'
            else:
                m = OP.match(part)
                if not m:
                    raise InventoryError(f'{path}:{number}: malformed ISA')
                name = m[1]
            counts[name] += 1
            prev.append(name)
    if not counts:
        raise InventoryError(f'{path}: no instructions')
    return counts, {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
                    'stage_mask': int(match[3]), 'subgroup': int(match[4]),
                    'static_operations': sum(counts.values())}


def collect(directory: Path, game: str, replay: str, measured: dict) -> tuple[pd.DataFrame, dict, list[dict]]:
    from analysis.costmodel import load_ops
    from analysis.instruction_inventory import evidence

    data = drawtime.load(directory)
    actions = Counter(e['pipeline'] for e in data['events'] if e['kind'] != 'execute_commands')
    if not actions:
        raise InventoryError(f'{directory}: no replay actions')
    absent = sorted(set(actions) - set(data['pipelines']))
    if absent:
        raise InventoryError(f'{directory}: {len(absent)} action pipeline IDs missing')
    counts: Counter[str] = Counter()
    weighted: Counter[str] = Counter()
    missing, manifests = [], []
    for pipeline, n_actions in sorted(actions.items()):
        info = data['pipelines'][pipeline]
        executables = info.get('executables', [])
        if not executables:
            missing.append({'pipeline': pipeline, 'reason': 'no executable metadata', 'actions': n_actions})
            continue
        for i, executable in enumerate(executables):
            path = directory / 'isa' / f'{pipeline}_{i}.txt'
            if not path.is_file():
                missing.append({'pipeline': pipeline, 'executable': i, 'actions': n_actions, 'reason': 'missing ISA'})
                continue
            freq, meta = assembly_counts(path, pipeline, i)
            if meta['subgroup'] != executable['subgroup'] or meta['stage_mask'] != executable['stages']:
                raise InventoryError(f'{path}: header does not match recorded executable metadata')
            counts.update(freq)
            weighted.update({name: n * n_actions for name, n in freq.items()})
            manifests.append({'pipeline': pipeline, 'driver_hash': info.get('driver_hash'), 'executable': i,
                              'name': executable.get('name'), 'actions': n_actions, **meta})
    if not counts:
        raise InventoryError('no action-linked executable ISA')
    ops = load_ops()
    total, weighted_total = sum(counts.values()), sum(weighted.values())
    records = []
    for mnemonic, count in counts.items():
        tier, source, note = evidence(mnemonic, measured, ops)
        records.append({'game': game, 'replay': replay, 'mnemonic': mnemonic,
                        'static_count': count, 'static_percent': 100 * count / total,
                        'command_weighted_count': weighted[mnemonic],
                        'command_weighted_percent': 100 * weighted[mnemonic] / weighted_total,
                        'latency_evidence': tier, 'latency_source': source, 'latency_note': note})
    frame = pd.DataFrame.from_records(records).sort_values(['static_count', 'mnemonic'], ascending=[False, True])
    recorded = {m['pipeline'] for m in manifests}
    summary = {'game': game, 'replay': replay, 'directory': str(directory),
               'definition': 'static operations in action-linked pipeline executables; command weighting is not dynamic execution',
               'device': data['meta'].get('device'), 'driver_version': data['meta'].get('driver_version'),
               'frames': data['meta'].get('frames'), 'radv_debug': data['meta'].get('radv_debug'),
               'actions': sum(actions.values()), 'active_pipelines': len(actions),
               'pipelines_with_some_isa': len(recorded), 'executable_isa_files': len(manifests),
               'missing_executables': missing, 'static_operations': total, 'command_weighted_operations': weighted_total,
               'input_sha256': {name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
                                for name in ('meta.json', 'pipelines.jsonl', 'events.bin')}}
    return frame, summary, manifests


def write_snapshot(frame: pd.DataFrame, summary: dict, manifests: list[dict], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    frame.to_csv(out / 'replay-instructions.csv', index=False, float_format='%.8f')
    frame.sort_values(['command_weighted_count', 'mnemonic'], ascending=[False, True]).head(10).to_csv(
        out / 'top10-command-weighted.csv', index=False, float_format='%.8f')
    (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (out / 'executables.json').write_text(json.dumps(manifests, indent=2) + '\n')


def publish(directory: Path, game: str, replay: str, root: Path) -> Path:
    """Automatically feed a replay-only snapshot after a recorded --isa replay.

    The content key includes executable ISA and event hashes. Reporting the same
    capture twice reuses its snapshot instead of multiplying its instruction counts.
    """
    frame, summary, manifests = collect(directory, game, replay, measured_map())
    identity = {'summary': summary, 'executables': manifests,
                'reader_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'classification': frame[['mnemonic', 'latency_evidence', 'latency_source', 'latency_note']].to_dict('records')}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    out = root / key
    if out.exists():
        metadata = json.loads((out / 'files.json').read_text())
        for name, expected in metadata.items():
            if hashlib.sha256((out / name).read_bytes()).hexdigest() != expected:
                raise InventoryError(f'{out / name}: published replay inventory changed')
        return out
    root.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.replay-inventory-', dir=root))
    try:
        pending = temporary / 'snapshot'
        write_snapshot(frame, summary, manifests, pending)
        files = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in pending.iterdir()}
        (pending / 'files.json').write_text(json.dumps(files, indent=2) + '\n')
        pending.rename(out)
    finally:
        shutil.rmtree(temporary)
    return out
