"""Qualify MB-036, MB-037 and MB-039 against a GPU-executed extra loop step."""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import backend_compare, explore, oracle, run

COUNT = 64
ITERATIONS = 64
KERNEL = "kernel_fp32_chains.comp"
FP16_KERNEL = "kernel_fp16_chains.comp"
FMA_KERNEL = "kernel_fma_multiplicand.comp"
TRANSUSE_KERNEL = "kernel_transuse_samework.comp"
TRANSUSE_GAP_KERNEL = "kernel_transuse_gap.comp"
TRANSUSE_MARKER_KERNEL = "kernel_transuse_marker.comp"
LDS_KERNEL = "kernel_lds_private_atomic.comp"
LDS_ORDERED_KERNEL = "kernel_lds_private_ordered.comp"
LDS_EXCHANGE_KERNEL = "kernel_lds_exchange.comp"
LDS_FIXED_KERNEL = "kernel_lds_exchange_fixed.comp"
BRANCH_KERNEL = "kernel_branch_select.comp"


def verify_fault(directory: Path, profile: str, subgroup: int, count: int = COUNT) -> dict:
    """Require the recorded shader fault, not a crash or a generic nonzero exit."""
    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
    data = record["raw"]
    if (record["profile"] != profile or record["mode"] != "validate" or record["control"] != "normal"
            or record["count"] != count or record["iterations"] != ITERATIONS
            or record["returncode"] != 3 or record["gpu_reset"]
            or data.get("status") != "mismatch" or data.get("oracle_passed") is not False
            or (subgroup and data.get("subgroup_size") != subgroup)):
        raise run.MechanismsError(f"fault did not fail as an output mismatch: {directory}")
    wrong = oracle.mismatches((directory / "result.json.output.bin").read_bytes(), count, ITERATIONS)
    if wrong != list(range(count)) or not data.get("mismatched_invocations") or data["mismatched_invocations"][-1] != count:
        raise run.MechanismsError(f"fault was not rejected for every invocation by both oracles: {directory}")
    return {"mismatched_invocations": len(wrong), "record_sha256": provenance.sha256_file(directory / "record.json"),
            "output_sha256": provenance.sha256_file(directory / "result.json.output.bin")}


def check(session: Session, label: str, profiles: list[str], fp16: bool = False, fma: bool = False,
          transuse: bool = False, transuse_gap: bool = False, transuse_marker: bool = False,
          lds: bool = False, lds_ordered: bool = False, lds_exchange: bool = False,
          lds_fixed: bool = False, branch: bool = False) -> dict:
    if sum((fp16, fma, transuse, transuse_gap, transuse_marker, lds, lds_ordered, lds_exchange, lds_fixed, branch)) > 1:
        raise run.MechanismsError("choose at most one fault family")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.MechanismsError("a fresh simple label is required")
    if not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("FP chain fault needs distinct nonempty profile slots")
    slots = [backend_compare._slot(p) for p in profiles]
    family = "transuse_gap_fault" if transuse_gap else ("transuse_fault" if transuse else ("fp16_chain_fault" if fp16 else ("fma_chain_fault" if fma else "fp32_chain_fault")))
    kernel = TRANSUSE_GAP_KERNEL if transuse_gap else (TRANSUSE_KERNEL if transuse else (FP16_KERNEL if fp16 else (FMA_KERNEL if fma else KERNEL)))
    ladder = "MB-041" if transuse_gap else ("MB-040" if transuse else ("MB-037" if fp16 else ("MB-039" if fma else "MB-036")))
    if transuse_marker:
        family, kernel, ladder = "transuse_marker_fault", TRANSUSE_MARKER_KERNEL, "MB-042"
    if lds:
        family, kernel, ladder = "lds_private_fault", LDS_KERNEL, "MB-043"
    if lds_ordered:
        family, kernel, ladder = "lds_ordered_fault", LDS_ORDERED_KERNEL, "MB-044"
    if lds_exchange:
        family, kernel, ladder = "lds_exchange_fault", LDS_EXCHANGE_KERNEL, "MB-045"
    if lds_fixed:
        family, kernel, ladder = "lds_fixed_fault", LDS_FIXED_KERNEL, "MB-046"
    if branch:
        family, kernel, ladder = "branch_select_fault", BRANCH_KERNEL, "MB-047"
    gate = None if branch else explore.definition()["ladders"][ladder]["work_loop_gate"]
    out_dir = run.artifacts_root() / family / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    is_lds = lds or lds_ordered
    variable = "MODE" if branch else ("STRIDE" if lds_exchange or lds_fixed else ("BARRIER" if is_lds else ("ORDER" if transuse or transuse_gap or transuse_marker else "SERIAL")))
    modes = (1,) if lds or lds_exchange or lds_fixed else (0, 1)
    count = 65 if lds_ordered or lds_exchange or lds_fixed or branch else COUNT
    variants = {(mode, fault): run.variant_spv(session, kernel, {variable: mode, "FAULT": int(fault), **({"STRIDE": 1} if is_lds else {}), **({"PATTERN": 1} if branch else {})})
                for mode in modes for fault in (False, True)}
    rows = []
    for index, (profile, subgroup) in enumerate(slots):
        for mode in modes:
            results = {}
            for fault in (False, True):
                spv = variants[(mode, fault)]
                prefix = f"{label}_p{index}_m{mode}_{'fault' if fault else 'normal'}"
                compiled = run.dispatch(session, profile, prefix + "_compile", spv, count, ITERATIONS,
                                        mode="compile", memory="vram", required_subgroup=subgroup)
                compiled_asm, code, _ = backend_compare._assembly(compiled)
                work_loop = {"passed": None, "reason": "multi-block branch loop not qualified"} if branch else explore.work_loop_audit(compiled_asm, gate)
                if not branch and (not work_loop["passed"] if lds_exchange or lds_fixed else work_loop["passed"] is fault):
                    raise run.MechanismsError(f"{prefix}: unexpected work-loop gate status {work_loop}")
                identity = backend_compare._identity(session, prefix + "_compile", compiled, profile)
                val_label = prefix + "_validate"
                if fault:
                    try:
                        run.dispatch(session, profile, val_label, spv, count, ITERATIONS,
                                     mode="validate", warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup)
                    except run.MechanismsError:
                        pass  # Only the exact recorded mismatch below is accepted.
                    else:
                        raise run.MechanismsError(f"fault unexpectedly passed: {val_label}")
                    directory = run.run_directory(val_label)
                    verdict = verify_fault(directory, profile, subgroup, count)
                    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                    val_data = {**record["raw"], "identity": record["identity"]}
                    session.record_artifact(directory / "record.json", kind=f"mechanisms_{family}",
                                            producer="microbench.mechanisms.fp32_chain_fault")
                else:
                    val_data = run.dispatch(session, profile, val_label, spv, count, ITERATIONS,
                                            mode="validate", warmup=1, repetitions=1, memory="vram", required_subgroup=subgroup)
                    verdict = {"readbacks_checked": val_data["readbacks_checked"]}
                    if lds_ordered or lds_exchange or lds_fixed or branch:
                        controls = []
                        for control in ("zero-work", "partial-write", "corrupt-output"):
                            run.dispatch(session, profile, f"{prefix}_{control}", spv, count, ITERATIONS,
                                         mode="validate", control=control, warmup=1, repetitions=1,
                                         memory="vram", required_subgroup=subgroup)
                            controls.append(control)
                        verdict["negative_controls_caught"] = controls
                _, validate_code, _ = backend_compare._assembly(val_data)
                if code != validate_code or backend_compare._identity(session, val_label, val_data, profile) != identity:
                    raise run.MechanismsError(f"{val_label}: compile and validate identity or code differ")
                results["fault" if fault else "normal"] = {"identity": identity, "code_sha256": code,
                                                           "work_loop": work_loop,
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
    result = {"kind": f"mechanisms_{family}", "kernel": kernel, "count": count, "iterations": ITERATIONS,
              "code_identity_scope": "reported_assembly_not_verified_uploaded_binary",
              "timing": "not run", "source_sha256": provenance.sha256_file(Path(__file__)), "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind=f"mechanisms_{family}_summary", producer="microbench.mechanisms.fp32_chain_fault")
    return result
