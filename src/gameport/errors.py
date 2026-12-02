"""The exit-code table (data/exit-codes.json) and GameportError, the one error type handlers raise."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from typing import Any

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(REPO_DIR, "data")
EXIT_CODES_FILE = os.path.join(DATA_DIR, "exit-codes.json")
DOCS_ANCHOR = "README.md#exit-{code}"

_table: dict[str, Any] | None = None


def load_table() -> dict[str, Any]:
    global _table
    if _table is None:
        with open(EXIT_CODES_FILE, encoding="utf-8") as handle:
            _table = json.load(handle)
    return _table


def rows() -> list[dict[str, Any]]:
    return sorted(load_table()["codes"], key=lambda row: row["code"])


def row_for_name(name: str) -> dict[str, Any]:
    for row in load_table()["codes"]:
        if row["name"] == name:
            return row
    raise ValueError(f"unknown exit-code name {name!r} (see data/exit-codes.json)")


def row_for_code(code: int) -> dict[str, Any] | None:
    for row in load_table()["codes"]:
        if row["code"] == code:
            return row
    return None


def code_for(name: str) -> int:
    return int(row_for_name(name)["code"])


def docs_anchor(code: int) -> str:
    return DOCS_ANCHOR.format(code=code)


def next_step_for(name: str, override: str | dict[str, Any] | None = None) -> dict[str, Any]:
    """The {text, command, url} next step for an exit-code name; a str override replaces the text only. A
    concrete command without a text of its own also takes the place of the table's command (`<id>` and the
    like) where the table's text quotes it."""
    row = row_for_name(name)
    step = {"text": row.get("next_step"), "command": row.get("command"), "url": row.get("url")}
    if isinstance(override, str):
        step["text"] = override
    elif isinstance(override, dict):
        unknown = set(override) - set(step)
        if unknown:
            raise ValueError(f"next_step keys must be text, command or url, not {sorted(unknown)}")
        template, command = row.get("command"), override.get("command")
        if command and template and "text" not in override and step["text"]:
            step["text"] = step["text"].replace(f"`{template}`", f"`{command}`")
        step.update(override)
    return step


def normalize_choices(choices: Iterable[Any] | None) -> list[dict[str, Any]]:
    result = []
    for choice in choices or ():
        if isinstance(choice, dict):
            if "value" not in choice:
                raise ValueError(f"a choice needs a 'value': {choice!r}")
            item = dict(choice)
            item["value"] = str(item["value"])
            item.setdefault("label", item["value"])
        else:
            item = {"value": str(choice), "label": str(choice)}
        result.append(item)
    return result


def _as_lines(evidence: str | Iterable[str] | None) -> list[str]:
    if evidence is None:
        return []
    if isinstance(evidence, str):
        return evidence.splitlines() or [evidence]
    return [str(line) for line in evidence]


class GameportError(Exception):
    """A failure named by data/exit-codes.json; only cli.py turns it into the process exit status."""

    def __init__(
        self,
        name: str,
        message: str,
        next_step: str | dict[str, Any] | None = None,
        evidence: str | Iterable[str] | None = None,
        choices: Iterable[Any] | None = None,
        data: dict[str, Any] | None = None,
        step: str | None = None,
    ) -> None:
        row = row_for_name(name)
        if isinstance(next_step, dict):
            next_step_for(name, next_step)
        super().__init__(message)
        self.name = name
        self.code = int(row["code"])
        self.message = message
        self.next_step = next_step
        self.evidence = _as_lines(evidence)
        self.choices = normalize_choices(choices)
        self.data = dict(data or {})
        self.step = step

    def __str__(self) -> str:
        return f"{self.name} ({self.code}): {self.message}"

    def next_step_dict(self) -> dict[str, Any]:
        return next_step_for(self.name, self.next_step)

    def docs_anchor(self) -> str:
        return docs_anchor(self.code)


def _strip_ticks(text: str) -> str:
    return text.replace("`", "")


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_markdown() -> str:
    """The README exit-code table: one row per code, each carrying its #exit-<code> anchor."""
    lines = [
        "| Code | Name | Class | Raised when | Next step |",
        "|---|---|---|---|---|",
    ]
    for row in rows():
        anchor = f'<a id="exit-{row["code"]}"></a>{row["code"]}'
        cells = [anchor, f"`{row['name']}`", row["class"], row["when"], row["next_step"]]
        lines.append("| " + " | ".join(_cell(str(cell)) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def render_text() -> str:
    width = max(len(row["name"]) for row in rows())
    lines = []
    for row in rows():
        lines.append(f"{row['code']:>3}  {row['name']:<{width}}  {_strip_ticks(row['next_step'])}")
    return "\n".join(lines) + "\n"
