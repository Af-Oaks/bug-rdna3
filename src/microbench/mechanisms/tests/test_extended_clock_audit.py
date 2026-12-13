"""Extended CLOCK=8 ISA controls on compile-only simulated Navi 31 output."""
import hashlib
import json
from pathlib import Path

import pytest

from microbench.mechanisms import clock_twin, explore

ROOT = Path(__file__).resolve().parents[4]
FIXTURE = ROOT / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-clock8-extended-20261109'


def inputs():
    manifest = json.loads((FIXTURE / 'manifest.json').read_text())
    result = []
    for c in (0, 8):
        raw = (FIXTURE / f'clock{c}.isa.txt').read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest['artifacts'][f'clock{c}']['isa_sha256']
        result.append(raw.decode())
    return result


def inspect(base, twin):
    gate = explore.definition()['ladders']['MB-039t-s1']['work_loop_gate']
    return clock_twin.audit_extended_candidate(base, twin, gate, 1, 64)


def ordered_starts(text):
    """Synthetic ordering repair; historical fixture bytes stay unchanged."""
    lines, reads = [], 0
    for line in text.splitlines():
        lines.append(line)
        if 's_sendmsg_rtn_b64' in line:
            if reads in (0, 2):
                lines.append('\ts_waitcnt lgkmcnt(0)')
            reads += 1
    return '\n'.join(lines)


def test_fixture_has_static_evidence_but_is_not_qualified():
    base, twin = inputs()
    result = inspect(base, twin)
    assert not result['static_checks_passed']
    assert result['clock_paths']['reason'] == 'REALTIME start not completed before cycle bracket'
    result = inspect(base, ordered_starts(twin))
    assert result['static_checks_passed'] and not result['passed']
    assert result['extended_bitflow']['matched'] and result['clock_paths']['matched']


@pytest.mark.parametrize('old,new', [
    ('v_mov_b32_e32 v10, s16 ', 'v_mov_b32_e32 v10, s17 '),
    ('v_mov_b32_e32 v15, 0xa5c30001 ', 'v_mov_b32_e32 v15, 0xa5c30000 '),
    ('s_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)',
     's_nop 0\n\ts_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)'),
    ('buffer_store_b128 v[12:15], off, s[24:27], s5 offset:48',
     's_mov_b32 s5, 0\n\tbuffer_store_b128 v[12:15], off, s[24:27], s5 offset:48'),
])
def test_extended_candidate_rejects_bad_flow_or_clock_order(old, new):
    base, twin = inputs()
    twin = ordered_starts(twin)
    assert old in twin
    result = inspect(base, twin.replace(old, new, 1))
    assert not result['static_checks_passed'] and not result['passed']


def test_actual_ordered_target_isa_requires_both_start_waits():
    folder = FIXTURE.parent / 'navi32-mb039-ordered-20261109'
    manifest = json.loads((folder / 'manifest.json').read_text())
    texts = []
    for clock in (0, 8):
        item = manifest['artifacts'][str(clock)]
        raw = (folder / item['file']).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        texts.append(raw.decode())
    assert inspect(*texts)['static_checks_passed']
    lines = texts[1].splitlines()
    messages = [i for i, line in enumerate(lines) if 's_sendmsg_rtn_b64' in line]
    for number in (0, 2):
        wait = next(i for i in range(messages[number] + 1, len(lines)) if 's_waitcnt lgkmcnt(0)' in lines[i])
        changed = '\n'.join([*lines[:wait], '\ts_nop 0', *lines[wait + 1:]])
        assert not inspect(texts[0], changed)['static_checks_passed']


@pytest.mark.parametrize('serial,subgroup', [(0, 32), (1, 32), (0, 64), (1, 64)])
def test_actual_navi32_four_ordered_brackets_with_wave32_packing(serial, subgroup):
    folder = FIXTURE.parent / 'navi32-mb039-quantized-20261109'
    manifest = json.loads((folder / 'manifest.json').read_text())
    texts = []
    for clock in (0, 8):
        item = manifest['artifacts'][f's{serial}_w{subgroup}_c{clock}']
        raw = (folder / item['file']).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        texts.append(raw.decode())
    gate = explore.definition()['ladders'][f'MB-039e-s{serial}']['work_loop_gate']
    result = clock_twin.audit_extended_candidate(*texts, gate, serial, subgroup)
    assert result['static_checks_passed'] and not result['passed']
    if subgroup == 32:
        line = 'v_dual_mov_b32 v1, s4 :: v_dual_mov_b32 v0, s7'
        assert line in texts[1]
        for changed in ('v_dual_mov_b32 v1, s4 :: v_dual_mov_b32 v0, s4',
                        'v_dual_mov_b32 v1, s4 :: v_dual_mov_b32 v1, s7',
                        'v_dual_mov_b32 v1, s4 :: v_dual_add_f32 v0, s7'):
            rejected = clock_twin.audit_extended_candidate(texts[0], texts[1].replace(line, changed, 1),
                                                          gate, serial, subgroup)
            assert not rejected['static_checks_passed']
