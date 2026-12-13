"""ISA gate regressions use compile-only simulated Navi 31 listings."""
import hashlib
import json
from pathlib import Path

import pytest

from microbench.fma_operand import isa

ROOT = Path(__file__).resolve().parents[4]
FIXTURE = ROOT / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-mb065-20261109'


def listing(pattern):
    data = (FIXTURE / f'pattern{pattern}.isa.txt').read_bytes()
    manifest = json.loads((FIXTURE / 'manifest.json').read_text())
    assert hashlib.sha256(data).hexdigest() == manifest['artifacts'][str(pattern)]['isa_sha256']
    return data.decode()


@pytest.mark.parametrize('pattern', [0, 1, 2])
def test_source_class_and_chain_shape_on_simulated_compiler_output(pattern):
    result = isa.audit(listing(pattern), pattern, 8)
    assert result['passed'] and result['scalar_operands'] == 2 - pattern
    assert result['fma_count'] == 128 and result['fmas_per_chain'] == 16


@pytest.mark.parametrize('change', ['wrong_pattern', 'missing', 'alias', 'operand_rewrite', 'range_rewrite',
                                    'indirect_branch', 'unsupported'])
def test_isa_gate_rejects_wrong_work_and_sources(change):
    text = listing(0)
    first = next(line for line in text.splitlines() if 'v_fma_f32' in line)
    clean = first.partition(';')[0].strip()
    if change == 'wrong_pattern':
        assert not isa.audit(text, 1, 8)['passed']
        return
    if change == 'missing':
        replacement = '\ts_nop 0'
    elif change == 'alias':
        replacement = '\t' + clean.replace('s1, s0', 's1, s1')
    elif change == 'operand_rewrite':
        replacement = '\ts_mov_b32 s1, 0\n' + first
    elif change == 'range_rewrite':
        replacement = '\ts_mov_b64 s[0:1], 0\n' + first
    elif change == 'indirect_branch':
        replacement = '\ts_setpc_b64 s[0:1]\n' + first
    else:
        replacement = first.replace('v_fma_f32', 'v_fmac_f32')
    assert first in text
    assert not isa.audit(text.replace(first, replacement, 1), 0, 8)['passed']


def test_repeat_marker_requires_a_valid_preceding_instruction():
    with pytest.raises(isa.OperandISAError, match='repetition'):
        isa.audit('(then repeated 4 times)', 0, 8)


def test_fault_gate_demands_one_distinct_extra_fma_in_work_block():
    text = listing(0)
    first = next(line for line in text.splitlines() if 'v_fma_f32' in line)
    instruction = first.partition(';')[0].strip()
    extra = instruction.replace('s1, s0', 's1, s1')
    assert extra != instruction
    faulty = text.replace(first, first + '\n\t' + extra, 1)
    assert isa.audit_fault(faulty, 0, 8)['passed']
    assert not isa.audit_fault(text, 0, 8)['passed']
    assert not isa.audit_fault(faulty.replace(extra, extra + '\n\t' + extra, 1), 0, 8)['passed']
    assert not isa.audit_fault(text.replace(first, first + '\n' + first, 1), 0, 8)['passed']
