"""Guards REPOCONTEXT "Every Vulkan environment comes from config.profile_env()".

The bug this exists to catch does not crash: if `nocache` or the isolated shader
cache ever stops being applied, every A/B comparison silently measures a warm
cache against a cold one and still produces a plausible table.
"""

from __future__ import annotations

import pytest

from core import config


@pytest.fixture
def stock():
    return config.load_profile_config("stock")


def test_force_nocache_appends_nocache(tmp_path, stock):
    env = config.profile_env(stock, tmp_path, force_nocache=True)
    assert "nocache" in env["RADV_DEBUG"].split(",")


def test_force_nocache_false_does_not_append(tmp_path, stock):
    """The negative case is load-bearing: a function that always appended
    `nocache` would pass the positive test and would silently break the
    gameplay path, where the warm cache is what makes the frame rate real."""
    env = config.profile_env(stock, tmp_path, force_nocache=False)
    assert "nocache" not in env.get("RADV_DEBUG", "").split(",")


def test_session_cache_dir_is_isolated_and_created(tmp_path, stock):
    env = config.profile_env(stock, tmp_path, force_nocache=True)
    cache = env["MESA_SHADER_CACHE_DIR"]
    assert cache.startswith(str(tmp_path))
    assert (tmp_path / "shader_cache").is_dir()


def test_wave32_profile_sets_the_three_real_perftest_tokens(tmp_path):
    """`cswave32`/`pswave32`/`gewave32` are real tokens (radv_instance.c:110-112).
    Their sibling `RADV_DEBUG=novopd` was not, and Mesa's parse_debug_string
    ignores unknown tokens without a warning -- so a typo here reads as a null
    result rather than an error."""
    env = config.profile_env(config.load_profile_config("stock-wave32"), tmp_path)
    assert set(env["RADV_PERFTEST"].split(",")) == {"cswave32", "pswave32", "gewave32"}


def test_ablation_profiles_set_aco_debug_not_radv_debug(tmp_path):
    """The VOPD/scheduler switches live in ACO_DEBUG (aco_ir.cpp:24-39), not
    RADV_DEBUG. `stock-novopd` shipped as RADV_DEBUG=novopd for months and was a
    silent no-op."""
    expected = {
        "stock-novopd": "nosched-vopd",
        "stock-nosched-ilp": "nosched-ilp",
        "stock-nosched": "nosched",
    }
    for name, token in expected.items():
        env = config.profile_env(config.load_profile_config(name), tmp_path)
        assert env.get("ACO_DEBUG") == token, name
        assert "novopd" not in env.get("RADV_DEBUG", "")


def test_profile_env_never_leaks_the_ambient_environment(tmp_path, stock, monkeypatch):
    """profile_env builds a fresh dict; it must not inherit whatever the shell
    happened to export, or a stale RADV_PERFTEST from a previous experiment
    would ride along into a run that never declared it."""
    monkeypatch.setenv("RADV_PERFTEST", "cswave32")
    env = config.profile_env(stock, tmp_path)
    assert "RADV_PERFTEST" not in env
