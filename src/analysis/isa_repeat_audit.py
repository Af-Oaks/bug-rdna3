"""Recorded, bounded single-thread corpus replay for repeat-marker calibration."""

import re
from pathlib import Path

import pandas as pd

from analysis import isa_mix, isa_structure
from core import config, gpuclock, provenance, util
from core.errors import TccError
from core.session import Session
from shader_extractor import foz, fozgraph

MAX_LOG_BYTES = 128 * 1024 * 1024


class IsaRepeatAuditError(TccError):
    """The sample cannot support a repeat-aware comparison."""


def sample_hashes(stats: Path, n: int, seed: int) -> set[str]:
    if n < 1:
        raise IsaRepeatAuditError("sample size must be positive")
    rows = pd.read_csv(stats, usecols=["pipeline_hash"], dtype=str).drop_duplicates("pipeline_hash")
    hashes = [foz.normalize_hash(h) for h in rows.sample(n=min(n, len(rows)), random_state=seed)["pipeline_hash"]]
    if not hashes or any(not re.fullmatch(r"[0-9a-f]{16}", h) for h in hashes) or len(set(hashes)) != len(hashes):
        raise IsaRepeatAuditError("sample has missing, malformed or duplicate normalized pipeline hashes")
    return set(hashes)


def tables(dump: str, game: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pair the old marker-ignoring and corrected counts from the same listing."""
    old, new = [], []
    for stage, body in isa_structure.split_shaders(dump):
        prefix = {"game": game, "stage": isa_mix._stage_key(stage), "stage_raw": stage}
        old.append({**prefix, **isa_structure.features([line for line in body
                                                       if not line.strip().startswith("(then repeated")])})
        new.append({**prefix, **isa_structure.features(body)})
    if not new:
        raise IsaRepeatAuditError("replay produced no parseable assembly")
    return isa_structure.per100(pd.DataFrame(old)), isa_structure.per100(pd.DataFrame(new))


def audit(session: Session, label: str, stats: Path, sample_size: int, seed: int,
          corpus_path: Path | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise IsaRepeatAuditError("a fresh simple label is required")
    corpus = foz.resolve_foz(session, explicit=corpus_path)
    stats = Path(stats).resolve(strict=True)
    picked = sample_hashes(stats, sample_size, seed)
    out_dir = session.subdir("isa") / label
    if out_dir.exists():
        raise IsaRepeatAuditError(f"refusing to reuse {out_dir}")
    out_dir.mkdir(parents=True)
    whitelist = out_dir / "sample.whitelist.foz"
    count = fozgraph.write_whitelist(corpus, whitelist, picked)
    profile = config.load_profile_config("stock")
    env = config.profile_env(profile, session.root, force_nocache=True)
    env["RADV_DEBUG"] = ",".join(filter(None, [env.get("RADV_DEBUG", ""), "asm"]))
    frozen = {"game": session.game, "corpus": str(corpus), "corpus_sha256": provenance.sha256_file(corpus),
              "stats": str(stats), "stats_sha256": provenance.sha256_file(stats), "seed": seed,
              "requested": sample_size, "selected": sorted(picked), "whitelist_entries": count,
              "whitelist_sha256": provenance.sha256_file(whitelist), "replayer": foz.replayer_identity(),
              "profile_sha256": provenance.sha256_file(config.profiles_dir() / "stock.toml"),
              "environment": env}
    util.write_json(out_dir / "input.json", frozen)
    session.record_artifact(out_dir / "input.json", kind="isa_repeat_audit_input", producer="tcc isa repeat-audit")
    session.record_artifact(whitelist, kind="isa_repeat_audit_whitelist", producer="tcc isa repeat-audit")
    step = f"isa_repeat_{label}"
    with gpuclock.lease():
        result = foz.replay_stats(session, step, corpus, out_dir / "replay.csv", env,
                                  threads=1, whitelist=whitelist, single_process=True)
    if result.returncode != 0:
        raise IsaRepeatAuditError(f"replay failed (exit {result.returncode}); retained session logs")
    log = session.subdir("logs") / f"{step}.stderr.log"
    if log.stat().st_size > MAX_LOG_BYTES:
        raise IsaRepeatAuditError(f"assembly log exceeds {MAX_LOG_BYTES} bytes; retained without parsing")
    dump = log.read_text(encoding="utf-8", errors="replace")
    old, new = tables(dump, session.game)
    old.to_csv(out_dir / "legacy.csv", index=False)
    new.to_csv(out_dir / "repeat_aware.csv", index=False)
    summary = {"timing": "not run", "requested_pipelines": len(picked), "replay_stats_rows": result.num_rows,
               "replay_failure_lines": result.failure_count, "shader_rows": len(new),
               "repeat_markers": sum(line.strip().startswith("(then repeated") for line in dump.splitlines()),
               "changed_instruction_counts": int((old["instructions"] != new["instructions"]).sum()),
               "log_sha256": provenance.sha256_file(log), "input_sha256": provenance.sha256_file(out_dir / "input.json")}
    for stage in sorted(new["stage"].unique()):
        mask = new["stage"] == stage
        summary[stage] = {"n": int(mask.sum()), "legacy_smem_median_p100": float(old.loc[mask, "smem_loads_p100"].median()),
                          "repeat_aware_smem_median_p100": float(new.loc[mask, "smem_loads_p100"].median())}
    util.write_json(out_dir / "summary.json", summary)
    for name in ("replay.csv", "legacy.csv", "repeat_aware.csv", "summary.json"):
        path = out_dir / name
        if path.is_file():
            session.record_artifact(path, kind="isa_repeat_audit_output", producer="tcc isa repeat-audit")
    return summary
