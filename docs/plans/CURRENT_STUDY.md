> Scoped plan reference. Execute only the next increment selected in [currentResearch](../currentResearch.md); [the September 8 review](../findings/review-2026-09-08/FINDINGS.md) overrides earlier readiness/completion claims.

# Plan C — current wave-policy and VOPD study

Preserved technical packet. For the parallel campaign, launch
[P1](parallel/CURRENT_RESEARCH.md); its scope and campaign contract govern dispatch.

Status: ready to delegate **C1 only** within I-001. C2–C4 are conditional future
increments. Read the [dispatch contract](../../.rules/COLLABORATION.md) and include
it with each assignment. Every assignment writes the
[findings report](../../.rules/REPORTING.md).

## Goal and acceptance

Answer the question in [currentResearch](../currentResearch.md): when does the
VOPD-pass intervention improve time, and when does the total wave-policy effect
differ? Start with what is emitted on one frozen Sol Cesto snapshot; then qualify
one compute case and measure it. A valid negative answer is sufficient.

Use A=`stock`, B=`stock-wave32`, C=`stock-wave32-novopd` throughout. The primary
timing ratio is **t(B)/t(C)**: lower means enabling the VOPD pass helps. The
secondary policy ratio is **t(B)/t(A)**. Print these formulas in every timing
table: the prose “A/B comparison” does not define ratio direction.

| Assignment | Increment boundary | Required handoff |
|---|---|---|
| C1 | Finish I-001's static question | Frozen identity, five-gate record, coverage and paired static tables |
| C2 | Open only after C1 is recorded and its relevant prerequisites hold | Candidate acceptance/rejection table and a fully specified oracle, or written absence of a qualifying case |
| C3 | Open only if C2 identifies a concrete missing execution capability | Minimal validated compute/provenance path, calibration record, tool report |
| C4 | Open only after an executable correct case and timing gates exist | Paired timing result, uncertainty, scope and one next move |

If C2 finds a fully validated existing path, skip C3 through a recorded DECIDE;
its requirements still need evidence. If C1 fails a validity gate, close its
record and address that specific failure before selecting a timing increment.

## C1 — one interpretable static comparison

**Role:** production-corpus measurement owner.
**Context / routes:** I-001; A1-01 through A1-05. The E2.2 definition is revised
and currently uncommitted. The recorded 300-stage pilot and later E2.6 snapshot
are different inputs; no historical total is an acceptance target.
**Relevant code:** `src/experiment/{registry,runner,results}.py`,
`src/analysis/{stats,compare,isa}.py`, `src/shader_extractor/{corpus,foz}.py`,
`src/core/{config,provenance,session}.py`, `src/cli.py`,
`config/experiments/E2.2.toml`, the three profiles and owning CONTEXT.md files.

1. **FREEZE:** verify the merged input through the corpus owner/CLI; record
   membership, hash, capture-source provenance and tool identity. Audit the
   definition and positive controls; the 99% wave-size bite threshold is a
   pilot instrument assertion, not a universal prevalence hypothesis. Freeze
   selection, metrics and drop condition before seeing new data. A failed
   applicability check is recorded, not weakened to produce an answer.
2. **RUN:** use the commands below after the freeze. Audit actual emitted wave
   sizes and VOPD with representative final assembly. The ISA CLI currently
   restricts profile choices; if it prevents B/C inspection, extend the existing
   profile-aware extraction path minimally and verify environment forwarding.
3. **GATE:** inspect raw tables before duplicate-collapsing summaries. Require
   every requested arm, full executable-name uniqueness, static A/A agreement
   and nonvacuous bite checks. Record requested pipelines, emitted executables
   and joined rows separately; inspect missingness even if coverage exceeds 95%.
4. **RECORD / DECIDE:** write a coverage table; a stage/actual-wave transition
   table; paired B/C and B/A static effects with raw denominators, unchanged
   cases and regressions. Write I-001's record even when a gate fails, then make
   one move supported by it. Gate 4 timing is N/A for this static increment.

**Schema / metrics:** retain game, frozen corpus identity, pipeline type where
available, pipeline hash, full executable name, arm and provenance. Report
VOPD prevalence, D/V and 2D/(V+D), VGPR/spills/code size, and physical-wave
capacity derived per arm using METRICS. Keep undefined ratios missing.
`inverse_throughput` deltas are model changes, never measured gains. Stratify B/C
by equal actual wave size; flag exceptions instead of pooling them.

**Tool deliverable:** reuse registry/runner/compare/ISA. Document the join
limitations in the dispatch guide. First verify raw data using existing pandas
capabilities; if an automated output claims invalid coverage, fix its existing
owner with duplicate/missing-arm regression cases. Add only the analysis needed
to produce the requested tables through the recorded workflow. Explain whether
it merits an existing command extension or remains a one-study analysis.

**Exact checks / execution entry points:**

```bash
rtk proxy ./build/venv/bin/python -m pytest -q
rtk proxy ./build/venv/bin/tcc doctor
rtk proxy ./build/venv/bin/tcc experiment show E2.2
rtk proxy ./build/venv/bin/tcc experiment run E2.2 --session-game solcesto
rtk proxy ./build/venv/bin/python scripts/lint_repo.py
```

The run command is for the executing agent after FREEZE, not this planning task.
Report the resulting session/run paths and artifact hashes. If code changes,
the full test command must include meaningful duplicate/missing-arm or profile
forwarding checks added with the change; a passing old suite is insufficient.

**Exclusions / stop:** no timing, corpus expansion, LLVM comparison or allocator
patch. No eligible wave32/VOPD pairs closes a bounded static finding; no forced
positive result. A failed identity/null/coverage gate ends inference at that gate.
**Deliverable:** `docs/findings/I-001-C1.md`, with complete tool inventory and a
coordinator-appended WORKFLOW record. Static closure does not wait for C4.

## C2 — qualify exactly one compute case

**Role:** compute correctness and case-selection owner.
**Context / routes:** A1-09/A1-10 and A2-01/A2-02; inspect the Sol Cesto compute
candidates identified in C1, then Mechabellum only if needed. Prior successful
dispatch or a native-Vulkan label does not establish resource semantics.
**Relevant code:** `src/benchmark/shaderbench.py`, `shaderlab/harness/`,
`src/shader_extractor/foz.py`, `src/analysis/isa.py` and owning contexts.

1. Freeze selection using static features, before timing: actual wave32, B-side
   VOPD, defined useful work and inspectable resource use. Preserve all screened
   candidates and rejection reasons; no selecting the fastest observed shader.
2. Inspect SPIR-V, bindings, descriptor counts/types, push constants, addresses,
   specialization constants and workgroup geometry. Specify legal inputs and an
   independent expected output with tolerance, including FP contraction/rounding.
3. Decide whether the current path can execute only that declared case and
   validate its output. `--top` selects sorted hashes; it is not an arbitrary
   case selector. There is no complete authored-oracle path in the current code.
4. Write either a justified accepted candidate and oracle contract, or a
   rejection record plus one minimal authored-canary specification for C3.
   Do not launch undefined candidates to discover whether they fault.

**Schema / deliverable:** candidate identity, provenance, API evidence, resource
contract, actual subgroup, VOPD, oracle/tolerance, eligibility verdict and reason;
`docs/findings/<increment-id>-C2.md`. A tool inventory is required even if nothing
was built. Input validation and output validation must be distinct statuses.

**Checks:** inspect `rtk proxy ./build/venv/bin/tcc bench shaders --help` and
`rtk proxy ./build/venv/bin/tcc isa extract --help`; run repository lint. Record
actual recorded extraction/inspection commands in the report. Manual source
inspection can establish a specification, not a GPU correctness PASS.
**Stop / exclusions:** no performance result, graphics harness, general descriptor
reconstruction, or D3D12 raw-pointer canary. No qualifying case is a completed
finding and a concrete reason for an authored case, not an endless candidate hunt.

## C3 — close the specific execution and provenance gaps

**Role:** minimal compute-instrument implementation owner.
**Context / routes:** C2's recorded missing prerequisites; A2-02/A2-04. This is
conditional tool work that must end in a validated instrument or a written failed
gate. It is not itself evidence that VOPD improves execution time.
**Relevant code:** `shaderlab/harness/`, `src/benchmark/shaderbench.py`,
`src/core/{gpuguard,provenance,session,config}.py`, `src/analysis/`, `src/cli.py`.

1. Compare extending the Fossilize-backed execution path with a small authored
   workload entry in the existing harness. Prefer extension if it can express
   exact inputs/readback simply; otherwise propose the bounded authored path
   with its cost and obtain any required architectural approval before building.
   Reuse installed Vulkan/Fossilize APIs; no second generic benchmark framework.
2. Implement only the missing case selection, explicit resources/readback and
   CPU oracle. If authored work is necessary, start with one observable FP32
   case; add independent-accumulator and dependency-chain variants only after
   the end-to-end oracle works. Verify final code retains the intended work.
3. Close the source-inspected timing blockers: connect process isolation to the
   provenance owner and record the actual child environment; give each arm,
   block and retry unique artifacts; preserve device/driver/timestamp metadata
   and all raw repetitions. Prevent old files from being accepted after failure.
   Do not bypass gpuguard to gain provenance or duplicate environment ownership.
4. Add a bounded block driver/analysis only if existing tools cannot express
   the protocol. Freeze block ordering, input reset semantics and invalid-block
   rules. Analyze `reps_ns` untrimmed; the current trimmed summary/stability filter
   cannot silently define the primary sample. Preserve A/A identities without
   collapsing two runs under the same dictionary key.
5. Validate deterministic fixtures and error paths first; then validate outputs
   for every profile and perform a declared calibration pilot using
   bench-deterministic. Identify the GPU dynamically, record clock/thermal
   state, and restore `auto` on success, failure and interruption. Lack of clock
   control is a recorded prerequisite failure. Write the tool report and stop.

**Schema / deliverable:** named case/source/input hash, expected and observed
output, tolerance result, profile and actual environment, block/order/budget,
raw repetitions, guard status, artifact identities and restoration evidence;
`docs/findings/<increment-id>-C3.md` plus working code and updated contexts.

**Acceptance checks:** `rtk proxy ./build/venv/bin/python -m pytest -q` must include
meaningful checks for artifact separation across arms/blocks, stale-output
rejection, exact environment recording, output mismatch and block pairing.
Use an independent oracle and CPU fixtures, not assertions mirroring code.
Record the actual newly implemented CLI and its successful/failing invocations;
this packet deliberately does not advertise a nonexistent authored command.
Finish with `rtk proxy ./build/venv/bin/python scripts/lint_repo.py`.

**Stop / exclusions:** stop if correctness, intended emitted code, provenance
or clock restoration cannot be demonstrated. No occupancy grid, compiler patch
or skill creation. Document required-but-unbuilt tools if a prerequisite fails.

## C4 — measure the current question and close its scope

**Role:** controlled timing and interpretation owner.
**Context / routes:** A2-01 through A2-04 and A1-08. Activate after the written
case/oracle/instrument gates pass. Consult C3's actual CLI; the legacy harness
invocation alone does not implement this protocol.
**Relevant code:** validated compute path, `src/analysis/`, experiment definition
and session/result owners; [METHODOLOGY](../../.rules/METHODOLOGY.md) and [METRICS](../../.rules/METRICS.md).

1. FREEZE the primary t(B)/t(C) endpoint and secondary t(B)/t(A), two useful-work
   budgets, case/control geometry, warmup, repetitions, output tolerances,
   reset semantics, drift/failure criteria, bootstrap settings and independent
   held-out validation policy. The proposed design is 20 balanced paired blocks
   per workload/contrast/budget and a 2% practical margin; justify or revise
   these from a separate pilot before confirmatory data, never after it.
2. Verify A/A calibration, per-profile correctness, actual wave size, VOPD and
   immutable inputs. Run with bench-deterministic, balanced BC/CB and BA/AB order,
   complete raw evidence and clock restoration. One GPU owner only.
3. Compute untrimmed within-block treatment/control ratios and their median;
   obtain 95% bootstrap intervals by resampling whole blocks. Keep invalid
   pairs and reasons in coverage. Use the legacy trimmed estimate only as
   sensitivity analysis. Do not claim individual-dispatch sample distributions.
4. Classify intervals entirely inside [0.98,1.02] as practically equivalent,
   entirely below as improvement, entirely above as regression; otherwise
   report inconclusive practical magnitude. If the margin was revised before
   freeze, use that value. Report raw intervals, resources and code changes;
   two budgets test overhead sensitivity, not an assumed linear timing model.
5. Write the result and one move. Replicate on held-out cases before a broader
   mechanism claim, or explicitly restrict the conclusion to the tested case.
   If replication needs another increment, select only that next step; do not
   open both expansion plans. A precise null is not a reason to seek a winner.

**Deliverable / checks:** `docs/findings/<increment-id>-C4.md`, raw blocks,
analysis artifact and commands, output checks, intervals and five-gate record.
Run the actual C3-provided analysis command, verify ratios against hand-calculated
small fixtures and finish with repository lint. No fixed command for unbuilt
analysis is presented as available. Success is a reproducible bounded conclusion,
including a failed gate or precision limit, not a required speedup.

**Tool assessment:** distinguish orchestration, sample analysis and validation
from research evidence. Prefer extending bench-deterministic/run-experiment
guidance after successful use; a new skill requires a distinct repeated task.
