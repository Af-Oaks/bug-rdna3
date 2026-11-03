"""CPU regressions for ATV2 (Metodologia de Pesquisa AA01) revision discovery, allocation and artifact validation."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def load():
    path = Path(__file__).resolve().parents[1] / "scripts/atv2.py"
    spec = importlib.util.spec_from_file_location("atv2_tool", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def fake_run(pages="6", text="clean body", log=None):
    def run(cmd, **kwargs):
        if cmd[0] == "pdfinfo":
            return SimpleNamespace(stdout=f"Title: x\nPages:          {pages}\n", returncode=0)
        if cmd[0] == "pdftotext":
            return SimpleNamespace(stdout=text, returncode=0)
        return SimpleNamespace(stdout="", stderr="", returncode=0)
    return run


def test_atv2_discovery_orders_numerically_and_next_is_highest_plus_one(tmp_path):
    tool = load()
    assert tool.next_revision(tmp_path) == 1
    for n in (10, 2, 5):
        (tmp_path / f"ATV2_v{n}.tex").write_text("x")
    (tmp_path / "ATV2_draft.tex").write_text("ignored")
    assert [n for n, _ in tool.discover(tmp_path)] == [2, 5, 10]
    assert tool.next_revision(tmp_path) == 11


def test_atv2_new_copies_highest_and_allocates_sequentially(tmp_path):
    tool = load()
    (tmp_path / "ATV2_v1.tex").write_text("v1 body")
    first = tool.create_next(tmp_path)
    assert first.name == "ATV2_v2.tex" and first.read_text() == "v1 body"
    second = tool.create_next(tmp_path)
    assert second.name == "ATV2_v3.tex" and second.read_text() == "v1 body"
    assert (tmp_path / "ATV2_v1.tex").read_text() == "v1 body"
    with pytest.raises(SystemExit, match="nothing to copy"):
        tool.create_next(tmp_path / "empty")


def test_atv2_validation_fails_on_unresolved_marks_and_undefined_references(tmp_path):
    tool = load()
    (tmp_path / "ATV2_v2.tex").write_text("src")
    (tmp_path / "ATV2_v2.pdf").write_bytes(b"%PDF")
    (tmp_path / "ATV2_v2.log").write_text(
        "LaTeX Warning: Reference `fig:x' on page 2 undefined on input line 40.\n"
        "Overfull \\hbox (3pt too wide)\n")
    result = tool.validate(2, tmp_path, run=fake_run(text="see Figure ?? here"))
    assert result["status"] == "failed"
    assert result["unresolved_marks"] == 1 and result["overfull_boxes"] == 1
    assert any("undefined" in p for p in result["problems"])
    assert set(result["sha256"]) == {"tex", "pdf"}


def test_atv2_validation_passes_a_clean_build_and_records_hashes(tmp_path):
    tool = load()
    (tmp_path / "ATV2_v2.tex").write_text("src")
    (tmp_path / "ATV2_v2.pdf").write_bytes(b"%PDF")
    (tmp_path / "ATV2_v2.log").write_text("Output written on ATV2_v2.pdf (6 pages).\n")
    result = tool.validate(2, tmp_path, run=fake_run())
    assert result["status"] == "ok" and result["pages"] == 6
    out = tool.record(result, tmp_path)
    assert out.name == "ATV2_v2.validation.json" and '"status": "ok"' in out.read_text()


def test_atv2_missing_pdf_is_failed_not_crashed(tmp_path):
    tool = load()
    (tmp_path / "ATV2_v2.tex").write_text("src")
    result = tool.validate(2, tmp_path, run=fake_run())
    assert result["status"] == "failed" and result["problems"] == ["pdf missing"]
