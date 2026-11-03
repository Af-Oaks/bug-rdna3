"""Recorded BK-001 correctness qualification and gated paired GPU timing."""

from __future__ import annotations

import json
import re
import shutil
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from core import config, gpuclock, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session


class CanaryError(TccError):
    """Canary runner or oracle validation errors."""


_TIMING_ACTIVE = False

BUILD_SOURCES = ("shaderlab/harness/canary_runner.cpp", "shaderlab/harness/canary_fp32.comp",
                 "lib/Fossilize/cli/volk/volk.c", "lib/Fossilize/cli/volk/volk.h")


def source_identity() -> dict[str, str]:
    root = paths.repo_root()
    return {name: provenance.sha256_file(root / name) for name in BUILD_SOURCES}


def orchestration_identity() -> dict[str, str]:
    root = paths.repo_root()
    names = ["src/benchmark/canary.py", "src/cli.py", "src/core/config.py",
             "src/core/provenance.py", "src/core/gpuclock.py", "src/core/gpuguard.py"]
    names += [str(p.relative_to(root)) for p in sorted((root / "config/profiles").glob("*.toml"))]
    return {name: provenance.sha256_file(root / name) for name in names}


def build_directory() -> Path:
    import hashlib
    digest = hashlib.sha256(json.dumps(source_identity(), sort_keys=True).encode()).hexdigest()[:20]
    return paths.repo_root() / "build" / "canary" / digest


@dataclass
class CanaryConfig:
    count: int = 4096
    iterations: int = 100
    warmup: int = 1
    repetitions: int = 2
    spv_path: Path | None = None
    mode: Literal["compile", "validate", "time"] = "time"
    control: Literal["normal", "zero-work", "partial-write", "corrupt-output"] = "normal"


def validate_config(cfg: CanaryConfig) -> None:
    if (not 1 <= cfg.count <= 65536 or not 1 <= cfg.iterations <= 1048576
            or cfg.count * cfg.iterations > 268435456 or not 0 <= cfg.warmup <= 100
            or not 1 <= cfg.repetitions <= 100):
        raise CanaryError("Canary arguments exceed the frozen exact-arithmetic/work bounds")
    if cfg.mode not in ("compile", "validate", "time"):
        raise CanaryError("Unknown canary mode")
    if cfg.control not in ("normal", "zero-work", "partial-write", "corrupt-output"):
        raise CanaryError("Unknown canary control")
    if cfg.control != "normal" and cfg.mode != "validate":
        raise CanaryError("Negative controls require validation mode")


def build_canary(session: Session) -> dict:
    """Build a source-addressed specimen without replacing any historical binary."""
    directory = build_directory()
    manifest = directory / "build.json"
    if directory.exists():
        raise CanaryError(f"Build already exists or is partial: {directory}; inspect it before reuse")
    required = {name: shutil.which(name) for name in ("g++", "glslangValidator", "spirv-val")}
    if not all(required.values()):
        raise CanaryError(f"Missing existing build tools: {required}")
    root = paths.repo_root()
    with gpuclock.lease():
        directory.mkdir(parents=True)
        commands = [
            [required["g++"], "--version"],
            [required["glslangValidator"], "--version"],
            [required["g++"], "-O2", "-std=c++17", "-Wall", "-Wextra", "-Werror",
             "-Wno-missing-field-initializers", "-DVK_NO_PROTOTYPES",
             "-I", str(root / "lib/Fossilize/cli/volk"), str(root / BUILD_SOURCES[0]),
             str(root / BUILD_SOURCES[2]), "-ldl", "-lpthread", "-o", str(directory / "tcc-canary")],
            [required["glslangValidator"], "-V", str(root / BUILD_SOURCES[1]), "-o", str(directory / "canary_fp32.spv")],
            [required["spirv-val"], str(directory / "canary_fp32.spv")],
            [str(directory / "tcc-canary"), "--self-test"],
        ]
        for i, argv in enumerate(commands):
            result = provenance.run_recorded(session, f"canary_build_{directory.name}_{i}", argv, timeout=60)
            if result.returncode:
                raise CanaryError(f"Canary build/self-test step {i} failed; see session logs")
        result = {"sources": source_identity(), "artifacts": {
            name: provenance.sha256_file(directory / name)
            for name in ("tcc-canary", "canary_fp32.spv")}, "commands": commands}
        manifest.write_text(json.dumps(result, indent=2) + "\n")
        for name in ("tcc-canary", "canary_fp32.spv", "build.json"):
            session.record_artifact(directory / name, kind="canary_build", producer="tcc bench canary build")
        return result


def canary_binary_path() -> Path:
    directory = build_directory()
    manifest = directory / "build.json"
    if not manifest.is_file():
        raise CanaryError("Canary build missing; run tcc bench canary --mode build with a fresh session")
    build = json.loads(manifest.read_text())
    if build["sources"] != source_identity():
        raise CanaryError("Canary build source identity changed")
    for name, digest in build["artifacts"].items():
        if provenance.sha256_file(directory / name) != digest:
            raise CanaryError(f"Canary build artifact changed: {name}")
    return directory / "tcc-canary"


def default_spv_path() -> Path:
    return canary_binary_path().parent / "canary_fp32.spv"


def read_gpu_sensors() -> dict:
    return gpuclock.read_state(gpuclock.find_amd_device())


def run_canary_dispatch(session: Session, profile_name: str, tag: str,
                        cfg: CanaryConfig | None = None) -> dict:
    """Recorded compile, untimed validation or controlled timing; preserve failures."""
    cfg = cfg or CanaryConfig()
    validate_config(cfg)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tag):
        raise CanaryError("Canary tags must be simple names without path separators")
    bench_dir = util.ensure_dir(session.subdir("bench") / "canary")
    out_json = bench_dir / f"canary_{tag}.json"
    if out_json.exists() or any(bench_dir.glob(out_json.name + ".*")):
        raise CanaryError(f"Refusing to overwrite existing canary artifacts: {out_json}")
    if cfg.mode == "time" and (not gpuclock.lease_held() or not _TIMING_ACTIVE):
        raise CanaryError("Timing requires the run-wide controlled-clock entry point")
    binary = canary_binary_path()
    spv = cfg.spv_path or default_spv_path()
    identity = {"sources": source_identity(), "binary_sha256": provenance.sha256_file(binary),
                "spv_sha256": provenance.sha256_file(spv), "orchestration": orchestration_identity()}
    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    # Bind provenance to the ICD and actual shared library, not just the profile label.
    icds = env.get("VK_ICD_FILENAMES", "").split(":")
    identity["driver_files"] = {}
    for entry in filter(None, icds):
        icd = Path(entry)
        identity["driver_files"][str(icd)] = provenance.sha256_file(icd)
        library = Path(json.loads(icd.read_text())["ICD"]["library_path"])
        if not library.is_absolute():
            library = icd.parent / library
        if not library.is_file():
            raise CanaryError(f"Cannot establish ICD library identity: {library}")
        identity["driver_files"][str(library)] = provenance.sha256_file(library)
    if not identity["driver_files"]:
        raise CanaryError("Canary requires an explicit identifiable ICD")
    argv = [str(binary), "--spv", str(spv), "--out", str(out_json), "--mode", cfg.mode,
            "--control", cfg.control, "--count", str(cfg.count), "--iterations", str(cfg.iterations),
            "--warmup", str(cfg.warmup), "--repetitions", str(cfg.repetitions)]
    context = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with context:
        before = read_gpu_sensors()
        mark = gpuguard.dmesg_mark()
        result = provenance.run_recorded(session, f"canary_{tag}", argv, env=env, timeout=45)
        reset, excerpt = gpuguard.scan_for_reset(mark)
        after = read_gpu_sensors()
    # Register even rejected/partial outputs; the next run cannot hide a failure.
    for artifact in sorted(bench_dir.glob(out_json.name + "*")):
        session.record_artifact(artifact, kind="canary_raw", producer="tcc-canary")
    parse_error = None
    try:
        data = json.loads(out_json.read_text()) if out_json.is_file() else {}
    except (ValueError, OSError) as exc:
        data, parse_error = {}, str(exc)
    record = {"profile": profile_name, "tag": tag, "mode": cfg.mode, "control": cfg.control,
              "identity": identity, "returncode": result.returncode, "gpu_reset": reset,
              "reset_excerpt": excerpt, "parse_error": parse_error, "sensors_before": before, "sensors_after": after,
              "artifact_path": str(out_json), "raw": data}
    record_path = bench_dir / f"canary_{tag}.record.json"
    record_path.write_text(json.dumps(record, indent=2) + "\n")
    session.record_artifact(record_path, kind="canary_record", producer="benchmark.canary")
    if reset or result.returncode not in (0, 3) or not data:
        raise CanaryError(f"Canary failed (rc={result.returncode}, reset={reset}); see {record_path}")
    if (data.get("specimen") != "bk001-add" or data.get("mode") != cfg.mode
            or data.get("control") != cfg.control or data.get("count") != cfg.count
            or data.get("iterations") != cfg.iterations
            or data.get("warmup") != cfg.warmup or data.get("repetitions") != cfg.repetitions):
        raise CanaryError("Canary result identity/configuration mismatch")
    negative = cfg.control != "normal"
    if cfg.mode == "compile":
        if result.returncode != 0 or data.get("status") != "compiled" or data.get("oracle_passed") is not None:
            raise CanaryError("Compile-only result is invalid")
    else:
        if negative:
            if result.returncode != 3 or data.get("oracle_passed") is not False:
                raise CanaryError("Negative control escaped the output oracle")
        elif (result.returncode != 0 or data.get("oracle_passed") is not True
              or data.get("readbacks_checked") != cfg.warmup + cfg.repetitions
              or data.get("mismatched_invocations") != [0] * (cfg.warmup + cfg.repetitions)):
            raise CanaryError("Canary exact output validation failed or is incomplete")
    if cfg.mode != "time" and data.get("reps_ns") != []:
        raise CanaryError("Untimed result unexpectedly contains durations")
    if profile_name.startswith("stock-wave32") and data.get("subgroup_size") != 32:
        raise CanaryError("Requested wave32 profile did not change the actual executable")
    data.update({key: record[key] for key in ("profile", "tag", "identity", "artifact_path")})
    data["artifact_sha256"] = provenance.sha256_file(out_json)
    return data


def qualify_canary(session: Session, profiles: list[str], name: str) -> dict:
    """Check outputs and deliberate failures without recording any GPU duration."""
    if profiles != ["stock-wave32", "stock-wave32-novopd"]:
        raise CanaryError("BK-001 qualification requires stock-wave32,stock-wave32-novopd in that order")
    records = []
    with gpuclock.lease():
        for i, profile in enumerate(profiles):
            for control in ("normal", "zero-work", "partial-write", "corrupt-output"):
                cfg = CanaryConfig(count=65, iterations=7, mode="validate", control=control)
                records.append(run_canary_dispatch(session, profile, f"{name}_{i}_{control}", cfg))
            records.append(run_canary_dispatch(session, profile, f"{name}_{i}_budget",
                           CanaryConfig(mode="validate")))
    first, second = records[0], records[5]
    def vopd(run):
        return next((value for key, value in run["statistics"].items() if key.lower() == "vopd"), None)
    effect = vopd(first) is not None and vopd(first) > 0 and vopd(second) == 0
    return {"kind": "canary_qualification", "correctness_passed": True, "effect_passed": effect,
            "profiles": profiles, "records": records, "source_identity": source_identity(),
            "orchestration": orchestration_identity(),
            "clock_status": read_gpu_sensors(), "timing_calibration": "NOT RUN"}


def bootstrap_ci(
    data: np.ndarray,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Compute bootstrap median and (1 - alpha) confidence interval on whole-block ratios."""
    data = np.asarray(data, dtype=float)
    if data.ndim != 1 or not len(data) or not np.all(np.isfinite(data)) or np.any(data <= 0):
        raise CanaryError("Bootstrap requires a nonempty vector of finite positive time ratios")
    if n_resamples < 1 or not 0 < alpha < 1:
        raise CanaryError("Bootstrap requires positive resamples and alpha between zero and one")
    rng = np.random.default_rng(seed)
    boot_medians = np.zeros(n_resamples)
    n = len(data)
    for i in range(n_resamples):
        sample = rng.choice(data, size=n, replace=True)
        boot_medians[i] = np.median(sample)
    med = float(np.median(data))
    low = float(np.percentile(boot_medians, 100 * (alpha / 2)))
    high = float(np.percentile(boot_medians, 100 * (1 - alpha / 2)))
    return med, low, high


def run_paired_blocks(
    session: Session,
    arm_x: str,
    arm_y: str,
    contrast_name: str,
    num_blocks: int = 10,
    cfg: CanaryConfig | None = None,
) -> dict:
    """Run balanced paired blocks (XY / YX order alternating) across num_blocks.

    Returns full per-block ratios, untrimmed repetitions, median ratio, and bootstrap CI.
    """
    cfg = cfg or CanaryConfig()
    if num_blocks < 2 or num_blocks % 2:
        raise CanaryError("Order-balanced timing requires an even number of at least two blocks")
    records: list[dict] = []
    block_ratios: list[float] = []
    for b in range(num_blocks):
        slots = [("x", arm_x), ("y", arm_y)]
        if b % 2:
            slots.reverse()
        samples = {}
        for slot, profile in slots:
            tag = f"{contrast_name}_b{b}_{slot}_{profile}"
            samples[slot] = run_canary_dispatch(session, profile, tag, cfg=cfg)
        timings = {}
        for slot, sample in samples.items():
            values = np.asarray(sample["reps_ns"], dtype=float)
            if (values.ndim != 1 or len(values) != cfg.repetitions
                    or not np.all(np.isfinite(values)) or np.any(values <= 0)):
                raise CanaryError(f"Invalid or incomplete timings for block {b}, slot {slot}")
            timings[slot] = float(np.median(values))
        ratio = timings["x"] / timings["y"]
        block_ratios.append(ratio)
        records.append({"block": b, "order": [slot for slot, _ in slots],
                        "ratio": ratio, "x_median_ns": timings["x"],
                        "y_median_ns": timings["y"], "runs": samples})
    med, low, high = bootstrap_ci(np.array(block_ratios))
    return {"contrast": contrast_name, "numerator_arm": arm_x, "denominator_arm": arm_y,
            "blocks_count": num_blocks, "ratios": block_ratios, "median_ratio": med,
            "ci_95_lower": low, "ci_95_upper": high, "block_records": records}


def run_timed_contrast(
    session: Session,
    arm_x: str,
    arm_y: str,
    contrast_name: str,
    num_blocks: int = 10,
    cfg: CanaryConfig | None = None,
    qualification: Path | None = None,
    calibration: Path | None = None,
) -> dict:
    """Timing entry point: lease + pinned/verified clocks around every block, restore always.

    Use arm_x == arm_y with a calibration contrast name for A/A; slot paths stay distinct.
    """
    cfg = cfg or CanaryConfig()
    validate_config(cfg)
    if cfg.mode != "time" or cfg.control != "normal":
        raise CanaryError("Timing requires time mode and normal control")
    if qualification is None:
        raise CanaryError("Timing requires a recorded --qualification result")
    q = json.loads(qualification.read_text())
    if (not q.get("correctness_passed") or not q.get("effect_passed")
            or q.get("source_identity") != source_identity()
            or q.get("orchestration") != orchestration_identity()
            or len(q.get("records", [])) != 10
            or any(arm not in q.get("profiles", []) for arm in (arm_x, arm_y))):
        raise CanaryError("Qualification failed or does not match this source/profile")
    binary_hash = provenance.sha256_file(canary_binary_path())
    spv_hash = provenance.sha256_file(cfg.spv_path or default_spv_path())
    for run in q["records"]:
        if provenance.sha256_file(Path(run["artifact_path"])) != run["artifact_sha256"]:
            raise CanaryError("Qualification raw evidence changed")
        if run["identity"]["binary_sha256"] != binary_hash or run["identity"]["spv_sha256"] != spv_hash:
            raise CanaryError("Qualification build does not match")
        for file, digest in run["identity"]["driver_files"].items():
            if provenance.sha256_file(Path(file)) != digest:
                raise CanaryError("Qualified driver identity changed")
    if arm_x != arm_y:
        if calibration is None:
            raise CanaryError("B/C timing requires a valid independent A/A --calibration")
        c = json.loads(calibration.read_text())
        if (c.get("numerator_arm") != c.get("denominator_arm") or c.get("numerator_arm") != arm_x
                or c.get("qualification_sha256") != provenance.sha256_file(qualification)
                or c.get("config") != {**asdict(cfg), "spv_path": str(cfg.spv_path) if cfg.spv_path else None}
                or c.get("blocks_count", 0) < 20
                or not (0.98 <= c["ci_95_lower"] <= c["ci_95_upper"] <= 1.02)):
            raise CanaryError("A/A calibration does not establish equivalence for this configuration")
    global _TIMING_ACTIVE
    with gpuclock.pinned(session) as clocks:
        _TIMING_ACTIVE = True
        try:
            result = run_paired_blocks(session, arm_x, arm_y, contrast_name, num_blocks, cfg)
        finally:
            _TIMING_ACTIVE = False
    result["clock_control"] = clocks
    result["qualification_sha256"] = provenance.sha256_file(qualification)
    result["config"] = {**asdict(cfg), "spv_path": str(cfg.spv_path) if cfg.spv_path else None}
    return result

