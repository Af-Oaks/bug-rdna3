"""Per-unit quiet batteries: complete units are skipped, partial ones get a fresh attempt label."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "run_quiet_units", Path(__file__).resolve().parents[1] / "scripts/run_quiet_units.py")
ru = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ru)


def report(q, label, units):
    (q / label / "report").mkdir(parents=True)
    (q / label / "report" / "summary.json").write_text(json.dumps(
        {"units": [{"unit": u, "valid_runs": n, "required_runs": 10} for u, n in units.items()]}))


def test_todo_skips_complete_and_never_tops_up_a_partial_unit(tmp_path):
    report(tmp_path, "big", {"MB-1.lat_twin": 10, "MB-2.lat_twin": 7})
    report(tmp_path, ru.label_for("p", "MB-3.lat_twin"), {"MB-3.lat_twin": 10})
    report(tmp_path, ru.label_for("p", "MB-4.lat_twin"), {"MB-4.lat_twin": 4})       # interrupted
    plan = ru.todo(["MB-1.lat_twin", "MB-2.lat_twin", "MB-3.lat_twin", "MB-4.lat_twin", "MB-5.lat_twin"],
                   "p", ["big"], tmp_path)
    assert plan == [("MB-2.lat_twin", "p_MB-2_lat_twin"),
                    ("MB-4.lat_twin", "p_MB-4_lat_twin_a2"),
                    ("MB-5.lat_twin", "p_MB-5_lat_twin")]
