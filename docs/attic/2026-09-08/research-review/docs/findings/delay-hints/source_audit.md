# S_DELAY_ALU Source Audit: Pinned Mesa ACO and AMD RDNA3 ISA Manual

- **Date:** 2026-09-07
- **Investigator:** P2 Agent (A1-11 Delay Hints Investigation)
- **Target Microarchitecture:** AMD RDNA3 (Navi 32 / gfx1101, RX 7800 XT)
- **Pinned Mesa Tree:** `lib/mesa` commit `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` (clean working tree)
- **Pinned ISA Manual:** AMD RDNA 3 Instruction Set Architecture Reference Guide, Feb 2023 (`rdna3-shader-instruction-set-architecture-feb-2023_0.pdf`, 610 physical pages / 600 numbered pages)

---

## 1. Architectural Motivation and Semantics

In previous architectures (RDNA1/RDNA2), the SIMD frontend used hardware interlocks and scoreboards to track VALU data dependencies. In RDNA3 (GFX11+), hardware interlocks for ALU-to-ALU dependencies were streamlined: while hardware scoreboarding still prevents incorrect execution (semantic correctness is guaranteed even without hints), issuing an ALU instruction with an unresolved operand dependency causes the wave to stall in the ALU pipeline. When stalled, the SIMD frontend does **not** automatically switch to issuing instructions from another ready wave.

`S_DELAY_ALU` is a software scheduling hint instruction introduced on GFX11+. It informs the instruction issue logic of pending producer-consumer dependencies, allowing the frontend to switch execution to another eligible wave instead of stalling the ALU.

### Key Semantics
1. **Correctness Non-Obligation:** Both the RDNA3 ISA manual (§5.7, p. 44) and ACO source (`aco_insert_delay_alu.cpp:26-27`) state that `S_DELAY_ALU` is optional. Omitting it preserves program correctness; hardware scoreboards prevent data corruption, but multi-wave concurrency is degraded.
2. **Zero-Cycle Execution:** `S_DELAY_ALU` can execute in parallel with the preceding instruction in zero issue cycles (§5.7, p. 44; §16.5, p. 237).
3. **Replacement Semantics:** If an `S_DELAY_ALU` is encountered before previous dependency info is consumed, the new instruction completely replaces the old dependency info (§5.7, p. 45). Two separate dependencies on the same subsequent instruction must be packed into a single `S_DELAY_ALU` op.
4. **Wave64 Handling:** The compiler may not statically know whether an instruction takes 1 or 2 issue passes (due to runtime `EXEC` mask state). `S_DELAY_ALU` encodes dependency type and distance rather than a raw cycle count so the hardware sequencer applies the correct delay depending on actual active passes (§5.7, p. 44; §16.5, p. 237).

---

## 2. Pinned Mesa ACO Implementation Audit

### 2.1 Pipeline Placement (`aco_interface.cpp`)

In the ACO compilation pipeline (`aco_interface.cpp:168-178` and `291-299`), delay hint insertion and combination occur late in the backend pipeline:

```text
insert_waitcnt(program.get());          // Memory waits (s_waitcnt)
insert_NOPs(program.get());             // Required hardware NOPs / hazards
if (program->gfx_level >= GFX11)
    insert_delay_alu(program.get());    // 1. Emit s_delay_alu per dependency
if (program->gfx_level >= GFX10)
    form_hard_clauses(program.get());   // 2. Form memory hard clauses (s_clause)
if (program->gfx_level >= GFX11)
    combine_delay_alu(program.get());   // 3. Merge adjacent s_delay_alu using INSTSKIP
```

**Key Observation:** `form_hard_clauses` runs between `insert_delay_alu` and `combine_delay_alu`.

### 2.2 Dependency Generation and Tracking (`aco_insert_delay_alu.cpp`)

The pass maintains a per-block context `delay_ctx` tracking physical registers (`gpr_map`) and their pending delays via `alu_delay_info`:

```cpp
struct alu_delay_info {
    static constexpr int8_t valu_nop = 5;    // Max VALU wait distance + 1
    static constexpr int8_t trans_nop = 4;   // Max Trans wait distance + 1

    int8_t valu_instrs = valu_nop;           // VALU distance (0..4)
    int8_t valu_cycles = 0;
    int8_t trans_instrs = trans_nop;         // Trans distance (0..3)
    int8_t trans_cycles = 0;
    int8_t salu_cycles = 0;                  // SALU cycles (1..3)
    bool lane_mask_forwarding = true;
};
```

1. **Tracked Producers (`gen_alu`, :226-261):**
   - **VALU:** Sets `valu_instrs = 0`, `valu_cycles = cycle_info.latency`.
   - **Transcendental VALU:** Sets `trans_instrs = 0`, `trans_cycles = cycle_info.latency`. Double-precision transcendental (`valu_double_transcendental`) is explicitly excluded and treated as regular VALU (commit `b60bff04296`).
   - **SALU:** Tracks `salu_cycles = cycle_info.latency`. Note: SALU does not track instruction distance (`salu_instrs`), only remaining issue cycles.
2. **Implicit Hardware Wait Cancellation (`kill_alu`, :170-205):**
   - If instructions contain implicit counter waits (`depctr_wait`), such as `va_vdst`, `va_sdst`, `va_vcc`, `sa_sdst`, `sa_exec`, `va_exec`, ACO zeroes out the pending cycles in `gpr_map` and does not emit `s_delay_alu`.
3. **Consumer Checking (`check_alu`, :126-152):**
   - GPR operands are checked against `gpr_map`.
   - **Lane Mask Forwarding:** Forwarding is bypassed for `v_cndmask_b32` / `v_cndmask_b16` / `v_dual_cndmask_b32` on operand 2 (condition mask), allowing early execution without delay.
4. **Aging and Expiring (`update_alu`, :154-167):**
   - After each instruction, `valu_instrs` increments if VALU, `trans_instrs` increments if Trans, and cycle counters decrement by `issue_cycles`.
   - When `valu_instrs >= 5` or cycles reach 0, the entry is dropped (`fixup()`).

### 2.3 Hint Emission (`emit_delay_alu`, :264-288)

When a dependency is detected at an instruction boundary, ACO constructs the 16-bit immediate `imm`:

```cpp
uint32_t imm = 0;
if (delay.trans_instrs != delay.trans_nop) {
    imm |= (uint32_t)alu_delay_wait::TRANS32_DEP_1 + delay.trans_instrs - 1;
}
if (delay.valu_instrs != delay.valu_nop) {
    imm |= ((uint32_t)alu_delay_wait::VALU_DEP_1 + delay.valu_instrs - 1) << (imm ? 7 : 0);
}
if (delay.salu_cycles && imm <= 0xf) {
    unsigned cycles = std::min<uint8_t>(3, delay.salu_cycles);
    imm |= ((uint32_t)alu_delay_wait::SALU_CYCLE_1 + cycles - 1) << (imm ? 7 : 0);
}
```

- **Packing Rule:** `imm` packs at most two conditions. If `imm == 0`, condition 1 is placed in `INSTID0` (bits 3:0). If `imm != 0`, condition 2 is shifted left 7 bits into `INSTID1` (bits 10:7).
- **Priority & Dropping:** Priority order is Trans > VALU > SALU. If all three are active, `imm > 0xf` after Trans and VALU, so SALU is silently dropped (`imm <= 0xf` check fails).
- **Initial Skip:** When emitted by `emit_delay_alu`, `INSTSKIP` is 0 (`INSTSKIP_SAME`), meaning both conditions apply to the single instruction immediately following `s_delay_alu`.

### 2.4 Hint Combination (`combine_delay_alu`, :366-392)

ACO scans instructions within each basic block to merge consecutive single-dependency `s_delay_alu` instructions into a single dual-dependency instruction:

```cpp
uint16_t imm = instr->salu().imm;
int skip = i - prev_delay_alu - 1;
if (imm >> 7 || prev_delay_alu < 0 || skip >= 6) {
    if (imm >> 7 == 0)
        prev_delay_alu = i;
    block.instructions[i++] = std::move(instr);
    continue;
}
block.instructions[prev_delay_alu]->salu().imm |= (skip << 4) | (imm << 7);
prev_delay_alu = -1;
```

- `skip` is the number of real instructions between `prev_delay_alu` and the current `s_delay_alu`.
- `skip = 1` sets `INSTSKIP_NEXT` (0x1), applying `INSTID1` to the next instruction.
- `skip = 2..5` sets `INSTSKIP_SKIP_1..SKIP_4` (0x2..0x5).
- If `skip >= 6`, the hardware limit is exceeded; combination is aborted, and both `s_delay_alu` remain independent.

### 2.5 Long Branch Relaxation Safety (`aco_assembler.cpp:1620-1621`)

During branch relaxation (`emit_long_jump`), when inserting a branch instruction into a block:
```cpp
else if (instr->opcode == aco_opcode::s_delay_alu)
    skip = ((instr->salu().imm >> 4) & 0x7) + 1;
```
ACO ensures that compiler-inserted branch instructions do not split an `s_delay_alu` dependency window.

---

## 3. Instruction Encoding and Manual Cross-Check

### 3.1 Field Layout (`SOPP` Format, Opcode `0xbf87`)

| Bits | Field | Width | Description |
|---|---|---|---|
| `3:0` | `INSTID0` | 4 bits | Primary dependency condition |
| `6:4` | `INSTSKIP` | 3 bits | Skip count before 2nd dependency applies |
| `10:7` | `INSTID1` | 4 bits | Secondary dependency condition |
| `15:11` | Reserved | 5 bits | Must be zero |

### 3.2 Dependency Codes (`INSTID0`, `INSTID1`)

| Code (Hex) | Enumeration Name | Manual §5.7 Description | Manual §16.5 Description | ACO Enum / Emission Status |
|---|---|---|---|---|
| `0x0` | `NO_DEP` | No dependency | No dependency on any prior instruction | `NO_DEP` (0) |
| `0x1` | `VALU_DEP_1` | Previous VALU 1 back | Previous VALU 1 back | `VALU_DEP_1` (1), emitted |
| `0x2` | `VALU_DEP_2` | Previous VALU 2 back | Previous VALU 2 back | `VALU_DEP_2` (2), emitted |
| `0x3` | `VALU_DEP_3` | Previous VALU 3 back | Previous VALU 3 back | `VALU_DEP_3` (3), emitted |
| `0x4` | `VALU_DEP_4` | Previous VALU 4 back | Previous VALU 4 back | `VALU_DEP_4` (4), emitted |
| `0x5` | `TRANS32_DEP_1` | Previous trans. VALU (errata: "1-4 back") | Previous TRANS32 1 back | `TRANS32_DEP_1` (5), emitted |
| `0x6` | `TRANS32_DEP_2` | Previous trans. VALU | Previous TRANS32 2 back | `TRANS32_DEP_2` (6), emitted |
| `0x7` | `TRANS32_DEP_3` | Previous trans. VALU | Previous TRANS32 3 back | `TRANS32_DEP_3` (7), emitted |
| `0x8` | `FMA_ACCUM_CYCLE_1` | Reserved | Single cycle penalty for FMA accumulation (reserved) | Defined in ACO enum, **never emitted** |
| `0x9` | `SALU_CYCLE_1` | Wait 1-3 cycles for previous SALU ops | 1 cycle penalty for prior SALU | `SALU_CYCLE_1` (9), emitted |
| `0xa` | `SALU_CYCLE_2` | Wait 1-3 cycles for previous SALU ops | 2 cycle penalty for prior SALU (reserved) | `SALU_CYCLE_2` (10), emitted |
| `0xb` | `SALU_CYCLE_3` | Wait 1-3 cycles for previous SALU ops | 3 cycle penalty for prior SALU (reserved) | `SALU_CYCLE_3` (11), emitted |
| `0xc..0xf` | `RESERVED` | Reserved | Reserved | Not defined / never emitted |

### 3.3 Skip Codes (`INSTSKIP`)

| Code (Hex) | Mnemonic | Manual Description | ACO Behavior |
|---|---|---|---|
| `0x0` | `SAME` | Apply 2nd dependency to same instruction (2 dependencies on one instruction) | Emitted by `emit_delay_alu` when packing 2 dependencies for next instruction |
| `0x1` | `NEXT` | Apply 2nd dependency to next instruction (no skip) | Emitted by `combine_delay_alu` when `skip == 1` |
| `0x2` | `SKIP_1` | Skip 1 instruction then apply dependency | Emitted by `combine_delay_alu` when `skip == 2` |
| `0x3` | `SKIP_2` | Skip 2 instructions then apply dependency | Emitted by `combine_delay_alu` when `skip == 3` |
| `0x4` | `SKIP_3` | Skip 3 instructions then apply dependency | Emitted by `combine_delay_alu` when `skip == 4` |
| `0x5` | `SKIP_4` | Skip 4 instructions then apply dependency | Emitted by `combine_delay_alu` when `skip == 5` |
| `0x6` | `RESERVED` | Reserved | Combination aborted if `skip >= 6` |
| `0x7` | `RESERVED` | Reserved | Combination aborted if `skip >= 6` |

---

## 4. Resolution of Manual vs Source Discrepancies

| Topic | Manual Conflict / Discrepancy | ACO Resolution | Assessment & Thesis Finding |
|---|---|---|---|
| **Transcendental Count** | Table 19 (§5.7) states codes 5-7 mean "previous trans. VALU 1-4 back" (3 codes for 4 distances). §16.5 gives codes 5, 6, 7 as 1, 2, 3 back. | ACO uses `trans_nop = 4`, mapping distances 1, 2, 3 to codes 5, 6, 7. Distance 4 is treated as no dependency. | Table 19 contains a typographical error; §16.5 and ACO implementation are consistent and authoritative. |
| **SALU Cycle Reservation** | §16.5 lists codes `0xa` (`SALU_CYCLE_2`) and `0xb` (`SALU_CYCLE_3`) as `(reserved)`. Table 19 lists codes 9-11 as "Wait 1-3 cycles for previous SALU ops". | ACO implements and emits codes 9, 10, and 11 via `SALU_CYCLE_1 + cycles - 1` (where `cycles` is clamped to 3). | Hardware supports all 3 codes as documented in Table 19; §16.5 "(reserved)" annotations are stale documentation artifacts. |
| **FMA Accumulation** | §16.5 defines `0x8` as `INSTID_FMA_ACCUM_CYCLE_1 (reserved)`. Table 19 lists `0x8` as `Reserved`. | ACO includes `FMA_ACCUM_CYCLE_1` in `enum class alu_delay_wait` and in `aco_print_ir.cpp`, but `gen_alu()` / `emit_delay_alu()` never emit code 8. | Verified ungenerated by pinned ACO. Any occurrence in wild ISA would indicate LLVM or proprietary compiler origin. |
| **Clause Restrictions** | §16.5 (p. 244) lists `S_DELAY_ALU` as an "internal instruction" that does *not* interrupt an `S_CLAUSE`. However, §16.5 (pp. 245, 246) explicitly states `S_DELAY_ALU must not appear inside a clause` and `is illegal inside of a clause created by S_CLAUSE`. §5.7 (p. 54) states `S_DELAY_ALU should not be used within VALU clauses`. | ACO only forms memory clauses (SMEM, VMEM, Flat, MIMG, BVH in `aco_form_hard_clauses.cpp`). It never creates VALU clauses. | The manual contradicts itself across two consecutive pages. ACO avoids the hazard entirely by never issuing VALU clauses and never placing delay hints between memory operations. |
| **Test Coverage** | Compiler test suites routinely cover hazard mitigations. | Pinned `lib/mesa/src/amd/compiler/tests/` contains **zero** unit tests for `insert_delay_alu` or `combine_delay_alu`. | `s_delay_alu` emission and combination in ACO are completely unexercised by compiler unit tests; verification relies solely on end-to-end driver runs and external shader suites. |

---

## 5. Supported and Unsupported Claims Table

| Claim | Status | Evidence / Authority | Limits |
|---|---|---|---|
| `S_DELAY_ALU` is required for execution correctness | **REFUTED** | RDNA3 ISA Manual §5.7; `aco_insert_delay_alu.cpp:26-27` | Omitting hints preserves correctness; hardware scoreboards prevent hazards, but wavefront issue stalls in ALU. |
| `S_DELAY_ALU` consumes issue cycles | **REFUTED** | RDNA3 ISA Manual §5.7, §16.5 | Executes in zero cycles in parallel with preceding instruction when issue slots permit. |
| Counting hints directly measures stall cycles | **REFUTED** | METRICS.md:79; `aco_insert_delay_alu.cpp:26-29` | Static hint density reflects compiler-identified producer distances, not realized GPU execution stall time. |
| Pinned ACO emits all 16 legal dependency codes | **REFUTED** | `aco_builder_h.py:129-142`; `aco_insert_delay_alu.cpp:264-288` | Emits codes 1..7 and 9..11. Never emits 0 (in instid0), 8 (`FMA_ACCUM`), or 12..15 (reserved). |
| Pinned ACO combines hints across basic blocks | **REFUTED** | `aco_insert_delay_alu.cpp:366-392` | `combine_delay_alu` operates strictly within individual basic blocks (`for (Block& block : program->blocks)`). |
| Pinned ACO tracks loop-carried ALU dependencies | **SUPPORTED** | `aco_insert_delay_alu.cpp:312-331, 347-352` | `handle_loop_latch()` inspects loop latch blocks before the header to preserve loop-carried hazard state. |
| Pinned ACO combines up to 5 intervening instructions | **SUPPORTED** | `aco_insert_delay_alu.cpp:380` (`skip >= 6` aborts) | Hardware `INSTSKIP` allows skipping up to 4 instructions (`SKIP_4`), spanning up to 5 intervening instruction slots. |
| Pinned ACO drops SALU delay if Trans and VALU conflict | **SUPPORTED** | `aco_insert_delay_alu.cpp:276-282` | If both Trans and VALU conditions are queued (`imm > 0xf`), SALU condition is dropped due to 2-slot instruction limit. |
