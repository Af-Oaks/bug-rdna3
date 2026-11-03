"""The D24 remap proof must be able to fail.

A pass requires every D24 member to compile to its D32 twin's statistics with the
remap on, and no D24 member to compile with it off (a binary that remaps without
being asked would otherwise slip through).
"""
import pandas as pd
from test_fozgraph import BASE, D24S8, D32S8, graphics, h, write_foz

from shader_extractor import remap_check

COLS = ["Pipeline hash", "Executable name", "VGPRs", "VOPD", "PSO duration (ns)"]


def stats(rows):
    return pd.DataFrame(rows, columns=COLS)


def test_twins_are_pipelines_identical_but_for_the_depth_format(tmp_path):
    foz = write_foz(tmp_path / "corpus.foz", [*BASE,
        (6, h(100), graphics(depth=D24S8)), (6, h(101), graphics(depth=D32S8)),
        (6, h(102), graphics(depth=D24S8, layout=2)),            # no twin: layout differs
        (6, h(200), graphics(library=True, depth=D24S8, modules=())),   # no shaders
        (6, h(201), graphics(library=True, depth=D32S8, modules=()))])
    assert remap_check.twin_pairs(foz) == [(h(100), h(101))]


def test_identical_twins_pass_and_timings_are_ignored():
    pairs = [(h(1), h(2))]
    off = stats([[h(2), "fragment", "24", "3", "900"]])
    on = stats([[h(1), "fragment", "24", "3", "100"], [h(2), "fragment", "24", "3", "900"]])
    verdict = remap_check.compare(pairs, off, on)
    assert verdict["passed"] and verdict["identical"] == 1
    assert "PSO duration (ns)" not in verdict["compared_columns"]


def test_a_statistic_that_differs_fails():
    pairs = [(h(1), h(2))]
    off = stats([[h(2), "fragment", "24", "3", "0"]])
    on = stats([[h(1), "fragment", "28", "3", "0"], [h(2), "fragment", "24", "3", "0"]])
    verdict = remap_check.compare(pairs, off, on)
    assert not verdict["passed"] and verdict["different"] == [h(1)]


def test_a_d24_member_compiled_without_the_remap_fails():
    pairs = [(h(1), h(2))]
    both = stats([[h(1), "fragment", "24", "3", "0"], [h(2), "fragment", "24", "3", "0"]])
    verdict = remap_check.compare(pairs, both, both)
    assert not verdict["passed"] and verdict["remap_off_d24_rows"] == [h(1)]


def test_a_missing_d24_member_fails_rather_than_matching_nothing():
    pairs = [(h(1), h(2))]
    off = stats([[h(2), "fragment", "24", "3", "0"]])
    verdict = remap_check.compare(pairs, off, off)
    assert not verdict["passed"]
