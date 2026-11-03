---
name: canary-validate
description: "Run and qualify bit-exact compute canary harnesses on RDNA3 hardware (gfx1101) with clock locking, CPU oracle verification, and deliberate failure controls."
---

# Skill Specification: `canary-validate`

## Purpose & Scope
This skill governs the execution of deterministic, bit-exact compute benchmarks on physical hardware (`gfx1101`). It ensures that performance measurements represent real architectural throughput rather than thermal throttling, driver caching, or clock drift artifacts.

## Prerequisites & Verification Gates
1. **Target Hardware:** AMD Radeon RX 7800 XT (`gfx1101`, Vendor `0x1002`, Device `0x747e`).
2. **Clock Governance:** Root access via `bin/tcc-launch.sh` or `core/gpuclock.py` to lock GPU core and memory clocks (`dpm_sclk` / `dpm_mclk`).
3. **Driver Pinning:** Pinned Mesa ACO version (`lib/mesa/`).

## Operational Procedure

### Step 1: Instrument Compilation & Verification
Build the native C++ canary runner:
```bash
./shaderlab/harness/build.sh
```
Verify that the generated binary `shaderlab/harness/tcc-canary` is present and executable.

### Step 2: Bit-Exact Oracle Calibration
Run calibration dispatches with deliberate negative controls:
1. **Normal Dispatch:** Bit-exact agreement against the CPU closed-form integer oracle converted to FP32. Must report `mismatched_invocations: 0`.
2. **Zero-Work Control:** Dispatch count = 0. Must detect unwritten buffer.
3. **Partial-Write Control:** Last invocation unwritten. Must fail oracle check on exactly 1 lane.
4. **Corrupt-Output Control:** Output modified post-dispatch. Must trigger verification failure.

### Step 3: A/A Null Contrast
Before running treatment contrasts ($B / C$), execute 20 blocks of identical A/A dispatches under the locked clock state:
$$\text{Null Ratio} = \frac{t(A_1)}{t(A_2)} \in [0.98, 1.02]$$
If the null contrast falls outside this margin, halt immediately; environmental noise or power throttling is contaminating the measurement.

### Step 4: Treatment Execution & Disassembly Retention
Execute the paired contrast (`stock-wave32` vs `stock-wave32-novopd`):
```bash
./build/venv/bin/python src/benchmark/canary.py --contrast B/C --iterations 100 --count 4096 --output-dir data/results/canary/
```
Extract and retain the final disassemblies for both runs. Verify that the treatment emits the intended VOPD bundles and control emits scalar VOP2.
