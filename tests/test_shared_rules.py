"""Shared rules must stay bounded and resolvable, not silently become optional."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def load_linter():
    path = Path(__file__).resolve().parents[1] / "scripts/lint_repo.py"
    spec = importlib.util.spec_from_file_location("research_rules_linter", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_budget_counts_every_file_including_blank_lines(tmp_path, monkeypatch):
    lint = load_linter()
    monkeypatch.setattr(lint, "ROOT", tmp_path)
    rules = tmp_path / ".rules"
    rules.mkdir()
    (rules / "extra.txt").write_text("\n" * 1501)
    out = []
    lint.rule_shared_rules(out)
    assert any("1501 lines" in issue.message for issue in out)


def test_broken_agent_alias_is_rejected(tmp_path, monkeypatch):
    lint = load_linter()
    monkeypatch.setattr(lint, "ROOT", tmp_path)
    alias = tmp_path / ".agents/skills/increment"
    alias.parent.mkdir(parents=True)
    alias.symlink_to(tmp_path / "missing")
    out = []
    lint.rule_shared_rules(out)
    assert any(issue.file == ".agents/skills/increment" for issue in out)


def test_nested_attic_citation_requires_history_context(tmp_path, monkeypatch):
    lint = load_linter()
    monkeypatch.setattr(lint, "ROOT", tmp_path)
    doc = tmp_path / "docs/findings/plan/FINDINGS.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("Measured gain [evidence](../../attic/day/old.md).\n"
                   "Preserved history [original](../../attic/day/old.md).\n")
    out = []
    lint.rule_no_attic_citations(out)
    assert [(issue.file, issue.line) for issue in out] == [("docs/findings/plan/FINDINGS.md", 1)]


def test_unknown_rule_cannot_report_clean(monkeypatch):
    import pytest

    lint = load_linter()
    monkeypatch.setattr(sys, "argv", ["lint_repo.py", "--rule", "not-a-real-check"])
    with pytest.raises(SystemExit) as error:
        lint.main()
    assert error.value.code == 2
