"""Iteration sets must reproduce every distinct executable, within a budget, reproducibly.

A cover that misses a signature silently drops data from every iteration batch;
a non-deterministic sample makes two batches incomparable.
"""
import pandas as pd
import pytest
from test_fozgraph import BASE, graphics, h, write_foz

from experiment import iteration
from shader_extractor import fozgraph

HEAD = ["Database", "Pipeline type", "Pipeline hash", "PSO duration (ns)", "Executable name",
        "Hash", "VGPRs"]


def raw(tmp_path, rows):
    path = tmp_path / "_raw.g.stock.csv"
    pd.DataFrame(rows, columns=HEAD).to_csv(path, index=False)
    return path


def test_a_shared_code_hash_with_a_different_stage_is_its_own_signature(tmp_path):
    """slaythespire2: an empty shader's code hash is shared by fragment and compute."""
    path = raw(tmp_path, [
        ["db", "GRAPHICS", h(1), 1e9, "fragment", "777", "4"],
        ["db", "GRAPHICS", h(2), 1e9, "fragment", "777", "4"],     # pure repeat of h(1)
        ["db", "COMPUTE", h(3), 2e9, "compute", "777", "4"],       # same code hash, other stage
    ])
    chosen, stats, costs = iteration.cover(path)
    assert stats["signatures"] == 2 and len(chosen) == 2
    assert h(3) in chosen and costs[h(3)] == 2.0


def test_water_fill_caps_only_the_titles_that_do_not_fit():
    costs = {"small": 10, "mid": 30, "big": 1000}
    cap = iteration.water_fill(costs, 100)
    assert cap == 60                                   # 10 + 30 + 60 = 100
    assert sum(min(c, cap) for c in costs.values()) == 100
    assert iteration.water_fill(costs, 5000) == float("inf")


def test_the_sample_is_deterministic_and_respects_the_cap():
    chosen = [h(i) for i in range(100)]
    costs = dict.fromkeys(chosen, 1.0)
    a = iteration.sample(chosen, costs, 25)
    b = iteration.sample(list(reversed(chosen)), costs, 25)
    assert a == b and len(a) == 25
    assert iteration.sample(chosen, costs, 1000) == chosen


def test_whitelist_lists_the_cover_and_its_parents_without_payloads(tmp_path):
    foz = write_foz(tmp_path / "corpus.foz", [*BASE,
        (6, h(200), graphics(library=True)),
        (6, h(100), graphics(libraries=(200,), modules=())),
        (6, h(101), graphics())])
    out = tmp_path / "wl.foz"
    assert fozgraph.write_whitelist(foz, out, {h(100)}) == 2
    entries = list(fozgraph.iter_entries(out, set()))
    assert {k for _t, k, _p, _d in entries} == {h(100), h(200)}
    assert not any(has for _t, _k, has, _d in entries)
    assert iteration.whitelisted_pipelines(out) == {h(100), h(200)}
    with pytest.raises(fozgraph.FozGraphError):
        fozgraph.write_whitelist(foz, out, {h(999)})


def test_a_whitelist_for_a_rebuilt_corpus_is_not_used(tmp_path):
    corpus = write_foz(tmp_path / "corpus.foz", [*BASE, (6, h(100), graphics())])
    fozgraph.write_whitelist(corpus, tmp_path / iteration.WHITELIST_NAME, {h(100)})
    st = corpus.stat()
    (tmp_path / iteration.MANIFEST_NAME).write_text(
        f'{{"corpus_size": {st.st_size}, "corpus_mtime_ns": {st.st_mtime_ns}}}')
    assert iteration.whitelist_for(corpus) == tmp_path / iteration.WHITELIST_NAME
    write_foz(corpus, [*BASE, (6, h(100), graphics()), (6, h(101), graphics())])   # rebuilt
    assert iteration.whitelist_for(corpus) is None
