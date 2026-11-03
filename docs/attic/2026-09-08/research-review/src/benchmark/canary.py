"""Orchestrate authored compute canary execution with CPU oracle verification and paired block timing.

Built for P1-003 / P1-004 to implement the validated compute instrument:
- Exact case selection: authored FP32 compute canary with independent streams.
- Ground-truth CPU reference oracle: verifies bit-exact or bounded floating-point error.
- Full provenance and process isolation: uses config.profile_env and provenance.run_recorded.
- Unique artifact paths per arm, block, and contrast: prevents stale file reuse.
- Paired block timing driver: order-balanced BC/CB and BA/AB intervals.
- Untrimmed ratio analysis and whole-block bootstrap confidence intervals.
- Sensor logging: records dynamic GPU clocks, temperatures, and power before and after dispatches.
"""

from __future__ import annotations

import glob
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from core import config, paths, provenance, util
from core.errors import TccError
from core.session import Session


class CanaryError(TccError):
    """Canary runner or oracle validation errors."""


CANARY_BINARY = "shaderlab/harness/tcc-canary"
DEFAULT_SPV = "shaderlab/harness/canary_fp32.spv"
LOCK_PATH = "/home/methos/Documents/faculdade/TCC_bug_amd/build/research-campaign.gpu.lock"


@dataclass
class CanaryConfig:
    count: int = 4096
    iterations: int = 100
    warmup: int = 10
    repetitions: int = 10
    blocks: int = 10
    tolerance: float = 1e-4
    spv_path: Path | None = None


def canary_binary_path() -> Path:
    p = paths.repo_root() / CANARY_BINARY
    if not p.is_file():
        raise CanaryError(f"tcc-canary binary not found at {p}. Run shaderlab/harness/build.sh first.")
    return p


def default_spv_path() -> Path:
    p = paths.repo_root() / DEFAULT_SPV
    if not p.is_file():
        raise CanaryError(f"canary SPIR-V not found at {p}. Run glslangValidator first.")
    return p


def read_gpu_sensors() -> dict[str, float | str | None]:
    """Read dynamic GPU sensors from hwmon without requiring root."""
    sensors: dict[str, float | str | None] = {
        "gfx_clock_mhz": None,
        "mem_clock_mhz": None,
        "edge_temp_c": None,
        "junction_temp_c": None,
        "power_w": None,
        "dpm_force_level": None,
    }

    hwmon_dirs = glob.glob("/sys/class/drm/card*/device/hwmon/hwmon*")
    if hwmon_dirs:
        hw = Path(hwmon_dirs[0])
        try:
            if (hw / "freq1_input").is_file():
                sensors["gfx_clock_mhz"] = round(int((hw / "freq1_input").read_text()) / 1e6, 1)
            if (hw / "freq2_input").is_file():
                sensors["mem_clock_mhz"] = round(int((hw / "freq2_input").read_text()) / 1e6, 1)
            if (hw / "temp1_input").is_file():
                sensors["edge_temp_c"] = round(int((hw / "temp1_input").read_text()) / 1e3, 1)
            if (hw / "temp2_input").is_file():
                sensors["junction_temp_c"] = round(int((hw / "temp2_input").read_text()) / 1e3, 1)
            if (hw / "power1_average").is_file():
                sensors["power_w"] = round(int((hw / "power1_average").read_text()) / 1e6, 2)
        except (OSError, ValueError):
            pass

    dpm_files = glob.glob("/sys/class/drm/card*/device/power_dpm_force_performance_level")
    if dpm_files:
        try:
            sensors["dpm_force_level"] = Path(dpm_files[0]).read_text().strip()
        except OSError:
            pass

    return sensors


def run_canary_dispatch(
    session: Session,
    profile_name: str,
    tag: str,
    cfg: CanaryConfig | None = None,
) -> dict:
    """Run one guarded canary dispatch under the active profile and exclusive lock.

    Guarantees:
    - Fresh, unique output file path (rejects stale files).
    - Child environment created via config.profile_env().
    - Full step record and logs appended to session.
    - Strict oracle pass check.
    """
    cfg = cfg or CanaryConfig()
    bin_path = canary_binary_path()
    spv = cfg.spv_path or default_spv_path()

    bench_dir = util.ensure_dir(session.subdir("bench") / "canary")
    out_json = bench_dir / f"canary_{tag}.json"
    if out_json.is_file():
        out_json.unlink()  # Prevent stale output acceptance

    prof = config.load_profile_config(profile_name)
    child_env = config.profile_env(prof, session.root, force_nocache=True)

    argv = [
        "flock", "-n", "-E", "75",
        LOCK_PATH,
        str(bin_path),
        "--spv", str(spv),
        "--out", str(out_json),
        "--count", str(cfg.count),
        "--iterations", str(cfg.iterations),
        "--warmup", str(cfg.warmup),
        "--repetitions", str(cfg.repetitions),
    ]

    sensors_before = read_gpu_sensors()
    step_name = f"canary_{profile_name}_{tag}"
    res = provenance.run_recorded(session, step_name, argv, env=child_env)
    sensors_after = read_gpu_sensors()

    if res.returncode == 75:
        raise CanaryError(f"Device lock contention (exit 75) on {LOCK_PATH}")
    if res.returncode != 0:
        raise CanaryError(
            f"tcc-canary exited with code {res.returncode} for step {step_name}. Check logs in {session.root}/logs"
        )
    if not out_json.is_file():
        raise CanaryError(f"tcc-canary failed to write expected output artifact {out_json}")

    with out_json.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if not data.get("oracle_passed", False):
        raise CanaryError(
            f"CPU oracle mismatch for profile {profile_name} (step {step_name}): max_abs_diff={data.get('max_abs_diff')}"
        )

    data["profile"] = profile_name
    data["tag"] = tag
    data["sensors_before"] = sensors_before
    data["sensors_after"] = sensors_after
    data["artifact_path"] = str(out_json)
    data["artifact_sha256"] = provenance.sha256_file(out_json)

    session.record_artifact(
        out_json,
        kind="canary_run",
        producer="tcc-canary",
        confidence="exact",
    )

    return data


def bootstrap_ci(
    data: np.ndarray,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Compute bootstrap median and (1 - alpha) confidence interval on whole-block ratios."""
    if len(data) == 0:
        return (float("nan"), float("nan"), float("nan"))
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
    records: list[dict] = []
    block_ratios: list[float] = []

    for b in range(num_blocks):
        order = [arm_x, arm_y] if (b % 2 == 0) else [arm_y, arm_x]
        run_results = {}
        for arm in order:
            tag = f"{contrast_name}_b{b}_{arm}"
            res = run_canary_dispatch(session, arm, tag, cfg=cfg)
            run_results[arm] = res

        # Untrimmed median nanoseconds for the block
        x_ns = np.median(run_results[arm_x]["reps_ns"])
        y_ns = np.median(run_results[arm_y]["reps_ns"])
        ratio = float(x_ns / y_ns) if y_ns > 0 else float("nan")
        block_ratios.append(ratio)

        records.append({
            "block": b,
            "order": f"{order[0]}-{order[1]}",
            "ratio": ratio,
            f"{arm_x}_median_ns": x_ns,
            f"{arm_y}_median_ns": y_ns,
            f"{arm_x}_reps_ns": run_results[arm_x]["reps_ns"],
            f"{arm_y}_reps_ns": run_results[arm_y]["reps_ns"],
            f"{arm_x}_gfx_mhz": run_results[arm_x]["sensors_after"]["gfx_clock_mhz"],
            f"{arm_y}_gfx_mhz": run_results[arm_y]["sensors_after"]["gfx_clock_mhz"],
            f"{arm_x}_temp_c": run_results[arm_x]["sensors_after"]["edge_temp_c"],
            f"{arm_y}_temp_c": run_results[arm_y]["sensors_after"]["edge_temp_c"],
        })

    arr_ratios = np.array(block_ratios)
    med, low, high = bootstrap_ci(arr_ratios)

    return {
        "contrast": contrast_name,
        "numerator_arm": arm_x,
        "denominator_arm": arm_y,
        "blocks_count": num_blocks,
        "ratios": block_ratios,
        "median_ratio": med,
        "ci_95_lower": low,
        "ci_95_upper": high,
        "block_records": records,
    }
