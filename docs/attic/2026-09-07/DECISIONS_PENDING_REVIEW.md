# Decisions taken without asking — for review

> Written 2026-09-02, alongside the implementation of
> [RESEARCH_CONTINUATION.md](RESEARCH_CONTINUATION.md) Phases 0–3.
>
> The instruction was to implement everything not needing direct interaction and
> to assume the best option on any doubt, recording the doubts here. This is that
> record. **Every item is reversible**, and each one states what I chose, why,
> what the counter-argument is, and exactly how to undo it.
>
> Ordered by how much it would cost to change later. Read §1 and §2; §5 and §6
> are notes rather than decisions.

---

## 1. Decisions that shape the data, and are expensive to reverse later

### 1.1 The results store is long-format, not wide

**Chose:** one row per observation —
`(experiment, run_id, game, arm, pipeline_hash, stage, subgroup_size, provenance, metric, value)`
in `data/results/<id>/<run_id>/observations.csv`.

**Why:** A1.1 asks for "the wave64 fraction grouped by cohort and api across 18
games and 5 arms". A wide per-session CSV cannot express that without a
reshape at every use; long format makes the group-by the natural operation and
wide tables a view. It also survives a metric being added or removed between
runs, which a fixed column set does not.

**Counter-argument:** it is 4–8× larger on disk and slower to eyeball. The E2.6
run produced 6,760 rows from 820 stage-observations.

**Reversal:** `results.pivot_table` already produces the wide view; changing the
storage means rewriting `melt_stats` and `append` only. Existing runs would need
re-melting, not re-measuring.

### 1.2 `subgroup_size` and `provenance` are covariates, not metrics

**Chose:** they ride on **every** observation row, and requesting one as a
metric is silently treated as requesting the covariate.

**Why:** a VOPD number read without the wave size is unreadable — VOPD exists
only on wave32 — and a `steam_precache` pipeline was never proven to have been
compiled on this machine. A reader who must join another table to learn either
will sometimes not bother.

**Counter-argument:** duplicating two columns across every row is redundant, and
"requesting a metric silently gives you something else" is a surprise.

**Reversal:** `results.COVARIATES`. Emptying the tuple restores them to ordinary
metrics.

### 1.3 `paths.data_dir()` is the single owner; the `data_dir` TOML key is deleted

**Chose:** removed `data_dir` from `config/tcc.toml` and from `config.Paths`, and
pointed `collect.py`, `corpus.py`, `ledger.py` and `cli.py` at `paths.data_dir()`.

**Why:** it was a key that four modules honoured and `session.py` did not, so
setting it would have split sessions from the foz archive with nothing warning
you. REPOCONTEXT: *a key nothing reads is worse than dead code because it looks
like a control* — and a key only half the code reads is worse still.

**⚠️ Counter-argument you may care about:** `data/foz/` is **29 GB** and this
machine has several drives; the SataSSD library has already moved once. Making
the data root non-configurable removes a real escape hatch.

**If you want it back**, the shape that does not reintroduce the split: have
`paths.data_dir()` itself honour a `TCC_DATA_DIR` environment variable and
return `repo_root()/"data"` otherwise. That keeps `paths.py` pure — it would
import `os`, not `config` — and keeps one owner. I did not do it because nothing
needs it today and AGENTS.md §0.3 forbids speculative configuration.

### 1.4 `data/results/`, `data/ledger/`, `bin/tcc-launch.sh` and `.claude/skills/` are now tracked

**Chose:** `.gitignore` excludes `data/*`, `bin/*` and `.claude/*` and
re-includes those four paths. (Git cannot re-include a file inside an excluded
*directory*, which is why the patterns had to change to `dir/*`.)

**Why:** results are the evidence of record. With `data/` ignored wholesale, no
measurement was under version control and a number could change between two
readings with nothing detecting it. The wrapper and the skills are hand-written,
acceptance-tested procedure that was one `rm` from gone.

**Counter-argument:** result files will accumulate in git history. The E2.6 run
is ~500 KB; a full 18-game × 5-arm sweep will be tens of MB per run, and they
are append-only by design so they never shrink.

**Reversal:** delete the `!` lines. Consider instead a size cap or storing only
`summary.*.csv` if the observation files get out of hand.

### 1.5 Metric units are documented, not corrected

**Chose:** left `max_waves` and `inverse_throughput` as the driver reports them,
and wrote the normalisation caveats into the experiment definitions, the skills
and the CONTEXT.md files.

**Why:** they are what the driver said. Rewriting them at parse time would make
this repo's tables disagree with `fossilize-replay`'s output, and the correction
depends on which comparison you are making.

**⚠️ The risk this leaves:** `compare.py` still diffs `max_waves` directly across
arms with different wave sizes, where it is comparing wave32-equivalent slots
against wave32-equivalent slots — arithmetically fine, but "occupancy halved" is
the wrong reading. The ledger's `d_max_waves_mean` has the same exposure.
**This is the item most likely to produce a wrong sentence in the thesis.**

**Fix if you want it:** add a `physical_waves = max_waves / (subgroup_size / 32)`
derived column in `stats.load_stats_csv`, and compare that instead.

---

## 2. Decisions about how strict the gates are

### 2.1 Pre-registration is reported, not enforced

**Chose:** a run whose experiment definition is uncommitted proceeds, and is
stamped `exploratory: true` in its manifest with a warning line in the report.

**Why:** blocking would make the tool unusable while an experiment is being
drafted, and the failure mode being guarded — reporting a post-hoc comparison as
confirmatory — is a *reporting* failure, so an honest label attached to the data
addresses it directly.

**Counter-argument:** a label nobody reads is not a control. If you want it
enforced, `runner.run` already has the branch; make it `return report` instead of
setting `manifest.exploratory`.

### 2.2 An unaudited arm aborts the run; `--allow-unaudited` overrides

**Chose:** a non-control arm with no `[bite]` block stops the experiment.

**Why:** REPOCONTEXT's standing rule after two of six profiles were found inert.
An unaudited arm can produce a null that means nothing, and the null is
indistinguishable from a finding.

**Counter-argument:** it makes adding an arm a two-step job. That is intended.

### 2.3 A bite assertion the baseline already satisfies is rejected as *vacuous*

**Chose:** for `change = zero|nonzero`, the runner also computes the baseline's
fraction and aborts if the baseline already satisfies the assertion.

**Why:** this is the `RADV_DEBUG=novopd` failure mode generalised. Against a
wave64 baseline, "VOPD is zero" is true whether or not the pairing pass works.
A check that cannot fail is worse than no check because it looks like evidence.

**Consequence you should know about:** `config/profiles/stock-novopd.toml`
**deliberately carries no `[bite]` block and must not be used as an arm.** It
disables VOPD pairing while leaving the Wave64 default in place, so there are no
pairs to disable. I added `stock-wave32-novopd.toml` — same pass disabled, wave
size held at 32 — which is arm C of the Sol Cesto ablation and the only
controlled way to ask what VOPD is worth. The old profile is kept because the
2026-08-21 result was reached through it and deleting it would orphan that
record.

### 2.4 The join gate reports after the sweep instead of aborting before it

**Chose:** gate 5 runs after the data is written and marks each game
`pass`/`fail`.

**Why:** you cannot know the join rate until both arms have run, and a sweep
that aborts after collecting the data would throw away work that is already
paid for. The failure is loud and stored in the manifest.

**This fired on the first real run.** E2.6's join rate was 26.8% and is marked
`fail`. That is the correct behaviour and the finding — see §4.

---

## 3. Decisions inside the pairing analyzer

### 3.1 Adjacent pairs only

**Chose:** `pairing.py` examines pairs of *adjacent* independent instructions.

**Why:** proving ACO could have paired two instructions further apart means
re-deriving its 16-node scheduling window and its dependence graph. Getting that
wrong would inflate the headline number of the project's central claim, in the
direction that flatters the hypothesis.

**Consequence:** every "lost pair" figure is a **lower bound**, and
`summarize()` writes that caveat into its own JSON so it cannot be quoted
without it.

**If you want the upper bound**, the next step is a windowed variant that
respects a real dependence graph over the final assembly — a bigger and much
easier-to-get-wrong piece of work.

### 3.2 Write-after-Read is not treated as a conflict

**Chose:** `_independent()` checks RaW and WaW only.

**Why:** 🟩 `can_use_vopd` in `aco_scheduler_ilp.cpp` checks WaR **only on
GFX12+**, quoting the RDNA4 ISA. RDNA3 hardware tolerates it. Modelling RDNA4's
rule on gfx1101 would under-count pairs the target can legally form.

**Verify before publishing:** confirm in the RDNA3 ISA §7.6 that WaR within a
VOPD pair is architecturally allowed. I am relying on ACO's gating, not on the
manual.

### 3.3 The opcode table is transcribed, not generated

**Chose:** `VOPD_OPCODES` in `pairing.py` is a hand-transcribed copy of the
switch in `aco_scheduler_ilp.cpp:139-176`, including which opcodes are OPY-only
and which are non-commutative.

**Why:** generating it would mean parsing Mesa's C++ at runtime.

**The cost:** it will drift when Mesa moves. The Mesa commit is recorded in
every run manifest, so drift is detectable — but nothing detects it
automatically. **A test that diffs the table against `aco_scheduler_ilp.cpp`
would be worth writing.**

---

## 4. Things I ran, and what they said

Two runs happened; both are recorded in the evidence chain.

### 4.1 E2.6 — ACO vs the LLVM backend, first execution

`data/results/E2.6/20260902-215918/`. The gate chain behaved as designed:
bite **pass** (`code_size` differs on 100% of stages, so LLVM really compiled),
null **pass** (410 rows joined, zero movement — a fresh null verification on
this machine, today), sweep 2/2 arms, join **fail** at 26.8%.

Read carefully, because two of these are traps:

- **LLVM produced stats for 110 of 410 stages.** The 300 missing are exactly 150
  fragment and 150 vertex. Whether LLVM failed to compile them or the replayer
  dropped them is **unknown and is the first thing to establish**. Until then
  no mean over the 110 is a property of the game — that subset is whatever LLVM
  found easy.
- On the joined subset, LLVM emitted **larger** code (median 264 → 304 bytes,
  mean +51) while allocating **fewer** VGPRs (median 24 → 16, mean −9.3).
  `max_waves` was identical on 110/110, so the register difference bought no
  occupancy: both arms sit under the first cliff.
- **`sgprs` 108 → 24 is almost certainly a units mismatch, not a compiler
  difference.** SGPRs allocate in fixed chunks of 108 on GFX10+, so ACO appears
  to report the allocation and LLVM the raw count. Do not report this as a
  finding without checking `radv_shader.c`.
- `subgroup_size` was 64 on both arms across all 110 stages — confirming at
  measurement what §F1 says at source: **wave size is driver policy, not a
  backend choice.**

### 4.2 `api` detection — built, and it refuses to guess

`tcc corpus api-detect` reads each game's SPIR-V generator via
`fossilize-disasm --target asm --module-only`. Measured:

| game | dominant generator | verdict |
|---|---|---|
| remnant2 | `Unknown(30017)` | `vkd3d`, exact |
| solcesto | `Khronos` | **unresolved** |
| mechabellum | `Khronos` | **unresolved** |
| re6 | `Khronos` | **unresolved** |
| cs2 | `Khronos Slang Compiler` | `vulkan` |

**The decision:** generator 0 ("Khronos") appears under both a native-Vulkan
title (mechabellum) and a DXVK one (re6), so it **cannot** discriminate them.
Rather than guess, `detect()` reports those unresolved and `--write` refuses to
touch them. So the tool fills fewer fields than A1.1 wants — and that is the
honest answer, not a shortfall to paper over.

⚠️ **The one mapping I did assert:** `Unknown(30017)` → `vkd3d`. The evidence is
that remnant2 is independently known to be a D3D12/vkd3d-proton title (its game
config says so, and SB-0 recorded its shaders reading raw 64-bit addresses out
of descriptor heaps). **I did not confirm 30017 against vkd3d-proton's source.**
Please check before it reaches the thesis.

Also worth knowing: solcesto's first-listed module is an **ANGLE** shader while
its dominant generator is Khronos — so that title mixes toolchains, which
matters if it stays the default pilot corpus.

---

## 5. What I deliberately did not do

- **Phases 4 and 5** — the authored-shader path and the compiler patch. Both
  need decisions that are yours: which kernels, and whether to spend a semester
  on an ACO change. Phase 3 exists precisely so that decision can be made
  against a measured headroom number.
- **Widening E2.2 and A1.1 to all 18 games.** Both definitions currently list
  solcesto only, with a note saying to widen after the first run reproduces.
  Sweeping 18 games × 5 arms unattended before the runner has ever completed a
  multi-game run seemed like the wrong first use of several hours of GPU time.
- **`tcc collect`** on the 10 games holding unsaved data. It touches live Steam
  caches and I would rather you started that one.
- **Correcting `docs/` to match the findings.** The corrections are listed in
  RESEARCH_CONTINUATION §III-B's final table; I did not edit
  BIBLIOGRAPHY / ARM2_COMPILER / the dossier, because those carry the thesis
  argument and rewriting them is your call, not a side effect of a code change.
- **`docs/preprojeto/`** — gitignored and out of scope. It still carries the
  `aco_opt_vopd.cpp` citation and the pre-F1/F2 phrasing. Per the project rule,
  a correction there is a **new numbered file**.

## 6. Small things, listed so they are not surprises

1. **Ruff autofixes were applied across `src/`.** 30 mechanical fixes — unused
   imports, import ordering, `datetime.UTC`, `int()` casts around `len()`. No
   behaviour changed. `RUF001` is globally ignored because this project writes
   `×`, `→` and `—` into user-facing output on purpose.
2. **Two `zip()` calls got explicit strictness, and they differ.**
   `stats.load_stats_csv` uses `strict=True` — a short CSV row should fail
   loudly rather than parse with the ACO counters missing. `game_bench` uses
   `strict=False` — MangoHud's two info rows genuinely differ in length across
   0.6/0.7 and truncation is the intended behaviour.
3. **`corpus.py` now calls `foz.run_tool` instead of `subprocess.run`**, so tool
   resolution has one owner. It was resolving `fossilize-merge-db` through the
   private `_tool` import already; this makes that a real export.
4. **`stats.run()` was generalised into `stats.run_profile()`.** `run()` remains
   as the `--driver system|stock|custom` sugar and its output filenames are
   unchanged, so existing sessions and `tcc compare --a stock --b custom` still
   work.
5. **`pytest` was added as a dependency** and installed into `build/venv`.
6. **The linter allowlists modules by path** (`SUBPROCESS_OWNERS` etc.). Moving
   or renaming a file will produce a spurious violation until the list is
   updated — visible, but annoying.
7. **A sweep creates a session with `game = "corpus"`**, so `foz.resolve_foz`'s
   session-scoped precedence is bypassed by `runner`'s `foz_for_game`. Two
   mechanisms now answer "which database"; they agree today because both prefer
   the merged corpus, and nothing enforces that they keep agreeing. This is
   flagged in `src/experiment/CONTEXT.md` as a known problem.

---

## Questions I could not answer, and would ask if I could

1. **Should `data_dir` be configurable again via `TCC_DATA_DIR`?** (§1.3) The
   29 GB archive and multiple drives make this a real question rather than a
   theoretical one.
2. **Should `physical_waves` be derived and compared instead of `max_waves`?**
   (§1.5) This is the correction most likely to prevent a wrong sentence.
3. **Is `solcesto` the right default pilot?** It is small and has a published
   baseline, but it mixes shader toolchains (§4.2) and has almost no compute
   pipelines. `mechabellum` is native Vulkan and M3-eligible; `remnant2` is the
   one with a known API and a large corpus.
4. **How much GPU time is acceptable unattended?** E2.2 across 18 games × 5 arms
   plus gates is roughly 100 replays. I stopped at one game.
5. **Do you want the acceptance criteria machine-checked?** They are prose today
   and a human judges them. Making them predicates would let the runner emit a
   verdict — at the cost of criteria shaped like predicates.
