# Bibliography — sources serving the current thesis

**Checked: 2026-09-07; targeted mental-notes additions checked 2026-09-09.** Keep a reference only while it supports an active premise, definition, method or gated ARM2 follow-up. Add new work incrementally with its supported claim and verification scope. Superseded entries remain in the [dated archive](attic/2026-09-07/BIBLIOGRAPHY.md); disposition and corrected identifiers are in the [audit](attic/2026-09-07/RESEARCH_AUDIT.md).

**Verification vocabulary:** “section read” means the cited passage was consulted, not the whole paper; “abstract read” supports only abstract-level statements; “record verified” establishes bibliographic identity, not the paper's empirical conclusions. DOI metadata responses are retained with the 2026-09-07 audit in [reference-records.json](attic/2026-09-07/reference-records.json). No unchecked entry carries a blanket verified mark.

## Architecture and instruments — read first

**Shared-memory method references (checked 2026-11-02):**

- KHRONOS GROUP. [GLSL shared variables](https://docs.vulkan.org/glsl/latest/chapters/variables.html#shared-variables) and [GLSL 4.60 specification](https://registry.khronos.org/OpenGL/specs/gl/GLSLangSpec.4.60.html). Shared-access ordering and barrier passages read; used to assess experiment validity, not performance.
- JIA, Zhe; MAGGIONI, Marco; SMITH, Jeffrey; SCARPAZZA, Daniele Paolo. [Dissecting the NVidia Turing T4 GPU via Microbenchmarking](https://arxiv.org/abs/1903.07486), 2019, arXiv:1903.07486. Section 3.6 read for stride and synchronized pointer-chase methods; NVIDIA findings do not establish RDNA3 behavior.

| ID | Reference | Verification and permitted use |
|---|---|---|
| R01 | AMD. **“RDNA3” Instruction Set Architecture: Reference Guide.** Cover: 15 Aug. 2023. [Local PDF](../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf); [vendor copy](https://www.amd.com/content/dam/amd/en/documents/radeon-tech-docs/instruction-set-architectures/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf). | Local cover and relevant dependency/clause text read; §§5.6–5.7, 7.6 and 16.5 define correctness, hints and pairing. Filename says February; cite the consulted cover revision |
| R02 | AMD. **“RDNA 2” Instruction Set Architecture: Reference Guide.** Cover: 30 Nov. 2020. [Local PDF](../pdf_context/rdna2-shader-instruction-set-architecture.pdf). | Cover and §4.4 read. Establishes continuity of hardware dependency handling; not a measurement on this bench |
| R03 | AMD. **RDNA 3: Beyond the Current Gen / Get the best out of RDNA3.** Reboot Develop Blue presentation, Apr. 2023. [Slides](https://gpuopen.com/download/RDNA3_Beyond-the-current-gen-v4.pdf). | Relevant slides read: architecture overview and wave-size measurement advice. This deck is not a 2022 launch-preview source |
| R04 | MESA PROJECT. **RADV and ACO source code.** Version `26.1.0-devel`, commit `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`. [Local tree](../lib/mesa); [RADV documentation](https://docs.mesa3d.org/drivers/radv.html). | Relevant local functions read: `radv_shader_choose_subgroup_size`, `radv_get_max_waves`, ACO pass order/debug controls/VOPD legality/statistics, allocator affinities, GFX11 cache flags. Evidence applies to this commit; web docs can describe a newer version |
| R05 | VALVE SOFTWARE. **Fossilize.** Software and documentation. [Repository](https://github.com/ValveSoftware/Fossilize). | README consulted. Pipeline-object input capture/replay, not scene resource/execution reconstruction. Record the local software revision per experiment |
| R06 | GUTHMANN, François. **Occupancy explained.** AMD GPUOpen, 20 Dec. 2023; updated 26 June 2024. [Article](https://gpuopen.com/learn/occupancy-explained/). | Relevant explanatory sections read. Separates theoretical capacity, resource limits and runtime occupancy; vendor guidance, not this project's measurement |
| R07 | LLVM PROJECT. **AMDGPU VOPD implementation**, tag `llvmorg-18.1.3`. [GCNCreateVOPD.cpp](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/GCNCreateVOPD.cpp), [AMDGPUTargetMachine.cpp](https://github.com/llvm/llvm-project/blob/llvmorg-18.1.3/llvm/lib/Target/AMDGPU/AMDGPUTargetMachine.cpp). | Tagged files read from official raw source. Establishes post-RA pairing/creation in that version. Does not establish parity with every installed LLVM build or a faster backend |

## Scheduling and resource tradeoffs — scientific basis

**R08 — SHOBAKI, Ghassan; MUYAN-ÖZÇELIK, Pınar; HUTTON, Josh; LINCK, Bruce; MALYSHENKO, Vladislav; KERBOW, Austin; RAMIREZ-ORTEGA, Ronaldo; GORDON, Vahl Scott.** Instruction Scheduling for the GPU on the GPU. *CGO*, 2024, p. 435–447. [DOI: 10.1109/CGO57630.2024.10444869](https://doi.org/10.1109/CGO57630.2024.10444869). [Author-hosted paper](https://athena.ecs.csus.edu/~gordonvs/papers/cgo24-paper69b.pdf).

Record verified; abstract and relevant evaluation/resource-pressure passages read. Direct prior art for scheduling/pressure on AMD Radeon VII/gfx906 with ROCm/rocPRIM, not RDNA3/VOPD. Its “ACO” means **Ant Colony Optimization**, not Mesa ACO. Supports ARM2's cost tradeoff and the need for measurement; its reported best-case result is not a forecast for this thesis.

**R09 — SAMPAIO, Diogo; SOUZA, Rafael Martins de; COLLANGE, C.; PEREIRA, Fernando Magno Quintão.** Divergence analysis. *ACM Transactions on Programming Languages and Systems*, v. 35, n. 4, 2013, p. 1–36. [DOI: 10.1145/2523815](https://doi.org/10.1145/2523815). [Institutional publication record](https://www2.dcc.ufmg.br/laboratorios/lac/publications.html).

DOI and institutional record verified; complete paper not reread in this audit. Retain as Brazilian compiler-analysis grounding for uniform/divergent values. RDNA3 wave64 timing uncertainty is established by R01/R04, not by claiming this 2013 paper proves a property of later hardware.

**R10 — SHOBAKI, Ghassan; KERBOW, Austin; MEKHANOSHIN, Stanislav.** Optimizing occupancy and ILP on the GPU using a combinatorial approach. *CGO*, 2020, p. 133–144. [DOI: 10.1145/3368826.3377918](https://doi.org/10.1145/3368826.3377918). [Conference program](https://cgo-conference.github.io/cgo2020/program/).

Record verified; full evaluation not reread. Retain for ARM2's occupancy/ILP literature review. It establishes prior research on the problem, not proof that one vendor's current allocator is unaware of it.

**R11 — GUAN, Xiaofeng; ZHOU, Hao; BAO, Guoqing; LI, Handong; ZHU, Liang; YAO, Jianguo.** PresCount: Effective Register Allocation for Bank Conflict Reduction. *CGO*, 2024, p. 170–181. [DOI: 10.1109/CGO57630.2024.10444841](https://doi.org/10.1109/CGO57630.2024.10444841). [Author/institution-hosted paper](https://tcloud.sjtu.edu.cn/pdf/CGO_2024_PresCount.pdf).

Record verified and abstract excerpt consulted; complete PDF retrieval through the browser failed. Retain as the first algorithmic reading if the bank-allocation gate opens. Bank-conflict reduction elsewhere does not imply an equal runtime improvement or a compatible ACO implementation.

**R12 — CHEN, Wei-Yu; LUEH, Guei-Yuan; ASHAR, Pratik; CHEN, Kaiyu; CHENG, Buqi.** Register allocation for Intel processor graphics. *CGO*, 2018, p. 352–364. [DOI: 10.1145/3168806](https://doi.org/10.1145/3168806).

DOI record verified; publisher PDF was inaccessible in this audit. Retain as production-allocator prior art for the gated ARM2 review. Do not quote detailed algorithm behavior or performance figures until the relevant paper sections are available.

**R13 — CASTAÑEDA LOZANO, Roberto; SCHULTE, Christian.** Survey on Combinatorial Register Allocation and Instruction Scheduling. arXiv:1409.7628, v3, 7 June 2019. [Record and abstract](https://arxiv.org/abs/1409.7628).

Record and abstract read. Frames allocation/scheduling as interacting optimization problems and explains the compile-time tradeoff. Cite this verified preprint version; a journal venue was not independently established here.

## Measurement and bounded analogies

**R14 — WONG, Henry; PAPADOPOULOU, Misel-Myrto; SADOOGHI-ALVANDI, Maryam; MOSHOVOS, Andreas.** Demystifying GPU microarchitecture through microbenchmarking. *ISPASS*, 2010, p. 235–246. [DOI: 10.1109/ISPASS.2010.5452013](https://doi.org/10.1109/ISPASS.2010.5452013).

DOI record verified; body not reread. Methodological lineage for targeted microbenchmarks; no historical latency/throughput numbers are imported into the gfx1101 protocol.

**R15 — ZHANG, Xiuxia; TAN, Guangming; XUE, Shuangbai; LI, Jiajia; ZHOU, Keren; CHEN, Mingyu.** Understanding the GPU Microarchitecture to Achieve Bare-Metal Performance Tuning. *PPoPP*, 2017, p. 31–43. [DOI: 10.1145/3018743.3018755](https://doi.org/10.1145/3018743.3018755).

DOI record verified. On 2026-09-09, §§3.2–3.3, Tables 2–3 and the SGEMM blocking discussion were consulted in the [author-hosted paper](https://fruitfly1026.github.io/static/files/p31-zhang.pdf); the [authors’ artifact README](https://github.com/PAA-NCIC/PPoPP2017_artifact) was inspected, not executed. Uses controlled assembly probes on NVIDIA Kepler; informs experimental design, not gfx1101 bank mappings or expected speedups. [Application and limits](findings/mental-notes-2026-09-09/FINDINGS.md).

**R16 — HE, Guoliang; YONEKI, Eiko.** CuAsmRL: Optimizing GPU SASS Schedules via Deep Reinforcement Learning. *CGO*, 2025, p. 493–506. [DOI: 10.1145/3696443.3708943](https://doi.org/10.1145/3696443.3708943). [Paper](https://arxiv.org/html/2501.08071v1).

Record and relevant action-space/abstract passages read. Demonstrates empirical native-schedule optimization on NVIDIA; the studied mutation space centers on memory instructions. It does not establish RDNA3 VOPD, ALU scheduling, or cache-thrashing benefit. Do not import percentages as expected outcomes here.

**R17 — HUERTA, Rodrigo; ABAIE SHOUSHTARY, Mojtaba; CRUZ, José-Lorenzo; GONZÁLEZ, Antonio.** Analyzing Modern NVIDIA GPU cores. arXiv:2503.20481, 2025. [Paper, v1](https://arxiv.org/html/2503.20481v1).

Relevant mechanism discussion and §7/Table 7 read. Supports a bounded NVIDIA software/hardware dependency-management analogy. Storage-bit estimates normalized to register-file size do not measure AMD die area, transistor savings, or an identical scheduler. Retain as contextual support, not a central premise requiring a numerical ratio. The arXiv record now links the published version, **Dissecting and Modeling the Architecture of Modern GPU Cores**, MICRO 2025, p. 369–384, [DOI: 10.1145/3725843.3756041](https://doi.org/10.1145/3725843.3756041). That publication record was verified; the passage consulted here was v1, so do not silently attribute its table to an unread final version.

## Historical motivation only

**R18 — AMD.** AMD Unveils World's Most Advanced Gaming Graphics Cards, Built on Groundbreaking AMD RDNA 3 Architecture with Chiplet Design. Press release, 3 Nov. 2022. [Original announcement](https://www.amd.com/en/newsroom/press-releases/2022-11-3-amd-unveils-world-s-most-advanced-gaming-graphics-.html).

Announcement read. Supports selected-title marketing context, not an average performance guarantee, compiler attribution, or this Navi 32 bench's result.

**R19 — WALTON, Steven.** AMD Radeon RX 7900 XTX Review. *TechSpot*, 12 Dec. 2022. [Original review](https://www.techspot.com/review/2588-amd-radeon-7900-xtx/).

Relevant benchmark and summary text read. Original industry measurements, not a peer-reviewed paper. Exact AMD driver revision was not established here; numerical cohorts remain inadmissible pending complete conditions. The review concerns different products/platforms from this experiment.

## Keeping the list useful

The active reading order is R01/R04/R06 → R08/R09 → the specific ARM2 follow-up's sources. The rest is reference support, not a requirement to finish reading before the first static pilot. The specifically reviewed cache papers below support the user-requested microbenchmark design and gated follow-ups. Other cache/GEMM literature, broader NVIDIA generation surveys, future AMD targets, assembly tools and generic textbooks are preserved as leads in [corpusToResearch](corpusToResearch.md) and the archive rather than padding the active bibliography.

Before importing a new paper: resolve its identifier, read the relevant claim, record target/workload/baseline, state what it does **not** establish, and connect it to one active question. A search miss cannot establish universal novelty; a DOI match cannot establish that a paper supports an annotation.

## Behavioral kickoff — additional passage checks, 2026-09-08

Reuse R01/R04; no new paper or unverified historical attribution is needed. R01 §7.6 was reread for VOPD output/execution semantics, legal wave mode, bank/operand-port restrictions and destination parity. R04's `aco_interface.cpp` and `aco_scheduler_ilp.cpp` were reread at the recorded clean commit for pass order, bank masks and compatibility checks. These are source-verified facts; neither source establishes the runtime of the planned specimen or the author/motive of every compiler decision.

The [kickoff model](findings/rdna3-behavior/MODEL.md) records this correspondence as BH-001–003. Before describing a particular Valve adaptation, add its verified introducing commit/review and specific rationale here; an attribution inferred merely from project involvement is insufficient.

## Mental-notes review — bounded microbenchmark and cache follow-ups, 2026-09-09

The four named cache papers and the unnamed partitioning PDF in `mental_notes.txt`
are resolved below. R15 already covered its instruction/SGEMM paper; it is updated
above rather than duplicated. [Findings and study path](findings/mental-notes-2026-09-09/FINDINGS.md)
state which ideas are usable now. These additions authorize no cache campaign.
[Source records](findings/mental-notes-2026-09-09/source-records.json) retain retrieval
outcomes and DOI metadata; verification labels below describe the actual reading.

**R20 — JIA, Wenhao; SHAW, Kelly A.; MARTONOSI, Margaret.** MRPB: Memory Request Prioritization for Massively Parallel Processors. *HPCA*, 2014, p. 272–283. [DOI: 10.1109/HPCA.2014.6835938](https://doi.org/10.1109/HPCA.2014.6835938). [Princeton publication record and abstract](https://collaborate.princeton.edu/en/publications/mrpb-memory-request-prioritization-for-massively-parallel-process/).

Institutional record and abstract read; body not consulted. Describes a hardware buffer combining request reordering and bypassing, evaluated through simulation. Supports distinguishing hardware queue mechanisms from compiler scheduling; not an available RADV feature or a measured AMD result.

**R21 — LI, Ang; VAN DEN BRAAK, Gert-Jan; KUMAR, Akash; CORPORAAL, Henk.** Adaptive and Transparent Cache Bypassing for GPUs. *SC*, 2015, article 17, p. 1–12. [DOI: 10.1145/2807591.2807606](https://doi.org/10.1145/2807591.2807606). [Institution-hosted paper](https://cfaed.tu-dresden.de/files/user/akumar/publications/SC-2015-camera-ready-a17-li.pdf).

Title/DOI on paper verified; §4 (operators, warp threshold, tuning and overhead), §5/Table 2 read. Software PTX transformation evaluated on seven NVIDIA Fermi/Kepler/Maxwell devices. Retain for a later bounded retention-policy experiment; its streaming substitute for L2 bypass is not literal bypass, and its PTX controls do not map directly to gfx1101.

**R22 — XIE, Xiaolong; LIANG, Yun; SUN, Guangyu; CHEN, Deming.** An Efficient Compiler Framework for Cache Bypassing on GPUs. *ICCAD*, 2013, p. 516–523. [DOI: 10.1109/ICCAD.2013.6691165](https://doi.org/10.1109/ICCAD.2013.6691165). [Institution-hosted paper](https://ceca.pku.edu.cn/media/lw/02ee38ae5900ec45084ec2ee89d99284.pdf); [Illinois record](https://experts.illinois.edu/en/publications/an-efficient-compiler-framework-for-cache-bypassing-on-gpus/).

Record verified; introduction and framework description read. Profiles load reuse and traffic, then uses an integer-linear-programming formulation or heuristic to select cache policy through PTX. This is the 2013 conference work in the notes, not the similarly titled 2015 TCAD extension (10.1109/TCAD.2015.2424962). Detailed algorithm/evaluation not fully audited; no reported gain imported. Here “ILP” means integer linear programming, not instruction-level parallelism.

**R23 — XIE, Xiaolong; LIANG, Yun; WANG, Yu; SUN, Guangyu; WANG, Tao.** Coordinated Static and Dynamic Cache Bypassing for GPUs. *HPCA*, 2015, p. 76–88. [DOI: 10.1109/HPCA.2015.7056023](https://doi.org/10.1109/HPCA.2015.7056023). [Institution-hosted paper](https://ceca.pku.edu.cn/media/lw/22089ff9d4bb07771ff42d6afdf3d87e.pdf).

Title/authors and introduction, §3 and §6/Table 2 consulted. Combines profiling-based load classification with runtime thread-block bypass decisions; evaluation uses GPGPU-Sim 3.2.1. Retain for a future mechanism comparison; runtime hardware support/counters cannot be assumed present in stock RADV. Numerical results are not transferred to RDNA3.

**R24 — LIANG, Yun; LI, Xiuhong; XIE, Xiaolong.** Exploring Cache Bypassing and Partitioning for Multi-Tasking on GPUs. *ICCAD*, 2017, p. 9–16. [DOI: 10.1109/ICCAD.2017.8203754](https://doi.org/10.1109/ICCAD.2017.8203754). [The exact PDF linked in the notes](https://ceca.pku.edu.cn/media/lw/5ec6e0651ab71d868f9ab0b933dbb46d.pdf).

Title/authors and §III-B, Algorithm 1, §III-C and evaluation context read. Explains the notes’ static partitioning algorithm; a multi-kernel cache-way allocation problem with profiling and hardware assumptions. Retain for the worked educational example and gated multi-kernel route, not as an implementable per-shader ACO pass. See the findings for pseudocode ambiguities and limits on its greedy optimum.
