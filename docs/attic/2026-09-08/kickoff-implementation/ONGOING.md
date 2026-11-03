# ONGOING — one-screen research state

Updated 2026-09-08. Start at [currentResearch](docs/currentResearch.md).

**Active topic:** compare documented wave32/VOPD behavior with observations and RADV/ACO choices.
**Open increment:** none. Behavior kickoff BK-000 is recorded; BK-001 claim/oracle freeze is queued, followed by BK-002, the existing canary qualification. The three-agent review remains completed within its stated limits.

| Completed investigation | Reviewed status |
|---|---|
| P1 static | 410 emitted executable identities; 3,513 VOPD in 328. Corrected raw totals accepted |
| P1 timing | Historical arithmetic reproduces; A/A invalid, clocks uncontrolled, provenance incomplete. Runtime conclusion withdrawn |
| P2 hints | Source mechanism and descriptive encodings useful; five live programs separated from 60 mixed archive records |
| P3 LLVM | 110/410 emitted coverage; capability/filter confound supported, residual per-pipeline attribution qualified |

[Review and tool decisions](docs/findings/review-2026-09-08/FINDINGS.md) ·
[Shared rules](.rules/README.md) · [Metrics](.rules/METRICS.md).

**Second review (Claude, 2026-09-08):** every reported number re-derived from raw artifacts and source; claim register with accepted/provisional/rejected status in the [review findings](docs/findings/review-2026-09-08/FINDINGS.md), final checks in its `validation.json`. Handoff defects fixed: lint routing, missing validation record, unrecorded proposal relocation, one metric-file duplication. New residual: 211 graphics pipelines play back but 203 carry stats rows.

Python slot identity, hash parsing/reloads, instruction counting and driver-environment recording are repaired and CPU-tested. The C++ canary remains a prototype; tests did not qualify GPU execution. No GPU runs were added during this review.

**Corpus inputs (2026-09-08, user request):** four extensively played titles are collected,
sha256/`--deep` verified and merged — `onimusha` (vkd3d, 27,874 graphics + 847 compute),
`007firstlight` (vkd3d, 37,188 + 1,168), `armoredcore6` (vkd3d, 3,197 + 68 + 1 raytracing, **from a couple of minutes of play;
re-collect after more**)
and `sottr` (native Vulkan/glslang, 72,344 + 1,060, **precache/whitelist only, 0
run_recorded** — unusable as local-compile evidence). Archive: 22 titles, 30.73 GB. Input
availability only — the ARM2 qualification gate still blocks corpus-wide replay, and
nothing was replayed or timed against any of them. See [ARM1 corpus](docs/ARM1_CORPUS.md).

[Kickoff plan](docs/plans/RDNA3_BEHAVIOR_KICKOFF.md) · [Incremental behavioral model](docs/findings/rdna3-behavior/MODEL.md). Relevant findings now compare Expected, Observed and compiler behavior under the shared reporting rule. Three seed cards are source-backed; no new hardware behavior or Valve attribution is claimed.

Lease, clock pin/verify/restore and their provenance are now code (`core/gpuclock.py`, `tcc bench canary`, `tcc gpu clock status|check|setup`), CPU-tested against a fake sysfs tree; not yet exercised on the device. After BK-001, qualification requires the applicable approval for device write permission (`tcc gpu clock setup --print`), the controller check, and the C++ runner's Vulkan errors/readback and oracle controls before a real A/A. Follow `currentResearch`; all other routes remain in the backlog. Historical campaign completion does not authorize another parallel campaign.

**Next action:** complete BH-001's explicit preconditions and independent expected-output oracle in BK-001. The kickoff is planning only; other routes remain gated.
