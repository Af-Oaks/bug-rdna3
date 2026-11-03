---
name: run-experiment
description: Execute a pre-registered experiment (E2.2, E2.6, A1.1, ...) through the gate chain, or define a new one. Use when the user wants to run an ablation, a sweep, a corpus census, an A/B across compiler profiles, or asks what an experiment would show; also when interpreting a finished run's results.
---

# Running an experiment

## The shape of the thing

An experiment is a file — `config/experiments/<id>.toml` — not a command
someone types. It names the arms, the games, the join key, the primary metric,
and the acceptance criteria **before** the run. That last part is the point:
with 18 games, ~19 metrics and several profiles there are thousands of possible
comparisons, and choosing which to report after seeing the data is how careful
people produce false findings.

## Running one

```
tcc experiment list                 # what is pre-registered, and what has run
tcc experiment show E2.2            # arms, bite assertions, hypothesis, criteria
tcc experiment run E2.2 --session-game solcesto
```

The run executes six gates in order. **Do not route around a failing gate.**

1. **Pre-registration.** If the definition is uncommitted, the run proceeds and
   is stamped `exploratory` in its manifest. Exploratory results may generate a
   new pre-registered experiment; they may never be reported as confirmatory.
   → *Commit the experiment file before running it.*
2. **Bite.** Each arm is replayed against its declared baseline and must change
   what its `[bite]` block says it changes. An arm with no `[bite]` block aborts
   the run. A bite assertion the baseline *already satisfies* is rejected as
   **vacuous** — that is the `RADV_DEBUG=novopd` failure mode, where the knob
   was inert and its null read as "this pass does not matter".
3. **Null.** The control replayed against itself must produce zero delta. A
   non-zero is a harness fault and every later number in the run inherits it.
4. **Sweep.** Every (game, arm), each replay through `run_recorded`, written
   incrementally so a run that dies at game 12 keeps 11 games of usable data.
5. **Join.** Per game, how many stages survived across all arms. Below the
   declared floor this is reported as `fail`. **A low join rate is a finding
   about coverage, not a smaller sample to average over.**
6. **Report**, against the criteria written before the run — including when
   they were not met.

## Reading a result

Results land in `data/results/<id>/<run_id>/`: `observations.csv` (long format),
`manifest.json` (Mesa commit, compiler rev, gates, coverage), and
`summary.<metric>.csv` per metric grouped by cohort and api.

Three things to check before quoting any number:

- **Wave size.** VOPD exists only on wave32. Any VOPD figure read without
  `subgroup_size` is unreadable. Both are on every observation row.
- **Units across arms.** `max_waves` is the driver's `Subgroups per SIMD`, and
  `radv_get_max_waves()` returns `max_simd_waves * (wave_size / 32)` — it counts
  wave32-*equivalent* slots, so a fully-occupied wave64 shader reports 32, not
  16. `inverse_throughput` is ACO's own model, already divided by wave size but
  seeded from `program->num_waves`, and ACO's own comment says the model
  "exaggerates the effectiveness of parallelism". Neither is time.
- **Whose statistic it is.** `instructions`, `valu`, `salu`, `latency`,
  `inverse_throughput` and `vopd` come from `aco_statistics.cpp`. Under
  `RADV_DEBUG=llvm` they are reported as **0**. A delta on them across an
  ACO-vs-LLVM comparison is an artifact, not a compiler difference.

## Defining a new one

Copy an existing file. Required: `id` (matching the filename), `title`,
`hypothesis`, `arms`, `control` (which must be one of the arms), `games`,
`[acceptance] primary_metric` and `criteria`. Write `falsified_if` too — an
experiment that cannot come out the other way is not one.

Then give every non-control arm a `[bite]` block in its profile, and audit it:

```
tcc profile audit <profile> --game solcesto
```

## Hard rules

- Join on `(pipeline_hash, stage)`. **Never** the shader `Hash` — it changes
  when the ablation changes the code, so joining on it keeps only the stages the
  ablation did not affect. Measured once at 13 of 300 surviving.
- Compare across arms that differ in **one** thing. `stock` vs `stock-wave32`
  changes wave size *and* register pressure; the controlled VOPD comparison is
  `stock-wave32` vs `stock-wave32-novopd`.
- Every static metric is a proxy. A count is not a cost, and ACO's modeled
  throughput is not a speed-up. Only Metric 3 or SQTT measures time.
