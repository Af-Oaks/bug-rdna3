"""Join tooling T1: per-draw attribution, aggregation, join and layer environment (no GPU)."""

import csv
import json
import struct

import pytest

from analysis import drawtime
from launcher import drawlayer

FIELDS = "frame,submit,cb,parent,seq,pipeline,secondary,t0,t1,queue,kind,p0,p1,p2,p3,repeats,pad"
KINDS = ("draw,draw_indexed,draw_indirect,draw_indexed_indirect,draw_indirect_count,draw_indexed_indirect_count,"
         "dispatch,dispatch_base,dispatch_indirect,trace_rays,execute_commands,draw_mesh")


def write_layer_dir(path, events, pipelines):
    path.mkdir()
    (path / "meta.json").write_text(json.dumps({"timestamp_period_ns": 10, "event_record": "<9Q8I",
                                                "event_fields": FIELDS, "kinds": KINDS}))
    with open(path / "pipelines.jsonl", "w") as f:
        for p in pipelines:
            f.write(json.dumps(p) + "\n")
    rec = struct.Struct("<9Q8I")
    with open(path / "events.bin", "wb") as f:
        for e in events:
            f.write(rec.pack(e["frame"], e.get("submit", 1), e.get("cb", 1), 0, e.get("seq", 0), e["pipeline"], 0,
                             e["t0"], e["t1"], e.get("queue", 0), KINDS.split(",").index(e.get("kind", "draw")),
                             3, 1, 0, 0, 1, 0))


def ev(frame, pipeline, t0, t1, **kw):
    return {"frame": frame, "pipeline": pipeline, "t0": t0, "t1": t1, "kind": "draw", **kw}


def test_load_binary_records(tmp_path):
    write_layer_dir(tmp_path / "l", [ev(5, 1, 100, 200, kind="dispatch")], [{"id": 1, "kind": "compute", "driver_hash": "ab"}])
    data = drawtime.load(tmp_path / "l")
    e = data["events"][0]
    assert e["kind"] == "dispatch" and e["p"] == [3, 1, 0, 0] and e["t0"] == 100 and e["t1"] == 200
    assert data["pipelines"][1]["driver_hash"] == "ab"


def test_load_rejects_truncated_records(tmp_path):
    write_layer_dir(tmp_path / "l", [ev(0, 1, 1, 2)], [])
    with open(tmp_path / "l" / "events.bin", "ab") as f:
        f.write(b"\0" * 7)
    with pytest.raises(drawtime.DrawtimeError, match="multiple"):
        drawtime.load(tmp_path / "l")


def test_increments_sum_to_busy_span_under_overlap():
    # A: 0-100; B starts at 50 (overlap) ends 150; gap; C 200-260. Busy span = 100 + 50 + 60.
    rows = drawtime.attribute([ev(0, 1, 1, 101), ev(0, 2, 51, 151), ev(0, 3, 201, 261)], period_ns=10.0)
    by = {r["pipeline"]: r for r in rows}
    assert by[1]["incr_ns"] == 1000 and by[2]["incr_ns"] == 500 and by[3]["incr_ns"] == 600
    assert by[2]["dur_ns"] == 1000                     # span double-counts the overlap
    assert sum(r["incr_ns"] for r in rows) == 2100


def test_missing_top_of_pipe_starts_at_previous_end():
    # TCC_DRAWTIME_TOP=first: only the first action has t0; the second starts at the first's end.
    rows = drawtime.attribute([ev(0, 1, 100, 150), ev(0, 2, 0, 190)], period_ns=1.0)
    by = {r["pipeline"]: r for r in rows}
    assert by[2]["incr_ns"] == 40 and by[2]["dur_ns"] is None


def test_queues_are_attributed_separately():
    rows = drawtime.attribute([ev(0, 1, 0 + 1, 100, queue=0), ev(0, 2, 1, 100, queue=1)], period_ns=1.0)
    assert sorted(r["incr_ns"] for r in rows) == [99, 99]
    fs = drawtime.frame_summary(rows)
    assert fs[0]["queues"] == {0: 99, 1: 99}


def test_end_before_start_is_refused():
    with pytest.raises(drawtime.DrawtimeError):
        drawtime.attribute([ev(0, 1, 200, 100)], period_ns=1.0)


def test_per_pipeline_shares_and_join(tmp_path):
    rows = drawtime.attribute([ev(0, 1, 1, 301), ev(0, 2, 301, 401), ev(1, 1, 1001, 1101)], period_ns=1.0)
    pipes = {1: {"id": 1, "kind": "graphics", "driver_hash": "00000000000000aa"},
             2: {"id": 2, "kind": "compute", "driver_hash": "00000000000000bb"}}
    table = drawtime.per_pipeline(rows, pipes)
    assert [a["pipeline"] for a in table] == [1, 2]
    assert abs(sum(a["share"] for a in table) - 1) < 1e-12 and table[0]["share"] == 400 / 500
    assert drawtime.per_pipeline(rows, pipes, frames={1})[0]["events"] == 1
    inv = tmp_path / "pipelines.csv"
    cols = ["pipeline_hash", "hw_stage", "vgpr_count", "wave_size", "n_total", "n_smem", "n_vmem", "n_trans", "n_s_waitcnt"]
    with open(inv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerow({"pipeline_hash": "aa", "hw_stage": "ps", "vgpr_count": "48", "wave_size": "64", "n_total": "10",
                    "n_smem": "1", "n_vmem": "2", "n_trans": "0", "n_s_waitcnt": "3"})
    j = drawtime.join(table, drawtime.read_inventory(inv))
    assert j["events_joined"] == 2 / 3 and j["time_joined"] == 400 / 500
    assert table[0]["vgpr_max"] == 48 and "vgpr_max" not in table[1]


def test_report_and_write(tmp_path):
    write_layer_dir(tmp_path / "l", [ev(0, 1, 1, 11), ev(0, 1, 11, 31, seq=1)], [{"id": 1, "kind": "graphics", "driver_hash": "aa"}])
    result = drawtime.report(tmp_path / "l")
    assert result["frames"]["0"]["busy_ns"] == 300
    paths = drawtime.write(result, tmp_path / "l")
    assert {p.name for p in paths} == {"drawtime_pipelines.csv", "drawtime_events.csv", "drawtime_summary.json"}


def test_layer_env_validation():
    assert drawlayer.parse_amplify("AB:4") == ("00000000000000ab", 4)
    assert drawlayer.parse_amplify(None) is None
    for bad in ("ab", "ab:0", "zz:2", "1234567890abcdef0:2"):
        with pytest.raises(drawlayer.DrawLayerError):
            drawlayer.parse_amplify(bad)
    with pytest.raises(drawlayer.DrawLayerError, match="mode"):
        drawlayer.env(None, mode="fast")
    with pytest.raises(drawlayer.DrawLayerError, match="frames"):
        drawlayer.env(None, frames="3")
