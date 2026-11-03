"""Regressions for the patched stats replayer (found 2026-10-06).

Stock fossilize-replay silently dropped most pipelines from databases whose
recorded features lacked descriptor buffers (Sol Cesto: 211 of 1,820 graphics
pipelines). Every stats replay must now go through the patched build, and a
binary that does not match its build record must not be used silently.
"""
import json
from types import SimpleNamespace

import pytest

from shader_extractor import foz


class FakeSession:
    def __init__(self, root):
        self.root = root
        self.tools = {}

    def subdir(self, name):
        return self.root / name

    def record_tool(self, name, path, origin):
        self.tools[name] = path


def test_every_stats_replay_uses_the_patched_replayer(tmp_path, monkeypatch):
    calls = {}
    monkeypatch.setattr(foz.toolchain, "resolve",
                        lambda name: SimpleNamespace(path=tmp_path / name, origin="local"))

    def fake_run(session, step, argv, env=None, timeout=None):
        calls["argv"] = argv
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(foz.provenance, "run_recorded", fake_run)
    session = FakeSession(tmp_path)
    foz.replay_stats(session, "s", tmp_path / "in.foz", tmp_path / "out.csv", env={}, threads=15)
    assert calls["argv"][0].endswith(foz.REPLAY_TOOL)
    assert foz.REPLAY_TOOL == "fossilize-replay-tcc"
    assert session.tools == {foz.REPLAY_TOOL: str(tmp_path / foz.REPLAY_TOOL)}
    assert calls["argv"][calls["argv"].index("--num-threads") + 1] == "15"


def test_replay_counts_failure_lines_in_recorded_log(tmp_path, monkeypatch):
    monkeypatch.setattr(foz.toolchain, "resolve", lambda name: SimpleNamespace(path=tmp_path / name, origin="local"))
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "s.stderr.log").write_text("ok\nFAILED and timeout\nTIMEOUT\n")
    monkeypatch.setattr(foz.provenance, "run_recorded", lambda *a, **k: SimpleNamespace(returncode=0))
    result = foz.replay_stats(FakeSession(tmp_path), "s", tmp_path / "in.foz", tmp_path / "out.csv", env={})
    assert result.failure_count == 2


def _fake_build(tmp_path, monkeypatch, recorded_sha):
    binary = tmp_path / "fossilize-replay-tcc"
    binary.write_bytes(b"patched replayer")
    manifest = tmp_path / "BUILD.json"
    manifest.write_text(json.dumps({"binary_sha256": recorded_sha, "patch_sha256": "p" * 64}))
    monkeypatch.setattr(foz.toolchain, "resolve",
                        lambda name: SimpleNamespace(path=binary, origin="local"))
    monkeypatch.setattr(foz.paths, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(foz, "REPLAY_BUILD_MANIFEST", "BUILD.json")
    return binary


def test_replayer_identity_records_binary_and_build(tmp_path, monkeypatch):
    binary = _fake_build(tmp_path, monkeypatch, recorded_sha="")
    actual = foz.provenance.sha256_file(binary)
    (tmp_path / "BUILD.json").write_text(json.dumps({"binary_sha256": actual}))
    identity = foz.replayer_identity()
    assert identity["sha256"] == actual and identity["build"]["binary_sha256"] == actual


def test_a_replayer_that_drifted_from_its_build_record_is_refused(tmp_path, monkeypatch):
    _fake_build(tmp_path, monkeypatch, recorded_sha="0" * 64)
    with pytest.raises(foz.FozError, match="does not match its build record"):
        foz.replayer_identity()


def test_a_missing_patched_replayer_is_reported_with_the_fix(monkeypatch):
    monkeypatch.setattr(foz.toolchain, "resolve",
                        lambda name: SimpleNamespace(path=None, origin="missing"))
    with pytest.raises(foz.FozError, match=r"build_fossilize_tcc\.sh"):
        foz.replayer_identity()


def test_replay_refuses_to_merge_stale_stats_fragments(tmp_path, monkeypatch):
    """Patch 0004 makes children append; leftovers would silently join a new table."""
    monkeypatch.setattr(foz.toolchain, "resolve",
                        lambda name: SimpleNamespace(path=tmp_path / name, origin="local"))
    monkeypatch.setattr(foz.provenance, "run_recorded",
                        lambda *a, **k: pytest.fail("must not replay over stale output"))
    (tmp_path / "out.csv.3.__tmp.foz").write_bytes(b"old child stats")
    with pytest.raises(foz.FozError, match="refusing to replay"):
        foz.replay_stats(FakeSession(tmp_path), "s", tmp_path / "in.foz", tmp_path / "out.csv",
                         env={}, threads=15)


def _cfg(remap):
    return SimpleNamespace(defaults=SimpleNamespace(replay_remap_d24=remap))


def test_the_d24_remap_is_off_unless_configured(monkeypatch):
    monkeypatch.setattr(foz, "replayer_identity", lambda: pytest.fail("must not be consulted"))
    assert foz.remap_d24_active(_cfg(False)) is False


def test_the_d24_remap_needs_patch_0006_in_the_build_record(monkeypatch):
    """Asking for the remap from an unpatched binary must fail, not silently no-op:
    eligibility would count D24 pipelines as buildable while the replay dropped them."""
    monkeypatch.setattr(foz, "replayer_identity",
                        lambda: {"build": {"patches": {"scripts/fossilize-patches/0005-x.patch": "h"}}})
    with pytest.raises(foz.FozError, match="0006"):
        foz.remap_d24_active(_cfg(True))
    monkeypatch.setattr(foz, "replayer_identity",
                        lambda: {"build": {"patches": {foz.REMAP_D24_PATCH: "h"}}})
    assert foz.remap_d24_active(_cfg(True)) is True


@pytest.mark.parametrize("single,whitelist,cache_mb", [(False, None, 0), (True, "wl.foz", 4096)])
def test_replay_command_reflects_mode_whitelist_and_module_cache(tmp_path, monkeypatch,
                                                                 single, whitelist, cache_mb):
    calls = {}
    monkeypatch.setattr(foz.toolchain, "resolve",
                        lambda name: SimpleNamespace(path=tmp_path / name, origin="local"))
    monkeypatch.setattr(foz.provenance, "run_recorded",
                        lambda session, step, argv, env=None, timeout=None:
                        calls.setdefault("argv", argv) and SimpleNamespace(returncode=0))
    foz.replay_stats(FakeSession(tmp_path), "s", tmp_path / "in.foz", tmp_path / "out.csv", env={},
                     threads=15, whitelist=tmp_path / whitelist if whitelist else None,
                     module_cache_mb=cache_mb, single_process=single)
    argv = calls["argv"]
    assert ("--master-process" in argv) is (not single)
    assert argv[argv.index("--num-threads") + 1] == "15"
    assert ("--on-disk-replay-whitelist" in argv) is bool(whitelist)
    if whitelist:
        assert argv[argv.index("--on-disk-replay-whitelist-mask") + 1] == "pipeline"
    assert ("--shader-cache-size" in argv) is bool(cache_mb)
    assert argv[-1].endswith("in.foz")
