> Scoped plan reference. Execute only the next increment selected in [currentResearch](../currentResearch.md); [the September 8 review](../findings/review-2026-09-08/FINDINGS.md) overrides earlier readiness/completion claims.

# Plan M — ARM2 controlled-mechanism follow-up

Preserved follow-up packet, not a parallel launch target. The independent
backlog plans are [A1-11](parallel/DELAY_HINTS.md) and [A1-14](parallel/LLVM_COVERAGE.md).

Status: **DEFERRED**. Proposed third packet under the provisional scope in the
[dispatch guide](../../.rules/COLLABORATION.md). Use its common contract and the
[findings template](../../.rules/REPORTING.md) for each assignment.

## Goal and activation

Explain one observed effect after the current VOPD study using a selective,
correctness-checked intervention. Follow [ARM2](../ARM2_COMPILER.md), with
`S_DELAY_ALU` as the intended next mechanism in currentResearch. Static hint
characterization can produce a useful negative or descriptive result even if
causal timing remains gated.

Activate only at PICK with the predecessor's written finding and a usable
controlled-compute instrument. Select one eligible route; do not launch a hint,
occupancy, allocator and scheduler sweep together. A generic desire to optimize
the compiler does not satisfy a route's prerequisite.

| Candidate route | Evidence needed to select it | First bounded result |
|---|---|---|
| A1-11 → A2-09: delay hints | Reproducible emitted hints and, for causal timing, a defined dependency-sensitive case and selective intervention | Static density/classes, followed only if justified by controlled hint timing |
| A2-05: resource threshold | Observed allocation/capacity transition plausibly relevant to a validated timing result | One actual resource boundary tested under controlled useful work |
| A2-06 → A2-07: bank opportunity | Analyzer legality validated against ACO, feasible compatible bank-blocked pairs and timing relevance | Validated opportunity inventory before considering an affinity patch |
| A2-08: VOPD window | Pass-input evidence that the local window excludes a relevant legal opportunity | One selective window perturbation; source-level distance alone is insufficient |

The last three are alternatives at a later PICK, not preauthorized additions to
the delay study. Their prerequisite may remain unmet after this entire packet.

## M1 — characterize the selected mechanism before a patch

**Role:** source and final-assembly mechanism owner.
**Context / routes:** default recommendation A1-11, with A2-09 still gated;
use the current-study result and a declared ISA sample. Other table routes
require their own recorded selection first.
**Relevant code:** `src/analysis/{isa,pairing}.py`, the selected profiles,
`lib/mesa/src/amd/compiler/{aco_interface,aco_insert_delay_alu,aco_scheduler_ilp}.cpp`,
`lib/mesa/src/amd/vulkan/radv_shader.c`, local RDNA3 manual and owning contexts.

1. Verify the actual Mesa revision and re-read the relevant source/manual
   passages under claim-audit. Pin exact sections and boundaries of each claim.
   Existing bibliography entries are reading leads, not clearance for a new claim.
2. Freeze a small ISA sample by explicit input identities, actual wave size and
   declared selection rule. Reuse recorded extraction and final assembly only.
   Count hint instructions separately from required waits and NOPs.
3. For the delay route, classify hint dependency fields and density using
   METRICS, preserving unknown/reserved encodings. Cross-check representative
   cases against the manual and compiler. A hint count is not stalled cycles.
4. Write the descriptive result and whether it supplies a concrete causal test.
   If not, close/park with the missing prerequisite; do not invent a latency
   number or treat a compiler model as the missing evidence.

**Schema / deliverable:** source audit table; case/profile/actual wave/ISA hash;
hint count and denominator, dependency classes and unknowns; required-wait counts;
`docs/findings/<increment-id>-M1.md`.
**Tools:** reuse ISA parsing/extraction. If field decoding is absent, add a small
decoder to the existing analysis owner with real emitted examples and independent
manual-grounded fixtures; do not build a complete ISA simulator or latency atlas.

**Checks:** `rtk git -C lib/mesa rev-parse HEAD`, recorded ISA commands from the
current validated CLI, `rtk proxy ./build/venv/bin/python -m pytest -q` for parser
changes, and repository lint. Classify code/decoding results separately from
measured timing. **Stop / exclusions:** no compiler mutation or GPU timing in M1;
no assertion that an absent hint causes a stall or that density ranks cost.

## M2 — establish one selective intervention

**Role:** bounded compiler-instrument owner.
**Context:** a written M1 result selecting A2-09, or a separately selected
alternative with its table prerequisite met. The validated C3 compute/oracle
path must be reusable. No verified delay-disabling debug flag is assumed.
**Relevant code:** selected pass in the pinned Mesa tree,
`custom_mesa_layer/`, `scripts/build_custom_aco.sh`, existing profiles,
`src/core/{config,provenance,gpuguard}.py` and relevant analysis owner.

1. State the exact perturbation and what must remain fixed. For delay hints,
   preserve every correctness-critical wait and the useful computation. Record
   incidental downstream code/resource changes and narrow causal claims if
   the intervention is not selective enough.
2. Compare reuse of an existing, source-verified selective control with a small
   instrumented custom build. Prefer an existing control only if its emitted
   effect meets the contract. `force-waitdeps` is not assumed to disable hints;
   broad `nosched` also removes VOPD and cannot isolate its window.
3. Obtain the project's required explicit approval for the concrete compiler
   patch/architectural choice before mutation. Then change only the selected
   mechanism in the existing overlay, build through the recorded toolchain,
   and retain source/binary/build-log identity. Never trust a `custom` label
   as proof that the patch applied.
4. Validate IR/allocation/ISA legality, oracle outputs and intended emitted
   effect. Audit the changed profile with a nonvacuous positive control; compare
   unchanged custom/stock output when applicable before enabling the perturbation.
   Write an instrument-validation result, not a timing-benefit claim.

For an occupancy alternative, vary actual rounded allocation across one observed
threshold and check spills/LDS/workgroup constraints. Source variable count is
not allocated VGPR count. For a bank alternative, validate implicit operands,
opcode legality, commutativity, block boundaries and non-overlapping feasible
pairs before proposing affinity placement. Neither alternative is run as part
of a selected delay experiment.

**Schema / deliverable:** exact source diff/commit and build hashes, control and
treatment definitions, full ISA comparison, output validation and failed cases;
`docs/findings/<increment-id>-M2.md` plus changed owning contexts if code changes.
**Tools:** minimal pass control or decoder/oracle extension only; no joint global
allocator, general schedule search, new backend or guessed hardware counter.

**Checks:** record the exact supported overlay build command after inspecting
`scripts/build_custom_aco.sh`; inspect `tcc profile audit --help`, then audit the
actual new profile through the venv/RTK and recorded session. Run the applicable
compiler tests, full Python suite for Python changes, and repository lint.
The report must give resolved commands, not leave these as future instructions.
**Stop:** no selective change, no positive-control effect, legality failure or
oracle failure closes a gate result and prevents M3.

## M3 — measure one mechanism contrast

**Role:** controlled-mechanism timing owner.
**Context:** M2's validated intervention, C3's validated timing instrument,
M1's preselected case and an appropriate dependency/control case.
**Relevant code:** recorded benchmark/analysis owners and the new experiment
definition; [METHODOLOGY](../../.rules/METHODOLOGY.md).

1. Freeze a single primary contrast and ratio direction, useful work, actual
   wave size, geometry, resource conditions, two work budgets, correctness
   tolerance, block count, invalidation rules and practical margin. For hint
   work, hold wave concurrency fixed for this first contrast; a concurrency
   sweep is a later increment if required by the result.
2. Run output checks and A/A calibration before interpretation. Apply
   bench-deterministic, balanced order, recorded actual environment and raw
   samples, and restoration to `auto`. Use the established untrimmed analysis.
3. Report median block ratios and 95% whole-block bootstrap intervals for the
   declared contrast and controls. Include regressions, practical equivalence,
   failed cases and unresolved precision; no extending until significance.
4. Interpret against the discriminating control and the final ISA/resource
   changes. Attribute only the tested intervention under these conditions.
   Write the record and one move, including park/close if the control fails.

**Deliverable / checks:** `docs/findings/<increment-id>-M3.md`, oracle results,
raw blocks, analysis command/settings, source/ISA/artifact hashes, gate table;
run the validated CLI/analysis commands from C3 and repository lint. Repeat
tests only for changed code or a specific unresolved validation concern.
**Tools / exclusions:** reuse timing and statistics. No new counter collector
unless an unavailable measurement blocks this selected question; no inference
of hardware stall cycles, die area or other GPU generations from the result.

## M4 — replicate, then recommend one disposition

**Role:** independent replication and integration reviewer.
**Context:** M3's frozen hypothesis, precise scope, code and artifacts. Use
held-out inputs not used to choose or tune the intervention.
**Relevant code:** the exact M2 build/profile and C3 analysis path; source audit
and tool inventories from all predecessor reports.

1. Freeze held-out selection and the same primary comparison before looking at
   its outcome; explain what kind of generalization it can test. If no valid
   held-out case exists, record that limit and keep the original conclusion local.
2. Reproduce the full input/effect/null/correctness/timing chain with independent
   blocks. An opposite sign is a result to preserve, not an outlier to remove.
3. Compare original and held-out results without treating repetitions as extra
   games. Distinguish failure to reproduce the intervention from a valid
   intervention with a different timing response.
4. Recommend one research move and, separately, each tool's disposition:
   integrate, extend existing skill, candidate skill, keep local, or defer.
   Include exact usage examples, prerequisites, failure/restoration behavior,
   tests and maintenance costs. Do not implement the recommendation in this review.

**Deliverable / checks:** `docs/findings/<increment-id>-M4.md`, independent run
identities and analysis, complete source/claim audit, tool assessment; exact
recorded rerun/analysis commands and repository lint. Successful closure includes
failed replication, provided the evidence and scope are written.
**Exclusions:** no automatic patch merge or skill installation, no claims of
universal novelty/optimality, no search for a substitute positive result.

## Completion and limits

The ARM2 contribution is a controlled, interpretable mechanism result with
correctness and replication limits. A compiler improvement is optional. A failed
gate or precise null can finish the route; only absent documentation leaves the
increment unfinished. Leave occupancy/bank/window alternatives gated unless the
written record opens exactly one of them.

Confidence: high in the plan's alignment with the current ARM2 protocol; the
existence, selectivity and performance effect of a new intervention are unknown.
