"""Run fossilize-replay --enable-pipeline-stats and parse it into a tidy table.

Real header observed (Phase 2, RX 7800 XT / RADV stock, vkd3d-proton
Remnant II sample database, 13180 pipelines, 17730 stat rows, 64.5s wall,
zero replay failures):

    Database,Pipeline type,Pipeline hash,PSO wall duration (ns),
    PSO duration (ns),Stage duration (ns),Executable name,Subgroup size,
    Driver pipeline hash,SGPRs,VGPRs,Spilled SGPRs,Spilled VGPRs,Code size,
    LDS size,Scratch size,Subgroups per SIMD,Combined inputs,
    Combined outputs,Hash,Instructions,Copies,Branches,Latency,
    Inverse Throughput,VMEM Clause,SMEM Clause,Pre-Sched SGPRs,
    Pre-Sched VGPRs,VALU,SALU,VMEM,SMEM,VOPD

One row per pipeline *stage* (Executable name: vertex/fragment/compute/
mesh/"vertex + geometry"...), not per pipeline. `_classify_column` below is
substring-tolerant so minor header wording drift across Fossilize versions
degrades gracefully into `extra` instead of breaking the parse. Column
order matters for the "pre-sched" exclusion check, not for classification.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd

from core import config
from core.errors import TccError
from core.session import Session
from shader_extractor import foz as foz_mod

_DRIVER_PROFILE = {"system": "baseline", "stock": "stock", "custom": "custom"}


class StatsError(TccError):
    pass


# ---------------------------------------------------------------------------
# CSV -> tidy rows
# ---------------------------------------------------------------------------


def _classify_column(header: str) -> str | None:
    h = header.strip().lower()
    # "Driver pipeline hash" also contains the substring "pipeline hash" --
    # it's a distinct internal driver hash (0x-prefixed), NOT the Fossilize
    # database key. Must be checked first or it silently clobbers
    # pipeline_hash with the wrong value (caught during Phase 2 real-run
    # verification: every row's pipeline_hash came out 0x-prefixed instead
    # of matching `fossilize-list` hashes).
    if "driver pipeline hash" in h:
        return "driver_pipeline_hash"
    if "pipeline hash" in h:
        return "pipeline_hash"
    if "pipeline type" in h:
        return "pipeline_type"
    if "executable name" in h:
        return "stage"
    if "pre-sched" in h or "pre sched" in h:
        return None  # explicitly NOT vgprs/sgprs even though it contains those substrings
    if "spilled" in h and "vgpr" in h:
        return "spilled_vgprs"
    if "spilled" in h and "sgpr" in h:
        return "spilled_sgprs"
    if "vgpr" in h:
        return "vgprs"
    if "sgpr" in h:
        return "sgprs"
    if "code size" in h:
        return "code_size"
    if "lds" in h:
        return "lds"
    if "scratch" in h:
        return "scratch"
    if "subgroups per simd" in h:
        return "max_waves"
    # Wave size (32 vs 64). Must be tested BEFORE "subgroup size" could fall
    # through to anything else, and it is not optional: VOPD requires wave32,
    # so this is the strongest single covariate for dual-issue emission
    # (Remnant II: 17,482 wave64 shaders emitted VOPD zero times; 244 of 248
    # wave32 shaders emitted it). It used to sit unpromoted in `extra`, where
    # compare.py and mine.py could not see it at all.
    if "subgroup size" in h:
        return "subgroup_size"
    # M1-A: ACO's own per-stage counters. These are the thesis signals (VOPD
    # dual-issue, instruction mix, ACO's latency model) and compare.py needs
    # them as first-class numeric columns, not buried in the `extra` JSON.
    # Order matters: "vmem clause"/"smem clause" must lose to the clause check
    # below.
    if "clause" in h:
        return "vmem_clause" if "vmem" in h else ("smem_clause" if "smem" in h else None)
    if "inverse throughput" in h:
        return "inverse_throughput"
    if h == "instructions":
        return "instructions"
    if h == "latency":
        return "latency"
    if h == "copies":
        return "copies"
    if h == "branches":
        return "branches"
    if h == "valu":
        return "valu"
    if h == "salu":
        return "salu"
    if h == "vmem":
        return "vmem"
    if h == "smem":
        return "smem"
    if h == "vopd":
        return "vopd"
    return None


_TEXT_FIELDS = {"pipeline_hash", "driver_pipeline_hash", "pipeline_type", "stage"}


def _coerce(value: str):
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def _is_text_column(col_name: str, field: str | None) -> bool:
    return field in _TEXT_FIELDS or "hash" in col_name.lower()


def load_stats_csv(csv_path: Path, driver: str,
                   provenance_map: dict[str, str] | None = None) -> pd.DataFrame:
    """Parse a raw fossilize-replay --enable-pipeline-stats CSV into the
    tidy row schema (see src/core/schemas/stats_table.schema.json).

    Vectorized (2026-10-07): replay tables reach millions of rows (cs2: ~2M
    executables). Identifier columns are read as text so they keep leading zeros
    and never round-trip through a number; every other column is parsed by
    pandas' C engine directly into int64/float64, which is where the speed comes
    from. (Reading everything as text and converting afterwards with the `.str`
    accessor was measured slower than the old per-row parser: those accessors run
    per element in Python on this pandas build.) A column that is numeric only in
    part arrives as text and keeps `_coerce`'s per-cell semantics. Unrecognised
    columns are kept, never dropped, as one JSON object per row in `extra`.

    `provenance_map` (hash -> "run_recorded") comes from the merged corpus
    index. Merging every .foz for a game buys coverage but erases the file
    boundary that distinguished pipelines THIS machine compiled from Steam's
    downloaded pre-cache, so the distinction is re-attached here as a column.
    Hashes absent from the map are steam_precache.
    """
    header = list(pd.read_csv(csv_path, nrows=0, encoding="utf-8").columns)
    fields = [_classify_column(h) for h in header]
    text_cols = {h: str for h, f in zip(header, fields, strict=True) if _is_text_column(h, f)}
    # keep_default_na=False: an empty cell stays "" (as before) instead of NaN, so a
    # NaN can only mean a row shorter than the header.
    raw = pd.read_csv(csv_path, dtype=text_cols, keep_default_na=False, engine="c",
                      encoding="utf-8")
    if raw.isna().to_numpy().any():
        bad = int(raw.isna().any(axis=1).to_numpy().argmax())
        raise StatsError(f"{csv_path}: row {bad + 2} has fewer cells than the header")

    out = pd.DataFrame(index=raw.index)
    out["driver"] = driver
    extra_cols: list[str] = []
    for col_name, field in zip(header, fields, strict=True):
        column = raw[col_name]
        if col_name in text_cols:
            value = column.str.strip()
        elif column.dtype == object or pd.api.types.is_string_dtype(column):
            # The C engine left this column as text because at least one cell is not a
            # number. If NO cell is a number (a path, a name) it is plain text; only a
            # genuinely mixed column pays for per-cell coercion.
            stripped = column.str.strip()
            if pd.to_numeric(stripped, errors="coerce").notna().any():
                value = stripped.map(_coerce)
            else:
                value = stripped
        else:
            value = column
        if field:
            out[field] = value          # a later duplicate field wins, as before
        else:
            raw[col_name] = value
            extra_cols.append(col_name)

    if provenance_map is not None:
        keys = foz_mod.normalize_hash_series(out["pipeline_hash"])
        out["provenance"] = keys.map(provenance_map).fillna("steam_precache")

    if extra_cols and len(out):
        # One C-level pass instead of a json.dumps per row.
        out["extra"] = raw[extra_cols].to_json(orient="records", lines=True, double_precision=15,
                                               force_ascii=False).splitlines()
    else:
        out["extra"] = "{}"
    return _collapse_duplicate_executables(out)


def _collapse_duplicate_executables(df: pd.DataFrame) -> pd.DataFrame:
    """Drop rows that are exact repeats of an earlier row; keep everything else.

    Crash-recovering replays can compile a pipeline twice at a restart boundary
    (007firstlight: 2 of 74,534 executables, 2026-10-06); the repeat is identical
    in every compiled field and is dropped so a join never double-counts.

    Rows that merely share (pipeline_hash, stage) are NOT duplicates: a ray-tracing
    pipeline reports one executable per hit group or callable, all named the same
    stage ("closest hit", "raygen") with different statistics. An earlier version
    keyed on (pipeline_hash, stage) and rejected those as non-deterministic, which
    failed every ray-tracing title. Compile durations live in `extra` and are
    ignored when deciding whether two rows are the same executable.
    """
    subset = [c for c in df.columns if c != "extra"]
    return df.loc[~df.duplicated(subset=subset, keep="first")].reset_index(drop=True)


# ---------------------------------------------------------------------------
# run: profile resolution + fossilize-replay + parse + save
# ---------------------------------------------------------------------------


def run_profile(
    session: Session,
    profile_name: str,
    label: str | None = None,
    foz_path: Path | None = None,
    threads: int | None = None,
    timeout_s: int | None = None,
    cfg: config.TccConfig | None = None,
    game: str | None = None,
    whitelist: Path | None = None,
) -> Path:
    """Replay one .foz under ONE NAMED PROFILE and save the tidy table to
    <session>/stats/stats.<label>.csv.

    This is the general form, and it is what the ablation work needs. `run()`
    below is the three-driver sugar it grew out of; that version could only
    reach `baseline`/`stock`/`custom`, which meant the ablation profiles
    (`stock-wave32`, `stock-novopd`, `stock-nosched*`) existed in config/ with
    no command able to use them. Every ablation number produced before
    2026-09-02 was therefore typed as raw shell, outside the session, outside
    run_recorded, and outside the artifact registry.

    `label` names the output file and defaults to the profile name. The
    experiment runner passes an explicit label so an arm can be re-run without
    clobbering the previous table.
    """
    label = label or profile_name
    cfg = cfg or config.load_tcc_config()
    threads = threads or cfg.defaults.replay_threads
    timeout_s = timeout_s or cfg.defaults.replay_timeout_s
    foz_path = foz_mod.resolve_foz(session, explicit=foz_path)

    profile = config.load_profile_config(profile_name)
    cache_dir = None
    if cfg.defaults.replay_shader_cache:
        # RADV's shader cache returns the binary it compiled for the same shader and
        # key, statistics included (`keep_statistic_info` is part of the key). A fresh
        # directory per replay label keeps profiles and the two null-check replays
        # independent while removing the 85% of compiles that repeat inside a corpus.
        # Proven on sottr: 159,325 executables identical to the nocache census, 2.2x faster.
        env = config.profile_env(profile, session.root, force_nocache=False, cfg=cfg)
        cache_dir = session.subdir("shader_cache") / label
        if cache_dir.exists():
            raise StatsError(f"shader cache {cache_dir} already exists; use a fresh label")
        cache_dir.mkdir(parents=True)
        env["MESA_SHADER_CACHE_DIR"] = str(cache_dir)
        env["MESA_SHADER_CACHE_MAX_SIZE"] = "40G"
    else:
        env = config.profile_env(profile, session.root, force_nocache=True, cfg=cfg)
    if foz_mod.remap_d24_active(cfg):
        env[foz_mod.REMAP_D24_ENV] = "1"

    raw_csv = session.subdir("stats") / f"_raw.{label}.csv"
    # run_recorded (inside replay_stats) writes the logs and the step record,
    # including the environment snapshot that names the ICD.
    try:
        result = foz_mod.replay_stats(
            session, f"stats_replay_{label}", foz_path, raw_csv, env,
            threads=threads, timeout_s=timeout_s, whitelist=whitelist,
            module_cache_mb=cfg.defaults.replay_module_cache_mb,
            single_process=(game or session.game) in cfg.defaults.replay_single_process_games,
        )
    finally:
        if cache_dir is not None:
            # The cache holds compiled binaries only, never results; it can reach
            # gigabytes per title on a nearly full disk.
            shutil.rmtree(cache_dir, ignore_errors=True)
    session.use_profile(profile_name)

    if result.returncode != 0 and result.num_rows == 0:
        raise StatsError(f"fossilize-replay produced no stats rows (returncode={result.returncode})")

    from shader_extractor import corpus as corpus_mod

    # Provenance is a property of the replayed TITLE. Experiment sweeps run many
    # titles inside one session whose game is "corpus"; looking it up by
    # session.game labelled every row steam_precache, including remnant2, which is
    # entirely run_recorded (found 2026-10-06 in A1.1-A1.3).
    df = load_stats_csv(raw_csv, label,
                        provenance_map=corpus_mod.provenance_lookup(game or session.game))
    out_csv = session.subdir("stats") / f"stats.{label}.csv"
    df.to_csv(out_csv, index=False)
    session.record_artifact(out_csv, kind="stats_table", producer="tcc stats run", confidence="exact")
    return out_csv


def run(
    session: Session,
    driver: str,
    foz_path: Path | None = None,
    threads: int | None = None,
    timeout_s: int | None = None,
    cfg: config.TccConfig | None = None,
) -> Path:
    """`tcc stats run --driver system|stock|custom`. Thin mapping onto
    run_profile; the driver name is kept as the table label so existing
    sessions and `tcc compare --a stock --b custom` keep working unchanged."""
    if driver not in _DRIVER_PROFILE:
        raise StatsError(f"driver must be one of {sorted(_DRIVER_PROFILE)}, got {driver!r}")
    return run_profile(
        session, _DRIVER_PROFILE[driver], label=driver, foz_path=foz_path,
        threads=threads, timeout_s=timeout_s, cfg=cfg,
    )


def read_stats_table(path: Path) -> pd.DataFrame:
    """Preserve executable identifiers through every tidy/observation CSV reload."""
    return pd.read_csv(path, dtype={"pipeline_hash": str, "driver_pipeline_hash": str,
                                    "stage": str})


def load_session_stats(session: Session, driver: str | None = None) -> pd.DataFrame:
    """Load previously-saved stats.<driver>.csv from a session. driver=None
    concatenates every stats.*.csv present."""
    stats_dir = session.subdir("stats")
    if driver:
        path = stats_dir / f"stats.{driver}.csv"
        if not path.is_file():
            raise StatsError(f"No stats table at {path}; run `tcc stats run --driver {driver}` first.")
        return read_stats_table(path)

    paths = sorted(stats_dir.glob("stats.*.csv"))
    if not paths:
        raise StatsError(f"No stats tables in {stats_dir}; run `tcc stats run` first.")
    return pd.concat([read_stats_table(p) for p in paths], ignore_index=True)
