# RDNA3 Architectural Analysis: Memory & Cache Hierarchy, Coherency Bits & Cache-Thrashing Mitigation

- **Scope:** AMD RDNA3 (Navi 3x) / `gfx1101` (Radeon RX 7800 XT)
- **Compiler Backend:** Valve Mesa ACO / RADV (`lib/mesa/src/amd/common/ac_shader_util.c`, `aco_form_hard_clauses.cpp`)
- **Category:** Memory Subsystem, Cache Bypassing, Hardware Clauses & GEMM Thrashing

---

## 1. RDNA3 Memory Hierarchy Architecture

AMD RDNA3 implements a four-tier cache hierarchy designed to service high-bandwidth compute and rasterization pipelines:

```
[ SIMD Vector Units ]
         │
    ┌────┴────────────────────────┐
    ▼                             ▼
[ L0 Instruction Cache ]    [ L0 Vector Data Cache ]  (16KB–32KB per Dual Compute Unit / WGP)
         │                             │
         └──────────────┬──────────────┘
                        ▼
             [ L1 Shader Array Cache ]  (128KB per Shader Array, shared across WGPs)
                        │
                        ▼
             [ L2 Device Cache ]        (3MB–6MB unified GPU-wide)
                        │
                        ▼
             [ MALL / Infinity Cache ]  (32MB–64MB on Navi 32/31)
                        │
                        ▼
             [ GDDR6 VRAM ]             (256-bit bus, up to 624 GB/s on RX 7800 XT)
```

---

## 2. Coherency Bits on GFX11: GLC, DLC, SLC

In RDNA3, AMD altered the behavior and bitfield placement of memory coherency flags in vector memory instructions (`BUFFER_LOAD_*`, `GLOBAL_LOAD_*`, `IMAGE_LOAD_*`).

### 2.1 The Flags Defined:
- **`GLC` (Globally Coherent):** Controls **L0 cache** residency. Setting `GLC = 1` bypasses the L0 vector data cache and fetches directly from the L1 Shader Array cache.
- **`DLC` (Device Level Coherent):** Controls **L1 cache** residency. Setting `DLC = 1` bypasses the 128KB L1 cache and routes requests directly to the L2 device cache.
- **`SLC` (System Level Coherent):** Controls **L2 & MALL** retention. Setting `SLC = 1` marks the transfer as **non-temporal** (streaming). Lines hit-evict from L1 and stream through L2 without displacing persistent cache contents.

### 2.2 Valve's Source Documentation & The Store-DLC Bug:
In `README-ISA.md:145-161`, Valve documented critical architectural quirks:
> *"The recommendation from AMD devs is to always set these two bits (`GLC` and `DLC`) at the same time, as it doesn't make too much sense to set them independently... Stores and atomics always bypass the L1 cache, so they don't support the DLC bit, and it shouldn't be set in these cases. Setting the DLC for these cases can result in graphical glitches or hangs."*

In `aco_assembler.cpp`, Mesa ACO explicitly clears the `DLC` bit on store and atomic opcodes on GFX11 to prevent GPU hangs.

---

## 3. Hardware Clauses (`s_clause`) & L0 Oversubscription

### 3.1 Mechanism:
AMD ISA §5.6 defines `s_clause <imm>` to bundle between 2 and 64 contiguous vector memory instructions. Hard clauses notify the memory controller that an uninterrupted burst of addresses is arriving, allowing the memory arbitration logic to keep the request pipeline saturated without re-arbitration.

### 3.2 The Thrashing Failure Mode:
ACO greedily forms memory clauses in `aco_form_hard_clauses.cpp`. While this maximizes Memory-Level Parallelism (MLP), it introduces severe cache thrashing:
- A wave issuing 16 clustered `v_load_b128` instructions requests:
  $$\text{Per-Wave Burst} = 16 \text{ loads} \times 16 \text{ bytes/thread} \times 32 \text{ lanes} = 8 \text{ KB}$$
- If 4 active waves on a WGP execute this clause simultaneously, they request **32 KB** of cache lines concurrently.
- Because RDNA3's L0 data cache is only 16KB to 32KB partitioned, this burst **completely flushes the cache**. The cache lines fetched by instruction 1 are evicted by instruction 16 before arithmetic units have retired instruction 1!

---

## 4. L0 Instruction Cache Thrashing from Unrolled VOPD

- **WGP I-Cache Limit:** RDNA3 Dual Compute Units share a 32KB L0 Instruction Cache among up to 8 active wavefronts.
- **VOPD Code Size Expansion:** While VOPD reduces instruction counts, 64-bit VOPD encodings alongside literal constants increase total binary size (+1,372 bytes in Sol Cesto).
- **The Failure Mode:** When NIR unrolls heavy compute loops 4x or 8x, the compiled loop body can exceed 32KB. In tight loops, wavefronts thrash the L0 I-cache lines on every iteration, leading to instruction fetch starvation.

---

## 5. Compile-Time Cache-Thrashing Mitigation in GEMM & Compute

Based on our architectural study (`docs/COMPILE_TIME_CACHE_AVOIDANCE.md`), five compile-time mechanisms can mitigate cache thrashing on RDNA3:

### 5.1 Static Non-Temporal Tagging (`SLC` & `DLC`):
- In matrix multiplication $C = A \times B$, matrix $C$ writebacks have zero temporal reuse.
- The compiler should attach `ACCESS_NON_TEMPORAL` (`SLC = 1`) to all writeback stores, preventing single-pass store data from evicting hot tiles of $A$ and $B$ from L1/L2.

### 5.2 Paced Memory Scheduling & Clause Capping:
- Rather than greedily clustering 16+ memory loads into an unbounded `s_clause`, the compiler should cap clause length:
  $$\sum_{i \in \text{clause}} \text{Bytes}_i \le \frac{\text{L0 Cache Capacity}}{\text{Predicted Active Waves}}$$
- Interleave memory loads with independent arithmetic to keep load-to-use distance bounded to L0 latency (~25 cycles).

### 5.3 Compiler-Synthesized LDS Double-Buffering:
- Decouple memory access from arithmetic by routing tile loads through LDS (`ds_write`).
- Inner matrix multiplication math (`v_wmma_*` or `v_fma_f32`) reads exclusively from LDS via `ds_read`.
- While the SIMD computes on tile $K$ in LDS, the memory controller streams tile $K+1$ into alternate LDS buffers, completely shielding the vector L0 cache from thrashing.

### 5.4 Operand-Position Register Cache Locality:
- RDNA3 register files feature an operand-position cache (`port * 4 + bank`).
- Scheduling consecutive instructions to read the same physical VGPR on the same operand slot hits this register cache, avoiding bank read conflicts and reducing memory fetch pressure.
