---
name: replay-capture
description: Record a game scene (combo GFXReconstruct + RGP) and replay it under compiler profiles; diagnose a failed recording or replay.
---

Owners: `launcher/capture.py` (overlay env, linking, `replay_env`, `replay`, `compare_screenshots`,
`games_status`), `benchmark/game_bench.py` (`preflight`, `run`, `attach`), `launcher/steam.py`
(launch options, process wait), `bin/tcc-mark.sh` (the Ctrl+Shift+F9 button). Builds:
`scripts/build_gfxreconstruct.sh` (patches `scripts/gfxr-patches/`), `scripts/build_mesa_perf.sh`
(patches `scripts/mesa-perf-patches/`). Procedure and history: `docs/plans/CAPTURE_RUNBOOK.md`.

1. `uv run tcc capture games` says, per title, what is missing: install, launch options, scenes.
2. Record: `uv run tcc bench run --game <slug> --profile stock --capture combo`. The user presses
   Ctrl+Shift+F9 at each scene; one press = 200 frames + RGP every 40. Recording is the user's act.
3. Replay: `uv run tcc capture replay-batch --session <id> --profiles stock,stock,<treatment>
   --detach` (every recording; labels `<HHMMSS>-<profile>-<n>`; rerun resumes; `--tag` for a
   changed replay configuration). One-off: `tcc capture replay ... --rgp-every 40`.
4. `uv run tcc capture compare --a <A>/screenshots --b <B>/screenshots`: the same-profile pair is
   the fidelity null; a scene that differs there is unfit for pixel claims (AC6 menu particles).
5. `uv run tcc capture inventory --session <id> --label <L>` (pipelines run, their code, commands
   per frame, GPU busy, counters), then `tcc capture inventory-compare --a <stock-1> --b <L>`.
   Weights are commands, never time; the join must say OK for every capture.

Guaranteed in code (do not redo by hand): `run` refuses a running game, a missing wrapper and
an `excluded` anti-cheat title, and adds an `offline` title's args; replays use the capture's
driver configuration (perf ICD, RGP tracer armed) on a Mesa headless swapchain (timing never
depends on the desktop); the frame window ledger covers the frames only; a GPU reset fails the
record and stops a batch; links map live RGP offset k to replay frame k+1. Every replay
recompiles with the shader cache off. Inventory joins need perf-build patch 0005.

| Symptom | Cause, owner of the fix |
|---|---|
| Game exits after ~9 s, nothing captured | Launcher hand-off; `steam.wait_for_exit` grace, or `tcc bench attach` |
| No captures, "armed profile was NOT consumed" | Launch from Steam bypassed the one-shot arm; always start with `bench run` |
| Replay black / frozen for minutes | GFXR patches 0002 (sparse queue family), 0003 (present waits) missing: rebuild |
| `VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS` | Replay driver config differs from capture: use `tcc capture replay`, never raw `gfxrecon-replay` |
| Game cannot find a Vulkan driver | Stock ICD inside pressure-vessel; `capture.container_driver_env` |
| `VK_ERROR_SURFACE_LOST_KHR`, desktop restarted | A GPU reset killed the session; read `journalctl -k -b`, rerun with a new label |
| Replay at ~1 fps, counter buffer growing | Window presents throttled (blanked display); `replay_env` forces the headless swapchain |
| Inventory join REFUSED | Read its mismatches; extra driver pipelines need patch 0005, merged stages are handled |

A new API path (first DXVK, native-Vulkan or Steam-runtime title) is a compatibility probe:
check `captures/combo/gfxr/gfxr.log` for unsupported-extension warnings, then a full replay,
before recording more scenes. Never capture in an online anti-cheat mode; never edit Steam
launch options for the user. Keep ≥20 GB free: a scene is 1.6–2.4 GB, a replay ~0.5 GB.
