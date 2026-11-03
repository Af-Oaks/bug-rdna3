"""Progress reporting reads what the replay writes; it must be exact and cheap.

The numbers it reports decide whether the dispatch gets rewritten, so the parts
that matter are tested: pipelines counted from live fragments, compile efficiency
from the raw table, and the rendered flags.
"""
import json
import struct

import pandas as pd

from experiment import progress


def fragment(path, keys, tag=6):
    with open(path, "wb") as fh:
        fh.write(b"\x81FOSSILIZEDB\x00\x00\x00\x06")
        for key in keys:
            body = json.dumps({"db_path": "x"}).encode()
            fh.write(f"{tag:024x}{key}".encode() + struct.pack("<4I", len(body), 1, 0, len(body)) + body)
    return path


def test_fragments_count_distinct_pipelines_across_children(tmp_path):
    a = fragment(tmp_path / "_raw.g.stock.csv.1.__tmp.foz", [f"{i:016x}" for i in range(5)])
    b = fragment(tmp_path / "_raw.g.stock.csv.2.__tmp.foz", [f"{i:016x}" for i in range(3, 9)])
    c = fragment(tmp_path / "_raw.g.stock.csv.3.__tmp.foz", [f"{99:016x}"], tag=4)  # not a pipeline
    truncated = tmp_path / "_raw.g.stock.csv.4.__tmp.foz"
    truncated.write_bytes(a.read_bytes()[:40])                         # being written right now
    assert progress.count_fragment_pipelines([a, b, c, truncated]) == 9


def test_bar_granularity_and_clamping():
    assert progress.bar(0.5, width=40).startswith("[" + "#" * 20 + "." * 20 + "]")
    assert "100.0%" in progress.bar(1.7) and "0.0%" in progress.bar(-1)


def test_compile_efficiency_counts_each_pipeline_once(tmp_path, monkeypatch):
    monkeypatch.setattr(progress.paths, "data_dir", lambda: tmp_path)
    progress._EFFICIENCY_CACHE.clear()
    raw = tmp_path / "_raw.g.stock.csv"
    pd.DataFrame({"Pipeline hash": ["a", "a", "b"],                  # 'a' has two executables
                  "PSO duration (ns)": [6e9, 6e9, 3e9]}).to_csv(raw, index=False)
    tidy = tmp_path / "stats.g.stock.csv"
    tidy.write_text("x")
    # 9 s of compile over 2 threads x 9 s wall = 50%
    assert progress._compile_efficiency(tidy, 9.0, 2) == 0.5
    progress._EFFICIENCY_CACHE.clear()                  # a new process: served from the disk cache
    monkeypatch.setattr(progress.pd, "read_csv", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert progress._compile_efficiency(tidy, 9.0, 2) == 0.5


def test_render_flags_idle_cores_and_dispatch_waste():
    timings = pd.DataFrame([{"game": "slow", "arm": "stock", "minutes": 10.0, "replayed": 100,
                             "per_second": 1.0, "efficiency": 0.3, "vs_median": 0.2}])
    sample = {"run_id": "r", "finished": False, "pairs_done": 1, "pairs_total": 3,
              "run_replayed": 50, "run_eligible": 100, "time": 100.0, "threads": 15,
              "previous": {"time": 40.0, "current": {"game": "g", "replayed": 10}},
              "current": {"game": "g", "arm": "stock", "replayed": 40, "eligible": 80,
                          "payload": 90, "started": 0.0, "busy_children": 6,
                          "timeouts": 2, "crash_restarts": 1, "abandoned_ranges": 0},
              "timings": timings}
    text = progress.render(sample)
    assert "IDLE CORES: 9 of 15" in text
    assert "rate now 0.5/s" in text and "ETA 0h01m" in text
    assert "DISPATCH-WASTE" in text and "SLOW" in text


def test_a_single_process_replay_is_not_reported_as_idle_cores():
    sample = {"run_id": "r", "finished": False, "pairs_done": 0, "pairs_total": 1,
              "run_replayed": 1, "run_eligible": 10, "time": 10.0, "threads": 15, "previous": None,
              "current": {"game": "cs2", "arm": "stock", "replayed": 1, "eligible": 10, "payload": 10,
                          "started": 0.0, "busy_children": progress.SINGLE_PROCESS},
              "timings": pd.DataFrame()}
    text = progress.render(sample)
    assert "single-process replay" in text and "IDLE CORES" not in text
