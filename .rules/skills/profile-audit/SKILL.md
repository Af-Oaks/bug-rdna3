---
name: profile-audit
description: Verify that a new or changed compiler/driver profile applies a real, non-vacuous intervention on an eligible case.
---

Read `.rules/METHODOLOGY.md` gate 2 and the profile TOML.
Resolve flags in the pinned Mesa source (`radv_instance.c`, `aco_ir.cpp`); unknown
flags may be ignored. Check the child's effective environment including ACO_DEBUG.
Use a non-vacuous `[bite]` assertion and the supported `tcc profile audit` command.
Disabling VOPD needs a wave32 baseline that emits VOPD. ACO-only counter zeros under
LLVM do not prove an intervention. Stage/workgroup constraints can limit applicability.
A failed check is a finding to diagnose, not a reason to weaken its threshold.
