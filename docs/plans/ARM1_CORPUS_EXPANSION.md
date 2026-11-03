> Scoped plan reference. Execute only the next increment selected in [currentResearch](../currentResearch.md); [the September 8 review](../findings/review-2026-09-08/FINDINGS.md) overrides earlier readiness/completion claims.

# Plan P — ARM1 production-corpus expansion

Preserved follow-up packet, not a parallel launch target. The independent
backlog plans are [A1-11](parallel/DELAY_HINTS.md) and [A1-14](parallel/LLVM_COVERAGE.md).

Status: **DEFERRED**. Proposed second packet under the provisional scope in the
[dispatch guide](../../.rules/COLLABORATION.md). No new route is selected by this
document. Use that guide's common contract and
[findings template](../../.rules/REPORTING.md) for every assignment.

## Goal and activation

Characterize how the A/B/C static effects vary in a small contrasting production
set: Sol Cesto as the frozen reference, then Mechabellum and Remnant II as named
in [ARM1](../ARM1_CORPUS.md). This asks about captured pipeline populations,
not scene frequency or a cross-game performance winner.

Activate only at PICK after I-001's interpretable static table and one validated
ARM2 timing case exist. If the current study cannot produce a valid timing case,
record that limitation; do not silently waive ARM1's expansion prerequisite.
Reassess the prerequisite with the coordinator as a distinct decision.

| Assignment | Backlog scope | Output |
|---|---|---|
| P1 | A1-06/A1-10/A1-19; A1-15 only when API classification is needed | Frozen two-title membership/provenance inventory or failed-input record |
| P2 | A1-06/A1-07/A1-16 | Within-title coverage, transitions and paired static effects |
| P3 | A1-08/A1-10; A1-12/A1-13 remain gated | Justified held-out compute candidate or no-candidate finding |

Finish and record each assignment before opening the next increment. Neither
two titles nor thousands of cached variants establish population-wide inference.

## P1 — freeze the additional production populations

**Role:** corpus identity and provenance owner.
**Context:** reuse C1's inventory format and frozen Sol Cesto reference. The
repository's older 18-title completeness claims are historical, not an inventory
of the current machine. The two proposed additional games are already in ARM1.
**Relevant code:** `src/shader_extractor/{collect,corpus,foz,generator}.py`,
`src/launcher/steam.py`, `config/games/`, corpus metadata and owning contexts.

1. Read current metadata via the CLI and verify collection status through the
   existing owner. If a merge is necessary, preserve prior snapshot identity
   before rebuilding; never mutate a frozen input in use by another increment.
2. Freeze membership/hashes, capture-source categories and separate pipeline
   and executable count units. Verify API/translator provenance where needed;
   an unrecognized generator stays unknown until primary evidence resolves it.
3. Define inclusion and exclusions before replay. Explain how the games contrast
   using verified snapshot features. Preserve failed/unavailable populations.
4. Write the inventory and one move. Missing inputs close a prerequisite record;
   they do not authorize game installation, removal or unrestricted collection.

**Schema / deliverable:** game, corpus path/hash, member/source hashes, capture
origin, API evidence, requested graphics/compute populations, exclusions and
verification date; `docs/findings/<increment-id>-P1.md`.
**Tools:** reuse collect/corpus/generator/Steam resolution; no new cache scanner,
database or generator-ID guessing. Document any genuinely missing identity field
and its smallest addition to the existing owner.

**Exact entry checks:**

```bash
rtk proxy ./build/venv/bin/tcc corpus show
rtk proxy ./build/venv/bin/tcc collect --check --game mechabellum,remnant2
rtk proxy ./build/venv/bin/python scripts/lint_repo.py
```

Use `corpus build --help` before a necessary merge and record the exact approved
command/output. No forced rebuild is part of this packet.
**Stop / exclusions:** no replay or timing before freeze; no claim of whole-game
coverage; no expanding beyond the declared set to replace inconvenient outcomes.

## P2 — produce per-title A/B/C characterization

**Role:** production static-analysis owner.
**Context:** P1's frozen inputs, C1's validated coverage/contrast path,
A=`stock`, B=`stock-wave32`, C=`stock-wave32-novopd`.
**Relevant code:** `src/experiment/`, `src/analysis/{stats,compare,isa}.py`,
`config/experiments/`, profile definitions and contexts.

1. Define a distinct experiment file at activation, using the existing registry
   format. Do not silently expand historical E2.2 or override its games while
   claiming the original preregistration covers the change. Freeze titles,
   metrics, exclusions and an applicability-aware positive-control design.
2. Reuse the validated small positive control and document actual transitions
   for each new title. The runner pilots bite/null on the first selected game;
   one pilot does not prove all later shaders changed. A failed 99% wave
   assertion requires an applicability diagnosis, not gate suppression.
3. Run the registered definition through the CLI. Produce each title's raw-key
   coverage, actual subgroup transitions and separate paired B/C and B/A tables.
   Report VOPD denominators, registers, spills, physical capacity and model
   changes with the current metric definitions.
4. Tag shared shader origins and repeated variants for descriptive reporting
   without replacing the input/executable join key with a shader hash. Keep
   title distributions separate and explain missing stages/arms. Write the
   record, including nulls/regressions, then choose one move.

**Schema / deliverable:** the C1 tables stratified by game, actual stage/wave size
and capture provenance; duplication/exclusion table; raw assembly examples with
selection rule; `docs/findings/<increment-id>-P2.md`.
**Tools:** reuse C1's report path. Add title grouping or duplicate annotations to
its existing owner only if absent; no clustering model, new storage layer or
whole-game weighted model sum. Shared origins are evidence annotations, not
automatic reasons to discard valid pipeline executables.

**Checks:** after assigning the experiment ID, run `tcc experiment show ID` and
`tcc experiment run ID` through the venv/RTK; paste the actual resolved commands
and paths into the report. These are interface templates, not registered commands
yet. Run `rtk proxy ./build/venv/bin/python -m pytest -q` for changed code and
`rtk proxy ./build/venv/bin/python scripts/lint_repo.py` before closure.
**Acceptance / stop:** every requested population is accounted for and every
reported contrast is valid for its declared subset. A failure completes a
coverage finding, not a biased average. Remnant II remains static-only in this
plan; no raw-pointer synthetic compute timing.

## P3 — bridge to a held-out compute test

**Role:** cross-title validation and case-selection owner.
**Context:** P2's tables and the completed C2–C4 correctness/timing path. Select
cases using declared static/resource properties before viewing their timing.
**Relevant code:** existing ISA/corpus tools, the validated compute case selector,
oracle and timing analysis owners.

1. Freeze one candidate selection rule and maximum screening scope. Reuse
   Mechabellum only when inputs and output can be validated; retain every
   exclusion. Do not select by predicted or observed speedup alone.
2. Specify the correspondence to the current study: same contrast, useful work
   semantics and analysis, and which population difference is being tested.
   Apply the C2 oracle and input requirements independently to this case.
3. Write an eligible-case handoff for one later replication increment, or the
   no-eligible-case finding. Do not perform timing inside this selection step.
4. Make one next move. A subsequent runtime confirmation uses C4's frozen
   protocol. M2 needs a named repeatable scene and separate warm-cache design;
   any pipeline hotness claim additionally needs validated frame/profiling evidence.

**Deliverable / checks:** `docs/findings/<increment-id>-P3.md`, candidate table,
oracle evidence and exact inspection commands; repository lint. The coordinator
must be able to trace each inclusion to frozen evidence, independent of timing.
**Tools / exclusions:** reuse the case/oracle tooling; document any missing
runtime attribution tool as deferred. No graphics harness, RenderDoc/SQTT
installation, scene measurement or skill generation in this assignment.

## Tool and skill review at closure

Inventory corpus verification, static reporting, duplication annotations and
case qualification separately. Prefer foz-capture/profile-audit/run-experiment
extensions where they already own the procedure. An inventory table is a research
artifact; it does not by itself justify a new “corpus research” skill.

Confidence: high in alignment with ARM1's stated sequence; feasibility and
cross-title findings depend on new recorded input and validity checks.
