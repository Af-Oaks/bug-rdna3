# Project conventions

## Scope and startup

Study compiler scheduling on RX 7800 XT / Navi 32 / gfx1101. Generational reviews
motivate the thesis; no local RDNA2 comparison is established. Preserve the broader
registered thesis motivation when narrowing one experiment.

At session start read README, ONGOING and the relevant package CONTEXT; inspect
Git status, pyproject/lockfiles and runtime before claiming a tool is available.
Use the project virtual environment. Report mismatches and preserve unrelated
working-tree changes. Reset only the current task checklist, not another agent's work.

Clarify material ambiguity early; state goal, requirements and observable acceptance
before editing. Inspect existing code, dependencies and prior art first. Prefer a
bounded existing owner; explain each necessary dependency. No speculative framework.

## Changes and authorization

Complete the user-authorized task, including necessary reversible fixes and checks.
State affected areas and material tradeoffs before editing. Architectural changes,
destructive operations and external publishing require the applicable authorization;
never treat a stored plan or skill as permission to commit, deploy or change privileges.
No compatibility layers, shims, silent malformed-data fallbacks or unfinished stubs.
Remove obsolete paths within the authorized scope. Mention unrelated dead code.
Archive original documents under `docs/attic/YYYY-MM-DD/` before replacement/move,
with original path, archived path, SHA-256, bytes and reason. Never delete a document
or rewrite a closed experimental record; append a correction with evidence instead.

## Code ownership

- `src/core/config.py`: profile environments; `core/provenance.py`: recorded subprocesses.
- `shader_extractor/foz.py`: input selection/tool execution; `corpus.py`: merged provenance.
- `analysis/stats.py`: raw parsing and identifier-preserving table reads.
- `benchmark/`: runtime orchestration; `core/gpuguard.py`: untrusted GPU process isolation.
- `experiment/`: definitions, execution steps and result store; CLI handlers delegate.
- `core/gpuclock.py`: device lease, clock pin/verify/restore and their record;
  `scripts/preprojeto.py`: proposal revision build and validation.

Each new microbenchmark lives entirely under `src/microbench/<context>/`: its
shader, host runner, inputs/oracle, analysis, build recipe, tests and context.
Per the user's isolation requirement, duplicate benchmark-specific code deliberately;
do not import, include, symlink or use a shared benchmark helper from another case.
A copied baseline has its own source identity and must qualify independently.
Repository execution services (`core` recording/profile/device lease/clock control)
remain operational owners, not shared benchmark logic; record their hashes too.
Changes to duplicated implementations are reviewed and qualified per case.

Use the package owning the concept; no umbrella package or duplicate decision owner
outside the intentional microbenchmark isolation above.
User-facing failures subclass `TccError`; programming errors retain tracebacks.
Unknown external CSV fields are retained in `extra`; the two live FOZ layouts are
supported inputs, not obsolete compatibility. Identifiers remain text end to end.
Log actual state changes and failures. Comments explain non-obvious reasons.

## Verification and context

Run the full CPU suite as a baseline before code edits, then relevant diagnostics
after each batch. Add regression tests for real faults, especially plausible wrong
numbers. Separate fixture tests, recorded-data checks and actual GPU validation.
Run final repository lint; do not weaken a rule just to obtain green output.

A source-package change updates its CONTEXT.md and the root source map as needed.
Explain purpose, decisions and current limitations for a human; avoid a signature
catalog. End each context with “Known problems, costs, and things I would flag”.
Update ONGOING before finishing, below 150 lines: current state, supported evidence,
built versus validated status and one next action. Keep history in findings logs.

## Operational boundaries

GPU/corpus operations use `./build/venv/bin/tcc` and existing recording/isolation
owners. Never replace a shared build or corpus underneath a run. Timing has the
additional requirements in METHODOLOGY and the bench-deterministic skill.
Steam libraries come from `steam.library_folders()`; launches use the armed wrapper.
Use `run_created` to distinguish local creation from downloaded cache arrivals.
Keep Proton automation state in the existing home-directory owner, not `/tmp`.
Do not reintroduce multi-GB shader-dump parsing, cloud databases, or prune-based keep-N
selection without an explicit new requirement. GFXReconstruct and RGP layers are allowed
only through the capture owner (user requirement 2026-10-25; replay-capture skill), never
in an online anti-cheat mode.

## Communication

English responses; use the proposal's required language for its artifact. Lead with
an actionable finding, give brief progress updates, and name failures and their fixes.
Use concise paragraphs or bounded numbered steps. No praise/preambles, unsupported
estimates or “all done” while required work remains. Review a draft before calling it
final; state confidence and remaining validation. Ask only when the answer matters.
