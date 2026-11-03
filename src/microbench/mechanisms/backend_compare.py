"""Untimed multi-compiler qualification of this owner's mechanism ladders."""

from __future__ import annotations

import re
from pathlib import Path

from core import config, provenance, util
from core.session import Session

from . import explore, oracle, run

ACO_STATS = ("Instructions", "Copies", "Branches", "Latency", "Inverse Throughput",
             "VMEM Clause", "SMEM Clause", "Pre-Sched SGPRs", "Pre-Sched VGPRs",
             "VALU", "SALU", "VMEM", "SMEM", "VOPD")
COMMON_STATS = ("VGPRs", "SGPRs", "Spilled VGPRs", "Spilled SGPRs", "Code size",
                "LDS size", "Scratch size", "Subgroups per SIMD")
CONTROLS = ("zero-work", "partial-write", "corrupt-output")


def _slot(value: str) -> tuple[str, int]:
    if not re.fullmatch(r"[A-Za-z0-9_-]+(?:@(32|64))?", value):
        raise run.MechanismsError(f"invalid compiler profile slot {value!r}")
    return explore.split_slot(value)


def _backend(data: dict) -> str:
    names = {r.get("name") for r in data.get("representations", [])}
    if {"ACO IR", "LLVM IR"} <= names:
        raise run.MechanismsError("ambiguous compiler representations")
    return "aco" if "ACO IR" in names else "llvm" if "LLVM IR" in names else "unknown"


def _assembly(data: dict) -> tuple[str, str, str]:
    matches = [r for r in data.get("representations", []) if r.get("name") == "Assembly" and r.get("is_text")]
    if len(matches) != 1:
        raise run.MechanismsError("expected exactly one retained text Assembly representation")
    path = Path(matches[0]["file"])
    assembly = path.read_text(encoding="utf-8", errors="replace")
    if not explore.mnemonic_counts(assembly):
        raise run.MechanismsError("retained assembly has no recognized instruction lines")
    return assembly, explore.code_digest(assembly), provenance.sha256_file(path)


def _identity(session: Session, label: str, data: dict, profile: str) -> dict:
    matches = [s for s in session.steps if s.get("name") == f"mechanisms_{label}"]
    if len(matches) != 1 or matches[0].get("returncode") not in (0, 3):
        raise run.MechanismsError(f"missing or ambiguous recorded environment: {label}")
    env = {k: v for k, v in matches[0]["env_snapshot"].items() if k != "MESA_SHADER_CACHE_DIR"}
    ident = data["identity"]
    return {"spv_sha256": ident["spv_sha256"], "binary_sha256": ident["binary_sha256"],
            "driver_files": ident["driver_files"], "environment": env,
            "profile_sha256": provenance.sha256_file(config.profiles_dir() / f"{profile}.toml"),
            "device_id": data["device_id"], "vendor_id": data["vendor_id"],
            "driver_info": data["driver_info"], "subgroup_size": data["subgroup_size"]}


def _stats(stats: dict, backend: str) -> dict:
    return {k: (stats.get(k) if backend == "aco" or k in COMMON_STATS else None)
            for k in (*COMMON_STATS, *ACO_STATS)}


def compare(session: Session, ladder: str, label: str, profiles: list[str], values: list[int] | None = None,
            validation_iterations: int | None = None) -> dict:
    spec = explore.definition()
    if ladder not in spec["ladders"]:
        raise run.MechanismsError(f"unknown ladder {ladder!r}")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.MechanismsError("a fresh simple label is required")
    if len(profiles) < 2 or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("comparison needs at least two distinct profile slots")
    slots = [_slot(p) for p in profiles]
    lad = spec["ladders"][ladder]
    chosen = list(lad["values"]) if values is None else values
    if not chosen or len(set(chosen)) != len(chosen) or any(v not in lad["values"] for v in chosen):
        raise run.MechanismsError("values must be a nonempty, unique subset of the ladder")
    for value in chosen:
        reason = lad.get("execution_blocked_values", {}).get(str(value))
        if reason:
            raise run.MechanismsError(f"{ladder} value {value} execution blocked: {reason}")
    step = int(lad["step"])
    iterations = ((64 + step - 1) // step) * step if validation_iterations is None else validation_iterations
    oracle.validate_case(64, iterations)
    if iterations % step:
        raise run.MechanismsError(f"validation iterations must be a multiple of {step}")
    if "max_exact_integer" in lad and oracle.max_intermediate(64, iterations) >= int(lad["max_exact_integer"]):
        raise run.MechanismsError(f"validation iterations exceed max_exact_integer {lad['max_exact_integer']}")
    out_dir = run.artifacts_root() / "backend_compare" / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    spvs = {v: run.variant_spv(session, lad["kernel"], explore._defines(lad, v), lad.get("target_env"))
            for v in chosen}
    control_spv = run.variant_spv(session, "kernel_occupancy.comp", {"BOUND": 0, "LDS_BYTES": 0})
    memory, probe = explore._probe(lad)
    results = []
    for index, (profile, subgroup) in enumerate(slots):
        controls_by_value = {}
        for control_value in chosen if "output_oracles" in lad else [None]:
            controls = []
            control_shader = spvs[control_value] if control_value is not None else control_spv
            oracle_mode = explore._output_oracle(lad, control_value) if control_value is not None else "float"
            for control in CONTROLS:
                suffix = f"_v{control_value}" if control_value is not None else ""
                name = f"{label}_p{index}{suffix}_{control}"
                data = run.dispatch(session, profile, name, control_shader, 64, iterations if control_value is not None else 64,
                                    mode="validate", control=control, warmup=1, repetitions=1,
                                    required_subgroup=subgroup, output_oracle=oracle_mode,
                                    full_subgroups=lad.get("full_subgroups", False))
                controls.append({"control": control, "identity": _identity(session, name, data, profile),
                                 "run_directory": data["run_directory"]})
            controls_by_value[control_value] = controls
        for value in chosen:
            controls = controls_by_value[value if "output_oracles" in lad else None]
            arm = []
            for mode in ("compile", "validate"):
                name = f"{label}_p{index}_v{value}_{mode}"
                data = run.dispatch(session, profile, name, spvs[value], 64, iterations, mode=mode,
                                    warmup=1, repetitions=1, memory=memory, probe_bytes=probe,
                                    required_subgroup=subgroup, heap=explore._heap(lad, value),
                                    full_subgroups=lad.get("full_subgroups", False),
                                    probe_pattern=lad.get("probe_pattern", "zero"),
                                    output_oracle=explore._output_oracle(lad, value))
                assembly, code, asm_hash = _assembly(data)
                arm.append({"data": data, "identity": _identity(session, name, data, profile),
                            "assembly": assembly, "code": code, "assembly_sha256": asm_hash})
            c, v = arm
            if c["identity"] != v["identity"] or c["code"] != v["code"]:
                raise run.MechanismsError(f"{profile} value {value}: compile and validation identity or code differ")
            for control in controls:
                a, b = control["identity"], c["identity"]
                if any(a[k] != b[k] for k in ("binary_sha256", "driver_files", "environment", "profile_sha256",
                                               "device_id", "vendor_id", "driver_info", "subgroup_size")):
                    raise run.MechanismsError(f"{profile}: negative-control compiler identity differs")
            backend = _backend(c["data"])
            if _backend(v["data"]) != backend:
                raise run.MechanismsError(f"{profile} value {value}: backend changed")
            signature = explore.signature_count(c["assembly"], lad["signature"])
            work_loop = (explore.work_loop_audit(c["assembly"], explore.work_loop_gate_for_value(ladder, lad, value))
                         if "work_loop_gate" in lad else None)
            row = {"slot": profiles[index], "value": value, "backend_representation": backend,
                   "code_identity_scope": "reported_assembly_not_verified_uploaded_binary",
                   "identity": c["identity"], "code_sha256": c["code"],
                   "assembly_sha256": c["assembly_sha256"], "signature_count": signature,
                   "signature_minimum": int(lad.get("min_signature", 1)),
                   "signature_passed": signature >= int(lad.get("min_signature", 1)),
                   "statistics": _stats(c["data"].get("statistics") or {}, backend),
                   "normal_readbacks": v["data"]["readbacks_checked"],
                   "runs": {"compile": c["data"]["run_directory"],
                            "validate": v["data"]["run_directory"]}, "controls": controls}
            if work_loop is not None:
                row["work_loop"] = work_loop
                row["work_loop_passed"] = work_loop["passed"]
            results.append(row)
    for value in chosen:
        rows = [r for r in results if r["value"] == value]
        for key in ("spv_sha256", "device_id", "vendor_id"):
            if len({r["identity"][key] for r in rows}) != 1:
                raise run.MechanismsError(f"value {value}: profiles differ in {key}")
    result = {"kind": "mechanisms_backend_comparison", "ladder": ladder, "values": chosen,
              "profiles": profiles, "count": 64, "iterations": iterations, "timing": "not run",
              "definition_sha256": provenance.sha256_file(explore.HERE / "ladders.json"),
              "source_sha256": provenance.sha256_file(Path(__file__)), "results": results}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_backend_comparison", producer="microbench.mechanisms.backend_compare")
    return result
