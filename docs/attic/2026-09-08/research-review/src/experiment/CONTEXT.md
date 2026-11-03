# `experiment/` — a run you decided on before you saw the numbers

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/experiment/` updates this file in
> the same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists

For a year the repo had excellent instruments and one result. That was not a
tooling shortage — it was a missing noun.

An *experiment* lived in prose: `E2.1`…`E2.6` and `A1.1`…`A1.5` were paragraphs
in `docs/`, and running one meant typing `fossilize-replay` three times by hand.
The consequence is on the record: the Sol Cesto ablation, the strongest number
the project had before September 2026, was produced outside the session, outside
`run_recorded()`, outside the artifact registry and outside the ledger — because
there was nothing to run it with. The measurement rules in REPOCONTEXT were not
ignored; they were unreachable.

This package makes the experiment a real object: declared in a file, executed by
one command, written to a store that is versioned.

## The second reason, which matters more

The corpus is 18 games, the stats table has ~19 numeric columns, and there are
half a dozen profiles. That is several thousand possible comparisons. **Picking
which one to report after seeing the data is how a careful person produces a
false finding**, and no amount of care prevents it, because the selection
happens in the moment of noticing.

So an experiment file states its hypothesis, its primary metric and its
acceptance criteria *before* the run, and `is_committed()` checks the definition
was committed to git when the run started. It is not enforced — a run with an
uncommitted definition proceeds and is stamped `exploratory` in its manifest, so
the honest label travels with the data instead of depending on memory.

## The three files

### `registry.py` — what an experiment is

Loads `config/experiments/<id>.toml`, and validates the things that would
otherwise fail three hours in: every arm has a profile, the control is one of
the arms, the id matches its filename. `games = ["all"]` resolves at run time so
adding a game does not mean editing every experiment.

It also owns **`BiteSpec`**, and that is the more interesting half.
REPOCONTEXT's standing rule — *prove a profile changes the emitted code before
trusting a null from it* — was written after `RADV_DEBUG=novopd` was found to
name a token that exists nowhere in Mesa, where `parse_debug_string` ignores
unknown tokens silently. A `[bite]` block in a profile TOML is that rule written
as an assertion the runner can check: *this metric, compared against this
baseline, must be zero / non-zero / different, on at least this fraction of
stages*.

A profile with no `[bite]` block is **unaudited**, and the runner refuses to use
it as an arm unless told to. That is deliberately uncomfortable.

### `runner.py` — the gates, in order

The order is the design:

1. pre-registration (reported)
2. **bite** — each arm actually changes the emitted code
3. **null** — the control against *itself* comes out zero
4. the sweep — every (game, arm), each replay through `run_recorded`
5. **join** — the arms actually joined, per game
6. report, against criteria written before the run

Gates 2, 3 and 5 each exist because their absence already cost something: two
inert profiles, a null verdict that was run once by hand, and an ablation joined
on the shader `Hash` that silently kept 13 of 300 stages.

**The subtlest guard is in gate 2, and it was found by running it.** A bite
assertion can pass for the wrong reason: "VOPD is zero" is true of wave64
content whether or not the knob works, because wave64 forbids dual-issue in the
first place. So for the absolute assertions the runner also computes the
*baseline's* fraction, and rejects the check as **vacuous** if the baseline
already satisfies it. A check that cannot fail is worth less than no check,
because it looks like evidence. This is why `stock-novopd` deliberately carries
no `[bite]` block and `stock-wave32-novopd` exists instead.

### `results.py` — the store

**Long format**, keyed `(experiment, run_id, game, arm, pipeline_hash, stage,
metric, value)`. A wide per-session CSV can say "these two tables differ"; it
cannot say "group the wave64 fraction by cohort and api across 18 games and 5
arms", which is the question Arm 1 actually asks. Wide tables are a view.

`subgroup_size` and `provenance` ride on **every** row as covariates rather than
as metrics of their own. VOPD read without the wave size is unreadable — VOPD
exists only on wave32 — and a `steam_precache` pipeline was never proven to have
been compiled on this machine. A reader who has to join to find that out will
sometimes not bother.

**Append-only and versioned.** `data/` is gitignored in full, so before this
existed no measurement was under version control and a number could change
between two readings with nothing detecting it. `data/results/` is exempted.
Re-running writes a new `run_id`; nothing is overwritten.

The manifest records the Mesa commit. ACO pass order is not ABI, and the whole
structural claim in Arm 2 depends on `schedule_vopd` running after register
allocation — a Mesa bump could move it and silently invalidate every result that
did not say which tree produced it.

## Ground rules a future change must not break

- Every replay goes through `stats.run_profile` → `foz.replay_stats` →
  `provenance.run_recorded`. Never build an environment or a subprocess here.
- The join key is `(pipeline_hash, stage)` — the stage is Fossilize's
  `Executable name`. **Never the shader `Hash`**: it changes when the code
  changes, so joining on it keeps only the stages the ablation did not affect.
- A gate reports; it does not silently repair. A failing join rate is printed
  and stored, never worked around by lowering the floor at run time.
- The acceptance criteria are read from the file and printed with the result,
  including when they were not met.

## Known problems, costs, and things I would flag

1. **The bite and null gates cost four extra replays per run.** On solcesto that
   is minutes; on the full 18-game corpus it would be substantial, and both
   gates currently pilot against the *first game in the list* rather than a
   deliberately chosen small one. `--skip-bite` / `--skip-null` exist for
   re-runs in the same session, and they are exactly the flags that will be
   reached for too easily.
2. **`run()` is one long function with the gates inline.** It reads in execution
   order, which is why it was written that way, but it is ~120 lines and the
   flush-on-abort pattern is repeated five times.
3. **Nothing evaluates the acceptance criteria.** They are prose, printed
   alongside the result for a human to judge. That was chosen over a machine
   predicate — forcing criteria into a predicate produces criteria shaped like
   predicates rather than like science — but it does mean the verdict is never
   recorded in the manifest, only the inputs to it.
4. **`_join_report` picks the primary metric, or the alphabetically first if it
   is absent.** For a single-arm census the join concept is meaningless and the
   experiment sets `min_join_rate = 0.0` to say so; a reader glancing at a
   100% join rate on a one-arm run may think something was verified.
5. **`group_summary` attaches `cohort` and `api` from the game TOMLs at read
   time**, so a summary regenerated after those files are corrected will differ
   from the one written during the run. That is intended — most games still say
   `api = "unknown"` — but two summaries of the same `run_id` can disagree, and
   only the observations are immutable.
6. **A sweep writes one session for all games.** `session.game` is therefore
   "corpus" rather than any real title, and `foz.resolve_foz`'s session-scoped
   precedence is bypassed by `foz_for_game`. Two mechanisms now answer "which
   database", which is the coupling REPOCONTEXT warns about; they agree today
   because both prefer the merged corpus, and nothing enforces that they keep
   agreeing.
