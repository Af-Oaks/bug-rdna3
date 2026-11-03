# Uplift dissection — ledger of experiments and understanding

Started 2026-10-10 at the user's request: which games gained little from RDNA2 → RDNA3, and what their compiled code has that games with a good gain (Cyberpunk 2077 and similar) do not.

**Summary and spreadsheet (2026-10-10):** [RX7900XTX_UPLIFT_SUMMARY.md](RX7900XTX_UPLIFT_SUMMARY.md) ranks every reviewed game by RX 7900 XTX / RX 6950 XT uplift and summarizes the shader clues.

Every case below records the question, the evidence and its grade, the method (the code that produced the numbers), the result, and what it does **not** show. Cases are append-only; a correction is a new dated note, never an edit of the record.

## Ground rules for this ledger

* **The bench has no RDNA2 card.** RDNA2 → RDNA3 differences are never measured here; they come from published reviews and are graded:
  * **A** — review states settings **and** driver version;
  * **B** — review states settings, not the driver;
  * **C** — aggregator, settings or source unstated.
  [PREMISE](../../PREMISE.md) forbids review figures as a numerical dependent variable. Here they only **label** games (low / mid / high uplift) to choose contrasts, and every label carries its grade.
* **The cleanest comparison is RX 7800 XT vs RX 6800 XT**: both 60 CUs, similar clocks, and the 7800 XT is this bench's GPU. Per-game differences then reflect architecture and drivers, not unit counts. Reviews measured AMD's **Windows** driver; this project compiles with **RADV/ACO**. A label therefore says how the game behaved on RDNA3 hardware, not what ACO emits for it.
* **Our evidence is static.** Census statistics (`src/analysis/mix.py`) say what the compiler emitted per executable. They never say what ran, how often, or what it cost. A mix difference between groups is a hypothesis about the uplift difference, not its cause.
* Machine limits for every run: at most 15 busy threads (one free), at least 20 GB free disk.

## Case index

| Case | Question | Status |
|---|---|---|
| UD-001 | Which of our 22 titles have graded RDNA2→RDNA3 (same-CU) uplift evidence? | 13 titles labelled (A/B/C); 9 have no published data; comparator corrected to RX 6800 |
| UD-002 | Per-title instruction mix of the stock compiler (22 titles) | done |
| UD-003 | Low- vs high-uplift contrast on the mix features | done: no static feature separates |
| UD-004 | Does ISA-level class mix (FP32 vs int/transcendental/packed/LDS/sample) separate the groups? | done (first pass) |
| UD-005 | Per-title wave32 VOPD formation and register cost (experiment UD1, iteration batch) | done |
| UD-006 | Are low-uplift titles more latency-bound in ACO's model? | signature real in sottr/peak code; as an uplift explanation not supported (UD-007 check) |
| UD-007 | Per-title predictions from the fragment signature, to check against graded reviews | checked: not supported |
| UD-008 | Is frame rate a confounder of review labels? | done: yes, ρ −0.36 to −0.49 |
| UD-009 | What sets guardians-galaxy (clean low title) apart? | done: RT-dominated census, unremarkable raster code; non-shader cause likely |
| UD-010 | Does wave32 share explain low uplift? | done: not supported |
| UD-011 | Do any of 19 static features correlate with the 11 graded labels? | done: none significant (min p 0.089; 13 titles: min corrected p 0.57) |
| UD-013 | Reference comparison RX 7900 XTX vs RX 6950 XT: which titles gained most/least? | done: best cyberpunk2077 (1.106); lowest eldenring 0.908, sottr 0.935, guardians-galaxy 0.946 |
| UD-014 | Structure, instructions and correlations of best vs lowest | done: compute waits/scalar loads/VALU chains and pixel load-to-use separate them; held-out titles agree; not reproduced on 7800 XT labels |
| UD-015 | Titles to add to the corpus | done: five engine-matched high/low pairs |
| UD-017 | GameGPU 7900 XTX vs 6950 XT; does UD-014 predict held-out titles? | done: eldenring and cs2 low again; held-out ρ −0.18, not predictive yet |
| UD-016 | Which structure features travel together? | done: one axis, scalar/descriptor-heavy ↔ ALU-dense; pixel load-to-use is separate |
| UD-012 | GameGPU sweep for niche titles; cross-outlet agreement | done: +marvelrivals (mid), +onimusha (mid-low); GameGPU vs TPU ρ −0.36 |

## UD-001 — graded uplift labels

**Question.** For which corpus titles is there published RX 7800 XT vs RX 6800 XT (60 CU vs 60 CU) evidence, and how good is it?

**Evidence so far (2026-10-10):**

| Title | Evidence | Grade | Source |
|---|---|---|---|
| Shadow of the Tomb Raider (sottr) | 4K raster: RX 6800 XT "leads by a few percentage points"; 1440p RT shadows "about the same" | B (settings stated, driver not) | [GamersNexus RX 7800 XT review](https://gamersnexus.net/gpus/amd-radeon-rx-7800-xt-gpu-review-benchmarks-vs-rx-6800-xt-rtx-4070-more) |
| Cyberpunk 2077 | 7800 XT 132 vs 6800 XT 129 (top column, settings unlabeled) | C | [nanoreview comparison](https://nanoreview.net/en/gpu-compare/radeon-rx-7800-xt-vs-radeon-rx-6800-xt) |
| Counter-Strike 2 | 7800 XT 297 vs 6800 XT 285 (settings unlabeled) | C | same |
| Overall (many games) | gap under 2%, per-game range −2% to +10% for the 7800 XT | B | [Tom's Hardware RX 7800 XT review](https://www.tomshardware.com/reviews/amd-radeon-rx-7800-xt-review/7) |

TechPowerUp and TechSpot pages (which publish per-game tables with test-setup sections) refused automated access (HTTP 403); their figures need a manual read.

**Not shown.** No grade-A evidence for any corpus title yet; labels stay provisional.

**Correction (2026-10-10, later).** The ground rule "RX 7800 XT vs RX 6800 XT: both 60 CUs" is wrong. The RX 6800 XT has 72 CUs and 128 ROPs. The same-configuration RDNA2 card is the **RX 6800**: 60 CUs, 96 ROPs and 240 TMUs, like the RX 7800 XT, with 128 MB of Infinity Cache against 64 MB and 512 against 624 GB/s. Clocks differ: the RX 7800 XT's game clock is about 17% higher. On average the RX 7800 XT matches the RX 6800 XT (TechPowerUp 1440p: 100 vs 97) and is about 20% faster than the RX 6800 (100 vs 83–84 at 1080p, 1440p and 4K). From here on, labels use **RX 7800 XT / RX 6800 relative to the review's own geometric mean**, so a label says how a game moved against the average game, never an absolute uplift. The GamersNexus sottr row above ("RX 6800 XT leads by a few percentage points") compares against the 72-CU card. It is exactly the average relation, so it is **withdrawn as a low-uplift label**. The nanoreview rows (grade C) are superseded by the grade-A rows below.

**Graded labels (2026-10-10).** Sources and code:
* Three TechPowerUp reviews, read through the Wayback Machine or TechPowerUp's image CDN, one row per game at 2560×1440 (TPU custom scene, average FPS):
  * RX 7800 XT launch, 2023-09: RX 7800 XT on 23.20.01.05 press driver, RX 6800 / 6800 XT on 23.5.2 WHQL, Windows 11 22H2. Grade A.
  * RTX 4070 Super, 2024-01: all AMD cards on 23.11.1 WHQL, Windows 11 23H2. Grade A.
  * RX 9070 XT Nitro+, 2025-03: no RX 6800 in the charts, so the RDNA2 anchor is the RX 6900 XT; driver line not archived. Grade B.
* Each review has 25 games. Values are transcribed from the chart images into `data/analysis/uplift/tpu_rx7800xt_vs_rx6800xt.csv` and `tpu_2025_rx7800xt_vs_rx6900xt.csv`, each row with its chart URL.
* Phoronix Linux articles (Mesa/RADV, the stack this project studies) are parsed from their archived SVG charts by `scripts/phoronix_uplift_labels.py`, which writes `data/analysis/uplift/phoronix_<article>.csv`.

**Reliability.** On the 16 games shared by the 2023 and 2024 reviews, the per-game ratio has test-retest Spearman 0.85 (RX 6800 pair) and a median absolute difference of 1.6 percentage points (RX 6800 XT pair). A label more than about 4 points from the review mean is a real difference.

| Corpus title | 2023 (rel. to mean) | 2024 | 2025 (6900 XT anchor) | FPS-adjusted z (UD-008) | Linux (Phoronix, RADV) | Label |
|---|---:|---:|---:|---:|---|---|
| cs2 | — | **0.79** | **0.76** | −4.6, −5.5 | 2025, Mesa 25, 4K: 0.918 vs the article's 0.943 geometric mean (6800 XT pair) | **low on Windows (DX11); near average on Linux (Vulkan)**, API/driver-confounded |
| guardians-galaxy | **0.83** (4K: 0.89) | — | — | −2.8 | — | **low** (A, one review) |
| cyberpunk2077 | 1.045 | 1.067 | 1.064 | +0.3, +1.1, +1.1 | — | **high** (A) |
| eldenring | 1.041 | 1.021 | 0.987 | +0.5, +0.3, −0.4 | — | mid (drifted from high to average over patches and drivers) |
| remnant2 | — | 0.997 | — | −0.3 | — | mid (A) |
| wukong | — | — | 1.047 | −0.0 | — | mid after the FPS adjustment (raw high; B) |
| sottr | — | — | — | — | late 2023, Mesa 23.3-devel, 1080p Highest: 7800 XT / 6800 = **1.083**; the article's other games 1.069–1.158 (HITMAN 3 1.110, DiRT Rally 2.0 1.069 / 1.158) | **mid** (A, Linux, one article) |

**ComputerBase (2026-10-10).** ComputerBase publishes chart values as HTML `data-value` attributes, read exactly by `scripts/computerbase_uplift_labels.py`, with no hand transcription. Outputs: `data/analysis/uplift/computerbase_rx7800xt_review.csv` (RX 7800 XT review, 2023-09, 17 raster games, RX 6800 and RX 6800 XT) and `computerbase_helldivers2.csv` (Helldivers 2 benchmark article, 2024-05, RX 6800 XT only).
* **helldivers2 is high:** RX 7800 XT / RX 6800 XT = 1.107 at 1080p, **1.161 at 1440p** and 1.215 at 4K, against ComputerBase's suite average of 1.055 at 1440p. That is about 1.10 relative to the mean, a cross-article comparison (grade B). UD-007 had flagged helldivers2 as a borderline signature title that might be low.
* **cyberpunk2077 is average at ComputerBase:** 0.997 of the suite mean at 1440p, rank 8 of 17. TechPowerUp's scene puts it 1.045–1.067.
* **Cross-outlet agreement is moderate.** On the 10 games both outlets tested in 2023 (1440p, RX 6800 pair), Spearman 0.52 and Pearson 0.63, against 0.85 test-retest within TechPowerUp. A per-title label carries a large scene- and outlet-specific part. Only large outliers are likely robust. cyberpunk2077's label is revised to **mid-high, outlet-dependent**.
* **cs2 is low again** (`computerbase_cs2.csv`, 2023-09): RX 7800 XT / RX 6800 XT = 0.915 at 1080p, **0.864 at 1440p** and 0.964 at 4K, about 0.82 of the suite mean at 1440p. Windows cs2 is low at two outlets in three articles (TechPowerUp 2024 and 2025, ComputerBase 2023). It is the most robust low label in the corpus, but it is still Windows-only (see UD-008 for Linux).
* **wukong is high again** (`computerbase_wukong.csv`, 2024-08, with upscaling): 1.095 / **1.114** / 1.072 at 1080p / 1440p / 4K, about 1.06 of the mean. It agrees with TechPowerUp 2025 (raw 1.047) and the RX 9060 XT review (1.088). Revised label: **mid-high** (two outlets; part of it is low FPS, UD-008).

**Linux same-CU check (2026-10-10).** The archived Phoronix charts also carry the RX 6800. The extractor now uses one CDX listing per article, so archive gaps no longer drop pages. Results:
* **sottr: exactly mid.** Late 2023 (Mesa 23.3-devel, 1080p): RX 7800 XT / RX 6800 = 1.083 against the article's five-game geometric mean of 1.085 (HITMAN 3 1.110, DiRT Rally 2.0 1.069 / 1.158, Talos 1.013), i.e. 0.998 of the mean.
* **cs2: mildly low on Linux.** 2025 (Mesa 25, 4K): 1.090 against the article composite of 1.149, i.e. 0.949 of the mean. HITMAN 3 is 1.189. GTA V is 0.784, an outlier, likely its D3D translation layer.

So on RADV, cs2 is mildly low, while Windows shows 0.76–0.82. Data: `data/analysis/uplift/phoronix_1080p-linux-gaming-late-2023.csv` and `phoronix_amd-radeon-rx9070-linux.csv`, each row with its archived chart URL.

**TechPowerUp game-benchmark articles (2026-10-10, `data/analysis/uplift/tpu_game_benchmarks.csv`, grade B, transcribed from chart images):**
* **007firstlight: high.** RX 7800 XT / RX 6900 XT = 1.069 at 1440p and 1.106 at 4K, against 0.976 across TechPowerUp's 2025 suite, about 1.10 of the mean. A cross-article anchor.
* **pragmata: mid-high.** 1.011 at 1440p and 1.040 at 4K, about 1.04 of the mean.
* **wukong: high**, now on the same-CU pair. RX 7800 XT / RX 6800 = 1.260, against the ≈1.20 average.
* **cs2: low**, a fourth Windows source. RX 7800 XT / RX 6800 = 0.961, about 0.80 of the mean.
* **cyberpunk2077 (Phantom Liberty): high.** RX 7800 XT / RX 6800 XT = 1.109, against the ≈1.03 average.
* The Armored Core VI and Remnant II articles predate the RX 7800 XT, so they have no label.

**metro-ee (ComputerBase 2023, RT-only title).** Ranked within that review's 12 RT charts, RX 7800 XT / RX 6800 is 1.270, 1.224 at 1080p and 1440p (0.97–1.02 of the RT mean), and against the RX 6800 XT 0.94–0.97. Label: **mid to mid-low** (B).

**Corroboration.** TechPowerUp's ASUS RX 9060 XT Prime review (2025, RX 6800 XT pair, no RX 6800 in its charts) gives wukong 33.3 / 30.6 = 1.088 and cs2 205.3 / 260.2 = 0.789, against the usual RX 7800 XT ≈ 1.03 × RX 6800 XT. That repeats wukong's raw high and cs2's extreme low (grade B; driver line not read).

**Not shown.** The reviews ran AMD's Windows driver; only the Phoronix rows used RADV. Ten of the 22 corpus titles still have no label: peak, helldivers2, kh3, mechabellum, re6, marvelrivals, r6siege, metro-ee, armoredcore6, control, and the unreleased or small titles.

## UD-002 — per-title instruction mix

**Method.** `analysis.mix.run_mix(manifest)` over census run `A1.1/20261009-120625` (stock profile, every title), both weightings.

**Result (2026-10-10, `data/analysis/mix/A1.1-20261009-120625.csv`, 33 s).** On RADV's coarse counters the titles are similar: VALU 50–67% of instructions, almost everything compiled as wave64 (guardians-galaxy 55%, eldenring and cyberpunk2077 ~95% are the exceptions), median 48 VGPRs, occupancy rarely limited. The low-labelled sottr and the better-labelled cyberpunk2077 are nearly identical on these counters (VALU 59.7% vs 60.0%, VMEM 3.7% vs 3.6%, VGPRs 48 vs 48).

The one large difference is **ACO's own cost model**. Per instruction, sottr's distinct executables carry 13.4 cycles of modeled latency against cyberpunk2077's 7.1, and in fragment shaders 13.7 vs 5.9 (inverse throughput 1.56 vs 0.83, median VGPRs 72 vs 48). Ranked by modeled latency per instruction (distinct executables), sottr is 19th of 22, next to wukong, slaythespire2, peak and cs2; re6, marvelrivals, mechabellum, kh3 and remnant2 are the least latency-bound. → UD-006.

**Not shown.** ACO's model is the compiler's estimate, not a measured stall; a static share is not a frame-time weight.

## UD-003 — low vs high contrast

**Method.** `analysis.mix.contrast(mix, low, high)` with the labels of UD-001.

**Result.** *(pending more graded labels; with one B-graded low title the contrast is a case comparison, not a group statistic — see UD-002 and UD-004)*

**Result with the graded labels (2026-10-10).** Low: cs2 (Windows) and guardians-galaxy. High: cyberpunk2077. Mid: eldenring, remnant2, wukong, sottr. No static feature measured so far separates low from high:

| Feature (fragment, distinct executables) | cs2 (low) | guardians-galaxy (low) | cyberpunk2077 (high) | mid range (eldenring, remnant2, wukong, sottr) |
|---|---:|---:|---:|---|
| median modeled latency per instruction | 45.5 | **3.2** | 4.9 | 3.0–8.0 |
| ρ(size, latency) | −0.25 | **−0.68** | −0.20 | −0.48 to +0.55 |
| buffer/global share (ISA sample) | 0.7% | 0.1% | 0.5% | 0.6–1.7% |
| f32 VALU share (ISA sample) | 46.5% | 42.0% | 43.9% | 42.2–49.8% |
| wave32 share of VALU, distinct (`data/analysis/mix/wave_share.*.csv`) | 0.5% | 6.7% | **34.0%** | 0.0–6.7% |

The two low titles are opposites: cs2 has the most latency-bound shaders in the corpus, guardians-galaxy the least. The high title, cyberpunk2077, sits between them on every feature. **With these labels the static mix does not explain which games gained little from RDNA3.** See UD-008 to UD-010 for what does vary.

**Addendum (2026-10-10, ComputerBase labels).** The high group grows to helldivers2, wukong and cyberpunk2077. On every feature, the high titles fall between the two low titles:
* Median latency per instruction: high 3.8–4.9, low 3.2 and 45.5.
* f32 share: high 42.0–45.1%, low 42.0% and 46.5%.
* Buffer/global loads: high 0.5–0.8%, low 0.1% and 0.7%.
* ρ(size, latency): high −0.20 to +0.36, low −0.68 and −0.25.
* Compute share of instructions: high 1.8–39%, low 0.6% and 4%.

helldivers2 even has a positive size-latency correlation (+0.36), the signature's direction. The conclusion stands and is stronger for it.

## UD-004 — ISA class mix (first pass)

**Method.** `analysis.isa_mix.sample_title`: per title a seeded sample of 150 distinct pipelines (219–372 shaders) replayed through a whitelist with `RADV_DEBUG=asm` on one thread; every final-ISA instruction classified (f32 / int / transcendental / conversion / move / compare / packed16 / image / buffer / LDS / SMEM / SALU / branch / wait). Output `data/analysis/isa_mix/A1.1-20261009-120625.n150.csv`.

**Result.** f32 VALU is 34–55% of sampled instructions (re6 33.7%, slaythespire2 34.2% lowest; kh3 54.9% highest). **sottr has more f32 VALU (43.2%) than cyberpunk2077 (40.7%)**, similar integer, transcendental, image and buffer shares, slightly less SALU (11.2% vs 12.4%). The FP32 share that RDNA3 accelerates therefore does not explain sottr's low uplift.

**Not shown.** A 150-pipeline sample moves a share by a few points (cyberpunk2077 read 50.9% in a 40-pipeline test); the sample is uniform over distinct pipelines, not weighted by use.

**Fragment-shader dissection (2026-10-10).** Instruction classes of the sampled fragment shaders:

| Fragment class share | sottr | peak | cyberpunk2077 | re6 | kh3 | cs2 |
|---|---:|---:|---:|---:|---:|---:|
| buffer/global memory | **1.7%** | **1.2%** | 0.5% | 0.0% | 0.1% | 0.7% |
| integer VALU | **2.7%** | **3.2%** | 1.4% | 0.1% | 0.3% | 1.7% |
| image (texture) | 1.5% | **3.1%** | 1.8% | 1.4% | 1.4% | 1.5% |
| f32 VALU | 42.2% | 49.1% | 43.9% | 35.0% | **58.5%** | 46.5% |
| SALU | 11.5% | 9.9% | 14.4% | **22.2%** | 10.3% | 10.8% |
| instructions per shader | 1,064 | 1,088 | 604 | 721 | 528 | **2,568** |

The two latency-bound titles with the shared signature (sottr, peak) issue 3–17× more non-texture buffer/global loads in their pixel shaders than the ALU-dense titles, with 2–30× more integer VALU (address arithmetic for indexed buffer access), in shaders about twice as long. kh3, the most ALU-dense, is 58.5% f32. re6's pixel code is scalar-heavy (22% SALU). cs2's are very long (2,568 instructions per shader) without an unusual class mix, consistent with its latency coming from length and control structure rather than instruction type.

## UD-005 — wave32 pairing and its cost (experiment UD1)

**Method.** Experiment `UD1` (A = stock, B = stock-wave32), iteration batch run `UD1/20261010-133829` (bite and null passed on solcesto; 44/44 pairs; status RECORDED; stopped once by the 20 GB disk guard after 18 titles and resumed). Paired per (pipeline, stage) by `analysis.mix.wave32_effect`; output `data/analysis/mix/UD1-20261010-133829.wave32_effect.csv`.

**Result.** Wave32 moves 85–100% of executables from wave64 to wave32 in every title, and ACO then forms VOPD in 85–99% of executables, 7.9 (solcesto) to 18.6 (guardians-galaxy) VOPD instructions per 100. VALU instruction count falls 14–26%, total instructions 7–14%. The cost is general: +7 to +29 VGPRs per executable on average, fewer waves per SIMD in 81–100% of executables, no new spills. **sottr pairs more than cyberpunk2077 (13.7 vs 12.2 VOPD per 100 instructions; 98.9% vs 94.8% of executables with VOPD)**, so dual-issue exploitability of its code does not explain its low uplift either.

**Not shown.** ACO's modeled inverse throughput rises 12–42% under B, but it is a per-wave figure and wave32 needs twice the waves for the same work, so it is not comparable across wave sizes. Static code; the Windows driver measured by reviews compiles differently.

## UD-006 — latency-boundness hypothesis

**Hypothesis.** Low-uplift titles are those whose shaders are latency-bound (long dependency chains, memory waits) rather than issue-bound; RDNA3's extra FP32 issue cannot help them. Prediction: ACO-modeled latency per instruction is higher for low-uplift titles, and their modeled inverse throughput stays high under wave32/VOPD (UD-005).

**Evidence so far.** sottr (low, grade B) is among the five most latency-bound titles; cs2 (aggregator +4%, grade C) is the most latency-bound. Needs graded labels for more titles before it can be called a pattern.

**Robustness (2026-10-10).** Not an outlier effect. Per distinct fragment executable, modeled latency per instruction:

| Title | n | p25 | median | p75 | p95 | median instructions | median VGPRs |
|---|---:|---:|---:|---:|---:|---:|---:|
| sottr | 7,441 | 6.81 | **7.97** | 14.72 | 38.62 | 1,585 | 72 |
| cyberpunk2077 | 2,007 | 3.68 | **4.93** | 7.33 | 14.22 | 444 | 48 |
| re6 | 426,165 | 1.93 | 2.47 | 3.04 | 3.69 | 948 | 48 |
| cs2 | 129,711 | 29.57 | 45.46 | 58.05 | 69.57 | 2,150 | 84 |

sottr's fragment shaders are larger (3.6× the median instruction count), heavier in registers and modeled as roughly 1.6× more latency-bound per instruction at the median and 2–3× in the upper quartiles than cyberpunk2077's. Mechanism to check next: which instructions carry the modeled latency (memory loads and texture samples waiting on long dependency chains versus ALU chains).

**What carries the modeled latency (2026-10-10).** Spearman correlation of latency per instruction with code features, per distinct fragment executable:

| Feature | sottr (n = 7,441) | cyberpunk2077 (n = 2,007) |
|---|---:|---:|
| VMEM share | **0.66** | 0.44 |
| branch share | **0.57** | 0.22 |
| instruction count (size) | **0.55** | −0.20 |
| VGPRs | 0.36 | −0.19 |
| max_waves | −0.37 | −0.02 |
| SALU share | 0.15 | **0.53** |
| copy share | 0.24 | 0.42 |

In sottr the latency-bound shaders are the large, memory-heavy, branchy, register-hungry ones (top quartile median 2,115 instructions against 1,445). In cyberpunk2077 latency follows scalar work and moves, not size. Reading: sottr's pixel work is dominated by big memory-and-control-flow shaders, the kind of code where RDNA3's extra FP32 issue helps least. Still static, still one graded title; the next step is to see whether other latency-bound titles (wukong, peak, slaythespire2, cs2) share this signature, and to obtain graded labels for them.

**Does the signature recur? (2026-10-10).** Same Spearman correlations, fragment executables (sampled to 60,000 for the largest titles):

| Title | median latency/instr | median instructions | median VGPRs | ρ VMEM | ρ branch | ρ size | ρ VGPRs |
|---|---:|---:|---:|---:|---:|---:|---:|
| sottr | 7.97 | 1,585 | 72 | 0.66 | 0.57 | 0.55 | 0.36 |
| peak | 14.61 | 1,156 | 72 | 0.49 | 0.56 | 0.50 | 0.52 |
| cyberpunk2077 | 4.93 | 444 | 48 | 0.44 | 0.22 | −0.20 | −0.19 |
| re6 | 2.47 | 949 | 48 | 0.30 | −0.27 | −0.22 | −0.17 |
| marvelrivals | 3.12 | 790 | 48 | 0.09 | 0.28 | −0.32 | −0.43 |
| kh3 | 2.59 | 473 | 48 | 0.34 | 0.39 | −0.51 | −0.41 |
| cs2 | 45.49 | 2,155 | 84 | 0.27 | 0.07 | −0.25 | −0.01 |
| wukong | 3.77 | 1,004 | 60 | −0.15 | 0.65 | −0.07 | −0.19 |
| slaythespire2 | 8.21 | 149 | 24 | 0.48 | 0.09 | −0.13 | 0.06 |

**Candidate signature (H-UD6a).** In sottr and peak, the larger, more memory- and branch-heavy, more register-hungry a pixel shader is, the more latency-bound it is (all four correlations positive, median 72 VGPRs). In the least latency-bound titles (re6, marvelrivals, kh3, cyberpunk2077) larger shaders are *less* latency-bound per instruction: they are ALU-dense. cs2 is latency-bound everywhere for reasons these features do not capture, and wukong's latency is not in its fragment shaders. Prediction to test once graded labels exist: titles with the sottr/peak signature show low RDNA2→RDNA3 uplift; ALU-dense titles show more.

## UD-007 — per-title predictions

**Method.** Fragment executables of the census (distinct, sampled to 60,000 for the largest titles) and the ISA sample of UD-004. *Signature* = modeled latency per instruction rises with shader size (Spearman ρ > 0.2) **and** buffer/global loads ≥ 1% of pixel-shader instructions. *ALU-dense* = latency falls with size (ρ < −0.15) **and** f32 VALU ≥ 45%. Table: `data/analysis/mix/fragment_signature.csv`.

**Result.** Signature: **sottr** (ρ 0.55, 1.7% buffer loads, 72 VGPRs) and **peak** (ρ 0.50, 1.2%, 72 VGPRs); borderline **helldivers2** (ρ 0.36, 0.8%). ALU-dense: **kh3** (ρ −0.51, 58.5% f32), **mechabellum** (−0.78, 47.8%), **remnant2** (−0.48, 45.2%), **eldenring** (−0.21, 49.8%), and cs2 (−0.25, 46.5%, but latency-bound everywhere, so treated separately). The rest sit between.

**Predictions to test** when graded RX 7800 XT vs RX 6800 XT results exist: sottr and peak (and possibly helldivers2) show the lowest RDNA2→RDNA3 uplift of the corpus; kh3, mechabellum, remnant2 and eldenring show more than the corpus median. Agreement would support H-UD6a; a high-uplift sottr/peak or a low-uplift ALU-dense title would refute it as the explanation.

**Check (2026-10-10, labels of UD-001 with the RX 6800 pair).**

| Prediction | Outcome |
|---|---|
| sottr lowest | **not supported**: Linux/RADV same-CU ratio 1.083, inside the article's game range (1.069–1.158); the earlier "low" came from the wrong comparator (UD-001 correction) |
| peak, helldivers2 low | untested (no review covers them) |
| eldenring above median | **not supported after adjustment**: above the review mean in 2023 and 2024 (+4.1%, +2.1%), below it in 2025 (−1.3%), about 0 after the FPS adjustment |
| remnant2 above median | **not supported**: 0.997 of the review mean |
| kh3, mechabellum above median | untested |
| cs2 special | low on Windows (DX11), near average on Linux (Vulkan); see UD-008 |
| (implied) a low title carries the signature | **refuted as a general rule**: guardians-galaxy is low and is the *least* latency-bound title, with ρ(size, latency) = −0.68 |

**Added (2026-10-10, ComputerBase).** helldivers2, the borderline signature title, is **high** (about 1.10 of the mean at 1440p, UD-001). That is the opposite of the "possibly low" prediction.

**Verdict.** H-UD6a, the latency signature as the explanation of low uplift, is **not supported** by the graded evidence. The signature is a real property of sottr's and peak's compiled code (UD-006). But sottr is not low-uplift once compared against the right card, and the one clean low title (guardians-galaxy) has the opposite profile.

## UD-008 — frame rate as a confounder of review labels

**Question.** Do review labels carry a per-frame fixed cost (CPU, driver, front-end) that no shader feature can explain?

**Method.** Within each TechPowerUp review, rank correlation between the RX 7800 XT's FPS and the game's ratio, with a 4,000-draw permutation test, then a log-log fit of ratio against FPS that excludes cs2 so the outlier does not set the slope. Residuals are expressed as z. Output `data/analysis/uplift/tpu_fps_adjusted.csv`.

**Result.** The ratio falls with frame rate in all three reviews: ρ = −0.36 (2023, p = 0.08), −0.47 (2024, p = 0.02), −0.49 (2025, p = 0.02); without cs2, −0.36, −0.41, −0.42. Games running 200–300 FPS (DOOM Eternal, Battlefield V, Witcher 3, cs2) sit low; 60–100 FPS games (Alan Wake 2, Starfield, Cyberpunk 2077) sit high. After the adjustment only cs2 (z −4.6, −5.5) and guardians-galaxy (z −2.8) remain strong outliers. eldenring, remnant2 and wukong move to about 0.

**cs2.** The Windows label is the corpus's most extreme (0.76–0.79 of the review mean, z ≈ −5), but on Linux with Vulkan (Phoronix, Mesa 25, 4K) cs2 is 0.918 against the article's 0.943 geometric mean: slightly low, not extreme. TechPowerUp runs cs2 on Windows, by default under DX11. The low Windows label is therefore at least partly a driver-path or API effect. The corpus captured cs2's **Vulkan** pipelines, so its shader statistics are not what ran in the Windows label.

**Not shown.** FPS is a proxy, not a measurement of CPU or driver time. The slope is shallow (−0.03 to −0.08 per log-FPS), so it explains part of the spread, not all of it.

## UD-009 — guardians-galaxy dissection

**Question.** What sets the only clean low-uplift title apart?

**Method.** Per-stage instruction share and wave size from the census (`data/analysis/mix/stage_mix.A1.1-20261009-120625.csv`), plus the resolution behavior in the 2023 review.

**Result.**
* **62% of guardians-galaxy's compiled instructions are ray-tracing pipelines:** raygen 33.2% and closest-hit 29.0%, all wave32 on RADV. That is why it shows a 55% wave32 executable share (UD-002). Its raster code is 13.8% fragment, 19.8% vertex and 4.0% compute.
* TechPowerUp's labels are raster runs, so the RT pipelines the game compiles at load very likely never ran in the measured scene. This is a direct case of compile-time prevalence ≠ runtime cost.
* Its raster shaders are unremarkable: the lowest modeled latency per instruction of the corpus, almost no buffer loads, ALU-dense (ρ size/latency −0.68).
* Its deficit narrows with resolution: 0.83 of the review mean at 1440p, 0.89 at 4K. Meanwhile the review-wide RX 7800 XT / RX 6800 ratio is flat across resolutions (≈1.19–1.20).

**Reading.** Nothing in the shaders that ran explains the deficit. Two candidates are hardware or system effects outside this project's static scope:
1. Infinity Cache capacity. The RX 6800 has 128 MB against 64 MB, which matters most when a 1440p working set fits in 128 MB but not in 64.
2. A per-frame fixed cost (UD-008).

The narrowing at 4K is consistent with both and decides neither.

**Not shown.** One review, one scene. Without a profiler on both cards, cache residency cannot be measured here.

## UD-010 — wave32 share as an explanation

**Hypothesis.** RDNA3 doubles FP32 issue for wave64 automatically but for wave32 only through VOPD pairs, so titles with more wave32 work gain less.

**Result (2026-10-10, `data/analysis/mix/wave_share.A1.1-20261009-120625.csv`).** **Not supported.** cyberpunk2077, the high title, has the highest wave32 share of distinct VALU work (34%, from its RT pipelines). guardians-galaxy's wave32 work is also RT (UD-009). RADV's wave choice is also not the Windows driver's, so this feature could at best explain RADV behavior.

## UD-011 — formal label × feature test (11 titles)

**Method.** Each labelled title gets one score, its ratio relative to the review mean, averaged over sources (UD-001):

| Title | Score |
|---|---:|
| cs2 (Windows) | 0.79 |
| cs2 (Linux) | 0.95 |
| guardians-galaxy | 0.83 |
| metro-ee | 0.98 |
| sottr, remnant2 | 1.00 |
| eldenring | 1.02 |
| cyberpunk2077, pragmata | 1.04 |
| wukong | 1.05 |
| helldivers2, 007firstlight | 1.10 |

The scores are Spearman-correlated with 19 static features: fragment signature, ISA mix, wave32 share, stage shares, UD1 VOPD and VGPR cost, and coarse RADV shares. Each correlation gets a 5,000-draw permutation p-value and a Bonferroni correction. The run is repeated with cs2's Linux score. Output `data/analysis/uplift/label_feature_correlation.csv`.

**Result.**
* **No feature is significant**, under either cs2 score. The smallest uncorrected p is 0.089 (Bonferroni: 1.0 for all).
* The largest correlations point *against* the hypotheses: ρ(size, latency) +0.53 / +0.55 (the H-UD6a signature leans toward higher uplift, not lower), f32 VALU share −0.52 / −0.47 (FP32-heavier code leans toward lower uplift), VALU share +0.45.
* Wave32 share, VOPD pairing, modeled latency, memory and branch shares are all |ρ| ≤ 0.16.

**Not shown.** With n = 11 the test detects only |ρ| ≳ 0.6. It can rule out a strong static driver, not a weak one. Labels mix outlets and Windows/Linux (UD-001 reliability).

**Addendum (2026-10-10, 13 titles with UD-012).** Adding marvelrivals (1.01) and onimusha (0.94) gives ρ(size, latency) = +0.61 (cs2 at its Linux score) or +0.58 (Windows score), uncorrected p 0.03 / 0.04, Bonferroni-corrected 0.57 / 0.84. It is still not significant, and still in the direction *opposite* to H-UD6a: the signature leans toward higher uplift. Output `data/analysis/uplift/label_feature_correlation_13.csv`.

## UD-012 — GameGPU sweep (niche titles)

**Method.** `scripts/gamegpu_uplift_labels.py` reads GameGPU's per-game charts from the JSON endpoint the article pages themselves call, so values are exact. GameGPU refuses Python's urllib client but serves curl; requests are spaced by one second. Steps:
1. Crawl the five game categories of GameGPU's test index (698 articles).
2. Keep the 447 GPU-benchmark articles; 446 parsed, 1 skipped.
3. Keep articles with native (no-upscaler) RX 7800 XT and RX 6800 results at 1440p: **106 articles**.

Ratios are relative to GameGPU's own geometric mean of 1.230 (p10 0.921 of the mean, p90 1.074). Outputs: `data/analysis/uplift/gamegpu_all.csv` (every resolution and preset) and `gamegpu_1440p_rel.csv`.

**Result.**

| Title | GameGPU ratio (rel. to mean) | Note |
|---|---:|---|
| marvelrivals | 1.245 (**1.013**) | **new label: mid** |
| onimusha | 1.158 (**0.942**) | **new label: mid-low**, near GameGPU's bottom decile |
| pragmata | 1.258 (1.023) | agrees with TechPowerUp (mid-high) |
| 007firstlight | 1.226 (0.997) | average here, high at TechPowerUp (about 1.10) |

The other corpus titles have no GameGPU test with a native RX 7800 XT / RX 6800 pair.

**Cross-outlet agreement is absent.** On 13 games matched between GameGPU and the TechPowerUp reviews (title matching is approximate), Spearman is −0.36. Together with TechPowerUp vs ComputerBase (0.52) and TechPowerUp test-retest (0.85), this says a per-game RDNA2→RDNA3 label is largely a property of the outlet's test scene and settings, not of the game. Only effects far outside the spread, like cs2 on Windows, are game-level facts. The two GameGPU labels are therefore weak (grade C in effect).

## UD-013 — the reference comparison: RX 7900 XTX vs RX 6950 XT (user's framing, 2026-10-10)

**Question (user, 2026-10-10).** Which games gained the most and the least from RDNA2 → RDNA3 in the launch comparisons? The reference is the RX 7900 XTX against the RX 6950 XT, measured against AMD's announced "up to 1.7× in selected 4K titles" (Cyberpunk 2077 was the 1.7× showcase; reviews measured about +43–55%). Then: what are those titles' shaders made of, and how are they organized?

**Sources** (each ratio is relative to that review's own geometric mean):
* **TechPowerUp** RX 7900 XTX review, 2022-12, 25 games, 4K. No RX 6950 XT in its charts, so the anchor is the RX 6900 XT. Transcribed from chart images. File `data/analysis/uplift/tpu_rx7900xtx_vs_rx6900xt.csv`; geometric mean 1.471.
* **ComputerBase** RX 7900 XTX/XT review, 2022-12, 23 raster and 14 RT games. The anchor is the XFX RX 6900 XT Black, a near-6950-class card. Exact `data-value`s, read by `scripts/computerbase_uplift_labels.py --card ... --ref ...`. File `computerbase_rx7900xtx_review.csv`; raster geometric mean 1.353.
* **TechSpot** RX 7900 XTX review, 2022-12, 16 games, 4K, with the real **RX 6950 XT**. Transcribed from archived WebP charts. File `techspot_rx7900xtx_vs_rx6950xt.csv`; geometric mean 1.340, matching its published +35%.

All games merged: `rx7900xtx_all_games.csv`. Corpus titles: `rx7900xtx_corpus_labels.csv`.

| Corpus title | TPU | ComputerBase | TechSpot | Mean | Label |
|---|---:|---:|---:|---:|---|
| **cyberpunk2077** | 1.108 | 1.143 | 1.066 | **1.106** | **best** (high in all three) |
| metro-ee | 0.990 | (RT 1.009) | — | 0.990 | mid |
| control | 0.965 | — | — | 0.965 | mid-low |
| **guardians-galaxy** | 0.964 | 0.928 | — | **0.946** | **low** |
| **sottr** | — | — | 0.935 | **0.935** | **low** |
| **eldenring** | 0.908 | — | — | **0.908** | **lowest** |

Outside the corpus, the extremes are:
* High: Total War: Warhammer III 1.196, A Plague Tale: Requiem 1.136, Spider-Man Remastered 1.101, God of War 1.092 (two sources agree), CoD MWII 1.076, Deathloop 1.071, Watch Dogs: Legion 1.069.
* Low: Civilization VI 0.837, Uncharted 0.855, Tiny Tina's Wonderlands 0.879, Ghostwire Tokyo 0.893, Forza Horizon 5 0.902 (two of three sources low), Horizon Zero Dawn 0.936, The Outer Worlds 0.937.
* Inconsistent across sources: F1 22 (TechSpot's chart is RT), Dying Light 2, Far Cry 6, Callisto Protocol.

## UD-014 — what the best and the lowest titles are made of (structure, instructions, correlations)

**Method.** `analysis.isa_structure` (new, tests `tests/test_isa_structure.py`) parses every shader of a `RADV_DEBUG=asm` replay. Per shader it records:
* blocks, branches, loops, divergence (`execz`, exec writes);
* `s_waitcnt` by counter, `vmcnt(0)` drains, `s_clause`, `s_delay_alu` by dependency kind;
* VMEM/SMEM loads, interpolation, lane moves, DPP, VOPD, exports;
* every `isa_mix` class;
* the load-to-use distance.

All are counted and given as densities per 100 instructions. Sample: **1,000 pipelines per title, all 22 titles**, 1,186–2,469 shaders each, replayed single-threaded, seven titles at a time. Output `data/analysis/isa_structure/<game>.n1000.csv`. A 150-pipeline pilot gave the same signals.

Census-level structure over every compiled executable (pipelines, reuse, stage mix, registers, occupancy, spills, LDS, RT share) is in `data/analysis/mix/census_structure.A1.1-20261009-120625.csv`.

**Best vs lowest.** cyberpunk2077 against each of eldenring, sottr and guardians-galaxy, per stage, with Cliff's delta. A feature is kept only when all three deltas have the same sign with |δ| > 0.2 (`best_vs_lowest.n1000.csv`):

| Stage | What cyberpunk2077 has that all three lowest titles lack | Values (best vs lowest) |
|---|---|---|
| fragment | **no export waits** | 0 vs 0.16–0.28 per 100 |
| fragment | **shorter load-to-use distance**: loads consumed soon, latency left to the hardware and the wave scheduler | median 16.5 vs 28–42 instructions |
| fragment | more `s_clause` (loads batched) | 1.9 vs 1.4–1.6 per 100 |
| fragment | more conversions (`v_cvt`) | 2.0 vs 0.6–1.2 per 100 |
| compute | **about half the scalar memory loads** (descriptors and constants) | 2.2 vs 4.0–5.9 per 100 |
| compute | **fewer waits**, especially on scalar memory (lgkmcnt) | 6.1 vs 7.3–10.4 per 100 |
| compute | **more VALU-dependency delay hints**: denser dependent vector-ALU chains | 15.5 vs 11.5–14.0 per 100 |
| compute | less SALU | 8.3 vs 9.6–13.3 per 100 |
| vertex | loops in about a third of shaders, more transcendentals, image reads, fewer full `vmcnt(0)` drains | |

**Census contrasts:**
* cyberpunk2077 has the most compute work of the six (1,560 distinct compute executables; 9.5% of instructions; 42% use LDS, against 13–23% for the lowest titles).
* Its vertex shaders are larger and register-heavier (median 583 instructions, 72 VGPRs).
* sottr and eldenring spill registers in 7–8% of their pixel shaders; cyberpunk2077 in 0.1%.
* guardians-galaxy's census is 62% ray tracing (UD-009).

**Does it generalize?** Spearman across the six RX 7900 XTX-labelled titles, 3,000-draw permutation (`feature_vs_labels.csv`):

| Feature | ρ | p |
|---|---:|---:|
| compute waits per 100 | −0.94 | 0.02 |
| compute lgkmcnt waits | −0.94 | 0.015 |
| fragment export waits | −0.89 | 0.03 |
| compute combined delay hints | +0.89 | 0.03 |
| compute scalar loads | −0.83 | 0.06 |

These are **inflated by selection**: the features were chosen on four of the six titles. The two titles held out of the selection fall where predicted. control (0.965) has 7.1 compute waits per 100, between the lowest titles (7.6–8.9) and cyberpunk2077 (6.5). metro-ee (0.990) has 6.3.

On the independent RX 7800 XT label set (13 titles, UD-011/012) none of these hold. The only feature with p < 0.05 is fragment conversion share, ρ +0.56, p 0.044, uncorrected over 22 features.

**Reading (hypothesis, not a measured cause).** The best title's code is ALU-dense: long dependent vector-ALU chains and LDS-using compute, with little scalar memory traffic and few waits. That is the work RDNA3's doubled FP32 issue and larger register file speed up. The lowest titles spend proportionally more on scalar loads, waits and spills, which RDNA3 did not accelerate. The pixel-shader result points the same way: cyberpunk2077's pixel shaders hide little latency in code and rely on the hardware, which RDNA3's bigger caches and bandwidth help.

**Not shown.** One best title against three low titles is a case contrast, not a population law. It is static code, not execution weight, and RADV's compiler, not the Windows driver the reviews ran. The independent 7800 XT labels do not reproduce it (UD-012: per-game labels transfer poorly between outlets). The test it needs is more titles at both extremes of the RX 7900 XTX comparison (UD-015).

## UD-015 — titles to add to the corpus (to test UD-014 out of sample)

Chosen from `rx7900xtx_all_games.csv`. The criteria:
* extreme uplift, preferring titles where two sources agree;
* not in the corpus;
* playable on Linux through Proton (no kernel anti-cheat), so Fossilize can capture them.

Engine-matched pairs are listed together, because they control for engine and isolate content. Check ProtonDB before buying.

| Priority | High-uplift title | Rel. uplift (sources) | Low-uplift title | Rel. uplift (sources) | Why this pair |
|---|---|---|---|---|---|
| 1 | **God of War (2018)** | 1.092 (TPU 1.089, CB 1.095) | **Horizon Zero Dawn** | 0.936 (TechSpot) | Sony PC ports, both strong on Proton |
| 2 | **Spider-Man Remastered** | 1.101 (CB) | **Uncharted: Legacy of Thieves** | 0.855 (CB) | Sony ports (Nixxes / Iron Galaxy), same outlet |
| 3 | **A Plague Tale: Requiem** | 1.136 (CB) | **Forza Horizon 5** | 0.902 (TPU 0.848, TS 0.863, CB 0.997) | strongest single high vs the most-replicated low |
| 4 | **Total War: Warhammer III** | 1.196 (TPU) | **Civilization VI** | 0.837 (TPU) | strategy pair, same outlet, the two extremes of TechPowerUp's suite |
| 5 | **Deathloop** | 1.071 (TPU, CB) | **Tiny Tina's Wonderlands** / **Ghostwire Tokyo** | 0.879 / 0.893 (CB) | Ghostwire and Tiny Tina's are both UE4 lows; Deathloop is idTech-derived |
| — | Watch Dogs: Legion | 1.069 (TPU 1.120, TS 1.017) | Borderlands 3 | 0.945 (TPU) | optional: AMD's own 1.5× showcase, and Tiny Tina's sibling |

Avoid CoD MWII/Vanguard and Rainbow Six Extraction: high uplift, but kernel anti-cheat blocks Linux capture.

**Prediction to test with them.** The high-uplift titles should show fewer compute waits and scalar loads per 100 instructions, denser VALU dependency chains, and shorter pixel-shader load-to-use distance than the low-uplift ones.

**Installed games checked first (2026-10-10).** All four Steam libraries were scanned for games outside the corpus that could test UD-014 without a purchase:
* **Fossilize cache but no RX 7900 XTX vs RX 6950 XT label in any source:** Dark Souls II, Factorio and Terraforming Mars.
* **No cache:** PUBG and Digimon Story.
* **Folder under `common/` with no Steam manifest** (not currently installed, so no captured pipelines):
  * Elden Ring Nightreign (same engine as low-uplift eldenring);
  * MechaBREAK (GameGPU 1.460, mid);
  * Resident Evil Requiem (GameGPU 1.420, mid);
  * Battlefield 1 and 2042.

None is usable today. Reinstalling and playing **Elden Ring Nightreign** would give an engine-matched check of eldenring's low profile at no cost. MechaBREAK and RE Requiem would add mid-uplift points.

## UD-016 — which features travel together (shader-level correlations, all 22 titles)

**Method.** Spearman correlations between 18 structure features over every sampled shader of all 22 titles: 1,577 compute and 19,106 fragment shaders (n=1000 sample). Outputs `data/analysis/isa_structure/feature_corr_{compute,fragment}.csv`.

**Result: two recurring structural patterns.**
1. **Scalar or descriptor-heavy.** Scalar memory loads, scalar-memory waits (lgkmcnt) and SALU rise together:
   * compute: ρ +0.64 (loads–waits), +0.50 (waits–SALU), +0.42 (loads–SALU);
   * fragment: ρ +0.74, +0.58, +0.53.

   The same shaders have less f32 VALU (ρ −0.60 compute, −0.64 fragment) and shorter basic blocks. This is the profile on which the lowest titles' compute shaders sit above cyberpunk2077 (UD-014).
2. **ALU-dense.** f32 VALU rises with VALU-dependency delay hints (ρ +0.49 compute), longer shaders (+0.54 fragment) and longer basic blocks (+0.45 fragment).

The compute contrast of UD-014 (fewer scalar loads and waits, more VALU chains) is therefore **one axis, scalar-heavy ↔ ALU-dense**, not several independent findings.

**A nuance.** In fragment shaders the ALU-dense pattern goes with a *longer* load-to-use distance (ρ +0.49). cyberpunk2077's short pixel-shader distance (UD-014) therefore does not follow from ALU density; it is a separate property (loads batched in clauses and consumed soon) and should be tested separately.

**Not shown.** Within-shader co-occurrence across titles, not cause. Static counts.

## UD-017 — a fourth source for the reference comparison, and the out-of-sample test of UD-014

**GameGPU, RX 7900 XTX vs RX 6950 XT.** The GameGPU sweep (UD-012) was re-run for this card pair. `scripts/gamegpu_uplift_labels.py --card --ref --raw-dir` now caches every raw response under `data/analysis/uplift/gamegpu_raw/` (62 MB), so other card pairs need no further requests. 446 of 447 articles parsed; 158 have native results for both cards at 4K, with a geometric mean of 1.432. Files: `gamegpu_rx7900xtx.csv` and `gamegpu_rx7900xtx_4k_rel.csv`.

| Corpus title | GameGPU 4K ratio (rel. to mean) | With the launch reviews |
|---|---:|---|
| eldenring | 1.222 (**0.854**) | **low again** (TechPowerUp 0.908): robust low |
| cs2 | 1.050 / 1.242 (**0.733 / 0.868**) | low, like its Windows 7800 XT labels |
| marvelrivals | 1.528 (1.067) | mid-high |
| pragmata | 1.449 (1.012) | mid |
| onimusha | 1.436 (1.003) | mid |
| 007firstlight | 1.405 (0.982) | mid |

GameGPU's per-game ranks again barely agree with the launch reviews: ρ 0.03 on 15 approximately matched games. GameGPU tests later patches and drivers. Extended labels: `rx7900xtx_corpus_labels_extended.csv`.

Other routes checked:
* **Phoronix**'s RX 7900 XTX Linux review embeds OpenBenchmarking charts. Only the embed script was archived, not the SVG, and OpenBenchmarking answers 403, so the data is unreachable. `scripts/phoronix_uplift_labels.py` now follows such embeds anyway, for articles where the SVG was archived.
* **TechPowerUp**'s RTX 4070 Ti review reuses the RX 7900 XTX review's figures (cyberpunk2077 60.8 / 37.3 fps), so it is not an independent re-test.

**Out-of-sample test of UD-014.** Five UD-014 features are combined into one score (`data/analysis/isa_structure/ud014_score.csv`): compute waits, compute scalar loads, compute VALU-dependency hints, fragment export waits and fragment load-to-use distance, z-scored and signed toward cyberpunk2077. Spearman against the 11 extended RX 7900 XTX labels, 5,000-draw permutation:

| Set | n | ρ | p |
|---|---:|---:|---:|
| all labelled titles | 11 | +0.38 | 0.23 |
| held out of the feature selection | 7 | **−0.18** | 0.70 |
| all except cs2 | 10 | +0.84 | 0.004 |
| held out, except cs2 | 6 | +0.32 | 0.56 |

**Verdict.** The UD-014 pattern describes how cyberpunk2077 differs from eldenring, sottr and guardians-galaxy. **It does not yet predict other titles.** The held-out correlation is null, and the significant +0.84 comes from the selection titles themselves.

cs2 is the clearest counterexample. Its shaders score as cyberpunk-like (+0.74), yet it is low in every Windows source. That fits UD-008: cs2's low label comes from very high frame rates under DX11 on Windows, a cost outside the shaders.

The shader-level reading of UD-014/016 stays a hypothesis for engine-matched titles. The UD-015 purchases are the proper test.

## Synthesis (2026-10-10)

1. **What the evidence supports.** On the RX 7800 XT vs RX 6800 pair (60 CU each), the average game gained about 20%. Per-game variation reproduces within one outlet (test-retest ρ 0.85) but only moderately across outlets (ρ 0.52), and part of it tracks frame rate (UD-008). Labelled corpus titles:
   * Low: cs2 on Windows (two outlets, four articles; 0.95 on Linux/RADV) and guardians-galaxy (one outlet).
   * High: helldivers2, wukong and 007firstlight.
   * Mid-high: cyberpunk2077 (outlet-dependent) and pragmata.
   * Mid: eldenring, remnant2, sottr (exactly mid on Linux) and metro-ee.
   * Mid / mid-low on GameGPU only (weak): marvelrivals and onimusha (UD-012).
   * A formal test of 19 static features against these labels (11, then 13 titles) finds nothing significant after correction (UD-011). The strongest correlation runs opposite to H-UD6a.
   * Per-game labels barely transfer between outlets (ρ 0.52 and −0.36), so only far outliers are game-level facts (UD-012).
2. **What it does not support.** None of the static code features measured on the corpus separates the low titles from the high one: FP32 share, VOPD pairability, latency signature, memory and branch mix, wave32 share. The latency-signature hypothesis (H-UD6a) fails its prediction for sottr and is contradicted by guardians-galaxy.
3. **Why, most plausibly.** The review labels are dominated by effects outside the compiled shaders: frame-rate-linked fixed costs, the Windows API and driver path (cs2), and possibly cache capacity (guardians-galaxy). Static RADV statistics cannot see these. This bounds what this project's static method can claim about review-level uplift, and it argues for measuring the RDNA3 effect on our own bench (RADV, same shaders) rather than inferring it from Windows reviews.

## Open requests

* **Graded labels (UD-001).** TechPowerUp, TechSpot and PC Games Hardware refuse automated access (HTTP 403). A manual read of per-game RX 7800 XT vs RX 6800 XT results (with the test-setup driver line) for any corpus title would turn provisional labels into grade-A ones.
* **Update (2026-10-10).** TechPowerUp's pages and image CDN (`tpucdn.com`) can be read through the Wayback Machine, and the CDN also answers directly. Phoronix charts are archived as SVG. Remaining gaps:
  * Labels for peak, helldivers2, kh3, mechabellum, r6siege, metro-ee, armoredcore6, control, marvelrivals and re6. A per-game read of a review covering them, with the RX 6800 in the chart, would close them.
  * Ideally a Linux/RADV article covering them, since only Linux rows test the driver this project compiles with.
  * A profiler run on an RDNA2 card (RX 6800) and on this bench, same title and scene, would separate cache capacity from fixed cost for guardians-galaxy (UD-009). That needs hardware this bench does not have.
* **Label search status (2026-10-10).** Sources searched for the 11 unlabelled titles, none with both an RDNA3 card and an RDNA2 reference:
  * TechPowerUp: reviews 2023/2024/2025, RX 9060 XT review, game-benchmark index from Wayback CDX.
  * ComputerBase: RX 7800 XT review and game-test URLs.
  * Phoronix: six Linux GPU articles.
  * TechSpot: launch review, 8 games.
  * PCGH: 403, and the archived Siege test is from 2015.

  | Title | Why there is no label |
  |---|---|
  | armoredcore6 | TechPowerUp's article predates the RX 7800 XT; no ComputerBase article found |
  | marvelrivals, onimusha, kh3, peak, mechabellum, solcesto, slaythespire2 | No review with an RDNA3 card and an RDNA2 reference found |
  | r6siege, control, re6 | Only reviews older than RDNA3 |

  Closing these needs either a manual read of PCGH/TechSpot pages or a measurement on hardware.
* **Phoronix sweep complete (2026-10-10).** Six Linux articles were fetched in full through the CDX page listing. Two carry an RDNA2 reference next to the RX 7800 XT: late-2023 1080p, 16 charts, and RX 9070 launch, 18 charts, both merged into `data/analysis/uplift/`. The other four list no RX 6800, 6800 XT or 6900 XT in their charts, so they cannot give a label: RX 7800 XT / 7700 XT launch (checked chart by chart: F1 22 lists only RDNA3 and NVIDIA cards), RX 7900 GRE, RX 9060 XT and RX 9070 GRE. Every label value cited in this ledger is stored in a CSV under `data/analysis/uplift/` with its source URL:
  * 007firstlight and pragmata: `tpu_game_benchmarks.csv`;
  * metro-ee: `computerbase_rx7800xt_review.csv`.
* **Exhaustion (2026-10-10, after UD-012).** Every reachable source has now been swept: TechPowerUp, ComputerBase, Phoronix, GameGPU (446 articles) and TechSpot's archive. Nine corpus titles have **no published RDNA3-vs-RDNA2 measurement anywhere reachable**: armoredcore6, kh3, peak, mechabellum, solcesto, slaythespire2, r6siege, control and re6. PC Games Hardware and TechSpot refuse even browser-header requests (bot protection, not circumvented). Given the cross-outlet disagreement (UD-012), more review labels would add little. The productive next step is a measurement on hardware this project controls.
* **Last sources checked (2026-10-10).**
  * Notebookcheck answers 403, the same bot protection as PCGH and TechSpot. None of these was circumvented.
  * DropReference answers, and lists Rainbow Six Siege, but its page states the figures are "Estimated frames per second". These are model estimates, not measurements, so they are **rejected as labels**: using them would present a model's output as evidence.
  * A hardware measurement of the RDNA2 side is impossible on this bench, which has no RDNA2 card (ground rule).

  The nine unlabelled titles therefore stay unlabelled. Within RDNA3, this bench already covers the static side (UD1 wave32/VOPD, UD-005) and the FP32 dual-issue instrument (MB-001).
* **Hardware-measurement check (2026-10-10).** Tested rather than assumed:
  * The only GPU is the RX 7800 XT (`lspci`: one Navi 32 controller).
  * No frame captures exist on any disk: no `.gfxr`, `.rdc`, `.dxvktrace` or `.apitrace` under `/` or `/mnt`.
  * No capture-replay tool is installed (`gfxrecon-replay`, `renderdoccmd`).

  The corpus holds pipeline caches, which compile shaders but contain no frames to execute. A per-title runtime measurement therefore needs two things the user must provide: captures of each game's scene (recorded while playing the game) and an RDNA2 card for the other side of the comparison. Neither can be produced from this session.
