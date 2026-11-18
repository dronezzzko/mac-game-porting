"""Prompts, the interactive switch, the JSON envelope and human output (DESIGN 5.1, 5.4)."""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Iterable
from typing import Any, TextIO

from gameport import paths
from gameport.errors import GameportError, normalize_choices

PATH_PROMPT = (
    "Drag the game's folder or its installer into this window, then press Return.\n"
    "(You can also paste a path or type one that starts with ~/)\n"
    "> "
)
ENVELOPE_KEYS = ("ok", "code", "name", "step", "message", "next_step", "choices", "log", "data")
PROMPT_ATTEMPTS = 3


def is_tty(stream: Any) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def detect_interactive(non_interactive: bool, stdin: Any, stdout: Any) -> bool:
    """Prompts happen only when stdin and stdout are terminals and --non-interactive is absent."""
    return not non_interactive and is_tty(stdin) and is_tty(stdout)


def strip_ticks(text: str) -> str:
    return text.replace("`", "")


def _next_step(value: str | dict[str, Any] | None) -> dict[str, Any]:
    step: dict[str, Any] = {"text": None, "command": None, "url": None}
    if isinstance(value, str):
        step["text"] = value
    elif isinstance(value, dict):
        step.update({key: value.get(key) for key in step})
    return step


def envelope(
    *,
    code: int,
    name: str,
    message: str | None,
    step: str | None = None,
    next_step: str | dict[str, Any] | None = None,
    choices: Iterable[Any] | None = None,
    log: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The one JSON object a --json run prints on stdout."""
    return {
        "ok": code == 0,
        "code": code,
        "name": name,
        "step": step,
        "message": message,
        "next_step": _next_step(next_step),
        "choices": normalize_choices(choices),
        "log": log,
        "data": data if data is not None else {},
    }


def error_envelope(err: GameportError, log: str | None = None) -> dict[str, Any]:
    step = err.next_step_dict()
    step["url"] = step.get("url") or err.docs_anchor()
    data = dict(err.data)
    if err.evidence:
        data.setdefault("evidence", list(err.evidence))
    return envelope(
        code=err.code,
        name=err.name,
        message=err.message,
        step=err.step,
        next_step=step,
        choices=err.choices,
        log=log,
        data=data,
    )


def display_command(command: str, repo: str | None, cwd: str | None) -> str:
    """Show `gameport ...` as a person can type it: bin/gameport in the checkout, else the full path."""
    if not repo or not command.startswith("gameport "):
        return command
    shim = os.path.join(repo, "bin", "gameport")
    here = os.path.realpath(cwd or os.getcwd())
    shown = os.path.relpath(shim, here) if os.path.realpath(repo) == here else shim
    return shlex.quote(shown) + command[len("gameport") :]


def format_error(
    err: GameportError, log: str | None = None, repo: str | None = None, cwd: str | None = None
) -> str:
    """Human output: what failed, the evidence, one next step, then the docs anchor last."""
    lines = [f"gameport: {err.message}" + (f" (step {err.step})" if err.step else "")]
    if err.evidence:
        lines.append("evidence:")
        lines.extend(f"  {line}" for line in err.evidence)
    if err.choices:
        lines.append("choices:")
        lines.extend(f"  {index}. {choice['label']}" for index, choice in enumerate(err.choices, 1))
    step = err.next_step_dict()
    if step.get("text"):
        lines.append(f"next step: {strip_ticks(step['text'])}")
    if step.get("command"):
        lines.append(f"  {display_command(step['command'], repo, cwd)}")
    if step.get("url"):
        lines.append(f"  {step['url']}")
    if log:
        lines.append(f"log: {log}")
    lines.append(f"docs: {err.docs_anchor()}")
    return "\n".join(lines) + "\n"


def render_data(data: dict[str, Any]) -> str:
    lines = []
    for key, value in data.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        lines.append(f"{key}: {value}")
    return "\n".join(lines)


class UI:
    """All terminal interaction. In JSON mode stdout gets exactly one envelope and out() is silent."""

    def __init__(
        self,
        *,
        json_mode: bool = False,
        interactive: bool = False,
        verbose: bool = False,
        quiet: bool = False,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        repo: str | None = None,
        cwd: str | None = None,
    ) -> None:
        self.json_mode = json_mode
        self.interactive = interactive
        self.verbose = verbose
        self.quiet = quiet
        self.stdin = stdin if stdin is not None else sys.stdin
        self.stdout = stdout if stdout is not None else sys.stdout
        self.stderr = stderr if stderr is not None else sys.stderr
        self.repo = repo
        self.cwd = cwd
        self.printed = False

    def out(self, text: str = "") -> None:
        """Result text for a person; silent in JSON mode, where the data travels in the envelope."""
        if self.json_mode:
            return
        self.stdout.write(f"{text}\n")
        self.stdout.flush()
        self.printed = True

    def _err(self, text: str) -> None:
        self.stderr.write(f"{text}\n")
        self.stderr.flush()

    def info(self, text: str) -> None:
        if not self.quiet:
            self._err(text)

    def warn(self, text: str) -> None:
        self._err(f"warning: {text}")

    def debug(self, text: str) -> None:
        if self.verbose:
            self._err(text)

    def emit_success(
        self,
        *,
        message: str | None,
        data: dict[str, Any],
        log: str | None = None,
        next_step: str | dict[str, Any] | None = None,
    ) -> None:
        if self.json_mode:
            self._json(envelope(code=0, name="OK", message=message, next_step=next_step, log=log, data=data))
            return
        if message:
            self.out(message)
        elif not self.printed and data:
            self.out(render_data(data))
        step = _next_step(next_step)
        if step["text"]:
            self.out(f"next step: {strip_ticks(step['text'])}")
        if step["command"]:
            self.out(f"  {display_command(step['command'], self.repo, self.cwd)}")

    def emit_error(self, err: GameportError, *, log: str | None = None) -> None:
        if self.json_mode:
            self._json(error_envelope(err, log))
            return
        self.stderr.write(format_error(err, log, self.repo, self.cwd))
        self.stderr.flush()

    def _json(self, obj: dict[str, Any]) -> None:
        """One line, always: a value JSON cannot encode (a Path, a set) is written as its str()."""
        self.stdout.write(json.dumps(obj, ensure_ascii=True, default=str) + "\n")
        self.stdout.flush()

    def _read(self, prompt: str) -> str | None:
        self.stderr.write(prompt)
        self.stderr.flush()
        line = self.stdin.readline()
        return line if line else None

    def prompt_path(self, *, error_name: str = "NEEDS_PATH") -> str:
        """The DESIGN 5.4 prompt; returns the raw line (the path normaliser strips it)."""
        if self.interactive:
            for _ in range(PROMPT_ATTEMPTS):
                line = self._read(PATH_PROMPT)
                if line is None:
                    break
                if line.strip():
                    return line
        raise GameportError(error_name, "no game folder or installer was given")

    def ask_text(
        self, question: str, *, error_name: str, next_step: str | dict[str, Any] | None = None
    ) -> str:
        if self.interactive:
            for _ in range(PROMPT_ATTEMPTS):
                line = self._read(f"{question} ")
                if line is None:
                    break
                if line.strip():
                    return line.strip()
        raise GameportError(error_name, question, next_step=next_step)

    def confirm_word(
        self,
        word: str,
        question: str,
        *,
        confirmed: Iterable[str] = (),
        error_name: str = "NEEDS_CONFIRMATION",
        next_step: str | dict[str, Any] | None = None,
        evidence: Iterable[str] | None = None,
    ) -> bool:
        """True when the person typed `word`, at the prompt or in a --confirm value they typed."""
        if word in set(confirmed or ()):
            return True
        if not self.interactive:
            raise GameportError(
                error_name, f"{question} (confirm by typing {word})", next_step=next_step, evidence=evidence
            )
        line = self._read(f"{question}\nType {word} to confirm: ")
        return line is not None and line.strip() == word

    def approve(
        self,
        question: str,
        *,
        yes: bool = False,
        error_name: str = "PENDING",
        next_step: str | dict[str, Any] | None = None,
    ) -> bool:
        """--yes approves; a terminal asks; else the named error. Never used for licences or deletions."""
        if yes:
            return True
        if not self.interactive:
            raise GameportError(
                error_name,
                f"{question} needs approval",
                next_step=next_step or "Rerun with `--yes` to approve the plan.",
            )
        line = self._read(f"{question} [y/N] ")
        return line is not None and line.strip().lower() in ("y", "yes")

    def choose(
        self,
        question: str,
        choices: Iterable[Any],
        *,
        error_name: str = "NEEDS_CHOICE",
        next_step: str | dict[str, Any] | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        items = normalize_choices(choices)
        if not items:
            raise ValueError("choose() needs at least one choice")
        if self.interactive:
            self._err(question)
            for index, item in enumerate(items, 1):
                self._err(f"  {index}. {item['label']}")
            for _ in range(PROMPT_ATTEMPTS):
                line = self._read(f"Choose 1-{len(items)}: ")
                if line is None:
                    break
                text = line.strip()
                if text.isdigit() and 1 <= int(text) <= len(items):
                    return items[int(text) - 1]
        raise GameportError(error_name, message or question, next_step=next_step, choices=items)


def resolve_game_path(
    ctx: Any, raw_paths: Iterable[str] | None, *, allow_foreign: bool = False, probe_contents: bool = True
) -> paths.Resolved:
    """The inspect/port path flow: one path from argv or the DESIGN 5.4 prompt; several -> choose
    (NEEDS_CHOICE without a terminal); a relative path only at a terminal, confirmed there.
    ctx needs ui, home, root and interactive (cwd is optional)."""
    cwd = getattr(ctx, "cwd", None) or os.getcwd()
    given = list(raw_paths or [])
    if len(given) > 1:
        options = []
        for raw in given:
            try:
                options.append(
                    paths.normalise(raw, home=ctx.home, cwd=cwd, interactive=ctx.interactive).resolved
                )
            except GameportError:
                options.append(raw)
        message = f"{len(given)} paths were given; pass exactly one"
        given = [
            ctx.ui.choose("Which one is the game?", list(dict.fromkeys(options)), message=message)["value"]
        ]
    raw = given[0] if given else ""
    if not raw.strip():
        if not ctx.interactive:
            raise GameportError("NEEDS_PATH", "no game folder or installer was given")
        raw = ctx.ui.prompt_path()
    where = {"home": ctx.home, "root": ctx.root, "cwd": cwd, "interactive": ctx.interactive}
    result = paths.resolve(raw, allow_foreign=allow_foreign, probe_contents=probe_contents, **where)
    if result.relative and not ctx.ui.approve(f"Use {result.resolved}?"):
        raise GameportError("NEEDS_PATH", "the path was not confirmed", next_step="Pass the full path.")
    return result
