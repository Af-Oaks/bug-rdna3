"""Qualify the unique probe with an intentionally incorrect element address."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import address_fault, backend_compare, run

COUNT = 64
ITERATIONS = 64
PROBE_BYTES = 16 << 20
KERNEL = "kernel_indexed_locality.comp"
VOLATILE_KERNEL = "kernel_indexed_locality_volatile.comp"
POINTER_KERNEL = "kernel_pointer_dependency.comp"
PERMUTED_KERNEL = "kernel_permuted_pointer.comp"


def check(session: Session, label: str, profiles: list[str], volatile: bool = False, pointer: bool = False,
          permuted: bool = False) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.MechanismsError("a fresh simple label is required")
    if not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("probe fault needs distinct profile slots")
    slots = [backend_compare._slot(p) for p in profiles]
    if sum((volatile, pointer, permuted)) > 1:
        raise run.MechanismsError("choose one fault family")
    family = "permutation_fault" if permuted else "pointer_fault" if pointer else "probe_fault_volatile" if volatile else "probe_fault"
    out_dir = run.artifacts_root() / family / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    kernel = PERMUTED_KERNEL if permuted else POINTER_KERNEL if pointer else VOLATILE_KERNEL if volatile else KERNEL
    values = (0, 1) if pointer or permuted else (0, 8)
    variants = {(value, fault): run.variant_spv(
        session, kernel, {"DEPENDENT": value, "WSET_LOG2": 20, "FAULT": fault} if pointer or permuted
        else {"RANGE_LOG2": value, "FAULT": fault}) for value in values for fault in (0, 1)}
    rows = []
    for index, (profile, subgroup) in enumerate(slots):
        for range_log2 in values:
            results = {}
            for fault in (0, 1):
                prefix = f"{label}_p{index}_r{range_log2}_f{fault}"
                spv = variants[(range_log2, fault)]
                pattern = "lcg" if permuted else "index"
                kwargs = {"memory": "vram", "probe_bytes": PROBE_BYTES, "probe_pattern": pattern,
                          "required_subgroup": subgroup}
                compiled = run.dispatch(session, profile, prefix + "_compile", spv, COUNT, ITERATIONS,
                                        mode="compile", **kwargs)
                _, code, _ = backend_compare._assembly(compiled)
                identity = backend_compare._identity(session, prefix + "_compile", compiled, profile)
                val_label = prefix + "_validate"
                if fault:
                    try:
                        run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS, mode="validate",
                                     warmup=1, repetitions=1, **kwargs)
                    except run.MechanismsError:
                        pass  # Only an independently confirmed mismatch is accepted.
                    else:
                        raise run.MechanismsError(f"fault unexpectedly passed: {val_label}")
                    directory = run.run_directory(val_label)
                    verdict = address_fault.verify_fault(directory, profile, subgroup)
                    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                    if record["raw"].get("probe_pattern") != pattern or record["raw"].get("probe_bytes") != PROBE_BYTES:
                        raise run.MechanismsError(f"{val_label}: incorrect probe identity")
                    val_data = {**record["raw"], "identity": record["identity"]}
                    session.record_artifact(directory / "record.json", kind="mechanisms_probe_fault",
                                            producer="microbench.mechanisms.probe_fault")
                else:
                    val_data = run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS, mode="validate",
                                            warmup=1, repetitions=1, **kwargs)
                    verdict = {"readbacks_checked": val_data["readbacks_checked"]}
                _, val_code, _ = backend_compare._assembly(val_data)
                if code != val_code or backend_compare._identity(session, val_label, val_data, profile) != identity:
                    raise run.MechanismsError(f"{val_label}: compile and validation differ")
                results["fault" if fault else "normal"] = {"identity": identity, "code_sha256": code,
                                                               "validation": str(run.run_directory(val_label)), **verdict}
            a, b = results["normal"], results["fault"]
            for key in ("binary_sha256", "driver_files", "environment", "profile_sha256", "device_id",
                        "vendor_id", "driver_info", "subgroup_size"):
                if a["identity"][key] != b["identity"][key]:
                    raise run.MechanismsError(f"{profile} range {range_log2}: fault changed {key}")
            if a["identity"]["spv_sha256"] == b["identity"]["spv_sha256"] or a["code_sha256"] == b["code_sha256"]:
                raise run.MechanismsError(f"{profile} range {range_log2}: identical shader code")
            rows.append({"slot": profiles[index], "dependent" if pointer or permuted else "range_log2": range_log2, **results})
    result = {"kind": "mechanisms_probe_fault", "kernel": kernel, "volatile": volatile, "pointer": pointer,
              "permuted": permuted,
              "count": COUNT, "iterations": ITERATIONS,
              "probe_bytes": PROBE_BYTES, "probe_pattern": "lcg" if permuted else "index", "timing": "not run",
              "source_sha256": provenance.sha256_file(Path(__file__)), "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_probe_fault_summary", producer="microbench.mechanisms.probe_fault")
    return result
