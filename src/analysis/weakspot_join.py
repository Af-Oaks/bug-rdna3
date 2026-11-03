"""Which replayed pipelines carry the Track A weak spots, weighted by recorded commands.

Added 2026-10-27 to prepare the Track A / Track B join (docs/plans/REPLAY_MICROBENCH_GOAL.md).
Each replay directory (`<session>/captures/replay/<label>/`) holds RGP captures and the
`pipelines.csv` written by `analysis.replay_inventory`. The RGP code objects are disassembled
with llvm-objdump and every hardware stage is tagged with the static signature of each weak spot
measured in Track A:

- `loop_pointer_loads`: `s_load*` (descriptor/pointer, not `s_buffer_load` data) inside a loop
  body, i.e. between a backward branch's target and the branch (A3, pattern_attack);
- `top_tested_loops`: back edges whose loop test sits in its own block, entered by a forward
  `s_branch` from before the loop (A3, a3-descriptor-r2: the rotated form is 4-6% faster);
- `depctr_va_vcc` / `depctr_va_sdst` / `depctr_sa_sdst` / `depctr_va_vdst`: `s_waitcnt_depctr`
  waits decoded by field (GFX11: va_vdst 15:12, va_sdst 11:9, va_vcc bit 1, sa_sdst bit 0).
  In wave64, va_vcc is the lane-mask rewrite wait MB-023 timed;
- `at_allocation_step`: VGPRs allocated exactly at the budget of their wave count below the
  16-wave cap, where MB-021 found ACO's register squeeze. A candidate flag only: whether the
  demand was squeezed is not visible after allocation (MB-021's 120-VGPR case was not).

Weights are recorded commands (draws + dispatches over the recording), never time. The join is by
(pipeline_hash, entry_point), read from the code objects and from `pipelines.csv`.
"""

from __future__ import annotations

import csv
import math
import re
import tempfile
from pathlib import Path

from analysis import rgp
from core import provenance
from core.errors import TccError

_FILE = re.compile(r"^(.*):\s+file format elf64-amdgpu$")
_SYMBOL = re.compile(r"^([0-9a-f]+) <(.+)>:$")
_INSTR = re.compile(r"^\s+([a-z_][a-z0-9_]*)\s*([^/]*?)\s*//\s*([0-9A-Fa-f]+):[^<]*(?:<(\S+)\+0x([0-9a-f]+)>)?")
FEATURES = ("loop_pointer_loads", "top_tested_loops", "backward_branches", "depctr_va_vcc", "depctr_va_sdst",
            "depctr_sa_sdst", "depctr_va_vdst")


class WeakspotJoinError(TccError):
    pass


def depctr_fields(imm: int) -> dict[str, bool]:
    return {"depctr_va_vdst": (imm >> 12) & 0xF == 0, "depctr_va_sdst": (imm >> 9) & 0x7 == 0,
            "depctr_va_vcc": (imm >> 1) & 1 == 0, "depctr_sa_sdst": imm & 1 == 0}


def features_at(lines: list[str], base: int) -> dict[str, int]:
    """Weak-spot signatures of one entry symbol. Addresses are absolute; branch targets are printed
    as `<symbol+0xoffset>`, relative to the symbol's `base` address."""
    instrs = []
    for line in lines:
        if not (m := _INSTR.match(line)):
            continue
        target = base + int(m.group(5), 16) if m.group(4) is not None else None
        instrs.append((int(m.group(3), 16), m.group(1), m.group(2), target))
    out = dict.fromkeys(FEATURES, 0)
    branches = [(a, mn, t) for a, mn, _, t in instrs
                if t is not None and (mn == "s_branch" or mn.startswith("s_cbranch"))]
    loops = [(t, a) for a, _, t in branches if t <= a]
    out["backward_branches"] = len(loops)
    forward_jumps = [(a, t) for a, mn, t in branches if mn == "s_branch" and t > a]
    out["top_tested_loops"] = sum(any(j < start < t <= end for j, t in forward_jumps) for start, end in loops)
    for a, mn, ops, _ in instrs:
        if mn.startswith("s_load") and any(start <= a <= end for start, end in loops):
            out["loop_pointer_loads"] += 1
        if mn == "s_waitcnt_depctr":
            try:
                imm = int(ops.split()[0], 0)
            except (ValueError, IndexError):
                continue
            for k, hit in depctr_fields(imm).items():
                out[k] += hit
    return out


def symbol_features(disassembly: str) -> dict[str, dict[str, int]]:
    """Per entry symbol of one code object's llvm-objdump output."""
    blocks: dict[str, tuple[int, list[str]]] = {}
    current = None
    for line in disassembly.splitlines():
        if m := _SYMBOL.match(line):
            current = m.group(2)
            blocks[current] = (int(m.group(1), 16), [])
        elif current is not None:
            blocks[current][1].append(line)
    return {name: features_at(lines, base) for name, (base, lines) in blocks.items()}


def at_allocation_step(vgprs: int | None, wave: int | None) -> bool | None:
    """VGPRs equal to the full budget of their wave count, below the 16-wave cap (METRICS
    granules: 24 of 1536 for wave32, 12 of 768 for wave64)."""
    if not vgprs or wave not in (32, 64):
        return None
    g, physical = (24, 1536) if wave == 32 else (12, 768)
    allocated = g * math.ceil(vgprs / g)
    waves = min(16, physical // allocated)
    if waves >= 16:
        return False
    return allocated == g * (physical // (waves * g))


def replay_features(session, replay_dir: Path, mcpu: str = "gfx1101",
                    batch: int = 400) -> dict[tuple[str, str], dict[str, int]]:
    """(pipeline_hash, entry_point) -> features, over every distinct code object in the replay.
    llvm-objdump runs through provenance.stream_recorded, as in rgp.instruction_counts."""
    exe = rgp.objdump_tool(session)["path"]
    elfs: dict[str, bytes] = {}
    for path in sorted(Path(replay_dir).glob("*.rgp")):
        for elf in rgp.read(path)["code_objects"]:
            h = rgp.parse_elf(elf)["metadata"]["amdpal.pipelines"][0].get(".internal_pipeline_hash", [0, 0])
            elfs.setdefault(f"{h[0]:016x}", elf)
    hashes = list(elfs)
    out = {}
    with tempfile.TemporaryDirectory(prefix="weakspot-") as tmp:
        for start in range(0, len(hashes), batch):
            paths = []
            for h in hashes[start:start + batch]:
                p = Path(tmp) / f"{h}.elf"
                p.write_bytes(elfs[h])
                paths.append(str(p))
            current, text = None, {}
            with provenance.stream_recorded(session, f"weakspot_objdump_{Path(replay_dir).name}_{start}",
                                            [exe, "-d", f"--mcpu={mcpu}", "--no-show-raw-insn", *paths]) as lines:
                for line in lines:
                    if m := _FILE.match(line.rstrip("\n")):
                        current = Path(m.group(1)).stem
                        text[current] = []
                    elif current is not None:
                        text[current].append(line.rstrip("\n"))
            for h, lines_of in text.items():
                for symbol, feats in symbol_features("\n".join(lines_of)).items():
                    out[(h, symbol)] = feats
            for p in paths:
                Path(p).unlink()
    return out


def join(session, replay_dir: Path) -> list[dict]:
    """`pipelines.csv` rows of one replay, each with its weak-spot features and command weight."""
    replay_dir = Path(replay_dir)
    table = replay_dir / "pipelines.csv"
    if not table.is_file():
        raise WeakspotJoinError(f"{table} missing; run `tcc capture inventory` first")
    feats = replay_features(session, replay_dir)
    rows = []
    with table.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["pipeline_hash"], r["entry_point"])
            vg = int(r["vgpr_count"]) if r.get("vgpr_count") else None
            wave = int(r["wave_size"]) if r.get("wave_size") else None
            weight = int(r.get("draws_all_frames") or 0) + int(r.get("dispatches_all_frames") or 0)
            rows.append({"pipeline_hash": r["pipeline_hash"], "entry_point": r["entry_point"],
                         "hw_stage": r["hw_stage"], "kind": r["kind"], "wave_size": wave, "vgpr_count": vg,
                         "commands": weight, "disassembled": key in feats,
                         "at_allocation_step": at_allocation_step(vg, wave),
                         **feats.get(key, dict.fromkeys(FEATURES))})
    return rows


def summarize(rows: list[dict]) -> dict:
    """Share of stages and of recorded commands carrying each signature (disassembled rows only)."""
    seen = [r for r in rows if r["disassembled"]]
    total = sum(r["commands"] for r in seen) or 1
    out = {"stages": len(rows), "disassembled": len(seen), "commands": total}
    for k in (*FEATURES, "at_allocation_step"):
        hit = [r for r in seen if r[k]]
        out[k] = {"stages": len(hit), "command_share": sum(r["commands"] for r in hit) / total}
    out["wave64_va_vcc"] = {"stages": sum(1 for r in seen if r["wave_size"] == 64 and r["depctr_va_vcc"]),
                            "command_share": sum(r["commands"] for r in seen
                                                 if r["wave_size"] == 64 and r["depctr_va_vcc"]) / total}
    return out
