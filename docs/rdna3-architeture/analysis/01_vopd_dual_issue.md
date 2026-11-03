# RDNA3 Architectural Analysis: VOPD Dual-Issue Vector Architecture

- **Scope:** AMD RDNA3 (Navi 3x) / `gfx1101` (Radeon RX 7800 XT)
- **Compiler Backend:** Valve Mesa ACO (`lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp`)
- **Category:** Instruction Level Parallelism & Dual-Issue Execution

---

## 1. Architectural Overview & AMD Declarations

In RDNA3 (`GFX11`), AMD introduced the **VOPD (Dual-issue Vector)** instruction encoding format. According to the *AMD RDNA3 Instruction Set Architecture (ISA) Reference Guide* (§7.6):

1. **Dual-Issue Capability:** A single 64-bit VOPD instruction encodes two independent vector arithmetic operations:
   - **X-Operation (OPX):** Primary execution slot.
   - **Y-Operation (OPY):** Secondary execution slot.
2. **Theoretical Throughput:** Claims up to **2x FP32 and INT32 compute throughput** on compatible execution sequences in Wave32 mode.
3. **Hardware Constraints:**
   - **Wave Size:** VOPD is strictly supported in **Wave32** mode only (`program->wave_size == 32`). Wave64 cannot dual-issue.
   - **Destination Parity:** One instruction destination must be an **even-numbered VGPR** (bank 0 or 2), and the other destination must be an **odd-numbered VGPR** (bank 1 or 3).
   - **Source Operand Banks:** Vector General Purpose Registers (VGPRs) are organized into 4 banks. Each operand slot (`SRC0`, `SRC1`, `SRC2`) maps to dedicated read ports. Operands cannot access the same physical bank through the same port simultaneously unless reading the exact same register.
   - **Literals & SGPRs:** At most one 32-bit literal constant is allowed across both operations (must be shared). At most one Scalar GPR (SGPR) is allowed across both operations.
   - **Opcode Asymmetry (Table 14):** OPX supports 13 opcodes; OPY supports 16 opcodes. Integer operations (`v_dual_add_nc_u32`, `v_dual_lshlrev_b32`, `v_dual_and_b32`) are restricted exclusively to the OPY slot.

---

## 2. Valve Mesa ACO Implementation

In Mesa's ACO compiler, VOPD support is implemented in `aco_scheduler_ilp.cpp`:

```cpp
void schedule_vopd(Program* program)
{
   if (program->gfx_level < GFX11 || program->wave_size != 32)
      return;

   SchedILPContext ctx = {program};
   ctx.is_vopd = true;

   for (Block& block : program->blocks) {
      auto it = block.instructions.rbegin();
      auto insert_it = block.instructions.rbegin();
      do_schedule(ctx, insert_it, it, block.instructions.rbegin(), block.instructions.rend());
      block.instructions.erase(block.instructions.begin(), insert_it.base());
   }
}
```

### Key Valve Implementation Details:
1. **Phase Ordering:** `schedule_vopd` runs **after** Register Allocation (`aco_register_allocation.cpp`) and hardware instruction lowering, but **before** general ILP scheduling and waitcnt insertion.
2. **Legality Checks:**
   - Enforces destination parity: `(a.is_dst_odd == b.is_dst_odd)` triggers immediate rejection (`vopd_incompatible`).
   - Bank conflict detection: Uses bank masks `{0x3, 0x3, 0x1}` across ports 0, 1, 2.
   - Commutative operand swapping: If direct bank conflict occurs, ACO attempts to swap `src0` and `src1` of commutative opcodes (`are_src_banks_compatible(..., swap=true)`).
3. **Blindness of Prior Passes:** Register allocation is completely unaware of VOPD. Registers are colored based solely on liveness intervals and affinity for sub-dword packing, without alternating parity or distributing across banks.

---

## 3. Empirical Findings & Project Measurements

### 3.1 Static Corpus Replay (Sol Cesto, 410 Shaders)
In our static compilation experiment (E2.2) contrasting `stock` (A, Wave64), `stock-wave32` (B, Wave32 + VOPD), and `stock-wave32-novopd` (C, Wave32 without VOPD):
- **Pairing Volume:** 3,513 VOPD pairs formed across 328/410 shaders (155 vertex, 169 fragment, 4 compute).
- **Exact Parity Identity:** The identity $\text{VALU}(C) - \text{VALU}(B) = \text{VOPD}(B)$ holds bit-for-bit across all 410 stages.
- **Instruction vs Code Size Paradox:**
  - Instructions: 42,699 (B) vs 45,693 (C) $\to$ **2,994 fewer instructions** (-6.55%).
  - Code Size: 269,488 bytes (B) vs 268,116 bytes (C) $\to$ **1,372 more bytes** (+0.51%).
  - VOPD bundles require 8 bytes (64-bit), while individual VOP2 instructions require 4 bytes. Due to alignment and padding, dual-issue does not guarantee smaller code.

### 3.2 Dynamic Canary Execution on Hardware (RX 7800 XT / `gfx1101`)
Dynamic execution of isolated FP32 compute kernels (`tcc-canary`) on real hardware revealed:
- **Treatment/Control Ratio:**
  - Work budget 4,096 $\times$ 100: $t(B) / t(C) = 1.0864$ [1.0831, 1.0894] $\to$ **8.64% regression** with VOPD.
  - Work budget 8,192 $\times$ 200: $t(B) / t(C) = 1.1022$ [1.0986, 1.1107] $\to$ **10.22% regression** with VOPD.
- Both executions passed bit-exact independent CPU oracle verification across all invocations.
- Controls (zero-work, partial-write, corrupted-output) confirmed runner integrity.

---

## 4. Probable Architectural Explanations

Why does dual-issue VOPD cause a runtime regression in compute workloads despite reducing instruction count?

1. **Operand Read Port Serialization:**
   In RDNA3's Dual Compute Unit (WGP), the physical VGPR register file uses single-ported SRAM banks. When two instructions in a VOPD bundle execute concurrently, up to 4 to 6 vector registers must be sampled. Even when bank masks differ, read bus contention between the two SIMD halves can serialize operand delivery into the execution units.
2. **Issue Queue Blocking & Inflexible Scheduling:**
   Single-issue VOP2 instructions allow the hardware wavefront scheduler to interleave independent instructions from other wavefronts during multi-cycle ALU latency. Packing two instructions into a rigid VOPD bundle monopolizes issue slots, preventing fine-grained latency-hiding across wavefronts.
3. **Register Bank Pressure from Unaware Allocation:**
   Because ACO's register allocator assigns registers before VOPD pairing, candidate pairs that squeeze through the legality check often sit on the edge of bank availability, increasing subsequent operand-collector stalls.

---

## 5. Actionable Compiler Interventions & Fixes

1. **Heuristic-Driven VOPD Scheduling (Cost Model):**
   - Inhibit VOPD pairing in compute shaders where loop bodies have high arithmetic density and zero memory stall cycles.
   - Implement `ACO_DEBUG=novopd_compute` in Mesa.
2. **VOPD-Aware Register Allocation:**
   - In `aco_register_allocation.cpp`, introduce parity and bank affinity hints. When two SSA values are computed in adjacent instructions, allocate one to an even VGPR and one to an odd VGPR with differing bank IDs modulo 4.
3. **Post-RA Bank Divergence Optimizer:**
   - If two instructions conflict on operand ports, use register renaming (via free registers) to resolve bank collisions before falling back to scalar VOP2 emission.
