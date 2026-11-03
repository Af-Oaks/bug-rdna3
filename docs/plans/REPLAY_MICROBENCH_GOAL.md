# RDNA3 weak-spot study: an attack track, a replay track, and their join last

Rewritten 2026-10-26 at the user's direction. The replay-first version of 2026-10-25, with its
phase status, is preserved in `docs/attic/2026-10-26/` (manifest there). Execute through the
[increment](../../.rules/skills/increment/SKILL.md) skill; the replay track also uses
[replay-capture](../../.rules/skills/replay-capture/SKILL.md).

## Decision (user, 2026-10-26)

The study runs on **two independent tracks**, joined only at the end:

| Track | Purpose | Uses | Does not use |
|---|---|---|---|
| **A — attack RDNA3's weak spots** (synthetic) | Find exactly where RDNA3 and ACO lose, how much, and how code or compiler choices turn each loss around: VOPD for or against our code, hazard NOPs and delays inserted in unpredicted places, cache interaction, occupancy under the instruction patterns of the worst title | Instruction patterns and statistics from the **corpus of the worst title** (insight only), the RDNA3 reference study, compiler switches and patches | Replay or capture data |
| **B — replays** | Measure real frames of real games under each compiler profile | Combo recordings, RGP, inventories | Microbenchmark results |
| **Join** (last, after long study of both) | Test Track A's explanations and improvements on Track B's frames | Both | — |

This is not a study of "good patterns" for their own sake, as the NVIDIA-architecture papers on
tiling and alignment are. The aim is the flaws: each Track A study must name an RDNA3/ACO weakness,
measure it, and show a change that reduces it or show that it cannot be reduced.

**The worst title.** Among the owned titles with RX 7900 XTX vs RX 6950 XT labels
([uplift summary](../findings/uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md)), **Elden Ring**
(0.88 of the review average) is the primary pattern source and **Shadow of the Tomb Raider** (0.935)
the second. **Cyberpunk 2077** (best, 1.105) is the control pattern. Counter-Strike 2 (0.80) is
excluded because its loss is per-frame CPU/driver cost, not shaders (UD-008).

The frozen [pattern spec](../../data/analysis/pattern_attack/20261026-104715_microbench_pattern-attack-spec.json)
keeps the title and stage denominators separate. Fragment sample medians are:

| Title | Sampled fragments | SMEM loads/100 ISA | Waits/100 ISA | VMEM load→next `vmcnt` wait (ISA instructions) | Census VGPR median | Census spill share |
|---|---:|---:|---:|---:|---:|---:|
| Elden Ring | 802 | 8.33 | 7.41 | 30.0 | 48 | 7.97% |
| SOTTR | 960 | 5.05 | 6.82 | 28.33 | 72 | 7.43% |
| Cyberpunk 2077 | 826 | 7.32 | 7.06 | 16.5 | 48 | 0.15% |

Compute samples give a different scalar contrast (Elden Ring 4.39, SOTTR 5.88, Cyberpunk 2.21
SMEM loads/100 ISA), but Elden Ring and SOTTR have only 23 and 14 sampled compute rows. The
distance column is **load to next wait**, not data use or memory latency. The saved samples lack a
source-corpus hash; the spec records this identity limitation. These are descriptive static
features, not a demonstrated cause of the selected review uplift labels.

## Track A — attack lines

Each line lives in its own `src/microbench/<context>/` folder (isolation rule), with an exact
oracle, a static gate on the emitted code (`min_signature`, code digest, wave size) and timing
with telemetry plus an A/A twin. Timing is exploratory until the clock grant, then pinned.
The 2026-10-25 mechanism ladders (`src/microbench/mechanisms/`, MB-013…020) are the base layer:
their results stand and are reused as calibration.

| Line | Weak spot to attack | How | Compiler levers |
|---|---|---|---|
| A1 **VOPD, for and against** | Pairing rules (bank ports, destination parity, opcode sets, one literal) and register allocation running before pairing (over 60% of candidates rejected in Sol Cesto); wave32's extra VGPRs | Kernels where pairing is maximal, impossible, or costs extra moves; source orderings and register-pressure levels that flip pairing; VOPD inside latency chains versus independent work | `stock-wave32` / `-novopd`, wave64, later an ACO patch giving RA a parity/bank hint |
| A2 **Hazard NOPs and delays** | ACO inserts `s_nop`, `s_delay_alu` and `s_waitcnt_depctr` for eight GFX11 hazards (transcendental use, wave64 partial forwarding, mask writes, VCMPX/permlane, LDS direct, …), some only in one wave size; it emits no TRANS_DEP hints | One trigger kernel per hazard; count where insertions appear and when they surprise the source; measure each cost; `force-waitdeps` as the upper bound | Wave size, `force-waitdeps`, scheduler on/off |
| A3 **Cache interaction** | Scalar/descriptor loads (the worst title's signature), clause bursts that oversubscribe L0, instruction-cache overflow, store cache policy (MB-020: GLSL qualifiers do not move the bits) | Scalar-load density and reuse ladders, descriptor-indexing patterns, clause size against working set and occupancy, a path that really sets GLC/DLC/SLC | `force-waitcnt`, scheduler off, a driver or ACO change for cache bits |
| A4 **Occupancy under worst-title patterns** | Elden Ring's short scalar-heavy fragments and SOTTR's long 72-VGPR fragments are separate hypotheses; capacity versus achieved occupancy | Kernels generated from the corpus pattern statistics (`analysis.isa_structure`, `isa_mix`) of Elden Ring and SOTTR, with Cyberpunk's as control; capacity set by registers and LDS, achieved occupancy requires runtime evidence | Wave size, register budget, scheduler variants |
| A5 **Improve the weak spot** | Each loss found in A1–A4 | A code or compiler change that reduces it: batch or hoist scalar loads, change independent work between load and wait, lower VGPRs to raise capacity where binding, VOPD-friendly operand assignment, an ACO patch; measured against the unchanged kernel | Custom driver builds |

**Acceptance per line:** the weakness named with the emitted code that shows it; its cost against
the A/A floor; and either a change that reduces it, with its gain, or a recorded reason it cannot
be reduced.

## Track B — replays

Continue as built on 2026-10-25 (tools, AC6 results: [replay-scenes](../findings/replay-scenes/FINDINGS.md)):
`tcc capture replay-batch`, `inventory`, `inventory-compare`, the switch replays.
- Per-draw time stays out of reach: there is no SQTT decoder. Timing is per frame, and pipelines are
  weighted by draw count, never presented as times.
- Priority: replays of the worst titles (Elden Ring, offline with EAC off; Shadow of the Tomb Raider
  if reinstalled) and of the best (Cyberpunk 2077), so the join can test Track A on the same games
  whose corpus patterns it attacked.

## Join (last)

Only after both tracks have matured.
- Track A's weak spots and improvements become predictions for named replay pipelines, and the
  matching switch or patched-driver replays test them.
- The AC6 cross-check of 2026-10-25 (predictions frozen, then checked on frames) is the pilot of
  this phase. It found that the frames behave like about one resident wave per SIMD.

## Goal prompt

**Current (2026-10-27): continue Track A from the queued runs.** Paste into `/goal`:

```text
Continue Track A of docs/plans/REPLAY_MICROBENCH_GOAL.md from ONGOING.md (state 2026-10-27) and the
newest INCREMENTS entries (MB-021 slack, MB-022, MB-023, A3 descriptor reload). Do not repeat
finished work. First read the queue logs in
data/sessions/microbench/20261026-210627_microbench_pattern-attack-explore/logs/ (round7.log:
a3-descriptor timing then the A5.1 census; round8.log: MB-023b). If a round died, find why in its
log before rerunning; never reuse a run label.
(1) a3-descriptor (data/microbench/pattern_attack/explore/a3-descriptor/summary.json): per wave size,
licm vs stock and rotated vs plain loops on the Elden Ring/SOTTR/Cyberpunk scalar and wait-chain
kernels. Null controls (baseline, register_ilp_96, rotated loops under licm) must be code-identical
and within the A/A floor. Record the gain or its absence in INCREMENTS and MODEL.
(2) A5.1 (tcc experiment status A5.1): read the four pairs separately (stock vs stock-slack,
stock vs stock-licm, and the same under wave32): changed-stage fraction per title, capacity step,
VGPR/SGPR and ACO latency deltas on changed stages, identity on unchanged ones. Record cross-checks
with tcc experiment review. A failed gate is a finding: never relax it.
(3) MB-023b: bit-select remedy vs MB-023 at equal MASKS, each read against its own A/A twin.
(4) Then attack the weak spots still open, each with an exact-oracle kernel, a static gate on the
emitted code, exploratory timing and one remedy: the vkd3d descriptor-heap reload with a
loop-varying index (Cyberpunk/AC6 keep it after licm); a wave64 mask-hazard compiler remedy (an
aco-patches variant giving successive masks distinct SGPR pairs instead of vcc); the per-wave
scalar-work cost (batch or hoist scalar loads).
(5) Prepare the join: list the replay pipelines that match each weak spot for Track B.
Keep CONTEXT.md files, tests and lint green; nothing committed without the user. Limits: <=15
threads, >=20 GB free, E7-gated exploratory timing (no root grant), one GPU-lease user at a time
(queue in round scripts; never retry against a running queue), no replay data in Track A.
```

**Earlier (2026-10-26, done):**

```text
Track A of docs/plans/REPLAY_MICROBENCH_GOAL.md, independent of replay data. Start with A4 and A1.
(1) Extract Elden Ring's and SOTTR's instruction-pattern statistics from the corpus, with
Cyberpunk 2077 as control, through analysis.isa_structure/isa_mix, and freeze them as a pattern
spec. (2) Build a generator folder under src/microbench/ that turns a pattern spec into exact-oracle
kernels (scalar-load density, VMEM-load-to-next-wait spacing, VGPR budget, waits), with the min_signature
gate. (3) Measure each pattern against occupancy and wave size, and name the weak spot. (4) A1:
build VOPD for/against kernels (bank/parity/literal limits, register pressure) and measure. (5) For
each weak spot found, try one code or compiler change that reduces it. Record every result in
INCREMENTS and MODEL; tests and lint green. Limits: <=15 threads, >=20 GB free, E7-gated timing, no
root grant, no replay data in Track A.
```

## Track B recording list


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

