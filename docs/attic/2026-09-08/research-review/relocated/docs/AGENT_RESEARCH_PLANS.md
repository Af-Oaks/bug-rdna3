# Agent research plans — dispatch guide

**Dispatch correction, 2026-09-07:** use [the parallel campaign](PARALLEL_RESEARCH.md)
and [three launch prompts](AGENT_LAUNCH_PROMPTS.md) for the user's revised request.
The earlier sequential packets and technical findings below are preserved as
supporting work; they are not the three parallel launch targets.

Prepared 2026-09-07 against `main` at `d6a1de3` plus the existing uncommitted
checkout. **Planning artifact: no increment opened or closed, no GPU run.**
Start by delegating assignment **C1** in [the current-study plan](plans/CURRENT_STUDY.md).

## Scope and authority

The requested two additional research corpora are interpreted provisionally as
the ARM1 production-input route and the ARM2 controlled-mechanism route in
[corpusToResearch](corpusToResearch.md). They are not two newly selected games.
ARM1 expansion explicitly covers Mechabellum and Remnant II, already named in
[ARM1](ARM1_CORPUS.md). Confirm this interpretation before activating a deferred
plan if the user intended different backlog rows or games.

These packets make existing routes delegable. They do not change their priority
or authorize all experiments at once. [WORKFLOW](WORKFLOW.md) owns procedure;
[METHODOLOGY](METHODOLOGY.md) owns validity; [currentResearch](currentResearch.md)
names the active question; [METRICS](METRICS.md) owns definitions.

| Packet | Research objective | Activation | Assignments |
|---|---|---|---|
| [Current study](plans/CURRENT_STUDY.md) | Establish the A/B/C static comparison, then validate one compute timing contrast | C1 resumes I-001; subsequent increments need written predecessors | C1–C4, sequential |
| [ARM1 expansion](plans/ARM1_CORPUS_EXPANSION.md) | Test whether the characterization transfers to two contrasting production snapshots | Current static table and one validated ARM2 timing case complete; select at PICK | P1–P3, sequential |
| [ARM2 mechanisms](plans/ARM2_MECHANISMS.md) | Explain one observed effect through a controlled mechanism | Written current-study result and route-specific evidence; select at PICK | M1–M4, conditional sequence |

The current-study packet spans both arms: production inputs establish what
changes, controlled execution establishes timing. The other packets extend that
study. Completing C4 does not automatically start both of them.

## Dispatch one bounded assignment

1. Read the board. I-001 currently asks only what A/B/C change in emitted code.
   The broader timing checklist in currentResearch spans later increments;
   timing is not a requirement for writing I-001's static closure.
2. Name one coordinator and one assignment owner. Only the coordinator changes
   the board, active question and next move. Use the next unused increment ID
   only at PICK. Assignment IDs such as C2 are packet references, not open
   increments or registered experiment IDs.
3. Send the common contract below plus exactly one complete assignment block.
   At most eight delegations per plan; these packets use at most four. An
   independent source review may share the same increment, but must have
   separate report ownership. Only one agent uses the GPU or changes frozen
   inputs; agents never run competing benchmarks.
4. Require the findings Markdown and raw evidence before accepting a completion.
   The coordinator appends phase 5 to WORKFLOW and makes exactly one phase-6
   move. A failed prerequisite is a valid written closure. New ideas become
   backlog rows; they do not become extra assignments during an open increment.

Suggested execution tradeoff: one owner sequentially is simplest and preserves
the single-device measurement conditions. A separate reviewer of frozen code
and reports can provide independent checking without a second experiment.
Prefer sequential execution until the first table and timing path work.

## Common contract — include verbatim with each assignment

```text
Role: You own the single assignment below, under the coordinator's open increment.
Context: Read AGENTS.md, REPOCONTEXT.md, RTK.md, ONGOING.md, docs/currentResearch.md,
docs/WORKFLOW.md, docs/METHODOLOGY.md, docs/METRICS.md and the relevant ARM document.
Read .claude/skills/increment/SKILL.md and follow PICK, FREEZE, RUN, GATE, RECORD,
DECIDE. Existing user changes are part of the starting checkout; preserve them.

Relevant code: Use the assignment's listed owners and their CONTEXT.md files.
Check the implementation and CLI help before trusting prose or skill examples.
Error logs: No experiment error log is supplied by this planning packet.
Preserve complete actual errors/stack traces in artifacts if a check fails.
Schema: Use existing session/provenance/results formats. The assignment's tables
are reporting requirements, not claims that those fields already exist in CSVs.
Keep input pipeline identity and complete executable name; never join on output
shader hashes. Document any unavailable field rather than inventing it.

Constraints: English; RX 7800 XT/gfx1101; Python >=3.12 project venv and existing
C++ Vulkan/Fossilize harness. Prefix shell commands with rtk (rtk proxy for raw
commands). GPU/corpus operations use ./build/venv/bin/tcc. Vulkan environments
come from profile_env(); thesis-bound children must have run_recorded provenance;
experimental GPU execution remains isolated under gpuguard. Verify that the
chosen path actually meets both requirements. No hand-built driver environments.
Use claim-audit for cited claims, profile-audit for profile changes, and
bench-deterministic for any timing. Read the applicable SKILL.md completely.
Never bypass a failing gate with skip/unaudited flags. Preserve all failed cases.
No new dependency without showing existing code, dependencies, standard library
and checked prior art cannot cover the need. No stubs, compatibility layers,
general framework, unsolicited refactors, graphics harness or speculative patch.

Deliverable: Write docs/findings/<increment-id>-<assignment-id>.md using
docs/AGENT_FINDINGS_TEMPLATE.md. Aim for 2–4 pages of findings plus as much
evidence/tool inventory as needed; link full logs and machine-readable tables.
For example: docs/findings/I-001-C1.md. Include a conclusion even for a failed
gate. Do not submit another plan in place of the assignment result.

Success criteria: Run the assignment's specific checks and record exact commands,
exit codes and artifact paths. Run the full pytest baseline before edits and
targeted meaningful checks after code changes; finish with
rtk proxy ./build/venv/bin/python scripts/lint_repo.py.
Tests/lint do not certify scientific validity. The coordinator verifies the five
methodology gates, including explicit N/A with scope for genuinely static work.

Exclusions: Do not open a second increment, promote a gated route, edit a closed
record, delete a document, change an archived proposal, or claim an unmeasured
gain. Archive superseded documents with a dated manifest. No automatic skill
creation or installation: document candidates for later evaluation.
```

Before a confirmatory run, freeze the experiment definition and every material
selection/analysis setting, with a scoped commit under execution authorization.
Never stage the whole dirty checkout. A committed TOML alone does not prove
binary, profile, input or analysis identity. If a freeze cannot be completed,
record exploratory status or a failed prerequisite; never relabel it later.

## Five-gate handoff checklist

| Gate | Evidence required in the Markdown report |
|---|---|
| 1. Identity/input | Device/driver, source and dirty state, binaries/ICD/profile hashes, frozen input membership/hash, session, commands, actual child environment, artifact hashes |
| 2. Effect/null | Applicable positive control, actual subgroup/VOPD movement, static A/A equality; separate timing calibration when timing is used |
| 3. Coverage/joins | Every requested arm and case, unique full executable identities, missing/duplicate/fault counts, explicit pairwise denominators; explain missingness even above 95% |
| 4. Correctness/timing | Output oracle and tolerance, useful work, raw repetitions and paired-block identities, clock/thermal records and restoration; for static-only work explicitly mark execution/timing N/A |
| 5. Interpretation/replication | Effects and uncertainty at the correct unit, nulls/regressions, bounded conclusions, independent replication when claimed, and one next move |

For static-only increments, gate 5 assesses descriptive scope and static
repeatability; it must not claim held-out runtime validation. Mark unavailable
evidence FAIL or NOT RUN, never PASS by implication.

## Review findings that affect these plans

The following are **source-verified implementation observations** from this
checkout, using the claim-audit source-reading procedure. They are not new GPU
measurements or a complete instrument audit. Recheck after implementation changes.

| Finding and evidence | Consequence / owner |
|---|---|
| [E2.2 definition](../config/experiments/E2.2.toml) and `tcc experiment show E2.2`: three arms, Sol Cesto only, committed=False, no registered runs displayed | C1 freezes the revised protocol; the old pilot cannot satisfy it |
| [runner._join_report](../src/experiment/runner.py) uses `pivot_table(..., aggfunc="first")` and only arms present in the data | C1 explicitly audits duplicates and all requested arms; a printed pass alone is insufficient |
| [compare_frames](../src/analysis/compare.py) collapses duplicate keys; `_add_derived` converts undefined VOPD ratios to zero | C1 checks unique raw keys and keeps undefined denominators missing in the scientific table |
| [CLI ISA parser](../src/cli.py) restricts extraction to system/stock/custom although [isa.extract](../src/analysis/isa.py) loads named profiles | C1 identifies the smallest profile-aware CLI extension if B/C final-assembly checking needs it; no direct unrecorded disassembler workaround |
| [shaderbench._run_batch](../src/benchmark/shaderbench.py) names raw JSON by batch tag without driver; repeated calls also reuse the per-game summary path | C3 requires unique arm/block/attempt artifacts before timing; final aggregate rows do retain each arm's `reps_ns`, but they do not preserve every overwritten raw payload |
| [gpuguard.run_guarded](../src/core/gpuguard.py) directly launches a child and returns logs/status, without `run_recorded()` or a session environment step | C3 must connect guarded execution to the existing provenance owner; CLI invocation alone does not close gate 1 |
| [C++ measurement/output](../shaderlab/harness/harness.cpp) retains all `reps_ns`; trimming affects summary/stability; `bench shaders --help` has no trim option or explicit hash-selection option | C2/C3 require precise case selection and primary analysis from untrimmed data. Do not invent `--trim-worst 0` at the current CLI |
| `tcc session note --help` accepts `ref text`, whereas WORKFLOW/skills show `--text` | Use positional text in execution packets and report the stale example when updating its owning workflow |

The coverage limitation was also reproduced with an in-memory CPU fixture:
E2.2 declares three arms, but two duplicate `stock` rows for one executable
returned `arms=['stock']`, `stages_all_arms=1`, `join_rate=1.0`, `status='pass'`.
No corpus or GPU was involved. Reproduction command:

```bash
rtk proxy ./build/venv/bin/python - <<'PY'
import sys
sys.path.insert(0, 'src')
import pandas as pd
from experiment.registry import load
from experiment.runner import _join_report
rows = pd.DataFrame([
    dict(game='fixture', metric='vopd', pipeline_hash='input1',
         stage='compute', arm='stock', value=value)
    for value in (0, 99)
])
print(_join_report(rows, load('E2.2')))
PY
```

This diagnostic demonstrates current behavior, not desired acceptance. Future
regression checks must reject missing requested arms and conflicting duplicate
identities. No fix was implemented during this documentation task.

Several source comments/context files still overstate native-Vulkan correctness
or cancellation of timing bias. Apply the active methodology. Update an owning
CONTEXT.md when modifying that code, without starting an unrelated prose cleanup.

The static runner and the five scientific gates are different layers: its six
internal stages do not implement an output oracle, statistical decision, or
complete provenance verification. This explains why the table above can coexist
with passing repository lint.

## Tool inventory and promotion review

Every assignment includes every tool it reused, changed, created, or found
necessary, including experiments that stopped before implementation. Use the
[findings template](AGENT_FINDINGS_TEMPLATE.md); report “none created” explicitly
when existing tools sufficed. Describe purpose, inputs/outputs, ownership,
invocation, provenance, validation, failures, maintenance cost and missing work.

| Disposition | Evidence needed before a later integration decision |
|---|---|
| Reuse existing | A real recorded use satisfies the selected task; link existing owner and any applicable skill |
| Integrate code | A demonstrated workflow need, one appropriate package owner, a working caller/CLI, meaningful tests, recorded failure behavior and updated context |
| Extend an existing skill | A repeated procedure or gotcha belongs to increment/run-experiment/profile-audit/bench-deterministic/claim-audit; specify the exact missing guidance |
| Candidate new skill | A distinct repeated workflow, concrete trigger, prerequisites, bounded steps, success/stop signals and at least two successful independent uses supporting reuse |
| Keep local / defer | One-off utility or an unimplemented need; explain why a reusable interface or skill is premature |

The two-use threshold is a proposed review criterion for these packets, not a
claim about existing project policy. A skill packages a validated procedure;
it cannot make an invalid instrument valid. Skill creation, integration and
research outcomes are separate review decisions.

## Validation and confidence

Preparation baseline: `rtk proxy ./build/venv/bin/python -m pytest -q` → 11 passed;
`rtk proxy ./build/venv/bin/python scripts/lint_repo.py` → clean.
Read-only CLI checks: E2.2 show, shaderbench help, session-note help.
Ubuntu 24.04.4/Python 3.12.3 match the declared environment; `uv.lock`, `uv`, the
venv CLI and Fossilize executable exist. GPU readiness, clocks, Steam state and
current corpus completeness were not checked by a new run.

Final document checks: all 31 local links across the five new Markdown files
resolve; 11 assignments are present; I-001 remains the only OPEN board row;
ONGOING stays under 150 lines. New files have no trailing whitespace. The
whole-checkout whitespace check found existing issues in `mental_notes.txt`,
outside this edit.

Confidence is high in the inspected interface constraints and workflow ordering;
the interpretation of the two deferred routes is provisional. Timing feasibility
and every mechanism/performance hypothesis remain unvalidated. This guide uses
current local documents/code; it does not promote historical agent narratives or
new external references to evidence.
