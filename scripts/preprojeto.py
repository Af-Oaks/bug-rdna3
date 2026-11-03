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
PATTERN = re.compile(r"^PRE_PROJETO_v(\d+)\.tex$")
LATEXMK = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error"]
LOG_FAILURES = (
    re.compile(r"undefined (references|citations)", re.I),
    re.compile(r"(Reference|Citation) `[^']*' .*undefined", re.I),
    re.compile(r"^!\s", re.M),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover(src_dir: Path = SRC_DIR) -> list[tuple[int, Path]]:
    found = []
    for path in sorted(src_dir.glob("PRE_PROJETO_v*.tex")) if src_dir.is_dir() else []:
        match = PATTERN.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    return sorted(found)


def next_revision(src_dir: Path = SRC_DIR) -> int:
    revisions = discover(src_dir)
    return (revisions[-1][0] + 1) if revisions else 1


def create_next(src_dir: Path = SRC_DIR) -> Path:
    revisions = discover(src_dir)
    if not revisions:
        raise SystemExit(f"no PRE_PROJETO_v<N>.tex under {src_dir}; nothing to copy from")
    number = revisions[-1][0] + 1
    target = src_dir / f"PRE_PROJETO_v{number}.tex"
    if target.exists():
        raise SystemExit(f"refusing to overwrite {target}")
    shutil.copyfile(revisions[-1][1], target)
    return target


def build(rev: int, src_dir: Path = SRC_DIR, run=subprocess.run) -> dict:
    tex = src_dir / f"PRE_PROJETO_v{rev}.tex"
    if not tex.is_file():
        raise SystemExit(f"missing {tex}")
    proc = run([*LATEXMK, tex.name], cwd=src_dir, capture_output=True, text=True)
    return {"command": [*LATEXMK, tex.name], "returncode": proc.returncode,
            "stderr_tail": proc.stderr[-2000:]}


def validate(rev: int, src_dir: Path = SRC_DIR, run=subprocess.run) -> dict:
    """Judge the built artifact, not the build's exit code alone."""
    base = src_dir / f"PRE_PROJETO_v{rev}"
    tex, pdf, log = base.with_suffix(".tex"), base.with_suffix(".pdf"), base.with_suffix(".log")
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


def record(result: dict, src_dir: Path = SRC_DIR) -> Path:
    out = src_dir / f"PRE_PROJETO_v{result['revision']}.validation.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="list revisions with hashes")
    sub.add_parser("new", help="copy the highest revision to the next number")
    p = sub.add_parser("build", help="build one revision with latexmk, then validate and record")
    p.add_argument("--rev", type=int, help="revision number (default: highest)")
    p.add_argument("--no-build", action="store_true", help="validate an existing build only")
    args = ap.parse_args(argv)

    if args.command == "status":
        for number, path in discover():
            pdf = path.with_suffix(".pdf")
            print(f"v{number}: {sha256(path)[:16]} tex  {sha256(pdf)[:16] if pdf.is_file() else 'no-pdf':<16} pdf")
        print(f"next: v{next_revision()}  ({SRC_DIR})")
        return 0
    if args.command == "new":
        print(create_next())
        return 0
    rev = args.rev or (discover() or [(None, None)])[-1][0]
    if rev is None:
        raise SystemExit("no revision to build")
    out = {"build": None if args.no_build else build(rev)}
    out.update(validate(rev))
    path = record(out)
    print(json.dumps({k: out[k] for k in ("revision", "status", "pages", "problems") if k in out},
                     indent=2))
    print(f"record: {path}")
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
