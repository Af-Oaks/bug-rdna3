"""Compile and validate useful-work VOPD shared-source bank conflict and bank-nudge probes."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict
from pathlib import Path

from analysis import pairing
from core import provenance, util
from core.session import Session

from . import run
from .generate import render
from .qualify import backend_vopd_statistic, code_digest, expand_repetitions, final_assembly

_BLOCK = re.compile(r"(?m)^(BB\w+):\s*\n(.*?)(?=^BB\w+:|\Z)", flags=re.S)
_BRANCH_TARGET = re.compile(r"(?m)^\s*s_c?branch\w*\s+\.?L?(BB\w+)\b")
_ADD_MNEMONICS = {"v_add_f32", "v_add_f32_e32", "v_add_f32_e64", "v_dual_add_f32"}

NORMAL_VARIANTS = ("bank0_blocked", "bank1_blocked", "bank2_remedy", "shared_z_compensated")
BANK_VARIANTS = (*NORMAL_VARIANTS, "bank1_fault")


def _slot(slot: str) -> tuple[str, int]:
    match = re.fullmatch(r"([A-Za-z0-9_-]+)@(32|64)", slot)
    if not match:
        raise run.VopdOperandsError(f"profile slot must include @32 or @64: {slot!r}")
    return match.group(1), int(match.group(2))


def render_bank_variant(name: str) -> str:
    """Render one of the five shared-source bank probe shaders from the base template."""
    if name not in BANK_VARIANTS:
        raise run.VopdOperandsError(f"unknown bank probe variant: {name!r}")
    source_text = render("none", 0, 0)
    old_step = "        sum += input_value.zw;"
    if source_text.count(old_step) != 8:
        raise run.VopdOperandsError("base source no longer has eight useful additions")
    loop_header = "    for (uint i = 0u; i < pc.iterations; i += 8u) {"
    output_line = "    dst.data[gid] = vec4(sum, input_value.zw);"
    if source_text.count(loop_header) != 1 or source_text.count(output_line) != 1:
        raise run.VopdOperandsError("base source structure changed")

    if name == "shared_z_compensated":
        source_text = source_text.replace(old_step, "        sum += vec2(input_value.z);")
        comp = "    sum.y += float(pc.iterations) * (input_value.w - input_value.z);\n"
        return source_text.replace(output_line, comp + output_line)

    step_expr = ("input_value.z + uintBitsToFloat(gid >> 31u)"
                 if name == "bank0_blocked"
                 else "input_value.z + uintBitsToFloat(opaque)")
    source_text = source_text.replace(
        loop_header,
        f"    float step_z = {step_expr};\n{loop_header}",
    )
    source_text = source_text.replace(old_step, "        sum += vec2(step_z);")
    if name == "bank1_fault":
        source_text = source_text.replace(
            "        sum += vec2(step_z);\n    }",
            "        sum += vec2(step_z);\n        sum += vec2(step_z);\n    }",
        )
    iter_expr = ("float(pc.iterations + (gid >> 31u))"
                 if name == "bank2_remedy"
                 else "float(pc.iterations)")
    comp = f"    sum.y += {iter_expr} * (input_value.w - input_value.z);\n"
    return source_text.replace(output_line, comp + output_line)


def audit_work_loop(assembly: str, source: Path | str, expected_adds: int = 16) -> dict:
    """Locate the single backward-branch work loop and inspect its FP32 additions and VOPD pairing."""
    by_label: dict[str, str] = {}
    seen: set[str] = set()
    back_targets: list[str] = []
    for match in _BLOCK.finditer(assembly):
        label, body = match.group(1), match.group(2)
        if label in by_label:
            raise run.VopdOperandsError(f"duplicate basic-block label {label} in assembly")
        by_label[label] = body
        seen.add(label)
        for target in _BRANCH_TARGET.findall(body):
            if target in seen:
                back_targets.append(target)
    if len(back_targets) != 1:
        raise run.VopdOperandsError(f"missing or ambiguous backward-branch work loop: {back_targets}")
    loop_label = back_targets[0]
    expanded_loop = expand_repetitions(by_label[loop_label])
    loop_pairing = pairing.analyse_text(
        f"Representation: Final Assembly\n{loop_label}:\n{expanded_loop}",
        path=str(source),
        stage="compute",
    )
    scalar_adds = 0
    step_regs: set[int] = set()
    for raw in expanded_loop.splitlines():
        line = raw.partition(";")[0].split("//", 1)[0].strip()
        if not line or line.endswith(":"):
            continue
        for half in line.split("::"):
            insn = pairing.parse_instruction(half.strip(), 0)
            if insn is None or insn.mnemonic not in _ADD_MNEMONICS:
                continue
            scalar_adds += 1
            if insn.dst is not None and insn.dst.kind == "vgpr":
                for op in insn.srcs:
                    if op.kind == "vgpr" and op.reg != insn.dst.reg:
                        step_regs.add(op.reg)
    return {
        "loop_label": loop_label,
        "scalar_fp32_adds": scalar_adds,
        "expected_scalar_fp32_adds": expected_adds,
        "passed": scalar_adds == expected_adds,
        "vopd": loop_pairing.already_vopd,
        "bank_conflict": loop_pairing.outcomes.get("bank_conflict", 0),
        "would_pair_with_swap": loop_pairing.outcomes.get("would_pair_with_swap", 0),
        "would_pair": loop_pairing.outcomes.get("would_pair", 0),
        "step_vgprs": [f"v{reg}" for reg in sorted(step_regs)],
        "step_banks": sorted({reg & 3 for reg in step_regs}),
        "pairing": asdict(loop_pairing),
    }


def evaluate_bank_gates(name: str, backend: str, profile: str, row: dict) -> list[str]:
    """Check work-loop and bank-placement qualification gates for one compiled variant."""
    failures: list[str] = []
    loop = row["work_loop"]
    if row["actual_wave"] != 32:
        failures.append("actual subgroup size differs from wave32")
    if name == "bank1_fault":
        if loop["passed"] or loop["scalar_fp32_adds"] != 18:
            failures.append(f"fault work loop expected 18 scalar adds (passed=False), got {loop['scalar_fp32_adds']}")
        return failures
    if not loop["passed"]:
        failures.append(f"work loop scalar_fp32_adds {loop['scalar_fp32_adds']} != {loop['expected_scalar_fp32_adds']}")
    if backend != "aco":
        return failures
    expected_bank = {"bank0_blocked": 0, "bank1_blocked": 1,
                     "bank2_remedy": 2, "shared_z_compensated": 2}[name]
    if loop["step_banks"] != [expected_bank]:
        failures.append(f"expected shared step VGPR in bank {expected_bank}, got {loop['step_banks']}")
    if profile.endswith("novopd"):
        if row["vopd"] != 0 or loop["vopd"] != 0:
            failures.append("novopd profile still emitted VOPD")
        if name in ("bank0_blocked", "bank1_blocked") and loop["bank_conflict"] < 8:
            failures.append(f"expected >= 8 loop bank conflicts under novopd, got {loop['bank_conflict']}")
        if name in ("bank2_remedy", "shared_z_compensated") and (
                loop["would_pair_with_swap"] + loop["would_pair"] < 8 or loop["bank_conflict"] != 0):
            failures.append("expected >= 8 swappable loop pairs and 0 loop bank conflicts under novopd")
    else:
        if name in ("bank0_blocked", "bank1_blocked"):
            if loop["vopd"] != 0 or loop["bank_conflict"] < 8:
                failures.append(f"blocked bank variant failed to block loop VOPD (vopd={loop['vopd']}, "
                                f"bank_conflict={loop['bank_conflict']})")
        elif name in ("bank2_remedy", "shared_z_compensated"):
            if loop["vopd"] != 8 or loop["bank_conflict"] != 0:
                failures.append(f"bank-2 variant failed to form 8 loop VOPD pairs (vopd={loop['vopd']}, "
                                f"bank_conflict={loop['bank_conflict']})")
    return failures


def compare_matrix(session: Session, label: str, slots: list[str]) -> dict:
    """Compile, work-loop-audit and exact-validate the 4 normal + 1 fault bank probes across profiles."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise run.VopdOperandsError("a fresh simple label is required")
    if len(slots) < 2 or len(set(slots)) != len(slots):
        raise run.VopdOperandsError("bank-probe needs at least two distinct profile slots")
    profiles = [_slot(slot) for slot in slots]
    if any(wave != 32 for _, wave in profiles):
        raise run.VopdOperandsError("VOPD bank probes require wave32 (@32)")
    output_dir = run.artifacts_root() / "bank_probe" / label
    if output_dir.exists():
        raise run.VopdOperandsError(f"refusing to reuse {output_dir}")
    sources_dir = output_dir / "sources"
    sources_dir.mkdir(parents=True)
    sources: dict[str, Path] = {}
    for name in BANK_VARIANTS:
        path = sources_dir / f"{name}.comp"
        path.write_text(render_bank_variant(name), encoding="utf-8")
        session.record_artifact(path, kind="vopd_operands_bank_source",
                                producer="microbench.vopd_operands.probe_bank")
        sources[name] = path

    run.build(session)
    arms = []
    for index, (profile, wave) in enumerate(profiles):
        slot_name = slots[index]
        cases: dict[str, dict] = {}
        identities: set[str] = set()
        for name in BANK_VARIANTS:
            source = sources[name]
            spv = run.variant_spv(session, source, {})
            session.record_artifact(spv, kind="vopd_operands_spv",
                                    producer="microbench.vopd_operands.probe_bank")
            compiled = run.dispatch(session, profile, f"{label}_p{index}_{name}_compile", spv,
                                    count=64, iterations=64, mode="compile", required_subgroup=wave)
            assembly = final_assembly(compiled)
            shader_pairing = pairing.analyse_text("Representation: Final Assembly\n" + assembly,
                                                  path=str(source), stage="compute")
            backend, vopd_stat = backend_vopd_statistic(compiled, shader_pairing.already_vopd)
            work_loop = audit_work_loop(assembly, source, expected_adds=16)
            stats = compiled.get("statistics") or {}
            comp_id = run.compiler_identity(compiled)
            identities.add(json.dumps(comp_id, sort_keys=True))
            row = {
                "source": str(source),
                "source_sha256": provenance.sha256_file(source),
                "spv_sha256": provenance.sha256_file(spv),
                "code_sha256": code_digest(assembly),
                "compiler_identity": comp_id,
                "backend": backend,
                "actual_wave": compiled["subgroup_size"],
                "vgprs": stats.get("VGPRs"),
                "sgprs": stats.get("SGPRs"),
                "instructions": stats.get("Instructions"),
                "valu": stats.get("VALU"),
                "vopd": shader_pairing.already_vopd,
                "vopd_statistic": vopd_stat,
                "pairing": asdict(shader_pairing),
                "work_loop": work_loop,
            }
            failures = evaluate_bank_gates(name, backend, profile, row)
            row["gate_failures"] = failures
            row["static_qualified"] = not failures
            if failures:
                raise run.VopdOperandsError(f"{slot_name} {name} failed bank probe gate: {failures}")

            expect_fault = name == "bank1_fault"
            validated = run.dispatch(
                session, profile, f"{label}_p{index}_{name}_validate", spv,
                count=65, iterations=64, mode="validate", warmup=1, repetitions=2,
                required_subgroup=wave, expect_oracle_failure=expect_fault,
            )
            if code_digest(final_assembly(validated)) != row["code_sha256"]:
                raise run.VopdOperandsError(f"{slot_name} {name}: executable changed between compile and validate")
            if run.compiler_identity(validated) != comp_id:
                raise run.VopdOperandsError(f"{slot_name} {name}: compiler identity changed between compile and validate")
            row["validation"] = {
                "expected_oracle_failure": expect_fault,
                "oracle_passed": validated["oracle_passed"],
                "readbacks_checked": validated["readbacks_checked"],
                "mismatched_invocations": validated["mismatched_invocations"],
                "run_directory": validated["run_directory"],
            }
            cases[name] = row

        if len(identities) != 1:
            raise run.VopdOperandsError(f"{slot_name}: compiler identity changed across bank variants")
        ref_spv = run.variant_spv(session, sources["shared_z_compensated"], {})
        controls = []
        for control in ("zero-work", "partial-write", "corrupt-output"):
            run.dispatch(session, profile, f"{label}_p{index}_negative_{control}", ref_spv,
                         count=65, iterations=64, mode="validate", control=control,
                         warmup=1, repetitions=1, required_subgroup=wave)
            controls.append(control)
        arm = {
            "slot": slot_name,
            "profile": profile,
            "required_subgroup": wave,
            "qualified_normal": sum(cases[k]["static_qualified"] for k in NORMAL_VARIANTS),
            "validated_normal": sum(cases[k]["validation"]["oracle_passed"] is True for k in NORMAL_VARIANTS),
            "fault_rejected": (cases["bank1_fault"]["validation"]["oracle_passed"] is False
                               and cases["bank1_fault"]["work_loop"]["passed"] is False),
            "negative_controls": controls,
            "cases": cases,
        }
        arm_path = output_dir / f"profile-{index}-{profile}.json"
        util.write_json(arm_path, arm)
        session.record_artifact(arm_path, kind="vopd_operands_bank_arm",
                                producer="microbench.vopd_operands.probe_bank")
        arms.append(arm)

    first = arms[0]["cases"]
    for arm in arms[1:]:
        for name, row in arm["cases"].items():
            ref = first[name]
            if row["spv_sha256"] != ref["spv_sha256"]:
                raise run.VopdOperandsError(f"{name}: profile SPIR-V differs")
            for key in ("device_id", "vendor_id"):
                if row["compiler_identity"][key] != ref["compiler_identity"][key]:
                    raise run.VopdOperandsError(f"{name}: profile {key} differs")

    result = {
        "schema_version": 1,
        "kind": "vopd_operands_bank_probe_matrix",
        "label": label,
        "slots": slots,
        "timing": "not run",
        "source_sha256": provenance.sha256_file(Path(__file__)),
        "arms": arms,
    }
    summary = output_dir / "summary.json"
    util.write_json(summary, result)
    session.record_artifact(summary, kind="vopd_operands_bank_probe",
                            producer="microbench.vopd_operands.probe_bank")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--profile", default="stock-wave32")
    parser.add_argument("--label", required=True)
    parser.add_argument("--validate", action="store_true",
                        help="restore the baseline y result after the loop, then check exact outputs")
    args = parser.parse_args()
    source_text = render("none", 0, 0)
    old = "        sum += input_value.zw;"
    if source_text.count(old) != 8:
        raise run.VopdOperandsError("base source no longer has eight useful additions")
    source_text = source_text.replace(old, "        sum += vec2(input_value.z);")
    if args.validate:
        output_line = "    dst.data[gid] = vec4(sum, input_value.zw);"
        if source_text.count(output_line) != 1:
            raise run.VopdOperandsError("cannot place the exact-output compensation")
        source_text = source_text.replace(
            output_line,
            "    sum.y += float(pc.iterations) * (input_value.w - input_value.z);\n" + output_line)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    source = args.out_dir / ("shared_z_compensated.comp" if args.validate else "shared_z.comp")
    source.write_text(source_text, encoding="utf-8")

    session = Session.create("microbench", "a1-bank-probe",
                             note="Useful-work same-source bank probe; no timing")
    run.build(session)
    spv = run.variant_spv(session, source, {})
    result = run.dispatch(session, args.profile, f"{args.label}_shared_z_compile", spv,
                          count=64, iterations=64, mode="compile", required_subgroup=32)
    assembly = final_assembly(result)
    parsed = pairing.analyse_text("Representation: Final Assembly\n" + assembly,
                                  path=str(source), stage="compute")
    if parsed.already_vopd != result["statistics"]["VOPD"]:
        raise run.VopdOperandsError("driver VOPD counter disagrees with final ISA")
    validation = None
    if args.validate:
        checked = run.dispatch(session, args.profile, f"{args.label}_shared_z_validate", spv,
                               count=65, iterations=64, mode="validate", required_subgroup=32)
        controls = []
        for control in ("zero-work", "partial-write", "corrupt-output"):
            run.dispatch(session, args.profile, f"{args.label}_negative_{control}", spv,
                         count=65, iterations=64, mode="validate", control=control,
                         warmup=1, repetitions=1, required_subgroup=32)
            controls.append(control)
        validation = {"oracle_passed": checked["oracle_passed"],
                      "readbacks_checked": checked["readbacks_checked"],
                      "mismatched_invocations": checked["mismatched_invocations"],
                      "negative_controls_caught": controls,
                      "run_directory": checked["run_directory"]}
    report = {"schema_version": 1, "status": "compile_only",
              "source": str(source), "source_sha256": provenance.sha256_file(source),
              "spv_sha256": provenance.sha256_file(spv), "code_sha256": code_digest(assembly),
              "profile": args.profile, "actual_wave": result["subgroup_size"],
              "statistics": result["statistics"], "pairing": asdict(parsed),
              "execution_and_oracle": validation if validation else "NOT RUN"}
    if validation:
        report["status"] = "exact_output_validated"
    out = session.subdir("reports") / "a1_bank_probe.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind="a1_bank_probe", producer="vopd_operands.probe_bank")
    session.close()
    print(f"SESSION={session.session_id} BANK="
          f"{parsed.outcomes.get('bank_conflict', 0)} VOPD={parsed.already_vopd} "
          f"VALIDATED={bool(validation)} REPORT={out}")


if __name__ == "__main__":
    main()
