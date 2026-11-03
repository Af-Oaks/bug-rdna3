"""Compile A1 source variants and inspect actual VOPD operands and resources."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

from analysis import pairing
from core import provenance
from core.session import Session

from . import run

REPEATED = re.compile(r"^\s*\(then repeated (\d+) times\)\s*$")


def expand_repetitions(assembly: str) -> str:
    """Expand RADV's textual run-length lines before ISA counts or pairing.

    Executable statistics count the expanded code. RADV's representation emits
    `(then repeated N times)` after the instruction to repeat, and a literal
    line-count would undercount VOPD (8 in the base shader versus 5 text lines).
    """
    lines = []
    for line in assembly.splitlines():
        match = REPEATED.fullmatch(line)
        if match:
            n = int(match.group(1))
            if not lines or pairing.parse_instruction(lines[-1], 0) is None or n > 4096:
                raise run.VopdOperandsError("invalid RADV repeated-instruction marker")
            lines.extend([lines[-1]] * n)
        else:
            lines.append(line)
    return "\n".join(lines) + "\n"


def final_assembly(result: dict) -> str:
    representations = [r for r in result.get("representations", []) if r.get("is_text")]
    if not representations:
        raise run.VopdOperandsError("pipeline has no retained final-ISA text")
    raw = Path(representations[-1]["file"]).read_text(encoding="utf-8", errors="replace")
    return expand_repetitions(raw)


def code_digest(assembly: str) -> str:
    instructions = []
    for raw in assembly.splitlines():
        code = raw.partition(";")[0].split("//", 1)[0].strip()
        if re.match(r"[a-z][a-z0-9_]*\b", code) and not code.endswith(":"):
            instructions.append(" ".join(code.split()))
    if not instructions:
        raise run.VopdOperandsError("final ISA has no instructions")
    return hashlib.sha256("\n".join(instructions).encode()).hexdigest()


def backend_vopd_statistic(result: dict, parsed_count: int) -> tuple[str, int | None]:
    """Cross-check ACO's counter only for ACO; LLVM's reported zero is not a counter."""
    names = {r.get("name") for r in result.get("representations", [])}
    if "ACO IR" in names and "LLVM IR" not in names:
        value = (result.get("statistics") or {}).get("VOPD")
        if value is None or int(value) != parsed_count:
            raise run.VopdOperandsError("ACO VOPD counter/ISA disagreement")
        return "aco", int(value)
    if "LLVM IR" in names and "ACO IR" not in names:
        return "llvm", None
    raise run.VopdOperandsError("cannot identify compiler IR for VOPD statistic")


def qualify(session: Session, manifest_path: Path, profile: str, subgroup_size: int,
            label: str) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("kind") != "vopd_operand_source_matrix" or len(manifest.get("cases", {})) not in (11, 13):
        raise run.VopdOperandsError("expected the frozen eleven-case A1 source manifest, or thirteen with the A5 remedies")
    if subgroup_size != 32:
        raise run.VopdOperandsError("A1 pairing contrast requires actual wave32")
    run.build(session)
    rows = {}
    for name, case in sorted(manifest["cases"].items()):
        source = manifest_path.parent / case["source"]
        if provenance.sha256_file(source) != case["sha256"]:
            raise run.VopdOperandsError(f"source hash mismatch: {name}")
        spv = run.variant_spv(session, source, {})
        session.record_artifact(spv, kind="vopd_operands_spv", producer="vopd_operands.qualify")
        result = run.dispatch(session, profile, f"{label}_{name}_compile", spv,
                              count=64, iterations=64, mode="compile",
                              required_subgroup=subgroup_size)
        assembly = final_assembly(result)
        # The Vulkan runner retains raw final assembly; analysis.pairing expects
        # Fossilize's named-section envelope. Add only that envelope, preserving
        # every instruction byte from the retained representation.
        report = pairing.analyse_text("Representation: Final Assembly\n" + assembly,
                                      path=str(source), stage="compute")
        stats = result.get("statistics") or {}
        backend, vopd_stat = backend_vopd_statistic(result, report.already_vopd)
        raw_waves = stats.get("Subgroups per SIMD")
        literal_hex = sorted(set(re.findall(r"0x[0-9a-fA-F]{8}", assembly)))
        dual_shared_literal = sum("v_dual_" in line and line.lower().count("0x43808000") >= 2
                                  for line in assembly.splitlines())
        wanted_literals = {"equal": ["0x43808000"], "conflict": ["0x43808000", "0x43818000"],
                           "one": ["0x43808000"], "sgpr": ["0x43808000"],
                           "hoist_v": ["0x43808000"], "hoist_s": ["0x43808000"],
                           "none": []}[case["literal_design"]]
        missing_literals = [word for word in wanted_literals if word.lower() not in
                            {x.lower() for x in literal_hex}]
        rows[name] = {"source": str(source), "source_sha256": case["sha256"],
                      "compiler_identity": run.compiler_identity(result),
                      "spv_sha256": provenance.sha256_file(spv), "code_sha256": code_digest(assembly),
                      "actual_wave": result["subgroup_size"], "vgprs": stats.get("VGPRs"),
                      "max_waves_wave32_equiv": raw_waves,
                      "physical_wave_capacity": raw_waves if raw_waves is not None else None,
                      "spilled_vgprs": stats.get("Spilled VGPRs"),
                      "vopd": report.already_vopd, "backend": backend, "vopd_statistic": vopd_stat,
                      "pairing": asdict(report),
                      "literal_hex_in_isa": literal_hex,
                      "dual_shared_literal": dual_shared_literal,
                      "literal_materialized": not missing_literals,
                      "missing_literal_encodings": missing_literals,
                      "source_order": case["source_order"],
                      "pressure_words": case["pressure_words"]}
    baseline = rows["base"]
    for name, row in rows.items():
        failures = []
        case = manifest["cases"][name]
        signature = case["min_signature"]
        if row["actual_wave"] != signature["actual_wave"]:
            failures.append("actual subgroup size differs from min_signature")
        if name != "base" and row["code_sha256"] == baseline["code_sha256"]:
            failures.append("source perturbation produced baseline machine code")
        if not row["literal_materialized"]:
            failures.append(f"literal encodings missing: {row['missing_literal_encodings']}")
        if profile.endswith("novopd"):
            if row["vopd"] != signature["vopd_disabled_exact"]:
                failures.append("novopd profile still emitted VOPD")
        elif row["vopd"] == 0 or (
                row["vopd"] - baseline["vopd"] < signature["vopd_enabled_delta_from_base"]
                if signature.get("vopd_delta_is_minimum")
                else row["vopd"] - baseline["vopd"] != signature["vopd_enabled_delta_from_base"]):
            failures.append("pairing-enabled VOPD count missed min_signature")
        if not profile.endswith("novopd") and signature["require_shared_literal_pair"]:
            if row["dual_shared_literal"] == 0:
                failures.append("equal literal did not form its extra VOPD pair")
        if not profile.endswith("novopd") and signature["require_literal_conflict"]:
            if row["pairing"]["outcomes"].get("literal_conflict", 0) == 0:
                failures.append("conflicting literals did not block the auxiliary pair")
        if signature["require_sgpr_and_literal"] and (
                row["pairing"]["ineligible_reasons"].get("sgpr_and_literal", 0) == 0):
            failures.append("SGPR plus literal was not materialized in final ISA")
        if signature["require_vgprs_above_base"] and (
                row["vgprs"] is None or row["vgprs"] <= baseline["vgprs"]):
            failures.append("pressure source did not raise emitted VGPR demand")
        row["min_signature"] = signature
        row["gate_failures"] = failures
        row["static_qualified"] = not failures
    return {"schema_version": 1, "profile": profile, "required_subgroup": subgroup_size,
            "manifest_sha256": provenance.sha256_file(manifest_path), "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--subgroup-size", type=int, choices=(32,), default=32)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    session = Session.create("microbench", "a1-operand-qualify",
                             note="Track A1 compile-only emitted-code checks; no timing")
    report = qualify(session, args.manifest, args.profile, args.subgroup_size, args.label)
    out = session.subdir("reports") / "vopd_operands_qualification.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind="vopd_operands_qualification", producer="vopd_operands.qualify")
    session.close()
    print(f"SESSION={session.session_id} STATIC_QUALIFIED="
          f"{sum(x['static_qualified'] for x in report['cases'].values())}/{len(report['cases'])} REPORT={out}")


if __name__ == "__main__":
    main()
