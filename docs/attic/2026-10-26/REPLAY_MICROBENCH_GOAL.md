# Replay-first study: goal plan and per-game recording list

Created 2026-10-25 at the user's direction. Execute through the [increment](../../.rules/skills/increment/SKILL.md)
and [replay-capture](../../.rules/skills/replay-capture/SKILL.md) skills.

## Decision (user, 2026-10-25)

| Instrument | Role from now on | Can support |
|---|---|---|
| **Scene replays** (GFXReconstruct combo + RGP) | **Final target.** Real pipelines, real inputs, real mix, recompiled under each profile | Time, energy, DRAM and image effects of a compiler change on recorded frames |
| **Microbenchmarks** (`src/microbench/<context>/`) | Isolate one mechanism the replays cannot vary on their own or do not contain | Why a replay effect happens; behaviour outside the recorded scenes |
| **Fossilize corpus** (A1.1–A1.3) | Insight: how pipelines are built and the pattern of use across 22 titles | Prevalence, which hypotheses to test, how representative a scene is |

The reason: a pipeline without its input cannot be timed honestly, and timing corpus shaders
needed workarounds (synthetic inputs, specimens). The corpus results stay; they are no longer
extended for timing. No timing workaround on extracted corpus pipelines is built, and the real
pipelines of a game are executed only through the replay.

Each replay compiles its own pipelines (vkd3d records without descriptor buffers), so it does
not join the corpus by hash. A replay's own static numbers come from the ISA it compiled
(RGP code objects); the corpus answers how general that is.

## Goal prompt

Paste into `/goal`:

```text
Replay-first microbenchmark campaign, docs/plans/REPLAY_MICROBENCH_GOAL.md. Work for several
hours without asking unless blocked on a user-only act. Phase 0: build `tcc capture
replay-batch` (queue of labels x profiles, detached, 60 s cool-down, skips finished labels,
stops on a GPU reset) and an RGP reader in its owning package that lists, per replay, every
code object (pipeline hash, stage, wave size, VGPR/SGPR, LDS, scratch, instruction-family
counts, VOPD) plus queue-event timings if the file has them; reconcile with gfxrecon-info
draw/dispatch counts. Phase 1: write the AC6 scene inventory (scenes 2 and 3, stock vs
stock-wave32): which mechanisms appear and how much, and the table of areas absent or thin.
Phase 2: build, qualify and run (explore mode, telemetry, A/A twin, null control) the
microbenchmarks in the backlog in priority order, each in its own src/microbench folder,
choosing order by the Phase 1 gaps. Phase 3: for every microbenchmark, state the replay
pipelines where its mechanism should show and check them in the existing replays. Record
MB-013+ in INCREMENTS.md, MODEL.md and ONGOING.md; tests and lint green at every stop.
Limits: <=15 threads, >=20 GB free, no root grant, no recording or Steam edits (user acts),
never execute extracted game pipelines outside the replay, stop a specimen on a GPU reset.
```

## Phases and acceptance

**Phase 0: tools (code owners first).**
- `tcc capture replay-batch` in `launcher/capture.py`. Done when a queue of 3 labels survives a killed shell, resumes without redoing labels, and refuses to continue after a reset.
- RGP reader, `analysis/rgp.py` (or the owning package if one fits better). Parse the chunk table, code-object database, PSO correlation and queue-event timings. Done when every code object in a replay's 4 captures maps to a pipeline hash, and fixture tests cover a truncated file and an unknown chunk.
- Per-event GPU timing needs SQTT token decoding. Check feasibility before building it. If it is not feasible, the timing unit stays the frame-window ledger, and per-pipeline weight is the draw/dispatch count. Never label a weight as a time.
- Frame-window ledger: the replay ledger now includes ~37 s of state loading and compilation. Window it to the frames (GFXReconstruct log timestamps, or looping the frame range) before any time claim.

**Phase 1: what the AC6 replays contain** (`docs/findings/replay-scenes/AC6.md`).
- Per scene: pipeline count bound in the captured frames, graphics vs compute, actual wave sizes per profile, VGPR distribution and occupancy, transcendental share, LDS users, barriers, memory instruction share, VOPD under B.
- Areas thin or absent: the input to Phase 2's order.

**Phase 2: microbenchmark backlog** (each copied from `fp32_vopd`, own oracle and qualification; exploratory timing via telemetry, gate 4 recorded unmet without the clock grant).

| ID | Mechanism (reference: `docs/rdna3-architeture/analysis/`) | Compiler lever | Why it is not covered yet |
|---|---|---|---|
| MB-013 | Occupancy ladder: VGPR pressure vs latency hiding (04) | wave32 vs wave64, VGPR budget | MB-005 measured capacity, never what occupancy buys at fixed work |
| MB-014 | Divergence: share of lanes active, coherent vs random branches (04) | wave32 vs wave64 | The wave-policy cost games pay most and no specimen has |
| MB-015 | LDS bandwidth, bank-conflict stride ladder, barrier cost (03) | wave size; LDS vs global reuse | No LDS specimen; compute passes in games use it |
| MB-016 | Transcendental and dependent-ALU chains, delay hints (02) | `ACO_DEBUG=force-waitdeps` | ACO emits 0 TRANS_DEP hints; MB-009 timed throughput, not dependency |
| MB-017 | Memory clauses and latency hiding: load batching vs wait placement (03) | `force-waitcnt`, scheduler off | MB-012 flipped sign by cache level; the clause size was never varied |
| MB-018 | Instruction-cache pressure: unroll past 32 KB of code (03) | unroll factor, VOPD encoding size | MB-007 stopped at 32× |
| MB-019 | Subgroup reductions, DPP and permlane (01, 02) | wave32 vs wave64 | Game reductions; wave size changes the instruction sequence |
| MB-020 | Cache policy for streaming writes (GLC/DLC/SLC) (03) | access qualifiers in the specimen | Needs a qualifier-only variant |

Graphics-only behaviour (export, rasterization, depth) stays with the replays. WMMA is
deferred: no title in the census uses it.

**Phase 3: link back.** Each microbenchmark result names the replay pipelines with its
property (from Phase 1) and the expected sign under the matching profile. Then it checks the
existing replays. A microbenchmark that predicts nothing checkable in a replay is reported as
machine behaviour only.

## Per-game recording list (the user's part)

Target: **at least 3 combo scenes per game**. `uv run tcc capture games` shows live status.

**Once per game, set the Steam launch options** (Steam → game → Properties → Launch Options).
Put the wrapper before `%command%`, keeping existing `KEY=value` variables in front and game
arguments after it:

```text
/home/methos/Documents/faculdade/TCC_bug_amd/bin/tcc-launch.sh %command%
```

**Per game, one launch, three presses:**

```bash
uv run tcc capture games                                              # check: wrap = yes
uv run tcc bench run --game <slug> --profile stock --capture combo
# Ctrl+Shift+F9 at scene 1, wait ≥ 10 s (200 frames), scene 2, scene 3; then quit the game.
```

**How to pick the scenes:**
- Choose three gameplay scenes of different character: combat or effects, a wide open area, and an interior or close-up.
- Keep the camera and action fairly steady for the 200 frames.
- Avoid menus with animated particles: the AC6 garage replayed differently on every run.
- Leave the game's ray tracing off.
- After a crash, start again with `bench run`, never from Steam.

| Order | Game | API | Status 2026-10-25 | Note |
|---|---|---|---|---|
| done | armoredcore6 | vkd3d | 3 scenes, replayed | menu scene unfit for pixels |
| 1 | kh3 | dxvk | launch options missing | **First DXVK probe**: record 1 scene and wait for my replay check before 3 |
| 2 | slaythespire2 | vulkan (Proton) | launch options missing | **First native-Vulkan probe**: 1 scene first |
| 3 | onimusha | vkd3d | launch options missing | Same path as AC6 |
| 4 | pragmata | vkd3d | launch options missing | |
| 5 | remnant2 | vkd3d | launch options empty | |
| 6 | re6 | dxvk | launch options missing | After kh3 passes |
| 7 | mechabellum | dxvk | launch options missing | Offline vs AI only |
| 8 | solcesto | mixed | launch options missing | |
| 9 | peak | mixed | launch options missing | Solo/offline |
| 10 | cs2 | vulkan (native) | launch options missing | Policy offline: `bench run` adds `-insecure`; local map with bots only. Steam-runtime probe |
| 11 | eldenring | vkd3d | launch options missing | Policy offline: EAC must be off before arming; method not yet verified here |
| — | deadlock, helldivers2, r6siege, marvelrivals | — | **excluded** | Online anti-cheat: `bench run --capture` refuses |
| — | 007firstlight, control, cyberpunk2077, guardians-galaxy, metro-ee, re-requiem, sottr, wukong | — | not installed | Record if reinstalled; metro-ee already has the wrapper |

Disk: three scenes take 5–7 GB per game, plus about 0.5 GB per replay, and 20 GB must stay
free. With 37 GB free on 2026-10-25, that is room for about 2–3 more games before
`data-lifecycle` archiving.

After each game, I replay every scene under `stock` (twice) and the treatment profiles, then
check fidelity, before the next game's scenes enter the analysis.

## Status 2026-10-26

| Phase | Outcome | Record |
|---|---|---|
| 0 Tools | Built: `replay-batch` (headless swapchain, resumable, stops on reset); RGP reader; streaming frame scan; position join (perf patch 0005); frame-window ledger; `inventory` / `inventory-compare`. **Risk clause applied:** no SQTT decoder exists, so timing is per frame and pipelines are weighted by draw count | replay-scenes/FINDINGS.md, INCREMENTS "Replay-first Phase 0–1" |
| 1 Inventory | AC6, 3 scenes: about 95% of commands at VGPR capacity 16; LDS/barriers under 1% of instructions; forced wave32 costs +9–16% same-frame GPU busy | replay-scenes/FINDINGS.md |
| 2 Ladders | MB-013a/b/c, 014, 015/b, 016, 017/b, 018, 019, 020 done (013b/014 rerun after NIR folded their chains; 020 a null by construction) | INCREMENTS MB-013 … MB-020 |
| 3 Join | Every ladder names its replay pipelines; 29/30 pipeline-level code predictions hold; three switch replays checked at frame level (VOPD held, force-waitdeps held, force-waitcnt falsified → frames at about one resident wave per SIMD, MB-017b). Per-pipeline time is out of scope under the risk clause | replay-scenes/FINDINGS.md "Phase 3" |

**Open (user, 2026-10-26):** the user wants the next stage restructured into two independent tracks:
(1) synthetic, paper-style optimisation studies not tied to replay data (GEMM tiling/padding/
alignment, transpose, reductions, stencil) and (2) replays, with their join last. This awaits the
user's approval before this plan is rewritten.
