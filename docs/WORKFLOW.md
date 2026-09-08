# Workflow — how the work advances, one increment at a time

**Created 2026-09-07.** This is the tenth document in `docs/`, and the only one
about *procedure* rather than *evidence*. [METHODOLOGY](METHODOLOGY.md) says what
makes a result valid. This file says **what you do next, in what order, and where
you write it down**. Read it when you sit down and when you stand up.

The problem it solves is named in [corpusToResearch](corpusToResearch.md) R-14:
there are more defensible routes than time, and choosing between them at every
sitting has been costing more than running them. So choice is not free here. It
happens at exactly one place in the loop, once per increment, from a closed list.

---

## The two standing rules

**W1 — One open increment.** At most one increment is `OPEN` on the board below.
While one is open, [corpusToResearch](corpusToResearch.md) is closed for
selection. A new idea during an open increment is appended there as a row and is
not acted on. Nothing else is a legitimate reason to switch.

**W2 — An increment ends in a written record, not in a result.** A null, a
regression, a failed gate and a "the prerequisite is not met" all close an
increment successfully, provided phase 5 is written. Only an *unwritten*
increment is a failure. This is what makes the log trustworthy later.

---

## The loop

Six phases. You may not skip forward; you may abort to phase 5 from anywhere.

### 1 · PICK — the only decision point

Open [currentResearch](currentResearch.md). If it names an unfinished increment,
that is your increment; go to phase 2. Otherwise pick **one** row from
[corpusToResearch](corpusToResearch.md) whose state is `NOW`, or `NEXT` whose
prerequisite the last record shows as met. Prefer the smallest. Then rewrite
`currentResearch.md` so it describes only that question.

> Tie-break, in order: (a) it unblocks the most `GATED` rows; (b) it needs no new
> code; (c) it reuses a frozen input you already have. Never "the most
> interesting one".

### 2 · FREEZE — commit to the answer shape before you can see it

Write the increment's header block on the board *before* running anything:
the question, the arms, the input and its hash, the primary metric, and **what
outcome would make you drop the route**. Freeze the experiment definition in
`config/experiments/<id>.toml` and commit it. An uncommitted definition makes the
run exploratory by construction — the runner labels it so, and that label is
correct, not a nuisance.

*Skill:* `run-experiment` (defining) · `claim-audit` (if the freeze cites a source).

### 3 · RUN — no hand-driven steps

Everything that touches the GPU or the corpus goes through the CLI so that
`run_recorded()` and `profile_env()` capture provenance. Typing a `RADV_PERFTEST`
export into a shell produces a number with no environment record, and that number
cannot be used.

```bash
./build/venv/bin/tcc doctor                         # environment still sane
./build/venv/bin/tcc experiment show <id>           # read the frozen definition
./build/venv/bin/tcc experiment run  <id> --session-game <slug>
```

*Skill:* `bench-deterministic` (any timing) · `profile-audit` (any new/edited
profile) · `foz-capture` (before touching a game install).

### 4 · GATE — the run is not evidence until these pass

The five gates are defined in [METHODOLOGY](METHODOLOGY.md) § *Five experimental
gates*: identity/input, instrument-effect and null, coverage and joins, correct
execution and timing, interpretation and replication.

**A failed gate is a finding.** Record which gate, and why. `--skip-bite`,
`--skip-null` and `--allow-unaudited` exist for re-runs inside a session where the
gate already passed; using one to get past a gate that is failing turns the run
into a fabrication.

### 5 · RECORD — append to the log at the bottom of this file

Use the template. Two paragraphs and a table beat a perfect write-up you postpone.
Then update `ONGOING.md`'s *Next action* and close the session:

```bash
./build/venv/bin/tcc session note <id> --text "..."
./build/venv/bin/tcc session close <id>
./build/venv/bin/python scripts/lint_repo.py
```

*Skill:* `context-sync` (if any code changed) · `preproject-build` (if this
increment changed what the proposal can claim).

### 6 · DECIDE — one move, then stop

Exactly one of: **advance** (same route, next increment), **close** (the route is
answered — mark the row and say what closed it), **open** (a prerequisite is now
met, promote one `GATED` row to `NEXT`), or **park** (record what was missing).
Then return to phase 1. Do not queue two moves.

---

## Where things get written

| What you produced | Where it goes | Never |
|---|---|---|
| The active question | `currentResearch.md` (replace) | Never two questions |
| A new route or idea | `corpusToResearch.md` (append a row) | Never acted on while W1 holds |
| A finished increment | This file, § Increment log | Never only in a session note |
| A number from a run | `data/results/<id>/<run>/` + the record's table | Never retyped into prose without its run id |
| A new source | `BIBLIOGRAPHY.md`, after `claim-audit` | Never cited before it is audited |
| A new term | `GLOSSARY.md` | Never redefined per-document |
| A superseded document | `docs/attic/<YYYY-MM-DD>/` + manifest entry | Never deleted |
| Current state, one screen | `ONGOING.md` | Never the increment history |

---

## Board

`OPEN` = in progress · `DONE` = record written · `PARKED` = stopped, reason recorded.
**W1 permits one `OPEN` row.**

| # | Route | Question | State | Record |
|---|---|---|---|---|
| I-001 | A1-01 / A1-02 / A1-03 | Under one frozen Sol Cesto snapshot, what do A/B/C change in emitted code? | OPEN | — |

---

## Known limitations of the instrument

Recorded here so an increment does not rediscover them.

- **GPU clocks are not pinned.** Nothing in `src/`, `bin/` or `config/` sets
  `power_dpm_force_performance_level`. Wall-clock GPU timing on this card
  therefore drifts with thermals and power state across a long run. Until the
  `bench-deterministic` skill's pinning step is used, timing contrasts must be
  order-balanced and interpreted as paired ratios only — never as absolute times.
- **`bench shaders` trims the worst repetition by default** (`--repetitions 4
  --trim-worst 1`). METHODOLOGY requires the untrimmed paired analysis as primary.
- **`nosched` cannot isolate the VOPD window** — it disables the VOPD and ILP
  schedulers too (`aco_ir.cpp:35`). Use `nosched-vopd`.
- **A green exit code is not correctness.** Compute results need an output oracle.

---

## Increment record template

```markdown
### I-0NN · <route ids> · <state>
**Question.** One sentence.
**Frozen.** Definition <path>@<commit> · input <slug> <hash> · primary metric <m>
· drop-the-route condition: <what outcome would end this route>.
**Run.** <commands> → session <id>, results <path>.
**Gates.** 1 ✓/✗ · 2 ✓/✗ · 3 ✓/✗ · 4 ✓/✗ · 5 ✓/✗  — for each ✗, which and why.
**Result.** The table, with raw denominators. Regressions and nulls included.
**Reading.** What it licenses. What it does not.
**Move.** advance | close | open | park — and the one next action.
```

---

## Increment log

*Newest last. Append only; correct by adding a follow-up entry, never by editing
a closed record.*

<!-- first record goes here when I-001 reaches phase 5 -->
