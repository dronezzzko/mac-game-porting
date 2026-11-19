"""Accuracy gate: every URL, tool environment variable and component version in the shipped files must appear
verbatim in docs/research/FACTS.md.

Scope: src/, data/, bin/, tools/, .claude/, setup, README.md, CLAUDE.md, THIRD_PARTY.md and docs/*.md (not
docs/research/). In Python files only strings and comments are read, so identifiers are never mistaken for
environment variables.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tokenize
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_repo import EXIT_CODES, ROOT, Finding, list_files, load_codes, word_pattern  # noqa: E402

FACTS = "docs/research/FACTS.md"
SCOPE_DIRS = ("src/", "data/", "bin/", "tools/", ".claude/")
SCOPE_FILES = ("setup", "README.md", "CLAUDE.md", "THIRD_PARTY.md")
URL = re.compile(r"https?://[^\s<>\"'`)\]|\\]+")
ENV = re.compile(
    r"(?<![A-Za-z0-9_])(?:(?:D3DM|MTL|GST|DXVK|DXMT|ROSETTA|CX|HOMEBREW|DOTNET|XDG)_[A-Za-z0-9_]+|WINE[A-Z0-9_]+)"
    r"(?![A-Za-z0-9_])"
)
VERSIONS = (
    (re.compile(r"(?i)\bwine[- ](\d+\.\d+(?:\.\d+)?)\b"), "wine"),
    (re.compile(r"\bGPTK[ -]?(\d+\.\d+(?:b\d+)?)\b"), "gptk"),
    (re.compile(r"(?<![\w.])(\d+\.\d+b\d+)\b"), ""),
    (re.compile(r"\b(runtime-v\d+\.\d+\.\d+)\b"), ""),
    (re.compile(r"\bHomebrew[ -]v?(\d+\.\d+\.\d+)\b"), "homebrew"),
    (re.compile(r"(?i)\bshellcheck[ _-]v?(\d+\.\d+\.\d+)\b"), "shellcheck"),
    (re.compile(r"(?i)\bshfmt[ _-]v?(\d+\.\d+\.\d+)\b"), "shfmt"),
    (re.compile(r"(?i)\bruff[ _-]v?(\d+\.\d+\.\d+)\b"), "ruff"),
    (re.compile(r"(?i)\bllvm-mingw[ _-](\d{8})\b"), "llvm-mingw"),
)
PY_TEXT_TOKENS = tuple(
    t for t in (tokenize.STRING, tokenize.COMMENT, getattr(tokenize, "FSTRING_MIDDLE", None)) if t is not None
)


VENDORED = ("data/rules/awacy-games.json", "data/rules/steamdb-rules.ini")


def in_scope(rel: str) -> bool:
    if rel in VENDORED:
        return False
    return (
        rel.startswith(SCOPE_DIRS) or rel in SCOPE_FILES or re.fullmatch(r"docs/[^/]+\.md", rel) is not None
    )


def urls(text: str) -> list[str]:
    return [url.rstrip(".,;:!?") for url in URL.findall(text)]


def chunks(rel: str, text: str) -> list[tuple[int, str]]:
    """(first line, text) pieces to search: the whole file, or only the strings and comments of Python."""
    if not rel.endswith(".py"):
        return [(1, text)]
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return [(1, text)]
    return [(tok.start[0], tok.string) for tok in tokens if tok.type in PY_TEXT_TOKENS]


def items(rel: str, text: str) -> list[tuple[int, str, str, str]]:
    """(line, kind, item, keyword) for every fact-bearing value in one file."""
    found = []
    for first, chunk in chunks(rel, text):
        for match in URL.finditer(chunk):
            found.append((match.start(), "URL", match.group(0).rstrip(".,;:!?"), "", first, chunk))
        for match in ENV.finditer(chunk):
            found.append((match.start(), "variable", match.group(0), "", first, chunk))
        for pattern, keyword in VERSIONS:
            for match in pattern.finditer(chunk):
                found.append((match.start(1), "version", match.group(1), keyword, first, chunk))
    return [
        (first + chunk.count("\n", 0, pos), kind, item, key) for pos, kind, item, key, first, chunk in found
    ]


class Facts:
    def __init__(self, text: str) -> None:
        self.text = text
        self.lines = text.splitlines()
        self.urls = set(urls(text))

    def has(self, kind: str, item: str, keyword: str) -> bool:
        if kind == "URL":
            return item in self.urls
        if kind == "variable":
            return re.search(word_pattern(item), self.text) is not None
        needle = re.compile(rf"(?<![\d.]){re.escape(item)}(?!\d)")
        return any(needle.search(line) and keyword in line.lower() for line in self.lines)


def exit_code_names(root: Path) -> set[str]:
    """Names such as WINE_FAILED come from data/exit-codes.json; they are not environment variables."""
    try:
        return {name for _, name in load_codes(json.loads((root / EXIT_CODES).read_text(encoding="utf-8")))}
    except (OSError, ValueError):
        return set()


def check(root: Path, files: list[str]) -> tuple[int, list[Finding]]:
    try:
        facts = Facts((root / FACTS).read_text(encoding="utf-8"))
    except OSError as exc:
        return 0, [Finding(FACTS, 0, "facts", f"cannot read the fact log: {exc.strerror}")]
    names = exit_code_names(root)
    seen, found = 0, []
    for rel in files:
        if not in_scope(rel):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line, kind, item, keyword in sorted(set(items(rel, text))):
            if kind == "variable" and item in names:
                continue
            seen += 1
            if not facts.has(kind, item, keyword):
                label = f"{item} ({keyword})" if keyword else item
                found.append(Finding(rel, line, "facts", f"{kind} {label} is not in {FACTS}"))
    return seen, found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="repository to check (default: this checkout)")
    root = ap.parse_args(argv).root.resolve()
    seen, findings = check(root, list_files(root))
    for finding in findings:
        print(finding)
    print(f"check_facts: {seen} item(s) checked, {len(findings)} missing from {FACTS}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
