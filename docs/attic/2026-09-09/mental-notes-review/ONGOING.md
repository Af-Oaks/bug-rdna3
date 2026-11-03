# ONGOING — one-screen research state

Updated 2026-09-09. Start at [currentResearch](docs/currentResearch.md).

**Active topic:** compare documented wave32/VOPD behavior with observations and RADV/ACO choices.
**Open increment:** none. BK-000 planning, BK-001 claim freeze, BK-002 instrument qualification and BK-003 matched compiled case are recorded in the [increment log](docs/findings/rdna3-behavior/INCREMENTS.md). BK-004 timing is the next route and is blocked on gate 4 (clock control permission).

| Completed investigation | Reviewed status |
|---|---|
| P1 static | 410 emitted executable identities; 3,513 VOPD in 328. Corrected raw totals accepted |
| P1 timing | Historical arithmetic reproduces; A/A invalid, clocks uncontrolled, provenance incomplete. Runtime conclusion withdrawn |
| P2 hints | Source mechanism and descriptive encodings useful; five live programs separated from 60 mixed archive records |
| P3 LLVM | 110/410 emitted coverage; capability/filter confound supported, residual per-pipeline attribution qualified |
| BK-002 canary qualification | Exact outputs on 2 cases × 2 profiles, 3 negative controls detected per profile, actual wave 32, VOPD 1 → 0; clock pin refused, timing NOT RUN |
| BK-003 compiled case | Legal pair `v_dual_add_f32 v5,v5,v7 :: v4,v4,v6` formed in B, two VOP2 in C, no other final-code difference |

[Review and tool decisions](docs/findings/review-2026-09-08/FINDINGS.md) · [RDNA3 architecture audit](docs/rdna3-architeture/README.md) · [Behavioral model, revision 1](docs/findings/rdna3-behavior/MODEL.md) · [Shared rules](.rules/README.md) · [Metrics](.rules/METRICS.md).

**Instrument status (2026-09-08):** `tcc bench canary` (`build`, `compile`, `validate`, `qualify`, `time`) and `core/gpuclock.py` are integrated, CPU-tested (55 tests) and GPU-exercised for build, compile and validate modes in session `20260908-181115_canary_bk002-qualification` (closed). The C++ runner checks every `VkResult`, selects the device by vendor/device id, bounds each fence wait, poisons output before every dispatch, validates every readback bit-exactly against an integer closed form, and records executable statistics and IR. Timing mode is code-gated on a matching qualification summary, an independent ≥20-block A/A calibration, and a held/pinned/verified/restored clock; none of that has run because `power_dpm_force_performance_level` is not writable for this user. [BK-002-AUDIT.json](docs/findings/rdna3-behavior/BK-002-AUDIT.json) rechecks the retained bytes offline.

**Corpus inputs (2026-09-08, user request):** four extensively played titles are collected, sha256/`--deep` verified and merged — `onimusha` (vkd3d, 27,874 graphics + 847 compute), `007firstlight` (vkd3d, 37,188 + 1,168), `armoredcore6` (vkd3d, 3,197 + 68 + 1 raytracing, **from a couple of minutes of play; re-collect after more**) and `sottr` (native Vulkan/glslang, 72,344 + 1,060, **precache/whitelist only, 0 run_recorded** — unusable as local-compile evidence). Archive: 22 titles, 30.73 GB. Input availability only; corpus-wide replay stays gated, nothing was replayed or timed against them. See [ARM1 corpus](docs/ARM1_CORPUS.md).

**Built versus validated:** Python slot identity, hash parsing/reloads, instruction counting, driver-environment recording and clock control are code with CPU tests. Output validation and the B/C compiler-effect control are GPU-validated on the BK-001 specimen. Timing resolution, overhead, A/A equivalence and any B/C ratio are **not validated**. Historical campaign completion does not authorize another parallel campaign; all other routes remain in the backlog.

**Next action:** the user decides whether to apply the one-time grant printed by `tcc gpu clock setup --print`. If applied: `tcc gpu clock check --session <new id>`, then a BK-004 pilot with `--mode time --arms stock-wave32,stock-wave32 --qualification data/sessions/canary/20260908-181115_canary_bk002-qualification/bench/canary/bk002-final_summary.json` to check resolution before freezing the confirmatory budget. If not applied: record BK-004 as blocked and continue only source/static work.

**Coursework review (2026-09-09):** ATV2 v5 restores the user's original primary motivation: investigate the contrast between AMD's RDNA3 launch expectations and independent Hardware Unboxed/GamersNexus reviews. Open-compiler analysis is the investigative route; VOPD is one first case. Accuracy and concise summaries retained. [Review and checks](docs/findings/atv2-review-2026-09-09/REVIEW.md). Next coursework action: user reviews v5 before submission; research timing status is unchanged.
