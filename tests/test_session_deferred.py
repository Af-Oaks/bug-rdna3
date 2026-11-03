"""Deferred session saves: a timed loop records many artifacts but writes the manifest once.

quiet_core01_max (2026-11-02): every record_artifact/record_step rewrote and validated the whole
registry (6,949 artifacts, 0.29 s per save, ~7 per dispatch); quiet steps grew 0.2 s per run.
"""
import pytest

from core import paths, session


def test_deferred_block_saves_once_and_keeps_every_record(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    s = session.Session.create(game="microbench", scene="deferred")
    saves = []
    real_save = session.Session.save

    def counting_save(self):
        if not self._deferred:
            saves.append(1)
        real_save(self)

    monkeypatch.setattr(session.Session, "save", counting_save)
    files = []
    for i in range(5):
        f = tmp_path / f"a{i}.bin"
        f.write_bytes(bytes([i]))
        files.append(f)
    with s.deferred_saves():
        with s.deferred_saves():                     # nested blocks save only at the outermost exit
            for f in files:
                s.record_artifact(f, kind="raw")
        s.add_note("inside")
        assert saves == []
    assert saves == [1]
    reloaded = session.Session.load(s.session_id)
    assert len(reloaded.artifacts) == 5 and reloaded.notes[-1]["text"] == "inside"


def test_deferred_block_saves_on_error(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    s = session.Session.create(game="microbench", scene="deferred-error")
    with pytest.raises(RuntimeError), s.deferred_saves():
        s.add_note("before the failure")
        raise RuntimeError("step failed")
    assert session.Session.load(s.session_id).notes[-1]["text"] == "before the failure"
