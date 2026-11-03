> Closed campaign plan, retained for traceability. Its assignments are not active authorization. Use [currentResearch](../../currentResearch.md) and [the completed review](../../findings/review-2026-09-08/FINDINGS.md).

# P1 — current research, independent agent plan

You own the complete current study, not just I-001. Use the detailed
[C1–C4 assignments](../CURRENT_STUDY.md) as technical material, with this campaign's
ownership, local increment logs and persistence rules taking precedence over the
old global dispatch sequencing.

## Objective and scope

Determine the effects of A=`stock`, B=`stock-wave32`, C=`stock-wave32-novopd`
on one frozen Sol Cesto input, then qualify a compute case and estimate validated
timing if the scientific prerequisites can be met. Report t(B)/t(C) as the primary
timing ratio and t(B)/t(A) separately. Counts and modeled costs remain static.

Relevant routes: A1-01–A1-05, A1-08/A1-09, A2-01–A2-04. P2/P3 supply no required
inputs to this plan. Do not wait for their reports or absorb their investigations.
The target is the documented RX 7800 XT/gfx1101, verified at execution time.

## Increment sequence

1. **P1-001 / existing I-001 — static evidence.** Recheck the current E2.2
   definition/commit state; the previous guide's uncommitted observation was
   made before `20e4664`. Freeze input and controls, use the recorded runner,
   audit all requested arms and unique full executable identities, then produce
   coverage, wave transitions and separate B/C and B/A effects. End with a
   written result even if a gate fails, then investigate that failure as needed.
2. **P1-002 — case eligibility.** Screen declared compute candidates before
   timing. Require known bindings, valid inputs, observable output/oracle,
   actual subgroup size and applicable VOPD. Retain rejection reasons. If the
   production candidates are unsuitable, specify one minimal authored FP32 case.
3. **P1-003 — necessary instrument work.** Close only the gaps needed for that
   case and valid timing: oracle, exact selection, preserved raw artifacts,
   guarded child provenance, paired-block identities and reliable clock
   restoration. Reuse existing owners and installed APIs. Build the minimum
   end-to-end instrument; verify meaningful failure paths and output correctness.
4. **P1-004 — timing and interpretation.** Freeze the pilot-derived design,
   practical margin, sample/block budget, two useful-work budgets and analysis.
   Use balanced pairs, A/A calibration, untrimmed data, whole-block intervals
   and oracle checks for all profiles. Report a bounded improvement, regression,
   equivalence or inconclusive result; replicate before broader claims.
5. **Final synthesis.** Reconcile source/static/runtime evidence, account for
   every eligible/failed case and unresolved criterion, assess every tool and
   verify the final report. Continue a justified required replication increment
   rather than treating the synthesis outline as completion.

No positive result is required. Missing runtime prerequisites do not license
static-to-runtime inference. A correct, demonstrated lack of an eligible case
can delimit a result; an implementable oracle gap is work to address, not an
automatic excuse to stop the whole plan.

## Existing code and checks

Read `src/experiment/`, `src/analysis/{stats,compare,isa}.py`,
`src/benchmark/shaderbench.py`, `shaderlab/harness/`,
`src/core/{config,provenance,session,gpuguard}.py`, extractor owners and contexts.
Reuse the source-reviewed limitations in the earlier guide, rechecking them
against the current revision: missing-arm/duplicate collapse, undefined ratios,
ISA profile restrictions, timing artifact overwrite and missing guarded
environment provenance. Do not treat lint success as instrument validation.

```bash
rtk proxy ./build/venv/bin/python -m pytest -q
rtk proxy ./build/venv/bin/tcc experiment show E2.2
rtk proxy ./build/venv/bin/tcc bench shaders --help
rtk proxy ./build/venv/bin/python scripts/lint_repo.py
```

GPU operations use the campaign lease. The actual static run after freeze is
`./build/venv/bin/tcc experiment run E2.2 --session-game solcesto`, wrapped in
that lease. Do not run a stale help example or invent a missing timing command.
Record actual commands for implemented extensions and their successful/failing
checks. Run context-sync when changing shared code.

## Outputs and acceptance

Write `docs/findings/current-research/STATE.md`, `INCREMENTS.md` and `FINDINGS.md`.
Keep actual session/run data in the existing data owners and link hashed artifacts.
P1 alone synchronizes global currentResearch/ONGOING/WORKFLOW state; preserve
the campaign notice and do not remove other agents' independent assignments.

| Criterion | Completion evidence |
|---|---|
| Input and intervention identity | Frozen hashes, profiles/binaries, actual environment/device and bite/null records |
| Static characterization | Complete coverage and unique joins; explicit subgroup/VOPD/resource/model tables |
| Compute validity | Independent input/output contract, per-profile checks, or rigorously demonstrated ineligibility |
| Timing, when applicable | Declared blocks/budgets, raw ratios and intervals, oracle/calibration/drift checks, clock restoration |
| Findings and tools | Evidence-backed conclusion, all failed/unrun cases, full tool inventory and integration/skill assessment |

A blocker leaves affected execution criteria incomplete, with precise evidence
and required external action. It never becomes a fabricated completed experiment.
Confidence belongs to each finding; report remaining validation explicitly.
