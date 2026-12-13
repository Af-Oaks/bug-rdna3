#!/usr/bin/env python3
"""Recheck retained completed generic twins against the current final-ISA bracket gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from core import provenance  # noqa: E402
from microbench.mechanisms import cfg_audit, clock_twin, explore, progress, run  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('refusing to overwrite an existing audit')
    base = ROOT / 'data/microbench/mechanisms/quiet'
    runs = ROOT / 'data/microbench/mechanisms/runs'
    pending = progress.audit(base)
    spec = explore.definition()
    ladder_hash = provenance.sha256_file(Path(explore.__file__).with_name('ladders.json'))
    cells = []
    for item in pending['units']:
        if not (item['twin'] and item['runs_complete']):
            continue
        # Choose the latest retained complete report, never splice runs across reports.
        labels = [entry['label'] for entry in item['complete_reports']]
        label = max(labels, key=lambda name: (json.loads((base / name / 'plan.json').read_text())['session'], name))
        plan_path = base / label / 'plan.json'
        plan = json.loads(plan_path.read_text())
        unit = next(u for u in plan['units'] if u['id'] == item['unit'])
        if plan['identity']['ladders_sha256'] != ladder_hash:
            cells.append({'unit': item['unit'], 'label': label, 'status': 'definition_changed'})
            continue
        lad = spec['ladders'][unit['ladder']]
        for value in unit['values']:
            for slot in (s for s in unit['slots'] if not explore.slot_clock(s)):
                paths = [runs / f"q{label}_{unit['id']}_static_v{value}_{s.replace('@', '-w')}" / 'result.json.ir2.txt'
                         for s in (slot, slot + '#clk1')]
                row = {'unit': item['unit'], 'label': label, 'value': value, 'slot': slot,
                       'plan_sha256': provenance.sha256_file(plan_path),
                       'files': [str(p) for p in paths]}
                if any(not path.is_file() for path in paths):
                    cells.append({**row, 'status': 'missing_static_isa'})
                    continue
                text = [p.read_text(encoding='utf-8') for p in paths]
                keys = [f'{value}|{slot}', f'{value}|{slot}#clk1']
                if any(explore.code_digest(t) != unit['code_sha256'].get(key)
                       for t, key in zip(text, keys, strict=True)):
                    cells.append({**row, 'status': 'code_identity_mismatch'})
                    continue
                gate = explore.work_loop_gate_for_value(unit['ladder'], lad, value) if 'work_loop_gate' in lad else None
                try:
                    result = clock_twin.bracket_audit_generic(text[0], text[1], gate)
                except (run.MechanismsError, ValueError, KeyError) as exc:
                    cells.append({**row, 'status': 'audit_error', 'reason': str(exc)})
                    continue
                cells.append({**row, 'status': 'pass' if result['passed'] else 'fail',
                              'reason': result.get('reason'),
                              'isa_sha256': [provenance.sha256_file(p) for p in paths]})
    summary = {name: sum(c['status'] == name for c in cells) for name in sorted({c['status'] for c in cells})}
    result = {'kind': 'completed_generic_twin_cfg_reaudit', 'definition_sha256': ladder_hash,
              'audit_script_sha256': provenance.sha256_file(Path(__file__)),
              'twin_code_sha256': provenance.sha256_file(Path(clock_twin.__file__)),
              'cfg_code_sha256': provenance.sha256_file(Path(cfg_audit.__file__)),
              'scope': 'latest complete report per eligible generic twin; no clock calibration or timing qualification',
              'summary': summary, 'cells': cells}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print('cells', len(cells), summary, '->', args.out)


if __name__ == '__main__':
    main()
