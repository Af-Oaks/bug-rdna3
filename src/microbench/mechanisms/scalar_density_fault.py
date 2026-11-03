"""Untimed, per-load address fault control for the MB-050 index pattern."""

import json
import re

from core import provenance, util
from core.session import Session

from . import address_fault, backend_compare, run

COUNT = 64
ITERATIONS = 64
PROBE_BYTES = 4096
KERNEL = "kernel_scalar_density_checked.comp"
VALUES = (1, 2, 4, 8)


def check(session: Session, label: str, profiles: list[str]) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("scalar density fault needs a fresh label and distinct profiles")
    slots = [backend_compare._slot(p) for p in profiles]
    out_dir = run.artifacts_root() / "scalar_density_fault" / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    variants = {(value, fault): run.variant_spv(session, KERNEL, {"LOADS": value, "FAULT": fault})
                for value in VALUES for fault in range(value + 1)}
    rows = []
    for index, (profile, subgroup) in enumerate(slots):
        for value in VALUES:
            normal = None
            for fault in range(value + 1):
                prefix = f"{label}_p{index}_v{value}_f{fault}"
                spv = variants[value, fault]
                kwargs = {"memory": "vram", "probe_bytes": PROBE_BYTES, "probe_pattern": "index",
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
                        pass
                    else:
                        raise run.MechanismsError(f"fault unexpectedly passed: {val_label}")
                    directory = run.run_directory(val_label)
                    verdict = address_fault.verify_fault(directory, profile, subgroup)
                    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                    if record["raw"].get("probe_pattern") != "index" or record["raw"].get("probe_bytes") != PROBE_BYTES:
                        raise run.MechanismsError(f"{val_label}: incorrect probe identity")
                    validated = {**record["raw"], "identity": record["identity"]}
                    session.record_artifact(directory / "record.json", kind="mechanisms_scalar_density_fault",
                                            producer="microbench.mechanisms.scalar_density_fault")
                else:
                    validated = run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS, mode="validate",
                                             warmup=1, repetitions=1, **kwargs)
                    verdict = {"readbacks_checked": validated["readbacks_checked"]}
                _, val_code, _ = backend_compare._assembly(validated)
                if code != val_code or backend_compare._identity(session, val_label, validated, profile) != identity:
                    raise run.MechanismsError(f"{val_label}: compile and validation differ")
                if normal is None:
                    normal = (identity, code)
                else:
                    for key in ("binary_sha256", "driver_files", "environment", "profile_sha256", "device_id",
                                "vendor_id", "driver_info", "subgroup_size"):
                        if normal[0][key] != identity[key]:
                            raise run.MechanismsError(f"{val_label}: fault changed {key}")
                    if normal[0]["spv_sha256"] == identity["spv_sha256"] or normal[1] == code:
                        raise run.MechanismsError(f"{val_label}: fault produced identical shader code")
                rows.append({"slot": profiles[index], "value": value, "fault": fault, "identity": identity,
                             "code_sha256": code, "validation": str(run.run_directory(val_label)), **verdict})
    result = {"kind": "mechanisms_scalar_density_fault", "count": COUNT, "iterations": ITERATIONS,
              "probe_bytes": PROBE_BYTES, "probe_pattern": "index", "timing": "not run",
              "source_sha256": provenance.sha256_file(__file__), "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_scalar_density_fault_summary",
                            producer="microbench.mechanisms.scalar_density_fault")
    return result
