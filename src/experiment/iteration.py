"""Iteration sets: the smallest part of each corpus that still yields every distinct executable.

The 2026-10-09 census compiled 10.68 M executables of which only 1.57 M were
distinct (85% repeats), for 81.9 CPU core-hours. A compiler-iteration batch does
not need the repeats: it needs every distinct (code, stage, wave size, statistics)
combination once, plus how often each occurs in the full corpus to weight it.

`build()` reads a finished census run's raw statistics per title, chooses a
greedy cover of pipelines whose executables reach every distinct signature (the
signature is every statistic column, not just RADV's code hash: an empty shader
shares its code hash between a fragment and a compute executable), and writes:

* `data/corpus/<slug>/iteration.whitelist.foz` -- hash-only whitelist of the cover
  plus every library/base parent it links (`fozgraph.write_whitelist`);
* `data/corpus/<slug>/iteration.json` -- source run, replayer, sizes, and the
  signature counts summary.

A replay with `--on-disk-replay-whitelist <it> --on-disk-replay-whitelist-mask
pipeline` then compiles only the cover from the full corpus. Proven on
slaythespire2: 543 of 2,814 pipelines reproduce all 644 distinct executables with
identical statistics.

The cover is defined under the census's compiler. Under another profile the same
inputs are compiled, so every input that mattered is present; two pipelines that
shared an executable under the baseline may diverge under a variant, and only one
of them is in the set. Iteration batches are for fast comparisons; a claim about
the full corpus is confirmed on a full run.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from core import util
from experiment import results
from shader_extractor import foz as foz_mod
from shader_extractor import fozgraph

#: Columns that identify a row or time it, never part of an executable's signature.
_NOT_SIGNATURE = {"Database", "Pipeline hash", "Driver pipeline hash", "PSO wall duration (ns)",
                  "PSO duration (ns)", "Stage duration (ns)"}

WHITELIST_NAME = "iteration.whitelist.foz"
MANIFEST_NAME = "iteration.json"


#: Default compile budget of an iteration batch, in core-seconds of census compile time:
#: 45 minutes at ~13 effective cores of the 15 allowed threads.
DEFAULT_BUDGET_CORE_S = 35_000


def cover(raw_csv: Path) -> tuple[list[str], dict, dict[str, float]]:
    """Greedy cover of a raw stats table: pipelines reaching every distinct signature.

    Also returns each chosen pipeline's census compile time (seconds), the cost
    the budget is spent in.
    """
    df = pd.read_csv(raw_csv, dtype=str, keep_default_na=False, skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    cost = (pd.to_numeric(df.drop_duplicates("Pipeline hash").set_index("Pipeline hash")
                          ["PSO duration (ns)"], errors="coerce").fillna(0) / 1e9)
    sig_cols = [c for c in df.columns if c not in _NOT_SIGNATURE]
    df["sig"] = pd.util.hash_pandas_object(df[sig_cols], index=False).to_numpy()
    groups = df.groupby("Pipeline hash", sort=False)["sig"].agg(list)
    order = groups.map(len).sort_values(ascending=False, kind="stable").index
    seen: set[int] = set()
    chosen: list[str] = []
    costs: dict[str, float] = {}
    for pipeline in order:
        sigs = groups[pipeline]
        if any(s not in seen for s in sigs):
            key = foz_mod.normalize_hash(pipeline)
            chosen.append(key)
            costs[key] = float(cost.get(pipeline, 0.0))
            seen.update(sigs)
    stats = {"pipelines": len(groups), "executables": len(df), "signatures": len(seen),
             "cover": len(chosen), "cover_core_s": round(sum(costs.values()))}
    return chosen, stats, costs


def water_fill(costs: dict[str, float], budget: float) -> float:
    """The per-title cap such that sum(min(cost, cap)) == budget (inf if all fit)."""
    if sum(costs.values()) <= budget:
        return float("inf")
    remaining, ordered = budget, sorted(costs.values())
    for i, c in enumerate(ordered):
        share = remaining / (len(ordered) - i)
        if c >= share:
            return share
        remaining -= c
    return float("inf")


def sample(chosen: list[str], costs: dict[str, float], cap: float) -> list[str]:
    """A deterministic, cost-capped sample of a cover, in pipeline-hash order.

    Fossilize hashes are uniformly distributed, so hash order is a reproducible
    random order: the same census and budget always give the same batch.
    """
    if sum(costs.values()) <= cap:
        return list(chosen)
    picked, spent = [], 0.0
    for key in sorted(chosen):
        if spent >= cap:
            break
        picked.append(key)
        spent += costs[key]
    return picked


def build(experiment_id: str, run_id: str, foz_for_game, games: list[str] | None = None,
          budget_core_s: float | None = DEFAULT_BUDGET_CORE_S) -> list[dict]:
    """Write iteration whitelists for the titles of a finished census run.

    With a budget, titles whose cover fits keep it whole and the rest are sampled
    down to a common cap (water-filling), so the batch's predicted compile time is
    at most `budget_core_s`. `None` keeps every title's full cover.
    """
    manifest = results.load_manifest(experiment_id, run_id)
    if not manifest.get("finished_at"):
        raise ValueError(f"{experiment_id}/{run_id} did not finish; build from a finished census")
    covers: dict[str, tuple[list[str], dict, dict[str, float]]] = {}
    for outcome in manifest.get("coverage", []):
        game = outcome["game"]
        if (games and game not in games) or outcome.get("status") != "ok":
            continue
        tidy = Path(outcome["stats_csv"])
        covers[game] = cover(tidy.with_name("_raw." + tidy.name.removeprefix("stats.")))
    cap = (water_fill({g: s["cover_core_s"] for g, (_c, s, _k) in covers.items()}, budget_core_s)
           if budget_core_s else float("inf"))
    out = []
    for game, (chosen, stats, costs) in covers.items():
        corpus = Path(foz_for_game(game))
        picked = sample(chosen, costs, cap)
        stats["sampled"] = len(picked)
        stats["sampled_core_s"] = round(sum(costs[k] for k in picked))
        stats["sample_fraction"] = round(len(picked) / max(len(chosen), 1), 4)
        stats["budget_core_s"] = budget_core_s
        stats["title_cap_core_s"] = None if cap == float("inf") else round(cap)
        whitelist = corpus.with_name(WHITELIST_NAME)
        stats["whitelisted"] = fozgraph.write_whitelist(corpus, whitelist, set(picked))
        record = {"game": game, "source": f"{experiment_id}/{run_id}",
                  "replayer_sha256": manifest.get("replayer", {}).get("sha256"),
                  "corpus_size": corpus.stat().st_size, "corpus_mtime_ns": corpus.stat().st_mtime_ns,
                  "built_at": datetime.now(UTC).replace(microsecond=0).isoformat(), **stats}
        util.write_json(corpus.with_name(MANIFEST_NAME), record)
        out.append(record)
    return out


def whitelisted_pipelines(whitelist: Path) -> set[str]:
    """Pipeline hashes listed in a hash-only whitelist."""
    return {key for tag, key, _has, _doc in fozgraph.iter_entries(whitelist, set())
            if tag in fozgraph.PIPELINE_TAGS}


def predicted_core_s(corpus: Path | None) -> float:
    """Predicted compile time of a title's iteration set; inf when it has none."""
    if corpus is None:
        return float("inf")
    man = Path(corpus).with_name(MANIFEST_NAME)
    if not man.is_file():
        return float("inf")
    record = json.loads(man.read_text())
    return float(record.get("sampled_core_s", record.get("cover_core_s", float("inf"))))


def whitelist_for(corpus: Path) -> Path | None:
    """The iteration whitelist of a corpus, if built for this exact corpus file."""
    corpus = Path(corpus)
    wl, man = corpus.with_name(WHITELIST_NAME), corpus.with_name(MANIFEST_NAME)
    if not (wl.is_file() and man.is_file()):
        return None
    record = json.loads(man.read_text())
    stat = corpus.stat()
    if record.get("corpus_size") != stat.st_size or record.get("corpus_mtime_ns") != stat.st_mtime_ns:
        return None          # the corpus was rebuilt: the cover no longer describes it
    return wl
