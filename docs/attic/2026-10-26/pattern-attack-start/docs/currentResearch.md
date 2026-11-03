# Current research — what the compiler decides, and what it costs

Updated 2026-10-06. Rearranged at the user's direction into **two tracks**. The pre-rearrangement text is preserved in `docs/attic/2026-10-06/track-a-rework/` (preservation manifest there).

**The question has not changed:** how does documented RDNA3 behavior on gfx1101 compare with what RADV/ACO actually does, and which differences come from compiler choices? What changed is the order of work. Timing needs fixed clocks and a quiet machine, which this workstation still lacks. Everything read from the compiler's output needs neither, so it goes first.

**Decision 2026-10-26 (user), replacing the 10-25 ordering:** two independent tracks, joined last. **Track A** attacks RDNA3/ACO weak spots synthetically: VOPD for and against the code, hazard NOPs and delays, cache interaction, occupancy under the instruction patterns of the worst title's corpus (Elden Ring, then Shadow of the Tomb Raider; Cyberpunk 2077 as control), and a change that reduces each weakness. It uses no replay data. **Track B** measures real frames by replay. The **join** tests Track A on Track B only after both mature. Plan: [REPLAY_MICROBENCH_GOAL](plans/REPLAY_MICROBENCH_GOAL.md); the 10-25 replay-first version is in `docs/attic/2026-10-26/`.

| | **Track A — compiler study (active)** | **Track B — runtime (parked)** |
|---|---|---|
| Question | What does ACO emit for real game pipelines, mechanism by mechanism, and what changes under controlled compiler interventions? | Does a compiler decision change GPU time? |
| Needs | The pinned driver and the corpus. Replay compiles pipelines; nothing is executed | The clock grant, a quiet machine, `tcc gpu env --check` READY |
| Owners | [ARM1](ARM1_CORPUS.md), the experiment runner, `MODEL.md` BH-004–006 | [ARM2](ARM2_COMPILER.md), BK-004/005, `src/microbench/fp32_vopd` |
| AA02 phases | Phase 1 (documentary), Phase 2 (static), part of Phase 4 | Phase 3 (controlled timing), the rest of Phase 4 |
| Can say | "the compiler emitted X", "its model predicts Y", "capacity moves from N to M" | "B is faster/slower than C within [0.98, 1.02]" |
| Can never say | **faster or slower** | anything about games from one synthetic kernel |

This is consistent with the submitted AA02 methodology, whose limitations already state that time measurement depends on GPU frequency control. The rearrangement makes Phase 2 the main body and Phase 3 conditional on that control.

## Track A — active

A = default policy (`stock`); B = wave32 preference (`stock-wave32`); C = B with VOPD scheduling off (`stock-wave32-novopd`). B/C isolates the pairing pass at fixed wave size; B/A is the total wave-policy effect. Both are compile-time contrasts here.

**What already exists.** The [reviewed P1 static result](findings/current-research/FINDINGS.md) on Sol Cesto (410 emitted executables), [P2 hint descriptions](findings/delay-hints/FINDINGS.md), [P3 LLVM coverage](findings/llvm-coverage/FINDINGS.md), and the specimen-level semantics and pairing in [BK-002/003](findings/rdna3-behavior/INCREMENTS.md). Four wave32-based ablation profiles passed `tcc profile audit` on 2026-10-05.

**Increments, in order:**

1. **Inputs protected and frozen.** Collect stale captures, rebuild affected corpora, record corpus hashes. *(2026-10-06: the 4 stale titles collected and deep-verified; armoredcore6, onimusha and sottr corpora rebuilt.)*
2. **[A1.2](../config/experiments/A1.2.toml) — A/B/C across five contrasting titles** (solcesto, mechabellum, remnant2, sottr, 007firstlight; the fifth chosen by the user on 2026-10-06), each reported on its own. *Definition settled; not yet run.*
3. **[A1.3](../config/experiments/A1.3.toml) — the ablation ladder at fixed wave32**: VOPD pass, post-RA ILP scheduler, pre-RA scheduler (the `presched-only` vs `nosched` pair), wait placement. Pilot on Sol Cesto. *Draft awaiting the user's evaluation.*
4. **Mechanism observables** over the same replay outputs, one per [model entry](findings/rdna3-behavior/MODEL.md): VOPD (BH-001–003), registers/occupancy (BH-004), delay hints (BH-005), memory access (BH-006). Existing parsers cover most of it; a cache-policy-bit parser and promoting RADV's `Pre-Sched VGPRs` column are the two small gaps.
5. **[A1.1](../config/experiments/A1.1.toml) — census of the default policy across every title.** The user approved building every merged corpus on 2026-10-06.

**Result use.** Every run is a result. A result is used only after cross-checks recorded with `tcc experiment review` (owner `src/experiment/review.py`); a failed bite/null/join/sweep gate keeps it rejected. See [WORKFLOW](../.rules/WORKFLOW.md).

**Stop conditions.** Do not report a static count as a cost or a speed. Do not pool titles. Do not sum ACO model values across pipelines into a game estimate. A title where nothing moves is a valid finding about that title.

## Track B — parked, ready when the environment is

The instruments are qualified and wait; nothing is lost by waiting. The `fp32_vopd` microbenchmark and the BK-001 canary both pass exact-output and compiler-effect checks on the device. The timing entry points refuse to run until the environment preflight passes.

**What unblocks it (the user's actions, never an agent's):** run `sudo bash scripts/install_gpuclock_grant.sh` after reviewing it, then close the GPU clients that `tcc gpu env --check` lists. Then, in order: `tcc gpu env --prove`, re-qualify `fp32_vopd` (adding profiles changes its orchestration identity, so the last qualification no longer matches), pilot, a ≥20-block A/A calibration inside [0.98, 1.02], and only then the B/C blocks. The [behavior kickoff](plans/RDNA3_BEHAVIOR_KICKOFF.md) keeps BK-004/005 as this track's increments, and the reserved held-out input `count=127, n=13` stays unexecuted.

Even when Track B runs, a synthetic-kernel ratio says nothing about games by itself. BK-003 already predicts a small effect, bounded by loop overhead.

## Minimum reading

[Replay coverage](REPLAY_COVERAGE.md) for how the corpus is recompiled, what is lost and why, and every replayer fix. [ARM1](ARM1_CORPUS.md) for the compiler study, [ARM2](ARM2_COMPILER.md) for controlled causality, [metrics](../.rules/METRICS.md) for units and limits, [behavioral model](findings/rdna3-behavior/MODEL.md) for the per-mechanism record, [premise](PREMISE.md) for the proposal's motivation. Technical sources are in the [bibliography](BIBLIOGRAPHY.md), with R01 (AMD ISA), R04 (pinned Mesa), R08 and R10 (Shobaki et al.) the most used.
