"""RGP reader, frame scanner, position join, frame-window ledger and replay batches."""

import json
import struct
from pathlib import Path

import pytest

from analysis import gfxr_frames, rgp
from core import gputelemetry
from launcher import capture


def _msgpack(v) -> bytes:
    if isinstance(v, dict):
        return bytes([0x80 | len(v)]) + b"".join(_msgpack(k) + _msgpack(x) for k, x in v.items())
    if isinstance(v, list):
        return bytes([0x90 | len(v)]) + b"".join(_msgpack(x) for x in v)
    if isinstance(v, str):
        b = v.encode()
        return bytes([0xA0 | len(b)]) + b
    if v < 128:
        return bytes([v])
    return b"\xcf" + struct.pack(">Q", v)


def _elf(meta: dict, symbols: list[tuple[str, int, int]], text: bytes = b"\0" * 64) -> bytes:
    names = b"\0.strtab\0.text\0.symtab\0.note\0" + b"".join(n.encode() + b"\0" for n, _, _ in symbols)
    idx = {n: names.index(n.encode() + b"\0") for n in (".strtab", ".text", ".symtab", ".note")}
    desc = _msgpack(meta)
    note = struct.pack("<III", 7, len(desc), 32) + b"AMDGPU\0\0" + desc
    sym = b"\0" * 24
    for n, off, size in symbols:
        sym += struct.pack("<IBBHQQ", names.index(n.encode() + b"\0"), 0x12, 0, 2, off, size)
    body = [names, text, sym, note]
    offs, pos = [], 64
    for b in body:
        offs.append(pos)
        pos += len(b)
    shoff = pos
    hdr = b"\x7fELF\x02\x01\x01" + b"\0" * 9 + struct.pack("<HHIQQQIHHHHHH", 1, 224, 1, 0, 0, shoff, 0, 64, 0, 0, 64, 5, 1)
    sh = b"\0" * 64
    for (name, t), o, b in zip(((".strtab", 3), (".text", 1), (".symtab", 2), (".note", 7)),
                               offs, body, strict=True):
        sh += struct.pack("<IIQQQQIIQQ", idx[name], t, 0, 0, o, len(b), 0, 0, 1, 0)
    return hdr + b"".join(body) + sh


def _meta(stages: dict, hw: dict, h: int = 0xABC, rt: bool = False) -> dict:
    pipe = {".spill_threshold": 0xFFFF, ".user_data_limit": 32,
            ".shaders": {f".{a}": {".api_shader_hash": [1, 0], ".hardware_mapping": [f".{m}"]} for a, m in stages.items()},
            ".hardware_stages": {f".{k}": v for k, v in hw.items()},
            ".internal_pipeline_hash": [h, h], ".api": "Vulkan"}
    if rt:
        pipe[".shader_functions"] = {}
    return {"amdpal.version": [2, 1], "amdpal.pipelines": [pipe]}


def _hw(entry: str, vgpr: int, wave: int = 64) -> dict:
    return {".entry_point": entry, ".sgpr_count": 10, ".vgpr_count": vgpr, ".scratch_memory_size": 0,
            ".wavefront_size": wave, ".lds_size": 0}


def _chunk(ctype: int, payload: bytes) -> bytes:
    return struct.pack("<IHHii", ctype, 0, 0, 16 + len(payload), 0) + payload


def _rgp(elfs: list[bytes]) -> bytes:
    records = b"".join(struct.pack("<I", len(e)) + e for e in elfs)
    co = _chunk(9, struct.pack("<IIII", 0, 0, 0, len(elfs)) + records)
    asic = bytearray(768 - 16)
    struct.pack_into("<Q", asic, 424 - 16, 100_000_000)
    qe = _chunk(5, struct.pack("<IIII", 0, 0, 1, 56) + struct.pack("<IIQIIQQQQ", 0, 7, 41, 0, 0, 0, 0, 1000, 1500))
    header = struct.pack("<IIIIi", rgp.MAGIC, 1, 6, 0, 56) + b"\0" * 36
    return header + _chunk(0, bytes(asic)) + co + qe


def test_the_reader_recovers_stages_metadata_and_submission_times(tmp_path):
    elf = _elf(_meta({"vertex": "gs", "pixel": "ps"}, {"gs": _hw("_amdgpu_gs_main", 12), "ps": _hw("_amdgpu_ps_main", 24)}),
               [("_amdgpu_gs_main", 0, 32), ("_amdgpu_ps_main", 32, 32)])
    path = tmp_path / "x.rgp"
    path.write_bytes(_rgp([elf]))
    r = rgp.read(path)
    rows = rgp.code_object_rows(0, r["code_objects"][0])
    assert [(x["hw_stage"], x["api_stages"], x["vgpr_count"], x["code_bytes"]) for x in rows] == [
        ("gs", "vertex", 12, 32), ("ps", "pixel", 24, 32)]
    assert rows[0]["pipeline_hash"] == f"{0xABC:016x}"
    [ev] = r["queue_events"]
    assert ev["event"] == "cmdbuf_submit" and ev["frame_index"] == 41 and ev["gpu_ns"] == pytest.approx(5000)


def test_a_truncated_file_and_a_wrong_magic_are_errors_and_unknown_chunks_kept(tmp_path):
    data = _rgp([])
    with pytest.raises(rgp.RgpError, match="truncated"):
        rgp.read_chunks(data[:-8])
    with pytest.raises(rgp.RgpError, match="magic"):
        rgp.read_chunks(b"\0" * 64)
    extra = data + _chunk(77, b"\0" * 8)
    assert rgp.read_chunks(extra)[-1].name == "unknown_77"


def _line(name: str, args: dict, ret: str | None = "VK_SUCCESS") -> str:
    f = {"name": name, "args": args}
    if ret:
        f["return"] = ret
    return json.dumps({"function": f}, separators=(",", ":"))


END = json.dumps({"frame": {"marker_type": "EndMarker", "frame_number": 1}}, separators=(",", ":"))


def _gfx(handle: int, stages=("VK_SHADER_STAGE_VERTEX_BIT", "VK_SHADER_STAGE_FRAGMENT_BIT"), flags="0x00000000"):
    return _line("vkCreateGraphicsPipelines", {"pCreateInfos": [{"flags": flags, "pStages": [{"stage": s} for s in stages]}],
                                               "pPipelines": [handle]})


def test_the_scan_attributes_draws_to_the_bound_pipeline_per_frame_and_tracks_lifetimes():
    lines = [_gfx(10), _gfx(11), _line("vkCreateComputePipelines", {"pCreateInfos": [{"flags": "0x0"}], "pPipelines": [12]}),
             _gfx(13, flags="0x00000800"),   # a pipeline library: never registered by RADV
             END,
             _line("vkCmdBindPipeline", {"commandBuffer": 1, "pipelineBindPoint": "VK_PIPELINE_BIND_POINT_GRAPHICS", "pipeline": 10}),
             _line("vkCmdDraw", {"commandBuffer": 1}, None), _line("vkCmdDrawIndexed", {"commandBuffer": 1}, None),
             _line("vkCmdBindPipeline", {"commandBuffer": 2, "pipelineBindPoint": "VK_PIPELINE_BIND_POINT_COMPUTE", "pipeline": 12}),
             _line("vkCmdDispatch", {"commandBuffer": 2}, None),
             _line("vkCmdDraw", {"commandBuffer": 1}, None),    # still pipeline 10 on cb 1
             _line("vkDestroyPipeline", {"pipeline": 11}, None),
             _line("vkQueueSubmit2", {"pSubmits": [{"pCommandBufferInfos": [{"commandBuffer": 1}, {"commandBuffer": 2}]}]}),
             END,
             _line("vkQueueSubmit", {"pSubmits": {"pCommandBuffers": [2]}}),   # resubmitted, one-element form
             _line("vkBeginCommandBuffer", {"commandBuffer": 1}, None),       # re-recorded, not submitted
             _line("vkCmdBindPipeline", {"commandBuffer": 1, "pipelineBindPoint": "VK_PIPELINE_BIND_POINT_GRAPHICS", "pipeline": 10}),
             _line("vkCmdDraw", {"commandBuffer": 1}, None),
             END]
    r = gfxr_frames.scan_lines(lines)
    f1 = r["frames"][1]
    assert f1["draws"] == {10: 3} and f1["dispatches"] == {12: 1} and f1["submitted_cbs"] == 2
    f2 = r["frames"][2]
    assert f2["dispatches"] == {12: 1} and not f2["draws"] and f2["submitted_cbs"] == 1
    assert [p["handle"] for p in gfxr_frames.alive_at(r["pipelines"], 1)] == [10, 12]
    assert [p["handle"] for p in gfxr_frames.alive_at(r["pipelines"], 0)] == [10, 11, 12]
    assert r["pipelines"][0]["stages"] == "pixel+vertex"


def test_the_position_join_is_refused_on_any_kind_or_stage_disagreement():
    alive = [{"handle": 10, "kind": "graphics", "stages": "pixel+vertex"}, {"handle": 12, "kind": "compute", "stages": "compute"}]
    gfx = [{"api_stages": "vertex", "ray_tracing": False}, {"api_stages": "pixel", "ray_tracing": False}]
    cs = [{"api_stages": "compute", "ray_tracing": False}]
    ok = gfxr_frames.join_rgp(alive, [gfx, cs])
    assert ok["accepted"] and ok["map"] == {10: [0], 12: [1]}
    bad = gfxr_frames.join_rgp(alive, [cs, gfx])
    assert not bad["accepted"] and bad["mismatch_count"] == 2 and bad["map"] == {}
    short = gfxr_frames.join_rgp(alive, [gfx])
    assert not short["accepted"]
    rt = [{"api_stages": "compute", "ray_tracing": True}]
    alive_rt = [*alive, {"handle": 14, "kind": "ray_tracing", "stages": "ray_tracing"}]
    assert gfxr_frames.join_rgp(alive_rt, [gfx, cs, rt, rt, rt])["map"][14] == [2, 3, 4]


def _sample(t_ns: int, clock: int, act: int, power: float) -> gputelemetry.Sample:
    return gputelemetry.Sample(host_ns=t_ns, gfxclk_mhz=clock, gfxclk_avg_mhz=clock, uclk_mhz=1000,
                               gfx_activity=act, umc_activity=0, power_w=power, edge_c=50, hotspot_c=60,
                               throttle_status=0, indep_throttle_status=0)


def test_the_frames_window_counts_only_the_part_of_each_hold_inside_it():
    s = [_sample(0, 1000, 100, 100.0), _sample(2_000_000_000, 2000, 100, 200.0), _sample(4_000_000_000, 0, 0, 0.0)]
    led = gputelemetry.session_ledger(s, windows={"frames": (1_000_000_000, 3_000_000_000)})
    w = led["windows"]["frames"]
    assert w["held_s"] == pytest.approx(2.0)
    assert w["energy_j"] == pytest.approx(100 * 1 + 200 * 1)
    assert w["engine_active_cycles"] == pytest.approx(1000e6 * 1 + 2000e6 * 1)
    assert led["whole"]["energy_j"] == pytest.approx(600)
    with pytest.raises(gputelemetry.TelemetryError):
        gputelemetry.session_ledger(s, windows={"bad": (5, 5)})


def test_frame_window_moves_the_raw_clock_span_onto_the_sampler_clock(tmp_path):
    m = tmp_path / "measurement.json"
    m.write_text(json.dumps({"frame_range": {"start_frame": 2, "end_frame": 201, "frame_count": 199,
                                             "start_time_monotonic": 10.0, "end_time_monotonic": 14.5,
                                             "duration": 4.5, "fps": 44.2}}))
    w = capture.frame_window(m, raw_minus_mono_ns=500_000_000)
    assert w["host_ns"] == (9_500_000_000, 14_000_000_000) and w["frame_count"] == 199
    assert capture.frame_window(tmp_path / "missing.json", 0) is None


def test_batch_labels_are_deterministic_and_repeat_a_profile_as_an_aa_pair():
    jobs = capture.batch_jobs([Path("capture_trim_trigger_20261025T164251.gfxr")], ["stock", "stock", "stock-wave32"])
    assert [j["label"] for j in jobs] == ["164251-stock-1", "164251-stock-2", "164251-stock-wave32-1"]
    assert capture.batch_jobs([Path("x_20261025T164251.gfxr")], ["stock"], tag="hl")[0]["label"] == "164251-stock-1-hl"


def test_the_batch_resumes_skips_failed_labels_and_stops_on_a_gpu_reset(tmp_path):
    session = type("S", (), {"root": tmp_path})()
    files = [Path("capture_trim_trigger_20261025T000001.gfxr")]
    done = tmp_path / "captures/replay/000001-stock-1"
    done.mkdir(parents=True)
    (done / "replay.json").write_text(json.dumps({"returncode": 0, "gpu_reset": False}))
    ran, sleeps = [], []

    def fake(session, file, profile, label, **kw):
        ran.append(label)
        out = tmp_path / "captures/replay" / label
        out.mkdir(parents=True)
        reset = label.endswith("wave32-1")
        (out / "replay.json").write_text(json.dumps({"returncode": 0, "gpu_reset": reset}))
        if reset:
            raise capture.CaptureError("reset")
        return {"frames": {"fps": 40.0}}

    r = capture.replay_batch(session, files, ["stock", "stock", "stock-wave32", "stock-wave64"],
                             min_free_gb=0, sleep=sleeps.append, run=fake)
    assert ran == ["000001-stock-2", "000001-stock-wave32-1"]          # -1 was done; stops after the reset
    assert [x["state"] for x in r] == ["done", "done", "failed"] and r[2]["gpu_reset"]
    assert sleeps == [60]          # a skipped label costs no cool-down; none after the reset
    again = capture.replay_batch(session, files, ["stock", "stock", "stock-wave32"], min_free_gb=0,
                                 sleep=sleeps.append, run=fake)
    assert [x["state"] for x in again] == ["done", "done", "failed"] and ran == ["000001-stock-2", "000001-stock-wave32-1"]


def test_driver_internal_code_objects_are_set_aside_before_the_join():
    alive = [{"handle": 10, "kind": "graphics", "stages": "pixel+vertex"}]
    gfx = [{"api_stages": "vertex", "ray_tracing": False}, {"api_stages": "pixel", "ray_tracing": False}]
    meta = [{"api_stages": "compute", "ray_tracing": False}]
    j = gfxr_frames.join_rgp(alive, [meta, gfx], ["radv-internal", ""])
    assert j["accepted"] and j["map"] == {10: [1]} and j["internal"] == [0]
    assert not gfxr_frames.join_rgp(alive, [meta, gfx], ["", ""])["accepted"]
    with pytest.raises(gfxr_frames.GfxrFramesError):
        gfxr_frames.join_rgp(alive, [meta, gfx], [""])


def test_a_vertex_shader_merged_into_hull_or_geometry_still_joins():
    alive = [{"handle": 1, "kind": "graphics", "stages": "domain+hull+pixel+vertex"},
             {"handle": 2, "kind": "graphics", "stages": "geometry+pixel+vertex"}]
    tess = [{"api_stages": "hull", "ray_tracing": False}, {"api_stages": "domain", "ray_tracing": False},
            {"api_stages": "pixel", "ray_tracing": False}]
    gs = [{"api_stages": "geometry", "ray_tracing": False}, {"api_stages": "pixel", "ray_tracing": False}]
    assert gfxr_frames.join_rgp(alive, [tess, gs], ["", ""])["accepted"]


def test_vgpr_capacity_follows_the_metrics_staircase():
    from analysis import replay_inventory as ri
    assert ri.vgpr_capacity(96, 32) == 16 and ri.vgpr_capacity(97, 32) == 12
    assert ri.vgpr_capacity(48, 64) == 16 and ri.vgpr_capacity(49, 64) == 12
    assert ri.vgpr_capacity(0, 64) is None and ri.vgpr_capacity(24, 16) is None


def test_gpu_busy_is_the_union_of_submission_intervals():
    from analysis import replay_inventory as ri
    ev = [{"event": "cmdbuf_submit", "gpu_start_ticks": a, "gpu_end_ticks": b} for a, b in ((0, 10), (5, 20), (30, 40))]
    ev.append({"event": "present", "gpu_start_ticks": 0, "gpu_end_ticks": 100})
    assert ri._busy_ns(ev) == 30


def _row(handle, commands, wave, vgpr, total, valu, vopd=0, wait=0, **extra):
    from analysis import replay_inventory as ri
    return {"handle": handle, "pipeline_stages": "pixel+vertex", "hw_stage": "ps", "commands_captured_frames": commands,
            "wave_size": wave, "vgpr_count": vgpr, "vgpr_capacity": ri.vgpr_capacity(vgpr, wave), "lds_size": 0,
            "scratch_bytes_per_wave": 0, "n_total": total, "n_valu": valu, "n_vopd": vopd, "n_s_waitcnt": wait, **extra}


def test_summary_shares_and_comparison_are_command_weighted():
    from analysis import replay_inventory as ri
    a_rows = [_row(1, 30, 64, 40, 100, 60, n_trans=2), _row(2, 10, 64, 40, 50, 20), _row(3, 0, 64, 40, 999, 999)]
    b_rows = [_row(1, 30, 32, 100, 90, 40, vopd=10), _row(2, 10, 64, 40, 50, 20), _row(3, 0, 32, 80, 1, 1)]
    s = ri.summarize(a_rows)
    assert s["pipelines_used_in_captured_frames"] == 2 and s["feature_command_share"]["trans"] == pytest.approx(0.75)
    caps = [{"replay_frame": 41, "gpu_busy_ms": 4.0}]
    def rec(e):
        return {"ledger": {"windows": {"frames": {"held_s": 4.0, "engine_active_cycles": e,
                                                 "energy_j": 10.0, "dram_bytes": 1.0}}},
                "frames": {"fps": 40}}
    cmp = ri.compare({"rows": a_rows, "captures": caps}, {"rows": b_rows, "captures": [{"replay_frame": 41, "gpu_busy_ms": 5.0}]},
                     rec(100.0), rec(110.0))
    assert cmp["pipelines_compared"] == 2                          # handle 3 never ran
    assert cmp["command_weighted_ratio"]["instructions"] == pytest.approx((30 * 90 + 10 * 50) / (30 * 100 + 10 * 50))
    assert cmp["command_weighted_ratio"]["valu_slots"] == pytest.approx((30 * 60 + 10 * 20) / (30 * 60 + 10 * 20))
    assert cmp["wave_changed_commands"] == pytest.approx(0.75) and cmp["capacity_lower_commands"] == pytest.approx(0.75)
    assert cmp["frames"][0]["ratio"] == pytest.approx(1.25) and cmp["frame_window_ratio"]["engine_active_cycles"] == pytest.approx(1.1)
    with pytest.raises(ri.InventoryError, match="no RGP capture pair"):
        ri.compare({"rows": a_rows, "captures": caps}, {"rows": b_rows, "captures": [{"replay_frame": 81, "gpu_busy_ms": 1}]},
                   rec(1), rec(1))
    two = [{"replay_frame": 41, "gpu_busy_ms": 4.0}, {"replay_frame": 120, "gpu_busy_ms": 4.0}]
    mixed = ri.compare({"rows": a_rows, "captures": two},
                       {"rows": b_rows, "captures": [{"replay_frame": 41, "gpu_busy_ms": 5.0}, {"replay_frame": 122, "gpu_busy_ms": 9.0}]},
                       rec(1), rec(1))
    assert mixed["frames"][1]["ratio"] is None and mixed["busy_ratio_same_frames"] == pytest.approx(1.25)
    near = ri.compare({"rows": a_rows, "captures": caps}, {"rows": b_rows, "captures": [{"replay_frame": 42, "gpu_busy_ms": 5.0}]},
                      rec(1), rec(1))
    assert not near["frames"][0]["same_frame"] and near["busy_ratio_same_frames"] is None


class _FakeSession:
    def __init__(self, root):
        self.root = root
        self.steps = []

    def subdir(self, name):
        return self.root / name

    def record_step(self, step, argv, returncode, **extra):
        self.steps.append({"step": step, "returncode": returncode, **extra})


def test_stream_recorded_hashes_stdout_and_kills_a_writer_the_reader_abandons(tmp_path):
    import sys

    from core import provenance
    s = _FakeSession(tmp_path)
    with provenance.stream_recorded(s, "count", [sys.executable, "-c", "print('a'); print('b')"]) as out:
        assert [line.strip() for line in out] == ["a", "b"]
    assert s.steps[-1]["returncode"] == 0 and s.steps[-1]["stdout_bytes"] == 4
    # A writer far larger than the pipe: the reader raises after one line.
    big = [sys.executable, "-c", "import sys\nfor i in range(10**7): sys.stdout.write('x'*100+'\\n')"]
    with pytest.raises(ValueError):
        with provenance.stream_recorded(s, "big", big) as out:
            next(out)
            raise ValueError("parser failed")
    assert s.steps[-1]["step"] == "big" and s.steps[-1]["returncode"] != 0
    import subprocess
    with pytest.raises(subprocess.CalledProcessError):
        with provenance.stream_recorded(s, "fail", [sys.executable, "-c", "raise SystemExit(4)"]) as out:
            list(out)
