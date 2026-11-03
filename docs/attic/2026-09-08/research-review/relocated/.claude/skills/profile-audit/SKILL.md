---
name: profile-audit
description: Prove a driver/compiler profile actually changes the emitted code before any result from it is trusted. Use when adding or editing a config/profiles/*.toml, when a comparison comes out null, when the user mentions RADV_DEBUG, ACO_DEBUG, RADV_PERFTEST, an ablation switch, or asks whether a flag works.
---

# Proving a knob bites

## The failure this prevents

Mesa's `parse_debug_string` (`src/util/u_debug.c:420-443`) **ignores unrecognised
tokens without a warning**. A profile can therefore set a flag that does nothing,
run cleanly, and produce a null result that reads as a scientific finding.

That is not hypothetical. Two of six profiles in this repo were silently inert:

- `stock-novopd` set `RADV_DEBUG=novopd`. The string `novopd` **exists nowhere
  in the Mesa tree**. Its null would have read as "disabling VOPD changes
  nothing." The real switch is `ACO_DEBUG=nosched-vopd`.
- `config.py` set `RADV_THREAD_TRACE_TRIGGER` for SQTT. Also gone from Mesa;
  SQTT moved to `MESA_VK_TRACE=rgp` plus `MESA_VK_TRACE_TRIGGER`.

## The procedure

**1. Resolve every token against the Mesa tree at `lib/mesa`.** Not against
memory, not against a blog post.

```
grep -rn '"<token>"' lib/mesa/src/amd/vulkan/radv_instance.c     # RADV_DEBUG, RADV_PERFTEST
grep -rn '"<token>"' lib/mesa/src/amd/compiler/aco_ir.cpp        # ACO_DEBUG
```

The full `ACO_DEBUG` set is `aco_ir.cpp:24-39`: `validateir`, `validatera`,
`validate-livevars`, `validateopt`, `novalidate`, `force-waitcnt`,
`force-waitdeps`, `novn`, `noopt`, `nosched`, `nosched-ilp`, `nosched-vopd`,
`perfinfo`, `liveinfo`.

**2. Write a `[bite]` block into the profile** — an assertion about the emitted
code, not about the flag:

```toml
[bite]
baseline = "stock"          # profile to compare against
metric = "subgroup_size"    # a column of the stats table
change = "differs"          # differs | zero | nonzero
min_fraction = 0.99         # on at least this share of joined stages
note = "why this is the right assertion, with the source line"
```

**3. Run it.**

```
tcc profile audit <profile> --game solcesto
```

Exit 0 means the knob bites. Anything else means no result from this profile may
be believed yet.

## Choosing the assertion — the part that goes wrong

**The check must be able to fail.** Against `stock` (wave64), "VOPD is zero" is
already true whether or not the pairing pass is disabled, because wave64 forbids
dual-issue in hardware. The runner detects that and reports `vacuous`, and it
aborts the experiment. The fix is not a lower threshold — it is a baseline where
the metric actually moves: `stock-wave32-novopd` asserts against `stock-wave32`,
where the baseline emits 2,990 VOPD instructions.

**The metric must belong to both sides.** `instructions`, `valu`, `salu`,
`latency`, `inverse_throughput` and `vopd` are ACO's own statistics
(`aco_statistics.cpp` → `radv_pipeline.c:839`). Under `RADV_DEBUG=llvm` they read
**0**, so "instructions differ" passes on 100% of stages for the wrong reason.
Use a driver-reported column instead — `code_size`, `vgprs`, `subgroup_size`.

## Still unaudited

`custom`, `capture-rdc`, `bench-mangohud`, `capture-sqtt`, `baseline`. None of
them carries a `[bite]` block. `custom` is the important one: it is supposed to
be byte-identical to `stock` today, so its assertion is the *inverse* — and once
the ACO overlay is patched, there must be a gate proving the custom build
**differs**, or a patch that silently failed to apply will read as "no effect".
