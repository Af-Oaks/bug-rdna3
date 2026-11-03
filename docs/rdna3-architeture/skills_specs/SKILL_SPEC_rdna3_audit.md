---
name: rdna3-audit
description: "Audit RDNA3 ISA instructions, hazards, and compiler passes against AMD specifications, Valve Mesa ACO source, and empirical hardware findings."
---

# Skill Specification: `rdna3-audit`

## Purpose & Scope
This skill provides an automated, rigorous procedure to verify and audit any RDNA3 (`GFX11`) instruction, driver behavior, or architectural claim. It connects the 36-entry audit matrix with live source verification and disassembly analysis.

## Triggering Conditions
- When evaluating whether an observed compiler output matches AMD's official ISA reference guide.
- When inspecting an undocumented instruction or hazard workaround in Mesa ACO (`lib/mesa/src/amd/compiler/`).
- When introducing a new architectural behavior or claim into the research corpus.

## Operational Procedure

### Step 1: Query the Audit Matrix
Run the audit matrix CLI to check if the behavior is already cataloged:
```bash
python3 docs/rdna3-architeture/tools/audit_matrix.py --query "<TARGET_OPCODE_OR_KEY>"
```

### Step 2: Source Cross-Verification
1. **AMD ISA Check:** Inspect `AMD RDNA3 ISA Reference Guide` (§5 for control flow/delays, §7 for VALU/VOPD, §8 for memory).
2. **Valve ACO Check:** Grep the Mesa source tree:
   ```bash
   grep -rn "<TARGET_OPCODE>" lib/mesa/src/amd/compiler/
   ```
   Inspect `README-ISA.md` for documented hardware errata or undocumented hazards.

### Step 3: Bank & Parity Legality Check
If the instruction is a VOPD dual-issue candidate:
```bash
python3 docs/rdna3-architeture/tools/vopd_bank_checker.py --check "<DISASSEMBLED_VOPD_INSTRUCTION>"
```

### Step 4: Record Audit Result
If a new discrepancy is discovered or an existing entry needs refinement, update `docs/rdna3-architeture/tools/generate_audit_csv.py` and regenerate the master matrix:
```bash
python3 docs/rdna3-architeture/tools/generate_audit_csv.py
python3 docs/rdna3-architeture/tools/audit_matrix.py --validate
```
