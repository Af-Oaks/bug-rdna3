# `launcher/` — forcing a driver into a game you do not control

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/launcher/` updates this file in
> the same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## The problem this package solves

To compare two compilers you must run the same game twice under two different
Mesa builds. But the game is launched by Steam, runs inside Proton, inside
pressure-vessel's container, and you cannot pass it environment variables from
the outside.

The obvious approach — edit the game's Steam launch options before each
experiment — fails on repeatability. It is manual, it is invisible to the
session record, and one forgotten edit invalidates a run without any sign that
it did.

## The armed-profile pattern

Steam launch options are set **once**, by hand, per game:

```
/path/to/repo/bin/tcc-launch.sh %command%
```

and never touched again. Per-experiment state goes into two files under `$HOME`:

- `~/.tcc/armed.json` — the canonical record: profile, driver, game, session,
  the full computed environment, TTL.
- `~/.tcc/armed.env` — the same environment flattened to `KEY=value` lines, so
  the shell wrapper needs no JSON parser inside the sandbox.

Two constraints shaped this. **It must live under `$HOME`**: pressure-vessel
mounts the home directory but does not reliably share `/tmp`, so an armed
profile in `/tmp` is invisible to the game. And it is **one-shot by default**:
the wrapper renames the files to `*.used` when it consumes them, so a profile
armed on Tuesday cannot silently contaminate Wednesday's run. The TTL is the
second, independent safety net — belt and braces, because a contaminated A/B
looks exactly like a real result.

## The files

### `arm.py` — write the armed profile

Computes the environment through `config.profile_env()` (never by hand), then
writes both files. Note the deliberate inversion versus `analysis/`: gameplay
launches pass `force_nocache=False`, keeping the warm shader cache, because
here we are measuring steady-state frame rate rather than compilation.

It also owns two conveniences that exist for specific real problems: MangoHud
config is generated with `autostart_log=1` for benchmark-type games, because the
`Shift_L+F2` hotkey is unreliable under Wayland and pressure-vessel; and
`TCC_EXE_OVERRIDE` / `TCC_EXE_MATCH` let the wrapper substitute a different
executable inside `%command%` — that is how Metro's separate benchmark binary
gets launched through the game's own Steam entry.

### `steam.py` — find things, start things, wait for things

`library_folders()` reads `libraryfolders.vdf`, because games here are spread
across several drives. `shadercache_foz()` resolves a game's caches across all
of them and handles both on-disk layouts. This is not incidental: resolving
caches by globbing `~/.local/share/Steam` hid every game installed on another
drive, and `tcc doctor` reported "no cache" for games that had one.

`launch()` sends Steam titles through `steam -applaunch` (which returns
immediately) and native titles directly through the wrapper, so both kinds share
the same armed-profile code path.

`wait_for_exit()` is honest about being best-effort. `steam -applaunch` gives
back no handle, but the game surfaces on the host as a
`reaper SteamLaunch AppId=<appid>` process even from inside the container, so it
polls `/proc` for that marker: wait for it to appear, then wait for it to go
away. It never raises on timeout — it returns what it observed and lets the
caller decide.

## Ground rules a future change must not break

- Armed state stays under `$HOME`. Never `/tmp`.
- One-shot stays the default. Sticky is opt-in and should stay uncomfortable.
- The environment comes from `config.profile_env()`. If a variable needs setting,
  it goes in a profile TOML, not in this package.
- `bin/tcc-launch.sh` is the other half of this contract. Changing the variable
  names here means changing the wrapper in the same commit.

## Known problems, costs, and things I would flag

1. **`bin/tcc-launch.sh` is untracked and gitignored.** The Python half of this
   contract is versioned; the shell half that actually consumes `armed.env`
   inside the sandbox is not in git and has no backup. It is tested, essential,
   and one `rm` away from gone. This is already an open question in ONGOING.md
   and it is the most serious item in this file.
2. **`_exe_match_for()` hardcodes game data in Python.** It is a dict containing
   exactly `{"metro-ee": "MetroExodus.exe"}`. Per-game facts belong in
   `config/games/*.toml` alongside the appid and the launch args; as written,
   every new benchmark executable means editing source code, and the config file
   for that game will not mention it.
3. **`armed.json` is never validated, and its schema has drifted.**
   `core/schemas/armed_profile.schema.json` describes a different structure from
   what `arm()` writes — it requires top-level `log_dir` and `mangohud`, which
   live inside the nested `tcc` object instead. Nothing catches this because
   nothing validates. Details in [../core/schemas/CONTEXT.md](../core/schemas/CONTEXT.md).
4. **`armed.env` drops keys without telling anyone.** Any variable whose name is
   not a plain shell identifier, or whose value contains a newline, is skipped
   with a bare `continue`. The JSON keeps the full record, so the two files
   disagree and the wrapper — which only reads the `.env` — never sees the
   dropped variable. A profile could specify an environment variable that
   silently does not reach the game.
5. **Process detection is a substring match on `/proc` cmdlines.** Anything whose
   command line contains `AppId=<appid>` counts as the game running, including a
   shell you happened to start with that string in an argument. It is documented
   as best-effort and it genuinely is; just do not build anything on top of it
   that assumes precision.
6. **`wait_for_exit()`'s timeouts do not mean what their names say.** The exit
   loop measures elapsed time from `started` — the beginning of the *appear*
   phase — so `exit_timeout_s` is a total budget, not an exit budget. A game
   that takes four minutes to appear gets four minutes less to run.
7. **`_proc_running()` walks all of `/proc` every three seconds.** Over a
   two-hour session that is roughly 2,400 full scans, each opening every
   process's `cmdline`. It is cheap enough not to matter and wasteful enough to
   mention; polling the appmanifest or a single known PID would be better if
   this ever runs alongside something performance-sensitive.

## `capture.py` — real-frame capture overlays (added 2026-10-25)

Options B and C of `docs/plans/CAPTURE_RUNBOOK.md`.

- `capture_env`: the extra environment `tcc bench run --capture rgp|gfxr` merges over the profile.
  - rgp: RADV thread trace through the telemetry Mesa build, output under the session, and
    the trigger file written by `bin/tcc-mark.sh` (Ctrl+Shift+F9).
  - gfxr: the GFXReconstruct layer with its F10 trigger, and vkd3d descriptor buffers and heaps disabled.
- `container_driver_env`: Steam titles get `build/install_perf` for `stock` profiles, because
  `build/install` links an LLVM the pressure-vessel container does not have. Its code is identical
  on all of AC6 (`data/analysis/icd_identity/ac6-20261025.json`).
- `collect`: records the capture files and hotkey marks of one launch.
- `replay`: replays a capture under a profile with screenshots, a telemetry ledger and an optional
  RGP frame (`tcc capture replay`). `replay_env` gives it the capture's driver configuration:
  `build/install_perf` for `stock` profiles and the RGP tracer armed (`MESA_VK_TRACE=rgp`), with or
  without RGP requests. Under the stock ICD without the tracer, AC6's ray-tracing pipeline was
  rejected (`VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS`).
- `compare_screenshots`: per-frame pixel agreement of two replays (`tcc capture compare`).
- `replay_batch` (`tcc capture replay-batch`): every recording × profile, one at a time, with a
  60 s cool-down. Labels are deterministic (`<HHMMSS>-<profile>-<n>`; a repeated profile is the
  A/A pair), so rerunning the same command skips finished labels. Failed or partial labels stay
  as evidence; a GPU reset stops the queue; `--detach` starts a new session logging to
  `<session>/logs/`.
- `frame_window`: each replay writes gfxrecon's measurement file (`--measurement-file`,
  `--flush-measurement-range`). Its CLOCK_MONOTONIC_RAW frame span is moved onto the
  sampler's CLOCK_MONOTONIC with an offset read just before the replay. The ledger's
  `windows.frames` then covers the frames only, without the ~37 s of state load and
  compilation.
- `games_status`: per game, whether it can be captured now (installed, wrapper in its Steam launch
  options, anti-cheat policy) and how many combo scenes and clean replays exist (`tcc capture games`;
  the user's target is three scenes per game).
- `steam.launch_options` / `wrapper_set` parse `userdata/*/config/localconfig.vdf` (account 0 skipped).
  `bench run` refuses a Steam game whose options lack `bin/tcc-launch.sh ... %command%`: such a launch
  never consumes the armed profile and records nothing.

Everything lives under `$HOME`, because pressure-vessel does not reliably share `/tmp`.

### Combo capture (2026-10-25)

`--capture combo` merges both overlays. One Ctrl+Shift+F9 press, through two trigger files, starts:
- a GFXReconstruct recording of `frames` frames, via the patched layer's `GFXRECON_CAPTURE_TRIGGER_FILE`;
- an RGP burst every `rgp_every` frames inside it, via the patched Mesa's `MESA_VK_TRACE_BURST`, with the
  first capture at offset `rgp_every`.

`link()` pairs each RGP file with its request (from `trace_frames.log`) and its recording
(from the layer log); offset k is replay frame k + 1. `replay(rgp_every=...)` reproduces the same
frames on any profile. Mesa's frame trigger fires one present early, and a capture covers the frame
after its present. Both offsets were measured; see the runbook.

### Drawtime layer in replays (join tooling T1, 2026-11-04)

`replay(..., layer={"mode", "frames", "amplify", "top"})` loads VK_LAYER_TCC_drawtime through
`drawlayer.env()` (VK_LAYER_PATH + VK_INSTANCE_LAYERS; `serial` appends `syncshaders` to the
profile's own RADV_DEBUG and sets top-of-pipe per action) and records the layer build hash and
settings in `replay.json["layer"]`; output goes to `<replay>/drawtime/`. `drawlayer.build_record()`
refuses a build whose sources or artifacts changed (rebuild with `scripts/build_layer.sh`).
CLI: `tcc capture drawtime` / `drawtime-report`. See [src/layer/CONTEXT.md](../layer/CONTEXT.md).
`replay(layer={..., "isa": True})` also captures every graphics/compute pipeline's ACO assembly
(`drawtime/isa/<pipeline id>_<executable>.txt`, recorded as one `isa_manifest.json` artifact; the
replay's artifacts are recorded inside `session.deferred_saves()`, one registry write: per-file
saves of 6,446 ISA files took over 10 minutes).
Counter replays (`layer["counters"]`) run without the RGP tracer (`MESA_VK_TRACE*` removed): RADV
disables `VK_KHR_performance_query` while RGP tracing is armed.
