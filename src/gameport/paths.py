"""The user-path normaliser and classifier (DESIGN 5.4, 14.3).

It never globs, never lists a parent folder and never searches the disk: it only looks up the readings of
what the user gave, the fixed names system.reg and dosdevices in that path's own ancestors, and (for a
folder) a bounded walk inside that folder to find one Windows program.
"""

from __future__ import annotations

import collections
import errno
import fcntl
import os
import re
import shlex
import stat
import struct
import unicodedata
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any

from gameport.errors import GameportError
from gameport.log import redact

MAX_ENTRIES = 200_000
MAX_DEPTH = 12
OLE_MAGIC = b"\xd0\xcf\x11\xe0"
REFUSED_EXACT = ("/", "/Users", "/Applications", "/System", "/Library", "/Volumes")
REFUSED_TREES = ("/System",)
BIDI = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
ZERO_WIDTH = frozenset("\u200b\u200c\u200d\u2060\ufeff")
WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\[^\\/]+[\\/])")
INSTALLER_PART = re.compile(r"^(?P<stem>.+)-\d+\.bin$", re.IGNORECASE)
F_GETPATH = getattr(fcntl, "F_GETPATH", None)
EXTRACT_FIRST = "Mount or extract it first, then give the game folder or installer inside it."
UNSUPPORTED_HINTS = {
    ".app": "This is a macOS app, not a Windows game: give the Windows game's folder or installer.",
    ".pkg": "This is a macOS installer package, not a Windows game.",
    ".lnk": "This is a Windows shortcut: give the game's folder or its .exe instead.",
    ".dll": "This is a library the game loads, not the game: give the game's folder or its .exe.",
    ".bat": "This is a Windows batch script: give the game's folder or the .exe it starts.",
    ".cmd": "This is a Windows batch script: give the game's folder or the .exe it starts.",
    ".sh": "This is a shell script, not a Windows game: give the Windows game's folder or installer.",
    **{
        ext: EXTRACT_FIRST
        for ext in (".dmg", ".iso", ".zip", ".rar", ".7z", ".tar", ".tgz", ".gz", ".bz2", ".xz")
    },
}
OTHER_FILE_HINT = "Give the game's folder, its Windows .exe or its installer."
WINDOWS_PATH_HINT = "That is a Windows path: give the macOS path instead (drag the folder from Finder)."
CONTROL_HINT = "The path holds a line break or invisible characters: drag the folder from Finder again."


class LocalFS:
    """Read-only file-system access. Tests subclass it to simulate a macOS privacy denial (EPERM)."""

    def stat(self, path: str) -> os.stat_result:
        return os.stat(path)

    def exists(self, path: str) -> bool:
        try:
            self.stat(path)
        except (OSError, ValueError):
            return False
        return True

    def canonical(self, path: str) -> str:
        """The real path with each name spelled as stored on disk (F_GETPATH), else os.path.realpath."""
        real = os.path.realpath(path)
        if F_GETPATH is None:
            return real
        try:
            mode = self.stat(real).st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                return real
            fd = os.open(real, os.O_RDONLY | os.O_NONBLOCK)
        except (OSError, ValueError):
            return real
        try:
            raw = fcntl.fcntl(fd, F_GETPATH, bytes(1024))
            return os.fsdecode(raw.split(b"\0", 1)[0]) or real
        except OSError:
            return real
        finally:
            os.close(fd)

    def read_at(self, path: str, offset: int, size: int) -> bytes:
        with open(path, "rb") as handle:
            handle.seek(offset)
            return handle.read(size)

    def scandir(self, path: str) -> list[os.DirEntry]:
        with os.scandir(path) as entries:
            return list(entries)


@dataclass
class Resolved:
    received: str
    reading: str
    path: str
    resolved: str
    readings_tried: list[str]
    relative: bool = False
    kind: str = ""
    folder: str = ""
    file: str | None = None
    exe: str | None = None
    folder_refused: str | None = None
    foreign: str | None = None
    found: dict[str, Any] = field(default_factory=dict)

    def input_json(self) -> dict[str, Any]:
        return {
            "received": self.received,
            "resolved": self.resolved,
            "readings_tried": list(self.readings_tried),
        }

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _strip(raw: str) -> str:
    text = raw[:-2] if raw.endswith("\r\n") else raw[:-1] if raw.endswith(("\n", "\r")) else raw
    return text.strip(" \t")


def _unstripped(raw: str) -> list[str]:
    once = raw[:-2] if raw.endswith("\r\n") else raw[:-1] if raw.endswith(("\n", "\r")) else raw
    return list(dict.fromkeys(c for c in (raw, once) if c and c != _strip(raw)))


def _unquote_outer(text: str) -> str | None:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        inner = text[1:-1]
        return re.sub(r'\\([\\"$`])', r"\1", inner) if text[0] == '"' else inner
    return None


def _unescape_outside_quotes(text: str) -> str:
    out, index = [], 0
    while index < len(text):
        char = text[index]
        if char in "'\"":
            end = text.find(char, index + 1)
            if end != -1:
                out.append(text[index : end + 1])
                index = end + 1
                continue
        if char == "\\" and index + 1 < len(text):
            out.append(text[index + 1])
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _file_url(text: str) -> str | None:
    if text[:7].lower() != "file://":
        return None
    parts = urllib.parse.urlsplit(text)
    if parts.netloc.lower() not in ("", "localhost"):
        return None
    return urllib.parse.unquote(parts.path) or None


def _expand(text: str, home: str) -> str:
    if text == "~":
        return home
    if text.startswith("~/"):
        return os.path.join(home, text[2:])
    return text


def readings(base: str, home: str) -> list[str]:
    """DESIGN 5.4 step 3, in order: as given; outer quotes removed; backslash escapes removed; a file:// URL;
    then the NFC and NFD form of each. A leading ~ or ~/ is expanded in every reading."""
    forms = [base]
    unquoted = _unquote_outer(base)
    if unquoted is not None:
        forms.append(unquoted)
    forms += [_unescape_outside_quotes(form) for form in list(forms)]
    forms += [url for url in (_file_url(form) for form in list(forms)) if url]
    expanded = [_expand(form, home) for form in forms]
    expanded += [unicodedata.normalize(kind, form) for form in list(expanded) for kind in ("NFC", "NFD")]
    return list(dict.fromkeys(expanded))


def _has_forbidden(text: str) -> bool:
    return any(unicodedata.category(c) == "Cc" or c in BIDI or c in ZERO_WIDTH for c in text)


def _permission_error(err_no: int | None, path: str, home: str) -> GameportError:
    shown = redact(path, home)
    if err_no == errno.EPERM:
        return GameportError(
            "NEEDS_FILES_ACCESS", f"macOS did not allow reading {shown}", evidence=[f"EPERM: {shown}"]
        )
    return GameportError(
        "PATH_NO_PERMISSION",
        f"no permission to read {shown}",
        evidence=[f"EACCES: {shown}"],
        next_step={"command": f"ls -ld {shlex.quote(os.path.dirname(path) or path)}"},
    )


def _with_input(err: GameportError, data: dict[str, Any]) -> GameportError:
    err.data.setdefault("input", data)
    return err


class _Lookup:
    """Where readings point: absolute ones as given, relative ones (only at a terminal) under cwd."""

    def __init__(self, home: str, cwd: str, interactive: bool, fs: LocalFS) -> None:
        self.home, self.cwd, self.interactive, self.fs = home, cwd, interactive, fs

    def absolute(self, reading: str) -> str | None:
        expanded = _expand(reading, self.home)
        if expanded.startswith("/"):
            return expanded
        return os.path.join(self.cwd, expanded) if self.interactive else None

    def exists(self, reading: str) -> bool:
        path = self.absolute(reading)
        return path is not None and self.fs.exists(path)

    def found(self, raw: str, reading: str, tried: list[str]) -> Resolved:
        path = self.absolute(reading) or reading
        relative = not _expand(reading, self.home).startswith("/")
        return Resolved(raw, reading, path, self.fs.canonical(path), tried, relative=relative)

    def hits(self, readings: list[str]) -> tuple[list[str], tuple[int | None, str] | None]:
        """One reading per distinct existing file (device and inode), and the first permission denial."""
        by_identity: dict[tuple[int, int], str] = {}
        denied = None
        for reading in readings:
            path = self.absolute(reading)
            if path is None:
                continue
            try:
                st = self.fs.stat(path)
            except PermissionError as exc:
                denied = denied or (exc.errno, path)
                continue
            except (OSError, ValueError):
                continue
            by_identity.setdefault((st.st_dev, st.st_ino), reading)
        return list(by_identity.values()), denied

    def canonical(self, reading: str) -> str:
        return self.fs.canonical(self.absolute(reading) or reading)


def normalise(
    raw: str, *, home: str, cwd: str | None = None, interactive: bool = False, fs: LocalFS | None = None
) -> Resolved:
    """The one existing path the user meant, else 21, 22, 16, 30, 31 or 32 (DESIGN 5.4 steps 1-6)."""
    look = _Lookup(home, cwd or os.getcwd(), interactive, fs or LocalFS())
    for candidate in _unstripped(raw):
        if look.exists(candidate):
            return look.found(raw, candidate, [candidate])
    base = _strip(raw)
    if not base:
        raise GameportError("NEEDS_PATH", "no game folder or installer was given")
    if _has_forbidden(base):
        if look.exists(base):
            return look.found(raw, base, [base])
        info = {"received": raw, "resolved": None, "readings_tried": [base]}
        message = "the path contains a line break or invisible control characters"
        raise GameportError("PATH_UNSUPPORTED", message, next_step=CONTROL_HINT, data={"input": info})
    tried = readings(base, home)
    hits, denied = look.hits(tried)
    if len(hits) == 1:
        return look.found(raw, hits[0], tried)
    info = {"received": raw, "resolved": None, "readings_tried": tried}
    if hits:
        choices = [look.canonical(reading) for reading in hits]
        message = "the path can be read in more than one way"
        raise GameportError("NEEDS_CHOICE", message, choices=choices, data={"input": info})
    raise _with_input(_nothing_found(base, tried, denied, look), info)


def _nothing_found(base: str, tried: list[str], denied: Any, look: _Lookup) -> GameportError:
    """Why no reading exists: a Windows path, several dragged items, a denial, a relative path, or nothing."""
    if WINDOWS_PATH.match(_unquote_outer(base) or base):
        return GameportError("PATH_UNSUPPORTED", "that is a Windows path", next_step=WINDOWS_PATH_HINT)
    several = _several_items(base, look)
    if len(several) > 1:
        message = f"{len(several)} paths were given; pass exactly one"
        return GameportError("NEEDS_CHOICE", message, choices=several)
    if denied is not None:
        return _permission_error(denied[0], denied[1], look.home)
    if all(look.absolute(reading) is None for reading in tried):
        return GameportError(
            "PATH_NOT_FOUND",
            "a relative path can only be used in Terminal: give the full path starting with / or ~/",
            next_step="Pass the full path: drag the folder or installer from Finder.",
        )
    return GameportError("PATH_NOT_FOUND", f"nothing exists at {redact(base, look.home)}", evidence=tried)


def _several_items(base: str, look: _Lookup) -> list[str]:
    """Two dragged items arrive as one line of shell-escaped paths separated by spaces."""
    try:
        tokens = shlex.split(base)
    except ValueError:
        return []
    if len(tokens) < 2:
        return []
    return [look.canonical(token) for token in look.hits(tokens)[0]]


def refused_reason(path: str, *, root: str | None = None, home: str | None = None) -> str | None:
    """Why a folder may not be used as a game source (33), or None."""
    target = os.path.normpath(path)
    if target in REFUSED_EXACT or any(target.startswith(tree + "/") for tree in REFUSED_TREES):
        return f"{target} is a system folder"
    if home and target in {os.path.normpath(home), os.path.realpath(home)}:
        return "that is your home folder itself"
    if root:
        for base in {os.path.abspath(root), os.path.realpath(root)}:
            if target == base or target.startswith(base.rstrip("/") + "/"):
                return "that is inside the gameport root (its bottles, engines and caches)"
            if base.startswith(target.rstrip("/") + "/"):
                return "that folder holds the gameport root (its bottles, engines and caches)"
    return None


def foreign_ancestor(path: str, fs: LocalFS | None = None, *, is_dir: bool = True) -> str | None:
    """The Wine prefix (a folder holding system.reg and dosdevices) or steamapps/common that contains path."""
    fs = fs or LocalFS()
    parts = path.split("/")
    for index in range(len(parts) - 1):
        if parts[index].lower() == "steamapps" and parts[index + 1].lower() == "common":
            return "/".join(parts[: index + 2])
    folder = path if is_dir else os.path.dirname(path)
    while True:
        if fs.exists(os.path.join(folder, "system.reg")) and fs.exists(os.path.join(folder, "dosdevices")):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def is_pe(path: str, fs: LocalFS | None = None) -> bool:
    fs = fs or LocalFS()
    head = fs.read_at(path, 0, 64)
    if len(head) < 64 or head[:2] != b"MZ":
        return False
    offset = struct.unpack_from("<I", head, 0x3C)[0]
    return 4 <= offset < 0x1000000 and fs.read_at(path, offset, 4) == b"PE\0\0"


def _is_program(path: str, ext: str, fs: LocalFS) -> bool:
    try:
        return is_pe(path, fs) if ext == ".exe" else fs.read_at(path, 0, 4) == OLE_MAGIC
    except OSError:
        return False


def find_windows_program(
    folder: str, fs: LocalFS | None = None, *, home: str | None = None
) -> dict[str, Any]:
    """Bounded walk inside folder (200,000 entries, depth 12, links never followed) for one .exe or .msi."""
    fs = fs or LocalFS()
    shown = redact(folder, home)
    seen = 0
    extensions: collections.Counter = collections.Counter()
    stack = [(folder, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = fs.scandir(current)
        except PermissionError as exc:
            if current == folder:
                raise _permission_error(exc.errno, folder, home or "") from exc
            continue
        except OSError:
            continue
        for entry in entries:
            seen += 1
            if seen > MAX_ENTRIES:
                raise GameportError("PATH_FORBIDDEN", f"{shown} holds more than {MAX_ENTRIES:,} files")
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if depth < MAX_DEPTH:
                    stack.append((entry.path, depth + 1))
                continue
            ext = os.path.splitext(entry.name)[1].lower()
            extensions[ext or "(no extension)"] += 1
            if is_file and ext in (".exe", ".msi") and _is_program(entry.path, ext, fs):
                return {"program": os.path.relpath(entry.path, folder), "entries_seen": seen}
    found = ", ".join(f"{ext} x{count}" for ext, count in extensions.most_common(5)) or "nothing"
    raise GameportError(
        "NO_WINDOWS_GAME",
        f"no Windows .exe or .msi in {shown}",
        evidence=[f"{seen} entries looked at", f"found: {found}"],
    )


def classify(
    path: str, *, fs: LocalFS | None = None, probe_contents: bool = True, home: str | None = None
) -> dict[str, Any]:
    """folder, exe (game or installer; its folder is the parent) or msi. An .app and any other file are 31
    with a hint; an .exe or .msi without its header and a folder without either are 34; too big a folder
    is 33."""
    fs = fs or LocalFS()
    shown = redact(path, home)
    try:
        mode = fs.stat(path).st_mode
    except PermissionError as exc:
        raise _permission_error(exc.errno, path, home or "") from exc
    name = os.path.basename(path.rstrip("/")) or path
    ext = os.path.splitext(name)[1].lower()
    parent = os.path.dirname(path.rstrip("/")) or "/"
    if stat.S_ISDIR(mode):
        if ext == ".app":
            raise GameportError(
                "PATH_UNSUPPORTED", f"{shown} is a macOS app", next_step=UNSUPPORTED_HINTS[".app"]
            )
        found = find_windows_program(path, fs, home=home) if probe_contents else {}
        return {"kind": "folder", "folder": path, "file": None, "exe": None, "found": found}
    if not stat.S_ISREG(mode):
        raise GameportError("PATH_UNSUPPORTED", f"{shown} is neither a file nor a folder")
    if ext in UNSUPPORTED_HINTS:
        raise GameportError("PATH_UNSUPPORTED", f"{shown} is a {ext} file", next_step=UNSUPPORTED_HINTS[ext])
    part = INSTALLER_PART.match(name)
    if part or ext == ".bin":
        if part:
            installer = f"{part.group('stem')}.exe"
            hint = f"This is one part of an installer: pass {installer} instead."
            data = {"installer": os.path.join(parent, installer)}
        else:
            hint, data = (
                "A .bin file is not a Windows program: give the installer .exe or the game folder.",
                {},
            )
        raise GameportError(
            "PATH_UNSUPPORTED", f"{shown} is an installer data file", next_step=hint, data=data
        )
    if ext not in (".exe", ".msi"):
        raise GameportError(
            "PATH_UNSUPPORTED", f"{shown} is not a folder, an .exe or an .msi", next_step=OTHER_FILE_HINT
        )
    try:
        if ext == ".exe" and is_pe(path, fs):
            return {"kind": "exe", "folder": parent, "file": name, "exe": name, "found": {}}
        if ext == ".msi" and fs.read_at(path, 0, 4) == OLE_MAGIC:
            return {"kind": "msi", "folder": parent, "file": name, "exe": None, "found": {}}
    except PermissionError as exc:
        raise _permission_error(exc.errno, path, home or "") from exc
    raise GameportError(
        "NO_WINDOWS_GAME",
        f"{shown} is not a Windows program or installer",
        evidence=[f"found: {name} ({'no PE header' if ext == '.exe' else 'no MSI header'})"],
    )


def resolve(
    raw: str,
    *,
    home: str,
    root: str | None = None,
    cwd: str | None = None,
    interactive: bool = False,
    allow_foreign: bool = False,
    fs: LocalFS | None = None,
    probe_contents: bool = True,
) -> Resolved:
    """normalise -> refused locations (33) -> foreign prefixes and Steam libraries (24) -> classify."""
    fs = fs or LocalFS()
    result = normalise(raw, home=home, cwd=cwd, interactive=interactive, fs=fs)
    info = result.input_json()
    try:
        reason = refused_reason(result.resolved, root=root, home=home)
        if reason:
            raise GameportError("PATH_FORBIDDEN", f"{redact(result.resolved, home)}: {reason}")
        is_dir = stat.S_ISDIR(fs.stat(result.resolved).st_mode)
        foreign = foreign_ancestor(result.resolved, fs, is_dir=is_dir)
        if foreign and not allow_foreign:
            raise GameportError(
                "NEEDS_OPT_IN",
                f"{redact(result.resolved, home)} is inside another Wine prefix or Steam library "
                f"({redact(foreign, home)})",
                data={"foreign": redact(foreign, home)},
            )
        kind = classify(result.resolved, fs=fs, probe_contents=probe_contents, home=home)
    except GameportError as err:
        _with_input(err, info)
        raise
    except PermissionError as exc:
        raise _with_input(_permission_error(exc.errno, result.resolved, home), info) from exc
    result.kind, result.folder, result.file = kind["kind"], kind["folder"], kind["file"]
    result.exe, result.found, result.foreign = kind["exe"], kind["found"], foreign
    if result.kind != "folder":
        result.folder_refused = refused_reason(result.folder, root=root, home=home)
    return result
