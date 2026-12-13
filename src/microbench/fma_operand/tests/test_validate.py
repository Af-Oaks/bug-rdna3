"""Validation gates with simulated runner outputs; no GPU is executed."""
import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

from microbench.fma_operand import clock_stamps, compile, oracle, validate
from microbench.fma_operand.build import FmaOperandError

FIXTURE = Path(__file__).resolve().parents[4] / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-mb065-20261109/pattern0.isa.txt'


@pytest.mark.parametrize('clock', [0, 8])
def test_validation_accepts_exact_and_proven_fault_and_rejects_wrong_input(tmp_path, monkeypatch, clock):
    binary = tmp_path / 'runner'
    binary.write_bytes(b'runner')
    normal = tmp_path / 'normal.spv'
    fault_spv = tmp_path / 'fault.spv'
    for path in (normal, fault_spv):
        path.write_bytes(path.name.encode())
        path.with_suffix('.json').write_text('{}')
    monkeypatch.setattr(compile.paths, 'data_dir', lambda: tmp_path / 'data')
    monkeypatch.setattr(compile.shutil, 'disk_usage', lambda _: SimpleNamespace(free=21 * 1024**3))
    monkeypatch.setattr(compile.shader, 'variant', lambda *args, **kw: fault_spv if kw.get('fault', 0) else normal)
    monkeypatch.setattr(compile.build, 'build', lambda *_: {'binary': str(binary)})
    monkeypatch.setattr(compile.config, 'load_profile_config', lambda name: name)
    monkeypatch.setattr(compile.config, 'profile_env', lambda *args, **kwargs: {})
    monkeypatch.setattr(compile, '_driver_files', lambda _: {'test-driver': 'digest'})
    monkeypatch.setattr(compile.gpuclock, 'lease_held', lambda: True)
    monkeypatch.setattr(compile.gpuguard, 'dmesg_mark', lambda: 'mark')
    monkeypatch.setattr(compile.gpuguard, 'scan_for_reset', lambda _: (False, ''))

    class Session:
        root = tmp_path

        def use_profile(self, _):
            pass

        def record_artifact(self, *_args, **_kwargs):
            pass

    def process(_session, _step, argv, **_kwargs):
        out = Path(argv[argv.index('--out') + 1])
        mode = argv[argv.index('--mode') + 1]
        control = argv[argv.index('--control') + 1]
        is_fault = argv[argv.index('--spv') + 1] == str(fault_spv)
        negative = is_fault or control != 'normal'
        assembly = out.parent / 'assembly.txt'
        text = FIXTURE.read_text()
        if is_fault:
            first = next(line for line in text.splitlines() if 'v_fma_f32' in line)
            extra = first.partition(';')[0].strip().replace('s1, s0', 's1, s1')
            text = text.replace(first, first + '\n\t' + extra, 1)
        assembly.write_text(text)
        data = {'schema_version': 1, 'specimen': 'fma_operand', 'mode': mode, 'control': control,
                'status': 'compiled' if mode == 'compile' else ('mismatch' if negative else 'ok'),
                'device_id': 29822, 'vendor_id': 4098, 'subgroup_size': 32,
                'required_subgroup_size': 32, 'subgroup_source': 'pipeline executable properties',
                'count': 64, 'iterations': 64, 'local_size': 64, 'workgroups': 1, 'full_subgroups': True,
                'oracle_passed': None if mode == 'compile' else not negative, 'reps_ns': [],
                'representations': [{'name': 'Assembly', 'is_text': True, 'file': str(assembly)}]}
        if clock == 8:
            data.update(clock_stamps=True, stamp_rows=2, stamp_stride_bytes=64)
        if mode == 'validate':
            mismatch_count = 64 if is_fault or control == 'zero-work' else 1
            data.update(readbacks_checked=1 if negative else 3,
                        mismatched_invocations=[mismatch_count] if negative else [0, 0, 0])
            input_data = oracle.input_bytes(64, 64)
            if out.parent.name == 'bad-input':
                input_data = b'X' + input_data[1:]
            Path(str(out) + '.input.bin').write_bytes(input_data)
            output = bytearray(oracle.expected_bytes(64, 64))
            if is_fault:
                for i in range(64):
                    first = struct.unpack_from('<f', output, 16 * i)[0]
                    struct.pack_into('<f', output, 16 * i, first + 64)
            if control == 'zero-work':
                output = bytearray(oracle.ROW.pack(*([float('nan')] * 4)) * 64)
            elif control == 'partial-write':
                output[-16:] = oracle.ROW.pack(*([float('nan')] * 4))
            elif control == 'corrupt-output':
                value = struct.unpack_from('<f', output, 16 * 63)[0]
                struct.pack_into('<f', output, 16 * 63, value + 1)
            if out.parent.name.startswith('escaped-'):
                output = bytearray(oracle.expected_bytes(64, 64))
            if out.parent.name == 'wrong-control-shape':
                output[-16:] = oracle.ROW.pack(0, 0, 0, 0)
            Path(str(out) + '.output.bin').write_bytes(output)
            if clock == 8 and not negative and out.parent.name != 'bad-stamp':
                words = [1, 2, 10, 0, 20, 0, 32, 0, 3, 4, 21, 0, 22, 0, 32, 0xa5c30001]
                for index in range(3):
                    Path(str(out) + f'.stamps.{index}.bin').write_bytes(clock_stamps.ROW.pack(*words) * 2)
        out.write_text(json.dumps(data))
        return SimpleNamespace(returncode=3 if negative else 0)

    monkeypatch.setattr(compile.provenance, 'run_recorded', process)
    session = Session()
    compile.case(session, 'compile', 0, 8, 32, clock)
    prior = tmp_path / 'data/microbench/fma_operand/runs/compile/record.json'
    positive = validate.case(session, 'positive', prior)
    negative = validate.case(session, 'fault', prior, fault=True)
    assert positive['passed'] and positive['mismatches'] == []
    assert negative['passed'] and negative['mismatches'] == list(range(64))
    for control in ('zero-work', 'partial-write', 'corrupt-output'):
        result = validate.case(session, control, prior, control=control)
        assert result['passed'] and result['control'] == control
        assert result['mismatches'] == (list(range(64)) if control == 'zero-work' else [63])
        with pytest.raises(FmaOperandError, match='escaped'):
            validate.case(session, 'escaped-' + control, prior, control=control)
    with pytest.raises(FmaOperandError, match='unexpected bytes'):
        validate.case(session, 'wrong-control-shape', prior, control='partial-write')
    if clock == 8:
        assert len(positive['stamp_files']) == 3
        with pytest.raises(FmaOperandError, match=r'stamps\.0\.bin'):
            validate.case(session, 'bad-stamp', prior)
    with pytest.raises(FmaOperandError, match='input'):
        validate.case(session, 'bad-input', prior)
    failed = json.loads((tmp_path / 'data/microbench/fma_operand/runs/bad-input/record.json').read_text())
    assert not failed['passed'] and 'input' in failed['failure']
    monkeypatch.setattr(compile.gpuguard, 'scan_for_reset', lambda _: (None, []))
    with pytest.raises(FmaOperandError, match='reset log unavailable'):
        validate.case(session, 'unknown-reset', prior)
    binary.write_bytes(b'modified')
    with pytest.raises(FmaOperandError, match='does not match'):
        validate.case(session, 'changed-runner', prior)
