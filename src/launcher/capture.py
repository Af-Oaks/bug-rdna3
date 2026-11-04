"""Capture overlays for a game launch: RGP (option C) and GFXReconstruct (option B).

Why (2026-10-25, user goal "prepare both options"): the AC6 real-workload
question needs the game's own frames, not a kernel shaped like them. Both
overlays are extra environment merged over the compiler profile by `tcc bench
run --capture rgp|gfxr` (launcher.arm applies `extra_env` last), so the profile's
compiler knobs still apply to the game:

* rgp: RADV's thread-trace layer. The telemetry Mesa build (build/install_perf,
  same pinned commit, patches in the query and capture paths only) writes each
  capture to <session>/captures/rgp via its AC_RGP_OUTPUT_DIR patch, because a
  game inside pressure-vessel may not share /tmp. A capture is taken at the next
  present after the trigger file appears, and bin/tcc-mark.sh (the hotkey)
  creates it, so a capture is of the scene on screen when the key was pressed,
  not of frame N. Mesa's own X11 hotkey F1 is also live while tracing.
* gfxr: the GFXReconstruct layer from build/install_gfxr. Capture starts on the
  layer's hotkey (F10 by default) and records `frames` frames. vkd3d-proton is
  told not to use descriptor buffers or heaps (VKD3D_DISABLE_EXTENSIONS), which
  GFXReconstruct cannot capture (issue #917); that is a different binding model,
  so replayed code is compared with itself, not with the corpus statistics.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from core import paths, util
from core.errors import TccError

KINDS = ("rgp", "gfxr", "combo")
GFXR_TRIGGER_KEY = "F10"
GFXR_FRAMES_DEFAULT = 30
COMBO_FRAMES_DEFAULT, COMBO_RGP_EVERY_DEFAULT = 200, 40


class CaptureError(TccError):
    pass


def capture_dir() -> Path:
    """Where the hotkey script writes: $HOME, which pressure-vessel shares."""
    return Path.home() / ".tcc" / "capture"


def trigger_path() -> Path:
    return capture_dir() / "rgp.trigger"


def gfxr_trigger_path() -> Path:
    """Created by the same hotkey press; the patched GFXReconstruct layer
    (scripts/gfxr-patches/0001) deletes it and starts a capture."""
    return capture_dir() / "gfxr.trigger"


def marks_path() -> Path:
    return capture_dir() / "marks.log"


def _perf_icd() -> Path:
    found = sorted((paths.repo_root() / "build/install_perf/share/vulkan/icd.d").glob("radeon_icd.*.json"))
    if not found:
        raise CaptureError("no telemetry Mesa build; run `bash scripts/build_mesa_perf.sh`")
    return found[0]


def _gfxr_build() -> dict:
    record = paths.repo_root() / "build/install_gfxr/BUILD.json"
    if not record.is_file():
        raise CaptureError("no GFXReconstruct build; run `bash scripts/build_gfxreconstruct.sh`")
    return json.loads(record.read_text(encoding="utf-8"))


def container_driver_env(profile_driver: str) -> dict[str, str]:
    """The ICD a Proton game must use for a `stock` profile.

    build/install links libLLVM.so.18.1, which Steam's pressure-vessel does not
    provide; the loader then finds no driver and the game cannot start (seen with
    the runtime's vulkaninfo, 2026-10-25). build/install_perf links the host's
    LLVM 21, which pressure-vessel imports with the system Mesa, and emits
    identical code: all 17,627 armoredcore6 stage statistics and ACO code hashes
    match under stock and stock-wave32 (data/analysis/icd_identity/ac6-20261025.json).
    """
    if profile_driver == "stock":
        return {"VK_ICD_FILENAMES": str(_perf_icd())}
    if profile_driver == "custom":
        raise CaptureError("the custom driver has not been checked inside pressure-vessel")
    return {}


def _rgp_env(out: Path) -> dict[str, str]:
    return {"VK_ICD_FILENAMES": str(_perf_icd()), "MESA_VK_TRACE": "rgp",
            "MESA_VK_TRACE_TRIGGER": str(trigger_path()), "AC_RGP_OUTPUT_DIR": str(out)}


def _gfxr_env(out: Path, frames: int) -> dict[str, str]:
    if not 1 <= frames <= 3600:
        raise CaptureError("gfxr frames must be 1..3600")
    build = _gfxr_build()
    # The F10 hotkey also stays armed: it keeps the layer in trigger mode and is a
    # fallback when the desktop shortcut is unavailable.
    return {"VK_LAYER_PATH": build["layer_dir"], "VK_INSTANCE_LAYERS": "VK_LAYER_LUNARG_gfxreconstruct",
            "GFXRECON_CAPTURE_FILE": str(out / "capture.gfxr"), "GFXRECON_CAPTURE_FILE_TIMESTAMP": "true",
            "GFXRECON_CAPTURE_TRIGGER": GFXR_TRIGGER_KEY, "GFXRECON_CAPTURE_TRIGGER_FILE": str(gfxr_trigger_path()),
            "GFXRECON_CAPTURE_TRIGGER_FRAMES": str(frames), "GFXRECON_LOG_FILE": str(out / "gfxr.log"),
            "GFXRECON_LOG_LEVEL": "info",
            "VKD3D_DISABLE_EXTENSIONS": "VK_EXT_descriptor_buffer,VK_EXT_descriptor_heap"}


def _nodxr_env() -> dict[str, str]:
    """Opt-in (`--no-dxr`): hide D3D12 ray tracing from the game.

    The first AC6 recording (2026-10-25 16:18) replayed only up to its ray-tracing
    pipelines, which RADV rejects with VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS when
    the replayer passes the captured shader-group handles. Forcing nodxr, though,
    was followed by AC6 closing in its menu after ~2.5 min (16:31, cause not
    logged), so the default is to turn ray tracing off in the game's own settings
    and keep DXR available."""
    return {"VKD3D_CONFIG": "nodxr"}


def _proton_log_env(session_root: Path) -> dict[str, str]:
    """Proton's log for a capture launch, so a crash leaves evidence in the session."""
    logs = Path(session_root) / "logs"
    util.ensure_dir(logs)
    return {"PROTON_LOG": "1", "PROTON_LOG_DIR": str(logs)}


def capture_env(kind: str, session_root: Path, frames: int = GFXR_FRAMES_DEFAULT,
                rgp_every: int = COMBO_RGP_EVERY_DEFAULT, no_dxr: bool = False) -> dict[str, str]:
    """The overlay for one launch, with its output directories created.

    combo (the user's design, 2026-10-25): one hotkey press starts a GFXReconstruct
    capture of `frames` frames and, in the same frames, an RGP burst every
    `rgp_every` frames (patched Mesa MESA_VK_TRACE_BURST). The replayable capture
    gives every profile the same frames; the live RGP captures are reference
    points inside it, linked by frame number in the run's manifest.
    """
    if kind not in KINDS:
        raise CaptureError(f"capture must be one of {KINDS}")
    out = Path(session_root) / "captures" / kind
    util.ensure_dir(out)
    util.ensure_dir(capture_dir())
    # A trigger left from an earlier press would fire on the first frame.
    trigger_path().unlink(missing_ok=True)
    gfxr_trigger_path().unlink(missing_ok=True)
    extra = {**_proton_log_env(session_root), **(_nodxr_env() if no_dxr else {})}
    if kind == "rgp":
        return {**_rgp_env(out), **extra}
    if kind == "gfxr":
        return {**_gfxr_env(out, frames), **extra}
    if not 1 <= rgp_every <= frames:
        raise CaptureError("rgp_every must be 1..frames")
    util.ensure_dir(out / "rgp")
    util.ensure_dir(out / "gfxr")
    return {**_gfxr_env(out / "gfxr", frames), **_rgp_env(out / "rgp"),
            "MESA_VK_TRACE_BURST": f"{frames}:{rgp_every}", **extra}


def read_marks(since_ns: int, until_ns: int, path: Path | None = None) -> list[dict]:
    """Hotkey presses (epoch ns) inside a window, as written by bin/tcc-mark.sh."""
    p = path or marks_path()
    out = []
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) != 4 or not parts[0].isdigit():
            continue
        ns = int(parts[0])
        if since_ns <= ns <= until_ns:
            out.append({"epoch_ns": ns, "session": parts[1], "profile": parts[2], "kind": parts[3]})
    return out


def read_trace_frames(path: Path) -> list[dict]:
    """The patched Mesa's capture requests: present index, burst offset, epoch ns."""
    out = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 6 and parts[0] == "present" and parts[2] == "burst_offset" and parts[4] == "epoch_ns":
                out.append({"present": int(parts[1]), "burst_offset": int(parts[3]), "epoch_ns": int(parts[5])})
    return out


def read_gfxr_starts(log: Path) -> list[int]:
    """Boundaries at which the patched layer saw its trigger file (gfxr.log)."""
    out = []
    if log.is_file():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if "Capture trigger file seen at boundary" in line:
                out.append(int(line.rsplit(" ", 1)[1]))
    return out


def link(rgp_files: list[Path], requests: list[dict], gfxr_starts: list[int]) -> list[dict]:
    """Pair each RGP capture with its request and the GFXReconstruct capture it falls in.

    RGP files are numbered in request order (patch 0003's sequence number), so the
    i-th file answers the i-th request. A new burst starts wherever the offset
    does not increase (the first offset is the interval, not 0); the k-th burst
    belongs to the k-th GFXReconstruct start. `replay_frame` is the
    frame of that capture to replay for the same scene: offset + 1, since a
    trimmed capture's frames count from 1. `present_minus_boundary` shows how the
    two tools' frame counters line up (measured, not assumed).
    """
    linked, burst, previous = [], -1, None
    for i, req in enumerate(requests):
        if previous is None or req["burst_offset"] <= previous:
            burst += 1
        previous = req["burst_offset"]
        start = gfxr_starts[burst] if 0 <= burst < len(gfxr_starts) else None
        linked.append({"rgp_file": str(rgp_files[i]) if i < len(rgp_files) else None,
                       "present": req["present"], "burst": burst, "burst_offset": req["burst_offset"],
                       "gfxr_start_boundary": start,
                       "present_minus_boundary": (req["present"] - req["burst_offset"] - start)
                       if start is not None else None,
                       "replay_frame": req["burst_offset"] + 1})
    return linked


def collect(kind: str, session_root: Path, since_ns: int, until_ns: int) -> dict:
    """What one launch produced: capture files, marks pressed and, for combo, the links."""
    out = Path(session_root) / "captures" / kind
    fresh = lambda pattern, d=out: sorted(p for p in d.rglob(pattern) if p.stat().st_mtime_ns >= since_ns)  # noqa: E731
    rgp, gfxr = fresh("*.rgp"), fresh("*.gfxr")
    manifest = {"kind": kind, "window_epoch_ns": [since_ns, until_ns],
                "files": [{"path": str(p), "bytes": p.stat().st_size} for p in rgp + gfxr],
                "marks": read_marks(since_ns, until_ns)}
    if kind == "combo":
        requests = [r for r in read_trace_frames(out / "rgp" / "trace_frames.log") if r["epoch_ns"] >= since_ns]
        manifest["links"] = link(rgp, requests, read_gfxr_starts(out / "gfxr" / "gfxr.log"))
    util.write_json(out / f"manifest.{since_ns}.json", manifest)
    return manifest


def _read_bmp(path: Path):
    """Pixels of an uncompressed 24/32-bit BMP as a numpy array (rows top-down, BGR[A])."""
    import struct

    import numpy as np
    data = path.read_bytes()
    if data[:2] != b"BM":
        raise CaptureError(f"{path} is not a BMP")
    offset = struct.unpack_from("<I", data, 10)[0]
    width, height = struct.unpack_from("<ii", data, 18)
    bpp, compression = struct.unpack_from("<HI", data, 28)
    if compression not in (0, 3) or bpp not in (24, 32):
        raise CaptureError(f"{path}: unsupported BMP ({bpp} bpp, compression {compression})")
    stride = (width * bpp // 8 + 3) & ~3
    rows = np.frombuffer(data, dtype=np.uint8, count=stride * abs(height), offset=offset)
    rows = rows.reshape(abs(height), stride)[:, : width * bpp // 8].reshape(abs(height), width, bpp // 8)
    return rows[::-1] if height > 0 else rows


def compare_screenshots(dir_a: Path, dir_b: Path) -> dict:
    """Per-frame pixel agreement of two replays' screenshots (matched by file name).

    Identical replays of one capture under one profile should agree exactly (the
    determinism check). Across compiler profiles a small difference is legal:
    wave32 and wave64 may order subgroup reductions differently, so the result is
    reported as the share of pixels that differ and the largest channel delta,
    not as a hash.
    """
    import numpy as np
    out = []
    for a in sorted(Path(dir_a).glob("*.bmp")):
        b = Path(dir_b) / a.name
        if not b.is_file():
            out.append({"frame_file": a.name, "status": "missing in second replay"})
            continue
        pa, pb = _read_bmp(a), _read_bmp(b)
        if pa.shape != pb.shape:
            out.append({"frame_file": a.name, "status": f"size differs {pa.shape} vs {pb.shape}"})
            continue
        diff = np.abs(pa.astype(np.int16) - pb.astype(np.int16))
        out.append({"frame_file": a.name, "status": "compared",
                    "pixels_differing": float((diff.max(axis=2) > 0).mean()),
                    "max_channel_delta": int(diff.max())})
    compared = [r for r in out if r["status"] == "compared"]
    return {"frames": out, "compared": len(compared),
            "identical": bool(compared) and all(r["pixels_differing"] == 0 for r in compared)}


def replay_env(profile_name: str, session_root: Path, out: Path, rgp_frame: int | None = None,
               rgp_every: int | None = None, rgp_frames: int | None = None) -> dict[str, str]:
    """The environment of one replay: the profile, shader cache off, and RGP requests."""
    from core import config
    profile = config.load_profile_config(profile_name)
    env = config.profile_env(profile, session_root, force_nocache=True)
    # The replay must run the driver configuration the game ran under the capture
    # overlay: the same build and RGP tracing armed. With the stock ICD (no tracer)
    # AC6's ray-tracing pipeline failed with VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS
    # (2026-10-25); with the perf ICD and MESA_VK_TRACE=rgp all 200 frames replayed,
    # under stock and stock-wave32. Without a trigger or frame the armed tracer
    # writes nothing.
    if profile.driver == "stock":
        env["VK_ICD_FILENAMES"] = str(_perf_icd())
    env.update({"MESA_VK_TRACE": "rgp", "AC_RGP_OUTPUT_DIR": str(out)})
    # Presents go to a Mesa headless swapchain: the replay window never waits on the
    # compositor. 2026-10-25: with the display blanked, one replay ran at 1.01 fps
    # (FIFO paced at ~1 Hz) and the next at 48 fps, so a window-backed swapchain made
    # the frame timing depend on the desktop. Present calls still pass through Mesa's
    # WSI, so the frame counter and the RGP frame/burst triggers keep working.
    env["MESA_VK_WSI_HEADLESS_SWAPCHAIN"] = "true"
    if rgp_frame is not None or rgp_every is not None:
        # A capture requested at replay present r covers replay frame r + 2 (presents
        # count from 0; the capture runs to the next present), measured 2026-10-25.
        # So replay frame f needs present f - 2, and the combo burst's live offsets
        # k = every, 2*every, ... (replay frames k + 1, see link()) need presents
        # every-1, 2*every-1, ...: a burst started at present every-1 with offsets
        # 0, every, ... below frames-every. Mesa's frame trigger compares
        # MESA_VK_TRACE_FRAME with the counter after its increment, so it fires at
        # present N-1 (measured: N=39 started the burst at present 38).
        env["VK_ICD_FILENAMES"] = str(_perf_icd())
        if rgp_every is not None:
            every, frames = int(rgp_every), int(rgp_frames or COMBO_FRAMES_DEFAULT)
            env["MESA_VK_TRACE_FRAME"] = str(every)
            env["MESA_VK_TRACE_BURST"] = f"{frames - every}:{every}:0"
        else:
            if int(rgp_frame) < 2:
                raise CaptureError("replay frame 1 restores the capture's state; RGP can capture frames >= 2")
            env["MESA_VK_TRACE_FRAME"] = str(int(rgp_frame) - 1)
    return env


def frame_window(measurement: Path, raw_minus_mono_ns: int) -> dict | None:
    """The replay's measured frame span from gfxrecon's measurement file, on the host clock
    the telemetry sampler uses (CLOCK_MONOTONIC). `raw_minus_mono_ns` is the offset between
    the two clocks read just before the replay; they drift apart by NTP slew, ppm-scale."""
    if not measurement.is_file():
        return None
    fr = json.loads(measurement.read_text(encoding="utf-8"))["frame_range"]
    start = int(fr["start_time_monotonic"] * 1e9) - raw_minus_mono_ns
    end = int(fr["end_time_monotonic"] * 1e9) - raw_minus_mono_ns
    return {"start_frame": fr["start_frame"], "end_frame": fr["end_frame"], "frame_count": fr["frame_count"],
            "duration_s": fr["duration"], "fps": fr["fps"], "host_ns": (start, end),
            "frame_durations": fr.get("frame_durations", [])}


def replay(session, capture_file: Path, profile_name: str, label: str, rgp_frame: int | None = None,
           loop_frame: int | None = None, loop_count: int | None = None, timeout_s: float = 1800,
           rgp_every: int | None = None, rgp_frames: int | None = None,
           screenshots: str | None = None, layer: dict | None = None) -> dict:
    """Replay one GFXReconstruct capture under a compiler profile, with telemetry.

    The profile's environment comes from config.profile_env with the shader cache
    off, so every pipeline is compiled by that profile in that replay, on the
    driver configuration the capture ran under (perf ICD for stock, RGP tracer
    armed). Every frame
    is screenshotted (compare_screenshots), the gpu_metrics table is sampled for
    the whole replay (gputelemetry.session_ledger) and, with `rgp_frame`, RADV
    writes an RGP capture of that replay frame through the telemetry Mesa build.
    `layer` ({"mode", "frames", "amplify"}) loads VK_LAYER_TCC_drawtime (launcher.drawlayer):
    per-draw timestamps and pipeline statistics into `<out>/drawtime/`.
    """
    from core import gpuguard, gputelemetry, provenance
    build = _gfxr_build()
    capture_file = Path(capture_file)
    if not capture_file.is_file():
        raise CaptureError(f"no capture file {capture_file}")
    out = Path(session.root) / "captures" / "replay" / label
    if out.exists():
        raise CaptureError(f"refusing to reuse {out}")
    shots = out / "screenshots"
    util.ensure_dir(shots)
    env = replay_env(profile_name, session.root, out, rgp_frame, rgp_every, rgp_frames)
    layer_record = None
    if layer is not None:
        from launcher import drawlayer
        if layer.get("counters") is not None:
            # RADV disables VK_KHR_performance_query while RGP tracing is armed (radv_perf_query_supported:
            # SQTT/SPM share the counter registers), so a counter replay runs without the RGP tracer.
            for k in ("MESA_VK_TRACE", "MESA_VK_TRACE_FRAME", "MESA_VK_TRACE_BURST", "AC_RGP_OUTPUT_DIR"):
                env.pop(k, None)
        env.update(drawlayer.env(out / "drawtime", base_radv_debug=env.get("RADV_DEBUG"), **layer))
        build_rec = drawlayer.build_record()
        layer_record = {**layer, "library_sha256": build_rec["artifacts"]["libVkLayer_tcc_drawtime.so"],
                        "radv_debug": env.get("RADV_DEBUG")}
    # A real game frame at 2560x1440 is ~15 MB as BMP; `screenshots` ("1,41,81")
    # limits them to the frames being compared (AC6, 2026-10-25: 200 frames = 3 GB).
    # --opcd: the game's recorded pipeline-cache blobs are ignored; every replay
    # compiles fresh anyway (shader cache off), so this only removes a dependency.
    # The measurement file gives the frame loop's start and end on CLOCK_MONOTONIC_RAW
    # (fps_info.cpp); the ledger's "frames" window is that span, without the ~37 s of
    # state load and pipeline compilation (AC6, 2026-10-25) that dominate the whole
    # run. --flush-measurement-range drains the GPU at both ends, so the span holds
    # the frames' GPU work and nothing queued before it.
    measurement = out / "measurement.json"
    argv = [build["replay"], "--opcd",
            *(["--screenshots", screenshots] if screenshots else ["--screenshot-all"]),
            "--screenshot-dir", str(shots), "--measurement-file", str(measurement),
            # gfxrecon writes the file only with an explicit range; the end is clamped
            # to the last frame, so this is "every frame after the loading frame".
            "--measurement-frame-range", "1-1000000", "--flush-measurement-range"]
    if loop_frame is not None:
        argv += ["--loop-frame", str(int(loop_frame)), "--loop-count", str(int(loop_count or 2))]
    argv.append(str(capture_file))
    mark = gpuguard.dmesg_mark()
    raw_minus_mono = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - time.monotonic_ns()
    with gputelemetry.Sampler(out / "telemetry.csv", interval_s=0.01) as sampler:
        result = provenance.run_recorded(session, f"gfxr_replay_{label}", argv, env=env, timeout=timeout_s)
    reset, excerpt = gpuguard.scan_for_reset(mark)
    frames = frame_window(measurement, raw_minus_mono)
    ledger = (gputelemetry.session_ledger(sampler.samples, windows={"frames": frames["host_ns"]} if frames else None)
              if len(sampler.samples) >= 2 else None)
    record = {"capture": str(capture_file), "profile": profile_name, "label": label, "argv": argv,
              "returncode": result.returncode, "gpu_reset": reset, "reset_excerpt": excerpt,
              "rgp_frame": rgp_frame, "rgp_every": rgp_every,
              "rgp_requests": [{**r, "replay_frame": r["present"] + 2}
                               for r in read_trace_frames(out / "trace_frames.log")], "screenshots": len(list(shots.glob("*.bmp"))),
              "rgp_files": [str(p) for p in sorted(out.glob("*.rgp"))],
              "replay_build": {k: build[k] for k in ("commit", "replay_sha256")}, "frames": frames,
              "ledger": ledger, "layer": layer_record}
    util.write_json(out / "replay.json", record)
    isa_dir = out / "drawtime" / "isa"
    if isa_dir.is_dir():
        # Thousands of per-executable ISA files: one manifest artifact, not one entry each.
        util.write_json(out / "drawtime" / "isa_manifest.json",
                        {p.name: provenance.sha256_file(p) for p in sorted(isa_dir.iterdir()) if p.is_file()})
    with session.deferred_saves():                 # one registry write for the whole replay
        for p in sorted(out.rglob("*")):
            if p.is_file() and p.parent != isa_dir:
                session.record_artifact(p, kind="gfxr_replay", producer="launcher.capture.replay")
    if reset or result.returncode:
        raise CaptureError(f"replay {label} failed (rc={result.returncode}, reset={reset}); see {out}")
    return record


def batch_jobs(capture_files: list[Path], profiles: list[str], tag: str = "") -> list[dict]:
    """Deterministic labels, so a rerun of the same batch finds its finished jobs:
    `<scene>-<profile>-<n>`, scene = the recording's trigger time (HHMMSS), n = the
    profile's repeat number within `profiles` (stock,stock gives -1 and -2: the A/A pair).
    A `tag` suffix separates batches run under a changed replay configuration (the
    untagged 164251-stock-1/-2 predate the headless swapchain; -2 ran at 1 fps)."""
    jobs = []
    for f in capture_files:
        scene = Path(f).stem.rsplit("T", 1)[-1] if "T" in Path(f).stem else Path(f).stem
        seen: dict[str, int] = {}
        for profile in profiles:
            seen[profile] = seen.get(profile, 0) + 1
            jobs.append({"file": str(f), "scene": scene, "profile": profile,
                         "label": f"{scene}-{profile}-{seen[profile]}" + (f"-{tag}" if tag else "")})
    return jobs


def job_state(session_root: Path, label: str) -> str:
    """done (clean record), failed (record with rc/reset), partial (dir without record), todo."""
    out = Path(session_root) / "captures" / "replay" / label
    rec = out / "replay.json"
    if rec.is_file():
        r = json.loads(rec.read_text(encoding="utf-8"))
        return "done" if r.get("returncode") == 0 and not r.get("gpu_reset") else "failed"
    return "partial" if out.exists() else "todo"


def replay_batch(session, capture_files: list[Path], profiles: list[str], rgp_every: int | None = 40,
                 screenshots: str | None = "1,41,81,121,161,200", cooldown_s: float = 60,
                 min_free_gb: float | None = None, sleep=time.sleep, run=None, tag: str = "") -> list[dict]:
    """Replay every recording under every profile, one at a time, resumable.

    Finished labels are skipped, so the same command resumes after a killed shell
    or a desktop crash. A failed or partial label is left as evidence and not
    retried. A GPU reset stops the batch (2026-10-25: one sdma0 reset ended the
    desktop session and the queued replay failed with SURFACE_LOST). Between
    replays the GPU idles `cooldown_s`, and the batch stops before a replay that
    would start with less than `min_free_gb` free.
    """
    import shutil

    from core import config
    run = run or replay
    if min_free_gb is None:
        min_free_gb = config.load_tcc_config().defaults.min_free_disk_gb
    results = []
    jobs = batch_jobs(capture_files, profiles, tag)
    for i, job in enumerate(jobs):
        state = job_state(session.root, job["label"])
        if state != "todo":
            results.append({**job, "state": state, "ran": False})
            print(f"[{i + 1}/{len(jobs)}] {job['label']}: {state}, skipped", flush=True)
            continue
        free_gb = shutil.disk_usage(session.root).free / 1e9
        if free_gb < min_free_gb + 1:
            results.append({**job, "state": "todo", "ran": False, "stopped": f"{free_gb:.0f} GB free"})
            print(f"stopping: {free_gb:.0f} GB free, need {min_free_gb} + 1", flush=True)
            break
        print(f"[{i + 1}/{len(jobs)}] {job['label']}: replaying {Path(job['file']).name}", flush=True)
        try:
            rec = run(session, Path(job["file"]), job["profile"], job["label"], rgp_every=rgp_every,
                      screenshots=screenshots)
            results.append({**job, "state": "done", "ran": True, "fps": (rec.get("frames") or {}).get("fps")})
        except CaptureError as exc:
            state = job_state(session.root, job["label"])
            reset = False
            rec_path = Path(session.root) / "captures" / "replay" / job["label"] / "replay.json"
            if rec_path.is_file():
                reset = bool(json.loads(rec_path.read_text(encoding="utf-8")).get("gpu_reset"))
            results.append({**job, "state": state, "ran": True, "error": str(exc), "gpu_reset": reset})
            print(f"  failed: {exc}", flush=True)
            if reset:
                print("stopping: GPU reset; check `journalctl -k -b` before rerunning", flush=True)
                break
        if i + 1 < len(jobs):
            sleep(cooldown_s)
    return results


def games_status(min_scenes: int = 3) -> list[dict]:
    """Per configured game: can it be captured now, and how many scenes are recorded and replayed.

    A scene is one combo recording (`captures/combo/gfxr/*.gfxr`) in any of the
    game's sessions; a replay is a `captures/replay/<label>/replay.json` that
    exited cleanly without a GPU reset. `min_scenes` is the user's target
    (2026-10-25: at least three combo scenes per game).
    """
    from core import config
    from launcher import steam
    rows = []
    for slug in config.list_games():
        g = config.load_game_config(slug)
        appid = g.game.appid
        steam_game = g.game.kind == "steam" and appid is not None
        sessions = paths.data_dir() / "sessions" / slug
        scenes = sorted(sessions.glob("*/captures/combo/gfxr/*.gfxr"))
        clean = 0
        for rec in sessions.glob("*/captures/replay/*/replay.json"):
            r = json.loads(rec.read_text(encoding="utf-8"))
            clean += r.get("returncode") == 0 and not r.get("gpu_reset")
        rows.append({"game": slug, "api": g.game.api,
                     "installed": bool(steam_game and steam.find_app_library(appid)),
                     "wrapper": bool(steam_game and steam.wrapper_set(appid)),
                     "policy": g.capture.policy, "anticheat": g.capture.anticheat,
                     "scenes": len(scenes), "clean_replays": clean,
                     "needs_scenes": max(0, min_scenes - len(scenes))})
    return rows

