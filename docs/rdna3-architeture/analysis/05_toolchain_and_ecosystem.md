# RDNA3 Architectural Analysis: Toolchain, Replayer Ecosystem & Compiler Coverage Diagnostics

- **Scope:** AMD RDNA3 (Navi 3x) / `gfx1101` (Radeon RX 7800 XT)
- **Toolchain Components:** Valve Mesa ACO, LLVM AMDGPU backend, Fossilize replayer, `fossilize-replay`
- **Category:** Driver Architecture, Pipeline Libraries & Test Coverage Audit

---

## 1. Compiler Backends: Valve Mesa ACO versus LLVM AMDGPU

On Linux Vulkan (RADV), AMD RDNA3 shaders can be compiled by two distinct backends:
1. **Valve ACO (Default):** A purpose-built, SSA-based compiler optimized for game shader compilation speed, predictable register allocation, and direct RDNA micro-architectural scheduling.
2. **LLVM AMDGPU (`RADV_DEBUG=llvm`):** AMD's official open-source general-purpose compiler backend, supporting HIP/ROCm, OpenCL, and Vulkan.

---

## 2. Campaign P3 Diagnosis: The Case of the 150 Missing LLVM Pipelines

In historical experiment E2.6 comparing Mesa ACO (`stock-wave32`) against LLVM (`stock-llvm`):
- **Observed Anomaly:** The LLVM run produced 150 fewer pipelines (300 fewer shader stages) than the ACO run. Initial speculation alleged LLVM compiler crashes, internal backend errors, or replayer timeouts.
- **Root Cause Investigation:**
  - Audit of replay logs revealed **zero LLVM compiler crashes** and zero driver aborts.
  - Inspection of pipeline metadata proved that the 150 missing pipelines were pre-cache pipeline libraries created under `VK_EXT_graphics_pipeline_library` (GPL).
  - In RADV driver source code, activating `RADV_DEBUG=llvm` **explicitly disables** `VK_EXT_graphics_pipeline_library` and extended dynamic state!
  - When `fossilize-replay` ran with the LLVM-backed driver, its built-in `FeatureFilter` inspected device capabilities, detected that GPL was missing, and **silently skipped** all 150 GPL pipeline libraries prior to compilation.
  - Monolithic pipelines survived at **100% (57/57)** under both backends; pipeline libraries survived at **0% (0/150)** under LLVM.

---

## 3. Data Integrity & Parser Hash Coercion Bug

During the analysis of raw CSV metrics, a subtle data corruption bug was identified in `src/analysis/stats.py`:
- **The Bug:** Pipeline hash strings starting with `0x...` or resembling floating-point exponential notation (e.g. `1e345...`) were parsed by generic CSV loaders as floating-point numbers. Extremely large hexadecimal strings were coerced into `float('inf')`!
- **The Consequence:** Multiple distinct pipeline hashes collapsed into a single duplicate `inf` key, breaking SQL/pandas table joins and obscuring compilation records.
- **The Resolution:** Authored upstream patch `docs/findings/llvm-coverage/patches/0001-fix-stats-parser-hash-coercion.patch` and built `docs/findings/llvm-coverage/tools/audit_denominator.py` to enforce strict string typing on all hash fields.

---

## 4. Empirical Rigor & Verification Standards

To prevent false discoveries and ensure scientific reproducibility across all future RDNA3 architecture investigations, our framework establishes four mandatory verification gates:

```
[ Gate 1: Source & Identity ] ──► Pinned Git revs, compiler flags, toolchain paths
         │
         ▼
[ Gate 2: Pass Effect & Null ] ──► Isolated transformation; A/A null calibration in [0.98, 1.02]
         │
         ▼
[ Gate 3: Coverage Audit ]     ──► Denominator verification; eliminate FeatureFilter bias
         │
         ▼
[ Gate 4: Hardware Clock & ]   ──► Root-level GPU clock locking, bit-exact CPU oracle,
  [ Deliberate Controls ]           and deliberate-failure controls (zero-work, corrupted-output)
```

By enforcing these gates, any reported performance delta or architectural behavior is mathematically separated from driver configuration artifacts, power-state fluctuations, or replayer filtering anomalies.
