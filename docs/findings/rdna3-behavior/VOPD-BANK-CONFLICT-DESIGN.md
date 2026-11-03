# VOPD unswappable bank conflict and bank-nudge remedy

Question: can an exact-output RDNA3 wave32 work loop emit eight useful
`v_add_f32` pairs that fail VOPD pairing past ACO's commutative operand swap
(`65dfb27f8f96`), and does nudging the shared step VGPR from bank 0/1 to bank 2
restore all eight `v_dual_add_f32` pairs without adding loop instructions or
changing the exact output contract? This increment is untimed qualification, not
a timing measurement.

In `aco_scheduler_ilp.cpp` (`are_src_banks_compatible`), two commutative
additions `v4 = v4 + v_step` (`dst` even, `src0` bank 0) and `v5 = v5 + v_step`
(`dst` odd, `src0` bank 1) sharing `v_step` in bank `b = reg & 3` always collide
on Port 1 unswapped `(b == b)`. Swapping one instruction places `(b, 1)` on Port
0 and `(0, b)` on Port 1 (or `(0, b)` and `(b, 1)`), which succeeds if and only
if `b` is neither `0` nor `1`. The earlier `shared_z_compensated.comp` probe read
`input_value.z` directly from `v6` (`b = 2`), so ACO swapped one operand and
paired all eight loop steps (`VOPD = 8`).

Define four exact-output shaders sharing the same post-loop compensation and
`(x0 + n*z, y0 + n*w, z, w)` oracle, plus one extra-step fault shader:
- `bank0_blocked`: `step_z = input_value.z + uintBitsToFloat(gid >> 31u)` kills
  `gid` (`v0`) after `gid << 4` takes `v1`, placing `step_z` in `v0` (`b = 0`)
  and blocking all eight loop pairs (`VOPD = 0`, `bank_conflict >= 8`).
- `bank1_blocked`: `step_z = input_value.z + uintBitsToFloat(opaque)` leaves
  `gid << 4` in `v0` and places `step_z` in `v1` (`b = 1`), also blocking all
  eight loop pairs (`VOPD = 0`, `bank_conflict >= 8`).
- `bank2_remedy`: keeps `gid` (`v0`) and `gid << 4` (`v1`) live across the loop
  via `pc.iterations + (gid >> 31u)` in the post-loop compensation, nudging
  `step_z = input_value.z + uintBitsToFloat(opaque)` into `v2` (`b = 2`) and
  restoring all eight loop pairs (`VOPD = 8`, `bank_conflict = 0` under
  `stock-wave32@32`; `VOPD = 0`, `would_pair_with_swap >= 8` under
  `stock-wave32-novopd@32`).
- `shared_z_compensated`: original `v6` (`b = 2`) baseline (`VOPD = 8`).
- `bank1_fault`: adds a ninth `sum += vec2(step_z)` per loop pass and must be
  rejected for all 65 invocations by both C++ and Python oracles.

Qualify under `stock-wave32@32`, `stock-wave32-novopd@32` and `stock-llvm@32`
with 65 invocations × 64 iterations, three negative controls per slot, and
work-loop audit requiring 16 scalar FP32 loop additions in normal variants and
18 in `bank1_fault`. Preheader setup and post-loop compensation remain
confounders outside the work loop; timing remains blocked pending E3/E4.
