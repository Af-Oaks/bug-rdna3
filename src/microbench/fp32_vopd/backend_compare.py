"""Qualify this specimen under multiple compiler profiles without timing."""

from __future__ import annotations

from pathlib import Path

from core import config, provenance
from core.session import Session

from . import analyze, explore, run

ACO_STATS = ("Instructions", "Copies", "Branches", "Latency", "Inverse Throughput",
             "VMEM Clause", "SMEM Clause", "Pre-Sched SGPRs", "Pre-Sched VGPRs",
             "VALU", "SALU", "VMEM", "SMEM", "VOPD")
COMMON_STATS = ("VGPRs", "SGPRs", "Spilled VGPRs", "Spilled SGPRs", "Code size",
                "LDS size", "Scratch size", "Subgroups per SIMD")
CONTROLS = ("zero-work", "partial-write", "corrupt-output")


def _backend(data: dict) -> str:
    names = {r.get("name") for r in data.get("representations", [])}
    if {"ACO IR", "LLVM IR"} <= names:
        raise run.Fp32VopdError("ambiguous compiler representations")
    return "aco" if "ACO IR" in names else "llvm" if "LLVM IR" in names else "unknown"


def _assembly(data: dict) -> tuple[str, str]:
    matches = [r for r in data.get("representations", [])
               if r.get("name") == "Assembly" and r.get("is_text")]
    if len(matches) != 1:
        raise run.Fp32VopdError("expected exactly one retained text Assembly representation")
    path = Path(matches[0]["file"])
    text = path.read_text(encoding="utf-8", errors="replace")
    if not analyze.inspect_isa(text).total_lines:
        raise run.Fp32VopdError("retained assembly has no recognized instruction lines")
    return explore.code_digest(text), provenance.sha256_file(path)


def _snapshot(session: Session, label: str) -> dict:
    matches = [s for s in session.steps if s.get("name") == f"fp32_vopd_{label}"]
    if len(matches) != 1 or matches[0].get("returncode") not in (0, 3):
        raise run.Fp32VopdError(f"missing or ambiguous recorded child environment: {label}")
    return {k: v for k, v in matches[0]["env_snapshot"].items() if k != "MESA_SHADER_CACHE_DIR"}


def _identity(data: dict, environment: dict, profile: str) -> dict:
    identity = data["identity"]
    return {"spv_sha256": identity["spv_sha256"], "binary_sha256": identity["binary_sha256"],
            "driver_files": identity["driver_files"], "environment": environment,
            "profile_sha256": provenance.sha256_file(config.profiles_dir() / f"{profile}.toml"),
            "device_id": data["device_id"], "vendor_id": data["vendor_id"],
            "driver_info": data["driver_info"], "subgroup_size": data["subgroup_size"]}


def _statistics(stats: dict, backend: str) -> dict:
    """ACO's software model counters are unavailable under other backends."""
    return {k: (stats.get(k) if backend == "aco" or k in COMMON_STATS else None)
            for k in (*COMMON_STATS, *ACO_STATS)}


def compare(session: Session, label: str, case: str, profiles: list[str]) -> dict:
    if len(profiles) < 2 or any(not p for p in profiles) or len(set(profiles)) != len(profiles):
        raise run.Fp32VopdError("backend comparison needs at least two distinct profiles")
    count, iterations = run.case(case)
    run.binary_path()
    rows = []
    for index, profile in enumerate(profiles):
        # Numeric labels avoid using untrusted profile text in output paths.
        prefix = f"{label}_p{index}"
        results = {}
        for mode, control in (("compile", "normal"), ("validate", "normal"),
                              *(("validate", c) for c in CONTROLS)):
            suffix = "compile" if mode == "compile" else control
            slot = f"{prefix}_{suffix}"
            data = run.dispatch(session, profile, slot, count, iterations, mode=mode, control=control)
            env = _snapshot(session, slot)
            code, assembly_file_hash = _assembly(data)
            results[suffix] = {"identity": _identity(data, env, profile), "code_sha256": code,
                               "assembly_sha256": assembly_file_hash,
                               "run_directory": data["run_directory"], "result": data}
        reference = results["compile"]
        for name, item in results.items():
            if item["identity"] != reference["identity"] or item["code_sha256"] != reference["code_sha256"]:
                raise run.Fp32VopdError(f"{profile} {name}: identity or emitted code changed since compile")
        data = reference["result"]
        backend = _backend(data)
        if any(_backend(x["result"]) != backend for x in results.values()):
            raise run.Fp32VopdError(f"{profile}: backend representation changed during qualification")
        rows.append({"profile": profile, "backend_representation": backend,
                     "identity": reference["identity"], "code_sha256": reference["code_sha256"],
                     "assembly_sha256": reference["assembly_sha256"],
                     "statistics": _statistics(data.get("statistics") or {}, backend),
                     "runs": {k: v["run_directory"] for k, v in results.items()},
                     "normal_readbacks": results["normal"]["result"]["readbacks_checked"],
                     "negative_controls": list(CONTROLS)})
    first = rows[0]["identity"]
    for row in rows[1:]:
        identity = row["identity"]
        if any(identity[k] != first[k] for k in ("spv_sha256", "device_id", "vendor_id")):
            raise run.Fp32VopdError("profiles did not run identical SPIR-V on the same device")
    return {"kind": "fp32_vopd_backend_comparison", "case": case, "count": count,
            "iterations": iterations, "timing": "not run", "profiles": rows,
            "source_sha256": provenance.sha256_file(Path(__file__)),
            "subgroup_sizes_equal": len({r["identity"]["subgroup_size"] for r in rows}) == 1,
            "code_digests_equal": len({r["code_sha256"] for r in rows}) == 1}
