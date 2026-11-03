"""Test an aggregate-cancelling address fault against per-read observation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import address_fault, backend_compare, run

COUNT = 64
ITERATIONS = 64
KERNEL = "kernel_lane_stride_observed.comp"


def check(session: Session, label: str, profiles: list[str]) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.MechanismsError("a fresh simple label is required")
    if not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("address observation needs distinct profile slots")
    slots = [backend_compare._slot(p) for p in profiles]
    out_dir = run.artifacts_root() / "address_observe" / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    variants = {(stride, observe, swap): run.variant_spv(
        session, KERNEL, {"STRIDE": stride, "OBSERVE": observe, "SWAP": swap})
        for stride in (1, 64) for observe in (0, 1) for swap in (0, 1)}
    rows = []
    for index, (profile, subgroup) in enumerate(slots):
        for stride in (1, 64):
            pairs = {}
            for observe in (0, 1):
                for swap in (0, 1):
                    spv = variants[(stride, observe, swap)]
                    prefix = f"{label}_p{index}_s{stride}_o{observe}_f{swap}"
                    compiled = run.dispatch(session, profile, prefix + "_compile", spv, COUNT, ITERATIONS,
                                            mode="compile", memory="vram", required_subgroup=subgroup)
                    _, code, _ = backend_compare._assembly(compiled)
                    identity = backend_compare._identity(session, prefix + "_compile", compiled, profile)
                    val_label = prefix + "_validate"
                    if observe and swap:
                        try:
                            run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS, mode="validate",
                                         warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup)
                        except run.MechanismsError:
                            pass  # Only the specific output mismatch below is accepted.
                        else:
                            raise run.MechanismsError(f"observed fault unexpectedly passed: {val_label}")
                        directory = run.run_directory(val_label)
                        verdict = address_fault.verify_fault(directory, profile, subgroup)
                        record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                        val_data = {**record["raw"], "identity": record["identity"]}
                        session.record_artifact(directory / "record.json", kind="mechanisms_address_observe",
                                                producer="microbench.mechanisms.address_observe")
                    else:
                        val_data = run.dispatch(session, profile, val_label, spv, COUNT, ITERATIONS, mode="validate",
                                                warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup)
                        verdict = {"readbacks_checked": val_data["readbacks_checked"]}
                    _, val_code, _ = backend_compare._assembly(val_data)
                    if code != val_code or backend_compare._identity(session, val_label, val_data, profile) != identity:
                        raise run.MechanismsError(f"{val_label}: compile and validation differ")
                    pairs[(observe, swap)] = {"identity": identity, "code_sha256": code,
                                               "validation": str(run.run_directory(val_label)), **verdict}
            ref = pairs[(0, 0)]["identity"]
            for (observe, swap), arm in pairs.items():
                for key in ("binary_sha256", "driver_files", "environment", "profile_sha256", "device_id",
                            "vendor_id", "driver_info", "subgroup_size"):
                    if arm["identity"][key] != ref[key]:
                        raise run.MechanismsError(f"{profile} stride {stride}: arm changed {key}")
                if swap and (arm["identity"]["spv_sha256"] == pairs[(observe, 0)]["identity"]["spv_sha256"]
                             or arm["code_sha256"] == pairs[(observe, 0)]["code_sha256"]):
                    raise run.MechanismsError(f"{profile} stride {stride}: fault produced identical code")
            rows.append({"slot": profiles[index], "stride": stride,
                         "aggregate_normal": pairs[(0, 0)], "aggregate_fault": pairs[(0, 1)],
                         "observed_normal": pairs[(1, 0)], "observed_fault": pairs[(1, 1)]})
    result = {"kind": "mechanisms_address_observe", "count": COUNT, "iterations": ITERATIONS,
              "timing": "not run", "source_sha256": provenance.sha256_file(Path(__file__)), "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_address_observe_summary", producer="microbench.mechanisms.address_observe")
    return result
