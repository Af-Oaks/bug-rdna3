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

The corpus is 22 games, the stats table has ~19 numeric columns, and there are
half a dozen profiles. That is several thousand possible comparisons. **Picking
which one to report after seeing the data is how a careful person produces a
false finding**, and no amount of care prevents it, because the selection
happens in the moment of noticing.

So an experiment file states its hypothesis, its primary metric and its
acceptance criteria *before* the run, and the manifest records **exactly which
definition and profiles** the run used: `registry.definition_identity()` stores
the sha256 of the definition and of every arm's profile, the repository HEAD, and
which of those files were uncommitted.

**Changed 2026-10-05, at the user's direction.** Until then `is_committed()`
checked git status and stamped any run with an uncommitted definition
`exploratory: not reportable`. The audit found it both too strict (it withheld
valid data purely for git state) and too weak (it stored one boolean about one
file at one moment, never which content produced the result, so edited profiles
passed). Old manifests keep their `exploratory`/`definition_committed` fields;
they are never rewritten.

The replacement separates *recording* from *using*:

- **Every run is a result.**
- **`review.py`** decides use. Cross-checks are appended to the run's
  `review.jsonl` as positive or negative feedback, and the status is derived:
  `rejected` if any bite/null/join/sweep gate failed or any negative feedback
  stands; `accepted` if at least one positive and nothing rejecting; otherwise
  `recorded`. Gate failures cannot be overridden by feedback, because a null from
  an inert knob means nothing however it is argued. A negative can be withdrawn
  only by a later entry that names it and says why.

**Pipeline coverage is a gate (2026-10-06).** Each `(game, arm)` outcome records
`payload_pipelines`, `replayed_pipelines` and `pipeline_coverage`, measured against the
title's replayable pipelines. Below the definition's `min_pipeline_coverage` (default
0.90, the user's bar) the run is rejected by `review.py`, whatever feedback says. The
join gate could never catch this: when the replayer drops a pipeline it drops it from
every arm, so the arms keep agreeing while the sample vanishes. A1.1 and A1.2 passed a
100% join with several titles under 5% coverage.

**The gate divides by device-eligible pipelines (2026-10-07).** Raw coverage (over every
payload pipeline) is still recorded as `pipeline_coverage`, but the gate reads
`eligible_coverage`: replayed over the pipelines `shader_extractor.fozgraph` proves this
device can build, with the excluded counts per reason in `ineligible`. cs2 read 52.5%
raw and 99.7% eligible; the difference is libraries absent from Steam's precache and D24
depth formats RDNA3 lacks, which no replayer can recover. The device's unsupported
formats are read before the first gate (a missing `vulkaninfo` fails in seconds) and
recorded in the manifest's `replay_device`. Manifests from before this change gated on
raw coverage and are read as they were written.
Rows compiled through the D24 remap (patch 0006, when `replay_remap_d24` is on) carry
the covariate `format_remapped`; where the D32 twin is also in the corpus they duplicate
it, so analyses can include, exclude or deduplicate them.

**Resume (2026-10-09).** `run(..., resume=run_id)` / `--resume` continues an unfinished
run: `_resume_state` refuses unless replayer binary, Mesa commit, definition/profile
hashes, device limits, games, arms and session all match and the bite/null gates had
completed; completed pairs are kept (rebuilt from their tidy tables for the join and the
summaries), the rest replay under `_fresh_label` (`<label>.rN`). The manifest is saved
after every pair, and `pending_append` marks an observations append in flight so a crash
inside it is undone by `results.drop_rows` instead of duplicated.

**Drive backup (2026-12-13, user request).** `drive_backup.py` (`scripts/drive_backup.py`,
installed by `scripts/install_drive_backup.sh` as a git post-commit hook and a daily
systemd user timer) mirrors the whole project folder to `google:TCC_bug_amd` with rclone.
Drive cannot take `data/`'s 1.8 M small files one by one, so files under `data/` and `lib/`
smaller than 32 MiB are packed into `.tar.zst` bundles staged on `/mnt/SataSSD`; bigger
files (`.foz`, `.rgp`, `.gfxr`) are mirrored as themselves, git history goes up as a
`git bundle`, `.venv/` and `build/` are left out as rebuildable. Bundle boundaries are
content-defined (`_cut`) because run directories are named by label, not time: a new run
rebuilds only its own group. Nothing on Drive is destroyed — a sync moves what it replaces
into `_replaced/<stamp>/`, pruned after 30 days. It stops while the GPU lease is held,
reading `/proc/locks` so the lease itself is never taken. An unreadable file (root-owned
0600 output of a root-run step) is logged and skipped rather than failing its bundle.

**Run lifecycle (2026-10-10).** `lifecycle.py` / `tcc data plan|apply` (skill
`data-lifecycle`) evaluates every run: `rejected` (gate failed or unfinished), `ground_truth`,
`iteration`, or `duplicate` (same experiment, arms, mode and titles as a kept run, every
per-title metric mean within 0.5%). The newest non-rejected run per (experiment, mode,
title set) stays local; other runs are archived to `[paths] archive_dir` as verified
`.tar.zst` before their bulk (observations, session `stats/`) is removed; duplicates lose
bulk without archiving (user-authorised). Records stay; each touched run gets
`LIFECYCLE.json`; `data/results/_master/master.csv` indexes every run × title × arm with
per-metric means and SVG charts. First apply: 7 runs archived, 21.6 GB freed.
A later apply reuses a run's earlier archive when its `LIFECYCLE.json` names one whose
sha256 still matches (`prior_archive`), and then removes only bulk the archive lists and
that is not newer than it (2026-11-05: the second apply had stopped on the overwrite refusal).
Experiments may name a `pilot` title for their gates (UD1: solcesto).
The runner stops before a title when free disk is under `min_free_disk_gb` (resumable).

**Iteration batches (2026-10-10).** `iteration.py` builds, from a finished census, a
per-title iteration set: the greedy cover of pipelines reaching every distinct executable
signature (all statistic columns, not just RADV's code hash), sampled to a compile budget by
water-filling (default 35,000 census core-seconds; deterministic hash-order sample), written
as a hash-only whitelist with `fozgraph.write_whitelist` plus `iteration.json`.
`run(..., iteration=True)` / `--iteration` replays only that set, judges coverage against
it, records `corpus_mode` and `replay_options` in the manifest (resume refuses to mix them),
and runs the bite/null gates on the cheapest title. 22 titles in 46.6 min (vs ~10 h census),
sottr/cyberpunk2077/slaythespire2 distinct executables identical to the census.

**Progress (2026-10-09).** `progress.py` / `tcc experiment progress` reads only what the
replay already writes: finished pairs from the manifest, pipelines done from the children's
live stats fragments (one entry per pipeline, counted by seeking), totals from the
eligibility table, start/end from log and table mtimes, live children from `/proc`. It
renders bars (2.5% cells), rate between samples (appended to
`data/run-logs/progress.<exp>.<run>.jsonl`), ETA, busy children vs threads, and per
finished title the throughput and compile efficiency (Σ PSO duration ÷ threads × wall;
cached on disk because cs2's raw table takes ~30 s to sum).

`tcc experiment coverage <id> --run <run>` (`runner.posthoc_coverage`) recomputes a
recorded run's eligible coverage from its stats tables and prints it beside the
recorded verdict. It writes nothing: the manifest's gate is what the run was judged
by, and the user's rule is that gates are not overridden by later argument.

**Provenance follows the replayed title.** `stats.run_profile(..., game=)` looks up the
run_recorded index for the title being replayed. Sweeps run inside a session whose game
is `corpus`, and the old lookup by `session.game` labelled every row `steam_precache`,
including titles that are entirely run_recorded. Runs before this fix carry that wrong
covariate.

Every manifest also records **which replayer** produced it (`replayer`: path,
sha256, build record of `fossilize-replay-tcc`). Before 2026-10-06 the stock
replayer silently dropped most pipelines in descriptor-buffer databases, so a result
without this field may describe only part of its title.

What this does *not* replace: choosing the comparison before seeing the data.
Hashing makes a changed design visible; it does not stop someone choosing which
of many comparisons to report afterwards. That discipline is still the
definition's hypothesis/primary-metric fields, and still a human one.

## The four files (`review.py` is described above)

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

1. identity — definition and profile hashes recorded (not a gate)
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
cannot say "group the wave64 fraction by cohort and api across 22 games and 5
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

## September 8 identity and validity correction

A sweep no longer reloads its own output: each game's join is checked on that
game's primary-metric slice (`runner._join_slice`) and `summary.<metric>.csv` is
built incrementally by `results.ValueAccumulator` (numpy nan-aware count, sum,
median, nonzero), so memory holds one game at a time instead of the whole
multi-million-row long table. `tests/test_sweep_aggregation.py` proves both equal
the full-frame `group_summary`/join they replace. Every other CSV reload in
`runner.py` and `results.load_run()` uses `analysis.stats.read_stats_table()` so pipeline/executable identifiers remain strings. The old scientific-notation hash corruption could survive equal row counts and joins. Historical result CSVs are preserved; the review recomputes from raw input.

The six runner phases above are execution steps, not the five scientific validity gates. [Shared methodology](../../.rules/METHODOLOGY.md) owns gate meanings; bypass switches do not authorize passing a currently failing gate. The current canary is not integrated with this runner or qualified by it.
