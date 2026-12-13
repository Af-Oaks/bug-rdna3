"""Deterministic build and validation of the numbered proposal revisions.

Owner of: revision discovery, next-number allocation, LaTeX build with fixed
non-interactive flags, artifact validation (pages, unresolved `??`, undefined
references/citations, errors) and the hash record next to the PDF. It never
edits an existing revision. What to write stays with the author.

Run:  ./build/venv/bin/python scripts/preprojeto.py status|new|build [--rev N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "docs" / "faculdade" / "preprojeto"
DEFAULT_PREFIX = "PRE_PROJETO_v"
TARGETS = {
    "preprojeto": (ROOT / "docs" / "faculdade" / "preprojeto", "PRE_PROJETO_v"),
    "tcc1": (ROOT / "docs" / "faculdade" / "tcc1", "TCC1_v"),
}
PATTERN = re.compile(r"^PRE_PROJETO_v(\d+)\.tex$")
LATEXMK = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error"]
LOG_FAILURES = (
    re.compile(r"undefined (references|citations)", re.I),
    re.compile(r"(Reference|Citation) `[^']*' .*undefined", re.I),
    re.compile(r"^!\s", re.M),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover(src_dir: Path = SRC_DIR, prefix: str = DEFAULT_PREFIX) -> list[tuple[int, Path]]:
    found: dict[int, Path] = {}
    if not src_dir.is_dir():
        return []
    flat_pat = re.compile(rf"^{re.escape(prefix)}(\d+)\.tex$")
    dir_pat = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    for path in sorted(src_dir.iterdir()):
        if path.is_file():
            match = flat_pat.match(path.name)
            if match:
                found[int(match.group(1))] = path
        elif path.is_dir():
            match = dir_pat.match(path.name)
            if match:
                rev = int(match.group(1))
                for candidate in (path / "main.tex", path / f"{prefix}{rev}.tex"):
                    if candidate.is_file():
                        found[rev] = candidate
                        break
    return sorted(found.items())


def resolve_revision(rev: int, src_dir: Path = SRC_DIR, prefix: str = DEFAULT_PREFIX) -> Path | None:
    for number, path in discover(src_dir, prefix=prefix):
        if number == rev:
            return path
    return None


def next_revision(src_dir: Path = SRC_DIR, prefix: str = DEFAULT_PREFIX) -> int:
    revisions = discover(src_dir, prefix=prefix)
    return (revisions[-1][0] + 1) if revisions else 1


def create_next(src_dir: Path = SRC_DIR, prefix: str = DEFAULT_PREFIX) -> Path:
    revisions = discover(src_dir, prefix=prefix)
    if not revisions:
        raise SystemExit(f"no {prefix}<N>.tex under {src_dir}; nothing to copy from")
    prev_rev, prev_tex = revisions[-1]
    number = prev_rev + 1
    if prev_tex.parent != src_dir:
        target_dir = src_dir / f"{prefix}{number}"
        if target_dir.exists():
            raise SystemExit(f"refusing to overwrite {target_dir}")
        target_dir.mkdir(parents=True)
        for item in sorted(prev_tex.parent.iterdir()):
            if item.is_file() and item.suffix in (".tex", ".bib"):
                dest_name = f"{prefix}{number}.tex" if item.name == f"{prefix}{prev_rev}.tex" else item.name
                shutil.copyfile(item, target_dir / dest_name)
        return target_dir / ("main.tex" if prev_tex.name == "main.tex" else f"{prefix}{number}.tex")
    target = src_dir / f"{prefix}{number}.tex"
    if target.exists():
        raise SystemExit(f"refusing to overwrite {target}")
    shutil.copyfile(prev_tex, target)
    return target


def build(rev: int, src_dir: Path = SRC_DIR, run=subprocess.run, prefix: str = DEFAULT_PREFIX) -> dict:
    tex = resolve_revision(rev, src_dir=src_dir, prefix=prefix)
    if tex is None or not tex.is_file():
        raise SystemExit(f"missing {src_dir / f'{prefix}{rev}.tex'}")
    proc = run([*LATEXMK, tex.name], cwd=tex.parent, capture_output=True, text=True, errors="replace")
    return {"command": [*LATEXMK, tex.name], "cwd": str(tex.parent), "returncode": proc.returncode,
            "stderr_tail": proc.stderr[-2000:]}


def validate(rev: int, src_dir: Path = SRC_DIR, run=subprocess.run, prefix: str = DEFAULT_PREFIX) -> dict:
    """Judge the built artifact, not the build's exit code alone."""
    tex = resolve_revision(rev, src_dir=src_dir, prefix=prefix) or (src_dir / f"{prefix}{rev}.tex")
    pdf, log = tex.with_suffix(".pdf"), tex.with_suffix(".log")
    result: dict = {"revision": rev, "tex": str(tex), "pdf": str(pdf), "problems": []}
    if not pdf.is_file():
        result["problems"].append("pdf missing")
        result["status"] = "failed"
        return result
    info = run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    pages = re.search(r"^Pages:\s+(\d+)", info, re.M)
    result["pages"] = int(pages.group(1)) if pages else 0
    if result["pages"] < 1:
        result["problems"].append("pdf has no pages")
    text = run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
    result["unresolved_marks"] = text.count("??")
    if result["unresolved_marks"]:
        result["problems"].append(f"{result['unresolved_marks']} unresolved ?? marks in text")
    if log.is_file():
        body = log.read_text(encoding="utf-8", errors="replace")
        hits = [line.strip() for line in body.splitlines()
                if any(p.search(line) for p in LOG_FAILURES)]
        result["log_failures"] = hits[:20]
        result["overfull_boxes"] = len(re.findall(r"^Overfull", body, re.M))
        if hits:
            result["problems"].append(f"{len(hits)} undefined-reference/error lines in log")
    else:
        result["problems"].append("build log missing")
    result["sha256"] = {"tex": sha256(tex), "pdf": sha256(pdf)}
    result["status"] = "ok" if not result["problems"] else "failed"
    return result


def record(result: dict, src_dir: Path = SRC_DIR, prefix: str = DEFAULT_PREFIX) -> Path:
    tex = resolve_revision(result["revision"], src_dir=src_dir, prefix=prefix)
    out_dir = tex.parent if tex is not None else src_dir
    out = out_dir / f"{prefix}{result['revision']}.validation.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", choices=sorted(TARGETS), default="preprojeto",
                    help="document family (default: preprojeto)")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="list revisions with hashes")
    sub.add_parser("new", help="copy the highest revision to the next number")
    p = sub.add_parser("build", help="build one revision with latexmk, then validate and record")
    p.add_argument("--rev", type=int, help="revision number (default: highest)")
    p.add_argument("--no-build", action="store_true", help="validate an existing build only")
    args = ap.parse_args(argv)
    src_dir, prefix = TARGETS[args.target]

    if args.command == "status":
        for number, path in discover(src_dir, prefix=prefix):
            pdf = path.with_suffix(".pdf")
            print(f"v{number}: {sha256(path)[:16]} tex  {sha256(pdf)[:16] if pdf.is_file() else 'no-pdf':<16} pdf")
        print(f"next: v{next_revision(src_dir, prefix=prefix)}  ({src_dir})")
        return 0
    if args.command == "new":
        print(create_next(src_dir, prefix=prefix))
        return 0
    rev = args.rev or (discover(src_dir, prefix=prefix) or [(None, None)])[-1][0]
    if rev is None:
        raise SystemExit("no revision to build")
    out = {"build": None if args.no_build else build(rev, src_dir=src_dir, prefix=prefix)}
    out.update(validate(rev, src_dir=src_dir, prefix=prefix))
    path = record(out, src_dir=src_dir, prefix=prefix)
    print(json.dumps({k: out[k] for k in ("revision", "status", "pages", "problems") if k in out},
                     indent=2))
    print(f"record: {path}")
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
