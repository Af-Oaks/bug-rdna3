"""Per-title instruction mix: what each game's compiled shaders are made of.

Added 2026-10-10 for the uplift dissection (docs/findings/uplift-dissection/):
which titles gained little from RDNA2 -> RDNA3 and what their code has in common.
RDNA3's headline change is doubled FP32 VALU issue (implicitly for wave64, via
VOPD pairs for wave32); it changed little for memory, scalar work, branches or
register capacity. So the questions about a title's code are:

* how much of it is vector ALU work at all (`valu_share`), versus memory
  (`vmem_share`, `smem_share`), scalar (`salu_share`), control (`branch_share`)
  and moves (`copy_share`);
* how often the compiler formed VOPD pairs (`vopd_share`, wave32 only);
* whether register pressure caps occupancy (`max_waves`, `occupancy_limited`,
  spills, scratch), which no ALU change can fix;
* ACO's own model of each executable (`latency_per_instr`, `inv_throughput_per_instr`).

Two weightings are reported. `prevalence` counts every executable the corpus
compiled, so a shader used by 1,000 pipelines counts 1,000 times; `distinct`
counts each distinct executable once (identical statistics collapse). Neither
is a frame-time weight: a static count says what was emitted, never what ran
or what it cost.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

#: Tidy columns the mix reads (the `extra` JSON is never parsed).
COLUMNS = ["pipeline_type", "pipeline_hash", "stage", "subgroup_size", "vgprs", "sgprs",
           "spilled_vgprs", "spilled_sgprs", "code_size", "lds", "scratch", "max_waves",
           "instructions", "copies", "branches", "latency", "inverse_throughput",
           "valu", "salu", "vmem", "smem", "vopd"]

#: Waves per SIMD below which an executable is called occupancy-limited (RDNA3
#: wave64 maximum is 16; under 8 the register file, not the ALU, sets the pace).
OCCUPANCY_LIMIT = 8


def load(tidy_csv: Path) -> pd.DataFrame:
    df = pd.read_csv(tidy_csv, usecols=lambda c: c in COLUMNS,
                     dtype={"pipeline_hash": str, "stage": str, "pipeline_type": str})
    num = [c for c in COLUMNS if c not in ("pipeline_type", "pipeline_hash", "stage")]
    df[num] = df[num].apply(pd.to_numeric, errors="coerce")
    return df[df["instructions"] > 0]


def _features(df: pd.DataFrame) -> dict:
    """Mix features of a set of executables (vectorised; ratios of sums)."""
    instr = float(df["instructions"].sum())
    if not len(df) or instr == 0:
        return {"executables": 0}
    s = {c: float(df[c].sum()) for c in ("valu", "salu", "vmem", "smem", "branches",
                                          "copies", "vopd", "latency", "inverse_throughput")}
    return {
        "executables": len(df),
        "wave64_share": float((df["subgroup_size"] == 64).mean()),
        "valu_share": s["valu"] / instr,
        "salu_share": s["salu"] / instr,
        "vmem_share": s["vmem"] / instr,
        "smem_share": s["smem"] / instr,
        "branch_share": s["branches"] / instr,
        "copy_share": s["copies"] / instr,
        "vopd_share": s["vopd"] / instr,
        "vopd_executables": float((df["vopd"] > 0).mean()),
        "vgprs_median": float(df["vgprs"].median()),
        "max_waves_median": float(df["max_waves"].median()),
        "occupancy_limited": float((df["max_waves"] < OCCUPANCY_LIMIT).mean()),
        "spill_executables": float(((df["spilled_vgprs"] > 0) | (df["spilled_sgprs"] > 0)).mean()),
        "scratch_executables": float((df["scratch"] > 0).mean()),
        "lds_executables": float((df["lds"] > 0).mean()),
        "code_size_median": float(df["code_size"].median()),
        "instructions_median": float(df["instructions"].median()),
        "latency_per_instr": s["latency"] / instr,
        "inv_throughput_per_instr": s["inverse_throughput"] / instr,
    }


def title_mix(tidy_csv: Path, game: str) -> pd.DataFrame:
    """Rows of (game, stage scope, weighting) -> features."""
    df = load(tidy_csv)
    stat_cols = [c for c in df.columns if c not in ("pipeline_hash",)]
    distinct = df.drop_duplicates(subset=stat_cols)
    rows = []
    for weighting, frame in (("prevalence", df), ("distinct", distinct)):
        scopes = [("all", frame)] + [(st, g) for st, g in frame.groupby("stage")
                                     if st in ("vertex", "fragment", "compute")]
        for scope, part in scopes:
            rows.append({"game": game, "scope": scope, "weighting": weighting, **_features(part)})
    return pd.DataFrame(rows)


def run_mix(manifest: dict) -> pd.DataFrame:
    """Mix table for every finished (title, control-arm) pair of a run manifest."""
    frames = []
    for outcome in manifest.get("coverage", []):
        if outcome.get("status") != "ok" or not outcome.get("stats_csv"):
            continue
        path = Path(outcome["stats_csv"])
        if path.is_file():
            frames.append(title_mix(path, outcome["game"]))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def contrast(mix: pd.DataFrame, low: list[str], high: list[str], scope: str = "all",
             weighting: str = "prevalence") -> pd.DataFrame:
    """Feature means of a low-uplift group against a high-uplift group, with the ratio."""
    m = mix[(mix["scope"] == scope) & (mix["weighting"] == weighting)].set_index("game")
    feats = [c for c in m.columns if c not in ("scope", "weighting", "executables")]
    lo, hi = m.loc[m.index.intersection(low), feats], m.loc[m.index.intersection(high), feats]
    out = pd.DataFrame({"low_mean": lo.mean(), "high_mean": hi.mean()})
    out["low_over_high"] = out["low_mean"] / out["high_mean"].replace(0, np.nan)
    return out


def wave32_effect(tidy_a: Path, tidy_b: Path, game: str) -> dict:
    """Paired stock (A) vs wave32 (B) effect for one title (experiment UD1).

    Executables are joined on (pipeline_hash, stage). Reports how many move from
    wave64 to wave32, how much VOPD pairing B exposes, and what B costs in
    registers, occupancy and ACO's modeled throughput.
    """
    key = ["pipeline_hash", "stage"]
    a = load(tidy_a).drop_duplicates(key)
    b = load(tidy_b).drop_duplicates(key)
    j = a.merge(b, on=key, suffixes=("_a", "_b"))
    if j.empty:
        return {"game": game, "joined": 0}
    moved = (j["subgroup_size_a"] == 64) & (j["subgroup_size_b"] == 32)
    instr_b = float(j["instructions_b"].sum())
    return {
        "game": game,
        "joined": len(j),
        "moved_64_to_32": float(moved.mean()),
        "vopd_per_100_instr_b": 100 * float(j["vopd_b"].sum()) / instr_b if instr_b else 0.0,
        "vopd_executables_b": float((j["vopd_b"] > 0).mean()),
        "valu_change": float(j["valu_b"].sum() / j["valu_a"].sum() - 1) if j["valu_a"].sum() else 0.0,
        "instructions_change": float(instr_b / j["instructions_a"].sum() - 1),
        "vgpr_delta_mean": float((j["vgprs_b"] - j["vgprs_a"]).mean()),
        "vgpr_up_executables": float((j["vgprs_b"] > j["vgprs_a"]).mean()),
        "max_waves_down_executables": float((j["max_waves_b"] < j["max_waves_a"]).mean()),
        "spill_new_executables": float(((j["spilled_vgprs_b"] > 0) & (j["spilled_vgprs_a"] == 0)).mean()),
        "inv_throughput_change": float(j["inverse_throughput_b"].sum() / j["inverse_throughput_a"].sum() - 1),
        "latency_change": float(j["latency_b"].sum() / j["latency_a"].sum() - 1),
    }
