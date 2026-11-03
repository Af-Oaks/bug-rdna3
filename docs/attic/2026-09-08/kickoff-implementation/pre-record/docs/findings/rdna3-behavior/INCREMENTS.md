# Behavioral-model increment log

## BK-000 — kickoff and reporting integration

**2026-09-08 · DONE (recorded, documentation only).** User requested a kickoff to compare AMD expectations with observations and incrementally relate findings to compiler adaptations. No scientific execution increment is open; BK-001 is queued.

**Output:** [kickoff plan](../../plans/RDNA3_BEHAVIOR_KICKOFF.md), [model revision 0](MODEL.md), and the Expected/Observed/compiler contract in [REPORTING](../../../.rules/REPORTING.md). Model cards BH-001–003 separate documentary/source evidence from NOT RUN hardware tests. The current A2-02 canary prerequisite remains required; no new GPU campaign or compiler patch was executed.

**Sources checked:** AMD R01 §7.6; pinned clean Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, ACO pass order and pair-bank compatibility; official RADV documentation for context. Existing R01/R04 entries carry the verification scope. `tcc bench canary --help` confirms command presence only.

| Validity gate | Verdict for this documentation increment |
|---|---|
| 1 Identity/input | PASS for consulted source identity; runtime/build identity NOT RUN |
| 2 Effect/null | NOT RUN; no new intervention or A/A measurement |
| 3 Coverage/joins | N/A; no sampled-population or joined-data claim |
| 4 Correct execution/timing | NOT RUN; existing instrument qualification still required |
| 5 Interpretation/replication | Source-versus-measurement boundary recorded; runtime replication NOT RUN |

**Permitted conclusion:** a bounded plan and source-backed initial model are available. No AMD discrepancy, measured optimization, Valve authorship or reconstructed physical wiring has been established.

**Preservation:** pre-edit documents are preserved in the dated `docs/attic/2026-09-08/behavior-kickoff/` manifest. This is history navigation, not scientific evidence. Verification results are recorded in [checks.json](checks.json).

**Next:** BK-001 freezes BH-001's explicit conditions, expected outputs and possible counterexample. BK-002 then resumes the existing canary qualification; new mechanism routes remain gated.

## BK-001 — claim freeze

2026-09-08 · DONE (recorded). [Frozen claim and independent integer oracle](BK-001-CLAIM.md) written before implementation or GPU execution. Two bounded addition recurrences; exact representability, all-output checks and deliberate failure controls declared. No timing/parallelism claim is inferred from kernel ratios. Next: BK-002.

## BK-002 — instrument qualification

2026-09-08 · OPEN. Implement checked Vulkan execution, bounded waits, exact per-dispatch output validation, explicit failure controls and runtime compiler-identity capture in the existing canary owner. Clock control remains a required timing gate.
