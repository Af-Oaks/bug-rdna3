# Runbook: real-frame capture of a game under compiler profiles (options B and C)

**Recommended: `--capture combo`, both options from one key press.** Ctrl+Shift+F9
starts a 200-frame GFXReconstruct recording (option B) and, inside it, an RGP
capture after every 40 frames: offsets 40, 80, 120 and 160 (option C). The
recording replays the same frames under every compiler profile; the four live RGP
captures are reference points inside it. They are linked by frame number:
offset k is replay frame k + 1, and `tcc capture replay --rgp-every 40`
captures replay frames 41, 81, 121 and 161 under any profile. See "Combo" below.

Written 2026-10-25 for Armored Core VI (appid 1888160, vkd3d-proton). Both
options are set up and were verified inside Steam's container (Steam Linux
Runtime "sniper") on the runtime's own `vkcube`; no game run has been made yet.

| | Option C: RGP capture | Option B: GFXReconstruct capture and replay |
|---|---|---|
| What it records | One frame per key press: per-draw/dispatch GPU timing, every pipeline's ISA, and cache counters over time (L2 misses, DRAM bytes, data/instruction cache hits and misses) | Every Vulkan call and its data for N frames from a key press, replayable without the game |
| Determinism | The live game. Mitigate by pressing on the same scene in each run | Exact: the same frames replay under every profile |
| Code identity | The game's own descriptor-buffer pipelines, same code as the corpus | vkd3d runs without descriptor buffers or heaps (needed by GFXReconstruct), a different binding model; compare replays with each other |
| Key | **Ctrl+Shift+F9** (GNOME shortcut to `bin/tcc-mark.sh`); Mesa's F1 also captures | **Ctrl+Shift+F9** too (trigger file, patched layer); F10 inside the game is a fallback |
| Output | `<session>/captures/rgp/*.rgp` | `<session>/captures/gfxr/*.gfxr`, then `<session>/captures/replay/<label>/` |
| Read with | Radeon GPU Profiler (AMD, free) | `tcc capture replay`, `tcc capture compare`; add `--rgp-frame N` for C on a replayed frame |

## One-time setup (done unless marked)

- [x] Telemetry Mesa `build/install_perf` with patch 0003 (`AC_RGP_OUTPUT_DIR`, plus a sequence number so two captures in one second do not overwrite each other): `bash scripts/build_mesa_perf.sh 15`.
- [x] GFXReconstruct dev `a20d3dbf` (2026-10-23) in `build/install_gfxr`: `bash scripts/build_gfxreconstruct.sh 15`. Its layer manifest is rewritten with an absolute library path, without which pressure-vessel cannot load it. Three patches (`scripts/gfxr-patches/`): 0001 the trigger file; 0002 keeps RADV's sparse-binding-only queue family (family 4) instead of remapping it onto graphics; 0003 makes the replay skip `vkWaitForPresentKHR`/`vkWaitForPresent2KHR`, which can wait on a present from before the recording started. Without 0002 and 0003 the AC6 replay deadlocked.
- [x] Hotkey: `bash scripts/install_capture_hotkey.sh` installed Ctrl+Shift+F9; your other custom shortcut is kept. Undo with `--uninstall`, or pass another chord.
- [ ] **Steam launch options for AC6** (Steam → AC6 → Properties → Launch Options), currently empty:
  `/home/methos/Documents/faculdade/TCC_bug_amd/bin/tcc-launch.sh %command%`.
  Nothing changes for normal play: with nothing armed, the wrapper launches the game untouched.

**Why the game uses the telemetry driver for every profile.** `build/install`, the stock driver of all compiler profiles, links `libLLVM.so.18.1`, which the container does not provide, so a Proton game would find no Vulkan driver. `build/install_perf` loads there. It compiles identical code: all 17,627 AC6 stage statistics and ACO code hashes match under `stock` and `stock-wave32` (`data/analysis/icd_identity/ac6-20261025.json`). `tcc bench run` substitutes it automatically for Steam titles.

## Combo (B + C from one press), per scene

```
uv run tcc bench run --game armoredcore6 --profile stock --capture combo          # 200 frames, RGP every 40
#  press Ctrl+Shift+F9 when the scene starts; quit when done (each press = one more recording + burst).
F=<session>/captures/combo/gfxr/<file>.gfxr
uv run tcc capture replay --session <id> --file $F --profile stock        --label s-aa1 --rgp-every 40
uv run tcc capture replay --session <id> --file $F --profile stock        --label s-aa2 --rgp-every 40
uv run tcc capture replay --session <id> --file $F --profile stock-wave32 --label s-w32 --rgp-every 40
uv run tcc capture compare --a <session>/captures/replay/s-aa1/screenshots --b <session>/captures/replay/s-w32/screenshots
```

`--capture-frames` and `--rgp-every` change the 200 and 40.

What one press does:
- creates two trigger files. The patched GFXReconstruct layer
  (`GFXRECON_CAPTURE_TRIGGER_FILE`, `scripts/gfxr-patches/0001`) starts recording;
  the patched Mesa (`MESA_VK_TRACE_BURST`, `scripts/mesa-perf-patches/0004`)
  starts the burst;
- the run's `captures/combo/manifest.*.json` lists every RGP capture with its
  present index, its burst offset, the recording's start frame and its replay frame.

**Alignment, measured on the vkcube self-test.**
- Mesa saw the press at present p0, and GFXReconstruct started recording at frame p0 + 2.
- An RGP capture started at present p covers the frame after it, so the capture at offset k is recording frame p0 + 2 + k, which is replay frame k + 1.
- `present_minus_boundary` = −2 is recorded per link, so a race between the two trigger files (they are created microseconds apart) would show up.
- In a replay, a capture requested at present r covers replay frame r + 2, and Mesa's frame trigger fires one present early. `replay()` accounts for both: the 2026-10-25 replays captured frames 41, 81, 121 and 161, the live links' frames.
- Replay frame 1 restores the recording's state and cannot be captured, which is why the burst starts at offset 40 rather than 0.

## Option C, per run

```
uv run tcc bench run --game armoredcore6 --profile stock --capture rgp
#  play to the chosen scene; press Ctrl+Shift+F9 when it is on screen (one capture per press);
#  quit the game.
uv run tcc bench run --game armoredcore6 --profile stock-wave32 --capture rgp
```

Each press:
- creates `~/.tcc/capture/rgp.trigger`, which RADV deletes at the next present while capturing that frame;
- appends the press time to `~/.tcc/capture/marks.log`, which each run's `captures/rgp/manifest.*.json` lists.

The telemetry ledger records `epoch_minus_monotonic_ns`, so a press maps to its second in `bench/telemetry_ledger.*.json`.

## Option B, per scene

```
uv run tcc bench run --game armoredcore6 --profile stock --capture gfxr --capture-frames 30
#  press F10 when the scene starts; 30 frames are recorded; quit the game.
F=<session>/captures/gfxr/<file>.gfxr
uv run tcc capture replay --session <id> --file $F --profile stock        --label aa1
uv run tcc capture replay --session <id> --file $F --profile stock        --label aa2
uv run tcc capture replay --session <id> --file $F --profile stock-wave32 --label w32
uv run tcc capture replay --session <id> --file $F --profile stock-wave32 --label w32-rgp --rgp-frame 15
uv run tcc capture compare --a <session>/captures/replay/aa1/screenshots --b <session>/captures/replay/aa2/screenshots
```

Each replay recompiles every pipeline under its profile (shader cache off). It takes a screenshot of every frame and writes a telemetry ledger: engine-active cycles, DRAM traffic and energy. With `--rgp-frame`, it also writes an RGP capture of that replayed frame. That combination, identical input frames plus per-dispatch counters, is the strongest design.

## Determinism and compatibility checklist

1. **Same machine, same drivers** for capture and replay: this GPU, pinned Mesa `6e3d805`, no memory translation.
2. **Replay fidelity.** Two replays under one profile must be pixel-identical; `tcc capture compare` should say `identical=True`. This held for the vkcube self-test.
3. **Profile effect.** Across profiles, report the share of pixels that differ and the largest delta, not a hash: wave32 and wave64 may order subgroup reductions differently.
4. **Workload identity.** The same number of draws and dispatches per frame in every replay: check the RGP event list or `gfxrecon-info`.
5. **Code identity.** The profile must have bitten: subgroup size moves under forced wave32, VOPD drops to zero without pairing. Read it from the RGP code objects, or from a stats replay of the pipelines the replay compiled.
6. **Noise.** Alternate profiles in A/B/A/B order, keep an A/A pair, and read each run's telemetry ledger as in the microbenchmark runs.
7. **Safety.** Replays are checked against the kernel log for GPU resets (`gpuguard`, now readable through the journal). Start with a short frame range.

## Known limits

- GFXReconstruct cannot capture vkd3d's descriptor buffers (issue #917, open), so option B captures the fallback binding model.
- AC6 has never been captured. A first attempt can fail on an unsupported path. Option C does not depend on B.
- Mesa's F1 capture hotkey cannot be turned off while tracing. If F1 is a game key, it also takes a capture.
- RGP's cache counters come through a different code path than the one validated in MB-010. Before reading them as numbers, check them on the cache-sweep kernel's known working sets.

## Verified 2026-10-25 (combo)

All under `~/.tcc/capture/selftest-combo2-*`, with no gfx ring timeout:
- one simulated press during vkcube inside the container gave one 200-frame recording (frames 508–707) and 4 RGP captures at presents 546–666;
- the links give replay frames 41, 81, 121 and 161, with a frame offset of −2 throughout;
- replays under `stock` and `stock-wave32` each captured replay frames 41, 81, 121 and 161;
- all 200 screenshots were pixel-identical between the two profiles;
- the telemetry build with patch 0004 still compiles code identical to `build/install` on all of AC6 (0 differences under both profiles; recheck appended to `data/analysis/icd_identity/ac6-20261025.json`).

## Verified 2026-10-25

All without the game, under `~/.tcc/capture/selftest-20261025-093338/`:
- RGP inside the container: the mark key triggered a capture of the next presented frame into `$HOME`.
- GFXReconstruct inside the container: frames 10–12 captured.
- Replay on the host under `stock` (twice) and `stock-wave32`: all 3 frames pixel-identical in both comparisons.
- RGP of replay frame 2 under `stock-wave32`: written.
- No gfx ring timeout throughout.

## First AC6 run, 2026-10-25

**What worked.** Inside Steam Linux Runtime 4 (not sniper), the armed launch loaded
`build/install_perf`'s `libvulkan_radeon.so` and the GFXReconstruct layer, with the full combo
environment: RGP tracing, the 200:40 burst, both trigger files, and vkd3d descriptor buffers off.

**What went wrong.** `tcc bench run` declared the game exited after 9 s: Steam's first AppId
process handed over to the game proper. So it collected nothing while the armed game kept running.

**Fixes.**
- `wait_for_exit` now needs the process gone for a 60 s grace period.
- `tcc bench attach --session <id> --capture combo` re-attaches to a running game: telemetry until
  exit, then collection and linking from the session's start.

**An earlier trap, now refused.**
- A game already running before `bench run` is only focused, never relaunched; `bench run` now refuses.

### First AC6 recording, 2026-10-25 16:18

**Captured:**
- one press gave a 200-frame recording, 4.5 GB, of frames 16,295–16,494 at 2560×1440, with 3,188
  graphics and 63 compute pipelines;
- 4 live RGP captures (117–149 MB), linked to replay frames 41, 81, 121 and 161, offset −2.

**Replay failed.** A plain replay deadlocked about halfway through the file, waiting on a GPU sync
object, and was stopped without a GPU reset. A `--sync --opcd` diagnostic replay showed why:
`vkCreateRayTracingPipelinesKHR` returned `VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS` while state was
being restored. RADV rejects the captured shader-group handles of AC6's DXR pipelines.

**Fix.** gfxr and combo now set `VKD3D_CONFIG=nodxr` (vkd3d-proton README: "Disables DXR support"),
so recordings contain no ray-tracing pipelines. Replays pass `--opcd`.

The 4 live RGP captures of that run were real AC6 frames, with DXR on and descriptor buffers off.

**Deleted at the user's request** (2026-10-25, before the first nodxr run), so they cannot be mixed
with nodxr data: sessions `20261025-125924_armoredcore6_adhoc` (the game was already open, no
captures) and `20261025-160113_armoredcore6_adhoc` (the DXR recording, its RGP captures and the
failed replay). The numbers above are the record of what they held.

### Second AC6 attempt, 2026-10-25 16:31 (nodxr)

**What happened.**
- With `VKD3D_CONFIG=nodxr`, the armed instance closed in the menu after about 2.5 min (16:34:02). No
  kernel fault and no crash log were found.
- A relaunch from Steam at 16:34:32 ran **unarmed**: the armed profile is one-shot and the first
  launch had consumed it. The 16:35:58 press therefore reached no listener, and nothing was captured.

**Changes.**
- `nodxr` is now opt-in (`--no-dxr`).
- Capture launches write Proton's log to `<session>/logs/`.

**Procedure for the next run.**
1. Turn ray tracing **off in AC6's graphics settings** and leave it off for every run, so no DXR
   pipelines are recorded and the recording stays replayable.
2. After any crash, start again with `tcc bench run`, never from Steam: only `bench run` arms the launch.

### Third AC6 run, 2026-10-25 16:40: three scenes, replay works

Session `20261025-164014_armoredcore6_adhoc`. Three presses, each a 200-frame recording with 4 live RGP captures (replay frames 41/81/121/161, offset −2): the garage menu (frames 4,819–5,018, 2.4 GB) and two training scenes (6,592–6,791 and 6,923–7,122, 1.6–1.7 GB). Each recording holds one ray-tracing pipeline.

**Replay fixes.** The first replay showed nothing for minutes. Three causes, all fixed:
- GFXReconstruct remapped RADV's sparse-only queue family onto graphics, so it deadlocked (patch 0002).
- It also waited in `vkWaitForPresent2KHR` on a present from before the recording (patch 0003).
- The RT pipeline was rejected (`VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS`) unless the replay runs the capture's driver configuration: perf ICD with `MESA_VK_TRACE=rgp`. `replay_env` now always sets it.

**Replays** under `stock` and `stock-wave32`, `--rgp-every 40 --screenshots 1,41,81,121,161,200`:
- every one gave 200 frames, 6 screenshots and RGP of replay frames 41/81/121/161, in ~42 s (~37 s of it loading state);
- the screenshots show the real scenes with the HUD.

**Pixel agreement:**

| Scene | Same profile (stock vs stock) | stock vs stock-wave32 |
| --- | --- | --- |
| 1, menu | ~1% of pixels, up to 173 (dust particles) | the same, ~1% |
| 2, training | not run | identical except 1 pixel (±1) |
| 3, training | 1 pixel (±1) | 1 pixel (±1) |

The menu's particle effect changes from run to run, so scene 1 is unfit for pixel comparison; its timing and RGP data remain usable. Scenes 2 and 3 replay near bit-exactly. For them, the forced wave32 profile changed no image.

**One GPU reset.** At 17:09:54, as the first scene 3 / stock replay was ending:
- `ring sdma0 timeout` led to a MODE1 reset;
- gnome-shell and Xwayland aborted ("context is innocent"), which ended the desktop session; the machine did not reboot;
- the queued scene 3 / stock-wave32 replay then failed with `VK_ERROR_SURFACE_LOST_KHR`;
- temperatures were normal (hotspot ≤71 °C).

The flagged run (`scene3-stock`) is kept as evidence. The `-r2` reruns had no further ring timeout, and neither did the scene 1 stock rerun. The cause is unknown: there was one reset in six replays plus three reruns. Run replays detached (`setsid nohup`) with a cool-down between them, so a desktop crash cannot kill the queue.

### Replay tooling, 2026-10-25 evening

- **`tcc capture replay-batch`** queues every recording × profile, one at a time, with a 60 s
  cool-down.
  - Labels are deterministic, so rerunning the same command resumes.
  - A GPU reset stops the queue, and `--detach` survives a closed terminal.
  - `--tag` separates batches run under a changed replay configuration.
- **Headless swapchain.** With the display blanked, `164251-stock-2` ran at 1.01 fps, against 46.8
  fps for `-1` minutes earlier: FIFO presents were paced at about 1 Hz. RGP's counter buffer then
  grew to 2 GB, and its captures landed 40 s apart.
  - `replay_env` now sets `MESA_VK_WSI_HEADLESS_SWAPCHAIN=true`. The window and the present calls
    remain, so Mesa's frame counter and the RGP burst still work, but nothing waits on the
    compositor.
  - Verified with the display off: 46.5 fps, 4 RGP captures, 6 screenshots.
  - The untagged `164251-stock-1/-2` predate this and are kept as evidence. Use the `-hl`
    labels.
- **Frame window.** gfxrecon writes its measurement file only when `--measurement-frame-range` is
  given, so `replay()` passes `1-1000000`. `replay.json` `frames` holds the frame span, and
  `ledger.windows.frames` sums cycles, DRAM traffic and energy over the frames only.
  - Scene 2, stock: 4.30 s of frames, 9.67 G engine-active cycles, 595 J. The whole run, with its
    ~37 s of state load and compilation, was 93.4 G cycles and 5,101 J.
- **Inventory.** `tcc capture inventory` and `inventory-compare` join each RGP capture's code
  objects to the recording's pipelines by position.
  - The join is accepted only on full agreement. It needs perf-build patch 0005, which names
    driver meta pipelines (28 on AC6).
  - Per-draw time is not available: the SQTT stream has no decoder here.
