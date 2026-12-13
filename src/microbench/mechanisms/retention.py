"""Retention of mechanisms run directories (`data/microbench/mechanisms/runs`), 2026-11-05.

User decision 2026-11-05 (disk under the 20 GB floor before the Phase 1 batteries): keep only the
latest runs of each microbenchmark at its current version; the rest may be deleted. Summaries,
reports, plans and integrity audits are never touched — only bulk run directories.

Rules, in order, for one run directory:

* a quiet-battery directory (`q<label>_<unit>_...`) is kept when `<label>` is the newest battery
  that measured `<unit>` with its required valid runs (newest planned battery when none measured
  it); otherwise it is deleted as superseded. Battery-level directories (rehearsal, preroll) of a
  label are kept while the label is current for any of its units;
* any other directory (explorations, suites, static sweeps) is kept when an audit, analysis,
  battery integrity report or document names it, or when it belongs to an exploration of a ladder
  that no quiet battery has measured; otherwise it is deleted;
* a directory either rule would delete is kept when a tool builds its name in code (a literal or
  the literal head of a format string in `scripts/` or `src/`, e.g. `audit_mb050.py`'s static
  listings, `validate_costmodel.py`'s `qqf01_b16/b17` labels).

`plan()` changes nothing; `apply()` deletes the planned directories and writes a manifest (name,
bytes, reason) under `data/microbench/mechanisms/retention/`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

_REF = re.compile(r"runs/([^\"/\s)\]`,;]+)")
_LATENCY_STATIC = re.compile(r".*_MB-06[01]-.*_static_v\d+_")


def _labels(quiet_dir: Path) -> dict[str, dict]:
    out = {}
    for p in sorted(quiet_dir.iterdir()) if quiet_dir.is_dir() else []:
        pj = p / "plan.json"
        if not pj.is_file():
            continue
        plan = json.loads(pj.read_text(encoding="utf-8"))
        measured = set()
        rep = p / "report" / "summary.json"
        if rep.is_file():
            for u in json.loads(rep.read_text(encoding="utf-8")).get("units", []):
                if u.get("valid_runs", 0) >= u.get("required_runs", 10):
                    measured.add(u["unit"])
        out[p.name] = {"ids": [u["id"] for u in plan.get("units", [])], "measured": measured,
                       "order": (str(plan.get("session") or ""), pj.stat().st_mtime)}
    return out


def _references(roots: list[Path]) -> dict[str, set[tuple[str, str | None]]]:
    """Run-directory names named in JSON/Markdown/CSV under `roots`: name -> {(kind, ladder)}."""
    refs: dict[str, set] = {}
    for root in roots:
        if not root.exists():
            continue
        for dp, _dn, fn in os.walk(root):
            for f in fn:
                if not f.endswith((".json", ".md", ".csv")):
                    continue
                fp = Path(dp) / f
                parts = fp.parts
                if "quiet" in parts and not any(x.startswith("report_integrity") for x in parts):
                    continue                     # battery reports name every run; integrity audits only
                text = fp.read_text(encoding="utf-8", errors="replace")
                if "runs/" not in text:
                    continue
                kind = "explore" if "explore" in parts else "evidence"
                ladder = None
                if kind == "explore" and f == "summary.json":
                    try:
                        ladder = json.loads(text).get("ladder")
                    except ValueError:
                        ladder = None
                for m in _REF.finditer(text):
                    refs.setdefault(m.group(1), set()).add((kind, ladder))
    return refs


_LIT = re.compile(r"""f?["']([A-Za-z0-9][\w.@-]{7,}?)(\{|["'])""")


def _code_prefixes(code_roots: list[Path]) -> set[str]:
    """Run-name prefixes that tools build in code (`f"mb050_static01_static_v{value}..."`, a label
    literal such as `"qqf01_b17"`): the literal text before the first `{`, or a whole literal."""
    out: set[str] = set()
    for root in code_roots:
        files = [root] if root.is_file() else sorted(root.rglob("*.py")) if root.is_dir() else []
        for fp in files:
            if "tests" in fp.parts:
                continue
            for m in _LIT.finditer(fp.read_text(encoding="utf-8", errors="replace")):
                out.add(m.group(1) if m.group(2) == "{" else m.group(1) + "_")
    return out


def plan(mech_dir: Path, evidence_roots: list[Path], code_roots: list[Path] | None = None) -> list[dict]:
    """[{name, action: keep|delete, reason, bytes}] for every directory under `mech_dir/runs`."""
    labels = _labels(mech_dir / "quiet")
    order = sorted(labels, key=lambda name: labels[name]["order"])
    newest: dict[str, str] = {}
    planned: dict[str, str] = {}
    for label in order:
        for u in labels[label]["ids"]:
            planned[u] = label
        for u in labels[label]["measured"]:
            newest[u] = label
    current = {u: newest.get(u) or planned[u] for u in planned}
    quiet_ladders = {u.rsplit(".", 1)[0] for u in newest}
    refs = _references([mech_dir / "explore", mech_dir / "backend_compare", mech_dir / "quiet", *evidence_roots])
    by_len = sorted(labels, key=len, reverse=True)
    prefixes = _code_prefixes(code_roots or [])
    rows = []
    runs = mech_dir / "runs"
    for d in sorted(os.scandir(runs), key=lambda e: e.name) if runs.is_dir() else []:
        if not d.is_dir():
            continue
        size = sum(f.stat().st_size for f in os.scandir(d.path) if f.is_file())
        label = next((x for x in by_len if d.name.startswith(f"q{x}_")), None)
        if label:
            rest = d.name[len(label) + 2:]
            unit = next((u for u in sorted(labels[label]["ids"], key=len, reverse=True)
                         if rest.startswith(u + "_")), None)
            if unit is None:
                live = any(current.get(u) == label for u in labels[label]["ids"])
                action, reason = ("keep", "battery-level, label current") if live else \
                                 ("delete", "battery-level, label superseded")
            elif current.get(unit) == label:
                action, reason = "keep", "newest battery for the unit"
            else:
                action, reason = "delete", f"unit superseded by {current.get(unit)}"
        else:
            r = refs.get(d.name, set())
            if any(kind == "evidence" for kind, _ in r):
                action, reason = "keep", "named by an audit, analysis, integrity report or document"
            elif any(kind == "explore" and lad not in quiet_ladders for kind, lad in r):
                action, reason = "keep", "exploration of a ladder no quiet battery measured"
            elif r:
                action, reason = "delete", "exploration superseded by a quiet battery"
            else:
                action, reason = "delete", "named by no summary, audit or document"
        if action == "delete":
            # The cost-model known-answer validation constructs its static
            # listing glob dynamically, beginning with a wildcard. Literal
            # prefix discovery cannot see those paths; retain them explicitly.
            if _LATENCY_STATIC.match(d.name):
                action, reason = "keep", "MB-060/061 static ISA needed by cost-model validation"
        if action == "delete":
            hit = next((p for p in prefixes if d.name.startswith(p)), None)
            if hit:
                action, reason = "keep", f"built by a tool in code ({hit!r})"
        rows.append({"name": d.name, "action": action, "reason": reason, "bytes": size})
    return rows


def apply(mech_dir: Path, rows: list[dict]) -> Path:
    """Delete the planned directories; return the manifest path (written before deleting)."""
    out = mech_dir / "retention"
    out.mkdir(parents=True, exist_ok=True)
    gone = [r for r in rows if r["action"] == "delete"]
    manifest = out / f"retention-{time.strftime('%Y%m%d-%H%M%S')}.json"
    manifest.write_text(json.dumps({"kind": "mechanisms_run_retention", "decision": "user 2026-11-05",
                                    "deleted": gone, "deleted_bytes": sum(r["bytes"] for r in gone),
                                    "kept": sum(1 for r in rows if r["action"] == "keep")}, indent=1) + "\n",
                        encoding="utf-8")
    runs = (mech_dir / "runs").resolve()
    for r in gone:
        target = (runs / r["name"]).resolve()
        if target.parent != runs:
            raise ValueError(f"refusing to delete outside {runs}: {target}")
        shutil.rmtree(target)
    return manifest
