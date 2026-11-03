"""Prove that patch 0006's D24 -> D32 remap does not change generated code.

The remap is legitimate only if a pipeline replayed through it compiles to the
same code as the pipeline the game creates with the D32 format on this GPU. A
corpus that holds both variants of the same create-info provides the test:
pairs whose JSON is identical except the depth/stencil format ("twins").

`check()` extracts the twin pairs with `fozgraph.subset`, replays them with the
installed `fossilize-replay-tcc` twice -- remap off (the D24 members must be
rejected, as before) and remap on -- and compares every statistic of each D24
member with its twin. It also needs the remap-off output to contain only the twins:
a binary that silently remapped without the variable would fail it. The record
names the binary hash it was run against, so a rebuilt replayer needs a new check.
First run, 2026-10-08, cs2: 78/78 pairs identical on 27 statistics and the
executable hash.
"""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from core import config, paths, util
from core.errors import TccError
from shader_extractor import foz as foz_mod
from shader_extractor import fozgraph

#: Columns that legitimately differ between twins: identity, timing, input path.
_IGNORED = {"Database", "Pipeline hash", "Driver pipeline hash", "PSO wall duration (ns)",
            "PSO duration (ns)", "Stage duration (ns)"}
_TWIN = {125: 126, 129: 130}
_RENDERING = 1000044002
_LIBRARY_INFO = 1000290000


class RemapCheckError(TccError):
    """No twins to test, or a replay that produced nothing."""


def _canonical(info: dict, sub: dict[int, int]) -> str:
    out = json.loads(json.dumps(info))
    for ext in out.get("pNext", []):
        if ext.get("sType") == _RENDERING:
            for key in ("depthAttachmentFormat", "stencilAttachmentFormat"):
                ext[key] = sub.get(ext.get(key), ext.get(key))
    return json.dumps(out, sort_keys=True)


def twin_pairs(foz_path: Path) -> list[tuple[str, str]]:
    """(D24 pipeline, D32 twin) pairs among shader-bearing, non-linked pipelines.

    Linked pipelines are left out: their format lives in a library part, and a
    twin there needs a matching library set, which is a weaker test.
    """
    d24: dict[str, str] = {}
    others: dict[str, str] = {}
    for _tag, key, _has, doc in fozgraph.iter_entries(foz_path, {6}):
        if not doc:
            continue
        info = next(iter(doc["graphicsPipelines"].values()))
        if not info.get("stages") or any(e.get("sType") == _LIBRARY_INFO
                                         for e in info.get("pNext", [])):
            continue
        formats = {e.get(k) for e in info.get("pNext", []) if e.get("sType") == _RENDERING
                   for k in ("depthAttachmentFormat", "stencilAttachmentFormat")}
        if formats & _TWIN.keys():
            d24[key] = _canonical(info, _TWIN)
        else:
            others.setdefault(_canonical(info, {}), key)
    return sorted((k, others[v]) for k, v in d24.items() if v in others)


def _replay(db: Path, out_csv: Path, env: dict[str, str], remap: bool) -> pd.DataFrame:
    run_env = {**env, foz_mod.REMAP_D24_ENV: "1" if remap else "0"}
    foz_mod.run_tool(foz_mod.REPLAY_TOOL, [str(db), "--num-threads", "2",
                                           "--enable-pipeline-stats", str(out_csv)],
                     env=run_env, timeout=3600)
    if not out_csv.is_file():
        raise RemapCheckError(f"replay wrote no statistics to {out_csv}")
    df = pd.read_csv(out_csv, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    df["Pipeline hash"] = foz_mod.normalize_hash_series(df["Pipeline hash"])
    return df


def compare(pairs: list[tuple[str, str]], off: pd.DataFrame, on: pd.DataFrame) -> dict:
    """The verdict from the two replays; pure, so it is tested without a GPU."""
    cols = [c for c in on.columns if c not in _IGNORED]
    groups = {h: sorted(map(tuple, g[cols].values.tolist()))
              for h, g in on.groupby("Pipeline hash")}
    identical = [a for a, b in pairs if groups.get(a) and groups.get(a) == groups.get(b)]
    d24 = {a for a, _ in pairs}
    off_d24 = sorted(d24 & set(off["Pipeline hash"]))
    return {
        "pairs": len(pairs),
        "identical": len(identical),
        "different": sorted(a for a, _ in pairs if a not in set(identical)),
        "compared_columns": cols,
        "remap_off_d24_rows": off_d24,           # must be empty: rejected without the remap
        "passed": bool(pairs) and len(identical) == len(pairs) and not off_d24,
    }


def check(game: str, corpus_foz: Path, max_pairs: int = 200,
          out_dir: Path | None = None) -> dict:
    """Run the twin test on one corpus with the installed replayer; write the record."""
    pairs = twin_pairs(corpus_foz)[:max_pairs]
    if not pairs:
        raise RemapCheckError(f"{game}: no D24/D32 twin pairs to test")
    identity = foz_mod.replayer_identity()
    cfg = config.load_tcc_config()
    with tempfile.TemporaryDirectory(prefix="remap-check-") as tmp:
        tmp_dir = Path(tmp)
        env = config.profile_env(config.load_profile_config("stock"), tmp_dir,
                                 force_nocache=True, cfg=cfg)
        db = tmp_dir / "twins.foz"
        fozgraph.subset(corpus_foz, db, {h for pair in pairs for h in pair})
        verdict = compare(pairs, _replay(db, tmp_dir / "off.csv", env, remap=False),
                          _replay(db, tmp_dir / "on.csv", env, remap=True))
    record = {"game": game, "corpus": str(corpus_foz),
              "checked_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
              "replayer_sha256": identity["sha256"],
              "patches": sorted(identity.get("build", {}).get("patches", {})), **verdict}
    out_dir = out_dir or paths.data_dir() / "verification"
    util.ensure_dir(out_dir)
    util.write_json(out_dir / f"d24-remap.{game}.{identity['sha256'][:12]}.json", record)
    return record
