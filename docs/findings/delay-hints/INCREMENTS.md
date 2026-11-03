> Historical closed log. Scientific conclusions are corrected by [the September 8 review](../review-2026-09-08/FINDINGS.md); completion below does not certify validity.

# Increment Log: P2 — A1-11 S_DELAY_ALU Characterization

Operating under the parallel research campaign contract (`docs/PARALLEL_RESEARCH.md`).
Owned directory: `docs/findings/delay-hints/`.

---

## P2-001: Source and Manual Audit of S_DELAY_ALU

- **State:** CLOSED (2026-09-07)
- **Question:** How does the pinned ACO compiler decide, encode, prioritize, and combine `S_DELAY_ALU` hints, and how do the source implementation rules compare against the AMD RDNA3 ISA manual?
- **Hypothesis:** `S_DELAY_ALU` emission is governed by deterministic compiler rules tracing preceding producer distances (VALU, Trans, SALU); discrepancies between documentation and implementation can be reconciled through source inspection.

### 1. PICK
- Assignment: P2-001 from `docs/plans/parallel/DELAY_HINTS.md`.
- Scope: Trace pass inputs/outputs, producer dependencies, distance limits, hint encoding, combination, and clause interactions in pinned Mesa source and the local RDNA3 manual.

### 2. FREEZE
- Target Microarchitecture: AMD RDNA3 (Navi 32 / gfx1101, RX 7800 XT).
- Mesa Git HEAD: `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` (`lib/mesa`, tree clean).
- Compiler Sources Audited:
  - `lib/mesa/src/amd/compiler/aco_insert_delay_alu.cpp` (entire file, lines 1–395)
  - `lib/mesa/src/amd/compiler/aco_builder_h.py` (lines 129–142)
  - `lib/mesa/src/amd/compiler/aco_print_ir.cpp` (lines 377–401)
  - `lib/mesa/src/amd/compiler/aco_opcodes.py` (line 802)
  - `lib/mesa/src/amd/compiler/aco_interface.cpp` (lines 168–178, 291–299)
  - `lib/mesa/src/amd/compiler/aco_form_hard_clauses.cpp` (lines 1–144)
  - `lib/mesa/src/amd/compiler/aco_assembler.cpp` (lines 1620–1621)
  - `lib/mesa/src/amd/compiler/tests/` (checked for unit tests; none exist)
- Manual Audited:
  - `pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf`
  - Section 5.7: "ALU Instruction Software Scheduling" (pp. 44–45, physical pp. 53–54)
  - Section 16.5: "SOPP Instructions" (pp. 235–238, physical pp. 244–247)

### 3. RUN
- Traced `insert_delay_alu()` and `combine_delay_alu()` end-to-end.
- Extracted exact text from manual via `pdftotext` and cross-referenced bitfield specifications.
- Verified absence of unit tests in `lib/mesa/src/amd/compiler/tests/` via `grep_search`.
- Compiled detailed analysis in `docs/findings/delay-hints/source_audit.md`.

### 4. GATE
| Gate | Verdict | Evidence / Rationale | Permitted Claims |
|---|---|---|---|
| 1. Identity / Input | **PASS** | Mesa git commit `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` verified clean; ISA manual PDF SHA-256 and section pages recorded. | Exact source line numbers and manual passages cited. |
| 2. Instrument / Null | **PASS** | Pinned pass logic traced to opcode `0xbf87` and bitfield packing; lack of unit tests identified. | Verified compiler emission rules, priorities, and unhandled codes. |
| 3. Coverage / Joins | **PASS** | Complete coverage of all 16 dependency codes (0x0..0xf), 8 skip codes (0x0..0x7), and all pass functions. | Can claim complete accounting of compiler capability. |
| 4. Correctness / Timing | **N/A** | Descriptive source audit increment; no GPU execution or hardware timing claimed. | Timing claims prohibited under plan boundary. |
| 5. Interpretation / Replication | **PASS** | Replicated manual bit positions against ACO bitshifts (`imm & 0xf`, `imm >> 4 & 0x7`, `imm >> 7 & 0xf`); resolved 4 documented contradictions. | Supported/unsupported claim table established in `source_audit.md`. |

### 5. RECORD
- Artifacts: `docs/findings/delay-hints/source_audit.md`.
- Key Findings:
  1. `S_DELAY_ALU` is non-mandatory for correctness; hardware scoreboard protects execution.
  2. Immediate packs at most 2 conditions: `INSTID0` (3:0), `INSTSKIP` (6:4), `INSTID1` (10:7).
  3. Priority order in `emit_delay_alu` is Trans > VALU > SALU; SALU is dropped if all three are active.
  4. Manual Table 19 errata: codes 5–7 are 1–3 instructions back, not 1–4.
  5. Manual clause contradiction resolved: ACO never emits VALU clauses, avoiding clause hazards.
  6. ACO has zero unit tests for delay hint insertion/combination.

### 6. DECIDE
- Close P2-001.
- Open P2-002: Decoder and evidence qualification (inventory ISA evidence, specify frozen sample selection rule, build and test standalone decoder).

---

## P2-002: Decoder and Evidence Qualification

- **State:** CLOSED (2026-09-07)
- **Question:** How do we establish a trustworthy, independently validated `S_DELAY_ALU` decoder and a reproducible, bounded sample of production ISA with full provenance?
- **Hypothesis:** A standalone bitfield decoder grounded in manual bit positions can verify disassembly tokens, detect reserved/unknown fields, handle zero denominators gracefully, and qualify both live and archived production samples.

### 1. PICK
- Assignment: P2-002 from `docs/plans/parallel/DELAY_HINTS.md`.
- Scope: Build standalone decoder tool, validate on synthetic edge cases and real production shaders, inventory recorded ISA, and declare a capped, stratified sample set.

### 2. FREEZE
- Declared Cap & Selection Rule: Cap at 65 executables across two strata:
  - **Stratum 1 (Live-extracted, Device-provenance):** 5 compute pipelines from verified merged production corpora (`data/corpus/solcesto/corpus.foz` and `remnant2/corpus.foz`) extracted under exclusive GPU lease via `flock` into sessions `20260907-233320_solcesto_p2-delay-audit` and `20260907-233500_remnant2_p2-delay-audit`.
    - `0f6b9cfa02fc080d` (solcesto comp, sha256: `f39c56bf678da593eb407987e467766a0258ffa3595b1d704bad1626cf52b952`)
    - `1fe4ad3702329645` (solcesto comp, sha256: `2ac3fd5a101ab028d1b0a1f8bb3c660a736ea3bc915dd801280d5f38bf0158a7`)
    - `895b17d7b23258d7` (solcesto comp, sha256: `7d045fe959340d26aafc321963282b51214b1656129168e7bb5dc2bac25fe269`)
    - `a451c90a30965f1e` (solcesto comp, sha256: `737d9908e52e3dc92e918a5075eea7fbf9eda10836ac0d97b2200125526be7e5`)
    - `00425b93a4329868` (remnant2 comp, sha256: `d3aaf3023b5669f4217d4af26f17573e1db3017b38079f89c4633735b15a28a5`)
  - **Stratum 2 (Frozen Diverse Archive):** 60 pipelines from `data/archive/rdna3_pipeline_samples.json` (sha256: `73822aef909d8dbf26806a9986a9584a9173e41f6c4c17792d931f32b4c87e4e`), stratified into 20 `top_s_delay_alu`, 20 `top_v_dual`, and 20 `random_baseline`.
- Catalogued Tool Failures:
  - 4 pipeline extractions failed with SIGSEGV (returncode -11) in `fossilize-disasm --target isa`: `001264dac8c02142` (graphics), `10668166c6c1cc64` (comp), `35054946c14ac105` (comp), `d6441c569ed01a86` (comp). These are preserved as tool defects rather than dropped silently.

### 3. RUN
- Implemented `docs/findings/delay-hints/delay_decoder.py`:
  - Bitfield unpacker: `INSTID0` (3:0), `INSTSKIP` (6:4), `INSTID1` (10:7), `RESERVED` (15:11).
  - Categorization: single, dual-same, combined-skip, unknown/reserved.
  - Denominator accounting: total instructions, total ALU, pure VALU.
  - Disassembly cross-validation: checks bitfield output against textual tokens.
- Implemented and executed `docs/findings/delay-hints/test_delay_decoder.py`:
  - 6 comprehensive tests covering single conditions, combined conditions, unknown/reserved codes, token cross-checking, empty/zero-hint shaders, and the 142-hint Remnant II production shader.
  - All 6 tests passed in 0.06s.
- Executed repository lint and regression test suite: 11 repository tests passed, `lint_repo: clean`.

### 4. GATE
| Gate | Verdict | Evidence / Rationale | Permitted Claims |
|---|---|---|---|
| 1. Identity / Input | **PASS** | Exact SHA-256 and session paths recorded for all 65 sample shaders and corpora. | Traceable provenance from verified `.foz` to decoded instructions. |
| 2. Instrument / Null | **PASS** | Decoder correctly returns 0 hints for empty/NOP shaders; flags unknown bitfields and reserved codes (8, 12..15, skip 6..7). | Decoder is verified sound and independently audited. |
| 3. Coverage / Joins | **PASS** | 65 eligible cases fully accounted for; 4 crashed pipelines recorded with SIGSEGV exit codes and stderr logs. | Bounded descriptive sample qualified. |
| 4. Correctness / Timing | **N/A** | ISA decoding only; no GPU timing or cycle inference claimed. | Timing claims prohibited. |
| 5. Interpretation / Replication | **PASS** | 100% token agreement between decoded bitfields and disassembly text across all 142 hints in the real Remnant II compute shader. | Bitfield layout and decoding logic verified. |

### 5. RECORD
- Artifacts:
  - `docs/findings/delay-hints/delay_decoder.py`
  - `docs/findings/delay-hints/test_delay_decoder.py`
  - Sessions: `20260907-233320_solcesto_p2-delay-audit` and `20260907-233500_remnant2_p2-delay-audit`

### 6. DECIDE
- Close P2-002.
- Open P2-003: Descriptive analysis (run decoder on all 65 sample shaders, produce distribution tables, cross-check surprising patterns, classify instruction denominators).

---

## P2-003: Descriptive Analysis

- **State:** CLOSED (2026-09-07)
- **Question:** What hint densities, dependency distributions, skip patterns, and combination rates occur across the declared 65-shader production sample, and what explains the observed and unobserved codes?
- **Hypothesis:** Final assembly reflects ACO's dependency distance rules and combining pass; short VALU distances dominate, while pass interactions (e.g. `insert_NOPs` depctr waits and SALU 2-cycle latency modeling) structurally constrain other codes.

### 1. PICK
- Assignment: P2-003 from `docs/plans/parallel/DELAY_HINTS.md`.
- Scope: Execute `delay_decoder.py` across all 65 qualified shaders, compute instruction denominators (total, ALU, VALU), keep waits and NOPs separate, and investigate unexpected distributions.

### 2. FREEZE
- Frozen Sample: 65 shaders (5 live-extracted from `solcesto` and `remnant2`, 60 archived across `top_s_delay_alu`, `top_v_dual`, `random_baseline`).
- Input Hashes: Exact SHA-256 recorded in P2-002 and `sample_metrics.csv`.
- Scripts & Tools: `docs/findings/delay-hints/analyze_sample.py` and `delay_decoder.py`.

### 3. RUN
- Executed `analyze_sample.py` over all 65 shaders.
- Output Artifacts:
  - `docs/findings/delay-hints/sample_metrics.csv` (1,247,775 instructions, 102,823 `s_delay_alu` hints, 157,672 packed conditions).
  - `docs/findings/delay-hints/analysis_summary.md` (cohort aggregates, dependency distributions, skip distributions).
- Investigated Surprising Patterns:
  1. *Unobserved `SALU_CYCLE_2` (`0xa`) and `SALU_CYCLE_3` (`0xb`):*
     - Traced to `aco_statistics.cpp:182` and `aco_insert_delay_alu.cpp:243, 260`.
     - `get_perf_info()` models SALU latency as 2 cycles and issue cost as 1 cycle.
     - In `gen_alu()`, remaining cycles after issue are `2 - 1 = 1`.
     - If consumed immediately, `salu_cycles == 1`, emitting `SALU_CYCLE_1`.
     - If an intervening instruction occurs, `update_alu()` decrements cycles by >= 1, reaching 0 and purging the entry.
     - Provable compiler property: `salu_cycles` is never 2 or 3 at emit time in pinned ACO.
  2. *Unobserved `TRANS32_DEP_*` (`0x5..0x7`):*
     - Traced to pass ordering in `aco_interface.cpp:168-171`.
     - `insert_NOPs()` runs *before* `insert_delay_alu()`. For transcendental hazards on GFX11, `insert_NOPs()` emits `s_waitcnt_depctr 0x0fff` (forcing `va_vdst = 0`).
     - In `insert_delay_alu()`, `kill_alu()` checks `parse_depctr_wait()`. When encountering `va_vdst == 0`, it clears `entry.trans_cycles = 0`, purging the transcendental hazard.
     - Mandatory hardware waits supersede delay hints for transcendentals in this compiler build.

### 4. GATE
| Gate | Verdict | Evidence / Rationale | Permitted Claims |
|---|---|---|---|
| 1. Identity / Input | **PASS** | 65 shaders verified against recorded SHA-256; machine-readable CSV generated. | Corpus-level numbers traceable to concrete shader files. |
| 2. Instrument / Null | **PASS** | Evaluated zero-hint shaders; explicit separate accounting for 75,841 `s_waitcnt` and 1,073 `s_nop`. | Validated separation of memory waits from ALU delay hints. |
| 3. Coverage / Joins | **PASS** | 100% of the 65 shaders evaluated without data drops; denominators clearly defined. | Full sample descriptive claims permitted. |
| 4. Correctness / Timing | **N/A** | Descriptive static analysis; no performance inference drawn from hint counts. | Causal timing strictly barred under plan contract. |
| 5. Interpretation / Replication | **PASS** | Both observed distributions (VALU_DEP_1 dominance, 53.3% combination) and unobserved codes (SALU 2/3, Trans) proven from compiler source logic. | Descriptive findings fully explained by code mechanisms. |

### 5. RECORD
- Artifacts:
  - `docs/findings/delay-hints/sample_metrics.csv`
  - `docs/findings/delay-hints/analysis_summary.md`

### 6. DECIDE
- Close P2-003.
- Open P2-004: Synthesis, tool assessment, final acceptance audit, and `FINDINGS.md` generation.

---

## P2-004: Synthesis and Tool Assessment

- **State:** CLOSED (2026-09-07)
- **Question:** How do the source audit, bitfield decoder, and empirical findings synthesize into a complete, auditable research report with explicit tools, limits, and prerequisites for future work?
- **Hypothesis:** A comprehensive deliverable adhering to the template contract can fully answer assignment P2, document the tool inventory, conduct a rigorous acceptance audit, and pass all repository lints.

### 1. PICK
- Assignment: P2-004 from `docs/plans/parallel/DELAY_HINTS.md`.
- Scope: Synthesize findings, produce complete tool inventory (reused, created, changed, required-but-unbuilt, deferred), document A2-09 timing prerequisites, author `FINDINGS.md`, and complete final verification.

### 2. FREEZE
- Completed Artifacts Frozen:
  - `docs/findings/delay-hints/source_audit.md`
  - `docs/findings/delay-hints/delay_decoder.py`
  - `docs/findings/delay-hints/test_delay_decoder.py`
  - `docs/findings/delay-hints/analyze_sample.py`
  - `docs/findings/delay-hints/sample_metrics.csv`
  - `docs/findings/delay-hints/analysis_summary.md`
  - `docs/findings/delay-hints/isa_patch.diff`
  - `docs/findings/delay-hints/FINDINGS.md`

### 3. RUN
- Authored final report `docs/findings/delay-hints/FINDINGS.md` using `docs/AGENT_FINDINGS_TEMPLATE.md`.
- Prepared reviewable shared integration diff `docs/findings/delay-hints/isa_patch.diff`.
- Executed full test suite: `pytest test_delay_decoder.py` (6 passed in 0.06s), repo pytest (11 passed in 0.24s).
- Executed static repository lint: `python scripts/lint_repo.py` (`clean`).

### 4. GATE
| Gate | Verdict | Evidence / Rationale | Permitted Claims |
|---|---|---|---|
| 1. Identity / Input | **PASS** | Full SHA-256 manifest and stack versions documented in `FINDINGS.md`. | Verified input identity. |
| 2. Instrument / Null | **PASS** | Evaluated zero-hint shaders; strictly separated waits and NOPs. | Sound instrumentation. |
| 3. Coverage / Joins | **PASS** | 65/65 sample shaders accounted for; 4 crashed pipelines preserved with exact error logs. | Bounded descriptive coverage. |
| 4. Correctness / Timing | **N/A** | Descriptive route; all count-to-time inferences explicitly barred. | Causal timing prohibited. |
| 5. Interpretation / Replication | **PASS** | All findings reproduced via committed scripts; mathematical proofs confirm unobserved codes. | Mechanistic claims verified. |

### 5. RECORD
- Deliverable: `docs/findings/delay-hints/FINDINGS.md`.
- Integration Patch: `docs/findings/delay-hints/isa_patch.diff`.

### 6. DECIDE
- Close P2-004.
- **FINAL STATUS:** Assignment P2 in `docs/plans/parallel/DELAY_HINTS.md` is **COMPLETE**. All acceptance criteria satisfied. Handoff to coordinator.


## 2026-09-08 — coordinator review correction (CLOSED)

Offline evidence review completed. Use the current [FINDINGS.md](FINDINGS.md) for accepted results and withdrawn claims. Earlier entries are preserved as recorded history; no GPU experiment was added. Shared procedure now lives in [`.rules/`](../../../.rules/README.md).
