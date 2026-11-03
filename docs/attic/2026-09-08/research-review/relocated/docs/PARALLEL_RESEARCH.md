# Parallel research campaign — three independent plans

Authorized by the user's correction on 2026-09-07: one agent for the current
research and two separate agents for two other backlog topics, running in parallel.
Prepared against `20e4664` plus the working changes. No research run or agent was
started by preparing these documents. Use [the launch prompts](AGENT_LAUNCH_PROMPTS.md).

## The three assignments

| Agent / plan | Question | Independent starting evidence | Owned output directory |
|---|---|---|---|
| [P1 — current research](plans/parallel/CURRENT_RESEARCH.md) | What do wave preference and the VOPD pass change in emitted code and validated compute time? | Current E2.2 definition, frozen production input and existing runner | `docs/findings/current-research/` |
| [P2 — A1-11 delay hints](plans/parallel/DELAY_HINTS.md) | How does pinned ACO emit and encode S_DELAY_ALU, and what can a declared ISA sample establish? | Pinned Mesa implementation, local manual, existing ISA or its own recorded extraction | `docs/findings/delay-hints/` |
| [P3 — A1-14 LLVM coverage](plans/parallel/LLVM_COVERAGE.md) | At which stage do LLVM executable rows disappear, and which comparisons remain valid? | Existing E2.6 manifest, observations, session CSVs/logs and backend/export/parser source | `docs/findings/llvm-coverage/` |

P2 and P3 were selected because their starting evidence already exists; neither
requires P1 to finish. They are concrete backlog topics, not general ARM1/ARM2
expansion plans. Selecting the diagnosis in A1-14 does not authorize the gated
LLVM performance comparison. P2 does not authorize causal hint timing in A2-09.

## Campaign-specific application of the project rules

This is the explicit parallel campaign requested by the user. Within its scope,
W1 applies **per assigned plan**: one OPEN increment per agent, at most three
across this campaign. The three topics are fixed; no agent selects another route
because a result is inconvenient. All five METHODOLOGY gates and W2 remain binding.
This exception does not relax validity or create a standing permission for all
future backlog routes to run concurrently.

Each agent uses PICK → FREEZE → RUN → GATE → RECORD → DECIDE repeatedly inside
its assigned plan. DECIDE chooses one next increment, then the active goal
continues into that increment. “One move, then stop” ends the decision step; it
does not end the assigned multi-increment goal while required work remains.

Read AGENTS.md, REPOCONTEXT.md, RTK.md, WORKFLOW.md, METHODOLOGY.md, METRICS.md,
the assigned plan and its relevant ARM. Read the increment skill completely.
Read claim-audit for sources, profile-audit for profile changes,
bench-deterministic for timing and context-sync for project code changes.
Current user authorization and this documented campaign resolve the old global
serialization instructions in the earlier packets; no repeat permission is
needed just to start the assigned P2/P3 investigations.

## Separate ownership in the shared checkout

1. Each agent owns its output directory, including `STATE.md`, `INCREMENTS.md`,
   `FINDINGS.md`, tables, source-audit notes and any small analysis tools it creates.
   P1 increment IDs are `P1-001`, etc.; P2/P3 use their own prefixes. P1-001 maps
   to existing I-001 rather than opening another copy of that static question.
2. P1 alone updates root ONGOING/TODO, currentResearch and the main WORKFLOW
   board/log during execution, and owns changes to shared application code.
   P2/P3 keep their state and records locally; these satisfy the session-state
   and phase-5 obligations during this campaign. They do not overwrite another
   agent's files or update the global backlog/bibliography concurrently.
3. P2/P3 may create bounded analysis tools in their own output directories and
   use existing project modules. Proposed shared-source/profile changes are
   reviewable patch artifacts plus a concrete integration specification there.
   They must not wait for P1 to merge a patch before completing an independent
   source/diagnostic finding. A temporary research artifact is labelled as such;
   it is not advertised as an integrated CLI capability.
4. Give every agent/run its own session, experiment ID and artifact paths.
   P2/P3 may add a necessary new definition with prefix `P2-`/`P3-`; they do not
   overwrite E2.2/E2.6 or edit shared profiles to make a control pass. Record
   source/input/profile hashes before use and detect changes before interpretation.
5. P1 is the sole Git index/commit writer during this campaign and may make a
   scoped freeze commit of its own reviewed experiment files when required for
   its authorized execution. P2/P3 leave their changes for coordinated review
   and record exploratory status for uncommitted definitions. Do not stage
   unrelated files or another agent's work. A commit alone does not establish
   full input/profile/binary identity.

Read shared sources at a recorded revision/snapshot and retain the relevant
content/hash before another agent edits them. P2/P3 own their evidence and can
finish with required-but-unbuilt integration work fully specified. Installed
builds and frozen corpora must not be replaced underneath another active run.

## Parallel investigation, exclusive device access

Sources, literature, existing logs, CPU fixtures, analysis and writing can run
concurrently. Every new Vulkan replay/extraction, benchmark, GPU clock change,
or modification to a shared corpus/build uses the same exclusive lease. A replay
can perturb a timing run even though it does not dispatch the captured workload.

Use the installed `flock` utility, not a new scheduling service. All agents use
the **same absolute path**, even from a separate checkout:

```text
/home/methos/Documents/faculdade/TCC_bug_amd/build/research-campaign.gpu.lock
```

For a single existing CLI operation, the invocation shape is:

```text
rtk proxy flock -n -E 75 /home/methos/Documents/faculdade/TCC_bug_amd/build/research-campaign.gpu.lock ./build/venv/bin/tcc <actual supported command and arguments>
```

This is a command template, not an executable example. Exit 75 means busy:
continue independent work and retry with the available wait mechanism, at most
60 seconds per wait. Do not delete the lock file or run around it. Lock contention
alone is not a scientific failed gate or permission to mark the goal blocked.

For timing, hold the lease across **pin → calibration → all paired blocks →
restore auto** in one controlling process; taking separate locks per subprocess
does not protect the interval. The timing agent must implement/check guaranteed
cleanup on failure and interruption using the existing instrument owners. Record
before/during/after clock and thermal state. CPU-heavy compilation and stress
tests also wait during this protected timing interval to avoid contaminating it.

All GPU/corpus operations still go through the project venv `tcc` and existing
environment/provenance/isolation owners. Offline analysis tools retain input and
code hashes, exact commands and session provenance for thesis-bound subprocesses.
No raw shell driver environment can substitute for `profile_env()`.

## Persistent-goal execution contract

### Continue while useful authorized work remains

An agent is assigned the **entire plan**, not its first subsection. Start or
resume the chat's persistent goal, then execute. Keep one local increment open;
finish its written record, choose the next required increment and continue without
asking “shall I proceed?” for already authorized work.

Do not declare the goal complete after reading, planning, one test, one source,
one gate failure, one useful observation, or a progress summary. Exhaust the
plan's independent checks and meaningful alternatives. Diagnose a failed gate
and fix a bounded in-scope instrument defect when authorized. Never rerun an
unchanged failing command indefinitely or hunt for a positive sign.

After each increment and before context compaction, update STATE and INCREMENTS
with the question, freeze, exact commands/results, evidence paths, gate verdicts,
tool status, remaining acceptance criteria and one next action. Resume from that
record after compaction; do not restart completed work.

### Distinguish a completed finding from an external blocker

A supported null, regression or diagnosed lack of eligible cases can complete a
research outcome after all relevant checks and required reporting are done. It
does not imply a positive hypothesis, successful timing or working missing tool.

A missing permission/input or unavailable device can prevent required execution.
Finish independent source checks, offline diagnostics and report sections first;
then state the exact blocker, attempted alternatives, unfinished criteria and
smallest required external action. Keep blocked execution separate from a proven
scientific null. Do not claim the whole goal complete merely because a blocker
has been documented.

Use goal status tools according to their actual availability and instructions.
If `update_goal` requires the same blocker in three consecutive goal turns before
marking blocked, respect that threshold; do not manufacture attempts or busy-loop
to satisfy it. User cancellation and product/session limits take precedence over
persistence. Do not change permissions or budgets to evade a stop.

### Complete only with an auditable deliverable

Before completion, verify all applicable plan acceptance criteria, run relevant
checks and repository lint, and produce a final FINDINGS.md using
[the existing template](AGENT_FINDINGS_TEMPLATE.md). Include all material findings,
negative evidence, contradictions, coverage and inference limits. Link raw logs,
tables and reproductions, not just another proposed investigation.

For **every** reused, created, modified, required-but-unbuilt or deferred tool,
explain why it is needed, existing alternatives, owner/path, invocation and I/O,
provenance, validation, limitations, maintenance cost and proposed integration or
skill disposition. Describe built, CPU-tested, GPU-tested and committed separately.
No new skill or integration is claimed merely because its specification exists.

Final goal completion requires a row-by-row acceptance audit with evidence links
and no unexplained pending work. If a scientifically justified terminal outcome
makes downstream steps inapplicable, explain the dependency and mark them N/A;
do not waive a criterion solely because it is difficult. An actual external
blocker leaves the affected execution criteria incomplete.

## Preservation and later integration

The previous [dispatch guide](AGENT_RESEARCH_PLANS.md),
[current-study detail](plans/CURRENT_STUDY.md),
[ARM1 expansion](plans/ARM1_CORPUS_EXPANSION.md),
[ARM2 mechanism extensions](plans/ARM2_MECHANISMS.md) and
[findings template](AGENT_FINDINGS_TEMPLATE.md) remain in place. The older dispatch
sequence is superseded only for this campaign; its technical review and follow-up
material are retained. The three new launch targets are the table at the top.

After the agents finish, a coordinator reviews their independent reports and
patches, resolves shared-source changes, and promotes sources/tools/skills with
their evidence. This integration is not a dependency for an independent P2/P3
findings report. No document is deleted and no research result is invented here.

## Preparation verification

The baseline Python suite passed all 11 tests; final repository lint and scoped
whitespace checks passed. All 166 checked local Markdown links resolve. The
three goal objectives contain 1,670, 1,841 and 1,940 characters, below the verified
4,000-character limit. Every original line of the five earlier planning documents
remains in order relative to checkpoint `20e4664`; none was discarded.

Confidence is high in the document/command checks and independent starting
scopes. GPU access, scientific outcomes and sustained goal execution have not
been tested in this planning task. The agents must validate them during execution.
