"""Per-shader structure of RDNA3 final ISA: control flow, waits, latency hiding.

Added 2026-10-10 for the uplift dissection (docs/findings/uplift-dissection/
LEDGER.md): beyond *which* instructions a title's shaders contain
(`analysis.isa_mix`), how the code is *organized* -- basic blocks, loops,
divergence handling, how memory latency is waited for and hidden, the dependency
hints ACO inserted, and how much scalar/vector traffic it carries.

Input is a `RADV_DEBUG=asm` dump (one replay thread), where each shader is a
stage name line, `disasm:`, then `BBn:` labels and tab-indented instructions
until a blank line. Every feature is a static count over the emitted program,
never an execution frequency: a loop body counts once, a skipped branch counts.
"""

from __future__ import annotations

import re
import shutil
from collections import Counter
from pathlib import Path

import pandas as pd

from analysis import isa_mix
from core.errors import TccError
from shader_extractor import foz as foz_mod

_LABEL = re.compile(r"^(BB\d+):\s*$")
_MNEMONIC = re.compile(r"^\s+([a-z][a-z0-9_]*)\s*(.*)$")
_TARGET = re.compile(r"\b(BB\d+)\b")
_DELAY_FIELD = re.compile(r"(VALU_DEP_\d|TRANS32_DEP_\d|SALU_CYCLE_\d)")
_VMEM = re.compile(r"^(image_|buffer_load|buffer_atomic|global_load|global_atomic|flat_load|scratch_load|tbuffer_load)")
_VMEM_STORE = re.compile(r"^(buffer_store|global_store|flat_store|scratch_store|tbuffer_store|image_store)")
_EXEC_WRITE = re.compile(r"^s_\w+\s+exec\b|^s_\w*saveexec")
_REPEATED = re.compile(r"^\(then repeated (\d+) times\)$")


class IsaStructureError(TccError):
    """A retained ISA listing cannot be counted reliably."""


def expand_repetitions(body: list[str]) -> list[str]:
    """Expand RADV repeat markers before counting instructions and distances."""
    result: list[str] = []
    previous: str | None = None
    for line in body:
        stripped = line.strip()
        if stripped.startswith("(then repeated"):
            match = _REPEATED.fullmatch(stripped)
            if not match or previous is None or int(match.group(1)) > 4096:
                raise IsaStructureError("invalid repeated-instruction marker")
            result.extend([previous] * int(match.group(1)))
            continue
        previous = line if _MNEMONIC.match(line.split(";")[0].rstrip()) else None
        result.append(line)
    return result

#: Every count feature, present (0) in every row so tables of different titles share columns.
COUNTS = ("branches", "cond_branches", "execz_branches", "backward_branches", "exec_writes", "waitcnt",
          "wait_vmcnt", "wait_lgkmcnt", "wait_expcnt", "wait_vmcnt0", "delay_alu", "delay_valu", "delay_trans32",
          "delay_salu", "delay_combined", "clauses", "nops", "vmem_loads", "image_sample", "vmem_stores",
          "smem_loads", "interp", "sv_lane_moves", "dpp", "vopd", "exports", "loop_pointer_loads")


def split_shaders(text: str) -> list[tuple[str, list[str]]]:
    """(stage line, body lines) per shader of a single-threaded asm dump."""
    shaders, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        if lines[i].strip() != "disasm:":
            i += 1
            continue
        stage = lines[i - 1].strip() if i else "unknown"
        body = []
        i += 1
        while i < len(lines) and lines[i].strip():
            body.append(lines[i])
            i += 1
        shaders.append((stage, body))
    return shaders


def features(body: list[str]) -> dict:
    """Structure features of one shader body (labels and instruction lines)."""
    f: Counter = Counter()
    classes: Counter = Counter()
    block_index: dict[str, int] = {}
    blocks = 0
    pending_vmem: list[int] = []        # positions of VMEM loads not yet covered by a vmcnt wait
    distances: list[int] = []
    pos = 0
    instrs: list[tuple[int, str, str]] = []
    for line in expand_repetitions(body):
        code = line.split(";")[0].rstrip()
        lab = _LABEL.match(code)
        if lab:
            block_index[lab.group(1)] = blocks
            blocks += 1
            continue
        m = _MNEMONIC.match(code)
        if not m:
            continue
        instrs.append((blocks - 1, m.group(1), m.group(2)))
    for block, mn, ops in instrs:
        pos += 1
        cls = isa_mix.classify(mn)
        if cls:
            classes[cls] += 1
        if mn.startswith("s_cbranch") or mn == "s_branch":
            f["branches"] += 1
            f["cond_branches"] += mn.startswith("s_cbranch")
            f["execz_branches"] += mn in ("s_cbranch_execz", "s_cbranch_execnz")
            t = _TARGET.search(ops)
            if t and t.group(1) in block_index and block_index[t.group(1)] <= block:
                f["backward_branches"] += 1
        if _EXEC_WRITE.match(f"{mn} {ops}"):
            f["exec_writes"] += 1
        if mn == "s_waitcnt":
            f["waitcnt"] += 1
            for counter in ("vmcnt", "lgkmcnt", "expcnt"):
                if counter in ops:
                    f[f"wait_{counter}"] += 1
            if "vmcnt(0)" in ops:
                f["wait_vmcnt0"] += 1
            if "vmcnt" in ops and pending_vmem:
                distances += [pos - p for p in pending_vmem]
                pending_vmem.clear()
        elif mn.startswith("s_waitcnt"):          # s_waitcnt_vscnt / _vmcnt / _lgkmcnt / _expcnt forms
            f["waitcnt"] += 1
        if mn == "s_delay_alu":
            f["delay_alu"] += 1
            for d in _DELAY_FIELD.findall(ops):
                f["delay_" + d.split("_")[0].lower()] += 1
            if "instskip" in ops:
                f["delay_combined"] += 1
        if mn == "s_clause":
            f["clauses"] += 1
        if mn == "s_nop":
            f["nops"] += 1
        if _VMEM.match(mn):
            f["vmem_loads"] += 1
            f["image_sample"] += mn.startswith("image_sample") or mn.startswith("image_gather")
            pending_vmem.append(pos)
        if _VMEM_STORE.match(mn):
            f["vmem_stores"] += 1
        if mn.startswith(("s_load", "s_buffer_load")):
            f["smem_loads"] += 1
        if mn.startswith(("lds_param_load", "v_interp")):
            f["interp"] += 1
        if mn.startswith(("v_readfirstlane", "v_readlane", "v_writelane")):
            f["sv_lane_moves"] += 1
        if mn.endswith(("_dpp", "_dpp8", "_dpp16")) or "row_" in ops or "quad_perm" in ops:
            f["dpp"] += 1
        if mn.startswith("v_dual_"):
            f["vopd"] += 1
        if mn in ("exp", "export") or mn.startswith("exp "):
            f["exports"] += 1
    # s_load* (pointer/descriptor loads, not s_buffer_load data) in a block between a backward
    # branch's target and the branch (2026-10-26, Track A3): nir_opt_licm never hoists from the
    # body of a top-tested loop, so invariant descriptor loads there run on every pass.
    spans = [(block_index[t.group(1)], block) for block, mn, ops in instrs
             if (mn.startswith("s_cbranch") or mn == "s_branch") and (t := _TARGET.search(ops))
             and t.group(1) in block_index and block_index[t.group(1)] <= block]
    f["loop_pointer_loads"] = sum(mn.startswith("s_load") and any(a <= block <= b for a, b in spans)
                                  for block, mn, _ in instrs)
    n = len(instrs)
    out = {"instructions": n, "blocks": max(blocks, 1)}
    out.update({k: int(f[k]) for k in COUNTS})
    out.update({f"cls_{name}": int(classes[name]) for name, _ in isa_mix.CLASSES})
    out["has_loop"] = int(f["backward_branches"] > 0)
    out["load_use_distance_mean"] = (sum(distances) / len(distances)) if distances else float("nan")
    out["instr_per_block"] = n / max(blocks, 1)
    return out


def shader_table(text: str, game: str) -> pd.DataFrame:
    """One row per shader of an asm dump: game, stage, structure features."""
    rows = [{"game": game, "stage": isa_mix._stage_key(stage), "stage_raw": stage, **features(body)}
            for stage, body in split_shaders(text)]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def per100(df: pd.DataFrame) -> pd.DataFrame:
    """Add per-100-instruction densities of every count column (ratios of the shader's own counts)."""
    counts = [c for c in df.columns if c not in ("game", "stage", "stage_raw", "instructions", "blocks",
                                                 "has_loop", "load_use_distance_mean", "instr_per_block")]
    out = df.copy()
    out[counts] = out[counts].fillna(0)
    for c in counts:
        out[f"{c}_p100"] = 100 * out[c] / out["instructions"].where(out["instructions"] > 0)
    return out


def sample_structure(game: str, tidy_csv: Path, corpus: Path, work_dir: Path, env: dict[str, str],
                     n: int = 150, seed: int = 0) -> pd.DataFrame:
    """Structure table of a seeded sample of a title's distinct pipelines.

    Same sampling and replay as `isa_mix.sample_title` (hash-only whitelist, one
    replay thread, `RADV_DEBUG=asm,nocache`); the dump is deleted once parsed.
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
        return per100(shader_table(proc.stderr, game))
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
