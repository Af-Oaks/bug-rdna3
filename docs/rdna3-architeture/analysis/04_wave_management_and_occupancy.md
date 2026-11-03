# RDNA3 Architectural Analysis: Wavefront Management, Register Allocation & Occupancy Dynamics

- **Scope:** AMD RDNA3 (Navi 3x) / `gfx1101` (Radeon RX 7800 XT)
- **Compiler Backend:** Valve Mesa ACO (`lib/mesa/src/amd/compiler/aco_register_allocation.cpp`, `aco_interface.cpp`)
- **Category:** Wavefront Scheduling, VGPR Allocator Dynamics & Phase Ordering

---

## 1. Wave32 versus Wave64 Architecture on RDNA3

RDNA3 Dual Compute Units (WGPs) feature SIMD32 vector pipelines. Each WGP contains:
- 4 SIMD32 execution units (2 per Compute Unit).
- Native support for both **Wave32** and **Wave64** execution modes.

### 1.1 Architectural Comparison:
| Architectural Feature | Wave32 Mode | Wave64 Mode |
|---|---|---|
| Threads per Wavefront | 32 lanes | 64 lanes |
| Execution Cycles per Instruction | 1 cycle per issue | 2 consecutive cycles (dual subvector) |
| Physical VGPRs per Thread | Up to 512 registers (16 banks) | Up to 256 registers (8 banks) |
| VOPD Dual-Issue Support | Supported (§7.6) | **Forbidden** (Hardware Incompatible) |
| Hardware Hazards Triggered | None of the Wave64-specific hazards | `VALUPartialForwardingHazard`, `VALUMaskWriteHazard` |
| Driver Default in RADV | Compute shaders | Graphics shaders (Vertex, Fragment) |

---

## 2. Register Allocation Pressure & Sol Cesto Findings

In our empirical corpus replay (Sol Cesto E2.2, 410 stages):
- **Contrasts Tested:** Profile A (`stock`, Wave64 default) vs Profile B (`stock-wave32`, Wave32 forced).
- **VGPR Demand Inflation:**
  - VGPR allocation increased by **+12 registers** in 217 executables.
  - Total VGPR demand increased by **+2,604 registers** (+6.35 avg across all 410 stages).
- **CU Wave Capacity Degradation:**
  - In 408 executables, physical wave slot capacity was 16 waves.
  - In 2 executables, physical wave slot capacity shifted from 12 $\to$ 16 waves due to subgroup size halving.
  - However, because Wave32 cuts the thread count per wave in half, 16 Wave32 waves represent only **512 active threads**, compared to 16 Wave64 waves representing **1,024 active threads**.
  - This halves the GPU's memory latency-hiding capability unless workgroup dispatch counts are doubled.

---

## 3. Compiler Phase-Ordering Blindness in Mesa ACO

A central discovery of our project is the **Phase-Ordering Blindness** between Register Allocation and VOPD Dual-Issue Scheduling in Mesa ACO:

```
[ Frontend: SPIR-V / NIR ]
           │
           ▼
[ ACO SSA Optimization ]
           │
           ▼
[ Register Allocation (RA) ]  <─── Completely blind to VOPD parity & bank rules!
           │
           ▼
[ Hardware Instruction Lowering ]
           │
           ▼
[ schedule_vopd() ]           <─── Tries to pair instructions with fixed registers!
           │
           ▼
[ ILP Scheduling & Hazard NOPs ]
```

### 3.1 The Failure Mode:
1. AMD hardware requires opposite parity: one destination register must be even ($v_{2k}$), and one destination register must be odd ($v_{2k+1}$).
2. In `aco_register_allocation.cpp`, registers are allocated sequentially based on live-range intervals. The allocator has no incentive to alternate even and odd registers for independent arithmetic instructions.
3. Consequently, over **60% of all potential arithmetic pairs** in Sol Cesto and canary tests were rejected by `schedule_vopd` simply because the allocator arbitrarily assigned both target registers to even (or odd) indices.
4. Furthermore, the allocator frequently packs operands into the same physical register bank, triggering bank read conflicts that force `schedule_vopd` to reject the pairing.

---

## 4. Actionable Compiler Interventions

1. **VOPD Affinity Hinting in Register Allocation:**
   - Extend `aco_register_allocation.cpp` to identify candidate VOPD pairs prior to register assignment.
   - Assign affinity pairs with opposite parity constraints: $(v_{\text{even}}, v_{\text{odd}})$.
2. **Occupancy-Bounded Register Budgeting:**
   - In Wave32 mode, cap live-range splitting so that VGPR allocation does not cross occupancy cliffs (e.g. 32, 48, 64 VGPRs per wave).
3. **Selective Wave-Size Profile Overrides:**
   - Only select Wave32 when static analysis predicts a VOPD pairing rate $> 25\%$ and memory latency can be satisfied by active wavefront occupancy.
