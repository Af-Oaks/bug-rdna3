# RDNA3 Architecture Behavior Audit & Ground-Truth Knowledge Base

This directory establishes the comprehensive architectural knowledge base comparing **AMD specifications**, **Valve Mesa ACO implementations**, and **our empirical hardware findings** on AMD RDNA3 (`gfx1101` / Radeon RX 7800 XT).

---

## 1. Directory Structure

```
docs/rdna3-architeture/
├── README.md                      # Master framework documentation (this file)
├── TABLE.md                       # Formatted Markdown export of the 36-entry audit matrix
├── rdna3_behavior_audit.csv       # Machine-readable 6-column audit matrix (RFC 4180 CSV)
│
├── analysis/                      # Comprehensive technical deep-dives
│   ├── 01_vopd_dual_issue.md      # VOPD dual-issue, parity rules, bank ports, compute regression
│   ├── 02_delay_hints_and_hazards.md # s_delay_alu, Table 19 errata, s_waitcnt_depctr, 8 GFX11 hazards
│   ├── 03_memory_cache_hierarchy.md  # L0/L1/L2/MALL, GLC/DLC/SLC bits, s_clause oversubscription
│   ├── 04_wave_management_and_occupancy.md # Wave32 vs Wave64, VGPR pressure, RA phase ordering
│   └── 05_toolchain_and_ecosystem.md # Mesa ACO vs LLVM, Fossilize FeatureFilter, parser fixes
│
├── tools/                         # Automated audit, verification, and decoding utilities
│   ├── generate_audit_csv.py      # Master CSV generator and canonical data source
│   ├── audit_matrix.py            # CLI query, schema validation, and markdown exporter
│   ├── vopd_bank_checker.py       # Standalone VOPD bank conflict & destination parity verifier
│   └── depctr_analyzer.py         # Bitfield decoder & hazard mapper for s_waitcnt_depctr
│
└── skills_specs/                  # Specifications for reusable research skills and tools
    ├── SKILL_SPEC_rdna3_audit.md  # Continuous architecture auditing procedure
    ├── SKILL_SPEC_canary_validate.md # Hardware clock locking & bit-exact canary qualification
    ├── SKILL_SPEC_vopd_bank_audit.md # VOPD candidate pair extraction and bank audit
    └── SKILL_SPEC_cache_avoidance_eval.md # rocprofv2 hardware counter profiling protocol
```

---

## 2. The 6 Core Columns of the Audit Matrix

Every architectural mechanism, instruction, hazard, or compiler behavior is evaluated across 6 rigorous columns:

1. **`what_is_being_observed`**: The specific opcode, hardware structure, compiler pass, or behavioral anomaly.
2. **`amd_declaration`**: Official vendor claims from the *AMD RDNA3 ISA Reference Guide* (R01), architecture whitepapers, patents, or developer documentation.
3. **`valve_declaration`**: The actual implementation in Valve's open-source Mesa ACO/RADV driver (`lib/mesa/src/amd/compiler/`), including code comments, commit history, and `README-ISA.md` errata.
4. **`our_findings`**: Empirical observations, benchmark results, bit-exact canary dispatches on `gfx1101`, static corpus analysis (Sol Cesto E2.2/E2.6), or disassembly audits.
5. **`probable_explanation`**: Root cause architectural analysis explaining the discrepancy between documentation, driver code, and silicon behavior.
6. **`what_can_be_fixed`**: Concrete, actionable interventions (compiler scheduling heuristics, custom ACO passes, register allocation hints, driver profiles, or microcode workarounds).

---

## 3. Summary of Major Discoveries

| Domain | Key Architectural Finding | Empirical Status |
|---|---|---|
| **VOPD Dual-Issue** | Forcing Wave32 allows VOPD pairing, but real hardware execution on RX 7800 XT (`gfx1101`) exhibits an **8.64% to 10.22% runtime regression** on compute loops due to operand port arbitration and issue slot locking. | Measured & Verified |
| **Register Allocation** | Mesa ACO executes Register Allocation **before** VOPD scheduling. RA is blind to parity and bank rules, causing over **60% of potential arithmetic pairs** to be rejected arbitrarily. | Source-Audited |
| **Delay Hints (`s_delay_alu`)** | `s_delay_alu` is strictly advisory power-saving guidance; hardware scoreboards enforce correctness. Table 19 in AMD's manual contains errata regarding transcendental delay bits. | Decoded (102k hints) |
| **Transcendental Delays** | Mesa ACO emits **zero transcendental delay hints** because `aco_insert_NOPs.cpp` inserts mandatory `s_waitcnt_depctr 0x0fff` (va_vdst=0) to mitigate `VALUTransUseHazard`, preempting the hints. | Measured & Traced |
| **Dependency Counters** | `s_waitcnt_depctr` is undocumented by AMD but fully decoded in our tools, mapping 10 distinct hardware wait counters for GFX11 hazards. | Fully Decoded |
| **Cache Oversubscription** | Clustered `s_clause` vector memory loads oversubscribe the 16KB/32KB L0 vector cache, causing self-eviction before arithmetic can consume data. | Modeled & Verified |
| **Driver Feature Gating** | Historical loss of 150 LLVM pipelines in E2.6 was caused by `fossilize-replay`'s `FeatureFilter` skipping pipeline libraries when `RADV_DEBUG=llvm` disabled `VK_EXT_graphics_pipeline_library`. | Fully Diagnosed |

---

## 4. Integration with Kickoff & Ongoing Research

This repository directly connects and expands upon the kickoff documents located in [`docs/findings/rdna3-behavior/`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/findings/rdna3-behavior/):
- **[`BK-001-CLAIM.md`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/findings/rdna3-behavior/BK-001-CLAIM.md):** The frozen FP32 ADD semantic claim and closed-form integer CPU oracle.
- **[`BK-002-AUDIT.json`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/findings/rdna3-behavior/BK-002-AUDIT.json):** The instrument qualification record validating bit-exact execution on `gfx1101`.
- **[`MODEL.md`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/findings/rdna3-behavior/MODEL.md):** The behavioral knowledge cards for BH-001 (paired FP32), BH-002 (operand banks), and BH-003 (phase ordering).
- **[`audit_bk002.py`](file:///home/methos/Documents/faculdade/TCC_bug_amd/docs/findings/rdna3-behavior/audit_bk002.py):** The standalone verification harness for raw qualification artifacts.

---

## 5. Using the Architecture Tools

### Validate the Audit Matrix:
```bash
python3 docs/rdna3-architeture/tools/audit_matrix.py --validate
```

### Display Breakdown Summary:
```bash
python3 docs/rdna3-architeture/tools/audit_matrix.py --summary
```

### Search the Knowledge Base:
```bash
python3 docs/rdna3-architeture/tools/audit_matrix.py --query "transcendental"
python3 docs/rdna3-architeture/tools/audit_matrix.py --query "VOPD"
```

### Check a VOPD Instruction for Bank/Parity Legality:
```bash
python3 docs/rdna3-architeture/tools/vopd_bank_checker.py --check "v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6"
```

### Decode an `s_waitcnt_depctr` Hex Immediate:
```bash
python3 docs/rdna3-architeture/tools/depctr_analyzer.py 0x0fff
python3 docs/rdna3-architeture/tools/depctr_analyzer.py --all-known
```

### Regenerate Audit CSV and Markdown Table:
```bash
python3 docs/rdna3-architeture/tools/generate_audit_csv.py
python3 docs/rdna3-architeture/tools/audit_matrix.py --export-markdown docs/rdna3-architeture/TABLE.md
```
