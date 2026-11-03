"""Capture overlays (options B and C), the mark hotkey script and screenshot comparison."""

import json
import os
import struct
import subprocess
import time
from pathlib import Path

import pytest

from launcher import capture

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def fake_builds(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    icd = root / "build/install_perf/share/vulkan/icd.d"
    icd.mkdir(parents=True)
    (icd / "radeon_icd.x86_64.json").write_text("{}")
    gfxr = root / "build/install_gfxr"
    gfxr.mkdir(parents=True)
    (gfxr / "BUILD.json").write_text(json.dumps({"layer_dir": "/layers", "replay": "/bin/replay",
                                                 "commit": "c", "replay_sha256": "s"}))
    monkeypatch.setattr(capture.paths, "repo_root", lambda: root)
    monkeypatch.setattr(capture.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return root


def test_rgp_overlay_uses_the_container_safe_driver_and_clears_a_stale_trigger(fake_builds, tmp_path):
    capture.capture_dir().mkdir(parents=True)
    capture.trigger_path().write_text("")
    env = capture.capture_env("rgp", tmp_path / "session")
    assert env["MESA_VK_TRACE"] == "rgp"
    assert env["VK_ICD_FILENAMES"].endswith("install_perf/share/vulkan/icd.d/radeon_icd.x86_64.json")
    assert env["MESA_VK_TRACE_TRIGGER"] == str(capture.trigger_path())
    assert env["AC_RGP_OUTPUT_DIR"] == str(tmp_path / "session/captures/rgp")
    assert not capture.trigger_path().exists()


def test_gfxr_overlay_starts_on_the_hotkey_and_disables_vkd3d_descriptor_buffers(fake_builds, tmp_path):
    env = capture.capture_env("gfxr", tmp_path / "session", frames=45)
    assert env["VK_INSTANCE_LAYERS"] == "VK_LAYER_LUNARG_gfxreconstruct"
    assert env["VK_LAYER_PATH"] == "/layers"
    assert env["GFXRECON_CAPTURE_TRIGGER"] == "F10" and env["GFXRECON_CAPTURE_TRIGGER_FRAMES"] == "45"
    assert "VK_EXT_descriptor_buffer" in env["VKD3D_DISABLE_EXTENSIONS"]
    assert "VKD3D_CONFIG" not in env           # nodxr is opt-in (AC6 closed in its menu with it)
    assert env["PROTON_LOG"] == "1" and env["PROTON_LOG_DIR"].endswith("session/logs")
    assert capture.capture_env("gfxr", tmp_path / "session", no_dxr=True)["VKD3D_CONFIG"] == "nodxr"
    with pytest.raises(capture.CaptureError):
        capture.capture_env("gfxr", tmp_path / "session", frames=0)
    with pytest.raises(capture.CaptureError):
        capture.capture_env("renderdoc", tmp_path / "session")


def test_stock_profiles_get_the_perf_icd_inside_steam_and_custom_is_refused(fake_builds):
    assert capture.container_driver_env("stock")["VK_ICD_FILENAMES"].endswith("radeon_icd.x86_64.json")
    assert capture.container_driver_env("system") == {}
    with pytest.raises(capture.CaptureError, match="pressure-vessel"):
        capture.container_driver_env("custom")


def test_marks_inside_the_window_are_read_and_malformed_lines_skipped(tmp_path):
    log = tmp_path / "marks.log"
    log.write_text("100 s1 stock rgp\nbad line\n200 s1 stock rgp\n300 - - gfxr\n")
    marks = capture.read_marks(150, 300, log)
    assert [m["epoch_ns"] for m in marks] == [200, 300]
    assert marks[1]["session"] == "-" and marks[1]["kind"] == "gfxr"


def _bmp(path: Path, pixels: list[list[tuple[int, int, int]]]) -> None:
    h, w = len(pixels), len(pixels[0])
    stride = (w * 3 + 3) & ~3
    body = b"".join(bytes(c for px in row for c in px) + b"\0" * (stride - 3 * w) for row in reversed(pixels))
    header = struct.pack("<2sIHHI", b"BM", 54 + len(body), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(body), 0, 0, 0, 0)
    path.write_bytes(header + info + body)


def test_screenshot_comparison_reports_identity_and_the_share_of_changed_pixels(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    img = [[(0, 0, 0), (10, 20, 30)], [(1, 2, 3), (4, 5, 6)]]
    _bmp(a / "f1.bmp", img)
    _bmp(b / "f1.bmp", img)
    assert capture.compare_screenshots(a, b)["identical"]
    img2 = [row[:] for row in img]
    img2[0][1] = (10, 20, 40)
    _bmp(b / "f1.bmp", img2)
    r = capture.compare_screenshots(a, b)
    assert not r["identical"]
    assert r["frames"][0]["pixels_differing"] == pytest.approx(0.25)
    assert r["frames"][0]["max_channel_delta"] == 10


def test_the_mark_script_creates_the_trigger_and_ignores_an_expired_armed_profile(tmp_path):
    home = tmp_path / "home"
    (home / ".tcc").mkdir(parents=True)
    (home / ".tcc/armed.env.used").write_text(
        f"TCC_SESSION=old\nTCC_PROFILE=stock\nTCC_EXPIRES_EPOCH={int(time.time()) - 60}\n")
    env = {**os.environ, "HOME": str(home), "PATH": "/usr/bin:/bin", "TCC_MARK_QUIET": "1"}
    subprocess.run(["sh", str(REPO / "bin/tcc-mark.sh"), "rgp"], env=env, check=True, timeout=20)
    assert (home / ".tcc/capture/rgp.trigger").exists()
    line = (home / ".tcc/capture/marks.log").read_text().split()
    assert line[1:] == ["-", "-", "rgp"] and line[0].isdigit()
    (home / ".tcc/armed.env.used").write_text(
        f"TCC_SESSION=now\nTCC_PROFILE=stock-wave32\nTCC_EXPIRES_EPOCH={int(time.time()) + 600}\n")
    subprocess.run(["sh", str(REPO / "bin/tcc-mark.sh"), "gfxr"], env=env, check=True, timeout=20)
    assert (home / ".tcc/capture/marks.log").read_text().splitlines()[-1].split()[1:] == [
        "now", "stock-wave32", "gfxr"]


def test_combo_overlay_records_frames_and_bursts_rgp_inside_them(fake_builds, tmp_path):
    capture.capture_dir().mkdir(parents=True)
    capture.gfxr_trigger_path().write_text("")
    env = capture.capture_env("combo", tmp_path / "s", frames=200, rgp_every=40)
    assert env["MESA_VK_TRACE_BURST"] == "200:40"
    assert env["GFXRECON_CAPTURE_TRIGGER_FRAMES"] == "200"
    assert env["GFXRECON_CAPTURE_TRIGGER_FILE"] == str(capture.gfxr_trigger_path())
    assert env["MESA_VK_TRACE_TRIGGER"] == str(capture.trigger_path())
    assert env["AC_RGP_OUTPUT_DIR"].endswith("captures/combo/rgp")
    assert env["GFXRECON_CAPTURE_FILE"].endswith("captures/combo/gfxr/capture.gfxr")
    assert not capture.gfxr_trigger_path().exists()
    with pytest.raises(capture.CaptureError):
        capture.capture_env("combo", tmp_path / "s", frames=30, rgp_every=40)


def test_links_pair_rgp_files_with_requests_and_the_gfxr_start(tmp_path):
    # The 2026-10-25 vkcube self-test: trigger at present 506, GFXReconstruct
    # starting at boundary 508, burst offsets 40..160 -> replay frames 41..161.
    (tmp_path / "trace_frames.log").write_text("".join(
        f"present {506 + k} burst_offset {k} epoch_ns {1000 + k}\n" for k in (40, 80, 120, 160)) + "junk\n")
    (tmp_path / "gfxr.log").write_text("[gfxrecon] INFO - Capture trigger file seen at boundary 508\n")
    reqs = capture.read_trace_frames(tmp_path / "trace_frames.log")
    links = capture.link([tmp_path / f"c_{i:03d}.rgp" for i in range(4)], reqs,
                         capture.read_gfxr_starts(tmp_path / "gfxr.log"))
    assert [x["replay_frame"] for x in links] == [41, 81, 121, 161]
    assert {x["present_minus_boundary"] for x in links} == {-2}
    assert {x["burst"] for x in links} == {0}


def test_a_second_press_starts_a_second_burst_linked_to_the_second_recording():
    reqs = [{"present": p, "burst_offset": k, "epoch_ns": 0}
            for p, k in ((140, 40), (180, 80), (940, 40), (980, 80))]
    links = capture.link([], reqs, [102, 902])
    assert [x["burst"] for x in links] == [0, 0, 1, 1]
    assert [x["gfxr_start_boundary"] for x in links] == [102, 102, 902, 902]


def test_the_default_mark_creates_both_triggers(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "PATH": "/usr/bin:/bin", "TCC_MARK_QUIET": "1"}
    subprocess.run(["sh", str(REPO / "bin/tcc-mark.sh")], env=env, check=True, timeout=20)
    assert (home / ".tcc/capture/rgp.trigger").exists() and (home / ".tcc/capture/gfxr.trigger").exists()
    assert (home / ".tcc/capture/marks.log").read_text().split()[-1] == "mark"


def test_bench_run_refuses_while_the_game_already_runs(monkeypatch):
    # 2026-10-25: AC6 was open before `tcc bench run`; the launch only focused it,
    # so neither the armed profile nor the captures reached the game.
    from benchmark import game_bench
    monkeypatch.setattr(game_bench.steam, "is_running", lambda appid: True)
    with pytest.raises(game_bench.BenchError, match="already running"):
        game_bench.run("armoredcore6", "stock", capture="combo")


def test_a_brief_disappearance_during_launch_is_not_an_exit(monkeypatch):
    # AC6 2026-10-25: the first AppId process ended after 9 s and the game proper
    # started seconds later. Only an absence lasting the grace period is an exit.
    from launcher import steam
    states = iter([True, True, False, True, True, True] + [False] * 1000)
    seen = []
    def running(marker):
        seen.append(1)
        return next(states)
    monkeypatch.setattr(steam, "_proc_running", running)
    r = steam.wait_for_exit(1888160, poll_s=0.001, grace_s=0.02)
    assert r["appeared"] and r["exited"]
    assert len(seen) > 6        # it looked past the first gap instead of stopping there


def test_attach_refuses_when_the_game_is_not_running(monkeypatch, tmp_path):
    from benchmark import game_bench
    session = type("S", (), {"game": "armoredcore6", "session_id": "20261025-160113_x", "root": tmp_path})()
    monkeypatch.setattr(game_bench.Session, "load", staticmethod(lambda ref: session))
    monkeypatch.setattr(game_bench.steam, "is_running", lambda appid: False)
    with pytest.raises(game_bench.BenchError, match="not running"):
        game_bench.attach("20261025-160113_x", capture="combo")


def test_replays_run_the_capture_driver_configuration_by_default(fake_builds, tmp_path, monkeypatch):
    # 2026-10-25: AC6's ray-tracing pipeline failed to replay under the stock ICD
    # without the tracer (VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS); with the perf
    # ICD and MESA_VK_TRACE=rgp, as in the capture, all 200 frames replayed.
    from core import config
    profile = type("P", (), {"driver": "stock"})()
    monkeypatch.setattr(config, "load_profile_config", lambda name: profile)
    monkeypatch.setattr(config, "profile_env", lambda p, root, force_nocache: {"RADV_PERFTEST": "cswave32"})
    env = capture.replay_env("stock-wave32", tmp_path, tmp_path / "out")
    assert env["VK_ICD_FILENAMES"].endswith("install_perf/share/vulkan/icd.d/radeon_icd.x86_64.json")
    assert env["MESA_VK_TRACE"] == "rgp" and env["AC_RGP_OUTPUT_DIR"] == str(tmp_path / "out")
    assert "MESA_VK_TRACE_FRAME" not in env and env["RADV_PERFTEST"] == "cswave32"
    assert env["MESA_VK_WSI_HEADLESS_SWAPCHAIN"] == "true"   # timing must not depend on the desktop
    burst = capture.replay_env("stock", tmp_path, tmp_path / "out", rgp_every=40, rgp_frames=200)
    assert burst["MESA_VK_TRACE_FRAME"] == "40" and burst["MESA_VK_TRACE_BURST"] == "160:40:0"
    profile.driver = "system"
    assert "VK_ICD_FILENAMES" not in capture.replay_env("system", tmp_path, tmp_path / "out")


def _localconfig(root: Path, account: str, apps: dict[str, str]) -> None:
    body = "".join(f'\t\t\t\t\t"{a}"\n\t\t\t\t\t{{\n\t\t\t\t\t\t"LaunchOptions"\t\t"{o}"\n\t\t\t\t\t}}\n'
                   for a, o in apps.items())
    vdf = root / "userdata" / account / "config" / "localconfig.vdf"
    vdf.parent.mkdir(parents=True)
    vdf.write_text('"UserLocalConfigStore"\n{\n\t"Software"\n\t{\n\t\t"Valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n'
                   f'\t\t\t\t"apps"\n\t\t\t\t{{\n{body}\t\t\t\t}}\n\t\t\t}}\n\t\t}}\n\t}}\n}}\n')


def test_the_wrapper_check_reads_each_accounts_launch_options(tmp_path):
    # 2026-10-25: a relaunch that bypassed the wrapper ran unarmed and captured nothing.
    from launcher import steam
    cfg = type("C", (), {"paths": type("P", (), {"steam_root": tmp_path})()})()
    _localconfig(tmp_path, "115280338", {
        "1888160": 'ENABLE_HDR_WSI=1 /repo/bin/tcc-launch.sh %command%',
        "1091500": 'WINEDLLOVERRIDES=\\"dxgi=n,b\\" %command% --launcher-skip',
        "1282100": ""})
    _localconfig(tmp_path, "0", {"1282100": "/repo/bin/tcc-launch.sh %command%"})   # anonymous, ignored
    assert steam.wrapper_set(1888160, cfg)
    assert steam.launch_options(1091500, cfg)["115280338"].startswith('WINEDLLOVERRIDES="dxgi=n,b"')
    assert not steam.wrapper_set(1091500, cfg)
    assert not steam.wrapper_set(1282100, cfg)
    assert not steam.wrapper_set(730, cfg)          # never configured


def test_bench_preflight_refuses_without_the_wrapper_and_for_excluded_titles(monkeypatch):
    from benchmark import game_bench
    from core import config
    g = config.load_game_config("helldivers2")
    monkeypatch.setattr(game_bench.steam, "wrapper_set", lambda appid: False)
    with pytest.raises(game_bench.BenchError, match=r"tcc-launch\.sh %command%"):
        game_bench.preflight(g, None)
    monkeypatch.setattr(game_bench.steam, "wrapper_set", lambda appid: True)
    with pytest.raises(game_bench.BenchError, match="GameGuard"):
        game_bench.preflight(g, "combo")
    game_bench.preflight(g, None)                   # a plain launch is the user's call
    game_bench.preflight(config.load_game_config("armoredcore6"), "combo")


def test_capture_policies_parse_and_a_bad_policy_is_refused(tmp_path, monkeypatch):
    from core import config
    cs2 = config.load_game_config("cs2").capture
    assert cs2.policy == "offline" and cs2.args == ["-insecure"]
    assert config.load_game_config("armoredcore6").capture.policy == "ok"
    with pytest.raises(config.ConfigError, match="policy"):
        config._capture_section(tmp_path / "x.toml", {"policy": "maybe"})


def test_games_status_counts_scenes_and_only_clean_replays(fake_builds, monkeypatch):
    from core import config
    from launcher import steam
    monkeypatch.setattr(config, "list_games", lambda: ["armoredcore6"])
    monkeypatch.setattr(steam, "find_app_library", lambda appid: Path("/lib"))
    monkeypatch.setattr(steam, "wrapper_set", lambda appid: True)
    monkeypatch.setattr(capture.paths, "data_dir", lambda: fake_builds / "data")
    games = fake_builds / "config/games"            # fake_builds moved the repo root
    games.mkdir(parents=True)
    (games / "armoredcore6.toml").write_text((REPO / "config/games/armoredcore6.toml").read_text())
    s = fake_builds / "data/sessions/armoredcore6/s1/captures"
    (s / "combo/gfxr").mkdir(parents=True)
    for i in range(2):
        (s / f"combo/gfxr/c{i}.gfxr").write_bytes(b"")
    for label, rc, reset in (("a", 0, False), ("b", 0, True), ("c", 1, False)):
        (s / "replay" / label).mkdir(parents=True)
        (s / "replay" / label / "replay.json").write_text(json.dumps({"returncode": rc, "gpu_reset": reset}))
    [row] = capture.games_status()
    assert row["scenes"] == 2 and row["clean_replays"] == 1 and row["needs_scenes"] == 1
