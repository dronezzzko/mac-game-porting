"""Markdown checks (DESIGN.md §14.2 "docs").

Relative links and anchors resolve, sh/bash/shell blocks pass /bin/sh -n, JSON blocks parse, every gameport
command line in a fenced block parses with the real argparse tree, and README.md documents every exit code
(#exit-NN anchors and the table from 'gameport help exit-codes --markdown'). External URLs are fetched only
with --online.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import importlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_repo import ROOT, Finding, list_files, load_codes  # noqa: E402

FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([^\s`]*)[^`]*$")
INLINE_CODE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")
TAG = re.compile(r"<[A-Za-z][^>]*>")
TAG_ID = re.compile(r"""\b(?:id|name)\s*=\s*["']([^"']+)["']""")
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
REFDEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
EXTERNAL = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
URL = re.compile(r"https?://[^\s<>\"'`)\]|\\]+")
SHELL_BLOCKS = ("sh", "bash", "shell")
COMMAND_BLOCKS = ("", "sh", "bash", "shell", "zsh", "console", "terminal")
COMMAND_EXEMPT = ("docs/research/",)
PROMPT = re.compile(r"^\s*[$%]\s+")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WRAPPERS = ("exec", "command", "time", "env", "nohup")
SEPARATORS = ("|", "||", "&&", ";", "&")
REDIRECT = re.compile(r"^\d*(?:>|<)")
ANGLE_WORD = re.compile(r"^<[^<>]+>$")
EXIT_SECTION = re.compile(r"(?i)\bexit[- ]codes?\b")
README = "README.md"
CURL_STATUS = ("/usr/bin/curl", "-sS", "-L", "-o", "/dev/null", "--max-time", "30", "-w", "%{http_code}")


class Block(NamedTuple):
    start: int
    info: str
    lines: list[str]


def split_markdown(text: str) -> tuple[list[Block], list[tuple[int, str]]]:
    """Fenced code blocks (start is the first content line) and the numbered lines outside them."""
    blocks: list[Block] = []
    prose: list[tuple[int, str]] = []
    current: Block | None = None
    fence = ""
    for no, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if current is None:
            if match:
                fence, current = match.group(1), Block(no + 1, match.group(2).lower(), [])
            else:
                prose.append((no, line))
        elif (
            match
            and match.group(1)[0] == fence[0]
            and len(match.group(1)) >= len(fence)
            and not match.group(2)
        ):
            blocks.append(current)
            current = None
        else:
            current.lines.append(line)
    if current is not None:
        blocks.append(current)
    return blocks, prose


def without_code(line: str) -> str:
    return INLINE_CODE.sub(lambda m: " " * len(m.group(0)), line)


def slug(heading: str) -> str:
    """GitHub's heading anchor: lower case, punctuation dropped, spaces to hyphens."""
    text = TAG.sub("", heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[`*]", "", text).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(text: str) -> set[str]:
    found: set[str] = set()
    seen: dict[str, int] = {}
    for _, line in split_markdown(text)[1]:
        heading = HEADING.match(line)
        if heading:
            base = slug(heading.group(2))
            count = seen.get(base, 0)
            seen[base] = count + 1
            found.add(base if count == 0 else f"{base}-{count}")
        for tag in TAG.finditer(without_code(line)):
            found.update(TAG_ID.findall(tag.group(0)))
    return found


def link_targets(line: str) -> list[str]:
    plain = without_code(line)
    targets = [m.group(1) for m in LINK.finditer(plain)] + [m.group(1) for m in REFDEF.finditer(plain)]
    return [t[1:-1] if t.startswith("<") and t.endswith(">") else t for t in targets]


class Links:
    """Resolves relative link targets against the repository's files and their anchors."""

    def __init__(self, root: Path, files: list[str]) -> None:
        self.root = root
        self.files = set(files)
        self.cache: dict[str, set[str]] = {}

    def anchors_of(self, rel: str) -> set[str]:
        if rel not in self.cache:
            self.cache[rel] = anchors(read_text(self.root / rel))
        return self.cache[rel]

    def problem(self, source: str, target: str) -> str:
        path, _, fragment = target.partition("#")
        path = urllib.parse.unquote(path)
        dest = source
        if path:
            base = self.root if path.startswith("/") else (self.root / source).parent
            full = os.path.normpath(os.path.join(base, path.lstrip("/")))
            dest = Path(os.path.relpath(full, self.root)).as_posix()
            if dest == ".." or dest.startswith("../"):
                return "points outside the repository"
            if not os.path.exists(full):
                return "no such file or folder"
            if os.path.isdir(full):
                inside = dest == "." or any(f.startswith(dest + "/") for f in self.files)
                return "" if inside else "the folder holds no repository files"
            if dest not in self.files:
                return "the file is not part of the repository (git ignores it)"
        if fragment and dest.endswith(".md") and fragment not in self.anchors_of(dest):
            return f"{dest} has no anchor #{fragment}"
        return ""


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def check_links(rel: str, prose: list[tuple[int, str]], links: Links) -> list[Finding]:
    found = []
    for no, line in prose:
        for target in link_targets(line):
            if not target:
                found.append(Finding(rel, no, "link", "empty link target"))
            elif not EXTERNAL.match(target):
                problem = links.problem(rel, target)
                if problem:
                    found.append(Finding(rel, no, "link", f"{target}: {problem}"))
    return found


def check_block(rel: str, block: Block) -> list[Finding]:
    body = "\n".join(block.lines) + "\n"
    if block.info in SHELL_BLOCKS:
        proc = subprocess.run(
            ["/bin/sh", "-n"], input=body, capture_output=True, text=True, timeout=60, check=False
        )
        if proc.returncode != 0:
            message = (proc.stderr.strip().splitlines() or [f"exit {proc.returncode}"])[-1]
            where = re.search(r"line (\d+)", message)
            line = block.start + int(where.group(1)) - 1 if where else block.start
            return [Finding(rel, line, "shell", f"/bin/sh -n: {message}")]
    elif block.info == "json":
        try:
            json.loads(body)
        except ValueError as exc:
            line = block.start + getattr(exc, "lineno", 1) - 1
            return [Finding(rel, line, "json", f"invalid JSON: {getattr(exc, 'msg', exc)}")]
    return []


def is_gameport(word: str) -> bool:
    return word == "gameport" or (word.endswith("/gameport") and word != "/gameport")


def gameport_argvs(command: str) -> list[list[str]]:
    """The argument lists of every gameport invocation in one shell command line (raises ValueError)."""
    found: list[list[str]] = []
    current: list[str] | None = None
    command_position = True
    for word in shlex.split(command, comments=True):
        if word in SEPARATORS:
            command_position, current = True, None
        elif current is not None:
            if REDIRECT.match(word) and not ANGLE_WORD.match(word):
                current = None
            else:
                current.append(word)
        elif command_position and not (ASSIGNMENT.match(word) or word in WRAPPERS):
            command_position = False
            if is_gameport(word):
                current = []
                found.append(current)
    return found


def command_lines(text: str, inline: bool) -> list[tuple[int, str]]:
    """Shell command lines from fenced blocks (continuations joined), plus inline code spans if asked."""
    blocks, prose = split_markdown(text)
    found = []
    for block in blocks:
        if block.info not in COMMAND_BLOCKS:
            continue
        pending, start = "", 0
        for offset, line in enumerate(block.lines):
            if not pending:
                start = block.start + offset
                if block.info == "console" and not PROMPT.match(line):
                    continue
                line = PROMPT.sub("", line)
            if line.endswith("\\"):
                pending += line[:-1] + " "
                continue
            found.append((start, pending + line))
            pending = ""
        if pending:
            found.append((start, pending))
    if inline:
        found.extend((no, m.group(2)) for no, line in prose for m in INLINE_CODE.finditer(line))
    return found


def load_parser(root: Path) -> argparse.ArgumentParser:
    """gameport.cli.build_parser(). When the CLI has parse_argv() (it handles `--` and the cross-flag rules,
    such as one KEY=VALUE for `game set`), the parser carries it as gameport_parse_argv for parse_error()."""
    if not (root / "src" / "gameport" / "cli.py").is_file():
        raise LookupError("src/gameport/cli.py is missing, so gameport command lines cannot be parsed")
    sys.path.insert(0, str(root / "src"))
    try:
        cli = importlib.import_module("gameport.cli")
        parser = cli.build_parser()
    except Exception as exc:
        raise LookupError(f"gameport.cli.build_parser() failed: {type(exc).__name__}: {exc}") from exc
    parser.gameport_parse_argv = getattr(cli, "parse_argv", None)
    return parser


def parse_error(parser: argparse.ArgumentParser, argv: list[str]) -> str:
    """'' when argv parses as the CLI parses it (or only prints help or the version), else the complaint."""
    parse = getattr(parser, "gameport_parse_argv", None) or parser.parse_args
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            parse(argv)
    except SystemExit as exc:
        if exc.code in (0, None):
            return ""
        return (err.getvalue().strip().splitlines() or [f"exit {exc.code}"])[-1]
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return ""


def check_commands(
    rel: str, text: str, parser: argparse.ArgumentParser, inline: bool, first_line: int = 1
) -> list[Finding]:
    found = []
    for no, line in command_lines(text, inline):
        if "gameport" not in line:
            continue
        no += first_line - 1
        try:
            argvs = gameport_argvs(line)
        except ValueError as exc:
            if re.match(r"^\s*\S*gameport\s", line):
                found.append(Finding(rel, no, "command", f"cannot split {line.strip()!r}: {exc}"))
            continue
        for argv in argvs:
            problem = parse_error(parser, argv)
            if problem:
                found.append(
                    Finding(rel, no, "command", f"'gameport {' '.join(argv)}' does not parse: {problem}")
                )
    return found


def cli_markdown(root: Path) -> tuple[str, str]:
    """(stdout, '') of 'gameport help exit-codes --markdown', or ('', why it failed)."""
    main = root / "src" / "gameport_main.py"
    if not main.is_file():
        return "", "src/gameport_main.py is missing"
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, GAMEPORT_ROOT=state)
        cmd = [sys.executable, "-I", "-B", str(main), "help", "exit-codes", "--markdown"]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120, check=False)
    if proc.returncode != 0:
        return "", f"exit {proc.returncode}: {(proc.stderr.strip() or 'no output')[-300:]}"
    return proc.stdout, ""


def first_table(lines: list[str], start: int) -> tuple[int, list[str]]:
    """(index, rows) of the first Markdown table at or after lines[start]."""
    while start < len(lines) and not lines[start].lstrip().startswith("|"):
        start += 1
    end = start
    while end < len(lines) and lines[end].lstrip().startswith("|"):
        end += 1
    return start, lines[start:end]


def check_readme(root: Path) -> list[Finding]:
    try:
        codes = load_codes(json.loads((root / "data" / "exit-codes.json").read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        return [Finding("data/exit-codes.json", 0, "exit-codes", f"cannot read the exit codes: {exc}")]
    if not (root / README).is_file():
        return [Finding(README, 0, "exit-codes", "README.md is missing; it must document every exit code")]
    text = read_text(root / README)
    prose = split_markdown(text)[1]
    head = next((no for no, line in prose if HEADING.match(line) and EXIT_SECTION.search(line)), 0)
    if not head:
        why = "README.md has no exit-code section yet: add a heading such as '## Exit codes' with the table"
        return [Finding(README, 0, "exit-codes", why + " from 'gameport help exit-codes --markdown'")]
    have = anchors(text)
    found = [
        Finding(README, head, "exit-codes", f"no #exit-{c} anchor for {n}")
        for c, n in codes
        if f"exit-{c}" not in have
    ]
    output, problem = cli_markdown(root)
    if problem:
        return [
            *found,
            Finding(README, head, "exit-codes", f"'gameport help exit-codes --markdown' failed: {problem}"),
        ]
    lines = [line.rstrip() for line in text.splitlines()]
    start, table = first_table(lines, head)
    want = first_table([line.rstrip() for line in output.splitlines()], 0)[1]
    if table != want:
        diff = difflib.unified_diff(table, want, "README.md", "help exit-codes --markdown", n=0, lineterm="")
        detail = "\n    ".join(list(diff)[2:14])
        message = (
            "the first table under the exit-code heading differs from 'gameport help exit-codes --markdown'"
        )
        found.append(Finding(README, start + 1, "exit-codes", f"{message}:\n    {detail}"))
    return found


def check_online(urls: dict[str, tuple[str, int]]) -> list[Finding]:
    found = []
    for url, (rel, no) in sorted(urls.items()):
        status = ""
        for extra in (["-I"], ["-r", "0-0"]):
            cmd = [*CURL_STATUS, *extra, url]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
            status = proc.stdout.strip() or "000"
            if proc.returncode == 0 and status[:1] in "23":
                break
        else:
            found.append(Finding(rel, no, "url", f"{url} answered HTTP {status}"))
    return found


def check_file(rel: str, text: str, links: Links, parser: argparse.ArgumentParser | None) -> list[Finding]:
    blocks, prose = split_markdown(text)
    found = check_links(rel, prose, links)
    for block in blocks:
        found.extend(check_block(rel, block))
    if parser is not None and not rel.startswith(COMMAND_EXEMPT):
        found.extend(check_commands(rel, text, parser, inline=False))
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="repository to check (default: this checkout)")
    ap.add_argument("--online", action="store_true", help="also fetch every external http(s) URL in prose")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    files = list_files(root)
    findings: list[Finding] = []
    try:
        parser: argparse.ArgumentParser | None = load_parser(root)
    except LookupError as exc:
        parser = None
        findings.append(Finding("src/gameport/cli.py", 0, "command", str(exc)))
    links = Links(root, files)
    urls: dict[str, tuple[str, int]] = {}
    docs = [rel for rel in files if rel.endswith(".md")]
    for rel in docs:
        text = read_text(root / rel)
        findings.extend(check_file(rel, text, links, parser))
        if args.online:
            for no, line in split_markdown(text)[1]:
                for url in URL.findall(without_code(line)):
                    urls.setdefault(url.rstrip(".,;:!?"), (rel, no))
    findings.extend(check_readme(root))
    if args.online:
        findings.extend(check_online(urls))
    for finding in sorted(set(findings)):
        print(finding)
    print(f"check_docs: {len(docs)} Markdown files, {len(set(findings))} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
