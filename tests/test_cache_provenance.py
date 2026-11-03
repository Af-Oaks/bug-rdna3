"""Which cache files prove local compilation (2026-10-07 correction).

The old rule called everything under steamapprun_* run-recorded. Steam puts its
downloaded precache in that directory too, and on this RDNA3 card the download
held D24 depth pipelines that nothing running here can create. A file wrongly
called local turns community data into "this machine compiled it".
"""
from pathlib import Path

import pytest

from shader_extractor import collect

SHADERCACHE = Path("/lib/steamapps/shadercache/553850/fozpipelinesv6")


@pytest.mark.parametrize("path,kind", [
    (SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/steamapp_pipeline_cache.foz",
     "run_recorded"),
    (SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/"
                   "steamapprun_pipeline_cache.a5429cd58dec10e8.1.foz", "run_recorded"),
    (SHADERCACHE / "steamapp_pipeline_cache.foz", "run_recorded"),
    (SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/steam_pipeline_cache.foz",
     "steam_precache"),
    (SHADERCACHE / "steam_pipeline_cache.foz", "steam_precache"),
    (SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/"
                   "steam_pipeline_cache_whitelist.foz", "whitelist"),
    (SHADERCACHE / "steam_pipeline_cache_whitelist.248.foz", "whitelist"),
])
def test_a_shadercache_file_is_classified_by_its_own_basename(path, kind):
    assert collect.classify(path) == kind


@pytest.mark.parametrize("src", [
    SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/steamapp_pipeline_cache.foz",
    SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/steam_pipeline_cache.foz",
    SHADERCACHE / "steamapprun_pipeline_cache.f8e37139bec012fd/"
                  "steamapprun_pipeline_cache.a5429cd58dec10e8.1.foz",
    SHADERCACHE / "steamapp_pipeline_cache.foz",
])
def test_archiving_keeps_the_class(src):
    """data/foz and snapshots store flat names; the class must survive them."""
    name = collect.flat_name(src, taken=set())
    assert collect.classify(Path(name)) == collect.classify(src)
    collided = collect.flat_name(src, taken={name})
    assert collect.classify(Path(collided)) == collect.classify(src)


def test_reindex_relabels_without_touching_the_merged_database(tmp_path, monkeypatch):
    from core import util
    from shader_extractor import corpus
    foz_root, root = tmp_path / "foz", tmp_path / "corpus"
    (foz_root / "g").mkdir(parents=True)
    names = {"steamapprun_pipeline_cache.aa__steam_pipeline_cache.foz": {"1", "2"},
             "steamapprun_pipeline_cache.aa__steamapp_pipeline_cache.foz": {"2"}}
    for name in names:
        (foz_root / "g" / name).write_bytes(b"x" * 10)
    monkeypatch.setattr(corpus, "list_hashes",
                        lambda src, tag: names[src.name] if tag == 6 else set())
    (root / "g").mkdir(parents=True)
    merged = root / "g" / "corpus.foz"
    merged.write_bytes(b"merged")
    util.write_json(root / "g" / "corpus.json", {
        "slug": "g", "sources": [{"name": n, "kind": "run_recorded", "size": 10} for n in names],
        "counts": {"graphics": {"run_recorded": 2}}, "run_recorded": {"graphics": ["1", "2"]}})
    change = corpus.reindex("g", root=root, foz_root=foz_root)
    assert change["graphics"] == (2, 1)
    assert corpus.provenance_lookup("g", root=root) == {"2": "run_recorded"}
    assert merged.read_bytes() == b"merged"


def test_reindex_refuses_when_sources_changed(tmp_path):
    from core import util
    from shader_extractor import corpus
    (tmp_path / "foz" / "g").mkdir(parents=True)
    (tmp_path / "foz" / "g" / "steam_pipeline_cache.foz").write_bytes(b"xx")
    (tmp_path / "corpus" / "g").mkdir(parents=True)
    util.write_json(tmp_path / "corpus" / "g" / "corpus.json",
                    {"slug": "g", "sources": [{"name": "steam_pipeline_cache.foz", "size": 1}]})
    with pytest.raises(corpus.CorpusError, match="changed"):
        corpus.reindex("g", root=tmp_path / "corpus", foz_root=tmp_path / "foz")
