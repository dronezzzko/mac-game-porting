"""Per-command log files under <root>/logs/cli/ and the home-folder redaction helper."""

from __future__ import annotations

import contextlib
import datetime
import os
import re
import traceback
from collections.abc import Iterable
from typing import Any, Callable

MAX_BUFFERED_LINES = 5000


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def utc_stamp(when: datetime.datetime | None = None) -> str:
    return (when or utc_now()).strftime("%Y%m%dT%H%M%SZ")


def utc_iso(when: datetime.datetime | None = None) -> str:
    return (when or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact(text: str, home: str | None) -> str:
    """Replace the home folder (as given and as resolved) with ~ wherever it starts a path."""
    if not text or not home:
        return text
    homes = {home.rstrip("/")}
    real = os.path.realpath(home).rstrip("/")
    if real:
        homes.add(real)
    for prefix in sorted((h for h in homes if len(h) > 1), key=len, reverse=True):
        text = re.sub(re.escape(prefix) + r"(?![A-Za-z0-9._-])", "~", text)
    return text


def command_slug(words: Iterable[str]) -> str:
    slug = "-".join(w for w in words if w)
    return re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-") or "gameport"


class CommandLog:
    """Buffers lines until <root>/layout.json exists, then appends them to <root>/logs/cli/<UTC>-<cmd>.log.

    Waiting for layout.json means a folder that is not (yet) a gameport root, such as a game folder named by
    a mistaken --root, never gets a logs/ folder.
    """

    def __init__(
        self,
        host: Any,
        root: str,
        command: str,
        *,
        home: str | None = None,
        echo: Callable[[str], None] | None = None,
        when: datetime.datetime | None = None,
    ) -> None:
        self.host = host
        self.root = root
        self.command = command_slug(command.split())
        self.home = home
        self.echo = echo
        self.stamp = utc_stamp(when)
        self.path: str | None = None
        self._file: Any = None
        self._buffer: list[str] = []
        self._busy = False
        self._closed = False
        self.failure: str | None = None

    def _target(self) -> str:
        folder = os.path.join(self.root, "logs", "cli")
        path = os.path.join(folder, f"{self.stamp}-{self.command}.log")
        if os.path.lexists(path):
            path = os.path.join(folder, f"{self.stamp}-{self.command}-{os.getpid()}.log")
        return path

    def _try_open(self) -> None:
        if self._file is not None or self._closed or self.failure or getattr(self.host, "dry_run", False):
            return
        if not os.path.isfile(os.path.join(self.root, "layout.json")):
            return
        path = self._target()
        try:
            self._file = self.host.open_append(path)
            self._file.writelines(self._buffer)
            self._file.flush()
        except OSError as exc:
            self._give_up(exc)
            return
        self.path = path
        self._buffer = []

    def _give_up(self, exc: OSError) -> None:
        """A log that cannot be written never fails the command: keep buffering and remember why."""
        self.failure = f"{type(exc).__name__}: {exc}"
        if self._file is not None:
            with contextlib.suppress(OSError):
                self._file.close()
        self._file = None
        self.path = None

    def write(self, message: str, level: str = "info") -> None:
        text = redact(str(message), self.home)
        stamp = utc_iso()
        lines = [f"{stamp} {level:<5} {part}\n" for part in (text.splitlines() or [""])]
        if self.echo is not None:
            for part in text.splitlines() or [""]:
                self.echo(part)
        if self._busy:
            self._buffer.extend(lines)
            return
        self._busy = True
        try:
            self._try_open()
            if self._file is not None:
                try:
                    self._file.writelines(lines)
                    self._file.flush()
                    return
                except OSError as exc:
                    self._give_up(exc)
            self._buffer.extend(lines)
            del self._buffer[:-MAX_BUFFERED_LINES]
        finally:
            self._busy = False

    def info(self, message: str) -> None:
        self.write(message, "info")

    def warn(self, message: str) -> None:
        self.write(message, "warn")

    def error(self, message: str) -> None:
        self.write(message, "error")

    def exception(self, exc: BaseException) -> None:
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.write(text.rstrip("\n"), "error")

    def buffered(self) -> list[str]:
        return list(self._buffer)

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
        self._closed = True
