# Standing job — keep TCC part 1 gathering current (second agent)

Assigned by the user 2026-11-02. Role: a second agent whose recurring job is to keep the
project's TCC part 1 material up to date while the coordinator (the agent running the
microbenchmark battery) works. Phase: **gathering for the test phases, without confidence**:
build and test tools, collect information, label everything by status. No thesis claims.

## Each cycle

1. **Read** (in order, only what changed since the last cycle — `git log --since` and the
   change log at the bottom of [TCC1_OUTLINE](../TCC1_OUTLINE.md)):
   `ONGOING.md`, `docs/currentResearch.md`, new sections of
   `docs/findings/rdna3-behavior/INCREMENTS.md`, `docs/findings/uplift-dissection/`,
   battery reports under `data/microbench/mechanisms/quiet/*/report/` (local, not in git).
2. **Update [TCC1_OUTLINE](../TCC1_OUTLINE.md)**: for each of the advisor's seven sections,
   refresh the mini-summaries (2–4 lines each, with links to the evidence), move items
   between statuses (`gathered` → `tool built` → `pilot` → `qualified`, or `open`) and list
   the gaps. Add one dated line to its change log.
3. **Fill one gap per cycle** when it needs no GPU: e.g. a related-work positioning row with
   a checked citation (`claim-audit` skill), a draft figure description for the Section 2
   example, a TCC2 schedule step with its dependency. Write it in `docs/` (never in
   `.rules/`), labelled `draft`.
4. **Report** in 5 lines at most: what changed, which statuses moved, the gap filled, and
   anything that contradicts the outline.

## Mini-summary format

`- **Topic** (status): one or two sentences of what is known, with the number and its unit,
then the link. A limitation if it changes how the item can be used.`
Numbers come from a linked record (INCREMENTS, LEDGER, a report file); never from memory.

## Boundaries

- No GPU work: no quiet runs, no `scripts/clock/*.sh`, no timed dispatches. The coordinator
  owns the battery, `ONGOING.md` and `docs/currentResearch.md`; propose changes to them in
  the report instead of editing ([COLLABORATION](../../.rules/COLLABORATION.md)).
- Do not edit `INCREMENTS.md`/`LEDGER.md` entries or source code owned by another agent;
  append a dated correction only with evidence.
- Do not write a proposal revision or LaTeX unless the user asks (`preproject-build` skill;
  `docs/faculdade/` is local-only and gitignored).
- No confidence language ("shows", "proves", "causes") for anything below `qualified`;
  use "pilot measured", "candidate", "static count".
- Run `./build/venv/bin/python scripts/lint_repo.py` before finishing a cycle. Commit only
  when the user has authorized commits for that cycle.

## Where things are

| Need | Look in |
|---|---|
| Thesis question, corrections owed to proposal v5 | `docs/PREMISE.md` |
| Static corpus arm, profiles | `docs/ARM1_CORPUS.md` |
| Controlled microbenchmark arm | `docs/ARM2_COMPILER.md`, `docs/plans/RDNA3_MICROBENCH_SUITE_GOAL.md` |
| Best/worst/middle titles and their shader features | `docs/findings/uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md` |
| Quiet-run and clock method | `.rules/GPU_CLOCKS.md`, `docs/plans/GPU_QUIET_RUN_AND_CLOCKS.md` |
| Battery results (per batch label `qf01_bNN`) | `data/microbench/mechanisms/quiet/<label>/report/` |
| Related work | `docs/BIBLIOGRAPHY.md` |
