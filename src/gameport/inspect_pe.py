"""The PE pass of gameport inspect (DESIGN 8.1 step 5): which files are read, and what is kept of each.

Every file is opened read-only, parsed with pe.PE within its read budget and closed again; the result is a
JSON-friendly dict, so no file handle outlives the call.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable

from gameport import pe, rules
from gameport.inspect_walk import FileEntry, Walk, join, open_read_only

EXE_DEPTH = 4
EXTRA_BY_SIZE = 400
MAX_PE_FILES = 1000
PE_EXTENSIONS = ("exe", "dll")
NAME_SCAN_LIMIT = 64 * 1024 * 1024
INITIALIZED_DATA, EXECUTABLE = 0x00000040, 0x20000000
NAME_CHAR = rb"A-Za-z0-9_.\-"


def select(walk: Walk, named: set[str]) -> list[FileEntry]:
    """.exe files at depth 4 or less, the DLLs beside them, DLLs whose paths the rules named, then up to
    400 more .exe or .dll files by size (largest first); at most MAX_PE_FILES in all."""
    pe_files = [f for f in walk.files if f.ext in PE_EXTENSIONS]
    chosen: dict[str, FileEntry] = {}
    exes = [f for f in pe_files if f.ext == "exe" and f.depth <= EXE_DEPTH]
    folders = {f.folder for f in exes}
    for item in exes + [f for f in pe_files if f.ext == "dll" and (f.folder in folders or f.rel in named)]:
        chosen.setdefault(item.rel, item)
    rest = sorted((f for f in pe_files if f.rel not in chosen), key=lambda f: (-f.size, f.rel))
    for item in rest[:EXTRA_BY_SIZE]:
        chosen[item.rel] = item
    return list(chosen.values())[:MAX_PE_FILES]


def _agility(image: pe.PE) -> dict[str, Any] | None:
    exports = set(image.exports())
    if "D3D12SDKVersion" not in exports:
        return None
    version_rva = image.export_rva("D3D12SDKVersion")
    path_rva = image.export_rva("D3D12SDKPath") if "D3D12SDKPath" in exports else None
    return {
        "version": image.read_u32(version_rva) if version_rva else None,
        "path": image.string_at_pointer(path_rva) if path_rva else None,
    }


def _embedded(image: pe.PE) -> list[str]:
    """Engine ids whose data/engines.json "embedded" checks hold (a packed game inside the executable)."""
    found = []
    for engine in rules.data_file("engines.json").get("engines", []):
        for check in engine.get("embedded", []):
            magic = check["magic"].encode("latin-1")
            if check["kind"] == "pe_section":
                section = next((s for s in image.sections if s.name == check["name"]), None)
                ok = section is not None and magic in image.r.read(section.raw, 8 + len(magic))
            else:
                ok = image.r.read(image.r.size - len(magic), len(magic)) == magic
            if ok:
                found.append(engine["id"])
                break
    return found


def examine(folder: str, entry: FileEntry, *, protectors: bool = True) -> dict[str, Any]:
    """{relpath, size, format: pe|ne|le|lx|dos|none, ...} plus, for a PE, pe.PE.info() fields, the
    DIE-derived protector hits (when asked), the Agility SDK exports and embedded-engine hits; `error` if
    the file cannot be read."""
    info: dict[str, Any] = {"relpath": entry.rel, "size": entry.size}
    try:
        with open_read_only(join(folder, entry.rel)) as handle:
            reader = pe.Reader(handle, size=entry.size)
            info["format"] = pe.classify(reader)
            if info["format"] != "pe":
                return info
            image = pe.PE(reader)
            info.update(image.info())
            info["protectors"] = rules.protector_hits(image) if protectors else []
            info["agility_sdk"] = _agility(image)
            info["embedded"] = _embedded(image)
            info["problems"] = list(image.problems)
    except pe.PEError as exc:
        info["error"] = str(exc)
    except OSError as exc:
        info["error"] = f"unreadable: {exc.strerror or exc}"
    return info


def _name_patterns(stems: set[str]) -> list[tuple[re.Pattern[bytes], str]]:
    """Each stem + ".dll", case-insensitive: as a whole ASCII name, and as the end of a UTF-16LE name. A wide
    name is not checked on its left, where the NUL of an ASCII string before it would read as a wide letter:
    a name found in error only adds an engine that still runs the game's other APIs (D-40)."""
    names = sorted(stems, key=lambda stem: (-len(stem), stem))
    ascii_names = b"|".join(re.escape(f"{stem}.dll".encode("ascii")) for stem in names)
    wide = [
        b"".join(re.escape(bytes([c])) + b"\\x00" for c in f"{stem}.dll".encode("ascii")) for stem in names
    ]
    return [
        (
            re.compile(rb"(?<![" + NAME_CHAR + rb"])(" + ascii_names + rb")(?![" + NAME_CHAR + rb"])", re.I),
            "ascii",
        ),
        (
            re.compile(
                rb"(" + b"|".join(wide) + rb")(?![" + NAME_CHAR + rb"]\x00)",
                re.I,
            ),
            "utf-16-le",
        ),
    ]


def named_dlls(folder: str, entry: FileEntry, stems: set[str]) -> list[str]:
    """The stems whose DLL names appear as text in the file's initialized, non-executable sections: the
    DLLs it may load by name at run time, which no import table shows. At most NAME_SCAN_LIMIT bytes are
    read; an unreadable file names nothing."""
    patterns, found = _name_patterns(stems), set()
    try:
        with open_read_only(join(folder, entry.rel)) as handle:
            image = pe.PE(pe.Reader(handle, size=entry.size))
            left = NAME_SCAN_LIMIT
            for section in image.sections:
                if not section.flags & INITIALIZED_DATA or section.flags & EXECUTABLE or left <= 0:
                    continue
                data = image.r.read(section.raw, min(section.raw_size, left), counted=False)
                left -= len(data)
                for pattern, encoding in patterns:
                    found.update(m.group(1).decode(encoding).lower()[:-4] for m in pattern.finditer(data))
    except (pe.PEError, OSError):
        return []
    return sorted(found)


def pe_pass(
    walk: Walk, named: set[str], *, seconds: float | None, clock: Callable[[], float] = time.monotonic
) -> tuple[dict[str, dict[str, Any]], bool]:
    """{relpath: examine()} for the selected files, and whether the time budget cut the pass short."""
    deadline = clock() + seconds if seconds else None
    found: dict[str, dict[str, Any]] = {}
    for entry in select(walk, named):
        if deadline is not None and clock() > deadline:
            return found, True
        found[entry.rel] = examine(walk.folder, entry, protectors=entry.ext == "exe" or entry.rel in named)
    return found, False


def named_paths(walk: Walk, patterns: list[str]) -> set[str]:
    """Relative paths of files any of these regexes match (case-insensitive)."""
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    return {f.rel for f in walk.files if any(rx.search(f.rel) for rx in compiled)}
