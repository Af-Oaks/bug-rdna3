# ONGOING — current research state

Updated **2026-09-07**. Branch `main`, reviewed head `d6a1de3`; changes remain
uncommitted. Start with [currentResearch](docs/currentResearch.md).

## Current decision

One topic: **when does enabling wave32 VOPD improve GPU time, and when do other
wave-size effects outweigh that benefit?**

ARM1 uses one frozen production corpus and three profiles:
A=`stock`, B=`stock-wave32`, C=`stock-wave32-novopd`.
B/C isolates the VOPD-pass intervention at fixed actual wave size; A/B estimates
the total wave-preference intervention. Static output does not measure time.
ARM2 validates a compute workload's inputs/outputs and then times these contrasts.
A compiler patch is a later, evidence-gated choice.

## Latest prompt — agent delegation plans

Prepared [three plans and the shared contract](docs/AGENT_RESEARCH_PLANS.md):
current study C1–C4, ARM1 expansion P1–P3, ARM2 mechanisms M1–M4. Each assignment
requires a Markdown findings report and tool inventory for later integration or
skill review. The two deferred routes use a provisional interpretation of the
request; confirm their scope before activating them if different routes were meant.

I-001 remains the only OPEN increment; no new replay/timing, compiler build,
source change, commit or skill creation. C1 closes its static record; timing is
successive work. Source review found join/missing-arm checks, profile ISA CLI,
timing artifact identity and guarded-execution provenance gaps; concrete owners
and required validation are in the plans. These are not reproduced GPU failures.

Baseline: 11 pytest tests passed; repository lint clean. Planning documents have
checked local links. Existing whitespace errors in `mental_notes.txt` are outside
this edit. GPU readiness and current corpus completeness were not revalidated.

## Completed in this consolidation

- Preserved all 38 original docs files, including proposal v5, under
  [2026-09-07](docs/attic/2026-09-07/), with SHA-256/size/path manifest.
  Six operational snapshots preserve the previous root/config state.
- Replaced the active research layer with nine documents: two arms, premise,
  methodology, metrics, glossary, bibliography, corpusToResearch and currentResearch.
- Added a tenth on 2026-09-07 during the cross-check: [WORKFLOW](docs/WORKFLOW.md),
  which owns procedure (one open increment, six phases, the increment log).
- Checked central claims against AMD manuals, pinned Mesa/LLVM source, paper
  sections/abstracts, bibliographic records and recorded CSVs. The
  [audit](docs/attic/2026-09-07/RESEARCH_AUDIT.md) states each verification limit.
- Narrowed the existing E2.2 definition to three profiles, removing an arbitrary
  80% VOPD-prevalence prediction and separating static from runtime conclusions.
- Updated root navigation and the research queue. No GPU experiment, compiler
  rebuild or application-code change was made during this consolidation.

## Evidence that is usable now

The recorded exploratory E2.6 run `data/results/E2.6/20260902-215918/` has
410 ACO executables and 110 LLVM executables, with **26.83% joined coverage**.
Exactly 150 vertex and 150 fragment executables are missing under LLVM.
The A/A null records 410 unchanged rows and the code-size positive control differs
on all 110 joined rows. All emitted rows in both CSVs are wave64. Four compute
executables exist in this snapshot, but they are not yet validated timing cases.

This establishes a coverage problem, not a whole-game backend winner. Historical
300-stage Sol Cesto totals used different input and are not confirmatory evidence.
The current inventory showed five corpus metadata directories; old completeness
claims for 18 games were not revalidated.

## Corrections future work must retain

- RDNA3 retains hardware dependency handling. `S_DELAY_ALU` is an optional timing
  hint; its count is not stalled cycles or a fixed instruction cost.
- RADV selects subgroup size before backend compilation. Wave32 flags are
  preferences subject to application, stage and workgroup constraints.
- `max_waves` is wave32-equivalent capacity in the pinned RADV; divide by
  `subgroup_size/32` for physical waves. ACO inverse throughput is already
  wave64-normalized and remains a model, not game time.
- ACO VOPD runs after RA; LLVM 18.1.3 also uses post-RA pairing. `nosched`
  disables VOPD as well as the other schedulers and cannot isolate its window.
- The adjacent-pair analyzer has legality/coverage limitations and is not a
  proven lower bound. Bank-only opportunity and runtime benefit need validation.

## Built versus still needed

| Component | Current interpretation |
|---|---|
| Experiment registry, runner, profile/null/coverage checks | Exists; E2.6 demonstrates a run and its failed coverage gate |
| Static replay and ISA/statistics tools | Exists; metric meanings and cross-backend missing values need the documented care |
| Compute timing harness | Exists; synthesized resources, batch timing and default trimming require explicit validation |
| Authored compute experiment with output oracle | Not implemented as a complete path; build only if existing compute candidates fail prerequisites |
| Graphics timing harness, allocator patch, isolated delay-hint intervention | Deferred; not prerequisites for the static pilot |

Passing repository tests is not a certification of all scientific instruments.
Validation results for this edit are in
[validation.json](docs/attic/2026-09-07/validation.json).

## How to work

One open increment at a time, six phases, recorded in
[WORKFLOW](docs/WORKFLOW.md). Pick from [corpusToResearch](docs/corpusToResearch.md)
only at phase 1; while an increment is open that backlog is closed for selection.
The current increment is **I-001** on that file's board.

## Next action

```bash
rtk proxy ./build/venv/bin/tcc experiment show E2.2
```

Delegate [C1](docs/plans/CURRENT_STUDY.md) with the shared contract. The command
currently shows an uncommitted definition and no registered E2.2 runs.
Review/freeze the definition before a confirmatory run. The next measurement is
`./build/venv/bin/tcc experiment run E2.2 --session-game solcesto`; uncommitted
runs remain exploratory. Do not bypass failed checks. Then select one checkable
compute case before interpreting M3 timing. The protocol and decision criteria
are in [METHODOLOGY](docs/METHODOLOGY.md) and [ARM2](docs/ARM2_COMPILER.md).

## Navigation and deferred work

[ARM1](docs/ARM1_CORPUS.md) · [ARM2](docs/ARM2_COMPILER.md) ·
[PREMISE](docs/PREMISE.md) · [METHODOLOGY](docs/METHODOLOGY.md) ·
[METRICS](docs/METRICS.md) · [WORKFLOW](docs/WORKFLOW.md) ·
[GLOSSARY](docs/GLOSSARY.md) ·
[BIBLIOGRAPHY](docs/BIBLIOGRAPHY.md) · [corpusToResearch](docs/corpusToResearch.md).

The old implementation/human task lists remain in
[the TODO snapshot](docs/attic/2026-09-07/operational-snapshots/TODO.md).
Recheck installation, download and Steam configuration status only when needed.
Do not act on historical deletion suggestions or claim the old environment is current.
