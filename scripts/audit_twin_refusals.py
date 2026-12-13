#!/usr/bin/env python3
"""Re-audit retained Phase 1 twin refusals and controls without running a GPU."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from core import provenance  # noqa: E402
from microbench.mechanisms import cfg_audit, clock_twin, explore  # noqa: E402

CASES = [('MB-050', 'b07', 'low', 2), ('MB-051', 'b07', 'low', 2),
         ('MB-014', 'b09', 'low', 0), ('MB-047a', 'b09', 'low', 0),
         ('MB-064-sgpr1', 'b05', 'lat', 16), ('MB-036', 'b05', 'low', 0),
         ('MB-047b', 'b08', 'low', 0)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing audit')
    runs = ROOT / 'data/microbench/mechanisms/runs'
    rows = []
    for ladder, batch, case, value in CASES:
        stem = f'qp1rem_{batch}_{ladder}.{case}_twin_static_v{value}_stock-w64'
        files = [runs / (stem + suffix) / 'result.json.ir2.txt' for suffix in ('', '#clk1')]
        definition = explore.definition()['ladders'][ladder]
        gate = explore.work_loop_gate_for_value(ladder, definition, value) if 'work_loop_gate' in definition else None
        result = clock_twin.bracket_audit_generic(*(p.read_text(encoding='utf-8') for p in files), gate)
        rows.append({'ladder': ladder, 'case': case, 'value': value, 'slot': 'stock@64',
                     'inputs': [{'path': str(p), 'sha256': provenance.sha256_file(p)} for p in files],
                     'audit': result})
    previous = ROOT / 'data/analysis/suite-backend-audit/mb047-cfg-20261109.json'
    prior = json.loads(previous.read_text(encoding='utf-8'))
    cfg_rows = []
    for label, group in prior['sweeps'].items():
        mode = 'branch' if 'branch' in label else 'select'
        for row in group['rows']:
            listing = Path(row['listing'])
            raw = listing.read_bytes()
            if hashlib.sha256(raw).hexdigest() != row['assembly_sha256']:
                raise ValueError(f'{listing}: retained listing hash changed')
            result = cfg_audit.mb047_audit(raw.decode('utf-8'), mode)
            cfg_rows.append({'label': label, 'listing': str(listing), 'sha256': row['assembly_sha256'], **result})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'kind': 'twin_refusal_reaudit',
                                    'script_sha256': provenance.sha256_file(Path(__file__)),
                                    'audit_code_sha256': provenance.sha256_file(Path(clock_twin.__file__)),
                                    'gate_code_sha256': provenance.sha256_file(Path(explore.__file__)),
                                    'cfg_code_sha256': provenance.sha256_file(Path(cfg_audit.__file__)),
                                    'prior_mb047_audit_sha256': provenance.sha256_file(previous),
                                    'ladders_sha256': provenance.sha256_file(Path(explore.__file__).with_name('ladders.json')),
                                    'rows': rows, 'mb047_cfg_recheck': cfg_rows}, indent=2) + '\n', encoding='utf-8')
    for row in rows:
        print(row['ladder'], row['audit']['passed'], row['audit'].get('reason'))
    print(f'wrote {args.out}')


if __name__ == '__main__':
    main()
