# `vopd_operands/` — Track A1 VOPD operand attacks

Shader cache identity includes source, defines, target environment, and the
resolved shader compiler and validator executable hashes; prior cache files
remain untouched. Validation refuses SPIR-V or final machine code that differs
from its own qualification report. Executable hashes do not cover linked
libraries or all environment influences; this remains a provenance limitation.
Qualification now records driver ICD/library hashes, profile hash, effective
compiler settings and device/driver identifiers; validation and exploratory
timing reject changes. Reports without these fields need fresh qualification.
Session-specific shader-cache paths are excluded from the comparison.

`--mode compare-backends --manifest <manifest> --profiles
stock@32,stock-llvm@32 --label <fresh>` separately qualifies and validates
each arm, checks per-arm compiler identity and cross-arm SPIR-V/device identity,
and retains failed signatures. LLVM's ACO-only VOPD statistic is missing; its
actual dual-pair count is parsed from retained final ISA. This path is untimed
and its operand-specific gate currently requires wave32.

Question: which RDNA3 VOPD operand restrictions prevent a useful wave32 pair,
and how does ACO register allocation affect that choice? This folder owns its
shader generator, copied C++ Vulkan runner, independent Python oracle, emitted
ISA gate and session-aware CLI. It imports no sibling microbenchmark.

`cases.json` and `audit.py` freeze six **hypothetical fixed-register** legality
fixtures, cross-checking the pinned ACO-aligned parser and hashing ACO source.
`generate.py` writes eleven real shader variants: base, equal/conflicting/one
literal under two source orders, an SGPR-plus-literal source probe, and a register-pressure ladder. Every variant
makes the same eight two-chain exact integer additions per loop pass;
auxiliary arithmetic affects only a checksum multiplied by
`iterations >> 31 = 0` under the runner's enforced range. `runner.cpp`,
`run.py` and `oracle.py` validate every output and reject zero-work,
partial-write and corrupt-output controls. `qualify.py` reads actual final ISA,
expands RADV's `(then repeated N times)` text compression before counting,
checks VOPD against the driver statistic, literal encodings, actual wave,
VGPRs, physical-wave capacity and case-specific signatures. `validate.py`
executes all generated cases; `command.py` provides
`tcc microbench vopd-operands` routes.

`scan_isa.py` selects source examples from recorded synthetic final ISA; its
adjacent-candidate classifications are diagnostic, not proof ACO tried a pair.
`probe_bank.py` (`--mode bank-probe`) tests shared-source VOPD bank conflicts
and bank-nudge remedies across `stock-wave32@32`, `stock-wave32-novopd@32` and
`stock-llvm@32`:
- When `v4 = v4 + v_step` (bank 0) and `v5 = v5 + v_step` (bank 1) share
  `v_step` in bank `b = reg & 3`, ACO's commutative swap (`65dfb27f8f96`) can
  resolve the Port 1 collision if and only if `b` is neither `0` nor `1`.
- `bank0_blocked` (`step_z` in `v0`, bank 0) and `bank1_blocked` (`step_z` in
  `v1`, bank 1) block all eight loop pairs (`loop_vopd = 0`,
  `loop_bank_conflict = 11`, `16` scalar `v_add_f32` loop instructions, and
  byte-identical machine code between `stock-wave32@32` and
  `stock-wave32-novopd@32`).
- `bank2_remedy` keeps `gid` (`v0`) and `gid << 4` (`v1`) live across the loop
  via `pc.iterations + (gid >> 31u)` in the post-loop compensation, nudging
  `step_z` into `v2` (bank 2) and restoring all eight `v_dual_add_f32` loop
  pairs (`loop_vopd = 8`, `loop_bank_conflict = 0`, `16` scalar loop additions)
  alongside the original `shared_z_compensated` (`v6`, bank 2) baseline.
- All four normal variants pass 3 exact readbacks + 3 negative controls per
  slot, and `bank1_fault` (`18` scalar loop additions) is rejected by the
  work-loop gate and by both C++ and Python oracles on all 65 lanes.

The 2026-10-26 wave32 enabled/disabled pilot compiled 11/11 cases per profile
and exact-output validated 11/11 per profile, with three negative controls per
profile. Ten cases per profile passed their static signatures. Equal 257 literals produced one extra VOPD pair versus 257/259; the
latter left two separate `v_add_f32` instructions and the parser reported a
literal conflict. VGPRs and physical-wave capacity were equal in that pair.
The SGPR probe did not pass its static signature: ACO emitted `v_cvt_f32_u32`
from the uniform value, then `v_fmaak_f32` with a VGPR and the literal. The
SGPR-plus-literal restriction therefore remains a design prediction, even
though the shader's exact output passed. This is a **static compiler result**. The six fixed-register fixtures do not
prove that those same register assignments appeared in a generated shader.
The timing mode is rejected in both Python and C++ until E7, pinned-clock
proof, resolution pilot and independent A/A are implemented.

## Open limits

- Source ordering changed emitted code in some variants but not the pair count;
  it is not a general source-order null.
- The SGPR plus literal shader is output-qualified but failed its targeted
  final-ISA signature. Destination parity and bank failures need selected emitted cases or an ACO
  test/hint intervention, not a claim based on hypothetical registers.
- Static pair counts, ACO inverse throughput and allowed wave capacity are not
  measured cost, achieved occupancy or a game-level cause. E7-gated timing of
  the literal and bank-conflict remedy pairs remains pending E3/E4 clock grants.
- The bank-probe variants use preheader `step_z` setup and post-loop `sum.y`
  compensation outside the work loop; those outer instructions are recorded as
  confounders outside `BB4`/`BB0_2`.

## Exploratory timing (2026-10-26)

`explore.py` (`tcc microbench <folder> --mode explore --qualifications profile=report,...
--cases ...`) times qualified manifest cases under the user's 2026-10-24 direction (no root clock
grant):
- E1/E5/E7/E8 preflight, the device lease, rotated blocks with the reference profile's A/A twin,
  and gpu_metrics telemetry joined to every repetition window;
- a case is refused unless this folder's qualification report for the same manifest and profile
  (and subgroup size) marks it qualified;
- each timed executable must have the qualified final-ISA digest;
- both oracles check every timed readback.

The runner accepts `time` again for this path only; `run.dispatch` refuses it outside
`exploratory_timing()`. Every number is exploratory (gate 4 unmet).

**Known problem:** the block bootstrap here is a small owned copy (percentile, fixed seed), not
fp32_vopd's frozen estimator. Do not mix its intervals with confirmatory results.
