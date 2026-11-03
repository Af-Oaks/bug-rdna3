> Closed campaign plan, retained for traceability. Its assignments are not active authorization. Use [currentResearch](../../currentResearch.md) and [the completed review](../../findings/review-2026-09-08/FINDINGS.md).

# P2 — A1-11: S_DELAY_ALU characterization

This is the descriptive A1-11 route in corpusToResearch, not the gated A2-09
causal timing study. Own the entire investigation and its final findings report.

## Question, hypothesis and boundaries

How does the pinned ACO pipeline decide, encode and combine S_DELAY_ALU hints,
and what hint density/dependency classes occur in a declared sample of final ISA?
Working hypothesis: distinct emitted dependency patterns can be described and
traced to source rules. No expected percentage, fixed per-hint cost or performance
benefit is assumed. Unknown encodings or absent hints must remain visible.

Starting evidence is independent: local RDNA3 manual, pinned Mesa source and
existing recorded disassembly if available. If the available ISA lacks provenance,
perform your own small recorded stock-profile extraction under the campaign
lease; do not wait for P1's new A/B/C results. Existing source fixtures can validate
a decoder, but are not a measured production-corpus sample.

## Context and source owners

Read ARM1, ARM2, METRICS and the claim-audit skill. Inspect
`src/analysis/isa.py`, `src/shader_extractor/foz.py`, the CLI ISA commands and
the pinned `lib/mesa/src/amd/compiler/aco_insert_delay_alu.cpp`,
`aco_interface.cpp`, related hint combination/encoding code and their tests.
Locate actual symbols with rg; do not assume an old line number or filename.
Read the local manual passages identified in METRICS, including reserved values
and clause restrictions. Record revision, section and the exact scope checked.

## Increment sequence

1. **P2-001 — source audit.** Trace pass input/output, producer dependencies,
   distance handling, hint encoding and later combination. Resolve manual/source
   discrepancies explicitly. Produce a source map and supported/unsupported
   claim table; do not stop after locating the pass.
2. **P2-002 — decoder and evidence qualification.** Inventory recorded ISA and
   provenance. Freeze selection before counting: use all eligible executables
   in a small frozen snapshot up to a declared cap; if larger, choose a fixed
   deterministic stratification by full executable name and actual wave size.
   Record the cap, rule and excluded/missing cases before extraction. Build only
   a missing small decoder/report utility and validate it independently.
3. **P2-003 — descriptive analysis.** Count final-assembly hints and classify
   fields with explicit instruction denominators, actual subgroup size and stage.
   Keep required waits and NOPs separate. Check representative emitted examples
   against source and manual, including zero-hint, combined and unknown cases.
   Trace surprising patterns; do not stop at the first count table.
4. **P2-004 — synthesis and tool assessment.** Explain what the patterns support,
   what remains unknown, and the precise prerequisite for any future selective
   timing experiment. Reproduce the analysis from frozen inputs, audit the final
   claims, and document tools built or still needed. Finish the acceptance table.

If recorded production ISA cannot be obtained, exhaust the available session
artifacts and existing extraction path first. Separate completed source/decoder
findings from the externally blocked production-sample criterion. Do not invent
a corpus count or label an arbitrary compiler test as a game shader.

## Tool work and verification

Prefer the existing final-assembly parser and standard library for a small
decoder. A tool must retain basic-block/sample boundaries, raw instruction text,
field values, unknowns and per-file identity. Test actual manual-grounded examples,
reserved/unknown handling, zero denominators and exclusion of waits/NOPs from
the hint count. Cross-check at least one selected case by hand independently of
the implementation. A parser reproducing its own formula is not validation.

Own tools/fixtures under `docs/findings/delay-hints/`; shared-code integration is
a reviewed patch/specification, not a concurrent edit to P1's ISA owner. Explain
how a later integrated command would use `src/analysis/` and recorded provenance.
Do not create a general ISA emulator, timing harness or hint-disable patch.

```bash
rtk git -C lib/mesa rev-parse HEAD
rtk proxy ./build/venv/bin/tcc isa extract --help
rtk proxy ./build/venv/bin/tcc isa metrics --help
rtk proxy ./build/venv/bin/python -m pytest -q
rtk proxy ./build/venv/bin/python scripts/lint_repo.py
```

For fresh ISA, create your own session with the existing CLI, freeze explicit
pipeline hashes and use `tcc isa extract --session SESSION --driver stock --hash HASH`
under the campaign lease. Resolve the actual session/input-selection semantics
before execution. These uppercase values are substitution fields, not known IDs.
Record actual commands, exit codes, hashes and tool-specific checks in INCREMENTS.

## Required findings and terminal conditions

Write `docs/findings/delay-hints/STATE.md`, `INCREMENTS.md` and `FINDINGS.md`, plus
source/claim and sample tables. Each increment uses the five gates, with timing
marked N/A because this route is descriptive. Do not edit global state documents.

| Criterion | Evidence required |
|---|---|
| Source rules audited | Pinned pass/encoding references and manual sections; contradictions and scope stated |
| Decoder trusted or unnecessary | Independent fixtures/checks and explicit unknown/reserved handling |
| Sample defined and accounted for | Frozen identities/provenance, selection rule, requested/available/excluded counts |
| Descriptive result reproducible | Raw hints/classes/denominators, disassembly checks, exact analysis commands |
| Interpretation and tools complete | No count-to-time inference; future-test prerequisites; every tool status and reuse/integration/skill recommendation |

No hints in the declared sample is a valid result after parser/selection checks.
Unknown fields require a qualified result, not silent deletion. Complete only
after investigating contradictory evidence and writing the report; an external
extraction blocker leaves that criterion explicitly incomplete.
