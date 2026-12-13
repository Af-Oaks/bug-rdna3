# Shared project rules

Applies only to this repository, for humans and every agent/model. This directory
is the single maintained owner of project procedure and validity requirements.
Current user instructions and execution permissions take precedence.

## Read only what the task needs

| Task | Read |
|---|---|
| Any work | PROJECT.md, then root ONGOING.md |
| Research or findings review | WORKFLOW.md, METHODOLOGY.md, relevant METRICS.md section |
| Delegated work | COLLABORATION.md and the assigned plan in docs/plans/ |
| Producing findings, updating the behavioral model, or iterating TCC/proposal revisions | REPORTING.md, skills/preproject-build/SKILL.md, and skills/tcc-writing-ptbr/SKILL.md |
| Terminal commands | TERMINAL.md |
| GPU timing, clock profiles, in-kernel clock counting, quiet runs | GPU_CLOCKS.md and METHODOLOGY.md timing sections |
| Post-processing massive logs, SPIR-V, or ISA dumps with the local Qwen4 swarm | skills/local-ai-swarm/SKILL.md |

Research questions, scientific arguments, bibliography, vocabulary, plans and
findings belong in `docs/`. Rules contain no changing result tables, work queues,
campaign launch prompts, or increment history. Root `ONGOING.md` names the next
action; `docs/currentResearch.md` names the question and links its state/record.

Skills in `skills/` apply the rules without duplicating them. Repository-local
`.agents/skills/` and `.claude/skills/` expose the same files through symlinks.
`AGENTS.md`, `CLAUDE.md`, and `REPOCONTEXT.md` are entry points, not extra policies.

## Budget and checks

Keep **all files under `.rules/` together at or below 1,500 lines**, including
skills and blank lines. This is a ceiling, not a target. Replace repetition with
a link; add a rule only when it changes a decision or prevents a demonstrated
failure. Keep source explanations and defect history with findings/code context.

Run `rtk proxy ./build/venv/bin/python scripts/lint_repo.py` before finishing.
It checks the budget, shared entry points, stale rule locations and existing
repository invariants; passing lint does not certify scientific validity.
