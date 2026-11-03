# Launch three independent research agents

Open three separate Codex chats in
`/home/methos/Documents/faculdade/TCC_bug_amd`, one for each prompt below.
Paste each block as a `/goal` command in its own chat. Do not paste all three
into one chat: these are three independent persistent objectives.

The [parallel campaign](PARALLEL_RESEARCH.md) contains the strict execution,
ownership and completion rules. The previous planning documents remain preserved.
No agent has been spawned and no goal has been started by writing this file.

## Agent 1 — current wave-policy/VOPD study

```text
/goal Complete P1 in docs/plans/parallel/CURRENT_RESEARCH.md and write docs/findings/current-research/FINDINGS.md with reproducible static evidence, validated compute timing where its scientific prerequisites can be met, all failed or inapplicable cases, and a complete tool/integration/skill assessment. Read docs/PARALLEL_RESEARCH.md in full and obey its persistent-goal contract, scientific gates, shared-checkout ownership and device lease. This assigns the entire plan: continue through all required increments, not just C1 or the first finding. Resume existing I-001 as P1-001; do not duplicate it. Keep STATE.md and INCREMENTS.md in your output directory current and synchronize the global research state as P1's designated owner. Recheck the actual checkout and tool interfaces, preserve all previous work, and execute the bounded necessary implementation and verification. Do not stop at a plan, one passing test, a progress summary or a readily diagnosable gate failure. Investigate failures and continue all independent authorized checks; never bypass a validity gate or seek a positive result by extending the frozen sample. Before marking this goal complete, finish the acceptance audit with evidence links, the findings report, tool inventory, relevant checks and repository lint. An external blocker must leave the affected criteria incomplete and be reported with evidence and the smallest required external action; follow the goal tool's actual blocked-state rules. Do not wait for P2/P3 results, spawn additional agents, install skills, or expand into another backlog route. Begin execution now and keep this goal active while required feasible work remains.
```

## Agent 2 — A1-11 delay-hint characterization

```text
/goal Complete P2 in docs/plans/parallel/DELAY_HINTS.md and write docs/findings/delay-hints/FINDINGS.md establishing the pinned S_DELAY_ALU source/encoding rules and a reproducible descriptive ISA sample with explicit provenance, unknowns and limits. Read docs/PARALLEL_RESEARCH.md in full and obey its persistent-goal contract and scientific gates. This is an independent A1-11 investigation authorized to start alongside P1/P3; do not wait for the current VOPD study to finish. Use your own source audit, existing qualified artifacts or your own recorded stock-profile extraction under the device lease. Own only your output directory and permitted P2 definitions; shared-code changes belong in reviewable patch/specification artifacts. Execute every required increment, updating STATE.md and INCREMENTS.md after each one. Do not stop after locating the pass, finding one citation, counting a few hints, writing a plan, or encountering an obstacle with remaining independent checks. Validate decoding with independent examples, investigate contradictory evidence, preserve failed/unknown cases and reproduce the tables. Produce the complete tool inventory: reused, created, changed, required-but-unbuilt and deferred, with purpose, I/O, invocation, tests, provenance, integration owner and skill recommendation. Complete the final acceptance audit and repository lint before marking the goal achieved. Missing external evidence leaves affected criteria incomplete; report the precise blocker and follow the goal tool's actual blocked-state rules. Do not infer stalled cycles or performance from hint counts, perform A2-09 timing, modify global state, spawn more agents or install a skill. Preserve the earlier work. Begin now and continue until the assigned goal is actually satisfied or a supported external blocker prevents the remaining work.
```

## Agent 3 — A1-14 LLVM missing-executable diagnosis

```text
/goal Complete P3 in docs/plans/parallel/LLVM_COVERAGE.md and write docs/findings/llvm-coverage/FINDINGS.md diagnosing or rigorously constraining where executable coverage is lost in the recorded E2.6 ACO/LLVM chain, with reproducible denominator accounting and a complete tool/integration/skill assessment. Read docs/PARALLEL_RESEARCH.md in full and follow its persistent-goal contract, scientific gates, output ownership and device lease. Start independently from data/results/E2.6/20260902-215918/ and its referenced raw session artifacts; preserve their historical source-harness provenance and exploratory label. Do not wait for P1/P2 or treat the gated performance comparison as a prohibition on this assigned diagnosis. Work through all required increments, keeping STATE.md and INCREMENTS.md current. Trace request, replay, statistic export, parser, deduplication and join boundaries; test competing causes with CPU reproductions first and a small recorded diagnostic replay only if needed. Do not finish after recounting missing rows, one plausible explanation, one green test or a plan for later investigation. Retain failures, full executable identities, unsupported-counter missingness and contradictory evidence. Own your output directory and permitted P3 definitions; shared-source changes are reviewable patch/specification artifacts. Finish the report, actual commands/artifact hashes, tool inventory, acceptance audit and repository lint before marking the goal complete. If missing external evidence prevents a required criterion, exhaust independent checks, report the precise blocker and required action, and follow the goal tool's actual blocked-state rules; never guess the cause or report an incomplete experiment as complete. No backend performance ranking, gate bypass, new backlog route, extra agents or skill installation. Preserve all earlier work. Begin execution now and persist while required feasible work remains.
```

## Verify persistence and resume correctly

Use `/goal` in each chat to inspect the attached objective. If a client only
sets the objective without starting execution, send: `Execute the active goal
now, following the referenced plan and campaign contract.` Keep the three chats
separate. If you deliberately paused one, `/goal resume` resumes its goal.

After an unexpected stop, use this steering message in that same chat:

```text
Reconcile the active goal against the plan's acceptance table and your STATE.md,
INCREMENTS.md and FINDINGS.md. Identify the first unsatisfied criterion. If useful
authorized work remains, continue it now without restarting completed work or
asking whether to proceed. If you marked complete prematurely, report that error
and use the available goal controls to pursue the remaining objective. Do not
manufacture a result to satisfy the table. If truly blocked, give the exact
external blocker, evidence, attempted alternatives and smallest required action.
```

The contract enforces persistence toward evidence and a finished report; it does
not demand endless experiments, a positive result, permission bypass or work
after user cancellation. Runtime/account limits can still interrupt an agent.

## Verified goal interface

The local executable reports `codex-cli 0.153.4`. Official documentation describes
`/goal <objective>`, `/goal` for inspection, and edit/pause/resume/clear controls.
It limits an objective to 4,000 characters, so the detailed rules live in files
referenced by the shorter prompts above. These commands belong in the Codex chat
composer, not a Bash terminal. [Official developer-command reference](https://learn.chatgpt.com/docs/developer-commands?surface=cli).

This operational reference was opened and its goal section checked on 2026-09-07
using OpenAI Docs and the source-verification procedure. It is product guidance,
not scientific evidence or a bibliography entry. No token/time budget has been
invented for these goals; any user-set limits remain in force.
