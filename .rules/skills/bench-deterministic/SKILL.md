---
name: bench-deterministic
description: Run or evaluate GPU timing through the recorded clock/lease owner, never by hand.
---

Read `.rules/METHODOLOGY.md` timing requirements and `.rules/METRICS.md` units.
Owners: `benchmark.canary`, `shaderlab/harness/canary_runner.cpp`, `core/gpuclock.py`.
Use `tcc bench canary --help`; every mode needs a session, two profiles and a fresh
contrast name. `--mode build` creates a source-addressed binary/SPIR-V; `--mode qualify`
checks the frozen specimen under `stock-wave32,stock-wave32-novopd` without timing.
`--mode compile` retains executable properties/IR without dispatch; `--mode validate`
checks outputs. Preserve failed artifacts and use the active research record for status.

Timing requires `--mode time --qualification <summary.json>`. First calibrate with
`--arms stock-wave32,stock-wave32` and distinct slots. B/C additionally requires
`--calibration <AA-summary.json>` with at least 20 balanced blocks and the frozen
configuration/equivalence margin. Code rejects changed source/build/driver evidence.
Qualification of outputs is not qualification of timing resolution or overhead;
complete the separate pilot before freezing confirmatory work.

The canary timing owner holds the shared device lease, pins `profile_peak`, verifies sclk,
records pin/restore and sensors, retains untrimmed samples, and restores `auto` on
failure. Microbenchmark timing uses the clock profiles and quiet run of
`.rules/GPU_CLOCKS.md` (skill `gpu-quiet-run`) instead. Never substitute balanced order
for clock control or pin by hand.

Environment owner: `core/gpuenv.py`. `tcc gpu env --check` is read-only and exits 1
unless every gate passes: target device, `auto` baseline, write grant, udev
persistence, free lease, no avoidable process on the GPU, idle, thermal headroom.
Each failing gate prints its own remedy. `tcc gpu env --prove --session <id>` also
pins, samples that the pin *holds*, restores, and records the proof; a one-shot
verify is not that. `tcc microbench fp32-vopd --mode time|calibrate|pilot` runs the
preflight itself and refuses on failure, so a green run implies a checked machine.
A pinned clock is not exclusive access: it does not stop other GPU clients
competing for shader engines and power.

Gate 4 needs one root step that is the user's to take, never an agent's: review and
run `sudo bash scripts/install_gpuclock_grant.sh` (`--dry-run`, `--revoke`). Do not
run it, do not wrap it, and do not treat this skill as authorization. If access is
blocked, record gate 4 unmet and finish independent work. Report the whole-block
estimator.
