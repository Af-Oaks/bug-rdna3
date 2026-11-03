# MB-030 — unique probe values and controlled reuse

Question: can a deterministic, address-unique VRAM probe support a locality
ladder and expose the wrong-address aliases left by MB-029? This increment is
untimed qualification, not a bandwidth or cache-capacity measurement.

Probe: 1,048,576 `uvec4` elements (16 MiB). Word `k` contains the uint32 value
`k ^ 0xa5a5a5a5`; this is one-to-one over the entire buffer. The runner fills
it through host-coherent, device-local mapped memory before dispatch and records
the selected pattern; the existing zero-probe path stays the default. Each
shader read compares both returned words with the intended index and ORs a
persistent mismatch flag into the exact output. Correct reads contribute no
change to the existing per-invocation result.

Locality sweep: lane stride is 64 vec4 elements. For `RANGE_LOG2` 0, 2, 4 and
8, the iteration term cycles through 1, 4, 16 and 256 offsets, respectively:
`(gid * 64 + ((iteration & ((1 << RANGE_LOG2) - 1)) * 4096)) & (2^20 - 1)`.
There are four source reads for four steps and equal useful additions in each
case. The masks can lower differently or be removed, and address overlap,
cache residency and actual physical traffic require separate validation. The
64-step correctness qualification cannot exercise all 256 offsets.

Run normal cases across RADV/ACO and RADV LLVM at wave32/64, with same SPIR-V
for each cross-backend case, independent readbacks, negative controls and
retained ISA. Inject a wrong read at element `index ^ 1` and require both
oracles to reject all 64 lanes under both compilers/wave sizes, while normal
controls pass; generic errors do not count. Repeat a zero-probe existing case
after changing the runner. A successful mismatch test proves the tested fault
is detected, not that all implementation or hardware errors are impossible.

This extends the controlled access-layout idea attributed in MB-027 to van
Stigt et al., §7.1. No paper code is copied and no NVIDIA timing is imported.
No timing or performance claim is planned; larger geometries, physical traffic,
cache residency and independent replication remain unverified.
