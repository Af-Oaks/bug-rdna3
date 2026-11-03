# P2 Live State: S_DELAY_ALU Characterization

- **Date:** 2026-09-07
- **Branch / Base Commit:** `20e4664f825e1f2eb431358d6fe979eec17b5803`
- **Mesa Revision:** `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` (`lib/mesa`, clean)
- **Active Plan:** `docs/plans/parallel/DELAY_HINTS.md` (P2)
- **Current Status:** P2-001, P2-002, and P2-003 completed; P2-004 OPEN.

---

## 1. Active Objective and Question

How does the pinned ACO compiler decide, encode, and combine `S_DELAY_ALU` hints, and what hint density, dependency classes, and combination patterns occur in a declared reproducible sample of final assembly?

---

## 2. Completed Increments

- **P2-001 (Source & Manual Audit):** Completed 2026-09-07.
  - Full trace of `aco_insert_delay_alu.cpp`, `aco_interface.cpp`, `aco_builder_h.py`, `aco_print_ir.cpp`, `aco_form_hard_clauses.cpp`, `aco_assembler.cpp`.
  - Manual cross-check against AMD RDNA3 ISA manual §§5.7 and 16.5; resolved 4 discrepancies.
  - Produced `docs/findings/delay-hints/source_audit.md`.
- **P2-002 (Decoder & Evidence Qualification):** Completed 2026-09-07.
  - Built `docs/findings/delay-hints/delay_decoder.py` and `test_delay_decoder.py` (6/6 tests passed).
  - Qualified 65-executable sample set across Stratum 1 (5 live fresh extractions in `solcesto` and `remnant2`) and Stratum 2 (60 diverse archived pipelines in `rdna3_pipeline_samples.json`).
  - Catalogued 4 tool crash failures (SIGSEGV -11 in `fossilize-disasm`).
- **P2-003 (Descriptive Analysis):** Completed 2026-09-07.
  - Executed `analyze_sample.py` on 65 shaders (1,247,775 instructions, 102,823 delay hints, 157,672 packed conditions).
  - Evaluated exact instruction denominators: mean total density 4.3%–13.6%, mean ALU density 5.9%–18.9%.
  - Verified 53.3% combination rate amortizing instruction stream overhead.
  - Discovered and proved compiler source mechanisms explaining absent codes: SALU latency model bounds `salu_cycles` to 1 (making codes `0xa` and `0xb` unreachable), and `insert_NOPs()` depctr waits mask transcendental hazards before `insert_delay_alu()` runs.
  - Produced `docs/findings/delay-hints/sample_metrics.csv` and `analysis_summary.md`.

---

## 3. Current Increment: P2-004 (Synthesis & Tool Assessment)

- **Goal:** Synthesize empirical findings, produce the complete tool inventory (reused, created, changed, required-but-unbuilt, deferred), document prerequisites for any future selective timing experiment (A2-09), perform acceptance audit, run repository lint, and generate the final comprehensive report `docs/findings/delay-hints/FINDINGS.md`.
- **Next Action:** Author `docs/findings/delay-hints/FINDINGS.md` using the contract template (`docs/AGENT_FINDINGS_TEMPLATE.md`), execute `scripts/lint_repo.py`, and close P2-004.

---

## 4. Built vs Missing Inventory

- **Built:**
  - `docs/findings/delay-hints/source_audit.md` (complete source and manual audit)
  - `docs/findings/delay-hints/delay_decoder.py` (standalone bitfield decoder)
  - `docs/findings/delay-hints/test_delay_decoder.py` (6 passing unit tests)
  - `docs/findings/delay-hints/analyze_sample.py` (descriptive analysis runner)
  - `docs/findings/delay-hints/sample_metrics.csv` (per-shader descriptive data across 65 shaders)
  - `docs/findings/delay-hints/analysis_summary.md` (cohort aggregates and distribution tables)
  - `docs/findings/delay-hints/INCREMENTS.md` (P2-001, P2-002, P2-003 recorded)
  - `docs/findings/delay-hints/STATE.md` (this state tracker)
- **Missing / Next:**
  - Final findings deliverable (`docs/findings/delay-hints/FINDINGS.md`)
  - Increment P2-004 record in `INCREMENTS.md` and final STATE update.
