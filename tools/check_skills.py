"""Skill checks (DESIGN.md §13 and §14.2 "skills", with the O1 and O3 overrides).

Every .claude/skills/<name>/SKILL.md: the five gameport skills exist; the frontmatter parses as a strict YAML
subset with fields from Claude Code's allowlist; name, description, argument-hint and invocation control
follow the rules; allowed-tools pre-approve only real, non-destructive gameport subcommands; the body runs
inline, has no '!' injection, links only to files that exist, and every gameport command line in it parses.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_docs import EXTERNAL, check_commands, link_targets, load_parser, split_markdown  # noqa: E402
from scan_repo import ROOT, Finding  # noqa: E402

SKILLS = ".claude/skills"
REQUIRED = ("gameport", "gameport-setup", "gameport-troubleshoot", "gameport-tune", "gameport-update")
USER_ONLY = ("gameport-setup", "gameport-update")
FIELDS = (
    "name",
    "description",
    "when_to_use",
    "argument-hint",
    "arguments",
    "disable-model-invocation",
    "user-invocable",
    "allowed-tools",
    "disallowed-tools",
    "model",
    "effort",
    "context",
    "agent",
    "background",
    "hooks",
    "paths",
    "shell",
    "metadata",
    "license",
    "compatibility",
)
SPEC_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME, MAX_DESCRIPTION, MAX_BODY_LINES = 64, 1024, 500
SKILL_DIR = "${CLAUDE_SKILL_DIR}/"
TOOL_PREFIX = "Bash(" + SKILL_DIR + "../../../bin/gameport "
DESTRUCTIVE = (
    ("uninstall",),
    ("game", "delete"),
    ("gptk", "remove"),
    ("runtime", "remove"),
    ("store", "steam", "remove"),
)
LICENCE_FLAGS = ("--accept-gptk-license", "--agree-rosetta-license", "--accept-installer-eula")
INJECTION = re.compile(r"!`|^\s*(?:`{3,}|~{3,})\s*!")
LOCAL_REF = re.compile(r"(?<![\w/.-])((?:references|scripts)/[\w.-]*\w)")
KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(?:[ \t]+(.*?))?[ \t]*$")
ITEM = re.compile(r"^[ \t]*-(?:[ \t]+(.*?))?[ \t]*$")


class Scalar(NamedTuple):
    text: str
    quoted: bool
    line: int


class YamlError(ValueError):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(message)
        self.line = line


def scalar(raw: str, no: int) -> Scalar:
    """One YAML scalar: single-quoted, double-quoted (JSON escapes) or plain."""
    if raw[0] == "'":
        match = re.fullmatch(r"'((?:[^']|'')*)'(?:[ \t]+#.*)?", raw)
        if not match:
            raise YamlError(no, "malformed single-quoted string")
        return Scalar(match.group(1).replace("''", "'"), True, no)
    if raw[0] == '"':
        match = re.fullmatch(r'"((?:[^"\\]|\\.)*)"(?:[ \t]+#.*)?', raw)
        if not match:
            raise YamlError(no, "malformed double-quoted string")
        try:
            return Scalar(json.loads(f'"{match.group(1)}"'), True, no)
        except ValueError:
            raise YamlError(no, "unsupported escape in a double-quoted string") from None
    if raw[0] in "[{":
        raise YamlError(no, f"{raw[:24]!r} is a YAML flow collection, not a string: quote it")
    if raw[0] in "]}&*!|>%@`," or re.match(r"[-?:](?:[ \t]|$)", raw):
        raise YamlError(no, f"unsupported YAML syntax at {raw[:24]!r}: quote the value")
    text = re.split(r"[ \t]+#", raw, maxsplit=1)[0].rstrip()
    if re.search(r":(?:[ \t]|$)", text):
        raise YamlError(no, "a ': ' inside an unquoted value is invalid YAML: quote the value")
    return Scalar(text, False, no)


def parse_frontmatter(text: str) -> tuple[dict[str, Scalar | list[Scalar] | None], dict[str, int], int]:
    """(fields, line of each field, index of the first body line); raises YamlError."""
    lines = text.split("\n")
    if lines[0].rstrip("\r") != "---":
        raise YamlError(1, "SKILL.md must start with a '---' line that opens the frontmatter")
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"), 0)
    if not end:
        raise YamlError(1, "the frontmatter has no closing '---' line")
    data: dict[str, Scalar | list[Scalar] | None] = {}
    lists: dict[str, list[Scalar]] = {}
    where: dict[str, int] = {}
    pending = ""
    for no in range(2, end + 1):
        raw = lines[no - 1].rstrip("\r")
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = raw[: len(raw) - len(raw.lstrip())]
        if "\t" in indent:
            raise YamlError(no, "tab indentation is not allowed in YAML")
        item = ITEM.match(raw)
        if item and pending:
            if not item.group(1):
                raise YamlError(no, "empty list item")
            lists[pending].append(scalar(item.group(1), no))
            continue
        if indent:
            raise YamlError(no, "unsupported indented line: only '- item' lists under a key are allowed")
        match = KEY.match(raw)
        if not match:
            raise YamlError(no, "expected 'key: value'")
        name, value = match.group(1), match.group(2)
        if name in data:
            raise YamlError(no, f"duplicate key {name!r}")
        where[name] = no
        if value is None or value.startswith("#"):
            lists[name], pending = [], name
            data[name] = lists[name]
        else:
            data[name], pending = scalar(value, no), ""
    for name, items in lists.items():
        if not items:
            data[name] = None
    return data, where, end + 1


def _text(value: object) -> str | None:
    return value.text if isinstance(value, Scalar) else None


def _plain(value: object, word: str) -> bool:
    return isinstance(value, Scalar) and not value.quoted and value.text == word


def _walk(
    parser: argparse.ArgumentParser, words: list[str]
) -> tuple[list[str], argparse.ArgumentParser, bool]:
    path: list[str] = []
    for word in words:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not subs or word not in subs[0].choices:
            break
        parser = subs[0].choices[word]
        path.append(word)
    nested = any(isinstance(a, argparse._SubParsersAction) for a in parser._actions)
    return path, parser, nested


def tool_problem(entry: str, parser: argparse.ArgumentParser | None) -> str:
    """Why an allowed-tools entry is not allowed, or ''."""
    if not (entry.startswith(TOOL_PREFIX) and entry.endswith(" *)")):
        return f"must be {TOOL_PREFIX}<subcommand> *)"
    words = entry[len(TOOL_PREFIX) : -3].split()
    if any(w.split("=")[0] in LICENCE_FLAGS for w in words):
        return "pre-approves a licence flag; only the user accepts licences"
    bare = tuple(w for w in words if not w.startswith("-"))
    if any(bare[: len(d)] == d for d in DESTRUCTIVE):
        return "pre-approves a destructive subcommand; the user runs it in Terminal"
    if parser is None:
        return ""
    path, leaf, nested = _walk(parser, words)
    if not path:
        return f"{(words or ['(nothing)'])[0]!r} is not a gameport subcommand"
    if nested:
        return f"'{' '.join(path)}' has subcommands of its own; name one"
    for word in words[len(path) :]:
        if not word.startswith("-") or word.split("=")[0] not in leaf._option_string_actions:
            return f"{word!r} is not an option of 'gameport {' '.join(path)}'"
    return ""


def check_fields(rel: str, folder: str, meta: dict[str, object], where: dict[str, int]) -> list[Finding]:
    found: list[Finding] = []

    def bad(field: str, message: str) -> None:
        found.append(Finding(rel, where.get(field, 1), "frontmatter", message))

    for field in meta:
        if field not in FIELDS:
            bad(field, f"unknown field {field!r}: not one of Claude Code's 20 skill fields (claudecode-09)")
    if "when_to_use" in meta:
        bad("when_to_use", "no when_to_use field: put the trigger words in the description (DESIGN.md §13.1)")
    name = _text(meta.get("name"))
    if name is None:
        bad("name", "name is missing")
    elif name != folder:
        bad("name", f"name {name!r} differs from its folder {folder!r}")
    elif len(name) > MAX_NAME or not NAME_RE.match(name) or "anthropic" in name or "claude" in name:
        bad(
            "name", f"name {name!r} breaks the rules: a-z, 0-9, single hyphens, {MAX_NAME} characters at most"
        )
    description = _text(meta.get("description"))
    if not description:
        bad("description", "description is missing or not a string")
    else:
        if len(description) > MAX_DESCRIPTION:
            bad(
                "description",
                f"description has {len(description)} characters; the limit is {MAX_DESCRIPTION}",
            )
        if "<" in description or ">" in description:
            bad("description", "description contains '<' or '>' (claudecode-11)")
        if "Use when" not in description:
            bad("description", "description needs a 'Use when ...' sentence with the words users type")
    hint = meta.get("argument-hint")
    if "argument-hint" in meta and not (isinstance(hint, Scalar) and hint.quoted):
        bad("argument-hint", "argument-hint must be a quoted string (DESIGN.md §13.1)")
    invocation = meta.get("disable-model-invocation")
    if folder in USER_ONLY and not _plain(invocation, "true"):
        bad(
            "disable-model-invocation",
            f"{folder} is user-only: it needs 'disable-model-invocation: true' (O3)",
        )
    elif (
        folder in REQUIRED
        and folder not in USER_ONLY
        and invocation is not None
        and not _plain(invocation, "false")
    ):
        bad("disable-model-invocation", f"{folder} stays model-invocable: drop disable-model-invocation (O3)")
    if _text(meta.get("context")) == "fork":
        bad("context", "context: fork is not allowed: the skill runs inline so it can ask (claudecode-30)")
    return found


def tool_entries(value: object) -> list[tuple[str, int]]:
    """(entry, line) for a block list, or for a space-separated string of entries."""
    if isinstance(value, list):
        return [(item.text, item.line) for item in value]
    if isinstance(value, Scalar):
        return [(entry, value.line) for entry in re.findall(r"[^\s(]+(?:\([^)]*\))?", value.text)]
    return []


def check_body(
    rel: str, folder: Path, body: list[str], first: int, parser: argparse.ArgumentParser | None
) -> list[Finding]:
    found = []
    if len(body) >= MAX_BODY_LINES:
        found.append(
            Finding(rel, first, "body", f"the body has {len(body)} lines; keep it under {MAX_BODY_LINES}")
        )
    for offset, line in enumerate(body):
        if INJECTION.search(line):
            found.append(
                Finding(rel, first + offset, "body", "'!' command injection is not allowed (claudecode-28)")
            )
        for ref in LOCAL_REF.findall(line.replace(SKILL_DIR, "")):
            if not (folder / ref).exists():
                found.append(
                    Finding(rel, first + offset, "body", f"refers to {ref}, which is not in the skill folder")
                )
    text = "\n".join(body)
    for no, line in split_markdown(text)[1]:
        for target in link_targets(line):
            path = urllib.parse.unquote(target.partition("#")[0])
            if path and not EXTERNAL.match(path) and not (folder / path).exists():
                found.append(Finding(rel, first + no - 1, "body", f"links to {target}, which does not exist"))
    if parser is not None:
        found.extend(check_commands(rel, text, parser, inline=True, first_line=first))
    return found


def check_skill(
    root: Path, folder: str, parser: argparse.ArgumentParser | None, notes: list[str]
) -> list[Finding]:
    rel = f"{SKILLS}/{folder}/SKILL.md"
    if not (root / rel).is_file():
        return [Finding(rel, 0, "skill", "missing")]
    text = (root / rel).read_text(encoding="utf-8")
    try:
        meta, where, body_start = parse_frontmatter(text)
    except YamlError as exc:
        return [Finding(rel, exc.line, "frontmatter", str(exc))]
    found = check_fields(rel, folder, dict(meta), where)
    for entry, line in tool_entries(meta.get("allowed-tools")):
        problem = tool_problem(entry, parser)
        if problem:
            found.append(Finding(rel, line, "allowed-tools", f"{entry}: {problem}"))
    extra = [field for field in meta if field in FIELDS and field not in SPEC_FIELDS]
    if extra:
        notes.append(f"{folder}: Claude Code fields outside the Agent Skills spec: {', '.join(extra)}")
    body = text.split("\n")[body_start:]
    if body and not body[-1]:
        body.pop()
    found.extend(check_body(rel, root / SKILLS / folder, body, body_start + 1, parser))
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="repository to check (default: this checkout)")
    root = ap.parse_args(argv).root.resolve()
    findings: list[Finding] = []
    try:
        parser: argparse.ArgumentParser | None = load_parser(root)
    except LookupError as exc:
        parser = None
        findings.append(
            Finding("src/gameport/cli.py", 0, "skill", f"{exc}; allowed-tools need the real parser")
        )
    skills = root / SKILLS
    folders = {p.name for p in skills.iterdir() if p.is_dir()} if skills.is_dir() else set()
    notes: list[str] = []
    for folder in sorted(folders | set(REQUIRED)):
        findings.extend(check_skill(root, folder, parser, notes))
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    for finding in findings:
        print(finding)
    print(f"check_skills: {len(folders | set(REQUIRED))} skills, {len(findings)} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
