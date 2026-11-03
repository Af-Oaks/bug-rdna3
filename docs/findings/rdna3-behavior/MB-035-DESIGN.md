# MB-035 — host-checked nonlinear integer chains

Question: can four serial and four independent uint32 updates survive compiler
optimization with equal source-level and emitted work counts? This is untimed
qualification, not an ALU latency/throughput measurement.

Each work update is `f(x) = (1664525*x + 1013904223) ^ (x >> 16)` with
uint32 wrap. Four updates per group run either sequentially on one state or
once on each of four states initialized from `gid`. The shader writes all four
uint32 states; no shader-side reference is included in the work. Separate C++
and Python host oracles compute expected bytes from `(gid, iterations, mode)`.
For serial mode the other three words retain their seeds. The raw uint output
contract is distinct from the existing float-output contract and must be
explicitly selected and recorded. The CPU reference has O(count × steps) cost;
its time is not a GPU metric.

Use ACO and LLVM at wave32/64, 64 invocations × 256 steps, both modes. Require
compile/validation identity, exact normal readbacks, and zero-work, partial-write
and corrupt-output controls for each mode/profile. A deliberate wrong shift
changes only the work update and must fail both oracles for every invocation
in all eight combinations. Inspect work-loop assembly and qualify matched
instruction/dataflow per backend; a broad opcode count alone is insufficient.
Requalify selected existing float-output cases after extending the runner.

The technique adapts the dependent/independent comparison in Abdelkhalik et al.
§IV-A/V-A, as audited in MB-034; unlike that CUDA/PTX study this uses host
readback and does not provide per-instruction clock measurements. Different
opcodes, instructions, register pressure and work outside the core operation
must be recorded. No timing or architectural conclusion is planned here.
