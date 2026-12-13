# Implicit state machines in this repository

Written 2026-11-06 from the code as it stands on branch `quiet-battery-checkpoint`.
None of these machines is declared as a state machine: no `enum State`, no transition table.
Each state is **derived** from a file on disk, a field in a JSON record, or a string
compared in an `if`. This page names them, shows where each state lives, and what moves it.

Read the diagrams as: box = state, arrow = transition, arrow label = what causes it.

## The short version

| # | Machine | Where the state lives | States | Owner |
|---|---|---|---|---|
| 1 | Quiet run (root) | `/run/tcc-gpu-quiet/<run-id>.json` + `result.json` | preflight → detached → step *i* → restored; valid / invalid | `scripts/gpu_quiet_run.py` |
| 2 | Per-step clock verdict | `result.json` → `steps[i].clock` | ok / mismatch / unverified-* | `gpu_quiet_run.verify_clock` |
| 3 | Clock reference | `data/gpu_quiet/reference.json` | missing / wrong profile / usable | `quiet.reference`, `run_quiet_battery.check_calibration` |
| 4 | Battery plan | `data/microbench/mechanisms/quiet/<label>/plan.json` | unplanned / planned; each unit ok / refused | `quiet.plan`, `run_quiet_battery.plan_battery` |
| 5 | Battery pack loop | in memory (`Progress.need`), rebuilt from disk | running → PASS / SPLIT / FAIL → DROP | `scripts/run_quiet_battery.py main` |
| 6 | Quiet step files | `<label>/<unit>/<quiet-run-id>/stepNN.json` | absent / written (never overwritten) | `quiet._step` |
| 7 | Unit attempts | label directories + `report/summary.json` | todo / partial (abandoned) / complete | `scripts/run_quiet_units.py` |
| 8 | Unit eligibility | `ladders.json` + `battery.json` | eligible / timing-blocked / execution-blocked | `quiet._eligible`, `quiet.units` |
| 9 | Experiment run | `data/results/<exp>/<run>/manifest.json` | gates → sweep → finished; aborted; resumable | `src/experiment/runner.py` |
| 10 | Run usage | manifest + `review.jsonl` | recorded / accepted / rejected | `src/experiment/review.py` |
| 11 | Data lifecycle | `LIFECYCLE.json` per run | rejected / ground_truth / iteration / duplicate → keep / archive / drop | `src/experiment/lifecycle.py` |
| 12 | Replay batch job | `captures/replay/<label>/` + `replay.json` | todo / partial / done / failed | `src/launcher/capture.py job_state` |
| 13 | Armed profile | `~/.tcc/armed.{json,env}` and their renames | disarmed / armed / used / stale | `src/launcher/arm.py`, `bin/tcc-launch.sh` |
| 14 | GPU lease + clock pin | `build/research-campaign.gpu.lock` (flock) + sysfs level | free / held / pinned / restored | `src/core/gpuclock.py` |
| 15 | Microbench stages | source-addressed build dir, qualification and calibration JSON | built → qualified → calibrated → timed | `fp32_vopd/run.py`, `benchmark/canary.py` |
| 16 | Guarded GPU process | `GpuRunResult.status` | ok / timeout / gpu_reset / crashed | `src/core/gpuguard.py` |
| 17 | Shaderbench pipeline row | row `status` | ok / faulted / batch_faulted / batch_died / missing | `src/benchmark/shaderbench.py` |
| 18 | Session | session manifest `status` | open / closed | `src/core/session.py` |
| 19 | Research increment | `docs/findings/<study>/INCREMENTS.md` (prose) | OPEN / DONE (recorded) / PARKED, × PASS / FAIL / NOT RUN / N/A | `.rules/WORKFLOW.md` |

How they nest, for the path that is active right now (Phase 1 quiet batteries):

```
run_quiet_units.py            (7)  one unit at a time, fresh label per attempt
 └─ run_quiet_battery.py      (3) reference → (4) plan → (5) pack loop → report
     └─ gpu_quiet_run.py      (1) one quiet run, root, ≤120 s, two steps
         └─ cli microbench mechanisms --mode quiet-step   (6) one step file per unit
             verdict per step (2); the run counts only if every step is "ok"
```

The experiment/replay path (9 → 10 → 11) is a separate pipeline over compiler statistics.

---

## 1. Quiet run (`scripts/gpu_quiet_run.py`, root)

**State record:** `/run/tcc-gpu-quiet/<run-id>.json`, rewritten by `save_state` after every
change that would need undoing. Fields that encode the state:
`orig_vt`, `od_touched`, `bench_pgid`, `watchdog_unit`, `restored`.
The evidence and verdict go to `data/gpu_quiet/runs/<run-id>/result.json`.

```mermaid
stateDiagram-v2
    [*] --> Preflight
    Preflight --> Refused: blocker (lease held, unrestored state file, game running, hot GPU…)
    Preflight --> Armed: state file written, apps closed
    Armed --> Detached: watchdog timer armed, chvt 9, graphical session inactive
    Armed --> Restoring: detach failed
    Detached --> StepSetup: next profile
    StepSetup --> StepRunning: profile applied, sync, settle 2 s, GPU idle
    StepSetup --> Restoring: not idle / budget exhausted
    StepRunning --> StepDone: child exits (bench_pgid cleared)
    StepRunning --> Restoring: junction temp near limit / timed out / SIGTERM / SIGHUP / Ctrl-C
    StepDone --> StepSetup: more profiles
    StepDone --> Restoring: exit≠0 / console switched / all steps done
    Restoring --> Restored: OD reset, level auto, chvt back, watchdog stopped
    Restored --> [*]: result.json valid = no abort AND every step clock == ok
```

What is implicit:

- **`restored` is the lock.** Any state file without `restored` blocks the next run
  (preflight) and blocks `--set` from touching clocks. `restore()` is idempotent: it returns
  the existing `restored` record if it is already set, so the `finally`, the watchdog timer
  and a manual `--restore` can all race safely.
- **`od_touched` decides what restore must undo** (OverDrive file reset only if an OD profile
  was applied). **`bench_pgid` non-null** means "a benchmark is running; kill its group on
  restore".
- **Valid is computed at the end**, not tracked: `aborted is None and all(step.clock == "ok")`
  (calibration has its own rule). An emergency Ctrl+Alt+F*n* is detected as `vt_ok = false`
  and invalidates the run.

## 2. Per-step clock verdict (`verify_clock`)

```
target missing                 → unverified-no-reference
< 20 under-load samples        → unverified-too-few-load-samples
sclk AND mclk within ±2%       → ok
otherwise                      → mismatch
```

Only `ok` counts. This is one reason a pack "fails" in machine 5 without any error message
from the benchmark itself.

## 3. Clock reference (`data/gpu_quiet/reference.json`)

```mermaid
stateDiagram-v2
    [*] --> Missing
    Missing --> Usable: --calibrate run valid under `max`, in-window signal
    Usable --> Stale: profile ≠ max, signal ≠ in-window, or kernel changed
    Stale --> Usable: recalibrate
```

The orchestrator calibrates automatically when it sees `Missing` or `Stale`
(unless `--skip-calibration`, which then errors). Plans size repetitions against this
file's `sclk_mhz`, so a recalibration silently changes the sizing of the **next** plan,
not of frozen ones.

## 4. Battery plan (`quiet/<label>/plan.json`)

Two levels of state:

- **Battery:** `plan.json` absent = unplanned; present = **frozen**. `quiet.plan` refuses to
  overwrite it; `plan_battery` reuses it and only checks that the requested units, profile
  and runs agree (`check_plan_units`). So **re-running the same command with the same label
  is "resume"**; a different label is "new battery".
- **Unit:** `status: "ok"` (gates, rehearsal and sizing passed) or `status: "refused"` with a
  `reason` (gate failed, step over the 36 s budget, twin bracket audit failed…). A refused
  unit stays refused forever under that label: the fix is a code/definition change plus a
  **fresh label**.

`quiet._step` and `quiet.report` both read this status: only `ok` units can be stepped,
refused units appear in the report with `valid_runs: 0`.

## 5. Battery pack loop (`run_quiet_battery.py main`)

**State:** `Progress.need[unit]` = valid runs still missing. It is not stored; it is
**recomputed from disk** at start (`runs − len(quiet.collect(...)[0])`), which is why a killed
orchestrator resumes correctly.

```mermaid
stateDiagram-v2
    [*] --> PackLive
    PackLive --> QuietRun: some unit in pack still needs runs
    PackLive --> NextPack: no live unit
    QuietRun --> PackLive: PASS (any unit gained a valid run) — failure count reset
    QuietRun --> PackLive: SPLIT (step overrun and >1 unit) — pack replaced by two halves
    QuietRun --> Retry: FAIL (no gain) — failures += 1
    Retry --> PackLive: failures < max_retries (default 3), sleep 3 s
    Retry --> Dropped: failures == max_retries
    Dropped --> NextPack: its units' need set to 0, remembered in `dropped`
    NextPack --> PackLive
    NextPack --> Report: all packs done
    Report --> [*]: exit 0 complete, exit 3 if any refused or dropped
```

Implicit details:

- **"Valid run" is defined in `quiet.collect`,** not here: the quiet run's `result.json` must be
  `valid`, every step `clock == ok`, identity/rotation/block files must match the plan exactly.
  An invalid run leaves files on disk but is skipped by `collect`, so it never counts.
- **A dropped unit is not a terminal state on disk.** Re-running the same command recomputes
  `need` from disk and tries again (the "Rerun the same command to resume" message).
- **Run labels are derived:** `p<pack>_r<min valid + 1>`, so the label of the next attempt
  depends on what is already on disk.

## 6. Quiet step files

Inside one quiet run, each (unit, block) gets exactly one
`<label>/<unit>/<quiet-run-id>/stepNN.json`. `_step` **refuses to overwrite** an existing one.
Odd blocks reverse the unit order and the combinations (the palindromic A/A). States per file:
absent → written. A partially written run is detected later by `collect` (`step files` must be
exactly `step00.json … step<N-1>.json`), not at write time.

## 7. Unit attempts (`scripts/run_quiet_units.py`, 2026-11-06)

One battery per unit, label `<prefix>_<unit>`, then `_a2`, `_a3`, …

```mermaid
stateDiagram-v2
    [*] --> Todo: no label directory for this attempt
    Todo --> Running: run_quiet_battery.sh --units U --label L
    Running --> Complete: summary.json lists U with valid_runs ≥ required_runs
    Running --> Partial: anything else (stopped, dropped, refused)
    Partial --> Todo: next attempt number (fresh label, never topped up)
    Complete --> [*]
```

- **Skip rule:** a unit is skipped if *any* `--done-labels` battery or any of its own earlier
  attempts reports it complete.
- **"Partial" is not written anywhere.** It is "the directory exists and the summary does not
  say complete". A directory with no `report/summary.json` (orchestrator killed before the
  report) also reads as partial, so the next invocation starts `_a2` rather than resuming the
  same label. This is deliberate (no rescue reruns), but it is the most surprising transition
  in the whole repository: machine 5 would resume, machine 7 abandons.

## 8. Unit eligibility (ladder → unit)

From `ladders.json` and `battery.json`:

```
execution_blocked_values set          → not a unit (cannot even run)
timing_blocked and not overridden     → not a unit (battery refuses if named explicitly)
timing_blocked but in timing_block_overrides → unit
otherwise                              → unit
clock_twin block present               → twin unit (#clk1/#clk2 slots, twin_warmup)
```

Changing `timing_block_overrides` changes which units exist, which is why editing
`battery.json` during a battery breaks plan identity.

---

## 9. Experiment run (`src/experiment/runner.py`)

**State record:** `manifest.json`, re-saved by `_flush()` after every gate and every
(game, arm). The decisive fields: `finished_at`, `bite_checks[].status`, `null_check.status`,
`coverage[]` (each with `status` and `coverage_status`), `join_report[].status`,
`pending_append`.

```mermaid
stateDiagram-v2
    [*] --> Identity: manifest created, device limits read
    Identity --> Bite
    Bite --> Aborted: any arm fail / vacuous / error, or unaudited without --allow-unaudited
    Bite --> Null: every non-control arm pass
    Null --> Aborted: control vs itself moved
    Null --> Sweep: pass (or no null arm)
    Sweep --> Sweep: next (game, arm): ok or failed, coverage pass/fail
    Sweep --> Paused: free disk < min_free_disk_gb before a title
    Sweep --> Finished: all titles done, summaries written
    Aborted --> [*]: finished_at SET (not resumable)
    Paused --> Sweep: --resume run_id
    Finished --> [*]: finished_at set
```

Implicit details worth knowing:

- **An aborted gate writes `finished_at`.** So "finished" does not mean "succeeded"; it means
  "will never be resumed". A disk stop (`Paused`) and a crash do *not* write it, and those
  are the only resumable states.
- **Resume preconditions (`_resume_state`)**: no `finished_at`; replayer, Mesa commit,
  definition/profile hashes, device limits, games, arms and session unchanged; bite/null had
  completed and passed for every gated arm. Otherwise `ResumeError`.
- **`pending_append = [game, arm]`** is a two-phase-commit marker: set before appending
  observations, cleared after. On resume, a non-empty marker means the append may be half
  done, and those rows are dropped and the pair replayed.
- **Per-pair labels are fresh** (`_fresh_label` → `<label>.rN`), so a resumed pair never
  overwrites the interrupted pair's session files.

## 10. Run usage (`src/experiment/review.py`)

Derived on every read, never stored:

```
gate_failures(manifest) non-empty         → rejected   (feedback cannot override)
  bite in {fail, vacuous, error, unaudited}, null fail, join fail,
  any outcome failed, any coverage_status fail
standing negative feedback in review.jsonl → rejected
≥1 positive and nothing rejecting           → accepted
otherwise                                   → recorded   (legitimate: measured, not checked)
```

A negative entry is withdrawn only by a later entry naming it, with a note.
`review.jsonl` is append-only, so the history of the status is reconstructible.

## 11. Data lifecycle (`src/experiment/lifecycle.py`, `tcc data plan|apply`)

```mermaid
stateDiagram-v2
    direction LR
    [*] --> rejected: gate failure or no finished_at
    [*] --> iteration: corpus_mode == iteration
    [*] --> ground_truth: finished full run
    ground_truth --> keep_local: newest per (experiment, mode, title set)
    iteration --> keep_local: newest per (experiment, mode, title set)
    ground_truth --> duplicate: older, same arms+titles, every per-title mean within 0.5%
    iteration --> duplicate: same rule
    duplicate --> drop_bulk
    rejected --> archive
    ground_truth --> archive: older, not a duplicate
    iteration --> archive: older, not a duplicate
```

- Class and action are recomputed on every `plan`; the only persisted outcome is
  `LIFECYCLE.json` in the run directory (written by `apply`, not by dry run).
- **Archive is three-state on disk:** `<run>.tar.zst.partial` (being written) → `<run>.tar.zst`
  (listing verified) → `LIFECYCLE.json` with `archive_sha256`. A second `apply` reuses a
  prior archive only if `LIFECYCLE.json` names it and its sha256 still matches
  (`prior_archive`), and then deletes only bulk listed in it and not newer than it.
- A session shared by several runs keeps its bulk while any of them is `keep_local`.

The microbenchmark side has its own, separate rule set in
`src/microbench/mechanisms/retention.py` (keep the newest battery that measured a unit with its
required runs; keep anything a tool or document names). Same idea, different machine.

---

## 12. Replay batch job (`launcher/capture.py`)

`job_state(session_root, label)`, derived from the replay directory:

```
replay.json present, returncode 0, no gpu_reset → done
replay.json present, otherwise                   → failed
directory present, no replay.json               → partial
nothing                                          → todo
```

`replay_batch` runs only `todo` jobs. `failed` and `partial` are kept as evidence and never
retried. The batch **stops** (not skips) on a GPU reset or when free disk would fall under
`min_free_disk_gb + 1`; rerunning the command resumes at the first `todo`.

## 13. Armed profile (`launcher/arm.py` + `bin/tcc-launch.sh`)

```mermaid
stateDiagram-v2
    [*] --> Disarmed
    Disarmed --> Armed: tcc arm (writes ~/.tcc/armed.json + armed.env)
    Armed --> Used: game launched, one-shot → files renamed *.used
    Armed --> Stale: launch after TTL (default 240 min) → armed.env renamed *.stale, game untouched
    Armed --> Armed: launch of a different appid → game untouched, file kept
    Armed --> Disarmed: tcc disarm
    Used --> Armed: tcc arm again
    Stale --> Armed: tcc arm again
```

The state is just *which filename exists*. The wrapper runs inside pressure-vessel, so it
cannot parse JSON; it reads only the flat `armed.env`.

## 14. GPU lease and clock pin (`core/gpuclock.py`)

```
free ──flock -n──▶ held ──set profile_peak + verify top sclk entry──▶ pinned
                     │                                   │ fail: record failed step, restore
                     └──────────── finally: level auto, record restore ◀──┘
```

- The lease is an `flock` on `build/research-campaign.gpu.lock`; it disappears with the
  process, so there is no stale-lock state. A second acquire in the same process raises.
- `gpu_quiet_run.py` preflight reads the same lock and refuses while it is held.
- `fp32_vopd.dispatch(mode="time")` refuses unless the lease is held **and** a timing or
  exploratory context flag is active: the "am I allowed to time" state is a module global.

## 15. Microbenchmark stage gates (fp32_vopd, BK-001 canary)

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Built: build dir named by source digest (refuses if it exists)
    Built --> Qualified: qualify — outputs re-checked, negative controls fail, pair present/absent
    Qualified --> Calibrated: A/A under the pinned clock, recorded with qualification_sha256
    Calibrated --> Timed: B/C contrast, every block behind gpuenv preflight + clock pin
    Built --> Built: source change → different directory (old qualification no longer matches)
```

Each later stage **re-verifies** the earlier one from disk (sha256 of the qualification file,
build source identity, driver identity, raw evidence unchanged), so any edit silently moves
you back to `Built`. Run directories are immutable: an existing directory is a refusal.

## 16. Guarded GPU process (`core/gpuguard.py`)

Precedence, applied after the child exits and 0.5 s of waiting for dmesg:

```
reset found in dmesg        → gpu_reset   (wins over everything)
killed after timeout        → timeout
returncode ≠ 0              → crashed
otherwise                   → ok
gpu_reset_detected: True / False / None   (None = dmesg unreadable, not "no reset")
```

## 17. Shaderbench pipeline row (`benchmark/shaderbench.py`)

```
batch faulted (gpu_reset or GPUVM fault in stderr) → every row: batch_faulted; missing rows: faulted
process died / no rows                            → missing rows: batch_died
row absent otherwise                              → missing
row present                                       → ok
```

The invariant is "a pipeline never vanishes": every requested hash gets a row with some status,
so the coverage denominator cannot shrink silently.

## 18. Session (`core/session.py`)

`open` on create, `closed` by `close()`. Experiment runs, batteries and quiet steps attach
artifacts to an open session; a battery reuses the session named in its `plan.json`.

## 19. Research increment (`.rules/WORKFLOW.md`)

Human-maintained, in Markdown. Two **independent** axes:

- process: `OPEN` → `DONE (recorded)` or `PARKED`; at most one increment `OPEN`;
- validity per gate: `PASS` / `FAIL` / `NOT RUN` / `N/A`.

`DONE (recorded)` with a `FAIL` gate is a normal, honest end state.

---

## Patterns that repeat (and where they surprise)

1. **"File exists" is the state.** Plans, step files, build dirs, run dirs, archives and
   armed files all refuse to be overwritten. Consequence: to retry something that was
   frozen wrong, you change the **label**, never the file.
2. **Resume = recompute from disk.** Batteries, experiment sweeps and replay batches keep no
   progress counter; they rebuild "what is done" from records each start. Safe after crashes,
   but a record that is present-but-invalid (partial quiet run, `partial` replay) is skipped,
   not repaired.
3. **Two different resume policies for the same unit.** `run_quiet_battery.py` with the same
   label resumes missing runs; `run_quiet_units.py` treats any incomplete label as abandoned
   and starts `_aN`. Know which one you are calling.
4. **"Finished" ≠ "good".** `finished_at` on an aborted experiment, `restored` on an aborted
   quiet run, `DONE (recorded)` on a failed increment: all mean "closed", not "passed". The
   pass/fail lives in a separate field (`gate_failures`, `valid`, gate verdicts).
5. **Derived verdicts are never stored** (`usage_status`, lifecycle class, `job_state`,
   unit completeness, run validity in `collect`). If the rule changes, every old record is
   re-judged under the new rule on the next read, except where a manifest records the rule
   it was judged by (eligible vs raw coverage, plan-time telemetry interval).
6. **Watchdog redundancy.** The quiet run has three independent paths to `Restored`
   (`finally`, systemd timer, manual `--restore`) converging on one idempotent function; the
   `restored` field is what makes that safe.
