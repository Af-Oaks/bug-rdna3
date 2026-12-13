"""Build identity rejects tampering and runs the independent CPU self-test."""
import shutil

import pytest

from microbench.fma_operand import build


def test_recorded_runner_build_and_tamper_detection(tmp_path, monkeypatch):
    if not shutil.which('g++'):
        pytest.skip('g++ unavailable')

    class Session:
        root = tmp_path / 'session'

        def subdir(self, name):
            return self.root / name

        def record_step(self, *args, **kwargs):
            pass

        def record_artifact(self, *args, **kwargs):
            pass

    monkeypatch.setattr(build.paths, 'data_dir', lambda: tmp_path / 'data')
    result = build.build(Session())
    assert result['scope'] == 'runner CPU self-test only; no GPU qualification'
    assert build.build(Session()) == result
    from pathlib import Path
    binary = Path(result['binary'])
    binary.write_bytes(binary.read_bytes() + b'tampered')
    with pytest.raises(build.FmaOperandError, match='changed'):
        build.build(Session())
