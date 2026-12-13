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

## TCC and proposal synchronization

Every numbered TCC 1 or proposal revision (`docs/faculdade/tcc1/TCC1_v<N>.tex` and
`docs/faculdade/preprojeto/PRE_PROJETO_v<N>.tex`) must reflect the project's latest
architectural scope, active methodology, measurement formulas, characterization tables
(instruction latency/throughput and the 6-column RDNA3 audit matrix), and capture/replay
correlation pipeline (`ONGOING.md`, `docs/currentResearch.md`, `docs/rdna3-architeture/`).
Never edit a prior numbered revision (`v1..vN-1`) in place; always create `vN` and record
its `.validation.json` hashes. Do not frame the thesis narrowly around forcing `wave32`
versus `wave64`: the core scope is characterizing RDNA3 (`gfx1101`) performance and
microarchitectural weaknesses—and identifying compiler heuristics, workarounds, bugs or
hotfixes behind the gap between launch claims and independent reviews. In TCC 1, focus
strictly on explaining concepts, techniques, testing formulas, target latency tables, and
how game captures correlate with microbenchmark measurements. The user's 2026-11-04
request permits the measured latency table in TCC 1 with its conditions and status;
specific compiler-fix findings remain investigative directions for TCC 2.
Before drafting each revision, check the latest dated research records and tool status,
resolve conflicts with older summaries, and identify planned or unvalidated work as such;
do not infer completion from a plan. Recheck student, institution and advisor against the
original local course documents, not a generated revision or memory alone.

### TCC presentation and benchmark explanations

- Do not cite GitLab commits or the student's own project records as references in
  the TCC; retain hashes, commits and raw-data provenance in project records instead.
  Cite external manuals, papers and software documentation when appropriate.
- Use `docs/faculdade/tcc1/TCC1_v1.tex` as the visual and explanatory reference:
  include meaningful diagrams, figures and tables, worked concept explanations,
  and a timetable table. Revalidate its content; do not inherit outdated claims.
- When presenting benchmarks or latency tables, explain units and terminology
  alongside the table, including direct, long-chain and auxiliary constructions
  where used. Explain benchmark IDs such as MB-060 and how results were obtained.
  At the end of the TCC, include a table for each cited microbenchmark identifying
  its ID, target documented behavior, construction, controls and measured quantity;
  describe derived values and assumptions without inventing undocumented targets.

### Student's standing TCC iteration rules (2026-11-04)

1. Never cite code commits (Mesa, project or tool hashes) anywhere in the TCC text or
   references; name software by released or development version instead.
2. Every mention of a microbenchmark ID (`MB-nnn`) links to its row in the closing
   microbenchmark table (`\mb{nnn}` → `\hypertarget{mb-nnn}` in that table); every cited
   ID has a row there.
3. Frozen parts: when the student designates a frozen-sections file (suggested
   `docs/faculdade/tcc1/FROZEN.md`), copy those parts verbatim into the next revision and
   do not rewrite or re-audit them; spend the iteration on the unfrozen parts.
4. Every reference follows ABNT (NBR 6023 via `abntex2cite`) and carries a link when one
   exists (URL, or `https://doi.org/` for a DOI) with its access date.
5. ABNT presentation: bold is not used for emphasis. The only bold in running text is the
   first occurrence of a glossary term, which links to its row in the terms chart
   (`\termo{key}{text}`); every technical term used (e.g. spill, SIMD, wave) has a row.
   Textual charts are `quadro`s, numeric data are `table`s; every figure, table and
   quadro carries a `\fonte{}` line.
6. Every category label a table uses (e.g. a latency row's construction type) is defined
   precisely next to the table; vague labels are not acceptable.
7. Keep the software chain explicit: vkd3d-proton, SPIR-V, RADV (driver), NIR (Mesa IR) and
   ACO (RADV's back-end compiler) are distinct stages; never write "RADV/ACO" as if one
   component. An appendix explains the chain.
