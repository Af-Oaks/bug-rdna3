# Claims and findings

## Claim audit

Use the claim-audit skill before citing a source. Verify its identity and the
specific passage in the pinned source. DOI metadata proves bibliographic identity,
not empirical conclusions. Distinguish section read, abstract read and record
verified. Never infer publication absence from one failed DOI or universal novelty
from a search miss. Software, manuals, preprints and peer-reviewed papers differ.

| Claim class | Minimum support |
|---|---|
| Source-verified | Source/version and consulted passage, with its limits |
| Measured | Recorded run/input/tool identity and raw artifact |
| Derived | Formula, named inputs, units, denominator and reproducible calculation |
| Hypothesis | Uncertainty, test and outcome that would restrict it |
| Historical/unverified | Origin and missing checks; no promotion to measured evidence |

Active docs must not cite the attic as scientific evidence. Archival navigation
and correction history are allowed when explicitly identified; primary sources and
raw records support the corrected claim. Preserve originals with a manifest.

## Findings contract

Lead with the decision, confidence and remaining validation. Include scope, frozen
inputs/code, exact commands, artifacts with hashes, results with units/denominators,
five named gate verdicts, permitted/prohibited conclusions and one next action.
Show failures, nulls and regressions. Correct a completed record with an appended
review entry; snapshot the original before replacing an active report.

For each relevant tool state: purpose, existing owner/alternative, actual supported
invocation and I/O, provenance, tests actually inspected/run, limitations, and
retain/fix/defer/reject decision. Distinguish written, CPU-tested, GPU-tested,
integrated and committed. Never claim a CLI, test case or hash that was not checked.

Keep procedural repetition out of reports and scientific results out of rules.
Backlog ideas go to corpusToResearch; the active question goes to currentResearch;
new useful terms go to GLOSSARY; scoped references go to BIBLIOGRAPHY.

## Incremental behavioral model

Every relevant finding contributes to `docs/findings/rdna3-behavior/MODEL.md` through
one compact comparison card, linked to its full increment/artifacts. Use stable IDs.
Here **A = Expected** and **B = Observed**, not the experiment's A/B/C profile labels;
keep the actual intervention labels in a separate field. Never invent a new fact to
fill a card: confirmation, a narrowed limit, a failed gate or `no model change` counts.

| Card field | Required content |
|---|---|
| Scope/source | Behavior ID, device, document section/revision, conditions and claim class |
| A — Expected | AMD's documented behavior; separately label our derived prediction, assumptions and falsifier |
| B — Observed | Exact code/run identity, output or metric with units/uncertainty, gates and artifact links; use NOT RUN when absent |
| Compiler comparison | Pinned RADV/ACO function/pass, actual emitted ISA and controls; distinguish legality, policy, heuristic and correctness workaround |
| Model update | Supported, inconsistent under tested conditions, inconclusive or untested; new/retained/retracted constraint, alternatives and one next discriminator |

The model is a compact current synthesis; full evidence and dated changes stay in
INCREMENTS. Preserve earlier versions and append correction links when a verdict
changes. Label schematic edges documented, measured, inferred or unresolved; attach
behavior IDs. Agreement supports only tested conditions. A timing shortfall alone
cannot falsify undocumented throughput or prove a physical circuit/topology.

A compiler difference is not automatically a bug, optimization or AMD violation.
For a historical adaptation, record the introducing commit, relevant diff, stated
rationale/review and affected target. Claim a benefit only from a controlled contrast.
Attribute to Valve only when authorship/affiliation or a primary project statement
supports it; otherwise name Mesa/RADV/ACO and leave attribution or intent unresolved.
Model maintenance does not open another route: queue new tests in corpusToResearch.
