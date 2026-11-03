"""Qualify MB-035 against a GPU-executed incorrect shift."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import backend_compare, oracle, run

COUNT = 64
ITERATIONS = 64
KERNEL = "kernel_integer_nonlinear.comp"


def verify_fault(directory: Path, profile: str, subgroup: int, serial: bool) -> dict:
    """Require the recorded shader fault, not a crash or a generic nonzero exit."""
    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
    data = record["raw"]
    if (record["profile"] != profile or record["mode"] != "validate" or record["control"] != "normal"
            or record["count"] != COUNT or record["iterations"] != ITERATIONS
            or record["returncode"] != 3 or record["gpu_reset"]
            or data.get("status") != "mismatch" or data.get("oracle_passed") is not False
            or data.get("oracle_mode") != ("u32-serial" if serial else "u32-independent")
            or (subgroup and data.get("subgroup_size") != subgroup)):
        raise run.MechanismsError(f"fault did not fail as an output mismatch: {directory}")
    wrong = oracle.integer_chain_mismatches((directory / "result.json.output.bin").read_bytes(), COUNT, ITERATIONS, serial)
    if wrong != list(range(COUNT)) or not data.get("mismatched_invocations") or data["mismatched_invocations"][-1] != COUNT:
        raise run.MechanismsError(f"fault was not rejected for every invocation by both oracles: {directory}")
    return {"mismatched_invocations": len(wrong), "record_sha256": provenance.sha256_file(directory / "record.json"),
            "output_sha256": provenance.sha256_file(directory / "result.json.output.bin")}


def check(session: Session, label: str, profiles: list[str]) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.MechanismsError("a fresh simple label is required")
    if not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("integer fault needs distinct nonempty profile slots")
    slots = [backend_compare._slot(p) for p in profiles]
    out_dir = run.artifacts_root() / "nonlinear_fault" / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    variants = {(mode, fault): run.variant_spv(session, KERNEL, {"SERIAL": mode, "FAULT": int(fault)})
                for mode in (0, 1) for fault in (False, True)}
    rows = []
    for index, (profile, subgroup) in enumerate(slots):
        for mode in (0, 1):
            results = {}
            output_oracle = "u32-serial" if mode else "u32-independent"
            for fault in (False, True):
                spv = variants[(mode, fault)]
                prefix = f"{label}_p{index}_m{mode}_{'fault' if fault else 'normal'}"
                compiled = run.dispatch(session, profile, prefix + "_compile", spv, COUNT, ITERATIONS,
                                        mode="compile", memory="vram", required_subgroup=subgroup, output_oracle=output_oracle)
                _, code, _ = backend_compare._assembly(compiled)
                identity = backend_compare._identity(session, prefix + "_compile", compiled, profile)
                val_label = prefix + "_validate"
                if fault:
                    try:
                        run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS,
                                     mode="validate", warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup,
                                     output_oracle=output_oracle)
                    except run.MechanismsError:
                        pass  # Only the exact recorded mismatch below is accepted.
                    else:
                        raise run.MechanismsError(f"fault unexpectedly passed: {val_label}")
                    directory = run.run_directory(val_label)
                    verdict = verify_fault(directory, profile, subgroup, bool(mode))
                    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                    val_data = {**record["raw"], "identity": record["identity"]}
                    session.record_artifact(directory / "record.json", kind="mechanisms_nonlinear_fault",
                                            producer="microbench.mechanisms.nonlinear_fault")
                else:
                    val_data = run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS,
                                            mode="validate", warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup,
                                            output_oracle=output_oracle)
                    verdict = {"readbacks_checked": val_data["readbacks_checked"]}
                _, validate_code, _ = backend_compare._assembly(val_data)
                if code != validate_code or backend_compare._identity(session, val_label, val_data, profile) != identity:
                    raise run.MechanismsError(f"{val_label}: compile and validate identity or code differ")
                results["fault" if fault else "normal"] = {"identity": identity, "code_sha256": code,
                                                               "validation": str(run.run_directory(val_label)),
                                                               **verdict}
            a, b = results["normal"], results["fault"]
            for key in ("binary_sha256", "driver_files", "environment", "profile_sha256", "device_id",
                        "vendor_id", "driver_info", "subgroup_size"):
                if a["identity"][key] != b["identity"][key]:
                    raise run.MechanismsError(f"{profile} mode {mode}: fault changed {key}")
            if a["identity"]["spv_sha256"] == b["identity"]["spv_sha256"] or a["code_sha256"] == b["code_sha256"]:
                raise run.MechanismsError(f"{profile} mode {mode}: fault produced identical shader code")
            rows.append({"slot": profiles[index], "mode": mode, **results})
    result = {"kind": "mechanisms_nonlinear_fault", "count": COUNT, "iterations": ITERATIONS,
              "timing": "not run", "source_sha256": provenance.sha256_file(Path(__file__)), "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_nonlinear_fault_summary", producer="microbench.mechanisms.nonlinear_fault")
    return result
