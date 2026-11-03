# Goal: a reusable RDNA 3 microbenchmark battery

## Directive

Build and qualify a broad, repeatable microbenchmark battery that characterizes
the RX 7800 XT (Navi 32, gfx1101) with stock RADV/ACO, exposes adverse cases,
and measures the effect of source and compiler changes against the same useful
work. Make each applicable benchmark reusable with other Vulkan compilers,
drivers, versions and GPUs. The user requests microbenchmarks only: game
captures, frame replays, corpus censuses and game-performance conclusions are
not deliverables or prerequisites. Existing patterns and findings may motivate
synthetic cases without claiming that a synthetic case represents a game.

Continue through the complete battery, not just a proposal, scaffold, single
kernel, or first green test. Work in bounded increments; keep results and
validation levels honest. If hardware, an alternative compiler, permission,
or a validity gate is unavailable, complete all independent design, build,
static qualification and CPU work, explicitly record the blocked acceptance
criterion, and do not manufacture timing or backend support.

## Research basis and reuse

Use the established microbenchmark literature as experimental designs to study,
not NVIDIA-specific code or cycle counts to transplant. Before implementing a
family, read the relevant full paper section, document its measurement and
controls, verify any available implementation's provenance and license, and
record the adaptation and differences from Vulkan/RDNA. The links below were
checked at the abstract level when this goal was written; specific techniques
must be verified against the full text before attribution.

* Jia et al., [Dissecting the NVIDIA Volta GPU Architecture via Microbenchmarking](https://arxiv.org/abs/1804.06826): instruction-level disassembly and microarchitectural characterization.
* Jia et al., [Dissecting the NVidia Turing T4 GPU via Microbenchmarking](https://arxiv.org/abs/1903.07486): memory hierarchy, instruction space and power/thermal considerations.
* Abdelkhalik et al., [Demystifying the Nvidia Ampere Architecture through Microbenchmarking and Instruction-level Analysis](https://arxiv.org/abs/2208.11174): instruction and memory measurement and emitted instruction inspection.
* van Stigt et al., [Isolating GPU Architectural Features Using Parallelism-Aware Microbenchmarks](https://research.spec.org/icpe_proceedings/2022/proceedings/p77.pdf): isolation under different levels of parallelism.
* Jarmusch et al., [Dissecting the NVIDIA Blackwell Architecture with Microbenchmarks](https://arxiv.org/abs/2507.10789): latency, throughput, memory and scheduling comparisons.
* [AMD RDNA 3 ISA guide](https://www.amd.com/content/dam/amd/en/documents/radeon-tech-docs/instruction-set-architectures/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf): ground the gfx11 instruction and legality checks in the actual ISA; do not infer undocumented latency from it.

Inventory `src/microbench/fp32_vopd`, `mechanisms`, `pattern_attack`, and
`vopd_operands` and their recorded MB-001 through MB-025 findings before adding
cases. Map reusable kernels, runners, controls and missing qualification to the
matrix below. Reuse by the project's approved independent copy, not a sibling
import. Existing results are exploratory unless their individual gates prove
otherwise. Preserve all prior sources, raw results and closed records.

## Benchmark comparison contract

1. **Portable workload:** freeze a versioned logical workload and deterministic
   inputs, operation count, data types, launch geometry, memory layout and
   correctness contract. Compile the same SPIR-V for driver/backend comparisons
   where supported. When comparing source front ends, separately record source,
   flags, SPIR-V and tools and identify the changed compilation boundary.
2. **Profiles:** stock pinned Mesa/RADV/ACO is the initial reference. Represent
   patched ACO builds and other available Vulkan drivers/backends by explicit
   profiles with independent environments and exact binary/version hashes.
   Validate actual profile consumption, GPU identity and effect. Do not imply
   RADV/ACO is AMD's proprietary compiler. A backend that cannot emit an ISA or
   support a requested feature is recorded as unsupported or unverified; it is
   never silently treated as stock or assigned a zero statistic.
3. **Comparability:** record actual subgroup size, final executable identity,
   ISA where obtainable, VGPR/SGPR/LDS/scratch, spills, code size and relevant
   instructions. A compiler may legitimately produce different ISA: require
   semantic correctness and equivalent useful work for compiler comparisons;
   only apply exact ISA signature gates to mechanism-specific claims. Digest
   matching applies between qualification and timing of the *same arm*, not
   between different compilers. Classify changed wave size, operation lowering,
   resource usage and precision as mediators or confounders.
4. **Controls:** each case specifies a baseline, deliberate adverse case, an
   applicable source/driver remedy or explicitly unavailable intervention,
   and at least one causal or negative control. Keep workloads and semantics
   matched where possible; name differences and scope conclusions otherwise.
   Include independent exact or tolerance-bounded output checks, poisoned
   buffers, partial-write/corrupt-output/zero-work controls as applicable, and
   error checks. Distinguish dispatches from actual readbacks.
5. **Runs:** freeze hypothesis, parameters, primary ratio, denominator, sample
   budget, practical margin, comparison family and stopping rules. Use the
   repository recording, device lease, environment and clock owners, and retain
   every raw result, telemetry, command, hash, untrimmed sample and failure.
   Follow `.rules/METHODOLOGY.md`: confirmation requires all environment gates,
   held clock control, balanced blocks, A/A calibration, independent repeat and
   recorded review. Exploration is labeled separately and does not waive a
   failed gate. No manual clock changes or unauthorized privilege changes.
6. **Metrics:** GPU time and useful operations/second are primary; derive cycles
   per operation only with a defensible measured clock and documented method.
   Separate latency from reciprocal throughput, capacity from achieved occupancy,
   static instruction frequency from dynamic cost, and model from measurement.
   Report paired ratios, absolute values, uncertainty and regressions. Never
   fabricate unsupported counters or equate an emitted instruction with a stall.
7. **Ownership:** each microbenchmark context owns its source, runner, oracle,
   analysis, build recipe, qualification and tests as in `.rules/PROJECT.md`.
   Existing repository services remain the operational owners. A suite index or
   machine-readable manifest may coordinate independent cases, but must not
   introduce a shared benchmark implementation or change existing measurements.

## Battery: required families and contrasts

Each family needs a documented question, bounded parameter matrix, portable
baseline, adverse case, practical correction/control, oracle and explicit
unsupported cases. Use progressively targeted sweeps rather than an uncontrolled
Cartesian product. Track planned, built, CPU-tested, static-qualified,
device-validated and confirmatory-timed status independently per case/profile.

| Family | Baseline and sweep | Adverse case, correction or control |
|---|---|---|
| Instrument and overhead | Empty/known-work dispatch, timestamp period and wrap, batch sizes, repeated blocks, device identity and readbacks | No-op and corrupt output controls; estimate fixed overhead and detect drift, avoid reporting below resolution |
| ALU latency and throughput | FP32, integer and supported FP16 operations; dependent chain length vs independent chains; workgroups and wave sizes | Serialization vs independent chains with matched work; inspect actual opcode, conversions, precision and unrolling |
| Dual issue/VOPD | Pairable opcode combinations, independent chains, operation count and instruction width | Two distinct literals, operand bank/parity, dependencies and register pressure; legal shared literal, SGPR or reordered cases; VOPD-disabled control where supported |
| Scalar/vector balance | Scalar loads and SALU mixed with fixed vector work, wait density, wave32/wave64 and occupancy | Per-wave fixed work and long dependencies; scalar reuse/hoisting or independent-work scheduling, maintaining semantics |
| Registers and occupancy | Live-register and ILP ladder across measured allocation steps, LDS/workgroup and wave size | MB-021 squeeze and register reuse; slack variant, independent work, matched-code null; distinguish allocation capacity and achieved occupancy |
| Scheduler and hazards | ALU and memory dependencies, instruction distance, independent work and ordering | TransUse, delay hints and lane-mask dependencies; same-work gap placement, scheduler variants and a control without the relevant hazard; no cost inference from wait count alone |
| Control flow and divergence | Loop trip counts, unrolling, branches, uniform and lane-divergent masks | Top-tested vs rotated loop and branch scheduling; mask/select alternatives and identical useful output; detect extra work and encoding changes |
| Memory latency and locality | Dependent pointer chase, varied working set, stride, locality and wave count; known data placement | Cache-resident vs larger sets, sequential vs randomized; independent loads and prefetch; validate counters before interpreting cache level |
| Memory throughput | Read/write mixtures, access width, coalescing, stride and concurrent work | Uncoalesced or scattered accesses, redundant traffic; coalesced and reuse controls; account for cache, placement and actual bytes |
| Descriptor and scalar cache | Fixed/varying index, controlled locality, heap size, independent descriptors and dispatch geometry | MB-025 heap pattern and loop-invariant loads; matched index-arithmetic controls, LICM and source pipelining, plus explicit descriptor-prefetch test if expressible |
| LDS and synchronization | LDS stride/bank access, reuse, workgroup size and barrier count | Conflicting vs nonconflicting accesses; same-work barrier and no-barrier controls where semantically valid |
| Instruction delivery | Code footprint, unroll factor, branch layout and instruction encoding | Compact vs expanded equivalent code; distinguish instruction-cache effects from changed scheduling and registers |
| Subgroup operations | Supported shuffle, ballot, reductions and active masks by subgroup size | Dependency chains and communication patterns; compare legal semantically equivalent constructions, record feature support |
| Integrated mixed patterns | Frozen synthetic combinations of arithmetic, scalar work and memory from prior mechanism observations | Combine isolated stressors, test predicted interactions and remedies; no game-time or population claim |

Do not blindly assume the earlier MB-023 waits cause a wave-size penalty,
MB-024 establishes a 5% remedy ceiling, or MB-025 isolates descriptor misses.
Design new controls that can distinguish these explanations. Prior SGPR hoist,
slack, LICM, rotation and scheduling interventions are candidate treatments,
including their known regressions, not presumed successes.

## Execution sequence and deliverables

1. **Inventory and source audit:** table mapping each existing case and paper
   section to the matrix, missing controls and portable compiler capabilities;
   preserve the previous replay plan as history. Select the first bounded
   increment and freeze its acceptance criteria.
2. **Comparison capability:** demonstrate one existing case against stock and
   an independently built ACO variant using identical workload/input and two
   separate qualification records. Probe another Vulkan compiler/backend if
   available; document actual device, features and disassembly availability.
   Do not install proprietary software or change system policy implicitly.
3. **Build the full matrix:** qualify cases family by family, prioritize ALU,
   VOPD, occupancy, scalar/wave size, memory and the documented weakness probes.
   Reuse existing isolated contexts where valid; create new independent ones
   where necessary. Record failures, unsupported targets and corrective work.
4. **Compare and report:** produce reproducible per-case reports and an index
   showing baseline, stress, remedy, compiler/driver, hashes, validity gates,
   output status, static effects, absolute timing and paired comparisons.
   Preserve negative results and confounders. Include a concise guide to adding
   and independently qualifying another compiler profile.
5. **Verification and handoff:** run relevant CPU and recorded-data checks,
   GPU qualification when available, required repo lint and context updates.
   Maintain `ONGOING.md` and an increment record with one next action. Report
   exactly what is built, validated and blocked; do not call the battery fully
   measured if clock control or a device/backend is unavailable.

## Completion criteria

The goal is achieved only when every required family has a runnable, independently
owned benchmark or a documented, specific unsupported limitation; its planned
contrasts, correctness checks, final-code evidence and reproducible instructions
are present; existing qualified implementations are reused where applicable;
the baseline and at least one compiler-change profile have been compared through
all available gates; and per-case outcomes, limitations and verification are
recorded. A second distinct compiler is demonstrated if available, otherwise its
absence and the exact remaining steps are recorded. Confirmatory performance
claims require the repository's timing gates; lacking the user's clock grant or
an idle device is a blocker for those claims, not a reason to weaken the gates.

The battery investigates the tested device/compiler/workload combinations. It
does not by itself establish a cause for game performance or a generational
comparison with RDNA 2.
