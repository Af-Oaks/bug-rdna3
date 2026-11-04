"""Join tooling T4: counter-group joins, per-pipeline aggregation and SPM alignment (no GPU)."""

import json

import pytest

from analysis import replay_counters as rc


def write_group(path, group, names_by_index, groups, rows):
    path.mkdir()
    counters = [{"index": i, "name": n, "category": "c", "description": "", "unit": "generic", "storage": 5}
                for i, n in enumerate(names_by_index)]
    (path / "counters.json").write_text(json.dumps({"queue_family": 0, "counters": counters, "groups": groups,
                                                    "selected_group": group, "scope": "draw"}))
    with open(path / "counters.jsonl", "w") as f:
        for key, pipeline, values in rows:
            frame, submit, cb, seq = key
            f.write(json.dumps({"frame": frame, "queue": 0, "submit": submit, "cb": cb, "parent": 0, "scope": "draw",
                                "seq": seq, "pipeline": pipeline, "ok": True, "values": values}) + "\n")


NAMES = ["GPU active cycles", "L0 cache hit ratio", "VRAM read size", "L2 cache hit ratio"]
GROUPS = [[0, 1, 2], [3]]


def test_groups_join_and_aggregate(tmp_path):
    keys = [(41, 1, 7, 0), (41, 1, 7, 1), (41, 2, 9, 0)]
    write_group(tmp_path / "g0", 0, NAMES, GROUPS, [(keys[0], 5, [100, 90.0, 1000]), (keys[1], 5, [300, 50.0, 3000]),
                                                     (keys[2], 6, [10, 100.0, 0])])
    write_group(tmp_path / "g1", 1, NAMES, GROUPS, [(keys[0], 5, [80.0]), (keys[1], 5, [40.0]), (keys[2], 6, [None])])
    wide = rc.join_groups([rc.load_group(tmp_path / "g0"), rc.load_group(tmp_path / "g1")])
    assert len(wide["rows"]) == 3
    table = rc.per_pipeline(wide, {5: {"driver_hash": "aa"}})
    top = table[0]
    assert top["pipeline"] == 5 and top["actions"] == 2 and top["driver_hash"] == "aa"
    assert top["GPU active cycles"] == 400 and top["VRAM read size"] == 4000          # additive: summed
    assert top["L0 cache hit ratio"] == pytest.approx((100 * 90 + 300 * 50) / 400)    # weighted by active cycles
    assert top["L2 cache hit ratio"] == pytest.approx((100 * 80 + 300 * 40) / 400)
    assert table[1]["L2 cache hit ratio"] is None                                       # null values skipped


def test_groups_with_different_rows_are_refused(tmp_path):
    write_group(tmp_path / "g0", 0, NAMES, GROUPS, [((41, 1, 7, 0), 5, [1, 2, 3])])
    write_group(tmp_path / "g1", 1, NAMES, GROUPS, [((41, 1, 8, 0), 5, [4])])
    with pytest.raises(rc.ReplayCountersError, match="differ"):
        rc.join_groups([rc.load_group(tmp_path / "g0"), rc.load_group(tmp_path / "g1")])


def test_spm_partition_is_exact():
    data = {"derived_spm": {"timestamps": [5, 10, 15, 20, 25, 30],
                            "counters": {"Fetch size": [1.0, 2.0, 4.0, 8.0, 16.0, 32.0], "L0 cache hit": [0, 50, 100, 0, 0, 10]}},
            "queue_events": [{"event": "cmdbuf_submit", "cb_id": 1, "frame_index": 41, "gpu_start_ticks": 8, "gpu_end_ticks": 16},
                             {"event": "cmdbuf_submit", "cb_id": 2, "frame_index": 41, "gpu_start_ticks": 24, "gpu_end_ticks": 26},
                             {"event": "present", "cb_id": 0, "frame_index": 41, "gpu_start_ticks": 30, "gpu_end_ticks": 0}]}
    s = rc.spm_by_submission(data)
    assert [e["samples"] for e in s["executions"]] == [2, 1] and s["unattributed_samples"] == 3
    assert s["executions"][0]["counters"]["Fetch size"] == 6.0             # additive: summed
    assert s["executions"][0]["counters"]["L0 cache hit"] == 75.0           # rate: averaged
    assert s["attributed_sums"]["Fetch size"] + s["unattributed_sums"]["Fetch size"] == s["totals"]["Fetch size"]
