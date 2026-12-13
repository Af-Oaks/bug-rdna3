"""Mechanisms run retention: only the newest battery per unit and referenced runs survive."""
import json

from microbench.mechanisms import retention


def battery(mech, label, session, units, measured):
    q = mech / "quiet" / label
    (q / "report").mkdir(parents=True)
    (q / "plan.json").write_text(json.dumps({"session": session, "units": [{"id": u} for u in units]}))
    (q / "report" / "summary.json").write_text(json.dumps({"units": [
        {"unit": u, "valid_runs": 10 if u in measured else 3, "required_runs": 10} for u in units]}))


def run(mech, name, size=10):
    d = mech / "runs" / name
    d.mkdir(parents=True)
    (d / "result.json.output.bin").write_bytes(b"x" * size)


def test_newest_measured_battery_per_unit_and_references_are_kept(tmp_path):
    mech = tmp_path / "mechanisms"
    battery(mech, "old", "20261101-000000_x", ["MB-1.full", "MB-2.low"], {"MB-1.full", "MB-2.low"})
    battery(mech, "new", "20261102-000000_x", ["MB-1.full", "MB-2.low"], {"MB-1.full"})   # MB-2 invalid here
    run(mech, "qold_MB-1.full_r1_s0_v1_stock")
    run(mech, "qnew_MB-1.full_r1_s0_v1_stock")
    run(mech, "qold_MB-2.low_r1_s0_v1_stock")          # still the newest *measured* MB-2
    run(mech, "qnew_MB-2.low_r1_s0_v1_stock")          # newer but not measured: superseded by old
    run(mech, "qold_rehearsal_x")                       # label still current for MB-2
    run(mech, "t1-mb-1_b0_full_v1_stock")              # exploration of a quiet-measured ladder
    run(mech, "t1-mb-9_b0_full_v1_stock")              # exploration of a never-measured ladder
    run(mech, "suite-x_p0_v1_compile")                 # named by an audit
    run(mech, "orphan_v1")
    (mech / "explore" / "t1-mb-1").mkdir(parents=True)
    (mech / "explore" / "t1-mb-1" / "summary.json").write_text(json.dumps(
        {"ladder": "MB-1", "rows": ["runs/t1-mb-1_b0_full_v1_stock"]}))
    (mech / "explore" / "t1-mb-9").mkdir(parents=True)
    (mech / "explore" / "t1-mb-9" / "summary.json").write_text(json.dumps(
        {"ladder": "MB-9", "rows": ["runs/t1-mb-9_b0_full_v1_stock"]}))
    audit = tmp_path / "analysis"
    audit.mkdir()
    (audit / "a.json").write_text(json.dumps({"listing": "data/microbench/mechanisms/runs/suite-x_p0_v1_compile/x"}))

    rows = {r["name"]: r for r in retention.plan(mech, [audit])}
    keep = {n for n, r in rows.items() if r["action"] == "keep"}
    assert keep == {"qnew_MB-1.full_r1_s0_v1_stock", "qold_MB-2.low_r1_s0_v1_stock", "qold_rehearsal_x",
                    "t1-mb-9_b0_full_v1_stock", "suite-x_p0_v1_compile"}
    assert (mech / "runs" / "orphan_v1").exists()                       # plan changes nothing

    manifest = retention.apply(mech, list(rows.values()))
    left = {p.name for p in (mech / "runs").iterdir()}
    assert left == keep
    rec = json.loads(manifest.read_text())
    assert {r["name"] for r in rec["deleted"]} == set(rows) - keep
    assert (mech / "quiet" / "old" / "report" / "summary.json").exists()  # reports never touched


def test_directories_a_tool_builds_in_code_are_kept(tmp_path):
    mech = tmp_path / "mechanisms"
    battery(mech, "qf01_b17", "20261101-000000_x", ["MB-1.full"], {"MB-1.full"})
    battery(mech, "new", "20261102-000000_x", ["MB-1.full"], {"MB-1.full"})
    run(mech, "qqf01_b17_MB-1.full_static_v1_stock")          # superseded, but a script reads it
    run(mech, "mb050_static01_static_v1_stock")         # unreferenced, but a script builds the name
    run(mech, "mb050_other_v1")
    code = tmp_path / "scripts"
    code.mkdir()
    (code / "tool.py").write_text('units = {"MB-1.full": ("qf01_b17", "qqf01_b17")}\n'
                                  'p = f"mb050_static01_static_v{value}_{profile}"\n')
    keep = {r["name"] for r in retention.plan(mech, [], [code]) if r["action"] == "keep"}
    assert keep == {"qqf01_b17_MB-1.full_static_v1_stock", "mb050_static01_static_v1_stock"}


def test_latency_static_listings_used_by_dynamic_costmodel_glob_are_kept(tmp_path):
    mech = tmp_path / 'mechanisms'
    listing = 's1_MB-060-fadd_20261104_static_v16_stock-w64'
    other = 's1_MB-059-other_20261104_static_v16_stock-w64'
    run(mech, listing)
    run(mech, other)
    rows = {r['name']: r for r in retention.plan(mech, [], [])}
    assert rows[listing]['action'] == 'keep'
    assert rows[other]['action'] == 'delete'
