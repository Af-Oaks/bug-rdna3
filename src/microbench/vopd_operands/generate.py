"""Emit exact-oracle A1 kernels with VOPD pairing and literal/pressure probes.

Source order and literals are requested perturbations. Only final ISA establishes
whether a literal was encoded or a pair was formed/rejected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from core.errors import TccError


class OperandGenerationError(TccError):
    """Invalid source variant or reused output directory."""


CASES = {
    "base": ("none", 0, 0),
    "equal_literal_o0": ("equal", 0, 0),
    "equal_literal_o1": ("equal", 1, 0),
    "conflicting_literal_o0": ("conflict", 0, 0),
    "conflicting_literal_o1": ("conflict", 1, 0),
    "one_literal_o0": ("one", 0, 0),
    "one_literal_o1": ("one", 1, 0),
    "sgpr_literal_o0": ("sgpr", 0, 0),
    "pressure_16": ("none", 0, 16),
    "pressure_48": ("none", 0, 48),
    "pressure_96": ("none", 0, 96),
    # A5 remedies (2026-10-26): the conflicting 259 kept, but taken from a register so the
    # auxiliary pair no longer needs two different literals. Prediction: the pair returns.
    "conflict_hoisted_vgpr_o0": ("hoist_v", 0, 0),
    "conflict_hoisted_sgpr_o0": ("hoist_s", 0, 0),
}


def render(literal: str, order: int, pressure: int) -> str:
    if literal not in ("none", "equal", "conflict", "one", "sgpr", "hoist_v", "hoist_s") or order not in (0, 1):
        raise OperandGenerationError("invalid literal/order choice")
    if pressure not in (0, 16, 48, 96):
        raise OperandGenerationError("unsupported frozen pressure level")
    lines = [
        "#version 450",
        "layout(local_size_x = 64) in;",
        "layout(std430, set = 0, binding = 0) readonly buffer Input { vec4 data[]; } src;",
        "layout(std430, set = 0, binding = 1) writeonly buffer Output { vec4 data[]; } dst;",
        "layout(push_constant) uniform Constants { uint count; uint iterations; } pc;",
        "void main() {",
        "    uint gid = gl_GlobalInvocationID.x;",
        "    if (gid >= pc.count) return;",
        "    vec4 input_value = src.data[gid];",
        "    precise vec2 sum = input_value.xy;",
        "    uint opaque = pc.iterations >> 31u;",
        "    uint checksum = 0u;",
    ]
    for j in range(pressure):
        lines.append(f"    uint r{j} = gid * {2 * j + 3}u + pc.iterations;")
    if literal == "hoist_v":      # per-lane (gid >> 31 is 0), so a VGPR, not a literal or SGPR
        lines.append("    float k259 = 259.0 + float(gid >> 31u);")
    if literal == "hoist_s":      # uniform (opaque is 0), so an SGPR
        lines.append("    float k259 = 259.0 + float(opaque);")
    lines.append("    for (uint i = 0u; i < pc.iterations; i += 8u) {")
    if literal != "none":
        right = {"equal": "257.0", "conflict": "259.0", "one": "input_value.w",
                 "sgpr": "input_value.w", "hoist_v": "k259", "hoist_s": "k259"}[literal]
        left = "fma(sum.x, float(pc.iterations), 257.0)" if literal == "sgpr" else "sum.x + 257.0"
        aux = [("x", left), ("y", f"sum.y + {right}")]
        if order:
            aux.reverse()
        for lane, expression in aux:
            lines.append(f"        precise float aux_{lane} = {expression};")
        lines.append("        checksum ^= floatBitsToUint(aux_x) ^ floatBitsToUint(aux_y);")
    for j in range(pressure):
        lines.append(f"        r{j} = (r{j} << 5u) ^ (r{j} >> 2u) ^ (gid + {j + 1}u);")
    lines.extend(["        sum += input_value.zw;" for _ in range(8)])
    lines.append("    }")
    for j in range(pressure):
        lines.append(f"    checksum ^= r{j};")
    lines.extend(["    sum += vec2(uintBitsToFloat(opaque * checksum));",
                  "    dst.data[gid] = vec4(sum, input_value.zw);", "}"])
    return "\n".join(lines) + "\n"


def generate(out_dir: Path) -> dict:
    rendered = {name: render(*args) for name, args in CASES.items()}
    out_dir.mkdir(parents=True, exist_ok=False)
    cases = {}
    for name, content in rendered.items():
        source = out_dir / f"{name}.comp"
        source.write_text(content, encoding="utf-8")
        literal, order, pressure = CASES[name]
        cases[name] = {"source": source.name, "sha256": hashlib.sha256(content.encode()).hexdigest(),
                       "literal_design": literal, "source_order": order, "pressure_words": pressure,
                       "min_signature": {
                           "actual_wave": 32,
                           "vopd_enabled_delta_from_base": 1 if literal in ("equal", "hoist_v", "hoist_s") else 0,
                           # A remedy predicts that the blocked pair returns; more pairs is a
                           # stronger outcome, not a failure (first remedy run: +2 and +3).
                           "vopd_delta_is_minimum": literal in ("hoist_v", "hoist_s"),
                           "vopd_disabled_exact": 0,
                           "require_shared_literal_pair": literal == "equal",
                           "require_literal_conflict": literal == "conflict",
                           "require_sgpr_and_literal": literal == "sgpr",
                           "require_vgprs_above_base": pressure > 0}}
    manifest = {"schema_version": 1, "kind": "vopd_operand_source_matrix",
                "scope": "source perturbations; literal and pairing outcomes need final-ISA checks",
                "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "iteration_multiple": 8,
                "exact_oracle": "8 two-chain integer additions per pass; auxiliary checksum multiplied by iterations>>31=0",
                "cases": cases}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                          encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    manifest = generate(args.out_dir)
    print(f"{len(manifest['cases'])} source variants: {args.out_dir}")


if __name__ == "__main__":
    main()
