#!/usr/bin/env python3
"""Brazilian Portuguese (pt-BR) spell and academic-clarity linter for TCC LaTeX sources.

Checks:
  1. pt-BR spelling via VERO/Hunspell (`libhunspell-1.7.so.0` + `pt_BR.aff/.dic`),
     respecting LaTeX structure, ABNT `\\emph{...}` foreign loanwords (`en_US`), and
     the project technical wordlist (`scripts/tcc_ptbr_wordlist.txt`).
  2. Academic writing-clarity & review-discipline rules derived from advisor feedback:
     - unresolved review macros (`\\andrei{...}`, `\\todo{...}`, `\\fixme{...}`)
     - stray 2nd-person singular ("tu") verb slips in 3rd-person academic prose
     - consecutive duplicate words (`de de`, `que que`, ...)
     - commented-out `\\include{08-apendices}` when `Apêndice~\\ref{...}` is used
     - advisory warnings for implicit/ambiguous referents (`quando ela é`,
       `sobre a mesma placa`, `entre elas`, unqualified `algum componente`)

Run:
  python3 scripts/lint_tcc_ptbr.py docs/faculdade/tcc1/TCC1_v8 [--strict] [--json]
Exit:
  0 clean (or warnings only without --strict), 1 errors found (or warnings with --strict).
"""

from __future__ import annotations

import argparse
import ctypes
import glob
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORDLIST = Path(__file__).resolve().with_name("tcc_ptbr_wordlist.txt")

# Environments whose bodies are code, diagrams, or math rather than Portuguese prose.
SKIP_ENVS = (
    "lstlisting",
    "tikzpicture",
    "equation",
    "equation*",
    "align",
    "align*",
    "verbatim",
    "minted",
)

# Commands whose single {arg} is an identifier/key/code, not Portuguese prose.
DROP_1ARG_CMDS = (
    "begin", "end",
    "label", "ref", "eqref", "pageref", "autoref", "cite", "citeonline", "citep",
    "citet", "texttt", "url", "mb", "mbdef", "include", "input", "bibliography",
    "bibliographystyle", "usepackage", "documentclass", "hspace", "vspace",
    "color", "cellcolor", "rowcolor", "setcounter", "selectlanguage",
    "pagestyle", "thispagestyle", "renewcommand", "newcommand", "newfloat",
    "usetikzlibrary", "lstset", "hypersetup", "quad", "qquad",
)

# Commands with 2 args where arg1 is a key/URL/spec and arg2 IS Portuguese prose.
KEEP_2ND_ARG_CMDS = ("termo", "tdef", "hyperlink", "hypertarget", "href")

# Commands with 2 args where BOTH args are non-prose.
DROP_2ARG_CMDS = (
    "definecolor", "newcolumntype", "setlength", "setlrmarginsandblock",
    "setulmarginsandblock", "addcontentsline",
)

REVIEW_MACRO_RE = re.compile(r"\\(andrei|todo|fixme|comment|revisar)\s*\{")
SECOND_PERSON_RE = re.compile(
    r"\b(aproveitas|usas|medes|mostras|tens|fazes|estás|podes|deves|precisas|"
    r"indicas|relatas|evitas|garantes|colocas|encontras|analisas|executas)\b",
    re.IGNORECASE,
)
DUPLICATE_WORD_RE = re.compile(r"\b([A-Za-zÀ-ÖØ-öø-ÿ]{2,})\s+\1\b", re.IGNORECASE)

# Advisory clarity patterns drawn directly from advisor review feedback on TCC1_v7.
IMPLICIT_CLARITY_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "implicit-pronoun",
        re.compile(r"\bquando\s+el[ae]s?\s+(?:é|são|for|forem|está|estão)\b", re.IGNORECASE),
        "pronoun after 'quando' may be ambiguous; name the technical subject explicitly",
    ),
    (
        "implicit-comparator",
        re.compile(r"\bsobre\s+a\s+mesma\s+placa\b", re.IGNORECASE),
        "implicit comparator ('sobre a mesma placa'); name the reference GPU explicitly (e.g. 'em relação à placa RX~6950~XT')",
    ),
    (
        "implicit-pronoun",
        re.compile(r"\bdiferença\s+entre\s+el[ae]s\b", re.IGNORECASE),
        "implicit referent ('entre elas/eles'); name both compared items explicitly",
    ),
    (
        "vague-noun",
        re.compile(r"\b(?:algum|um)\s+componente\s*[.,;:]", re.IGNORECASE),
        "unqualified noun ('componente') at clause end; consider specifying ('componente específico' or naming it)",
    ),
)

WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:[-'][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*")


@dataclass
class Issue:
    severity: str  # "error" or "warning"
    rule: str
    file: str
    line: int
    token: str
    message: str
    suggestions: list[str]


class HunspellChecker:
    """Thin stdlib ctypes wrapper over libhunspell-1.7."""

    def __init__(self, aff: Path, dic: Path) -> None:
        self._lib = self._load_lib()
        self._handle = self._lib.Hunspell_create(str(aff).encode("utf-8"), str(dic).encode("utf-8"))
        if not self._handle:
            raise RuntimeError(f"Hunspell_create failed for {aff} / {dic}")
        enc = self._lib.Hunspell_get_dic_encoding(self._handle)
        self._enc = enc.decode("ascii") if enc else "UTF-8"

    @staticmethod
    def _load_lib() -> ctypes.CDLL:
        for name in ("libhunspell-1.7.so.0", "libhunspell-1.7.so", "libhunspell.so"):
            try:
                lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        else:
            raise RuntimeError("libhunspell shared library not found")
        lib.Hunspell_create.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        lib.Hunspell_create.restype = ctypes.c_void_p
        lib.Hunspell_get_dic_encoding.argtypes = [ctypes.c_void_p]
        lib.Hunspell_get_dic_encoding.restype = ctypes.c_char_p
        lib.Hunspell_spell.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.Hunspell_spell.restype = ctypes.c_int
        lib.Hunspell_suggest.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.POINTER(ctypes.c_char_p)),
            ctypes.c_char_p,
        ]
        lib.Hunspell_suggest.restype = ctypes.c_int
        lib.Hunspell_free_list.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.POINTER(ctypes.c_char_p)),
            ctypes.c_int,
        ]
        lib.Hunspell_destroy.argtypes = [ctypes.c_void_p]
        return lib

    def spell(self, word: str) -> bool:
        try:
            raw = word.encode(self._enc)
        except UnicodeEncodeError:
            return False
        return bool(self._lib.Hunspell_spell(self._handle, raw))

    def suggest(self, word: str, limit: int = 5) -> list[str]:
        try:
            raw = word.encode(self._enc)
        except UnicodeEncodeError:
            return []
        slist = ctypes.POINTER(ctypes.c_char_p)()
        count = self._lib.Hunspell_suggest(self._handle, ctypes.byref(slist), raw)
        out = [slist[i].decode(self._enc, errors="replace") for i in range(min(count, limit))]
        if count:
            self._lib.Hunspell_free_list(self._handle, ctypes.byref(slist), count)
        return out

    def close(self) -> None:
        if getattr(self, "_handle", None):
            self._lib.Hunspell_destroy(self._handle)
            self._handle = None

    def __enter__(self) -> HunspellChecker:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def find_dict(locale: str, extra_dir: Path | None = None) -> tuple[Path, Path] | None:
    candidates: list[Path] = []
    if extra_dir:
        candidates.append(extra_dir)
    env_dir = os.environ.get("TCC_PTBR_DICT_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend([
        Path("/usr/share/hunspell"),
        Path.home() / ".local/share/hunspell",
        Path("/snap/firefox/current/usr/share/hunspell"),
        Path("/snap/thunderbird/current/usr/share/hunspell"),
    ])
    for pattern in (
        "/snap/firefox/*/usr/share/hunspell",
        "/snap/thunderbird/*/usr/share/hunspell",
        str(Path.home() / ".local/share/flatpak/runtime/*/x86_64/*/*/files/share/hunspell"),
    ):
        for match in sorted(glob.glob(pattern), reverse=True):
            candidates.append(Path(match))
    for directory in candidates:
        aff = directory / f"{locale}.aff"
        dic = directory / f"{locale}.dic"
        if aff.is_file() and dic.is_file():
            return aff, dic
    return None


def load_wordlist(path: Path) -> set[str]:
    words: set[str] = set()
    if not path.is_file():
        return words
    for raw in path.read_text(encoding="utf-8").splitlines():
        item = raw.split("#", 1)[0].strip()
        if item:
            words.add(item)
            words.add(item.lower())
    return words


def _blank_preserve_newlines(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def _strip_comments(text: str) -> str:
    out_lines: list[str] = []
    for line in text.splitlines():
        # Strip first unescaped %
        idx = 0
        cut = len(line)
        while idx < len(line):
            if line[idx] == "\\" and idx + 1 < len(line):
                idx += 2
                continue
            if line[idx] == "%":
                cut = idx
                break
            idx += 1
        out_lines.append(line[:cut])
    return "\n".join(out_lines)


def _skip_balanced(text: str, pos: int, open_ch: str = "{", close_ch: str = "}") -> int:
    if pos >= len(text) or text[pos] != open_ch:
        return pos
    depth = 0
    i = pos
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def _mask_environments(text: str) -> str:
    for env in SKIP_ENVS:
        pat = re.compile(
            rf"\\begin\{{{re.escape(env)}\}}.*?\\end\{{{re.escape(env)}\}}",
            re.DOTALL,
        )
        text = pat.sub(lambda m: _blank_preserve_newlines(m.group(0)), text)
    # Strip tabular / tabularx preamble args while keeping cell text
    text = re.sub(
        r"\\begin\{tabularx\}(?:\[[^\]]*\])?\{[^{}]*\}\{(?:[^{}]|\{[^{}]*\})*\}",
        lambda m: _blank_preserve_newlines(m.group(0)),
        text,
    )
    text = re.sub(
        r"\\begin\{tabular\}(?:\[[^\]]*\])?\{(?:[^{}]|\{[^{}]*\})*\}",
        lambda m: _blank_preserve_newlines(m.group(0)),
        text,
    )
    text = re.sub(
        r"\\begin\{(?:minipage|enumerate|itemize|figure|table|quadro)\}(?:\[[^\]]*\])?(?:\{[^{}]*\})?",
        lambda m: _blank_preserve_newlines(m.group(0)),
        text,
    )
    # Strip inline/display math
    text = re.sub(r"\$\$.*?\$\$", lambda m: _blank_preserve_newlines(m.group(0)), text, flags=re.DOTALL)
    text = re.sub(r"(?<!\\)\$[^$\n]+\$", lambda m: _blank_preserve_newlines(m.group(0)), text)
    text = re.sub(r"\\\[.*?\\\]", lambda m: _blank_preserve_newlines(m.group(0)), text, flags=re.DOTALL)
    return text


def extract_prose_segments(raw_text: str) -> tuple[str, list[tuple[int, str, bool]]]:
    """Return (comment-stripped body text, list of (lineno, word, in_emph))."""
    text = _strip_comments(raw_text)
    doc_match = re.search(r"\\begin\{document\}", text)
    if doc_match:
        text = _blank_preserve_newlines(text[: doc_match.end()]) + text[doc_match.end() :]
    end_match = re.search(r"\\end\{document\}", text)
    if end_match:
        text = text[: end_match.start()] + _blank_preserve_newlines(text[end_match.start() :])

    masked = _mask_environments(text)

    # Walk character-by-character so we preserve line numbers and track \emph{...}
    chars = list(masked)
    emph_mask = [False] * len(chars)
    n = len(masked)
    i = 0
    while i < n:
        if masked[i] == "\\":
            j = i + 1
            while j < n and (masked[j].isalpha() or masked[j] == "*"):
                j += 1
            cmd = masked[i + 1 : j]
            if not cmd:
                # Escaped symbol like \%, \&, \_, \,
                chars[i] = " "
                if j < n and masked[j] != "\n":
                    chars[j] = " "
                    i = j + 1
                else:
                    i = j
                continue
            # Blank out the command name itself
            for k in range(i, j):
                if chars[k] != "\n":
                    chars[k] = " "
            # Consume optional [...] argument
            pos = j
            while pos < n and masked[pos] in " \t":
                pos += 1
            if pos < n and masked[pos] == "[":
                end_opt = _skip_balanced(masked, pos, "[", "]")
                # Keep citation section notes or blank? Blank options like [htbp], [label=...]
                for k in range(pos, end_opt):
                    if chars[k] != "\n":
                        chars[k] = " "
                pos = end_opt
                while pos < n and masked[pos] in " \t":
                    pos += 1

            if cmd in DROP_1ARG_CMDS and pos < n and masked[pos] == "{":
                end_arg = _skip_balanced(masked, pos)
                for k in range(pos, end_arg):
                    if chars[k] != "\n":
                        chars[k] = " "
                i = end_arg
                continue
            if cmd in DROP_2ARG_CMDS:
                for _ in range(2):
                    while pos < n and masked[pos] in " \t":
                        pos += 1
                    if pos < n and masked[pos] == "{":
                        end_arg = _skip_balanced(masked, pos)
                        for k in range(pos, end_arg):
                            if chars[k] != "\n":
                                chars[k] = " "
                        pos = end_arg
                i = pos
                continue
            if cmd in KEEP_2ND_ARG_CMDS and pos < n and masked[pos] == "{":
                end_arg1 = _skip_balanced(masked, pos)
                for k in range(pos, end_arg1):
                    if chars[k] != "\n":
                        chars[k] = " "
                i = end_arg1
                continue
            if cmd == "emph" and pos < n and masked[pos] == "{":
                end_emph = _skip_balanced(masked, pos)
                for k in range(pos, end_emph):
                    emph_mask[k] = True
                i = j
                continue
            i = j
            continue
        i += 1

    cleaned = "".join(chars)
    words: list[tuple[int, str, bool]] = []
    line_start = 0
    for lineno, line in enumerate(cleaned.splitlines(keepends=True), start=1):
        for m in WORD_RE.finditer(line):
            abs_start = line_start + m.start()
            abs_end = line_start + m.end()
            in_emph = any(emph_mask[abs_start:abs_end])
            words.append((lineno, m.group(0), in_emph))
        line_start += len(line)
    return cleaned, words


def _is_ignored_token(word: str) -> bool:
    if len(word) <= 1:
        return True
    # Pure numbers or LaTeX measurements (e.g. 2026, 3pt, 0.4cm, 4K, 32, 16)
    if re.fullmatch(r"\d+(?:[a-zA-Z]{1,3})?", word):
        return True
    if not any(ch.isalpha() for ch in word):
        return True
    # Pure uppercase acronyms / Roman numerals (AMD, RDNA, CPU, GPU, ABNT, I, II, IV, VI)
    if word.isupper() and len(word) <= 6:
        return True
    if re.fullmatch(r"[A-Z]{2,}s", word):
        return True
    # Lowercase Roman enumeration markers (i, ii, iii, iv, v, vi, vii, viii, ix, x)
    if word in {"ii", "iii", "iv", "vi", "vii", "viii", "ix"}:
        return True
    return False


def lint_file(
    path: Path,
    pt_checker: HunspellChecker,
    en_checker: HunspellChecker | None,
    wordlist: set[str],
    display_name: str,
) -> list[Issue]:
    raw = path.read_text(encoding="utf-8")
    issues: list[Issue] = []

    # 1. Check active (non-comment) LaTeX lines for unresolved review macros
    stripped_comments = _strip_comments(raw)
    body_start_line = 1
    doc_m = re.search(r"\\begin\{document\}", stripped_comments)
    if doc_m:
        body_start_line = stripped_comments[: doc_m.end()].count("\n") + 1

    for lineno, line in enumerate(stripped_comments.splitlines(), start=1):
        if lineno < body_start_line:
            continue
        for m in REVIEW_MACRO_RE.finditer(line):
            issues.append(Issue(
                severity="error",
                rule="unresolved-review-macro",
                file=display_name,
                line=lineno,
                token=m.group(0),
                message=f"unresolved review macro {m.group(0)!r} left in document",
                suggestions=[],
            ))

    # 2. Prose extraction, spelling, 2nd-person verbs, duplicates, and implicit clarity checks
    cleaned, words = extract_prose_segments(raw)

    for lineno, word, in_emph in words:
        if _is_ignored_token(word):
            continue
        low = word.lower()
        if word in wordlist or low in wordlist:
            continue
        if pt_checker.spell(word) or pt_checker.spell(low):
            continue
        # Handle Portuguese hyphenated enclitics/prefixes when individual parts are valid
        if "-" in word:
            parts = word.split("-")
            if all(
                p in wordlist or p.lower() in wordlist or pt_checker.spell(p) or pt_checker.spell(p.lower())
                for p in parts if p
            ):
                continue
        if in_emph and en_checker is not None and (en_checker.spell(word) or en_checker.spell(low)):
            continue
        issues.append(Issue(
            severity="error",
            rule="spelling-ptbr",
            file=display_name,
            line=lineno,
            token=word,
            message=f"unrecognized pt-BR word {word!r}",
            suggestions=pt_checker.suggest(word, limit=5),
        ))

    for lineno, line in enumerate(cleaned.splitlines(), start=1):
        if lineno < body_start_line:
            continue
        for m in SECOND_PERSON_RE.finditer(line):
            issues.append(Issue(
                severity="error",
                rule="second-person-verb",
                file=display_name,
                line=lineno,
                token=m.group(0),
                message=f"2nd-person verb form {m.group(0)!r} in 3rd-person academic Portuguese",
                suggestions=[],
            ))
        for m in DUPLICATE_WORD_RE.finditer(line):
            issues.append(Issue(
                severity="error",
                rule="duplicate-word",
                file=display_name,
                line=lineno,
                token=m.group(0),
                message=f"consecutive duplicate word {m.group(0)!r}",
                suggestions=[],
            ))
        for rule_name, pat, msg in IMPLICIT_CLARITY_PATTERNS:
            for m in pat.finditer(line):
                issues.append(Issue(
                    severity="warning",
                    rule=rule_name,
                    file=display_name,
                    line=lineno,
                    token=m.group(0),
                    message=msg,
                    suggestions=[],
                ))

    return issues


def check_project_structure(target_dir: Path, tex_files: list[Path]) -> list[Issue]:
    issues: list[Issue] = []
    main_tex = target_dir / "main.tex"
    if not main_tex.is_file():
        return issues
    main_raw = main_tex.read_text(encoding="utf-8")
    commented_ap = re.search(r"^\s*%\s*\\include\{08-apendices\}", main_raw, re.M)
    active_ap = re.search(r"^\s*\\include\{08-apendices\}", main_raw, re.M)
    if commented_ap and not active_ap:
        ap_refs = []
        for path in tex_files:
            if path.name == "08-apendices.tex":
                continue
            body = _strip_comments(path.read_text(encoding="utf-8"))
            if re.search(r"Apêndice~\\ref\{ap:", body):
                ap_refs.append(path.name)
        if ap_refs:
            line = main_raw[: commented_ap.start()].count("\n") + 1
            issues.append(Issue(
                severity="error",
                rule="dangling-appendix-ref",
                file=str(main_tex.resolve().relative_to(ROOT) if main_tex.resolve().is_relative_to(ROOT) else main_tex),
                line=line,
                token="% \\include{08-apendices}",
                message=f"08-apendices.tex is commented out while referenced by {', '.join(ap_refs)}",
                suggestions=["uncomment \\include{08-apendices}"],
            ))
    return issues


def collect_tex_files(targets: list[Path]) -> list[Path]:
    files: list[Path] = []
    for target in targets:
        if target.is_file() and target.suffix == ".tex":
            files.append(target)
        elif target.is_dir():
            files.extend(sorted(target.glob("*.tex")))
        else:
            raise SystemExit(f"lint_tcc_ptbr: target not found: {target}")
    return files


def run_lint(
    targets: list[Path],
    dict_dir: Path | None = None,
    wordlist_path: Path = DEFAULT_WORDLIST,
) -> list[Issue]:
    pt_dict = find_dict("pt_BR", extra_dir=dict_dir)
    if pt_dict is None:
        raise SystemExit(
            "lint_tcc_ptbr: pt_BR Hunspell dictionary not found; pass --dict-dir or install hunspell-pt-br"
        )
    en_dict = find_dict("en_US", extra_dir=dict_dir)
    wordlist = load_wordlist(wordlist_path)
    tex_files = collect_tex_files(targets)
    if not tex_files:
        raise SystemExit("lint_tcc_ptbr: no .tex files found")

    issues: list[Issue] = []
    with HunspellChecker(*pt_dict) as pt_checker:
        en_checker = HunspellChecker(*en_dict) if en_dict else None
        try:
            for path in tex_files:
                disp = str(path.resolve().relative_to(ROOT)) if path.resolve().is_relative_to(ROOT) else str(path)
                issues.extend(lint_file(path, pt_checker, en_checker, wordlist, disp))
            for target in targets:
                if target.is_dir():
                    issues.extend(check_project_structure(target, tex_files))
        finally:
            if en_checker is not None:
                en_checker.close()
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("targets", nargs="+", type=Path, help=".tex files or TCC revision folders to lint")
    ap.add_argument("--dict-dir", type=Path, default=None, help="directory containing pt_BR.aff and pt_BR.dic")
    ap.add_argument("--wordlist", type=Path, default=DEFAULT_WORDLIST, help="project technical wordlist")
    ap.add_argument("--strict", action="store_true", help="treat clarity warnings as exit-code failures")
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = ap.parse_args(argv)

    issues = run_lint(args.targets, dict_dir=args.dict_dir, wordlist_path=args.wordlist)
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]

    if args.json:
        print(json.dumps({"errors": len(errors), "warnings": len(warnings), "issues": [asdict(i) for i in issues]}, indent=2, ensure_ascii=False))
    elif not issues:
        print("lint_tcc_ptbr: clean")
    else:
        for item in issues:
            sug = f" -> {', '.join(item.suggestions)}" if item.suggestions else ""
            print(f"[{item.severity.upper()}] {item.file}:{item.line} ({item.rule}): {item.message}{sug}")
        print(f"\n{len(errors)} error(s), {len(warnings)} warning(s)")

    failed = bool(errors) or (args.strict and bool(warnings))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
