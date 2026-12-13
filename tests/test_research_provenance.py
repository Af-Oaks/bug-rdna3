"""Verify the child environment, not just the profile dictionary."""
import json
import sys

from core.provenance import run_recorded


def test_explicit_profile_removes_ambient_flags_and_records_aco(tmp_path, monkeypatch):
    class Session:
        def __init__(self):
            self.steps = []
            self.root = tmp_path
        def subdir(self, name):
            return tmp_path / name
        def record_step(self, *args, **kwargs):
            self.steps.append(kwargs)
    monkeypatch.setenv("RADV_PERFTEST", "cswave32")
    monkeypatch.setenv("ACO_DEBUG", "noopt")
    session = Session()
    result = run_recorded(session, "profile", [sys.executable, "-c",
        "import json,os; print(json.dumps({k:os.environ.get(k) for k in ['RADV_PERFTEST','ACO_DEBUG']}))"],
        env={"ACO_DEBUG": "nosched-vopd"})
    assert result.returncode == 0
    output = json.loads((tmp_path / "logs/profile.stdout.log").read_text())
    assert output == {"RADV_PERFTEST": None, "ACO_DEBUG": "nosched-vopd"}
    assert session.steps[0]["env_snapshot"]["ACO_DEBUG"] == "nosched-vopd"
    assert "RADV_PERFTEST" not in session.steps[0]["env_snapshot"]


def test_explicit_temporary_logs_keep_default_session_logs_untouched(tmp_path):
    class Session:
        root = tmp_path / 'session'
        steps = []

        def subdir(self, name):
            return self.root / name

        def record_step(self, *args, **kwargs):
            self.steps.append(kwargs)

    session = Session()
    stage = tmp_path / 'staging' / 'logs'
    result = run_recorded(session, 'compile', [sys.executable, '-c',
                          'import sys; print("stats"); print("assembly", file=sys.stderr)'],
                          env={}, log_dir=stage, timeout=5)
    assert result.returncode == 0
    assert (stage / 'compile.stdout.log').read_text().strip() == 'stats'
    assert (stage / 'compile.stderr.log').read_text().strip() == 'assembly'
    assert session.steps[0]['stderr_log'] == str((stage / 'compile.stderr.log').resolve())
    assert not (session.root / 'logs').exists()
