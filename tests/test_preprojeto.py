"""CPU regressions for proposal revision discovery, allocation and artifact validation."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def load():
    path = Path(__file__).resolve().parents[1] / "scripts/preprojeto.py"
    spec = importlib.util.spec_from_file_location("preprojeto_tool", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def fake_run(pages="4", text="clean body", log=None):
    def run(cmd, **kwargs):
        if cmd[0] == "pdfinfo":
            return SimpleNamespace(stdout=f"Title: x\nPages:          {pages}\n", returncode=0)
        if cmd[0] == "pdftotext":
            return SimpleNamespace(stdout=text, returncode=0)
        return SimpleNamespace(stdout="", stderr="", returncode=0)
    return run


def test_discovery_orders_numerically_and_next_is_highest_plus_one(tmp_path):
    tool = load()
    assert tool.next_revision(tmp_path) == 1
    for n in (10, 2, 5):
        (tmp_path / f"PRE_PROJETO_v{n}.tex").write_text("x")
    (tmp_path / "PRE_PROJETO_draft.tex").write_text("ignored")
    assert [n for n, _ in tool.discover(tmp_path)] == [2, 5, 10]
    assert tool.next_revision(tmp_path) == 11


def test_new_copies_highest_and_allocates_sequentially(tmp_path):
    tool = load()
    (tmp_path / "PRE_PROJETO_v5.tex").write_text("v5 body")
    first = tool.create_next(tmp_path)
    assert first.name == "PRE_PROJETO_v6.tex" and first.read_text() == "v5 body"
    second = tool.create_next(tmp_path)
    assert second.name == "PRE_PROJETO_v7.tex" and second.read_text() == "v5 body"
    assert (tmp_path / "PRE_PROJETO_v5.tex").read_text() == "v5 body"   # source untouched
    with pytest.raises(SystemExit, match="nothing to copy"):
        tool.create_next(tmp_path / "empty")


def test_validation_fails_on_unresolved_marks_and_undefined_references(tmp_path):
    tool = load()
    (tmp_path / "PRE_PROJETO_v6.tex").write_text("src")
    (tmp_path / "PRE_PROJETO_v6.pdf").write_bytes(b"%PDF")
    (tmp_path / "PRE_PROJETO_v6.log").write_text(
        "LaTeX Warning: Reference `fig:x' on page 2 undefined on input line 40.\n"
        "Overfull \\hbox (3pt too wide)\n")
    result = tool.validate(6, tmp_path, run=fake_run(text="see Figure ?? here"))
    assert result["status"] == "failed"
    assert result["unresolved_marks"] == 1 and result["overfull_boxes"] == 1
    assert any("undefined" in p for p in result["problems"])
    assert set(result["sha256"]) == {"tex", "pdf"}


def test_validation_passes_a_clean_build_and_records_hashes(tmp_path):
    tool = load()
    (tmp_path / "PRE_PROJETO_v6.tex").write_text("src")
    (tmp_path / "PRE_PROJETO_v6.pdf").write_bytes(b"%PDF")
    (tmp_path / "PRE_PROJETO_v6.log").write_text("Output written on PRE_PROJETO_v6.pdf (4 pages).\n")
    result = tool.validate(6, tmp_path, run=fake_run())
    assert result["status"] == "ok" and result["pages"] == 4
    out = tool.record(result, tmp_path)
    assert out.name == "PRE_PROJETO_v6.validation.json" and '"status": "ok"' in out.read_text()


def test_missing_pdf_is_failed_not_crashed(tmp_path):
    tool = load()
    (tmp_path / "PRE_PROJETO_v6.tex").write_text("src")
    result = tool.validate(6, tmp_path, run=fake_run())
    assert result["status"] == "failed" and result["problems"] == ["pdf missing"]


def test_tcc1_prefix_discovery_and_allocation(tmp_path):
    tool = load()
    (tmp_path / "TCC1_v1.tex").write_text("v1 tcc1")
    assert [n for n, _ in tool.discover(tmp_path, prefix="TCC1_v")] == [1]
    nxt = tool.create_next(tmp_path, prefix="TCC1_v")
    assert nxt.name == "TCC1_v2.tex" and nxt.read_text() == "v1 tcc1"


def test_folder_revisions_discover_copy_and_validate(tmp_path):
    tool = load()
    v6 = tmp_path / "TCC1_v6"
    v6.mkdir()
    (v6 / "TCC1_v6.tex").write_text("v6 body")
    v7 = tmp_path / "TCC1_v7"
    v7.mkdir()
    (v7 / "main.tex").write_text("main v7")
    (v7 / "01-intro.tex").write_text("intro v7")
    (v7 / "references.bib").write_text("@misc{a}")
    (v7 / "main.aux").write_text("ignored build artifact")

    assert [(n, p.relative_to(tmp_path).as_posix()) for n, p in tool.discover(tmp_path, prefix="TCC1_v")] == [
        (6, "TCC1_v6/TCC1_v6.tex"),
        (7, "TCC1_v7/main.tex"),
    ]
    nxt = tool.create_next(tmp_path, prefix="TCC1_v")
    assert nxt == tmp_path / "TCC1_v8" / "main.tex"
    assert nxt.read_text() == "main v7"
    assert (tmp_path / "TCC1_v8" / "01-intro.tex").read_text() == "intro v7"
    assert (tmp_path / "TCC1_v8" / "references.bib").read_text() == "@misc{a}"
    assert not (tmp_path / "TCC1_v8" / "main.aux").exists()

    (tmp_path / "TCC1_v8" / "main.pdf").write_bytes(b"%PDF")
    (tmp_path / "TCC1_v8" / "main.log").write_text("Output written on main.pdf (24 pages).\n")
    result = tool.validate(8, tmp_path, run=fake_run(pages="24"), prefix="TCC1_v")
    assert result["status"] == "ok" and result["pages"] == 24
    out = tool.record(result, tmp_path, prefix="TCC1_v")
    assert out == tmp_path / "TCC1_v8" / "TCC1_v8.validation.json"
