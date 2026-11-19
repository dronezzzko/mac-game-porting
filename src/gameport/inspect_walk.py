"""The bounded, read-only walk of a game folder and read-only file access (DESIGN 8.1 step 2, 7.4).

The walk uses os.scandir through paths.LocalFS (the tests' seam), never follows a symbolic link, stops at
200,000 entries (more is refused with 33, as the path check does), at depth 12, at the caller's --max-files
and at a time budget. Files are opened O_RDONLY with O_NOFOLLOW and O_NONBLOCK and must be regular files;
nothing is ever written.
"""

from __future__ import annotations

import os
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO, Callable

from gameport import paths
from gameport.errors import GameportError
from gameport.log import redact

MAX_ENTRIES = paths.MAX_ENTRIES
MAX_DEPTH = paths.MAX_DEPTH
OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
CLOCK_EVERY = 256


@dataclass(frozen=True)
class FileEntry:
    rel: str
    size: int
    depth: int

    @property
    def name(self) -> str:
        return self.rel.rsplit("/", 1)[-1]

    @property
    def folder(self) -> str:
        return self.rel.rsplit("/", 1)[0] if "/" in self.rel else ""

    @property
    def ext(self) -> str:
        name = self.name
        return name.rsplit(".", 1)[1].lower() if "." in name else ""


@dataclass
class Walk:
    folder: str
    files: list[FileEntry] = field(default_factory=list)
    dirs: list[str] = field(default_factory=list)
    entries: int = 0
    links: int = 0
    unreadable: int = 0
    total_bytes: int = 0
    truncated: list[str] = field(default_factory=list)

    def paths(self) -> list[str]:
        """Every file path, then every folder path with a trailing slash, for the name rules."""
        return [f.rel for f in self.files] + [d + "/" for d in self.dirs]


def walk(
    folder: str,
    *,
    max_files: int | None = None,
    seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    fs: paths.LocalFS | None = None,
    home: str | None = None,
) -> Walk:
    """Walk folder depth first in name order. More than MAX_ENTRIES entries without --max-files raises
    PATH_FORBIDDEN (33); a --max-files limit, the depth limit or the time budget truncate the walk."""
    fs = fs or paths.LocalFS()
    limit = min(max_files, MAX_ENTRIES) if max_files else MAX_ENTRIES
    deadline = clock() + seconds if seconds else None
    result = Walk(folder)
    stack: list[tuple[str, str, int]] = [(folder, "", 0)]
    while stack:
        current, rel, depth = stack.pop()
        try:
            entries = sorted(fs.scandir(current), key=lambda e: e.name, reverse=True)
        except PermissionError as exc:
            if not rel:
                raise paths._permission_error(exc.errno, folder, home or "") from exc
            result.unreadable += 1
            continue
        except OSError:
            result.unreadable += 1
            continue
        for entry in reversed(entries):
            if result.entries >= limit:
                if limit == MAX_ENTRIES:
                    shown = redact(folder, home)
                    raise GameportError("PATH_FORBIDDEN", f"{shown} holds more than {MAX_ENTRIES:,} files")
                result.truncated.append(f"stopped at --max-files {limit}")
                return result
            result.entries += 1
            if deadline is not None and result.entries % CLOCK_EVERY == 0 and clock() > deadline:
                result.truncated.append(f"stopped after the {seconds:g} s time budget")
                return result
            child = f"{rel}/{entry.name}" if rel else entry.name
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                result.unreadable += 1
                continue
            if stat.S_ISLNK(info.st_mode):
                result.links += 1
            elif stat.S_ISDIR(info.st_mode):
                result.dirs.append(child)
                if depth < MAX_DEPTH:
                    stack.append((entry.path, child, depth + 1))
                elif f"depth limit {MAX_DEPTH}" not in result.truncated:
                    result.truncated.append(f"depth limit {MAX_DEPTH}")
            elif stat.S_ISREG(info.st_mode):
                result.files.append(FileEntry(child, info.st_size, depth))
                result.total_bytes += info.st_size
    return result


@contextmanager
def open_read_only(path: str) -> Iterator[BinaryIO]:
    """A regular file opened read-only, without following a final symbolic link or blocking on a FIFO."""
    fd = os.open(path, OPEN_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"not a regular file: {path}")
        handle = os.fdopen(fd, "rb", buffering=0)
    except BaseException:
        os.close(fd)
        raise
    with handle:
        yield handle  # type: ignore[misc]


def read_head(path: str, size: int) -> bytes:
    with open_read_only(path) as handle:
        return bytes(handle.read(size))


def read_tail(path: str, size: int) -> bytes:
    with open_read_only(path) as handle:
        end = os.fstat(handle.fileno()).st_size
        handle.seek(max(end - size, 0))
        return bytes(handle.read(size))


def join(folder: str, rel: str) -> str:
    return os.path.join(folder, *rel.split("/"))
