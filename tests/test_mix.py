"""The instruction mix must be ratios of sums, and the two weightings must differ as defined."""
import pandas as pd

from analysis import mix

ROW = {"pipeline_type": "GRAPHICS", "subgroup_size": 64, "vgprs": 24, "sgprs": 40,
       "spilled_vgprs": 0, "spilled_sgprs": 0, "code_size": 100, "lds": 0, "scratch": 0,
       "max_waves": 16, "copies": 0, "branches": 0, "latency": 10, "inverse_throughput": 5,
       "salu": 0, "smem": 0, "vopd": 0}


def table(tmp_path, rows):
    path = tmp_path / "stats.g.stock.csv"
    pd.DataFrame([{**ROW, **r} for r in rows]).to_csv(path, index=False)
    return path


def test_shares_are_ratios_of_sums_and_distinct_collapses_repeats(tmp_path):
    path = table(tmp_path, [
        {"pipeline_hash": "a", "stage": "fragment", "instructions": 100, "valu": 80, "vmem": 10},
        {"pipeline_hash": "b", "stage": "fragment", "instructions": 100, "valu": 80, "vmem": 10},
        {"pipeline_hash": "c", "stage": "vertex", "instructions": 200, "valu": 20, "vmem": 100,
         "max_waves": 4, "spilled_vgprs": 3},
    ])
    m = mix.title_mix(path, "g").set_index(["scope", "weighting"])
    prev, dist = m.loc[("all", "prevalence")], m.loc[("all", "distinct")]
    assert prev["executables"] == 3 and dist["executables"] == 2
    assert prev["valu_share"] == (80 + 80 + 20) / 400
    assert dist["valu_share"] == (80 + 20) / 300
    assert prev["occupancy_limited"] == 1 / 3 and prev["spill_executables"] == 1 / 3
    assert m.loc[("fragment", "prevalence")]["vmem_share"] == 0.1


def test_contrast_reports_group_means_and_ratio():
    mx = pd.DataFrame([
        {"game": "lo", "scope": "all", "weighting": "prevalence", "executables": 1, "valu_share": 0.3},
        {"game": "hi", "scope": "all", "weighting": "prevalence", "executables": 1, "valu_share": 0.6},
    ])
    c = mix.contrast(mx, ["lo"], ["hi"])
    assert c.loc["valu_share", "low_over_high"] == 0.5


def test_wave32_effect_pairs_executables_and_measures_the_cost(tmp_path):
    a = tmp_path / "stats.g.stock.csv"
    b = tmp_path / "stats.g.stock-wave32.csv"
    pd.DataFrame([{**ROW, "pipeline_hash": "p", "stage": "fragment", "instructions": 100, "valu": 80,
                   "vmem": 0, "vgprs": 24}]).to_csv(a, index=False)
    pd.DataFrame([{**ROW, "pipeline_hash": "p", "stage": "fragment", "instructions": 90, "valu": 70,
                   "vmem": 0, "vgprs": 36, "subgroup_size": 32, "vopd": 10, "max_waves": 12}]).to_csv(b, index=False)
    e = mix.wave32_effect(a, b, "g")
    assert e["joined"] == 1 and e["moved_64_to_32"] == 1.0
    assert e["vopd_per_100_instr_b"] == 100 * 10 / 90
    assert e["vgpr_delta_mean"] == 12 and e["max_waves_down_executables"] == 1.0
    assert abs(e["instructions_change"] + 0.1) < 1e-12
