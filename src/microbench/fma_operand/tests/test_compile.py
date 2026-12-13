"""Compile-only orchestration tests use simulated process output, never a GPU."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from microbench.fma_operand import compile as target
from microbench.fma_operand.build import FmaOperandError

FIXTURE = Path(__file__).resolve().parents[4] / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-mb065-20261109/pattern0.isa.txt'


def test_compile_records_static_evidence_and_rejects_subgroup_mismatch(tmp_path, monkeypatch):
    spv = tmp_path / 'shader.spv'
    spv.write_bytes(b'spv')
    spv.with_suffix('.json').write_text('{}')
    binary = tmp_path / 'runner'
    binary.write_bytes(b'runner')
    monkeypatch.setattr(target.paths, 'data_dir', lambda: tmp_path / 'data')
    monkeypatch.setattr(target.shutil, 'disk_usage', lambda _: SimpleNamespace(free=21 * 1024**3))
    monkeypatch.setattr(target.shader, 'variant', lambda *args: spv)
    monkeypatch.setattr(target.build, 'build', lambda *_: {'binary': str(binary)})
    monkeypatch.setattr(target.config, 'load_profile_config', lambda name: name)
    monkeypatch.setattr(target.config, 'profile_env', lambda *args, **kwargs: {})
    monkeypatch.setattr(target, '_driver_files', lambda _: {'test-driver': 'digest'})
    monkeypatch.setattr(target.gpuclock, 'lease_held', lambda: True)
    monkeypatch.setattr(target.gpuguard, 'dmesg_mark', lambda: 'mark')
    monkeypatch.setattr(target.gpuguard, 'scan_for_reset', lambda _: (False, ''))
    artifacts = []

    class Session:
        root = tmp_path

        def use_profile(self, _):
            pass

        def record_artifact(self, path, **_):
            artifacts.append(path)

    def process(_session, _step, argv, **_kwargs):
        out = Path(argv[argv.index('--out') + 1])
        assembly = out.parent / 'reported-assembly.txt'
        assembly.write_text(FIXTURE.read_text())
        subgroup = 64 if out.parent.name == 'bad' else 32
        data = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': 'compile', 'control': 'normal',
                'status': 'compiled', 'device_id': 29822, 'vendor_id': 4098, 'subgroup_size': subgroup,
                'required_subgroup_size': 32, 'subgroup_source': 'pipeline executable properties',
                'count': 64, 'iterations': 64, 'local_size': 64, 'workgroups': 1, 'full_subgroups': True,
                'oracle_passed': None, 'reps_ns': [], 'representations': [
                    {'name': 'Assembly', 'is_text': True, 'file': str(assembly)}]}
        out.write_text(json.dumps(data))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(target.provenance, 'run_recorded', process)
    result = target.case(Session(), 'good', 0, 8, 32, 0)
    assert result['static_passed'] and 'no GPU correctness' in result['scope']
    assert result['static_audit']['fma_count'] == 128
    assert any(path.name == 'record.json' for path in artifacts)
    with pytest.raises(FmaOperandError, match='unexpected compile result'):
        target.case(Session(), 'bad', 0, 8, 32, 0)
    failed = json.loads((tmp_path / 'data/microbench/fma_operand/runs/bad/record.json').read_text())
    assert failed['static_passed'] is False and 'subgroup_size' in failed['failure']
    with pytest.raises(FmaOperandError, match='overwrite'):
        target.case(Session(), 'good', 0, 8, 32, 0)
    monkeypatch.setattr(target.gpuguard, 'scan_for_reset', lambda _: (None, []))
    with pytest.raises(FmaOperandError, match='reset=None'):
        target.case(Session(), 'unknown-reset', 0, 8, 32, 0)


def test_compile_rejects_disk_shortfall_before_device_access(tmp_path, monkeypatch):
    monkeypatch.setattr(target.shutil, 'disk_usage', lambda _: SimpleNamespace(free=20 * 1024**3 - 1))
    with pytest.raises(FmaOperandError, match='20 GiB'):
        target.case(None, 'x', 0, 8, 32, 0)


def test_assembly_rejects_escape_and_ambiguous_representations(tmp_path):
    external = tmp_path.parent / 'not-a-local-assembly'
    rep = {'name': 'Assembly', 'is_text': True, 'file': str(external)}
    with pytest.raises(FmaOperandError, match='outside'):
        target._assembly({'representations': [rep]}, tmp_path)
    with pytest.raises(FmaOperandError, match='exactly one'):
        target._assembly({'representations': [rep, rep]}, tmp_path)


def test_result_requires_explicit_null_oracle_and_extended_stride():
    data = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': 'compile', 'control': 'normal',
            'status': 'compiled', 'device_id': 29822, 'vendor_id': 4098, 'subgroup_size': 32,
            'required_subgroup_size': 32, 'subgroup_source': 'pipeline executable properties',
            'count': 64, 'iterations': 64, 'local_size': 64, 'workgroups': 1, 'full_subgroups': True,
            'reps_ns': []}
    with pytest.raises(FmaOperandError, match='oracle_passed'):
        target._check_result(data, 32, 0)
    data['oracle_passed'] = None
    with pytest.raises(FmaOperandError, match='stamp_stride_bytes'):
        target._check_result(data, 32, 8)
    data['stamp_stride_bytes'] = 64
    target._check_result(data, 32, 8)
