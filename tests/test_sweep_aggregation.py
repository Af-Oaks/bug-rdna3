"""The sweep's aggregates must not change when the full reload is removed.

2026-10-07: the runner stopped re-reading observations.csv after a sweep (tens of
millions of rows at full coverage). The join report is now built per game and the
summaries from numpy arrays; these tests pin both to the pandas implementations
they replace.
"""
import numpy as np
import pandas as pd

from experiment import registry, results, runner


def _long(game, arm, rng, n, metrics=("vgprs", "vopd")):
    rows = []
    for i in range(n):
        for m in metrics:
            value = float(rng.integers(0, 50)) if rng.random() > 0.05 else np.nan
            rows.append({"experiment": "X", "run_id": "r", "game": game, "arm": arm,
                         "pipeline_hash": f"{i:016x}", "stage": "fragment",
                         "subgroup_size": 64, "provenance": "run_recorded",
                         "metric": m, "value": value})
    return pd.DataFrame(rows, columns=results.COLUMNS)


def test_numpy_summary_matches_group_summary():
    rng = np.random.default_rng(7)
    frames = [_long(g, a, rng, 300) for g in ("g1", "g2", "g3") for a in ("stock", "wave32")]
    meta = {"g1": {"cohort": "c1", "api": "vkd3d"}, "g2": {"cohort": "c1", "api": "vkd3d"},
            "g3": {"cohort": "c2", "api": "vulkan"}}
    acc = results.ValueAccumulator()
    for f in frames:
        acc.add(f["game"].iat[0], f["arm"].iat[0], f)
    full = pd.concat(frames, ignore_index=True)
    for metric in ("vgprs", "vopd"):
        old = results.group_summary(full, metric, ["cohort", "api"], meta)
        new = acc.summary(metric, meta)
        old = old.sort_values(["cohort", "api", "arm"]).reset_index(drop=True)
        new = new.sort_values(["cohort", "api", "arm"]).reset_index(drop=True)
        for col in ("n", "nonzero"):
            assert old[col].tolist() == new[col].tolist(), col
        for col in ("total", "mean", "median", "nonzero_pct"):
            np.testing.assert_allclose(old[col].astype(float), new[col].astype(float), rtol=1e-12)


def test_per_game_join_matches_the_full_frame_join():
    rng = np.random.default_rng(3)
    exp = registry.Experiment.__new__(registry.Experiment)
    exp.acceptance = registry.Acceptance(primary_metric="vopd", criteria="")
    exp.arms, exp.control, exp.min_join_rate = ["stock", "wave32"], "stock", 0.95
    frames = {g: [_long(g, "stock", rng, 200), _long(g, "wave32", rng, 190 if g == "g2" else 200)]
              for g in ("g1", "g2")}
    full = pd.concat([f for fs in frames.values() for f in fs], ignore_index=True)
    whole = runner._join_report(full, exp)
    per_game = []
    for fs in frames.values():
        per_game += runner._join_report(
            pd.concat([runner._join_slice(f, exp) for f in fs], ignore_index=True), exp)
    assert whole == per_game
    # g2's second arm is missing 10 pipelines, so fewer of its stages join.
    assert per_game[1]["stages_all_arms"] < per_game[0]["stages_all_arms"]
