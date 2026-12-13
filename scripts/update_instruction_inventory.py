#!/usr/bin/env python3
"""Build a fresh per-game instruction-multiset snapshot from recorded ISA dumps."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from instruction_coverage import measured_map  # noqa: E402

from analysis.instruction_inventory import count_dump, inventory, write_inventory  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, default=ROOT / 'docs/findings/instruction-coverage/multiset-inputs.json')
    parser.add_argument('--out', type=Path, required=True, help='fresh snapshot directory')
    args = parser.parse_args()
    sources = json.loads(args.inputs.read_text())
    if not isinstance(sources, dict) or not sources:
        parser.error('inputs must contain a nonempty game-to-source mapping')
    games, metadata = {}, {}
    for game, source in sorted(sources.items()):
        if not isinstance(source, dict) or source.get('scope') not in ('sample', 'archive_sample', 'sample_audit_size_limit_failed', 'full_replay'):
            parser.error(f'{game}: invalid or absent scope')
        path = ROOT / source['path']
        games[game], details = count_dump(path)
        metadata[game] = {**source, **details}
    frame = inventory(games, measured_map())
    frame.insert(1, 'scope', frame['game'].map({game: src['scope'] for game, src in sources.items()}))
    write_inventory(frame, args.out, {
        'description': 'Static operations, not dynamic execution or a full corpus without full replay coverage',
        'inputs': metadata,
        'inputs_sha256': hashlib.sha256(args.inputs.read_bytes()).hexdigest(),
        'code_sha256': hashlib.sha256((ROOT / 'src/analysis/instruction_inventory.py').read_bytes()).hexdigest(),
        'classification_sha256': hashlib.sha256((ROOT / 'scripts/instruction_coverage.py').read_bytes()).hexdigest(),
        'latency_targets_sha256': hashlib.sha256((ROOT / 'data/microbench/mechanisms/quiet/audits/latency_table_ext_20261103.json').read_bytes()).hexdigest(),
    })
    print(frame.groupby('game', sort=True)['count'].sum().to_string())
    print(f'wrote {len(frame)} game/mnemonic rows to {args.out}')


if __name__ == '__main__':
    main()
