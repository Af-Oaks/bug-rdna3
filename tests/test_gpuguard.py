"""The reset guard must not be blind when dmesg is restricted (2026-10-25)."""

import subprocess
from types import SimpleNamespace

from core import gpuguard

RESET = "2026-10-25T06:06:53 methos kernel: amdgpu 0000:09:00.0: ring gfx_0.0.0 timeout, signaled seq=1"


def _fake_run(dmesg_rc):
    def run(argv, **kwargs):
        if argv[0] == "dmesg":
            return SimpleNamespace(returncode=dmesg_rc, stdout="")
        return SimpleNamespace(returncode=0, stdout="earlier line\n" + RESET + "\n")
    return run


def test_a_restricted_dmesg_falls_back_to_the_journal_and_sees_a_ring_reset(monkeypatch):
    monkeypatch.setattr(gpuguard.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(gpuguard.subprocess, "run", _fake_run(dmesg_rc=1))
    reset, lines = gpuguard.scan_for_reset(1)
    assert reset is True and lines == [RESET]


def test_no_readable_kernel_log_is_unknown_not_clean(monkeypatch):
    monkeypatch.setattr(gpuguard.shutil, "which", lambda name: f"/usr/bin/{name}")
    def fail(argv, **kwargs):
        raise subprocess.SubprocessError("denied")
    monkeypatch.setattr(gpuguard.subprocess, "run", fail)
    assert gpuguard.scan_for_reset(0) == (None, [])
