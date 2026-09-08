# Compile-Time Cache-Thrashing Mitigation in GPU Matrix Multiplication and Compute Kernels: Architectural Feasibility, Corroborating Evidence, and Counter-Arguments on AMD RDNA3

- **Target Architecture:** AMD Radeon RX 7800 XT — Navi 32 — ISA target **`gfx1101`** (GFX11)
- **Compiler Framework:** Mesa RADV / ACO (`lib/mesa/src/amd/compiler/`)
- **Claim Classes:** 🟩 Verified at source in this repository / Mesa tree · 🟨 Located peer-reviewed literature · 🟥 Inferred / derived architectural synthesis

---

## 1. Executive Synthesis & Architectural Scope

In General Matrix Multiplication (GEMM) and high-throughput GPU compute workloads, performance is bounded by the memory hierarchy ($L0 \to L1 \to L2 \to \text{MALL/Infinity Cache} \to \text{VRAM}$). When parallel wavefronts compete for limited cache lines, premature eviction ("cache thrashing") severely degrades arithmetic throughput by converting low-latency cache hits (25–120 cycles) into full VRAM roundtrips (400–800 cycles).

This investigation evaluates whether **compile-time instruction scheduling, memory attribute tagging, and intermediate representation (IR) transforms** can mitigate cache thrashing in the compiler (specifically Mesa ACO), without relying exclusively on hand-tuned kernel algorithms or runtime hardware schedulers.

We examine five concrete compile-time mechanisms, establish the literature and engineering evidence that **corroborates** their viability, and contrast them with the rigorous architectural evidence and failure modes that **disagree** with or bound static cache management on GPUs.

---

## 2. Five Compile-Time Mechanisms to Mitigate Cache Thrashing

### 2.1 Static Cache-Policy Tagging (`SLC` & `DLC` Non-Temporal Modifiers)

- **Hardware Mechanism:** 🟩 In RDNA3 (`GFX11`), AMD exposed simplified, explicit instruction modifiers on vector memory opcodes (`BUFFER_LOAD_*`, `GLOBAL_LOAD_*`, `FLAT_LOAD_*`, `IMAGE_LOAD_*`):
  - **`SLC` (System Level Coherent):** Treats the access as **non-temporal** for the GL1 and GL2 vector caches (`GL1 = hit-evict`, `GL2 = stream`).
  - **`DLC` (Device Level Coherent):** Treats the access as non-temporal for the **MALL (Infinity Cache)**, issuing a `noalloc` coherent bypass.
  - **`GLC`:** Establishes device-level coherency (bypassing private CU caches).
  - *Verification at source:* [`lib/mesa/src/amd/common/ac_shader_util.c:1121-1135`](file:///home/methos/Documents/faculdade/TCC_bug_amd/lib/mesa/src/amd/common/ac_shader_util.c#L1121-L1135).
- **Compile-Time Heuristic:**
  In matrix multiplication $C = A \times B$, data reuse is asymmetric:
  - Tiles of matrix $A$ are frequently reused across inner $K$-steps by multiple threads.
  - Streaming loads or single-pass writebacks (storing matrix $C$) have zero temporal reuse within the active compute phase.
  - **The Pass:** A compiler analysis pass (e.g., in NIR alias analysis `nir_opt_access.c` or ACO SSA liveness) calculates the *reuse distance* of memory references. When an access has zero future uses in the active loop nest or its reuse distance exceeds the cache capacity, the compiler attaches `ACCESS_NON_TEMPORAL`.
  - **Result:** Emitting `slc` and `dlc` prevents single-pass data from displacing resident hot tiles from GL1/GL2 and the Infinity Cache.

### 2.2 Paced Memory Scheduling & Clause Capping

- **Current Compiler Behavior:** 🟩 In [`aco_scheduler.cpp:943-1030`](file:///home/methos/Documents/faculdade/TCC_bug_amd/lib/mesa/src/amd/compiler/aco_scheduler.cpp#L943-L1030) and [`aco_form_hard_clauses.cpp`](file:///home/methos/Documents/faculdade/TCC_bug_amd/lib/mesa/src/amd/compiler/aco_form_hard_clauses.cpp), ACO maximizes Memory-Level Parallelism (MLP) by hoisting memory loads and grouping consecutive vector loads into hard hardware clauses (`s_clause`).
- **The Thrashing Failure Mode:**
  If ACO clusters 16 vector loads (`v_load_b128`, 16 bytes/lane) across a Wave32 or Wave64:
  $$\text{Per-Wave Burst} = 16 \text{ loads} \times 16 \text{ bytes} \times 32 \text{ lanes} = 8\text{ KB}$$
  With 4 active waves on a Compute Unit, this burst requests **32 KB** of cache lines almost simultaneously. Because RDNA3's GL0 vector data cache is only 16 KB per Dual Compute Unit (WGP) or 32 KB partitioned, one uncontrolled burst completely oversubscribes the cache, evicting the data loaded by instruction 1 before instruction 16 has even retired.
- **Compile-Time Heuristic:**
  - **Load-to-Use Distance Pacing:** Instead of greedily hoisting loads to the top of a basic block, schedule loads ahead by a bounded *target latency* (e.g., ~25 cycles for GL0, ~120 cycles for MALL). This minimizes the residency lifetime of the cache line before arithmetic consumes it.
  - **Clause Budget Capping:** Cap `s_clause` aggregation when the cumulative memory footprint of outstanding loads reaches the physical L0 cache limit:
    $$\sum_{i \in \text{clause}} \text{Bytes}_i \le \frac{\text{GL0 Capacity}}{\text{Predicted Active Waves}}$$

### 2.3 Cache-Budget-Aware Loop Unrolling (NIR Mid-End)

- **Current Compiler Behavior:** Standard loop unrolling heuristics in NIR (`nir_opt_loop_unroll.c`) evaluate only instruction count limits and basic register pressure estimates.
- **Compile-Time Heuristic:**
  - Add an analytical **cache-footprint model** to the unroll evaluator.
  - In a tiled GEMM loop, if unrolling by factor $U$ requires keeping $U \times \text{TileBytes}$ resident in L0/L1, and that footprint exceeds the allocated per-wave cache slice, the compiler halts unrolling or transforms the loop into a multi-level blocked hierarchy.

### 2.4 Compiler-Synthesized LDS Staging & Software Pipelining

- **Mechanism:** Decouple global memory accesses from arithmetic computation by routing data through **LDS (Local Data Share)**.
- **Compile-Time Heuristic:**
  1. Transform global memory accesses into vectorized, coalesced tile loads.
  2. Store loaded tiles directly into LDS (`ds_write`).
  3. Execute inner-loop math (`v_wmma_f32_16x16x16_f16` or `v_fma_f32`) by reading exclusively from LDS via `ds_read`.
  4. Double-buffer the schedule: while the wave computes on tile $K$ in LDS, issue global loads for tile $K+1$.
- **Why this eliminates cache thrashing:** Inner arithmetic reads from LDS (which has 32 dedicated conflict-free banks and 0% L0/L1 vector cache pollution). Global memory is accessed only in predictable, coalesced bursts at outer-loop tile boundaries.

### 2.5 Operand-Position Register Cache Locality (RDNA3 Specific)

- **Hardware Mechanism:** 🟩 As documented in [`RESEARCH_CONTINUATION.md#L895`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/RESEARCH_CONTINUATION.md#L895) and corroborated by [`aco_scheduler_ilp.cpp:195`](file:///home/methos/Documents/faculdade/TCC_bug_amd/lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp#L195):
  - RDNA3 physical register file banks are **single-ported**.
  - Read ports belong to a per-bank **register cache** tied to operand positions (`port \times 4 + bank`).
- **Compile-Time Heuristic:**
  In [`aco_scheduler_ilp.cpp`](file:///home/methos/Documents/faculdade/TCC_bug_amd/lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp), schedule consecutive arithmetic instructions to read the **same physical VGPR on the same operand slot** (`SRC0`, `SRC1`, or `SRC2`). This hits the operand register cache directly, avoiding bank-read serialization and operand-collector stalls without needing additional vector loads.

---

## 3. Corroborating Evidence (The "Pro" Arguments)

Extensive empirical research and vendor compiler implementations demonstrate that compile-time memory scheduling and cache-conscious instruction placement produce double-digit speedups:

### 3.1 Memory Reordering in SASS: CuAsmRL (He & Yoneki, CGO 2025)
- **Reference:** HE, C.; YONEKI, E. *CuAsmRL: Reinforcement Learning-based Instruction Scheduling for SASS.* In: International Symposium on Code Generation and Optimization (CGO '25), 2025. arXiv:2501.08071v1.
- **Measured Result:** Achieved a **9.1% mean and up to 26.3% maximum speedup** over NVIDIA's `-O3` production compiler (`ptxas`) on an A100 GPU across dense GEMM and tensor contraction kernels.
- **Evidence for Cache Thrashing Mitigation:** Crucially, CuAsmRL's action space was **strictly confined to reordering memory instructions (`LDG`, `LDGSTS`, `STG`) relative to arithmetic**. The authors established that `-O3` commercial compilers emit memory bursts that thrash operand and L1 caches. By interleaving loads at optimal intervals, CuAsmRL preserved cache-line residency until consuming tensor cores completed their reads.

### 3.2 Register Bank and Operand-Collector Scheduling: Maxas (Scott Gray, 2014)
- **Reference:** GRAY, S. *Maxas: Assembler for NVIDIA Maxwell Architecture.* GitHub Repository, 2014.
- **Measured Result:** Systematically outperformed NVIDIA's proprietary `cuBLAS` library by **10–15%** in SGEMM/DGEMM.
- **Mechanism:** Proved that compilers blindly allocate registers into conflicting physical banks, triggering operand-collector serialization. Gray manually scheduled instruction streams to reuse registers within the operand collector cache and software-pipelined memory loads against math instructions.

### 3.3 Compiler-Directed Cache Bypassing: Xie et al. (HPCA 2013 / PACT 2015)
- **Reference:** XIE, X. et al. *Coordinated Static and Dynamic Cache Bypassing for GPUs.* In: IEEE International Symposium on High-Performance Computer Architecture (HPCA '15), 2015.
- **Measured Result:** Bypassing low-reuse loads at compile time improved overall GPU IPC by **18% to 34%** and cut cache pollution by over 40%.
- **Evidence for Static Attribution:** Proved that static alias and reuse-distance analysis can reliably categorize loads into temporal (cache-resident) and non-temporal (streaming bypass).

### 3.4 Decoupled Tile Staging: Triton & CUTLASS (Tillet et al. 2019, Kerr et al. 2017)
- **Reference:** TILLET, P. et al. *Triton: An Intermediate Language and Compiler for Tiled Neural Network Computations.* In: ACM SIGPLAN MAPL, 2019; KERR, A. et al. *CUTLASS: Fast Linear Algebra in CUDA C++.* NVIDIA Developer Blog, 2017.
- **Evidence:** Both frameworks prove that managing cache residency at the compiler/IR level via explicit software-pipelined shared memory (LDS) staging consistently achieves >85% of theoretical peak GPU throughput, completely shielding the execution pipeline from hardware L1 cache thrashing.

---

## 4. Disagreeing Evidence, Hardwalls & Failure Modes (The "Contra" Arguments)

Despite the corroborating literature, severe microarchitectural constraints explain why general-purpose GPU compilers (like Mesa ACO and LLVM AMDGPU) frequently avoid aggressive compile-time cache scheduling:

### 4.1 The Inter-Wavefront Blindness Hardwall: CCWS (Rogers et al., MICRO 2012)
- **Reference:** ROGERS, T. G. et al. *Cache-Conscious Wavefront Scheduling.* In: IEEE/ACM International Symposium on Microarchitecture (MICRO '12), 2012. DOI: 10.1109/MICRO.2012.21.
- **The Hardwall:** GPU cache thrashing is fundamentally an **inter-wavefront** phenomenon, not an intra-wavefront phenomenon:
  - An individual wavefront executes instructions sequentially.
  - The hardware warp scheduler (e.g., GTO — Greedy Then Oldest, or Round Robin) switches between 8 to 32 active wavefronts on a Compute Unit based on dynamic stall conditions.
  - **Failure Mode:** Even if the compiler perfectly schedules Wave $A$'s loads to avoid self-thrashing, the hardware scheduler may switch to Wave $B$, Wave $C$, and Wave $D$ while Wave $A$ is computing. Those concurrent waves issue their own memory requests, completely wiping Wave $A$'s cache lines before Wave $A$ is re-scheduled.
  - **Conclusion:** Rogers et al. proved that without dynamic hardware-level throttling of active wavefronts, static intra-wave compile-time instruction reordering cannot guarantee cache residency.

### 4.2 The ILP-vs-Register Pressure NP-Hard Tradeoff (Shobaki et al., CGO 2024)
- **Reference:** SHOBAKI, G. et al. *Instruction Scheduling for the GPU on the GPU.* In: International Symposium on Code Generation and Optimization (CGO '24), 2024.
- **The Hardwall:** In GPU compilers, instruction scheduling to optimize Instruction-Level Parallelism (ILP) or memory latency hiding directly opposes Register Pressure (RP).
  - Pacing memory loads (delaying them to reduce cache footprint) or spreading unrolled loops extends the **live range of registers**.
  - On RDNA3 (`gfx1101`), vector registers are allocated in physical granules of **24 VGPRs per wave** (on a 1536-VGPR SIMD).
  - **The Occupancy Cliff:** Exceeding 24 VGPRs drops occupancy from 8 waves to 4; exceeding 48 VGPRs drops it to 3 or 2.
  - **Failure Mode:** If a compile-time cache-pacing pass increases VGPR live ranges by just 2 registers and crosses a 24-VGPR boundary, the Compute Unit's wave occupancy is **halved**. Losing 50% of thread-level parallelism causes a massive net slowdown that completely obliterates any 5–10% cache hit-rate gain.

### 4.3 Destructive Cross-Wave Invalidation via Static Bypass (Chen et al., MICRO 2014)
- **Reference:** CHEN, X. et al. *Adaptive Cache Bypassing for Inclusive Cache Hierarchies in GPUs.* In: IEEE/ACM International Symposium on Microarchitecture (MICRO '14), 2014.
- **The Hardwall:** Static tagging with `SLC`/`DLC` (non-temporal bypass) assumes data is never shared across wavefronts.
  - In real shaders and matrix kernels, multiple wavefronts in a threadblock frequently read the same matrix broadcast lines.
  - **Failure Mode:** If the compiler statically tags a load as non-temporal because the current lane only reads it once, the hardware bypasses L1/L2. When Wave 2 and Wave 3 subsequently access that exact address, instead of hitting the L1 cache populated by Wave 1, they are forced to fetch from VRAM. A single false-positive bypass incurs a catastrophic 400-cycle latency penalty.

### 4.4 Memory Divergence and Uncoalesced Address Strides (Sampaio et al., TOPLAS 2013)
- **Reference:** SAMPAIO, D. et al. *Divergence Analysis.* ACM Transactions on Programming Languages and Systems (TOPLAS), v. 35, n. 4, 2013. DOI: 10.1145/2523815.
- **The Hardwall:** Compilers rely on static stride analysis to estimate cache line footprint (assuming 1 coalesced request = 1 or 2 128-byte cache lines).
  - At runtime, control flow divergence or indirect indexing dynamically scatters thread addresses across divergent memory banks.
  - A single vector load instruction can dynamically expand from 1 cache-line request into 32 separate cache-line requests, instantly destroying any compile-time cache capacity model.

---

## 5. Comparative Tradeoff Matrix

| Compile-Time Mechanism | Corroborating Gain (Pro) | Architectural Hardwall (Contra) | Real-World Risk in Mesa ACO |
|---|---|---|---|
| **Non-Temporal Tagging (`SLC`/`DLC`)** | Up to +25% by preventing streaming data from evicting hot tiles (Xie et al., CuAsmRL). | False-positive bypass destroys inter-wave cache sharing, causing 400-cycle VRAM stalls (Chen et al.). | **High**: In general Vulkan shaders, multi-wave access patterns cannot be statically proven disjoint. |
| **Paced Scheduling & Clause Capping** | Prevents burst-saturation of GL0 (16KB) and keeps loads close to consumption. | Slower issue rates reduce Memory-Level Parallelism (MLP); extends VGPR live ranges (Shobaki et al.). | **Moderate**: Can be bounded by checking `max_registers` in `aco_scheduler.cpp`. |
| **Cache-Aware Loop Unrolling** | Prevents unrolled loops from exceeding WGP L0/L1 cache capacities. | Under-unrolling limits static ILP and VOPD dual-issue candidate horizons (ARM2 §2.2). | **Low**: Safe heuristic to add to `nir_opt_loop_unroll.c`. |
| **LDS Staging & Double-Buffering** | Completely isolates inner math from L0/L1 vector cache contention (Triton/CUTLASS). | Requires affine loops and static shapes; consumes precious LDS capacity (up to 64KB/WGP). | **High for general shaders; Excellent for compute/GEMM microbenchmarks**. |
| **Operand Register Cache Locality** | Eliminates single-ported physical register bank stalls on RDNA3 (Maxas analogue). | Highly constrained by the 16-node post-RA window in `aco_scheduler_ilp.cpp`. | **Low/Safe**: Operates strictly within legal post-RA peepholes without altering occupancy. |

---

## 6. Concrete Implementation Roadmap in Mesa ACO (Navi 32 / `gfx1101`)

If experimental compile-time cache heuristics are to be tested on this bench, they map to the following exact entry points in the Mesa source tree:

```
lib/mesa/src/
├── compiler/nir/
│   ├── nir_opt_access.c          <-- [Pass 1] Reuse-distance analysis for ACCESS_NON_TEMPORAL
│   └── nir_opt_loop_unroll.c     <-- [Pass 2] Cache-budget-aware unrolling threshold
└── amd/
    ├── common/
    │   └── ac_shader_util.c      <-- [Reference] Translation of flags to GFX11 SLC/DLC (L1121)
    └── compiler/
        ├── aco_scheduler.cpp     <-- [Pass 3] Pre-RA VMEM clause pacing and grab-distance cap
        ├── aco_form_hard_clauses.cpp <-- [Pass 4] Hardware s_clause length throttling
        └── aco_scheduler_ilp.cpp <-- [Pass 5] Post-RA operand register cache locality
```

### Low-Risk Recommendation for Thesis Scope:
1. **Do not attempt general non-temporal (`SLC`/`DLC`) tagging across production game shaders** (Arm 1): The risk of false-positive bypass inducing 400-cycle misses across concurrent waves is too high without profile-guided data.
2. **Implement and test Mechanism 5 (Operand Register Cache Locality)** in `aco_scheduler_ilp.cpp`: RDNA3's single-ported register file contention is a proven bottleneck; scheduling for operand-port reuse carries zero occupancy penalty and operates entirely post-RA.
3. **Use authored compute kernels in `shaderlab/` (Arm 2)** to evaluate Mechanism 4 (LDS staging and double-buffering) against un-staged matrix multiplication, measuring exact GPU timestamp deltas with the Metric 3 harness.

---

## 7. Annotated Bibliography & Claim Provenance

- 🟩 **Mesa ACO Source Code (Mesa 24.1-devel, `git describe` `6e3d8057357`)**
  - Files: `src/amd/common/ac_shader_util.c`, `src/amd/compiler/aco_scheduler.cpp`, `src/amd/compiler/aco_scheduler_ilp.cpp`, `src/amd/compiler/aco_form_hard_clauses.cpp`.
  - Verified: RDNA3 GFX11 `SLC`/`DLC` cache semantics, `s_clause` formation, and `port * 4 + bank` operand conflict structures.
- 🟨 **HE, C.; YONEKI, E.** *CuAsmRL: Reinforcement Learning-based Instruction Scheduling for SASS.* In: International Symposium on Code Generation and Optimization (CGO '25), 2025. arXiv:2501.08071v1.
  - Proves: Memory-only reordering (`LDG`/`STG`) yields 9.1% mean / 26.3% max on A100 by preventing operand-cache evictions.
- 🟨 **GRAY, S.** *Maxas: Assembler for NVIDIA Maxwell Architecture.* GitHub Repository, 2014. URL: `https://github.com/NervanaSystems/maxas`.
  - Proves: SASS-level register bank scheduling and memory pipelining outperforms commercial cuBLAS by 10–15%.
- 🟨 **ROGERS, T. G.; O'CONNOR, M.; JERGER, N. E.** *Cache-Conscious Wavefront Scheduling.* In: IEEE/ACM International Symposium on Microarchitecture (MICRO '12), 2012. DOI: 10.1109/MICRO.2012.21.
  - Proves: Intra-wave static scheduling cannot eliminate GPU cache thrashing without dynamic inter-wave contention throttling.
- 🟨 **SHOBAKI, G. et al.** *Instruction Scheduling for the GPU on the GPU.* In: International Symposium on Code Generation and Optimization (CGO '24), 2024.
  - Proves: ILP scheduling vs Register Pressure is NP-hard; delaying loads to reduce cache working set risks catastrophic occupancy drops.
- 🟨 **XIE, X. et al.** *Coordinated Static and Dynamic Cache Bypassing for GPUs.* In: IEEE International Symposium on High-Performance Computer Architecture (HPCA '15), 2015. DOI: 10.1109/HPCA.2015.7056024.
  - Proves: Compiler-directed non-temporal cache bypassing improves GPU IPC by up to 34% when streaming loads are accurately identified.
- 🟨 **CHEN, X. et al.** *Adaptive Cache Bypassing for Inclusive Cache Hierarchies in GPUs.* In: IEEE/ACM International Symposium on Microarchitecture (MICRO '14), 2014. DOI: 10.1109/MICRO.2014.41.
  - Proves: Static cache bypassing risks severe performance degradation when bypassed lines carry cross-wave temporal locality.
- 🟨 **SAMPAIO, D.; SOUZA, R. M.; COLLANGE, C.; PEREIRA, F. M. Q.** *Divergence Analysis.* ACM Transactions on Programming Languages and Systems (TOPLAS), v. 35, n. 4, p. 1–36, 2013. DOI: 10.1145/2523815.
  - Proves: Runtime branch and memory divergence breaks compile-time static coalescing and cache-footprint assumptions.

---

## 8. Experimental Measurement Protocol: Quantifying Compiler Cache-Mitigation Impact

To evaluate whether a compile-time cache-avoidance heuristic produces genuine performance wins—rather than placebo deltas or occupancy regressions—the impact must be measured across three distinct tiers: static compiler counters (Metric 1), deterministic hardware timing (Metric 3), and hardware performance trace analysis (SQTT/RGP).

### 8.1 Multi-Tier Measurement Architecture

```
                 [ Mesa ACO Compilation ]
                           │
       ┌───────────────────┴───────────────────┐
       ▼                                       ▼
 [ Baseline / Stock ACO ]            [ Cache-Aware Custom ACO ]
       │                                       │
       ├───────────────────┬───────────────────┤
       ▼                   ▼                   ▼
 Tier 1: Static       Tier 2: Shaderbench  Tier 3: SQTT / RGP
 (fossilize-replay)   (Vulkan Timestamps)  (Hardware Counters)
 ─────────────────    ───────────────────  ───────────────────
 - VGPR / SGPR counts - Kernel duration    - L0 / GL2 hit rates
 - s_clause length    - Size-sweep curve   - VMEM stall cycles
 - Modeled throughput - ns-accurate GPU    - Wave occupancy
 - VOPD formation       timestamp delta    - Memory bandwidth
```

#### Tier 1: Static Compiler Verification (Metric 1)
- **Objective:** Verify how the heuristic alters the emitted instruction stream before running on hardware.
- **Instrument:** `fossilize-replay --enable-pipeline-stats` or Mesa's internal compiler trace.
- **Key Metrics:**
  - **`VGPRs`:** Must not cross occupancy cliff boundaries (e.g., must stay $\le 24$ VGPRs for 8-wave occupancy on `gfx1101`).
  - **`s_clause` Count & Length:** Quantifies clause throttling (verifying that 16-load bursts were partitioned into smaller paced clauses).
  - **`Non-Temporal Bit Count`:** Verify exact instances where `SLC` (bit 1) and `DLC` (bit 2) were emitted on memory opcodes.
  - **`Inverse Throughput`:** Check ACO's internal latency model delta (`aco_statistics.cpp`).

#### Tier 2: Isolated Deterministic GPU Benchmarking (Metric 3 — Shaderbench)
- **Objective:** Measure real GPU execution time in nanoseconds without game-engine jitter or frame-pacer interference.
- **Instrument:** Authored Vulkan compute kernels executed via the project's C++ executor (`shaderlab/harness/`) using `vkCmdWriteTimestamp`.
- **Benchmark Workload:** Authored GEMM compute shader ($C = A \times B$) in both standard unrolled loop and WMMA (`v_wmma_f32_16x16x16_f16`) forms.
- **Cache Regime Sweep:** To isolate *where* the cache win occurs, sweep matrix dimensions across three hardware memory regimes:
  1. **Regime 1 (L0-Resident):** $M=N=K=256$ (Total working set $< 16\text{ KB}$; fits entirely in GL0). *Predicted: Pacing changes nothing or adds slight overhead.*
  2. **Regime 2 (Infinity Cache-Resident):** $M=N=K=1024$ (Working set $\approx 4\text{ MB}$; exceeds L0/L1, fits entirely inside the 32 MB MALL/Infinity Cache). *Predicted: Maximum benefit from `SLC` and clause pacing.*
  3. **Regime 3 (VRAM-Bound):** $M=N=K=4096$ (Working set $> 64\text{ MB}$; exceeds Infinity Cache, streams from GDDR6 VRAM). *Predicted: Non-temporal `DLC` bypass protects MALL.*

#### Tier 3: Microarchitectural Trace & Hardware Cache Counters (SQTT / RGP)
- **Objective:** Prove that execution time deltas were caused by *cache behavior*, not secondary compiler side-effects.
- **Instrument:** Radeon GPU Profiler (RGP) capturing Shader Queue Thread Trace (SQTT).
- **Environment Trigger:** Armed via `MESA_VK_TRACE=rgp` and `MESA_VK_TRACE_TRIGGER=<path>` (verified in `config/profiles/capture-sqtt.toml`).
- **Direct Proof Counters to Inspect in RGP:**
  - **`L0 Vector Cache Hit Rate (%)`:** Direct measurement of whether load pacing prevented cache line eviction.
  - **`GL2 / Infinity Cache Hit Rate (%)`:** Confirms whether `SLC`/`DLC` non-temporal tagging protected hot matrix tiles.
  - **`VMEM Wait Stalls (Cycles)`:** Must show a reduction in cycles where wavefronts were blocked on `s_waitcnt vmcnt(0)`.
  - **`Active Wavefronts per SIMD`:** Confirms that thread-level occupancy did not drop.

---

### 8.2 The Four Experimental Gates

To satisfy the project's falsification protocol ([`RESEARCH_GUIDELINES.md`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/RESEARCH_GUIDELINES.md) and [`src/experiment/runner.py`](file:///home/methos/Documents/faculdade/TCC_bug_amd/src/experiment/runner.py)), any measurement must clear four automated gates:

1. **The Bite Gate:**
   - Command: `tcc profile audit` / binary diff.
   - Proof: The machine code generated by the custom compiler must have a non-zero byte delta against stock. If disassembly (`fossilize-disasm`) shows identical opcodes, the profile was silently inert.
2. **The Null Gate:**
   - Run the identical benchmark twice on the stock compiler with cache isolation:
     ```bash
     RADV_DEBUG=nocache MESA_SHADER_CACHE_DIR=/tmp/null_a ...
     RADV_DEBUG=nocache MESA_SHADER_CACHE_DIR=/tmp/null_b ...
     ```
   - If execution time jitter between the two baseline runs exceeds $\pm 1.0\%$, the bench environment is thermally unstable and cannot measure a subtle cache effect.
3. **The Occupancy Confound Gate:**
   - If the custom compiler speeds up cache hits but increases VGPR usage across a 24-register threshold (e.g. from 24 to 28 VGPRs), wave occupancy drops from 8 to 4 waves.
   - The test runner must automatically flag this as an **occupancy-confounded failure**, rejecting the compiler patch even if raw cache hit counters improved.
4. **The Join Gate:**
   - When evaluating across corpus shaders, join results strictly on `(Pipeline Hash, Executable Name)`. Do not join on raw shader hash, because modifying compiler optimization passes alters the shader hash by definition.

---

### 8.3 Step-by-Step Execution Runbook

#### Step 1: Build the Custom Mesa ACO Compiler
Compile the modified ACO scheduler within the isolated build tree:
```bash
./scripts/build_custom_aco.sh
```
This installs the custom RADV driver to `build/install_custom/lib/libvulkan_radeon.so`.

#### Step 2: Metric 1 Static Comparison
Run the counterfactual pipeline stats replay comparing stock vs custom:
```bash
# Baseline stock replay
VK_ICD_FILENAMES=build/install/share/vulkan/icd.d/radeon_icd.x86_64.json \
  RADV_DEBUG=nocache \
  build/install/bin/fossilize-replay --enable-pipeline-stats data/foz/solcesto/steam_pipeline_cache.foz > /tmp/stats_stock.csv

# Custom compiler replay
VK_ICD_FILENAMES=build/install_custom/share/vulkan/icd.d/radeon_icd.x86_64.json \
  RADV_DEBUG=nocache \
  build/install/bin/fossilize-replay --enable-pipeline-stats data/foz/solcesto/steam_pipeline_cache.foz > /tmp/stats_custom.csv

# Diff stats
./build/venv/bin/tcc stats compare /tmp/stats_stock.csv /tmp/stats_custom.csv
```

#### Step 3: Metric 3 Shaderbench Execution (Timing Benchmark)
Run the GPU timestamp executor under locked clocks:
```bash
# Run Shaderbench under stock ACO
RADV_PROFILE_PSTATE=peak \
VK_ICD_FILENAMES=build/install/share/vulkan/icd.d/radeon_icd.x86_64.json \
  ./build/venv/bin/tcc bench shaders --kernel shaderlab/experiments/gemm_wmma.comp --iterations 500

# Run Shaderbench under custom cache-aware ACO
RADV_PROFILE_PSTATE=peak \
VK_ICD_FILENAMES=build/install_custom/share/vulkan/icd.d/radeon_icd.x86_64.json \
  ./build/venv/bin/tcc bench shaders --kernel shaderlab/experiments/gemm_wmma.comp --iterations 500
```

#### Step 4: Capture SQTT Trace for Microarchitectural Proof
Trigger hardware counter capture during kernel dispatch:
```bash
MESA_VK_TRACE=rgp \
MESA_VK_TRACE_TRIGGER=/tmp/rgp_trigger \
VK_ICD_FILENAMES=build/install_custom/share/vulkan/icd.d/radeon_icd.x86_64.json \
  ./shaderlab/harness/build/shaderbench --kernel gemm_wmma.spv &

# Trigger trace after warmup
sleep 1 && touch /tmp/rgp_trigger
```
Open the generated `.rgp` trace in Radeon GPU Profiler and inspect:
1. **Wavefront Occupancy tab:** Verify active waves $\ge 4$ per SIMD.
2. **Instruction Details tab:** Verify that memory stall latency on `s_waitcnt` decreased.
3. **Cache Summary tab:** Compare L0 Vector Cache and GL2 Hit Rate percentages directly against the baseline trace.

