"""Compile generated Track A kernels and gate them on observed final ISA.

This is a compile-only/validation instrument. It never reports a timing result.
Unqualified variants remain visible in the output with explicit failed gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from core import provenance
from core.session import Session

from . import run

OPCODE = re.compile(r"^\s*([a-z][a-z0-9_]*)\b")
VMEM = ("buffer_load", "global_load", "flat_load", "image_load", "scratch_load")
LABEL = re.compile(r"^\s*(BB\d+):")
BRANCH = re.compile(r"^\s*s_(?:c?branch)\w*\s+(BB\d+)")
REPEATED = re.compile(r"^\(then repeated (\d+) times\)$")


def expand_repetitions(assembly: str) -> str:
    """Expand bounded RADV instruction repeats before hashing or analysis."""
    lines = []
    previous = None
    for raw in assembly.splitlines():
        stripped = raw.strip()
        if stripped.startswith("(then repeated"):
            match = REPEATED.fullmatch(stripped)
            if not match or previous is None or int(match.group(1)) > 4096:
                raise run.PatternAttackError("invalid repeated-instruction marker")
            lines.extend([previous] * int(match.group(1)))
            continue
        code = raw.partition(";")[0].split("//", 1)[0].strip()
        previous = raw if code and not code.endswith(":") and OPCODE.match(code) else None
        lines.append(raw)
    return "\n".join(lines)


def loop_pointer_loads(assembly: str) -> int:
    """`s_load*` (pointer/descriptor loads, not `s_buffer_load` data) inside a loop body.

    A loop body is the span from a label to a later branch back to it. Added 2026-10-26: the
    pattern kernels reload the probe descriptor on every pass of a top-tested loop (A3).
    """
    labels, spans, loads = {}, [], []
    for pos, raw in enumerate(expand_repetitions(assembly).splitlines()):
        code = raw.partition(";")[0]
        if (label := LABEL.match(code)):
            labels[label.group(1)] = pos
        elif (branch := BRANCH.match(code)) and branch.group(1) in labels:
            spans.append((labels[branch.group(1)], pos))
        elif (op := OPCODE.match(code)) and op.group(1).startswith("s_load"):
            loads.append(pos)
    return sum(any(a < pos < b for a, b in spans) for pos in loads)


def machine_code(assembly: str) -> str:
    """Hash encodings when present, otherwise normalized emitted instruction text."""
    words, text = [], []
    all_encoded = True
    for raw in expand_repetitions(assembly).splitlines():
        line, _, suffix = raw.partition(";")
        line = line.split("//", 1)[0].strip()
        if not OPCODE.match(line) or line.endswith(":"):
            continue
        text.append(" ".join(line.split()))
        encoding = suffix.strip()
        if re.fullmatch(r"[0-9a-fA-F]{8}(?:\s+[0-9a-fA-F]{8})*", encoding):
            words.append(encoding.lower())
        else:
            all_encoded = False
    if not text:
        raise run.PatternAttackError("no final ISA instructions")
    return hashlib.sha256("\n".join(words if all_encoded else text).encode()).hexdigest()


def features(assembly: str, statistics: dict, subgroup_size: int) -> dict:
    """Static counts and VMEM load-to-next-vmcnt-wait distance, never latency."""
    mnemonics = []
    for raw in expand_repetitions(assembly).splitlines():
        code = raw.partition(";")[0].split("//", 1)[0]
        match = OPCODE.match(code)
        if match and not code.rstrip().endswith(":"):
            mnemonics.append((match.group(1), code))
    pending, distances = [], []
    for pos, (mn, line) in enumerate(mnemonics):
        if mn.startswith(VMEM):
            pending.append(pos)
        if (mn == "s_waitcnt" and "vmcnt" in line) or mn == "s_waitcnt_vmcnt":
            distances.extend(pos - previous for previous in pending)
            pending.clear()
    raw_waves = statistics.get("Subgroups per SIMD")
    if subgroup_size not in (32, 64) or (raw_waves is not None and raw_waves % (subgroup_size // 32)):
        raise run.PatternAttackError("cannot normalize driver wave capacity")
    physical_waves = raw_waves // (subgroup_size // 32) if raw_waves is not None else None
    return {"instructions": len(mnemonics),
            "valu_add": sum(mn.startswith("v_add") or
                            (mn.startswith("v_dual_") and "add" in mn) for mn, _ in mnemonics),
            "smem_loads": sum(mn.startswith(("s_load", "s_buffer_load")) for mn, _ in mnemonics),
            "loop_pointer_loads": loop_pointer_loads(assembly),
            "vmem_loads": sum(mn.startswith(VMEM) for mn, _ in mnemonics),
            "waitcnt": sum(mn.startswith("s_waitcnt") for mn, _ in mnemonics),
            "delay_alu": sum(mn == "s_delay_alu" for mn, _ in mnemonics),
            "vopd": sum(mn.startswith("v_dual_") for mn, _ in mnemonics),
            "vmem_to_next_wait_mean": sum(distances) / len(distances) if distances else None,
            "vmem_to_next_wait_n": len(distances), "vgprs": statistics.get("VGPRs"),
            "max_waves_wave32_equiv": raw_waves,
            "physical_wave_capacity": physical_waves,
            "lane_capacity": physical_waves * subgroup_size if physical_waves is not None else None,
            "spilled_vgprs": statistics.get("Spilled VGPRs"),
            "scratch_size": statistics.get("Scratch size")}


def gate(case: dict, observed: dict, baseline: dict, code_hash: str, baseline_hash: str) -> list[str]:
    failures = []
    rotated = case["mode"].endswith("_rotated")
    mode = case["mode"].removesuffix("_rotated")
    signature = case["min_signature"]
    metric, minimum = signature["metric"], signature["minimum"]
    actual = observed.get(metric)
    if actual is None or actual < minimum:
        failures.append(f"min_signature {metric}: {actual} < {minimum}")
    if mode == "baseline":
        return failures
    if code_hash == baseline_hash:
        failures.append("identical machine code to baseline")
    if mode == "scalar" and observed["smem_loads"] <= baseline["smem_loads"]:
        failures.append("no extra scalar load")
    if mode == "load_wait_spacing" and (observed["vmem_loads"] <= baseline["vmem_loads"]
                                        or observed["vmem_to_next_wait_n"] == 0):
        failures.append("no VMEM load followed by a vmcnt wait")
    if mode in ("registers", "register_ilp") and (observed["vgprs"] is None
                                or observed["vgprs"] < case["amount"]):
        failures.append(f"VGPRs below target {case['amount']}")
    if mode == "wait_chain" and observed["waitcnt"] <= baseline["waitcnt"]:
        failures.append("no extra wait instruction")
    if rotated and observed.get("loop_pointer_loads") is None:
        failures.append("loop pointer load analysis unavailable")
    elif rotated and observed["loop_pointer_loads"]:
        failures.append("descriptor load still inside the loop")
    return failures


def final_assembly(result: dict) -> str:
    representations = [r for r in result.get("representations", []) if r.get("is_text")]
    if not representations:
        raise run.PatternAttackError("pipeline has no retained text representation")
    return Path(representations[-1]["file"]).read_text(encoding="utf-8", errors="replace")


def qualify(session: Session, manifest_path: Path, profile: str, label: str,
            subgroup_size: int = 0) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or not manifest.get("cases"):
        raise run.PatternAttackError("invalid generated case manifest")
    run.build(session)
    base_dir = manifest_path.parent
    rows = {}
    cases = manifest["cases"]
    for name in sorted(cases, key=lambda n: (n != "baseline", n)):
        case = cases[name]
        source = base_dir / case["source"]
        if provenance.sha256_file(source) != case["sha256"]:
            raise run.PatternAttackError(f"source hash mismatch for {name}")
        spv = run.variant_spv(session, source, {})
        session.record_artifact(spv, kind="pattern_attack_spv", producer="pattern_attack.qualify")
        result = run.dispatch(session, profile, f"{label}_{name}_compile", spv,
                              count=64, iterations=64, mode="compile", probe_bytes=4096,
                              required_subgroup=subgroup_size)
        assembly = final_assembly(result)
        stats = result.get("statistics") or {}
        ir_names = {r.get("name") for r in result.get("representations", [])}
        if ("ACO IR" in ir_names) == ("LLVM IR" in ir_names):
            raise run.PatternAttackError(f"cannot identify compiler IR for {name}")
        backend = "aco" if "ACO IR" in ir_names else "llvm"
        observed = features(assembly, stats, result["subgroup_size"])
        if backend == "llvm":
            # LLVM's BB0_0 / .LBB labels are not handled by loop_pointer_loads.
            observed["loop_pointer_loads"] = None
        rows[name] = {"source": str(source), "source_sha256": case["sha256"],
                      "compiler_identity": run.compiler_identity(result),
                      "spv_sha256": provenance.sha256_file(spv),
                      "code_sha256": machine_code(assembly),
                      "wave": result["subgroup_size"],
                      "backend": backend, "features": observed,
                      "min_signature": case["min_signature"], "gate_failures": []}
    baseline = rows["baseline"]
    for name, case in cases.items():
        row = rows[name]
        row["gate_failures"] = gate(case, row["features"], baseline["features"],
                                    row["code_sha256"], baseline["code_sha256"])
        row["qualified"] = not row["gate_failures"]
    return {"schema_version": 1, "profile": profile, "required_subgroup": subgroup_size,
            "manifest_sha256": provenance.sha256_file(manifest_path), "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--profile", default="stock-wave32")
    parser.add_argument("--subgroup-size", type=int, choices=(32, 64), default=0)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    session = Session.create("microbench", "pattern-attack-qualify",
                             note="Track A compile-only final ISA gates; no timing")
    report = qualify(session, args.manifest, args.profile, args.label, args.subgroup_size)
    out = session.subdir("reports") / "pattern_attack_qualification.json"
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    session.record_artifact(out, kind="pattern_attack_qualification", producer="pattern_attack.qualify")
    session.close()
    passed = sum(row["qualified"] for row in report["cases"].values())
    print(f"SESSION={session.session_id} QUALIFIED={passed}/{len(report['cases'])} REPORT={out}")


if __name__ == "__main__":
    main()
