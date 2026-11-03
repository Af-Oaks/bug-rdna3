---
name: gpu-quiet-run
description: Prepare, check or interpret a clock-profiled microbenchmark run with the desktop detached from the GPU.
---

Rules: `.rules/GPU_CLOCKS.md` (with METHODOLOGY timing gates). Owner: `scripts/gpu_quiet_run.py`.

Agents run only:
- `python3 -I scripts/gpu_quiet_run.py --self-test`
- `python3 -I scripts/gpu_quiet_run.py --dry-run [--calibrate | --profiles P,...] -- CMD`

- `scripts/clock/<max|standard|both6|auto>.sh` (add `--dry-run` to preview)
  only when `/usr/local/libexec/tcc-gpu/gpu_quiet_run.py` exists (user-installed helper).
  Without it, sudo would ask for a password: give the command to the user instead.
  Always return to `auto.sh` when done; such timings are exploratory only.

The dry-run is read-only and prints the clients it would close or keep, OverDrive and
reference state, targets, budget, watchdog time and every blocker. Exit 0 means READY.
An unprivileged dry-run cannot see root-owned GPU clients; the root run classifies them
(root `systemd`/`systemd-logind`/display manager are kept) and refuses on any other.

Battery runs by an agent (user permission 2026-11-02): only after the user installed
`sudo bash scripts/install_gpu_clock_helper.sh --allow-quiet-runs` and while the pinned copy
matches the repository script, an agent may run `./scripts/run_quiet_battery.sh [--units ...]`
(batches of 3–5 units; never install, refresh or revoke the helper itself). After any change
to `scripts/gpu_quiet_run.py`, the user re-runs that install command before the next batch.

Otherwise root modes are the user's action. Hand the user the exact command; never run or wrap sudo:
- `sudo python3 -I scripts/gpu_quiet_run.py --calibrate --label ref -- CMD` (first, and
  after any kernel/firmware/driver change)
- `sudo python3 -I scripts/gpu_quiet_run.py --profiles <rotation> --label NAME -- CMD`
- `sudo python3 -I scripts/gpu_quiet_run.py --restore /run/tcc-gpu-quiet/<id>.json`

Guarantees: games are never killed (the run refuses); the user's network apps are closed
after confirmation; browsers stay. CMD runs as the user. Each invocation has at most 120 s
of benchmark work. A systemd watchdog restores `auto`, OD defaults and the desktop console
at most budget + 30 s after detaching.

Each reported case needs ≥ 10 valid runs and a qualified clocked twin (GPU_CLOCKS).
Before proposing a command, confirm CMD finishes the whole rotation in ≤ 84 s (30% margin)
from an untimed or earlier run. Read `data/gpu_quiet/runs/<id>/result.json`. Use only
`valid: true` runs, each step with `clock: ok`. Report aborted runs and their reason; never
re-run with a relaxed list, budget or tolerance to obtain a pass.
