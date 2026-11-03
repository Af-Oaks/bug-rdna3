"""Generate exact-oracle Track A shaders from a hashed descriptive pattern spec.

The knobs are hypotheses, not estimates of dynamic game instruction frequency.
Qualification must inspect final ISA before any variant can be timed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from core.errors import TccError

MODES = ("scalar", "load_wait_spacing", "registers", "wait_chain", "register_ilp")
# Rotated loops (2026-10-26, A3 remedy): the same body in a do-while. nir_opt_licm hoists only
# from blocks that dominate the loop exit; a top-tested loop's body never does, so the probe
# descriptor load stays in the loop. In the rotated form the body dominates the exit.
ROTATED = ("scalar", "wait_chain")
# register_ilp (2026-10-26 review): a fixed number of register updates per loop pass,
# spread over L live registers. The `registers` ladder grew its work with L, so its time
# measured the work; this one holds the work and varies only ILP against allowed occupancy.
ILP_UPDATES = 480
ILP_LADDER = (16, 32, 48, 96, 160, 240)
# Bracket of the 168-VGPR cliff (2026-10-26): non-divisors of ILP_UPDATES spread the
# remainder over the first registers, so every case still makes exactly 480 updates.
ILP_BRACKET = (136, 144, 152, 168, 176, 184)
STAGES = ("fragment", "compute")


class PatternGenerationError(TccError):
    """A source spec or output path violates the frozen generator contract."""


def _bounded(value: float, lower: int, upper: int) -> int:
    if not math.isfinite(value):
        raise PatternGenerationError("nonfinite pattern target")
    return max(lower, min(upper, round(value)))


def _target(title: dict, stage: str) -> dict[str, int]:
    metrics = title["stages"][stage]["metrics"]
    census = title["census"][stage]
    return {
        "scalar": _bounded(metrics["smem_loads_p100"]["p50"], 1, 10),
        "load_wait_spacing": _bounded(metrics["load_use_distance_mean"]["p50"], 1, 48),
        "registers": _bounded(census["vgpr_p50"], 8, 96),
        "wait_chain": _bounded(metrics["waitcnt_p100"]["p50"], 1, 12),
    }


def _preamble() -> list[str]:
    return [
        "#version 450",
        "layout(local_size_x = 64) in;",
        "layout(std430, set = 0, binding = 0) readonly buffer Input { vec4 data[]; } src;",
        "layout(std430, set = 0, binding = 1) writeonly buffer Output { vec4 data[]; } dst;",
        "layout(std430, set = 0, binding = 2) readonly buffer Probe { vec4 data[]; } probe;",
        "layout(push_constant) uniform Constants { uint count; uint iterations; } pc;",
        "void main() {",
        "    uint gid = gl_GlobalInvocationID.x;",
        "    if (gid >= pc.count) return;",
        "    vec4 input_value = src.data[gid];",
        "    precise vec2 sum = input_value.xy;",
        "    uint opaque = pc.iterations >> 31u;",
    ]


def render(mode: str, amount: int) -> str:
    """Eight exact integer additions per loop pass; probe words are runtime zero.

    The runner fills the complete probe with +0.0 before warmup. The only
    extra contribution is from those words or an integer multiplied by
    `opaque`, which is zero throughout the runner's enforced iteration range.
    """
    if mode not in (*MODES, "baseline", *(f"{m}_rotated" for m in ROTATED)):
        raise PatternGenerationError(f"unknown mode {mode}")
    rotated = mode.endswith("_rotated")
    mode = mode.removesuffix("_rotated")
    if not 0 <= amount <= (240 if mode == "register_ilp" else 192):
        raise PatternGenerationError(f"invalid amount {amount}")
    if mode == "register_ilp" and not 1 <= amount <= ILP_UPDATES:
        raise PatternGenerationError(f"register_ilp amount {amount} outside 1..{ILP_UPDATES}")
    lines = _preamble()
    if mode in ("registers", "register_ilp"):
        for j in range(amount):
            lines.append(f"    uint r{j} = gid * {2 * j + 3}u + pc.iterations;")
    if mode == "load_wait_spacing":
        lines.append("    uint gap_state = gid + pc.iterations;")
    if rotated:
        # The runner's iteration range starts above zero, so the first pass always runs.
        lines.extend(["    uint i = 0u;", "    do {"])
    else:
        lines.append("    for (uint i = 0u; i < pc.iterations; i += 8u) {")
    if mode == "scalar":
        for j in range(amount):
            lines.append(f"        vec4 p{j} = probe.data[(pc.iterations + i + {31 * j}u) & 255u];")
            lines.append(f"        sum += p{j}.xy;")
    if mode == "load_wait_spacing":
        lines.append("        vec4 delayed = probe.data[(gid + i) & 255u];")
        for j in range(amount):
            lines.append(f"        gap_state = (gap_state << 1u) ^ (gap_state >> 3u) ^ {j + 1}u;")
    if mode == "wait_chain":
        lines.append("        uint chase = pc.iterations + i;")
        for j in range(amount):
            lines.append(f"        vec4 w{j} = probe.data[(chase + {j}u) & 255u];")
            lines.append(f"        chase = floatBitsToUint(w{j}.x);")
        lines.append("        sum += vec2(uintBitsToFloat(chase));")
    if mode == "registers":
        for j in range(amount):
            lines.append(f"        r{j} = (r{j} << 5u) ^ (r{j} >> 2u) ^ (gid + {j + 1}u);")
    if mode == "register_ilp":
        # Exactly ILP_UPDATES updates per pass: full rounds over every register, then the
        # remainder on the first registers (none when amount divides ILP_UPDATES, which keeps
        # the original ladder's sources byte-identical).
        rounds, extra = divmod(ILP_UPDATES, amount)
        for k in range(rounds + (1 if extra else 0)):
            for j in range(amount if k < rounds else extra):
                lines.append(f"        r{j} = (r{j} << 5u) ^ (r{j} >> 2u) ^ (gid + {k * amount + j + 1}u);")
    lines.extend(["        sum += input_value.zw;" for _ in range(8)])
    if mode == "load_wait_spacing":
        lines.append("        sum += delayed.xy;")
    lines.append("        i += 8u;\n    } while (i < pc.iterations);" if rotated else "    }")
    if mode == "load_wait_spacing":
        lines.append("    sum += vec2(uintBitsToFloat(opaque * gap_state));")
    if mode in ("registers", "register_ilp"):
        lines.append("    uint checksum = 0u;")
        for j in range(amount):
            lines.append(f"    checksum ^= r{j};")
        lines.append("    sum += vec2(uintBitsToFloat(opaque * checksum));")
    lines.extend(["    dst.data[gid] = vec4(sum, input_value.zw);", "}"])
    return "\n".join(lines) + "\n"


def generate(spec_path: Path, out_dir: Path) -> dict:
    spec_bytes = spec_path.read_bytes()
    spec = json.loads(spec_bytes)
    if spec.get("schema_version") != 1 or spec.get("kind") != "descriptive_pattern_spec":
        raise PatternGenerationError("unsupported pattern spec")
    if set(spec["titles"]) != {"eldenring", "sottr", "cyberpunk2077"}:
        raise PatternGenerationError("the three named titles must be present")
    cases = {}
    variants = [("baseline", 0, None, None)]
    for game, title in sorted(spec["titles"].items()):
        for stage in STAGES:
            targets = _target(title, stage)
            for mode, amount in targets.items():
                variants.append((mode, amount, game, stage))
                if mode in ROTATED:
                    variants.append((f"{mode}_rotated", amount, game, stage))
    # The census medians are targets, but a compiler may round different source
    # budgets to the same allocation. A fixed ladder exposes that collapse and
    # any first spill/occupancy threshold without a title-specific inference.
    variants.extend(("registers", amount, "ladder", None)
                    for amount in (16, 32, 48, 72, 96, 128, 160))
    variants.extend(("register_ilp", amount, "ilp", None) for amount in ILP_LADDER + ILP_BRACKET)
    rendered = [(mode, amount, game, stage, render(mode, amount))
                for mode, amount, game, stage in variants]
    out_dir.mkdir(parents=True, exist_ok=False)
    for mode, amount, game, stage, content in rendered:
        name = ("baseline" if mode == "baseline" else
                f"register_ladder_{amount}" if game == "ladder" else
                f"register_ilp_{amount}" if game == "ilp" else f"{game}_{stage}_{mode}")
        source = out_dir / f"{name}.comp"
        source.write_text(content, encoding="utf-8")
        cases[name] = {"source": source.name,
                       "sha256": hashlib.sha256(content.encode()).hexdigest(),
                       "mode": mode, "amount": amount, "game": game, "stage": stage,
                       "min_signature": {"metric": {
                           "scalar": "smem_loads", "load_wait_spacing": "vmem_loads",
                           "registers": "vgprs", "register_ilp": "vgprs", "wait_chain": "waitcnt",
                           "baseline": "valu_add"}[mode.removesuffix("_rotated")],
                           "minimum": amount if mode in ("registers", "register_ilp") else 1}}
    manifest = {"schema_version": 1, "spec_path": str(spec_path.resolve()),
                "spec_sha256": hashlib.sha256(spec_bytes).hexdigest(),
                "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "iteration_multiple": 8, "probe_bytes": 4096,
                "exact_oracle": "two positive integer FP32 additions per iteration; probe is +0.0; opaque=iterations>>31=0",
                "qualification": "design targets only; final ISA code digest, wave and min_signature required before timing",
                "cases": cases}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                          encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    result = generate(args.spec, args.out_dir)
    print(f"generated {len(result['cases'])} shaders at {args.out_dir}")


if __name__ == "__main__":
    main()
