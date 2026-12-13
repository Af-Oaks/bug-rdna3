"""Bit-flow tests use explicitly simulated Navi 31 ISA, never a GPU result."""
import hashlib
import json
from pathlib import Path

import pytest

from microbench.mechanisms import clock_packing_audit, clock_twin, explore

ROOT = Path(__file__).resolve().parents[4]
FIXTURE = ROOT / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-clock8-20261109'


def assembly():
    raw = (FIXTURE / 'clock8.isa.txt').read_bytes()
    manifest = json.loads((FIXTURE / 'manifest.json').read_text())
    assert hashlib.sha256(raw).hexdigest() == manifest['artifacts']['clock8']['isa_sha256']
    return raw.decode()


def test_packed_bitflow_matches_all_six_raw_clock_reads():
    result = clock_packing_audit.audit(assembly(), 64)
    assert result['matched'] and 'diagnostic only' in result['scope']


def test_simulated_compiler_output_is_structural_candidate_only():
    gate = explore.definition()['ladders']['MB-039t-s1']['work_loop_gate']
    baseline = (FIXTURE / 'clock0.isa.txt').read_text()
    result = clock_twin.audit_same_dispatch_candidate(baseline, assembly(), gate, 1, 64)
    assert result['structural_candidate'] and result['packed_bitflow']['matched']
    assert not result['clock_paths']['matched']
    assert result['clock_paths']['reason'] == 'REALTIME start not completed before cycle bracket'
    assert not result['passed']


@pytest.mark.parametrize('old,new', [
    ('s_and_b32 s2, s4, 0xfff ', 's_and_b32 s2, s4, 0xffe '),
    ('s_or_b32 s7, 0xa5c30000, s7 ', 's_or_b32 s7, 0xa5c20000, s7 '),
    ('v_mov_b32_e32 v7, s7 ', 'v_mov_b32_e32 v7, s3 '),
    ('hwreg(HW_REG_SHADER_CYCLES, 0, 20)', 'hwreg(HW_REG_SHADER_CYCLES, 1, 20)'),
    ('s_bfe_u32 s7, s7, 0x100004 ', 's_xor_b32 s7, s7, 0x100004 '),
])
def test_changed_bits_or_unsupported_dataflow_fail_closed(old, new):
    source = assembly()
    assert old in source
    assert not clock_packing_audit.audit(source.replace(old, new, 1), 64)['matched']


def test_wrong_wave_width_does_not_match():
    assert not clock_packing_audit.audit(assembly(), 32)['matched']
