"""CPU regression tests for scripts/lint_tcc_ptbr.py."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


def load():
    path = Path(__file__).resolve().parents[1] / "scripts/lint_tcc_ptbr.py"
    spec = importlib.util.spec_from_file_location("lint_tcc_ptbr_tool", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_catches_ptbr_typos_review_macros_2nd_person_and_clarity_warnings(tmp_path):
    tool = load()
    if tool.find_dict("pt_BR") is None:
        pytest.skip("pt_BR Hunspell dictionary unavailable")

    tex = tmp_path / "01-intro.tex"
    tex.write_text(
        "\\section{Introdução}\n"
        "O ganho médio foi medido sobre a mesma placa \\andrei{RX 6950 XT}.\n"
        "A capacidade só aparece quando o código aproveitas destas técnicas e quando ela é o gargalo.\n"
        "Os números obtidos em avalições independentes de de jogos mostram diferença entre elas.\n"
        "A diferença não mede perda de algum componente.\n",
        encoding="utf-8",
    )

    issues = tool.run_lint([tex])
    rules = {(i.severity, i.rule, i.token.strip()) for i in issues}

    assert ("error", "unresolved-review-macro", "\\andrei{") in rules
    assert ("error", "second-person-verb", "aproveitas") in rules
    assert ("error", "spelling-ptbr", "avalições") in rules
    assert ("error", "duplicate-word", "de de") in rules
    assert any(i.severity == "warning" and i.rule == "implicit-comparator" for i in issues)
    assert any(i.severity == "warning" and i.rule == "implicit-pronoun" for i in issues)
    assert any(i.severity == "warning" and i.rule == "vague-noun" for i in issues)

    spell_hit = next(i for i in issues if i.rule == "spelling-ptbr" and i.token == "avalições")
    assert "avaliações" in spell_hit.suggestions


def test_accepts_clean_portuguese_latex_and_abnt_emph_loanwords(tmp_path):
    tool = load()
    if tool.find_dict("pt_BR") is None:
        pytest.skip("pt_BR Hunspell dictionary unavailable")

    tex = tmp_path / "clean.tex"
    tex.write_text(
        "\\documentclass{article}\n"
        "\\newcommand{\\termo}[2]{\\textbf{#2}}\n"
        "\\begin{document}\n"
        "\\section{Introdução}\n"
        "A avaliação da TechSpot mediu ganho médio da RX~7900~XTX em relação à placa RX~6950~XT~\\cite{walton}.\n"
        "A capacidade de pico só se converte em desempenho quando o código gerado aproveita estas novas funcionalidades\n"
        "e quando a capacidade aritmética (FP32) é o gargalo.\n"
        "Um \\termo{pipeline}{\\emph{pipeline}} de \\emph{shaders} mede o tempo por \\emph{draw}.\n"
        "\\begin{lstlisting}\n"
        "v_dual_add_f32 v4, v4, v6 :: v_dual_add_f32 v5, v5, v7\n"
        "\\end{lstlisting}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    issues = tool.run_lint([tex])
    assert issues == []


def test_catches_commented_out_appendices_when_referenced(tmp_path):
    tool = load()
    if tool.find_dict("pt_BR") is None:
        pytest.skip("pt_BR Hunspell dictionary unavailable")

    (tmp_path / "main.tex").write_text(
        "\\begin{document}\n"
        "\\include{01-introducao}\n"
        "% \\include{08-apendices}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    (tmp_path / "01-introducao.tex").write_text(
        "A cadeia é detalhada no Apêndice~\\ref{ap:cadeia}.\n",
        encoding="utf-8",
    )
    (tmp_path / "08-apendices.tex").write_text(
        "\\chapter{Cadeia}\\label{ap:cadeia}\n",
        encoding="utf-8",
    )

    issues = tool.run_lint([tmp_path])
    assert any(i.severity == "error" and i.rule == "dangling-appendix-ref" for i in issues)
