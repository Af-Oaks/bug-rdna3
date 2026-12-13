#!/usr/bin/env python3
"""Rank static opcodes in explicitly selected repeat-aware ACO disassembly dumps."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import runpy
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from analysis import costmodel, isa_structure  # noqa: E402

OUT = ROOT / 'docs/findings/instruction-coverage'
from analysis.instruction_inventory import measured_map  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, default=OUT / 'inputs.json', help='editable mapping of title names to selected dump paths')
    parser.add_argument('--game', action='append', default=[], metavar='NAME=PATH', help='add or replace one explicitly selected disassembly dump')
    args = parser.parse_args()
    inputs = json.loads(args.inputs.read_text())
    if not isinstance(inputs, dict) or not inputs or not all(isinstance(k, str) and re.fullmatch(r'[a-zA-Z0-9_-]+', k) and isinstance(v, str) and v for k, v in inputs.items()):
        parser.error('inputs must map valid title names to nonempty dump paths')
    for item in args.game:
        name, sep, path = item.partition('=')
        if not sep or not name or not path or not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
            parser.error('--game requires NAME=PATH with an alphanumeric name')
        inputs[name] = path
    ops = costmodel.load_ops()
    measured = measured_map()
    counts = Counter()
    per_game = {}
    metadata = {}
    for game, rel in sorted(inputs.items()):
        path = ROOT / rel
        raw = path.read_bytes()
        shaders = isa_structure.split_shaders(raw.decode('utf-8', errors='replace'))
        if not shaders:
            raise ValueError(f'no shaders parsed in {path}')
        game_counts = Counter()
        for _, body in shaders:
            for _, instructions in costmodel.parse(body, ops):
                for ins in instructions:
                    for part in (ins, *ins.pair):
                        game_counts[part.mnemonic] += 1
        if not game_counts:
            raise ValueError(f'no instructions parsed in {path}')
        per_game[game] = game_counts
        counts.update(game_counts)
        metadata[game] = {'path': str(rel), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw), 'shader_bodies': len(shaders), 'static_operations': sum(game_counts.values())}
    total = sum(counts.values())
    rows = []
    for mnemonic, count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
        normalized = re.sub(r'_e(?:32|64)$', '', mnemonic)
        op = costmodel.classify(ops, mnemonic)
        if normalized in measured:
            status = 'measured_opcode_conditions_may_differ'
        elif op.get('catch_all'):
            status = 'model_catch_all'
        elif op.get('latency') is None:
            status = 'control_or_no_result_model'
        else:
            status = 'model_rule_or_proxy'
        rows.append({'opcode': mnemonic, 'static_operations': count, 'share_pct': round(count * 100 / total, 6), 'evidence': status, 'measured_ladder': measured.get(normalized, ''), 'model_source': op.get('source') or '', 'model_rule': op['match'], **{game: per_game[game][mnemonic] for game in sorted(inputs)}})
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'opcode-frequency.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    categories = Counter()
    distinct = Counter()
    for row in rows:
        categories[row['evidence']] += row['static_operations']
        distinct[row['evidence']] += 1
    registry_path = ROOT / 'lib/mesa/src/amd/compiler/aco_opcodes.py'
    registry = runpy.run_path(str(registry_path))['instructions']
    registry_names = sorted(name for name, instruction in registry.items() if instruction.op.gfx11 != -1)
    with (OUT / 'mesa-gfx11-registry.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['mesa_gfx11_opcode', 'measured_ladder', 'sample_static_operations'])
        for name in registry_names:
            writer.writerow([name, measured.get(name, ''), sum(n for mn, n in counts.items() if re.sub(r'_e(?:32|64)$', '', mn) == name)])
    registry_matched = sum(name in measured for name in registry_names)
    info = {'inputs': metadata, 'total_static_operations': total, 'distinct_mnemonics': len(rows), 'operations_by_evidence': dict(categories), 'mnemonics_by_evidence': dict(distinct), 'mesa_gfx11_registry_opcodes': len(registry_names), 'mesa_gfx11_registry_measured_name_matches': registry_matched, 'mesa_registry_sha256': hashlib.sha256(registry_path.read_bytes()).hexdigest(), 'costmodel_sha256': hashlib.sha256(costmodel.OPS_PATH.read_bytes()).hexdigest(), 'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (OUT / 'manifest.json').write_text(json.dumps(info, indent=2) + '\n')
    print(json.dumps(info, indent=2))

if __name__ == '__main__':
    main()
