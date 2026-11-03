---
name: bench-deterministic
description: Run or evaluate GPU timing through the recorded clock/lease owner, never by hand.
---

Read `.rules/METHODOLOGY.md` timing requirements and `.rules/METRICS.md` units.
The executable owner is `src/core/gpuclock.py`; the timing entry point is
`rtk proxy ./build/venv/bin/tcc bench canary --session <id> --arms <X>,<Y> --contrast <name> --blocks <even N>`.
It resolves the AMD device by vendor id, holds the shared lease for the whole run, pins
`profile_peak`, verifies the sclk state moved, records `gpuclock_pin`/`gpuclock_restore`
steps with sensors, runs order-balanced blocks with distinct slot artifacts, keeps every
untrimmed repetition, and restores `auto` in `finally`, including on failure.
A/A: `--arms stock,stock --contrast calibration_AA`. The summary refuses to overwrite.
Before timing, `tcc gpu clock status` must print `writable=True`; if not, `tcc gpu clock
setup --print` shows the one-time grant (apply only with the user's approval) and gate 4
stays recorded as unmet. `tcc gpu clock check --session <id>` proves the controller once.
Never substitute balanced order for clock control; never pin by hand.
Still unqualified in the C++ runner: checked Vulkan results, timestamp validity, negative
controls and identity hashes. Report only the declared whole-block estimator.
