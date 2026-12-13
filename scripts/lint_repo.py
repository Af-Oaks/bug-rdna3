#!/usr/bin/env python3
"""Repo rules that ruff cannot express, checked mechanically.

The shared .rules/ directory states the project constraints. Every one of them has been broken at least
once by someone who had read the prose, because prose rules require remembering
at exactly the moment you are thinking about something else. This turns the six
that are checkable into a command.

Run:  ./build/venv/bin/python scripts/lint_repo.py [--json]
Exit: 0 clean, 1 violations found.

Deliberately NOT checked here: anything ruff already does, and anything needing
a GPU. This is a static pass over `src/`, `config/`, `.rules/` and `docs/`.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    raise SystemExit("lint_repo.py: could not find the repo root")


ROOT = repo_root()
SRC = ROOT / "src"

# Modules allowed to own a rule. Everything else must go through them.
ENV_OWNERS = {"src/core/config.py", "src/launcher/arm.py"}
SUBPROCESS_OWNERS = {
    "src/core/provenance.py",     # run_recorded: the recorded path
    "src/core/toolchain.py",      # resolution / version probes
    "src/core/gpuguard.py",       # untrusted GPU work, out of process
    "src/shader_extractor/foz.py",  # run_tool: the fossilize CLIs
    "src/launcher/steam.py",      # steam -applaunch, /proc polling
    "src/benchmark/ledger.py",    # git rev of the compiler overlay
    "src/experiment/registry.py",  # git status of the experiment definition
    "src/experiment/results.py",  # git rev of the Mesa tree
    "src/experiment/lifecycle.py",  # tar --zstd: packing and verifying run archives
    "src/experiment/drive_backup.py",  # tar | zstd bundles, git bundle, rclone uploads
    "src/core/gputelemetry.py",   # the gpu_metrics sampler child, alive for a whole run
}
FOZ_GLOB_OWNERS = {"src/shader_extractor/foz.py", "src/shader_extractor/corpus.py",
                   "src/shader_extractor/collect.py", "src/shader_extractor/generator.py",
                   "src/cli.py"}
# Anchored so that PROSE about stubs -- cli.py's docstring explains that fifteen
# stub parsers were deleted -- is not itself flagged as a stub.
STUB_RE = re.compile(r"(#\s*(TODO|FIXME|XXX)\b|\braise\s+NotImplementedError\b|\.{3}\s*$)")


@dataclass
class Violation:
    rule: str
    file: str
    line: int
    message: str


def _rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def _py_files() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py") if "__pycache__" not in p.parts)


# ---------------------------------------------------------------------------
# rules
# ---------------------------------------------------------------------------


def rule_env_single_owner(out: list[Violation]) -> None:
    """Every Vulkan environment comes from config.profile_env().

    A caller that edits os.environ, or hand-builds an env dict for a subprocess,
    can silently drop `nocache` -- and an A/B where one side reused a warm
    pipeline cache is wrong in a way that looks right.
    """
    for path in _py_files():
        rel = _rel(path)
        if rel in ENV_OWNERS:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            # os.environ[...] = / os.environ.update(...) / setenv
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (isinstance(tgt, ast.Subscript) and isinstance(tgt.value, ast.Attribute)
                            and tgt.value.attr == "environ"):
                        out.append(Violation(
                            "env-single-owner", rel, node.lineno,
                            "assigns into os.environ; build the environment with "
                            "config.profile_env() instead"))
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("setdefault", "update", "pop")
                    and isinstance(node.func.value, ast.Attribute)
                    and node.func.value.attr == "environ"):
                out.append(Violation(
                    "env-single-owner", rel, node.lineno,
                    f"mutates os.environ via .{node.func.attr}(); "
                    "use config.profile_env()"))


def rule_subprocess_owners(out: list[Violation]) -> None:
    """Thesis-bound subprocesses go through provenance.run_recorded().

    The environment snapshot it records is the only machine-checkable record of
    which compiler produced a number. The project's first real result was typed
    as raw shell precisely because no command existed; this rule keeps the next
    one from being.
    """
    for path in _py_files():
        rel = _rel(path)
        if rel in SUBPROCESS_OWNERS:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (node.func.attr in ("run", "Popen", "check_output", "call", "check_call")
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "subprocess"):
                    out.append(Violation(
                        "subprocess-owner", rel, node.lineno,
                        f"subprocess.{node.func.attr} outside the owning modules; "
                        "use provenance.run_recorded() for anything measurable, "
                        "or foz.run_tool() for metadata reads"))


def rule_no_stubs(out: list[Violation]) -> None:
    """No stubs. Planned work lives in TODO.md, not in the code."""
    for path in _py_files():
        rel = _rel(path)
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if STUB_RE.search(line):
                out.append(Violation("no-stubs", rel, i,
                                     f"stub marker: {line.strip()[:90]}"))


def rule_errors_subclass_tccerror(out: list[Violation]) -> None:
    """Every user-facing error subclasses core.errors.TccError.

    cli.main() catches TccError once. The explicit tuple it replaced went stale
    twice, and two error types reached users as tracebacks.
    """
    for path in _py_files():
        rel = _rel(path)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not node.name.endswith("Error"):
                continue
            bases = {b.id if isinstance(b, ast.Name) else
                     (b.attr if isinstance(b, ast.Attribute) else "") for b in node.bases}
            if node.name == "TccError":
                continue  # the base class itself must inherit Exception
            if "Exception" in bases or "BaseException" in bases:
                out.append(Violation(
                    "tcc-error-base", rel, node.lineno,
                    f"{node.name} inherits Exception directly; user-facing errors must "
                    "subclass TccError or cli.main() will not format them"))


def rule_no_dead_config_keys(out: list[Violation]) -> None:
    """A config key nothing reads is worse than dead code: it looks like a control."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in _py_files())
    for toml_path in sorted((ROOT / "config").rglob("*.toml")):
        with toml_path.open("rb") as fh:
            raw = tomllib.load(fh)

        def walk(d: dict, prefix: str = "") -> list[str]:
            keys: list[str] = []
            for k, v in d.items():
                # [env] blocks are pass-through: profile_env() does
                # `env.update(profile.env)` without naming the variables, so an
                # ACO_DEBUG key IS consumed even though no source line says so.
                if k == "env":
                    continue
                keys.append(k)
                if isinstance(v, dict):
                    keys += walk(v, f"{prefix}{k}.")
            return keys

        # Section names and per-experiment/profile free text are not "controls".
        skip = {"profile", "game", "benchmark", "foz", "env", "scenes", "paths",
                "defaults", "experiment", "acceptance", "bite", "note", "notes",
                "instructions", "criteria", "hypothesis", "falsified_if", "title"}
        for key in walk(raw):
            if key in skip:
                continue
            if not re.search(rf"\b{re.escape(key)}\b", text):
                out.append(Violation(
                    "dead-config-key", _rel(toml_path), 0,
                    f"key {key!r} is read nowhere in src/; delete it or wire it up"))


def rule_foz_selection_single_owner(out: list[Violation]) -> None:
    """Which .foz a command analyses has one owner: resolve_foz().

    Two functions once answered this independently and one picked the newest
    file, so the same session could be analysed against different databases by
    two commands.
    """
    pattern = re.compile(r"""glob\(\s*["'][^"']*\.foz["']""")
    for path in _py_files():
        rel = _rel(path)
        if rel in FOZ_GLOB_OWNERS:
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                out.append(Violation("foz-single-owner", rel, i,
                                     "globs for .foz directly; go through foz.resolve_foz()"))


def rule_context_md_present(out: list[Violation]) -> None:
    """Every folder under src/ carries a CONTEXT.md."""
    for d in sorted(p for p in SRC.rglob("*") if p.is_dir() and "__pycache__" not in p.parts):
        if not any(f.suffix == ".py" or f.suffix == ".json" for f in d.iterdir() if f.is_file()):
            continue
        if not (d / "CONTEXT.md").is_file():
            out.append(Violation("context-md", _rel(d), 0,
                                 "package has no CONTEXT.md (REPOCONTEXT folder protocol)"))


def rule_no_attic_citations(out: list[Violation]) -> None:
    """Archive links are for preservation/history navigation, not live evidence."""
    attic = (ROOT / "docs/attic").resolve()
    paths = [*(ROOT / "docs").rglob("*.md"), *(ROOT / ".rules").rglob("*.md")]
    for path in sorted(paths):
        if path.resolve().is_relative_to(attic):
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for target in re.findall(r"\]\(([^)]+)\)", line):
                base = target.split("#", 1)[0]
                if ":" in base or not base:
                    continue
                if not (path.parent / base).resolve().is_relative_to(attic):
                    continue
                if any(w in line.lower() for w in (
                    "do not cite", "retired", "audit", "attic/readme", "disproven",
                    "wrong", "preserv", "archive navigation", "historical", "superseded",
                )):
                    continue
                out.append(Violation("attic-citation", _rel(path), i,
                                     "archive link needs explicit history/preservation context"))


def rule_shared_rules(out: list[Violation]) -> None:
    """One bounded rule source must survive a clean checkout for all agents."""
    directory = ROOT / ".rules"
    required = ["README.md", "PROJECT.md", "WORKFLOW.md", "METHODOLOGY.md",
                "METRICS.md", "COLLABORATION.md", "REPORTING.md", "TERMINAL.md"]
    for name in required:
        if not (directory / name).is_file():
            out.append(Violation("shared-rules", f".rules/{name}", 0, "missing shared rule file"))
    lines = 0
    for path in directory.rglob("*"):
        if path.is_symlink():
            out.append(Violation("shared-rules", _rel(path), 0,
                                 "canonical rules must be real files, not external aliases"))
        elif path.is_file():
            try:
                lines += len(path.read_text(encoding="utf-8").splitlines())
            except UnicodeDecodeError:
                out.append(Violation("shared-rules", _rel(path), 0,
                                     "rule directory must contain reviewable text only"))
    if lines > 1500:
        out.append(Violation("shared-rules", ".rules", 0, f"{lines} lines exceeds 1500"))
    for entry in ("AGENTS.md", "CLAUDE.md", "REPOCONTEXT.md"):
        path = ROOT / entry
        if not path.is_file() or ".rules/README.md" not in path.read_text():
            out.append(Violation("shared-rules", entry, 0, "must route to .rules/README.md"))
    old = ["WORKFLOW.md", "METHODOLOGY.md", "METRICS.md", "METRICS_RESEARCH.md",
           "AGENT_FINDINGS_TEMPLATE.md", "AGENT_RESEARCH_PLANS.md",
           "PARALLEL_RESEARCH.md", "AGENT_LAUNCH_PROMPTS.md"]
    for name in old:
        if (ROOT / "docs" / name).exists():
            out.append(Violation("shared-rules", f"docs/{name}", 0,
                                 "procedure belongs in .rules; preserve the old file in attic"))
    for name in ("increment", "claim-audit", "bench-deterministic", "run-experiment",
                 "profile-audit", "context-sync", "foz-capture", "preproject-build",
                 "tcc-writing-ptbr", "local-ai-swarm"):
        canonical = directory / "skills" / name / "SKILL.md"
        if not canonical.is_file():
            out.append(Violation("shared-rules", _rel(canonical), 0, "missing research skill"))
        for agent in (".agents", ".claude"):
            alias = ROOT / agent / "skills" / name
            if not alias.is_symlink() or (alias / "SKILL.md").resolve() != canonical.resolve():
                out.append(Violation("shared-rules", _rel(alias), 0,
                                     "research skill must resolve to the shared canonical source"))


def rule_profiles_declare_bite(out: list[Violation]) -> None:
    """A profile used as an experiment arm must carry a [bite] assertion.

    Reported as a warning-level rule: unaudited profiles are allowed to exist,
    they just may not silently become evidence.
    """
    exp_dir = ROOT / "config" / "experiments"
    if not exp_dir.is_dir():
        return
    for exp_path in sorted(exp_dir.glob("*.toml")):
        with exp_path.open("rb") as fh:
            raw = tomllib.load(fh)
        e = raw.get("experiment", {})
        control = e.get("control")
        for arm in e.get("arms", []):
            if arm == control:
                continue
            prof = ROOT / "config" / "profiles" / f"{arm}.toml"
            if not prof.is_file():
                out.append(Violation("arm-profile-missing", _rel(exp_path), 0,
                                     f"arm {arm!r} has no profile"))
                continue
            with prof.open("rb") as fh:
                if "bite" not in tomllib.load(fh):
                    out.append(Violation(
                        "arm-unaudited", _rel(prof), 0,
                        f"used as an arm of {e.get('id', exp_path.stem)} but declares no "
                        "[bite] block; a null result from it would mean nothing"))


RULES = [
    rule_env_single_owner,
    rule_subprocess_owners,
    rule_no_stubs,
    rule_errors_subclass_tccerror,
    rule_no_dead_config_keys,
    rule_foz_selection_single_owner,
    rule_context_md_present,
    rule_no_attic_citations,
    rule_profiles_declare_bite,
    rule_shared_rules,
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--rule", action="append", default=None,
                    choices=[r.__name__.removeprefix("rule_").replace("_", "-") for r in RULES],
                    help="run only these rules (repeatable)")
    args = ap.parse_args()

    out: list[Violation] = []
    for rule in RULES:
        name = rule.__name__.removeprefix("rule_").replace("_", "-")
        if args.rule and name not in args.rule:
            continue
        rule(out)

    if args.json:
        print(json.dumps([asdict(v) for v in out], indent=2))
    elif not out:
        print("lint_repo: clean")
    else:
        by_rule: dict[str, list[Violation]] = {}
        for v in out:
            by_rule.setdefault(v.rule, []).append(v)
        for rule_name, items in sorted(by_rule.items()):
            print(f"\n{rule_name}  ({len(items)})")
            for v in items:
                loc = f"{v.file}:{v.line}" if v.line else v.file
                print(f"  {loc}\n    {v.message}")
        print(f"\n{len(out)} violation(s)")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
