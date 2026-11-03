"""Review-label parsers (uplift dissection, UD-001): every number in the ledger's
label tables comes from these two readers, so a misread card or a flipped ratio
would silently relabel a game.

The Phoronix reader must pair each card with its own value (axis ticks and "SE"
lines come first), orient "fewer is better" charts so > 1 still means the RX
7800 XT is faster, and keep the RX 6800 apart from the RX 6800 XT. The
ComputerBase reader must take exact `data-value`s per chart group and skip
charts without the RX 7800 XT or an RDNA2 reference.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_tool", ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def svg(units, labels, values):
    texts = ["OpenBenchmarking.org", units, "Shadow of the Tomb Raider", "Resolution: 1920 x 1080",
             *labels, "0", "60", "120", "180", "240", *[f"SE +/- 0.{i}, N = 3" for i in range(len(labels))],
             *values]
    return "<svg>" + "".join(f"<text x='1'>{t}</text>" for t in texts) + "</svg>"


def test_phoronix_pairs_each_card_with_its_own_value():
    p = load("phoronix_uplift_labels")
    row = p.chart_rows(svg("Frames Per Second, More Is Better",
                           ["RX 6800 XT", "RX 7800 XT", "RTX 3080", "RX 6800"],
                           ["239.9", "225.1", "215.8", "207.9"]))
    assert row["rx7800xt"] == 225.1 and row["rx6800"] == 207.9 and row["rx6800xt"] == 239.9
    assert row["ratio_over_rx6800"] == pytest.approx(225.1 / 207.9, abs=1e-4)
    assert row["rx6900xt"] is None and row["ratio_over_rx6900xt"] is None


def test_phoronix_fewer_is_better_keeps_faster_above_one():
    p = load("phoronix_uplift_labels")
    row = p.chart_rows(svg("Milliseconds, Fewer Is Better", ["RX 7800 XT", "RX 6800"], ["8.0", "10.0"]))
    assert row["ratio_over_rx6800"] == 1.25


def test_phoronix_skips_charts_without_both_generations():
    p = load("phoronix_uplift_labels")
    assert p.chart_rows(svg("Frames Per Second, More Is Better", ["RTX 3080", "RX 6800"], ["1", "2"])) is None


def cb_chart(title, header, rows):
    body = "".join(f'<li class="chart__row"> <div class="chart__item"> {card} </div> <div class="chart__value">'
                   f'<div class="chart__bar" style="width:50%"><div class="chart__label" data-value="{v}">x</div>'
                   f'</div></div></li>' for card, v in rows)
    return (f'<div class="chart chart--bar js-chart" data-title="{title}"><ul class="chart__groups">'
            f'<li class="chart__group"><div class="chart__group-header">{header}</div>'
            f'<ul class="chart__group-body">{body}</ul></li></ul></div>')


def test_computerbase_reads_exact_values_per_chart(monkeypatch):
    cb = load("computerbase_uplift_labels")
    page = (cb_chart("Helldivers 2 – 2.560 × 1.440", "FPS, Durchschnitt:",
                     [("Nvidia GeForce RTX 4070", "126.6"), ("AMD Radeon RX 7800 XT", "93.7"),
                      ("AMD Radeon RX 6800 XT", "80.7")])
            + cb_chart("No RDNA2 here", "FPS, Durchschnitt:", [("AMD Radeon RX 7800 XT", "50")]))

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return page.encode()

    monkeypatch.setattr(cb.urllib.request, "urlopen", lambda *a, **k: Response())
    rows = cb.article("https://example.invalid/a")
    assert len(rows) == 1
    r = rows[0]
    assert r["chart"] == "Helldivers 2 – 2.560 × 1.440" and r["rx7800xt"] == 93.7 and r["rx6800xt"] == 80.7
    assert r["ratio_over_rx6800xt"] == round(93.7 / 80.7, 4) and r["rx6800"] is None


def test_gamegpu_pairs_native_cards_per_resolution(monkeypatch):
    gg = load("gamegpu_uplift_labels")
    page = ("<script>var articleGameId = 42;</script><div class=\"hwch-title_gpu\"><strong>Game benchmarks GPU</strong>"
            "<li onclick=\"setActiveQuality(7, 'gpu');updateGpuData(undefined,7);\">Ultra</li>")
    data = {"resList": [{"id": 9, "name": "2560x1440"}, {"id": 2, "name": "1920x1080"}],
            "gpuList": [{"id": 1, "name": "Radeon RX 7800 XT 16 GB"}, {"id": 2, "name": "Radeon RX 6800 16 GB"},
                        {"id": 3, "name": "Radeon RX 6800 16 GB + FSRQ"}],
            "testList": [{"resId": 9, "gpuId": 1, "minFps": 80, "maxFps": 96},
                         {"resId": 9, "gpuId": 2, "minFps": 70, "maxFps": 80},
                         {"resId": 9, "gpuId": 3, "minFps": 99, "maxFps": 120},
                         {"resId": 2, "gpuId": 3, "minFps": 99, "maxFps": 150}]}
    calls = []

    def fake_fetch(url, data_=None):
        calls.append(data_)
        return page.encode() if data_ is None else json.dumps(data).encode()

    monkeypatch.setattr(gg, "fetch", lambda url, data=None: fake_fetch(url, data))
    rows = gg.article("https://example.invalid/g")
    assert calls[1]["gameid"] == "42" and calls[1]["qualityid"] == "7"
    assert len(rows) == 1                      # 1080p has no native pair
    r = rows[0]
    assert r["resolution"] == "2560x1440" and r["quality"] == "Ultra"
    assert r["rx6800_avg"] == 80 and r["ratio_over_rx6800"] == 1.2   # upscaled entry ignored
