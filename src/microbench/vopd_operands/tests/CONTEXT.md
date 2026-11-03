# VOPD operand fixture tests

Collected explicitly by `pyproject.toml`. These CPU regressions protect the
frozen fixed-register case matrix. They do not replace emitted-code inspection
or exact-output GPU qualification of future kernels. Shader-cache tests use the
real shader tools when present and test target/tool identity and qualification
mismatches.

Backend fixtures distinguish the unavailable LLVM VOPD counter from zero,
preserve the ACO counter/ISA check, reject cross-arm SPIR-V or per-arm
compiler-identity mismatches, and verify the five `probe_bank.py` source
variants (`bank0_blocked`, `bank1_blocked`, `bank2_remedy`,
`shared_z_compensated`, `bank1_fault`) and work-loop bank gates.
