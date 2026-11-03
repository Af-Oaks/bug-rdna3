# Replayed scenes — what they contain and what a compiler change does to them

Plan: [REPLAY_MICROBENCH_GOAL](../../plans/REPLAY_MICROBENCH_GOAL.md). Tools:
- `tcc capture replay-batch`, `inventory` and `inventory-compare`;
- the code is in `src/analysis/{rgp,gfxr_frames,replay_inventory}.py` and `src/launcher/capture.py`.

Claim level: the static columns record what the compiler emitted. GPU busy times are measured
per submission, with the clock uncontrolled (no root grant, gate 4 unmet). Other GPU clients
were active throughout (gates E6/E7 failing: Steam's web helper, GNOME Shell, a browser).

## Armored Core VI, session `20261025-164014`, 2026-10-25

**Inputs.** Three combo recordings of 200 frames each:
- scene 1, the garage menu, frames 4,819–5,018;
- scene 2, training, frames 6,592–6,791;
- scene 3, training, frames 6,923–7,122.

Each was replayed headless under `stock`, `stock` and `stock-wave32` (labels `<HHMMSS>-<profile>-<n>-hl`),
with RGP captures of four frames per replay (~40, 80, 120, 160).

**Join.** In all 36 captures, the recording's live pipelines and RGP's code objects agree element
by element on kind and stage set:
- 3,174–3,266 pipelines per capture;
- 28–30 driver meta pipelines named and set aside (perf-build patch 0005).

Every count below is per pipeline, from code the replay itself compiled.

### What the captured frames run (stock)

| | Scene 1 (menu) | Scene 2 | Scene 3 |
|---|---|---|---|
| Live pipelines / ran in the 4 captured frames | 3,178 / 262 | 3,267 / 242 | 3,266 / 219 |
| Commands (draws + dispatches) in those frames | 3,362 | 2,941 | 2,506 |
| Compute pipelines used (dispatches; waves 64/32) | 12 (153; 9/3) | 4 (36; 2/2) | 5 (38; 3/2) |
| Graphics wave size | 64 (99%) | 64 (99%) | 64 (99%) |
| Commands at VGPR-only capacity 16 / 12 / lower | 95.5 / 4.2 / 0.3% | 95.3 / 4.1 / 0.6% | 95.8 / 3.7 / 0.5% |

Command-weighted instruction mix: each pipeline's static counts × its commands in the captured
frames. These are counts, not cost.

| Family | Scene 1 | Scene 2 | Scene 3 |
|---|---|---|---|
| VALU | 52.2% | 53.4% | 52.7% |
| SALU | 17.2% | 16.5% | 17.0% |
| `s_delay_alu` + waits | 8.1 + 7.7% | 8.8 + 7.4% | 8.6 + 7.5% |
| Scalar loads | 5.9% | 5.1% | 5.2% |
| Vector memory (loads / stores) | 5.0% (4.3 / 0.7) | 4.2% (3.4 / 0.8) | 4.5% (3.7 / 0.8) |
| Image sample | 0.8% | 0.9% | 0.9% |
| Transcendental | 1.8% | 3.0% | 2.5% |
| LDS | 0.4% | 0.8% | 0.7% |
| Lane exchange (mostly quad DPP for derivatives) / lane reads | 0.2 / 0.1% | 0.3 / 0.5% | 0.3 / 0.6% |
| Barriers, atomics, scratch | ~0 | ~0 | ~0 |

Share of commands whose pipeline contains the feature at all:

| Feature | Scene 1 | Scene 2 | Scene 3 |
|---|---|---|---|
| Transcendental | 65% | 50% | 46% |
| Image sample | 58% | 64% | 58% |
| Lane exchange | 38% | 37% | 33% |
| LDS | 2.6% | 9.5% | 6.3% |
| Barrier | 2.4% | 9.2% | 6.0% |

**Thin or absent here**, and therefore Phase 2's order:
1. Register pressure never limits occupancy: about 95% of commands are at capacity 16. A replay
   cannot show what lower occupancy would cost → MB-013.
2. Divergence cannot be read statically at all; branches are 2–2.4% of instructions → MB-014.
3. LDS and barriers are under 1% of instructions → MB-015.
4. Transcendentals are few, but sit in half of the commands' pipelines → MB-016.
5. Memory instructions are about 5%, with clauses at 1.6–2% → MB-017.
6. Lane exchange is mostly derivatives; subgroup reductions are absent → MB-019.
7. Instruction-cache pressure and store cache policy are not visible in this data → MB-018, MB-020.
8. No ray tracing ran: the RGP ray counters read 0.

### Forced wave32 (`stock-wave32`) against the default (`stock`)

| | Scene 1 | Scene 2 | Scene 3 |
|---|---|---|---|
| Commands whose pipeline changed wave size | 99.4% | 99.0% | 98.9% |
| Command-weighted instructions, B/A | 0.882 | 0.891 | 0.889 |
| Command-weighted VALU issue slots (VOPD = 2), B/A | 0.991 | 0.988 | 0.988 |
| Commands with lower VGPR capacity | 0% | 0% | 0% |
| **GPU busy per captured frame, B/A (same frame)** | **1.106 · 1.106 · 1.112 · 1.116** | **1.100 · 1.157 · 1.086** | **1.110 · 1.094 · 1.153** |
| A/A (stock vs stock), same frame | 0.999–1.003 | 0.998–1.000 | 1.007–1.030 |

**Reading.** Forced wave32 packs about 11% of the instructions away through VOPD, while the VALU
work stays the same within 1%. Yet the replayed frames take **9–16% longer** on the GPU, against an
A/A floor of 0–3%. This is MB-011's prediction on real frames: AC6's default wave64 policy beats
forced wave32, and the instruction count saved by VOPD does not pay for the wave-size change.

The cause is not yet identified, but these are ruled out: occupancy (no command lost capacity) and
VALU work (unchanged).
- Candidates for the microbenchmarks: wave32's two waves per 64 pixels (per-wave fixed costs,
  scalar work done twice), the export and interpolation path, and divergence patterns. Graphics
  stays with the replays.
- MB-014 (divergence) and MB-013 (occupancy) test the compute-side parts.

### Measurement caveats found on the way

- **Use the same frame only.** RGP's frame label jitters by ±1 between replays of one burst, and
  adjacent frames can differ by 11% in GPU busy (scene 3: 5.17 ms at frame 40, 4.62 ms at frame
  41). `inventory-compare` pairs captures in order and flags offset pairs; only same-frame pairs
  are used above.
- **The frame-window ledger is contaminated by other GPU clients.** In scene 3, `stock-2` ran at
  37.5 fps against 46.8 for `stock-1`, and its frame window was 25% longer, while same-frame GPU
  busy agreed within 1–3%. Engine-active cycles use device-wide activity, so with E6/E7 failing the
  ledger is not a clean replay metric. Per-submission GPU busy is the primary one.
- **RGP's derived counters (cache hits, memory busy) are not used.** Their means vary across
  scenes in ways that track sampling coverage (scene 3 near 0), and this counter path was never
  validated (runbook, Known limits).
- **The frame mapping** (RGP frame index − 1 = gfxrecon-convert frame) rests on the vkcube
  self-test offset. Submission counts cannot confirm it, because neighbouring frames differ by
  1–3 command buffers.

## Phase 3 — microbenchmark predictions for the replays (frozen 2026-10-25 20:10, before the switch-matched replays were analyzed)

Each replay runs the treatment against `stock-wave32-1-hl` on scenes 2 and 3. Metric: same-frame
GPU busy, B/A; the stock A/A floor is 0–3%. AC6's frames are graphics at high occupancy (≈95% of
commands at capacity 16), with a mix of 53% VALU, 16% hints and waits, 5% memory, 2–3%
transcendental (Phase 1).

| Switch | Ladder evidence | Prediction for the frames |
|---|---|---|
| `stock-wave32-novopd` (VOPD off) | MB-018: 1.00–1.06 at either occupancy; MB-007: large only when VALU-bound with ≥4 waves | **Small slowdown, ≤ +5%.** The frames are not pure VALU throughput |
| `stock-wave32-forcedeps` (full dependency wait before every instruction) | MB-016: +7–20% at full occupancy, ×1.6–2.9 when latency is exposed; it hits every instruction, not only transcendentals | **Clear slowdown, +10–30%**, the largest of the three |
| `stock-wave32-forcewait` (wait right after every load) | MB-017: n.s. at full occupancy, +27–34% at low occupancy; MB-012: sign depends on the cache level | **Small, within ±5%**, because occupancy hides it in graphics; the sign is not predicted |

A switch that moves frames far outside its band points to a mechanism the ladders do not model;
that is the useful outcome to look for.

### Phase 3 outcome (analyzed after the freeze above)

Same-frame GPU busy, treatment / `stock-wave32-1-hl`. Pairs one frame apart are flagged; pairs two
apart are not compared.

| Switch | Static change (command-weighted) | Scene 2 | Scene 3 | Against the prediction |
|---|---|---|---|---|
| VOPD off | instructions ×1.11, VALU slots ×1.00 | 1.010 · 1.019 · 1.012 · 1.040 | 1.021 · 1.014 · 1.025 · 1.017 | **Held**: +1–4% |
| `force-waitdeps` | instructions ×1.75, waits ×11.6 | 1.121 · 1.130 · 1.117 · 1.119 | 1.128 · 1.105 · 1.158 · 1.084 | **Magnitude held** (+8–16%), but it is not the largest |
| `force-waitcnt` | instructions ×1.06, waits ×1.93 | **1.326 · 1.326 · 1.250 · 1.304** | **1.342** · 1.189* · n.c. · **1.239** | **Falsified**: +19–34%, not ±5% |

\* one frame apart.

**What the falsification says.** In compute, MB-017 found forced waits invisible at full occupancy
and +27–34% at low occupancy. The replayed frames show the **low-occupancy** cost, although about
95% of their commands have register capacity 16. So the frames keep far fewer waves resident than
their registers allow: capacity is not achieved occupancy (METRICS).
- Plausible limiters: many small draws (600–800 per frame in about 5 ms of GPU time, roughly 7 µs
  each); dependencies and barriers between passes; graphics-pipeline limits that registers do not
  show.
- Consequence for the compiler question: in AC6's frames, ACO's wait placement and load
  clauses are worth about 25–34%, VOPD about 2%. Latency-hiding decisions matter more than
  dual-issue here.
- MB-017b (queued) maps the forced-wait cost against resident waves, to estimate the frames'
  effective occupancy.

This also bears on the wave32 result (+9–16%):
- with few resident waves, MB-014's `low` case, MB-016 and MB-017 favour wave32;
- with barriers and LDS (MB-015b, MB-015), wave64 wins clearly, and at high occupancy wave64 often
  wins too (MB-009, MB-018).

The frames' wave32 penalty is therefore not explained by latency alone. Per-wave fixed costs, which
two wave32 pay twice per 64 pixels, are the remaining candidate the ladders do not cover.

**MB-017b result (2026-10-26).** Forced waits cost nothing at ≥2 resident waves and +32% at 1. The
frames' +19–34% therefore matches an effective occupancy of about one wave per SIMD. This is
inferred from matching costs, not measured.

### Phase 3 — where each mechanism sits in the frames (scene 2, `164251-stock-1-hl`, 2,941 commands)

| Ladder | Replay pipelines with the property | Share of commands | Main users |
|---|---|---|---|
| MB-013c (memory latency vs occupancy) | 123 with ≥8 vector loads | 51.4% | NGG geometry stages (e.g. handle 3721, 207 commands) |
| MB-014 (divergence) | 203 with ≥4 branch instructions in a stage. Whether they diverge at run time is not readable statically | 80.3% | NGG geometry stages (handles 3721, 17714, 35420, 3472). These are where the lane-32 split (+23% wave64 at low occupancy) and wave32's ×1.8 full-occupancy divergence cost would act |
| MB-015/b (LDS, barriers) | 20 with barriers | 9.2% | **Hull shaders** (tessellation; handles 4263, 3726, 4518, 4652) |
| MB-016 (transcendental) | 139 | 50.1% | Pixel shaders (handle 3721 PS, 207 commands) |
| MB-017/b (load grouping, waits) | 234 with `s_clause` load groups | 98.0% | Handles 3721 (geometry + pixel), 17714, 30834, 35420. Their clauses are what `force-waitcnt` breaks: +19–34% on frames, matching MB-017b's one-wave regime |
| MB-019 (subgroup operations) | 1 compute pipeline with lane exchange (4 dispatches); 74 pixel shaders with DPP for derivatives | 0.1% / 36.9% | **Subgroup reductions are nearly absent in AC6** |
| MB-020 (store cache policy) | 205 with vector stores | 80.6% | NGG geometry stages (attribute stores) |

Consequences:
- MB-015b's barrier cost (wave32 +18–23% for two-wave workgroups) lands on tessellation hull
  shaders in AC6, not on compute.
- MB-019's reductions have almost no counterpart in this title, so it stays machine behaviour
  until another title has them.

### Phase 3 — each ladder's predicted sign checked on the existing wave32 replays

The `stock-wave32` vs `stock` replays (scenes 1–3, same-frame GPU busy +9–16%, A/A 0–3%) are the
check every ladder can make. Per-pipeline time does not exist (no SQTT decoder), so each ladder is
judged on whether its predicted sign is consistent with the frame result. The judgement takes into
account how much of the frame carries the mechanism (Phase 3 mapping above) and the frames'
apparent occupancy of about one wave per SIMD (MB-017b).

| Ladder | Predicted effect of forced wave32 in these frames | Share of commands carrying it | Consistent with +9–16%? |
|---|---|---|---|
| MB-013b/c (occupancy) | None: no command lost capacity under wave32 | 0% capacity change | Yes; no contribution |
| MB-014 (divergence) | Slower: ×1.8 vs ×1.35 at full occupancy; at low occupancy only the lane-32 split differs, in wave32's favour | Up to 80% (branching stages) | Yes in sign at full occupancy; the regime is uncertain |
| MB-015b (barriers) | Slower: +18–23% for two-wave workgroups | 9.2% (hull shaders) | Yes; at most about +2% of the frame |
| MB-016 (transcendental) | Faster at low occupancy (wave64 +13–17% there) | 50% | **Opposite sign**, so it is outweighed |
| MB-018 (instruction cache, FMA throughput) | wave32 faster at low occupancy, slower at high | ~all | Regime-dependent |
| MB-019 (subgroup operations) | Slower (+9–19%) | 0.1% | Negligible |
| MB-001…018 VOPD (switch replay) | VOPD off +1–4% | 97% | Checked directly: held |
| MB-016 `force-waitdeps` (switch replay) | +8–16%, predicted +10–30% | 100% | Checked directly: held |
| MB-017/b `force-waitcnt` (switch replay) | Predicted ±5%; measured +19–34% | 98% | Checked directly: **falsified**; explained by MB-017b's one-wave regime |

**Reading.** In sign, only divergence and barriers explain a wave32 penalty; transcendentals push
the other way. Barriers alone account for at most about 2%. Divergence at full occupancy would cover
the rest, but the frames look low-occupancy, where divergence is neutral. The frame penalty is
therefore not closed by any ladder, which matches the open per-wave fixed-cost hypothesis. Closing
it needs either per-draw timing or a graphics microbenchmark (draws of controlled size, wave32 vs
wave64), which falls in the user's proposed final join phase.

### Phase 3 — predicted code effects verified on named pipelines (scene 2, `stock` → `stock-wave32`)

Per-pipeline time does not exist (no SQTT decoder; the goal's own risk clause). Each ladder also
predicts what forced wave32 does to the code of the pipelines that carry its mechanism, and that was
checked pipeline by pipeline from the two inventories (`164251-stock-1-hl`,
`164251-stock-wave32-1-hl`).

| Ladder | Prediction for the named pipelines | Pipelines checked | Held |
|---|---|---|---|
| MB-015b | Hull-shader barriers stay and the 64-lane group becomes two wave32 waves (the case that cost +18–23%) | 4263, 3726, 4518, 4652 (hs) | **4/4** (barriers 1/3/3/1 kept, wave 64→32) |
| MB-016 | Transcendental count unchanged, wave 64→32 (the low-occupancy case favoring wave32) | 3721, 4263, 3726, 4970 (ps; 13–32 `v_exp`-class each) | **4/4** |
| MB-014 | Branches stay, wave 64→32 (divergence moves to the ×1.8 wave32 regime at full occupancy) | 3721, 17714, 35420, 3472 (gs) | **4/4** |
| MB-018 | Instructions drop through VOPD while code bytes stay within 5% | 3721 ps/gs, 17714 ps/gs | **3/4**. Pixel shader 17714 forms no VOPD pair (35 → 35 instructions); bytes unchanged as predicted |
| MB-019 | The one subgroup compute pipeline is already wave32 in stock, so no change | 17606 (cs) | **1/1** (1,920 instructions, identical) |

Together with the frame-level sign checks and the three switch replays above, every ladder has now
named its replay pipelines and checked its prediction against them. The code-level predictions hold
on 16 of 17 named pipelines. The time-level ones are checked at frame level only, as the risk clause
requires.

| Ladder | Prediction for the named pipelines | Pipelines checked | Held |
|---|---|---|---|
| MB-013c | Under wave32, loads unchanged and VGPR capacity not lowered, so no occupancy contribution to the wave32 penalty | 3721, 35420, 35178, 35184 (gs; 8–9 loads each) | **4/4** (capacity 16 → 16) |
| MB-017 | `force-waitcnt` removes the `s_clause` load groups and adds waits (the change that cost +19–34% on frames) | 3721 gs/ps, 17714, 30834, 35420 (gs) | **5/5** (clauses 1–7 → 0, waits ×1.4–1.9) |
| MB-020 | Store count unchanged under wave32 (no cache-policy lever moves with wave size; the ladder itself was a null) | 3721, 17714, 35420, 3472 (gs) | **4/4** |

All ten ladders now have named pipelines and a predicted effect checked on them: **29 of 30
pipeline-level code predictions hold**, and the exception (17714 ps, no VOPD pair formed) is
explained. Time-level predictions are checked at frame level (three switch replays, plus the
wave32 sign table), as the goal's risk clause requires.
