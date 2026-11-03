"""Instruction-class mix from RDNA3 disassembly, finer than RADV's counters.

RADV's statistics count VALU, SALU, VMEM and SMEM instructions. That cannot tell
apart the work RDNA3 accelerated (32-bit float VALU, dual-issued for wave64 or
paired as VOPD in wave32) from VALU work it did not (integer and bitwise ops,
transcendentals on their own unit, conversions, moves). This module classifies
every instruction of a sample of disassembled executables (`fossilize-disasm
--target isa`, one invocation per title) into those classes.

The sample is static code. Class shares describe what the compiler emitted for
the sampled executables, never their execution frequency or cost.
"""

from __future__ import annotations

import re
import shutil
from collections import Counter
from pathlib import Path

import pandas as pd

from analysis import isa as isa_mod
from shader_extractor import foz as foz_mod

#: Ordered: the first matching pattern names the class. VALU subclasses come
#: before the generic `valu_other`.
CLASSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("vopd",          re.compile(r"^v_dual_")),
    ("wait",          re.compile(r"^s_(wait|delay_alu|nop)")),
    ("branch",        re.compile(r"^s_(branch|cbranch|setpc|swappc|call|endpgm)")),
    ("export",        re.compile(r"^(exp\b|export|s_sendmsg)")),
    ("image",         re.compile(r"^image_")),
    ("buffer_global", re.compile(r"^(buffer_|global_|tbuffer_|flat_|scratch_)")),
    ("smem",          re.compile(r"^s_(load|store|buffer_load|buffer_store)")),
    ("lds",           re.compile(r"^ds_")),
    ("valu_dot_wmma", re.compile(r"^v_(dot|wmma|swmmac)")),
    ("valu_trans",    re.compile(r"^v_(exp|log|rcp|rsq|sqrt|sin|cos)_")),
    ("valu_cvt",      re.compile(r"^v_cvt_")),
    ("valu_cmp",      re.compile(r"^v_cmpx?_")),
    ("valu_move",     re.compile(r"^v_(mov|cndmask|readlane|readfirstlane|writelane|permlane|swap)")),
    ("valu_packed16", re.compile(r"^v_pk_|^v_\w+_f16\b|_f16_|^v_\w+_bf16")),
    ("valu_f32",      re.compile(r"^v_\w*(_f32|_legacy)\b")),
    ("valu_int",      re.compile(r"^v_\w*(_[iu](8|16|24|32|64)|_b(16|32|64)|lshl|lshr|ashr|bfe|bfi|and|or|xor|not|bcnt|ffbh|ffbl|alignbit|alignbyte|lerp|sad|msad|perm|mbcnt)")),
    ("valu_other",    re.compile(r"^v_")),
    ("salu",          re.compile(r"^s_")),
)

_MNEMONIC = re.compile(r"^\s*([a-z][a-z0-9_]*)")


#: Encoding suffixes (VOP1/2 `_e32`, VOP3 `_e64`, DPP/SDWA variants) name how an
#: operation is encoded, not what it computes; they are stripped before matching.
_ENCODING = re.compile(r"_(e32|e64|dpp8|dpp16|dpp|sdwa)$")


def classify(mnemonic: str) -> str | None:
    mnemonic = _ENCODING.sub("", mnemonic)
    for name, pattern in CLASSES:
        if pattern.match(mnemonic):
            return name
    return None


def class_counts(text: str) -> Counter[str]:
    """Class counts of one disassembly (the final ISA section only)."""
    counts: Counter[str] = Counter()
    for line in isa_mod.final_assembly(text).splitlines():
        line = line.split(";")[0]
        m = _MNEMONIC.match(line)
        if not m or line.lstrip().startswith("Representation"):
            continue
        cls = classify(m.group(1))
        if cls:
            counts[cls] += 1
    return counts


def parse_asm_dump(text: str) -> list[tuple[str, Counter[str]]]:
    """Split a `RADV_DEBUG=asm` dump into (stage, class counts), one per shader.

    RADV prints the stage name ("Pixel Shader", "Vertex Shader as ESGS", ...) on
    the line before `disasm:`, then one tab-indented instruction per line until
    a blank line. The dump must come from a single replay thread: concurrent
    shaders would interleave their lines.
    """
    shaders: list[tuple[str, Counter[str]]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].strip() != "disasm:":
            i += 1
            continue
        stage = lines[i - 1].strip() if i else "unknown"
        counts: Counter[str] = Counter()
        i += 1
        while i < len(lines) and lines[i].strip():
            line = lines[i]
            if line.startswith(("\t", " ")):
                m = _MNEMONIC.match(line.split(";")[0])
                cls = classify(m.group(1)) if m else None
                if cls:
                    counts[cls] += 1
            i += 1
        if counts:
            shaders.append((stage, counts))
    return shaders


def _stage_key(stage: str) -> str:
    s = stage.lower()
    for key in ("pixel", "fragment", "vertex", "compute", "geometry", "mesh", "task", "tess"):
        if key in s:
            return {"pixel": "fragment"}.get(key, key)
    return "other"


def class_mix(shaders: list[tuple[str, Counter[str]]], game: str) -> pd.DataFrame:
    """Per-stage and overall class shares of parsed shaders."""
    if not shaders:
        return pd.DataFrame()
    df = pd.DataFrame([{"stage": _stage_key(st), **c} for st, c in shaders]).fillna(0)
    names = [c for c, _ in CLASSES if c in df.columns]
    out = []
    for scope, part in [("all", df), *df.groupby("stage")]:
        totals = part[names].sum()
        share = (totals / totals.sum()).to_dict()
        out.append({"game": game, "scope": scope, "shaders": len(part),
                    "instructions": int(totals.sum()), **{f"{k}_share": v for k, v in share.items()}})
    return pd.DataFrame(out)


def sample_title(game: str, tidy_csv: Path, corpus: Path, work_dir: Path, env: dict[str, str],
                 n: int = 150, seed: int = 0) -> pd.DataFrame:
    """Classify the final ISA of a seeded sample of a title's distinct pipelines.

    The sample (one row per pipeline hash of the census tidy table) is replayed by
    the patched replayer through a hash-only whitelist with `RADV_DEBUG=asm`, on
    one thread so shader dumps do not interleave. Upstream `fossilize-disasm`
    segfaults on some titles (cyberpunk2077, 2026-10-10) and writes nothing until
    the end, so it is not used. The dump is deleted once parsed.
    """
    from shader_extractor import fozgraph

    df = pd.read_csv(tidy_csv, usecols=["pipeline_hash"], dtype=str).drop_duplicates("pipeline_hash")
    picked = {foz_mod.normalize_hash(h) for h in df.sample(n=min(n, len(df)), random_state=seed)["pipeline_hash"]}
    out_dir = Path(work_dir) / game
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    try:
        whitelist = out_dir / "sample.whitelist.foz"
        fozgraph.write_whitelist(corpus, whitelist, picked)
        dump_env = {**env, "RADV_DEBUG": ",".join(filter(None, [env.get("RADV_DEBUG", ""), "asm", "nocache"]))}
        proc = foz_mod.run_tool(foz_mod.REPLAY_TOOL, [
            "--num-threads", "1", "--on-disk-replay-whitelist", str(whitelist),
            "--on-disk-replay-whitelist-mask", "pipeline", str(corpus)], env=dump_env, timeout=3600)
        return class_mix(parse_asm_dump(proc.stderr), game)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
