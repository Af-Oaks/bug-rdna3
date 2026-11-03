"""Test dataflow in the unchanged MB-050 shader with single-address probe impulses."""

import json
import re
import struct
from pathlib import Path

from core import provenance, util
from core.session import Session

from . import address_fault, backend_compare, explore, oracle, run

COUNT = 64
ITERATIONS = 64
PROBE_BYTES = 4096
VALUES = (1, 2, 4, 8)


def addresses(value: int, iterations: int = ITERATIONS) -> list[int]:
    return [((p * 40503 + j * 977 + iterations) & 255) for p in range(2) for j in range(value)]


def verify_impulse_output(path: Path, iterations: int = ITERATIONS) -> None:
    raw = path.read_bytes()
    if len(raw) != COUNT * 16:
        raise run.MechanismsError(f"wrong impulse readback size: {path}")
    for gid, actual in enumerate(struct.iter_unpack("=4f", raw)):
        x, y, z, w = oracle.expected(gid, iterations)
        if actual != (float(x + 1), float(y + 1), float(z), float(w)):
            raise run.MechanismsError(f"unexpected impulse output for invocation {gid}: {actual}")


def check(session: Session, label: str, profiles: list[str], ladder: str = "MB-050") -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not profiles or len(set(profiles)) != len(profiles):
        raise run.MechanismsError("scalar density impulse needs a fresh label and distinct profiles")
    slots = [backend_compare._slot(p) for p in profiles]
    if ladder not in ("MB-050", "MB-051"):
        raise run.MechanismsError("impulse audit supports MB-050 and MB-051")
    lad = explore.definition()["ladders"][ladder]
    iterations = 2 * int(lad["step"])
    out_dir = run.artifacts_root() / "scalar_density_impulse" / label
    if out_dir.exists():
        raise run.MechanismsError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    run.build(session)
    variants = {v: run.variant_spv(session, lad["kernel"], explore._defines(lad, v)) for v in VALUES}
    rows = []
    for slot_index, (profile, subgroup) in enumerate(slots):
        for value in VALUES:
            indices = addresses(value, iterations)
            if len(set(indices)) != len(indices):
                raise run.MechanismsError(f"overlapping probe addresses for {value}")
            prefix = f"{label}_p{slot_index}_v{value}"
            spv = variants[value]
            kwargs = {"memory": "vram", "probe_bytes": PROBE_BYTES, "required_subgroup": subgroup}
            compiled = run.dispatch(session, profile, prefix + "_compile", spv, COUNT, iterations,
                                    mode="compile", **kwargs)
            asm, code, _ = backend_compare._assembly(compiled)
            gate = explore.work_loop_audit(asm, explore.work_loop_gate_for_value(ladder, lad, value))
            if not gate["passed"]:
                raise run.MechanismsError(f"{prefix}: work gate failed: {gate}")
            identity = backend_compare._identity(session, prefix + "_compile", compiled, profile)
            name = prefix + "_normal"
            normal = run.dispatch(session, profile, name, spv, COUNT, iterations, mode="validate",
                                  warmup=1, repetitions=1, **kwargs)
            _, normal_code, _ = backend_compare._assembly(normal)
            if normal_code != code or backend_compare._identity(session, name, normal, profile) != identity:
                raise run.MechanismsError(f"{name}: normal identity differs")
            for index, probe_index in enumerate(indices):
                name = f"{prefix}_i{index}"
                pattern = f"impulse:{probe_index}"
                try:
                    run.dispatch(session, profile, name, spv, COUNT, iterations, mode="validate",
                                 warmup=1, repetitions=1, probe_pattern=pattern, **kwargs)
                except run.MechanismsError:
                    pass
                else:
                    raise run.MechanismsError(f"impulse unexpectedly passed: {name}")
                directory = run.run_directory(name)
                verdict = address_fault.verify_fault(directory, profile, subgroup, COUNT, iterations)
                record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
                raw = record["raw"]
                if raw.get("probe_pattern") != pattern or raw.get("probe_bytes") != PROBE_BYTES:
                    raise run.MechanismsError(f"{name}: incorrect probe identity")
                data = {**raw, "identity": record["identity"]}
                _, impulse_code, _ = backend_compare._assembly(data)
                if impulse_code != code or backend_compare._identity(session, name, data, profile) != identity:
                    raise run.MechanismsError(f"{name}: impulse changed the compiled identity")
                verify_impulse_output(directory / "result.json.output.bin", iterations)
                session.record_artifact(directory / "record.json", kind="mechanisms_scalar_density_impulse",
                                        producer="microbench.mechanisms.scalar_density_impulse")
                rows.append({"slot": profiles[slot_index], "value": value, "pass": index // value,
                             "load": index % value, "probe_index": probe_index, "identity": identity,
                             "code_sha256": code, "validation": str(directory), **verdict})
    result = {"kind": "mechanisms_scalar_density_impulse", "ladder": ladder, "count": COUNT, "iterations": iterations,
              "probe_bytes": PROBE_BYTES, "timing": "not run", "source_sha256": provenance.sha256_file(__file__),
              "results": rows}
    output = out_dir / "summary.json"
    util.write_json(output, result)
    session.record_artifact(output, kind="mechanisms_scalar_density_impulse_summary",
                            producer="microbench.mechanisms.scalar_density_impulse")
    return result
