---
name: run-experiment
description: Define, execute or interpret a scoped compiler experiment through the existing tcc runner.
---

Read `.rules/WORKFLOW.md`, `.rules/METHODOLOGY.md`, and the assigned definition.
Inspect `rtk proxy ./build/venv/bin/tcc experiment show <id>` before execution.
Freeze scope/profile/input/metric/budget before results. Every run is a result whose
manifest hashes its definition and profiles; use it only after recording cross-checks
with `tcc experiment review <id> --run R --positive|--negative --check ...` and reading
`tcc experiment status <id>` (owner: `src/experiment/review.py`). Commit only when
authorized. Run through tcc and the shared lease.
The runner has six execution steps; assess results using the five named validity gates.
Do not bypass a failing effect/null/coverage gate. Compare actual subgroup modes;
ACO-only counters are unavailable under LLVM. Keep full-input and stratum conclusions
separate, retain failures and write the increment record regardless of outcome.
