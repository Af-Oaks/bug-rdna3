# One research increment

Procedure belongs here; validity belongs in METHODOLOGY. An increment has one
question and one written record. Its result may be positive, null, negative or a
failed prerequisite. Closing its record does not make a failed gate pass.

## State and selection

Read `docs/currentResearch.md` and its linked STATE/INCREMENTS before choosing work.
Keep one increment OPEN. While it is open, add new ideas to corpusToResearch and
continue the selected task; do not pursue new routes. A current user request can
change scope: record the change and preserve unfinished work instead of treating
an old board as authority over the user.

If no increment is open, choose one NOW route or an eligible NEXT route, preferring
a small existing experiment that unblocks later work. State its prerequisite and
stopping criterion. Parallel exceptions require explicit assigned scopes and the
ownership/device rules in COLLABORATION; an old campaign is not perpetual permission.

## Execute the loop

1. **Pick:** name the question, owner, route and observable output.
2. **Freeze:** record definition/revision, input hash, profiles, primary metric,
   denominator, useful work, sample budget and decision/stopping rules before results.
   Every run is a result: the manifest records the hash of the definition and
   of each arm's profile, so a design edited later is visible, not hidden. A
   result is *used* only after cross-checks recorded as positive/negative
   feedback (`tcc experiment review`); a failed bite/null/join/sweep gate keeps
   it rejected whatever the feedback. Never alter an old manifest.
3. **Run:** use supported CLI commands and recording owners. No bypass of a failing
   effect/null/coverage/correctness check. Offline audit of existing logs needs no
   GPU run; retain its script, input hashes, exact command and output provenance.
4. **Gate:** use the five named validity gates, separately for static and runtime
   claims. The runner's six execution steps are not six scientific gates.
5. **Record:** append the result, denominators, failures, validity limits and one
   next move to `docs/findings/<study>/INCREMENTS.md`; update STATE and ONGOING.
   Add the Expected/Observed/compiler comparison and model update required by
   REPORTING; a failed gate can leave the model unchanged with a reason.
   Close the session when used, and run repository lint.

After recording choose one move: advance the same route, close it within tested
conditions, make one now-satisfied prerequisite available, or park with a reason.
A precise null does not permanently close every related intervention. An authorized
multi-increment task continues until its acceptance criteria are actually handled.

## Documentation-only reviews

Record one review increment with scope and checks. Do not manufacture a GPU freeze,
claim new experiments, or reopen unrelated backlog routes. Correct active summaries;
closed historical entries remain intact with an appended review link. Audit output
belongs in findings, not in these rules.

## Compact record

Use an ID, question, frozen inputs/code, exact commands and artifacts, five named
gate verdicts, result with denominator, permitted conclusion, limits and next move.
State `DONE (recorded)`, `OPEN` or `PARKED` independently from scientific validity
`PASS`, `FAIL`, `NOT RUN` or `N/A`. A written external blocker is not a completed
execution requirement; identify the affected acceptance criterion.
