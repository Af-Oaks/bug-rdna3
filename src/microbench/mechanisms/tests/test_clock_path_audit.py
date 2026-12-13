"""CFG/wait/address controls on compiler-reported, simulated Navi 31 ISA."""
from pathlib import Path

import pytest

from microbench.mechanisms import clock_path_audit

ROOT = Path(__file__).resolve().parents[4]
ISA = ROOT / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-clock8-20261109/clock8.isa.txt'


def ordered_source():
    text = ISA.read_text()
    line = next(line for line in text.splitlines() if 's_sendmsg_rtn_b64' in line)
    return text.replace(line, line + '\n\ts_waitcnt lgkmcnt(0)', 1)


def test_fixture_checks_clock_dominance_waits_and_adjacent_stores():
    assert not clock_path_audit.audit(ISA.read_text(), 64)['matched']
    result = clock_path_audit.audit(ordered_source(), 64)
    assert result['matched'] and result['packing_block'] == 'BB8'
    assert 'GPU execution not proven' in result['scope']


@pytest.mark.parametrize('fault', ['bypass', 'early-use', 'missing-wait', 'address-change', 'address-unwaited',
                                   'indirect-branch', 'outside-packing', 'vector-address'])
def test_rejects_paths_that_violate_the_evidence(fault):
    source = ordered_source()
    if fault == 'bypass':
        source = source.replace('s_cbranch_execz BB28', 's_cbranch_execz BB8', 1)
    elif fault == 'early-use':
        key = 's_sendmsg_rtn_b64 s[14:15], sendmsg(MSG_RTN_GET_REALTIME)'
        source = source.replace(key, key + '\n\tv_mov_b32_e32 v30, s14', 1)
    elif fault == 'missing-wait':
        first, rest = source.split('BB7:', 1)
        rest = rest.replace('s_waitcnt lgkmcnt(0)', 's_nop 0', 1)
        source = first + 'BB7:' + rest
    elif fault == 'address-change':
        key = 'buffer_store_b128 v[4:7], off, s[20:23], s5 offset:16'
        source = source.replace(key, 's_mov_b32 s5, 0\n\t' + key, 1)
    elif fault == 'address-unwaited':
        first, rest = source.split('BB8:', 1)
        rest = rest.replace('s_waitcnt lgkmcnt(0)', 's_nop 0', 1)
        source = first + 'BB8:' + rest
    elif fault == 'indirect-branch':
        source = source.replace('s_cbranch_execz BB28', 's_setpc_b64 s[2:3]', 1)
    elif fault == 'outside-packing':
        line = 's_and_b32 s2, s4, 0xfff'
        source = source.replace(line, 's_nop 0', 1)
        source = source.replace('s_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)',
                                's_getreg_b32 s7, hwreg(HW_REG_SHADER_CYCLES, 0, 20)\n\t' + line, 1)
    else:
        source = source.replace('off, s[20:23], s5', 'v8, s[20:23], s5 offen')
    result = clock_path_audit.audit(source, 64)
    assert not result['matched'], result
