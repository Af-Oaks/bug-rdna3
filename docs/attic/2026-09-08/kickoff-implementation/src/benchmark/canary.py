"""Canary timing orchestration; CPU-tested helpers around an unqualified C++ runner.

`run_timed_contrast()` is the timing entry point: it holds the run-wide device lease,
pins and verifies clocks and restores them through `core.gpuclock`, then runs
order-balanced paired blocks with distinct slot artifacts. What it cannot supply is
the C++ runner's own qualification (checked Vulkan results, timestamp validity,
negative controls); see docs/findings/review-2026-09-08/FINDINGS.md.
"""

from __future__ import annotations

import glob
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core import config, gpuclock, paths, provenance, util
from core.errors import TccError
from core.session import Session


class CanaryError(TccError):
    """Canary runner or oracle validation errors."""


CANARY_BINARY = "shaderlab/harness/tcc-canary"
DEFAULT_SPV = "shaderlab/harness/canary_fp32.spv"


@dataclass
class CanaryConfig:
    count: int = 4096
    iterations: int = 100
    warmup: int = 10
    repetitions: int = 10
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
    """Run one prototype canary process under a profile and per-process lock.

    This is not gpuguard or a run-wide timing lease. It provides:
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
    if out_json.exists():
        raise CanaryError(f"Refusing to overwrite an existing canary artifact: {out_json}")

    prof = config.load_profile_config(profile_name)
    child_env = config.profile_env(prof, session.root, force_nocache=True)

    # Under run_timed_contrast the process already holds the run-wide lease; a nested
    # per-child flock would contend with itself. Standalone calls keep the per-child lease.
    lease_prefix = [] if gpuclock.lease_held() else ["flock", "-n", "-E", "75",
                                                      str(gpuclock.lease_path())]
    argv = [
        *lease_prefix,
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
        raise CanaryError(f"Device lock contention (exit 75) on {gpuclock.lease_path()}")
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
) -> dict:
    """Timing entry point: lease + pinned/verified clocks around every block, restore always.

    Use arm_x == arm_y with a calibration contrast name for A/A; slot paths stay distinct.
    """
    with gpuclock.pinned(session) as clocks:
        result = run_paired_blocks(session, arm_x, arm_y, contrast_name, num_blocks, cfg)
    result["clock_control"] = clocks
    return result

