---
name: vopd-bank-audit
description: "Audit candidate instruction sequences and compiled shaders for RDNA3 VOPD operand bank conflicts, destination parity legality, and commutative swap opportunities."
---

# Skill Specification: `vopd-bank-audit`

## Purpose & Scope
This skill analyzes disassembled shader code or intermediate representation (IR) to identify why candidate vector arithmetic instructions succeeded or failed to pair into VOPD dual-issue bundles.

## Operational Procedure

### Step 1: Extract Vector ALU Instruction Sequences
From a compiled shader's disassembly:
```bash
grep -E "v_add_f32|v_mul_f32|v_fmac_f32|v_dual_" shader.asm > candidates.txt
```

### Step 2: Automated Bank and Parity Verification
For each pair of consecutive independent instructions, invoke `vopd_bank_checker.py`:
```bash
python3 docs/rdna3-architeture/tools/vopd_bank_checker.py --check "v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6"
```

### Step 3: Classify Rejection Causes
If a candidate pair failed to form, classify the rejection into one of four failure modes:
1. **Parity Collision:** Both destination registers have identical parity (both even or both odd).
2. **Port Bank Collision:** Operands on `src0` or `src1` belong to the same bank modulo 4 and cannot be resolved by swapping.
3. **Opcode Restriction:** One of the opcodes is not in Table 14 or an integer opcode was placed in OPX.
4. **Literal/SGPR Limit:** Operations require more than one distinct 32-bit literal or more than one SGPR.

### Step 4: Propose Register Renaming or Scheduling Fix
- If rejected due to Parity Collision: Recommend assigning one instruction destination to an odd register.
- If rejected due to Bank Collision: Recommend swapping commutative operands or recoloring register banks.
