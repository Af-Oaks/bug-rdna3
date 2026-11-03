> Closed campaign plan, retained for traceability. Its assignments are not active authorization. Use [currentResearch](../../currentResearch.md) and [the completed review](../../findings/review-2026-09-08/FINDINGS.md).

# P3 — A1-14: diagnose LLVM executable coverage

The goal is to diagnose a coverage failure, not to rank backend performance.
The gated performance comparison remains gated until this evidence permits it.

## Question and independent inputs

Where do the missing executable rows in the recorded E2.6 ACO/LLVM comparison
disappear: requested input, replay/compilation, driver statistic export, parsing,
deduplication or joining? What can be established at the exact recorded revisions?

Start at `data/results/E2.6/20260902-215918/manifest.json` and `observations.csv`.
Follow the manifest to its recorded session, raw/tidy CSVs and logs. The manifest
records exploratory status and a failed coverage gate. Recompute counts from raw
identities; old narrative percentages and filenames are not evidence of cause.
Historical source-harness provenance must travel with every reused observation.

Read ARM1/ARM2, METHODOLOGY, METRICS and claim-audit. Inspect
`src/experiment/{runner,results}.py`, `src/analysis/{stats,compare}.py`,
`src/shader_extractor/foz.py`, pinned Fossilize replay/export logic and RADV's
backend-selection/executable-statistics paths. Locate actual symbols rather than
assuming that missing statistics imply failed compilation.

## Increment sequence

1. **P3-001 — reconstruct the denominator.** Freeze existing artifact hashes and
   revisions. Recompute unique full pipeline/executable identities per arm;
   distinguish repeated metric rows in long format from true duplicate identities.
   Compare raw export, tidy CSV and observations. Preserve both missing directions,
   unexpected stage names, absent metrics and duplicate/conflicting rows.
2. **P3-002 — localize disappearance.** Trace each missing stratum through the
   recorded request/replay/export/parser/join chain. Inspect complete logs and
   exact source branches. Test competing explanations with falsifiable evidence;
   classify a cause as established only at the boundary actually observed.
3. **P3-003 — discriminate remaining explanations.** Use CPU parser/merge
   reproductions first. If necessary, declare a small deterministic subset with
   missing and surviving controls and perform your own recorded replay under
   the campaign lease. Do not wait for P1's study. Match the historical input
   and binaries or explicitly treat changed conditions as a new diagnostic run.
4. **P3-004 — bounded fix or integration specification.** If a local defect is
   demonstrated, produce an independently tested tool/patch in your own output
   directory with a precise proposed shared owner. Do not mutate shared runner,
   stats, profile or corpus state concurrently. If the limit is in the backend
   or required artifacts are absent, explain the actual boundary and evidence.
5. **P3-005 — evidence-backed conclusion.** Reproduce the accounting, test the
   strongest remaining counter-explanation, give corrected admissible comparison
   scope, and finish the findings/tool report and acceptance audit. A first
   missing-row count alone does not finish this plan.

There is no requirement to restore 100% coverage or find a compiler bug. A
supported export limitation, request mismatch or parser defect is a useful
answer. “LLVM cannot compile these shaders” requires compile-failure evidence;
absent statistic rows alone cannot establish it.

## Tables and tools

Produce an accounting table with requested input, replayed pipeline, raw exported
executable, parsed executable and joined executable as distinct units/stages.
For each missing stratum, record count, representative full identities, last
observed boundary, competing explanations and supporting/refuting evidence.

Use the existing parser plus pandas joins with explicit uniqueness validation.
Never use generated shader hashes as the cross-profile identity. ACO-only counters
remain unsupported/missing under LLVM even when stored as zero. Do not rank
complete-case backend averages or turn unsupported counters into differences.

Own diagnostic scripts, fixtures and proposed patches under
`docs/findings/llvm-coverage/`. Test missing-arm, conflicting-duplicate and
raw-to-tidy cases with independent expected counts. State exactly how a tool
would integrate into the existing stats/experiment owner and what still needs
validation. No new generic database, backend benchmark suite or shader compiler.

```bash
rtk proxy ./build/venv/bin/tcc experiment show E2.6
rtk proxy ./build/venv/bin/tcc experiment run --help
rtk proxy ./build/venv/bin/python -m pytest -q
rtk proxy ./build/venv/bin/python scripts/lint_repo.py
```

These are read-only interface/baseline checks, not proof of a new measurement.
If a new run is necessary, use a separately named `P3-` definition and your own
session, freeze its sample and positive controls, and record the actual CLI
command. Do not overwrite historical E2.6, suppress its failed gates or run the
full corpus merely because the command already exists.

## Output and acceptance

Write `docs/findings/llvm-coverage/STATE.md`, `INCREMENTS.md` and `FINDINGS.md`.
Include raw evidence links/hashes, exact commands, complete errors, counterexample
fixtures, a claim audit and all tools reused/created/required. Do not update the
global backlog, ONGOING or another agent's report.

| Criterion | Evidence required |
|---|---|
| Historical identity rechecked | Run/session/source-harness and input/output hashes; exploratory label retained |
| Missingness reconstructed | Stage/arm accounting, complete input/executable keys, duplicate and missing-counter treatment |
| Cause localized or constrained | Competing explanations tested against raw logs/source and targeted discriminating checks |
| Proposed remedy justified | Reproduction and bounded tested patch/specification, or evidence that no local fix is warranted |
| Findings complete | Valid inference boundary, unresolved evidence, tool/skill assessment and acceptance audit |

If evidence cannot distinguish two causes, name both and the precise missing
observation after exhausting available checks. Missing external artifacts leave
affected causal criteria incomplete; do not call a guessed cause confirmed.
Do not keep searching for a backend winner after the coverage question is answered.
