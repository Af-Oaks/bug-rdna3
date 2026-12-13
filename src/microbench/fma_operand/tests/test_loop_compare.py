"""Whole-loop comparison rejects work and control changes independently of outputs."""
import re
from pathlib import Path

from microbench.fma_operand import loop_compare

FIXTURE = Path(__file__).resolve().parents[4] / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-mb065-clock8-guard-20261109/pattern0.isa.txt'


def test_identical_listing_and_scalar_rename_are_structural_only():
    text = FIXTURE.read_text()
    result = loop_compare.audit(text, text, 0, 8)
    assert result['structural_match'] and result['same_physical_vgprs']
    assert not result['livein_values_proven']
    renamed = re.sub(r'\bs10\b', 's110', text)
    result = loop_compare.audit(text, renamed, 0, 8)
    assert result['structural_match'] and result['scalar_renames'] == {'s10': 's110'}
    assert not result['livein_values_proven']


def test_whole_loop_detects_added_control_work_and_vector_allocation_change():
    text = FIXTURE.read_text()
    first = next(line for line in text.splitlines() if 'v_fma_f32' in line)
    extra = text.replace(first, '\ts_nop 0\n' + first, 1)
    assert not loop_compare.audit(text, extra, 0, 8)['structural_match']
    renamed = re.sub(r'\bv12\b', 'v112', text)
    result = loop_compare.audit(text, renamed, 0, 8)
    assert result['structural_match'] and not result['same_physical_vgprs']
    changed = text.replace('s_add_u32', 's_sub_u32', 1)
    assert changed != text
    assert not loop_compare.audit(text, changed, 0, 8)['structural_match']


def test_comparison_record_preserves_listing_hashes_and_refuses_overwrite(tmp_path, monkeypatch):
    import hashlib

    import pytest

    from core import paths
    from microbench.fma_operand.build import FmaOperandError

    class Session:
        def record_artifact(self, *args, **kwargs):
            pass

    monkeypatch.setattr(paths, 'data_dir', lambda: tmp_path)
    result = loop_compare.record(Session(), 'same', FIXTURE, FIXTURE, 0, 8)
    assert result['listings'][0]['sha256'] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert result['result']['structural_match']
    with pytest.raises(FmaOperandError, match='overwrite'):
        loop_compare.record(Session(), 'same', FIXTURE, FIXTURE, 0, 8)


def test_retained_paired_compiler_builds_match_and_emit_fault():
    import hashlib
    import json

    from microbench.fma_operand import clock_path, isa

    folder = FIXTURE.parent.parent / 'navi31-shim-mb065-pairs-20261109'
    manifest = json.loads((folder / 'manifest.json').read_text())
    for pattern in (0, 1, 2):
        texts = []
        for clock, fault in ((0, 0), (8, 0), (8, 1)):
            item = manifest['artifacts'][f'p{pattern}_c{clock}_f{fault}']
            data = (folder / item['isa_file']).read_bytes()
            assert hashlib.sha256(data).hexdigest() == item['isa_sha256']
            texts.append(data.decode())
        result = loop_compare.audit(texts[0], texts[1], pattern, 8)
        assert result['structural_match'] and result['same_physical_vgprs']
        assert result['instruction_count'] == 133
        assert not result['livein_values_proven']
        # Historical listings waited only at packing, not before cycle starts.
        path = clock_path.audit(texts[1], 32, extended=True)
        assert not path['matched']
        assert path['reason'] == 'REALTIME start not completed before cycle bracket'
        assert isa.audit_fault(texts[2], pattern, 8)['passed']
        assert not isa.audit(texts[2], pattern, 8)['passed']
