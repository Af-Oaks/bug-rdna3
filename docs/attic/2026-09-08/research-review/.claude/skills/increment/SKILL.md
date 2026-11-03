---
name: increment
description: Drive one unit of research from picking the question to writing its record, following docs/WORKFLOW.md. Use when the user asks what to work on next, wants to start or continue or close a piece of research, says they are stuck choosing between routes, or when a run has finished and its result needs to be written down.
---

# Running one increment

## Why this exists

The blocker on this project has never been a missing experiment. It is that
[corpusToResearch](../../../docs/corpusToResearch.md) holds ~50 defensible routes
and choosing among them at every sitting cost more than running them, so tests
stopped happening. [WORKFLOW](../../../docs/WORKFLOW.md) fixes that by allowing a
choice at exactly one point. This skill executes that file; it does not replace it.

**Read `docs/WORKFLOW.md` before acting.** Everything below assumes it.

## First: where are we?

```bash
sed -n '/^## Board/,/^## Known/p' docs/WORKFLOW.md
```

- A row is `OPEN` → you are resuming it. Find its phase from what the record
  already contains. **Do not re-pick.**
- No row is `OPEN` → phase 1 is legitimate.

Rule W1 is not advisory. If the user asks to start something new while a row is
`OPEN`, say which increment is open and offer two options: finish it, or park it
with a recorded reason. Appending the new idea to `corpusToResearch.md` as a row
is the third, and usually the right one.

## Phase by phase

**1 · PICK.** Only from `NOW` rows, or `NEXT` whose prerequisite the last record
shows as met. Smallest first. Tie-break: unblocks the most `GATED` rows → needs no
new code → reuses a frozen input. Rewrite `currentResearch.md` to that one
question. Never "the most interesting one".

**2 · FREEZE.** Write the board header before running anything, including the
**drop-the-route condition** — the outcome that would end the route. An increment
without one is a fishing trip. Commit `config/experiments/<id>.toml`; an
uncommitted definition is exploratory by construction and the runner is right to
label it. Cite a source? → skill `claim-audit` first.

**3 · RUN.** Through the CLI only, so `run_recorded()` and `profile_env()` capture
provenance. New or edited profile → skill `profile-audit`. Any timing → skill
`bench-deterministic`. Touching a game install → skill `foz-capture` first.

**4 · GATE.** The five gates in `docs/METHODOLOGY.md`. A failed gate is a result:
record *which* and *why*. `--skip-bite` / `--skip-null` / `--allow-unaudited` are
for re-runs where the gate already passed in the same session. Using one to get
past a currently-failing gate produces a fabrication, not a datum.

**5 · RECORD.** Append to § Increment log using the template at the bottom of
`WORKFLOW.md`. Include raw denominators, regressions and nulls. Then update
`ONGOING.md` § Next action, `session note`, `session close`, and:

```bash
./build/venv/bin/python scripts/lint_repo.py
```

Code changed? → skill `context-sync`. Changed what the proposal may claim? →
skill `preproject-build`.

**6 · DECIDE.** Exactly one move — advance, close, open, or park — then stop.
Update the board. Do not queue two.

## Closing an increment honestly

An increment closes `DONE` when its record is written. A null, a regression, a
failed gate, and "the prerequisite turned out not to be met" are all successful
closes. The only failure mode is an unwritten one.

When a route is *closed* rather than advanced, edit its row in
`corpusToResearch.md` to say what closed it and link the record. A precise null
closes a route permanently; it does not oblige anyone to find a positive result
somewhere else.

## What not to do

- Do not open a second increment because the first is slow or disappointing.
- Do not promote a `GATED` row without pointing at the record that met it.
- Do not edit a closed record. Append a follow-up entry.
- Do not let phase 5 wait for a better result. Two paragraphs today beat a perfect
  write-up that never lands.
- Do not treat this skill's existence as progress. A refactor, a skill and a
  report generator are not research results (`corpusToResearch` R-14).
