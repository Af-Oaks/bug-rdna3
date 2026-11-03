"""Regression: two sessions created in the same second must not share a directory.

Found 2026-10-06. Two fast `tcc profile audit` runs started within one second,
got the same second-resolution id, and the second session.json overwrote the
first -- one audit's recorded steps and environment snapshots were lost while
its log files survived, so the loss was silent.
"""
from datetime import datetime as real_datetime

from core import paths, session


class FrozenClock(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return real_datetime(2026, 10, 6, 12, 0, 0, tzinfo=tz)


def test_same_second_sessions_get_distinct_directories(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(session, "datetime", FrozenClock)
    first = session.Session.create(game="solcesto", scene="profile-audit", note="first")
    second = session.Session.create(game="solcesto", scene="profile-audit", note="second")
    third = session.Session.create(game="solcesto", scene="profile-audit", note="third")
    assert len({first.root, second.root, third.root}) == 3
    assert first.session_id == "20261006-120000_solcesto_profile-audit"
    assert second.session_id == "20261006-120000-2_solcesto_profile-audit"
    assert third.session_id == "20261006-120000-3_solcesto_profile-audit"
    # The first session's record survives the later ones.
    reloaded = session.Session.load(first.session_id)
    assert [n["text"] for n in reloaded.notes] == ["first"]
