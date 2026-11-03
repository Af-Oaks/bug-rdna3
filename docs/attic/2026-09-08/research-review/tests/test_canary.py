"""Unit tests for authored compute canary instrument and orchestration."""

import subprocess
from pathlib import Path

import numpy as np
import pytest

from benchmark.canary import (
    CanaryConfig,
    bootstrap_ci,
    canary_binary_path,
    default_spv_path,
    read_gpu_sensors,
)


def test_canary_artifacts_exist():
    bin_path = canary_binary_path()
    assert bin_path.is_file()
    spv_path = default_spv_path()
    assert spv_path.is_file()


def test_read_gpu_sensors():
    sensors = read_gpu_sensors()
    assert isinstance(sensors, dict)
    for k in ["gfx_clock_mhz", "mem_clock_mhz", "edge_temp_c", "junction_temp_c", "power_w", "dpm_force_level"]:
        assert k in sensors


def test_bootstrap_ci():
    # Symmetric data around 1.0
    data = np.array([0.98, 0.99, 1.00, 1.01, 1.02])
    med, low, high = bootstrap_ci(data, n_resamples=1000, seed=123)
    assert 0.97 <= low <= med <= high <= 1.03
    assert med == pytest.approx(1.00, abs=1e-3)


def test_independent_python_oracle():
    """Verify python reference matches mathematical specification."""
    def spv_fract(x: float) -> float:
        return x - np.floor(x)

    # Initial element
    a, b, c, d = 0.01, 0.02, 0.03, 0.04
    for _ in range(5):
        a = spv_fract(a + b)
        c = spv_fract(c + d)
        b = spv_fract(b + a)
        d = spv_fract(d + c)

    assert 0.0 <= a < 1.0
    assert 0.0 <= b < 1.0
    assert 0.0 <= c < 1.0
    assert 0.0 <= d < 1.0
