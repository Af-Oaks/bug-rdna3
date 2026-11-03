# Findings report contract

For the [parallel campaign](PARALLEL_RESEARCH.md), each agent writes its final
report as `docs/findings/<plan>/FINDINGS.md` and the full increment records in
that directory's `INCREMENTS.md`. P2/P3's local records fulfill phase 5 without
concurrent edits to the main WORKFLOW log; P1 alone synchronizes global state.
The content requirements below apply unchanged.

Use this structure for `docs/findings/<increment-id>-<assignment-id>.md`.
This is a template, not a completed research record. Replace instructions with
observations; write NOT RUN, N/A with reason, or NONE where appropriate.
Do not fabricate example measurements. Preserve full evidence in linked artifacts.

## Decision and scope

Identify increment, assignment, owner, date, route IDs, state and plan version.
State the question and answer in two paragraphs, including a null, regression,
failed prerequisite or unresolved precision limit. Give confidence and name what
still needs validation. Distinguish source-verified, measured, derived, hypothesis
and historical/unverified statements under METHODOLOGY.

## Frozen design and provenance

Record the pre-run hypothesis, primary contrast and metric, eligibility rule,
drop condition, analysis settings and practical margin if timing applies.
Identify definition path/commit and changes after freeze; exploratory versus
confirmatory is an explicit field. Record the actual run/session identifiers,
input hash/membership, full pipeline/executable identity, profile/binary/ICD
hashes, source revisions and dirty state, device/driver and commands.

For historical evidence, include originating harness/tool, run ID and artifact
hash, and state whether the raw artifact was rechecked. A previous model's
summary is historical context, never a substitute for these fields.

| Evidence item | Path / command / revision | SHA-256 where applicable | What it proves and its limit |
|---|---|---|---|

## Work performed and findings

Explain the actual work and reasoning. Record every material finding, failed
attempt and contradictory observation relevant to the assignment. Link complete
errors/stack traces and raw tables; do not replace evidence with a chat transcript.
Explain deviations from the frozen plan and their effect on admissibility.

| Case / title / stage / actual wave size | Requested | Replayed / emitted | Paired | Missing / duplicate / failed | Explanation |
|---|---:|---:|---:|---|---|

Keep pipeline and executable counts in distinct columns/tables if they are
different units. Report B/C and B/A separately, with numerator/denominator and
units in headings. Preserve zero-denominator and unsupported-counter missingness.
For timing, show block count, per-block ratio, median ratio, interval, practical
decision and sensitivity analysis; repetitions within a block are not independent
blocks. Retain all invalid cases and reasons outside the valid-pair estimate.

## Five gates

| Gate | PASS / FAIL / NOT RUN / N/A | Artifact and reason | Which claims remain permitted |
|---|---|---|---|
| Identity/input | | | |
| Effect/null | | | |
| Coverage/joins | | | |
| Correct execution/timing | | | |
| Interpretation/replication | | | |

## Tools used, created, changed or still needed

Create one row for every relevant tool and expand any nontrivial entry below.
Status must distinguish reused, changed, created, required-but-unbuilt and deferred.

| Tool and status | Problem it solves / evidence of need | Existing owner or proposed path | Actual invocation and input → output | Validation / limitation | Proposed disposition |
|---|---|---|---|---|---|

For each changed/created/required tool, explain these five points:

1. Why existing project code, installed dependencies and standard library do or
   do not cover the requirement; checked prior art and why it fits or does not.
2. Minimal behavior, inputs/outputs and schema, actual CLI or clearly labelled
   proposed interface, dependencies and expected runtime/resource cost.
3. Provenance path, environment ownership, process isolation, failure recording,
   reproducibility, artifact retention and cleanup responsibilities.
4. Implementation and verification status separately: code written, tests passed,
   GPU-tested, committed. Include exact commands/results, and untested behavior.
5. Integration/skill assessment: existing owner/skill overlap, candidate trigger,
   prerequisites, ordered procedure, output contract, stop conditions, evidence
   of repeated use, remaining work and recommendation with rationale.

“No tool created; reused X for Y” is a complete outcome. An unbuilt tool needs a
bounded implementation specification and acceptance checks, not a stub or a claim
that it works. Do not implement a general report generator merely to fill this file.

## Sources and claim audit

| Claim / class | Primary source or local code revision / section | Identity and passage checked | What was actually read | Limit |
|---|---|---|---|---|

Use claim-audit before adding citations. A resolved DOI proves identity, not a
paper's result. Do not cite the attic as active evidence or infer hardware timing
from compiler counts. Add durable references to BIBLIOGRAPHY only within the
active question and after audit.

## Verification and handoff

| Check | Exact command | Result / exit code | Evidence path |
|---|---|---|---|

State what the findings permit and what they do not. Choose exactly one move:
advance, close, open or park, with its supporting evidence and one next action.
List touched files and unresolved limitations. Link the coordinator's appended
WORKFLOW record after review. The standalone report supplements that record;
it does not replace it.

If a session exists, the CLI syntax is `tcc session note SESSION_ID "TEXT"`, then
`tcc session close SESSION_ID`, through the project venv and RTK wrapper. Do not
create a measurement session merely to make a documentation-only task look run.
