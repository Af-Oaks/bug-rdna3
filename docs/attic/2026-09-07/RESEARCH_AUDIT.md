# Research consolidation audit — 2026-09-07

This is the historical audit behind the nine active documents in [docs](../../). Start current work in [currentResearch](../../currentResearch.md). The original proposal, reports and bibliography are preserved unchanged; archived content is historical, not automatically false.

## Scope and evidence standard

The review used proposal v5, the 15 former top-level research documents, prior attic material, local compiler/instrument source, recorded results, primary papers, vendor manuals and bibliographic records. It checked the central claims that determine the thesis direction and assigned other routes to a gated backlog. It is **not** a claim that every full paper, every historical number or every line of the old reports has been independently reproduced.

“Section read,” “abstract read” and “record verified” have different meanings; the active [bibliography](../../BIBLIOGRAPHY.md) names the level for each entry. Identifier resolution alone cannot validate empirical annotations. No new GPU experiment, compiler rebuild or game benchmark was run. The proposed research direction remains a recommendation; its performance hypothesis is unmeasured.

## Preservation and document ownership

[preservation-manifest.json](preservation-manifest.json) records SHA-256, byte count and old/new path for **38 original docs files**, plus **six operational snapshots** taken before their scoped updates. Original documents were moved, not deleted. Prior attic files are under `previous-attic/`; all proposal revisions and build artifacts remain under `preprojeto/`. Existing unrelated working-tree changes were retained.

| Original document | Current owner / disposition |
|---|---|
| PREMISE.md | PREMISE: motivation, source-supported framing, limits and v5 corrections |
| ARM1_CORPUS.md | ARM1: production corpus, three profiles, coverage and measured-evidence boundary |
| ARM2_COMPILER.md | ARM2: controlled compute experiment, then one mechanism follow-up |
| METHODOLOGY.md | METHODOLOGY: protocol, correctness and inference |
| RESEARCH_GUIDELINES.md | METHODOLOGY: binding evidence/provenance and maintenance rules |
| METRICS_CATALOG.md | METRICS: units, denominators, formulas and instrument limitations |
| GLOSSARY.md | GLOSSARY: current vocabulary with explanations |
| BIBLIOGRAPHY.md | BIBLIOGRAPHY: 19 scoped entries; remaining leads preserved here and in the backlog |
| STATE_OF_THE_ART.md | PREMISE/METRICS/ARM2/BIBLIOGRAPHY: checked claims; this audit retains correction history |
| RESEARCH_SYNTHESIS_AND_REFUTATION.md | Same owners; remove unsupported causal and universal-novelty conclusions |
| COMPREHENSIVE_RESEARCH_DOSSIER.md | currentResearch for the active question; corpusToResearch for alternatives |
| RESEARCH_CONTINUATION.md | ARM1/ARM2/METHODOLOGY for verified instrument gaps; corpusToResearch for deferred work |
| DECISIONS_PENDING_REVIEW.md | METHODOLOGY/METRICS/ARM2 for resolved interpretation issues; unresolved cases have explicit gates |
| COMPILE_TIME_CACHE_AVOIDANCE.md | corpusToResearch related routes; cache-flag and citation corrections below |
| THESIS_NOTES.md | currentResearch for the next action; other routes in corpusToResearch |
| preprojeto/* | Unchanged historical cornerstone; revise a new numbered proposal later |
| Former attic/* | Preserved under previous-attic; do not inherit its old verification marks |

The active backlog contains 19 ARM1, 16 ARM2 and 15 related routes. Its related section states why each matters despite being outside the initial two-arm experiment. Each route states a premise, intended outcome, reason and reopening condition. This preserves alternatives without requiring them before the first result.

## Claim corrections that change the plan

| Historical claim or implication | Finding and decision | Evidence |
|---|---|---|
| RDNA3 removed hardware dependency handling | Incorrect framing. Most hardware dependency handling remains; ALU timing hints supplement scheduling | AMD RDNA2 §4.4 and RDNA3 §§5.6–5.7, local PDFs |
| `S_DELAY_ALU` count or dependency distance is elapsed wait time | Unsupported. Optional for correctness; hardware determines needed delay; zero issue overhead is possible | RDNA3 §§5.7, 16.5 |
| Delay hints cannot appear inside any clause | Too broad: the restriction is on VALU clauses | RDNA3 clause rules |
| RDNA3 manual revision is February 2023 | Consulted local cover says 15 August 2023; RDNA2 cover says 30 November 2020 | Local PDF covers; filenames/metadata are not the cover revision |
| Launch expectation guarantees a 50% average gain | Unsupported. Announcement gives up to 1.7× on selected 4K cases; not a universal average or this device's baseline | [AMD announcement](https://www.amd.com/en/newsroom/press-releases/2022-11-3-amd-unveils-world-s-most-advanced-gaming-graphics-.html) |
| TechSpot's cited review establishes 28%/34% average | The consulted article reports 35% over 6950 XT in its 16-game 4K average. Driver-version conditions remain incomplete here; no numerical cohort is admitted | [Original review](https://www.techspot.com/review/2588-amd-radeon-7900-xtx/) |
| The target directly measures RDNA3 versus RDNA2 | No documented local RDNA2 bench. RX 7900 launch results concern a different product from RX 7800 XT | Proposal infrastructure and source-product identities |
| ACO chooses wave64 while LLVM chooses wave32 | RADV chooses subgroup size before invoking either backend; application/stage/workgroup constraints can override a preference | `radv_shader_choose_subgroup_size` |
| Wave32 flags force every shader | They are preferences, with explicit-size, small-workgroup, full-subgroup and ray-related cases; mesh follows the geometry default | Same function and stage defaults |
| Low all-stage VOPD prevalence proves poor pairing | Confounded by actual subgroup size and eligible instructions | ISA legality; record subgroup transitions and actual emission |
| D/V is captured share of all possible pairs | It is encoded VALU fraction when D is included in V. Elementary operation participation is 2D/(V+D); neither estimates optimal pairing | `aco_statistics.cpp`; METRICS |
| `max_waves` is physical waves or has inconsistent raw units | RADV returns physical waves × wave_size/32: a common wave32-equivalent capacity unit | `radv_get_max_waves` |
| Every extra 24 VGPRs produces an occupancy cliff | Allocation rounding and the 16-wave cap produce the specific staircase in METRICS; many allocations share the same capacity | `ac_gpu_info.c`, `radv_shader.c` |
| 145 VGPRs guarantees a wave32 speed advantage | No universal timing threshold follows from lane capacity; actual demand can differ by mode | Derived capacity arithmetic, not a GPU result |
| SGPR/scratch counts are interchangeable occupancy caps | SGPR allocation is fixed on this RDNA path; scratch is not a direct cap in the cited function | `radv_get_max_waves` |
| Inverse throughput needs another factor of two across wave modes | Already normalized to wave64-equivalent work; it remains a model | `aco_statistics.cpp` |
| Summed modeled changes mean a 49% game slowdown | No dynamic pipeline weights, no runtime measurement and no calibrated model error support that conclusion | Model definition and corpus capture boundary |
| VOPD scheduler's 16 nodes mean a 16-source-instruction cutoff | Other scheduling/lowering passes transform order before VOPD; the graph is not that source-distance experiment | `aco_interface.cpp`, `aco_scheduler_ilp.cpp` |
| `nosched` isolates earlier scheduling while retaining VOPD | It disables pre-RA scheduling and both VOPD/ILP schedulers | `aco_ir.cpp` |
| Zero VOPD mentions in RA proves recoverable bank-only loss | Affinity machinery exists; alternative feasible allocation and benefit still need proof | `aco_register_allocation.cpp` |
| LLVM VOPD pre/post-RA status is unanswerable | LLVM 18.1.3 has a post-RA pairing mutation and later creation pass; verify the installed build separately | [Tagged VOPD source](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/GCNCreateVOPD.cpp), [pipeline](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/AMDGPUTargetMachine.cpp) |
| Existing adjacent-pair analyzer is a proven lower bound | Overlapping pairs, lost block boundaries, omitted implicit accumulator dependencies, incomplete constant/opcode handling and an overpermissive swap path invalidate that guarantee | `src/analysis/pairing.py` versus ACO legality checks |
| A native-Vulkan pipeline is automatically a valid shader benchmark | Existing executor is compute-only and synthesizes resources; validate inputs/outputs and subgroup behavior first | `shaderlab/harness/harness.cpp`, `shaderbench.py` |
| Old Sol Cesto pilot supplies ready-to-time shaders | Historical 300 stages were graphics. Recorded later data contain four compute candidates, which still need validation | Historical report versus E2.6 CSVs |
| D3D12 shaders can never be isolated | Existing synthetic-resource failures limit this harness; they do not prove a universal impossibility | Harness resource construction and archived failure reports |
| M3 measures 200 individual samples and takes their median | It times a batch and divides by iterations; repetitions are averages. Default slowest-repetition trimming can bias contrasts | Harness plus `shaderbench.py` |
| Equal one-sided trimming cancels noise bias | Not guaranteed across distributions. Preserve untrimmed paired results as primary | Estimator definition; revised methodology |
| Current M2 summary directly supports stutter and slowest-1% claims | Parser drops >200 ms frames and defines `fps_1pct_low` as 1000/p99; session summaries may combine old files | `game_bench.py` |
| No software gain proves a silicon cause | A null restricts the tested intervention/workload; it does not exhaust compiler improvements or alternative bottlenecks | Revised inference rules |

## Cache report: preserve the lead, reject the shortcuts

The relevant source is the pinned Mesa tree, particularly `src/amd/common/ac_shader_util.c` and ACO memory selection. On GFX11, GLC device-load behavior must be distinguished from SLC non-temporal behavior at GL1/GL2 and DLC non-temporal behavior at MALL; GL0 has no corresponding non-temporal path here. ACO's non-temporal access handling sets SLC, not an automatic all-level SLC+DLC bypass.

A clause is not a cache-capacity reservation. Evicting a cache line does not erase values already loaded into registers. LDS can have bank conflicts, so it does not supply a universal fixed throughput guarantee. An internal `bank_mask` name is not evidence for a physical register-cache structure. The report's universal 85% and compiler-solves-cache-uncertainty claims are not established.

Cache intervention remains related work until measured evidence identifies a memory-policy question. GEMM and roofline experiments can help then, but a separate GEMM optimization project is not needed to begin VOPD characterization.

| Historical reference | Identifier check and disposition |
|---|---|
| Xie et al., cache bypassing, HPCA 2015 | Correct DOI is [10.1109/HPCA.2015.7056023](https://doi.org/10.1109/HPCA.2015.7056023); `...6024` is *Priority-based cache allocation in throughput processors*. [Author-hosted cache-bypass paper](https://nicsefc.ee.tsinghua.edu.cn/nics_file/pdf/publications/2015/HPCA15_22.pdf). Deferred cache lead |
| Cache-conscious wavefront scheduling | Authors are Timothy G. Rogers, Mike O'Connor and Tor M. Aamodt, not Natalie Enright Jerger. Historical DOI `10.1109/MICRO.2012.21` identifies *Rethinking DRAM Power Modes for Energy Proportionality*. [Author-hosted CCWS paper](https://engineering.purdue.edu/tgrogers/publication/rogers-micro-2012/rogers-micro-2012.pdf). Deferred cache/scheduler lead |
| “Chen, Adaptive Cache Bypassing for Inclusive Cache Hierarchies in GPUs” | Given DOI [10.1109/MICRO.2014.41](https://doi.org/10.1109/MICRO.2014.41) identifies Sardashti/Seznec/Wood, *Skewed Compressed Caches*. Quarantine the mismatched entry; no empirical annotation retained |

## Proposal v5: all 16 reference slots

| v5 slot | Disposition in active bibliography or backlog |
|---|---|
| 1 TechSpot | R19; article consulted, interpretation corrected; exact driver version unresolved |
| 2 AMD Beyond the Current Gen | R03; actual consulted deck is April 2023, not 2022 |
| 3 Ryan Smith / AnandTech | Incomplete historical entry; excluded from active evidence until exact article and test conditions are established |
| 4 Chips and Cheese RDNA3 | Industry research lead retained in related backlog; not sole proof of novelty or hardware causality; full article not independently revalidated here |
| 5 RDNA3 ISA | R01; consulted local revision and relevant sections |
| 6 RDNA2 ISA | R02; dependency-handling comparison, not local performance data |
| 7 Kepler whitepaper | Related historical scheduling lead; not needed for initial contrast, and does not prove AMD adopted an identical mechanism |
| 8 Maxas | Related software lead, not a paper or required AMD tool |
| 9 CuAssembler / arXiv:2311.14470 | Incorrect identity. That [arXiv record](https://arxiv.org/abs/2311.14470) concerns nuclear/gravitation physics, not GPU assembly. Actual software: [cloudcores/CuAssembler](https://github.com/cloudcores/CuAssembler). Do not retain invented paper metadata |
| 10 Zhang et al. PPoPP 2017 | R15; DOI/record verified; NVIDIA methodological precedent, not an AMD result |
| 11 Huerta et al. | R17; preprint sections read and subsequent publication record located; scope correction below |
| 12 Sampaio et al. | R09; genuine UFMG-linked compiler literature; bibliographic identity verified |
| 13 Shobaki et al. | R08; full metadata and relevant paper sections consulted; Radeon VII/gfx906, not RDNA3 |
| 14 Wong et al. | R14; foundational microbenchmark methodology, record verified |
| 15 Fossilize | R05; cite software and actual revision, not an invented academic publication |
| 16 CuAsmRL | R16; DOI and relevant text checked; memory-instruction schedule search on NVIDIA, not VOPD-aware register allocation |

**Huerta correction:** the preprint's 0.09% and 5.32% compare estimated storage bits normalized by register-file size. They are not measured AMD silicon area. Rounded percentages yield about 59×; the stated bit counts yield about 56.7×. The abstract record links the later paper *Dissecting and Modeling the Architecture of Modern GPU Cores*, MICRO 2025, p. 369–384, [10.1145/3725843.3756041](https://doi.org/10.1145/3725843.3756041). Claims read in the preprint remain labelled by version; the final paper was not fully reread.

**Shobaki correction:** “ACO” in its CGO 2024 optimization algorithm means Ant Colony Optimization, not Mesa ACO. Its reported best-case improvement on Radeon VII/ROCm/rocPRIM is not a prediction for RX 7800 XT. Earlier AMD scheduling work also prevents a blanket “first AMD compiler scheduling investigation” claim.

## Other bibliography decisions and search coverage

Primary-source searches covered RDNA3 scheduling and wave policy, register-pressure/bank-aware allocation, AMD and NVIDIA microbenchmarking, cache bypass/scheduling, proposal performance sources, and identifier resolution. Local source was preferred for the installed compiler. [reference-records.json](reference-records.json) retains DOI responses; transient rate-limit failures were retried. The old Dias/Pereira DOI `10.1145/2940293` returned 404 again: the supplied reference remains unverified and excluded, rather than being repaired by inventing metadata.

| Reference family | Check / retention decision |
|---|---|
| Shobaki/Kerbow/Mekhanoshin CGO 2020, PresCount CGO 2024, Intel bank-aware allocation CGO 2018 | Identifiers/records verified; active R10–R12 for gated ARM2 work. PresCount abstract consulted; full PDF access failed. No drop-in ACO solution asserted |
| Sampaio et al., Spill code placement for SIMD machines, SBLP 2012 | DOI/record and institutional source located; deferred until spill placement is implicated. Divergence analysis already provides relevant Brazilian grounding |
| Rau/Fisher, instruction-level parallel processing | Historical conceptual background; corrected DOI `10.1007/BF01205181` retained in original bibliography. `...182` is the Multiflow paper. Not required before the pilot |
| Gebhart et al., thread-context energy; Gong thesis; Hennessy/Patterson textbook | Background leads deferred; incomplete original thesis/edition metadata not promoted to verified citations. Do not use these to infer AMD area savings |
| RDNA 2019 deck, gfx1250/VOPD3 PR, RDNA3.5/4 articles | Later/other architecture leads deferred; opcode-test existence does not prove all claimed operand capabilities or product behavior |
| Original ACO RFC, Vulkan/SPIR-V specifications | Tool/history leads; current pinned source and Fossilize documentation serve the active intervention. Read exact relevant specification version when an API constraint is tested |
| SIP, He/Yoneki | [arXiv:2403.16863](https://arxiv.org/abs/2403.16863), title/authors/abstract checked. Stochastic native-schedule search; deferred behind the simpler intervention |
| Gang Chen, min-reg scheduling | [arXiv:2303.06855v4](https://arxiv.org/abs/2303.06855v4), title/author/abstract checked. A register-pressure optimization lead, not a runtime guarantee |
| Volta/Turing/Ampere microbenchmark surveys | Records/landing pages checked: [1804.06826](https://arxiv.org/abs/1804.06826), [1903.07486](https://arxiv.org/abs/1903.07486), [2208.11174](https://arxiv.org/abs/2208.11174). Deferred generation-specific reading; full evaluations not revalidated |
| Blackwell studies | [2507.10789v2](https://arxiv.org/abs/2507.10789v2): Aaron Jarmusch, Nathan Graddon, Sunita Chandrasekaran. [2512.02189v3](https://arxiv.org/abs/2512.02189v3): Aaron Jarmusch, Sunita Chandrasekaran, revised March 2026. Records/abstracts checked; shared authors mean the older “independent” characterization needs qualification. Deferred |
| Duplicate Hardware Unboxed average / incomplete AnandTech citation | Do not count as independent evidence without resolving original content and methodology. No numeric high/low-gain cohort is justified by the present records |

This is a scoped research audit, not a systematic-review claim with exhaustive database coverage. No search absence establishes universal novelty. A defensible contribution is a reproducible, device/version-specific characterization and a controlled test of a selected mechanism.

## Repository evidence checked

Mesa source: `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, version `26.1.0-devel`. LLVM official tagged source: `llvmorg-18.1.3`; source retrieval does not prove the local linked library has no downstream changes. Repository branch/head at review: `main`, `d6a1de3`, with extensive pre-existing uncommitted work.

The recorded exploratory E2.6 run `data/results/E2.6/20260902-215918/manifest.json` was crosschecked with its CSVs: ACO 410 executables, LLVM 110, joined 110/410 = 26.83%; missing exactly 150 vertex and 150 fragment executables. ACO: 203 vertex, 203 fragment, four compute; LLVM: 53 vertex, 53 fragment, four compute. Actual subgroup size is 64 throughout these CSVs. The A/A null records zero movement across 410 rows; the code-size positive control differs on all 110 joined rows. Coverage still fails and cannot support a whole-game backend comparison.

| Artifact | SHA-256 / status |
|---|---|
| `data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/stats/stats.solcesto.stock.csv` | `754db211949869679ea9c48c2960438aa0c2ba6e46cdc5249fda9f34938ab5e4` — recomputed |
| Corresponding `stats.solcesto.stock-llvm.csv` | `79e706950f5dadf58c69321913b8d7876d168aedd8a91d6c4f54c70ac44308b0` — recomputed |
| Sol Cesto corpus hash stored in metadata | `ccba618cbcef7be201fa3983b3c6c4721d08e65248a531ea4293092cf768c6f0`, 2,122,611 bytes — metadata value, not freshly rehashed during this audit |
| Historical 300-stage / 2,990-VOPD / model-delta pilot | Different input and manual procedure; raw result chain not reverified here; retain as historical only |
| Corpus inventory | Five metadata directories observed: kh3, remnant2, cyberpunk2077, solcesto, mechabellum. This does not re-establish older claims of 18 complete analyzed games or all Steam cache coverage |

## Resulting bounded decision

Keep proposal v5's compiler/hardware motivation and both arms. Start E2.2 with A=stock, B=wave32 preference, C=wave32 preference without VOPD. ARM1 establishes emission/resource changes and valid coverage. ARM2 supplies checkable compute execution and timing, then investigates one observed mechanism. Preserve delay-hint characterization and its later causal test; defer allocator patches, cache/GEMM, LLVM timing and future architectures behind explicit evidence gates.

The first draft was reviewed against source, metric definitions and command/configuration behavior before completion. Archive integrity, active links, experiment loading and repository tests are recorded in [validation.json](validation.json). Documentation checks cannot certify the scientific correctness of every instrument. Confidence is high in the corrected distinctions and proposed ordering; timing outcomes, full corpus coverage and universal novelty remain unestablished.
