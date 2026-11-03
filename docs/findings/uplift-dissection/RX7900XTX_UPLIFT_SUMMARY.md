# RX 7900 XTX vs RX 6950 XT — which games gained most and least, and what their shaders show

2026-10-10. This closes the uplift-dissection goal; the full record is in [LEDGER.md](LEDGER.md), mainly UD-013 to UD-017.

AMD announced the RX 7900 XTX as "up to 1.7×" the RX 6950 XT in selected 4K titles, with Cyberpunk 2077 as the 1.7× showcase. The reviews below measured about **1.29–1.34× on average** (GameGPU, with later drivers, 1.43×) and **1.43–1.48× in Cyberpunk 2077**. This file ranks every game those reviews tested, then summarizes what the shaders of the best and worst titles we own have in common and what each side lacks.

## How to read the spreadsheet

* **RX 7900 XTX / RX 6950 XT** is 4K average FPS of the RX 7900 XTX divided by the RX 6950 XT, as a geometric mean over the sources that tested the game. **Uplift** is the same number as a percentage.
* **Relative to source average** divides each source's ratio by that source's own average before combining. It removes outlet and driver-era offsets (GameGPU's later drivers run about 7% higher), and the table is **ranked by this column**.
* **TechSpot** charts the real RX 6950 XT. **\*TechPowerUp** and **\*ComputerBase** do not, so they are converted:
  * TechPowerUp's RX 6900 XT is scaled by 1.104, the RX 6950 XT / RX 6900 XT ratio TechSpot measured in the same 16 games;
  * ComputerBase's XFX RX 6900 XT Black, which is 1.056× a stock 6900 XT in its own charts, is scaled by 1.104 / 1.056.
* **GameGPU** values are its own direct RX 7900 XTX / RX 6950 XT results (2023–2026), shown only for titles we own.
* Names in **bold** are games you do not have. The plain ones are installed and in the 22-title corpus.
* Data: [rx7900xtx_vs_rx6950xt.csv](rx7900xtx_vs_rx6950xt.csv). TechPowerUp and TechSpot values are transcribed from chart images; ComputerBase and GameGPU values are read exactly. Every row's source chart URL is in the per-source files listed under "Files".

| # | Game | RX 7900 XTX / RX 6950 XT | Uplift | Relative to source average | TechSpot | TechPowerUp* | ComputerBase* | GameGPU | Sources |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | **Total War: Warhammer III** | 1.594 | +59.4% | 1.196 | — | 1.594 | — | — | 1 |
| 2 | **A Plague Tale: Requiem** | 1.469 | +46.9% | 1.136 | — | — | 1.469 | — | 1 |
| 3 | Cyberpunk 2077 | 1.461 | +46.1% | 1.105 | 1.429 | 1.476 | 1.478 | — | 3 |
| 4 | **Spider-Man Remastered** | 1.424 | +42.4% | 1.101 | — | — | 1.424 | — | 1 |
| 5 | **Rainbow Six Extraction** | 1.469 | +46.9% | 1.096 | 1.469 | — | — | — | 1 |
| 6 | **God of War** | 1.433 | +43.3% | 1.092 | — | 1.450 | 1.416 | — | 2 |
| 7 | **Call of Duty: Modern Warfare II** | 1.416 | +41.6% | 1.076 | 1.430 | — | 1.403 | — | 2 |
| 8 | **Call of Duty: Vanguard** | 1.388 | +38.8% | 1.073 | — | — | 1.388 | — | 1 |
| 9 | **Deathloop** | 1.404 | +40.4% | 1.070 | — | 1.484 | 1.329 | — | 2 |
| 10 | **Watch Dogs: Legion** | 1.426 | +42.6% | 1.068 | 1.364 | 1.492 | — | — | 2 |
| 11 | Marvel Rivals | 1.528 | +52.8% | 1.067 | — | — | — | 1.528 | 1 |
| 12 | **Sniper Elite 5** | 1.355 | +35.5% | 1.048 | — | — | 1.355 | — | 1 |
| 13 | **Resident Evil Village** | 1.395 | +39.5% | 1.047 | — | 1.395 | — | — | 1 |
| 14 | **Spider-Man Miles Morales** | 1.345 | +34.5% | 1.040 | — | — | 1.345 | — | 1 |
| 15 | **Hitman 3** | 1.376 | +37.6% | 1.030 | 1.442 | 1.313 | — | — | 2 |
| 16 | **F1 22** | 1.361 | +36.1% | 1.030 | 1.647 | 1.251 | 1.224 | — | 3 |
| 17 | **Assassin's Creed Valhalla** | 1.370 | +37.0% | 1.025 | 1.333 | 1.408 | — | — | 2 |
| 18 | **The Witcher 3** | 1.348 | +34.8% | 1.012 | — | 1.348 | — | — | 1 |
| 19 | Pragmata | 1.449 | +44.9% | 1.012 | — | — | — | 1.449 | 1 |
| 20 | **DOOM Eternal** | 1.324 | +32.4% | 1.009 | — | 1.378 | 1.273 | — | 2 |
| 21 | **The Callisto Protocol** | 1.322 | +32.2% | 1.004 | 1.439 | — | 1.215 | — | 2 |
| 22 | Onimusha: Way of the Sword | 1.436 | +43.6% | 1.003 | — | — | — | 1.436 | 1 |
| 23 | **Far Cry 6** | 1.322 | +32.2% | 1.000 | 1.246 | 1.370 | 1.352 | — | 3 |
| 24 | **Halo Infinite** | 1.318 | +31.8% | 0.997 | 1.347 | 1.323 | 1.286 | — | 3 |
| 25 | Metro Exodus | 1.320 | +32.0% | 0.991 | — | 1.320 | — | — | 1 |
| 26 | **Red Dead Redemption 2** | 1.311 | +31.1% | 0.984 | — | 1.311 | — | — | 1 |
| 27 | 007 First Light | 1.405 | +40.5% | 0.981 | — | — | — | 1.405 | 1 |
| 28 | **Divinity: Original Sin 2** | 1.304 | +30.4% | 0.979 | — | 1.304 | — | — | 1 |
| 29 | **Saints Row** | 1.265 | +26.5% | 0.978 | — | — | 1.265 | — | 1 |
| 30 | **Days Gone** | 1.293 | +29.3% | 0.971 | — | 1.293 | — | — | 1 |
| 31 | **Hunt: Showdown** | 1.298 | +29.8% | 0.968 | 1.298 | — | — | — | 1 |
| 32 | Control | 1.286 | +28.6% | 0.965 | — | 1.286 | — | — | 1 |
| 33 | **Gotham Knights** | 1.239 | +23.9% | 0.958 | — | — | 1.239 | — | 1 |
| 34 | **Dying Light 2** | 1.263 | +26.3% | 0.955 | 1.171 | 1.355 | 1.269 | — | 3 |
| 35 | **Battlefield V** | 1.268 | +26.8% | 0.952 | — | 1.268 | — | — | 1 |
| 36 | Guardians of the Galaxy | 1.241 | +24.1% | 0.946 | — | 1.284 | 1.200 | — | 2 |
| 37 | **Shadow Warrior 3** | 1.224 | +22.4% | 0.946 | — | — | 1.224 | — | 1 |
| 38 | **Borderlands 3** | 1.259 | +25.9% | 0.945 | — | 1.259 | — | — | 1 |
| 39 | **The Outer Worlds** | 1.256 | +25.6% | 0.937 | 1.256 | — | — | — | 1 |
| 40 | **Horizon Zero Dawn** | 1.255 | +25.5% | 0.936 | 1.255 | — | — | — | 1 |
| 41 | Shadow of the Tomb Raider | 1.253 | +25.3% | 0.935 | 1.253 | — | — | — | 1 |
| 42 | **Forza Horizon 5** | 1.190 | +19.0% | 0.900 | 1.156 | 1.129 | 1.290 | — | 3 |
| 43 | **Ghostwire Tokyo** | 1.156 | +15.6% | 0.894 | — | — | 1.156 | — | 1 |
| 44 | Elden Ring | 1.216 | +21.6% | 0.880 | — | 1.210 | — | 1.222 | 2 |
| 45 | **Tiny Tina's Wonderlands** | 1.137 | +13.7% | 0.879 | — | — | 1.137 | — | 1 |
| 46 | **Uncharted: The Lost Legacy** | 1.105 | +10.5% | 0.854 | — | — | 1.105 | — | 1 |
| 47 | **Civilization VI** | 1.115 | +11.5% | 0.837 | — | 1.115 | — | — | 1 |
| 48 | Counter-Strike 2 | 1.142 | +14.2% | 0.797 | — | — | — | 1.142 | 1 |

**Caution on single rows.** The same game often lands in different places at different outlets: per-game rank agreement is ρ 0.52 between TechPowerUp and ComputerBase, and close to zero against GameGPU (LEDGER UD-012, UD-017). Trust a position more when several sources agree (column "Sources") and the spread between them is small (in the CSV). The most robust ends are:
* top: **Cyberpunk 2077**, high in all three launch reviews;
* bottom: **Elden Ring**, low at TechPowerUp and GameGPU, and **Counter-Strike 2**, low in every Windows source we found, including the RX 7800 XT reviews.

## What the shaders show so far

The six labelled titles we own:
* best: **Cyberpunk 2077** (+46%, 1.105 of the source average);
* worst: **Counter-Strike 2** (0.80), **Elden Ring** (0.88), **Shadow of the Tomb Raider** (0.935) and **Guardians of the Galaxy** (0.946);
* in between: Control (0.965) and Metro Exodus (0.99).

Method: every title's pipelines were replayed through RADV/ACO and each final shader parsed. That is 1,000 pipelines per title, all 22 titles, about 40,000 shaders, counting structure, instruction classes, waits, delays, registers and memory behavior ([`src/analysis/isa_structure.py`](../../../src/analysis/isa_structure.py), [`src/analysis/isa_mix.py`](../../../src/analysis/isa_mix.py)). The census of every compiled executable adds registers, occupancy, spills and stage mix.

### What the best title has and the worst lack (cyberpunk2077 vs eldenring, sottr and guardians-galaxy, the same direction in all three)

| Where | Cyberpunk 2077 | Worst titles |
|---|---|---|
| Compute shaders | **ALU-dense**: dense chains of dependent vector-ALU work (15.5 VALU-dependency hints per 100 instructions) | 11.5–14.0 |
| Compute shaders | **few scalar memory loads** (descriptors and constants): 2.2 per 100 | 4.0–5.9 per 100 |
| Compute shaders | **few waits**: 6.1 per 100, of which few on scalar memory | 7.3–10.4 per 100 |
| Compute shaders | **much more compute work, and it uses LDS** (workgroup shared memory): 9.5% of instructions in compute, 42% of compute shaders use LDS | 0.8–4% of instructions, 13–23% use LDS |
| Pixel shaders | **no export waits** | 0.16–0.28 per 100 |
| Pixel shaders | **loads consumed soon after issue**: median 16.5 instructions from load to its wait, loads batched in clauses | 28–42 instructions, fewer clauses |
| Pixel shaders | almost **no register spills** (0.1% of shaders) | Shadow of the Tomb Raider and Elden Ring spill in 7–8% |
| Vertex shaders | larger and register-heavier (median 583 instructions, 72 VGPRs), loops in about a third, transcendental math | smaller and simpler |

### What the worst titles have in common

* **Scalar- or descriptor-heavy code.** Scalar memory loads, waits on them and scalar ALU work rise together, and floating-point vector work falls. Across all 40,000 shaders these features travel together (ρ +0.5 to +0.74), so this is one property, not several (UD-016). RDNA3 doubled floating-point vector issue; it did little for this scalar path.
* **Register pressure.** Spills in Shadow of the Tomb Raider and Elden Ring; Shadow of the Tomb Raider's pixel shaders are large and latency-bound (72 VGPRs, about 1,600 instructions).
* **Work that never ran in the benchmark.** 62% of Guardians of the Galaxy's compiled code is ray tracing, which the raster benchmarks did not use. Its raster shaders are unremarkable, so its low result likely comes from outside the shaders (cache size or per-frame cost).
* **Counter-Strike 2 is the exception.** Its shaders look like Cyberpunk's on these measures, yet it is the lowest title. Its benchmarks run at very high frame rates on Windows under DX11, where a fixed per-frame driver or CPU cost dominates. On Linux/Vulkan it is only mildly low (UD-008).

### What does *not* separate best from worst

FP32 share, VOPD pairing in wave32, wave32 share, ACO's modeled latency or the "large latency-bound pixel shader" signature (UD-006/007, refuted), and the overall memory or branch mix. A formal test of 19 such features against the labels found nothing significant (UD-011).

### How far to trust this

* It is one best title against three worst: a **case contrast**, not yet a law.
* Tested on titles held out of the feature selection, the combined score does **not** predict uplift (ρ −0.18, n = 7; UD-017), and Counter-Strike 2 is a clear counterexample.
* Frame rate alone explains part of every review's ranking: high-FPS games show less uplift (UD-008).
* All counts are static (what the compiler emitted, not how often it ran), from RADV on Linux, while the reviews ran AMD's Windows driver.

The clue worth testing is that **high-uplift code is ALU-dense compute with little scalar memory traffic, and low-uplift code is scalar/descriptor-heavy and register-pressured**.

### How to test it next

* **Free:** reinstall and play *Elden Ring Nightreign*, which shares Elden Ring's engine. It should show Elden Ring's profile.
* **Purchases:** engine- or publisher-matched pairs from the top and bottom of the table (bold rows):
  * God of War / Horizon Zero Dawn;
  * Spider-Man Remastered / Uncharted;
  * A Plague Tale: Requiem / Forza Horizon 5;
  * Total War: Warhammer III / Civilization VI;
  * Deathloop / Tiny Tina's Wonderlands.

  Prediction: the first game of each pair has fewer scalar loads and waits in compute, denser VALU chains and shorter pixel-shader load-to-use distance than the second (UD-015).

## Files

* Deep explanation: [LEDGER.md](LEDGER.md): UD-013 (labels), UD-014 (best vs worst), UD-015 (purchases), UD-016 (feature clusters), UD-017 (fourth source and the out-of-sample test); earlier cases UD-001 to UD-012 cover the RX 7800 XT / RX 6800 labels and the hypotheses already ruled out.
* Spreadsheet data: [rx7900xtx_vs_rx6950xt.csv](rx7900xtx_vs_rx6950xt.csv).
* Per-source data, each row with its chart URL (local, `data/` is not in git):
  * `data/analysis/uplift/techspot_rx7900xtx_vs_rx6950xt.csv`
  * `data/analysis/uplift/tpu_rx7900xtx_vs_rx6900xt.csv`
  * `data/analysis/uplift/computerbase_rx7900xtx_review.csv`
  * `data/analysis/uplift/gamegpu_rx7900xtx.csv` (and the raw cache in `data/analysis/uplift/gamegpu_raw/`)
* Shader structure per title: `data/analysis/isa_structure/<game>.n1000.csv`
* Comparisons:
  * `data/analysis/isa_structure/best_vs_lowest.n1000.csv`
  * `data/analysis/isa_structure/feature_vs_labels.csv`
  * `data/analysis/isa_structure/feature_corr_{compute,fragment}.csv`
  * `data/analysis/isa_structure/ud014_score.csv`
* Census structure: `data/analysis/mix/census_structure.A1.1-20261009-120625.csv`
* Readers:
  * [scripts/computerbase_uplift_labels.py](../../../scripts/computerbase_uplift_labels.py)
  * [scripts/gamegpu_uplift_labels.py](../../../scripts/gamegpu_uplift_labels.py)
  * [scripts/phoronix_uplift_labels.py](../../../scripts/phoronix_uplift_labels.py)

  All take `--card/--ref` for any card pair; tests are in `tests/test_uplift_labels.py` and `tests/test_isa_structure.py`.
