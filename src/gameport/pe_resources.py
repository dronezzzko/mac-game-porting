"""The PE resource tree: version strings, the group icon and the manifest (DESIGN 8.1 step 5, 8.6).

Everything here is bounded: at most MAX_ENTRIES leaves, three directory levels, no directory visited
twice, and a size cap for every blob read. Errors are PEError, which PE turns into a recorded problem.
"""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Any, NamedTuple, Union

from gameport.pe_io import PEError

if TYPE_CHECKING:
    from gameport.pe import PE

RT_ICON, RT_RCDATA, RT_GROUP_ICON, RT_VERSION, RT_MANIFEST = 3, 10, 14, 16, 24
DIR_RESOURCE = 2
MAX_ENTRIES = 4096
MAX_DIRECTORIES = 2048
VERSION_LIMIT = 64 * 1024
MANIFEST_LIMIT = 64 * 1024
ICON_LIMIT = 8 * 1024 * 1024
MAX_ICONS = 64
MAX_STRINGS = 64
FIXED_SIGNATURE = 0xFEEF04BD

Key = Union[int, str]


class Entry(NamedTuple):
    type: Key
    name: Key
    lang: Key
    rva: int
    size: int


def walk(pe: PE) -> list[Entry]:
    """Every (type, name, language) leaf in directory order: named entries first, then ids ascending."""
    entries: list[Entry] = []
    pe._cache["resources.partial"] = entries
    rva = pe.dirs[DIR_RESOURCE][0]
    if not rva:
        return entries
    base = pe._at(rva, "resource directory")
    seen: set[int] = set()

    def name_at(offset: int) -> str:
        length = struct.unpack("<H", pe.r.exact(base + offset, 2, "resource name"))[0]
        raw = pe.r.exact(base + offset + 2, 2 * min(length, 256), "resource name")
        return raw.decode("utf-16-le", "replace")

    def directory(offset: int, path: list[Key]) -> None:
        if offset in seen or len(seen) >= MAX_DIRECTORIES:
            raise PEError("the resource directory loops or is too large")
        seen.add(offset)
        head = pe.r.exact(base + offset, 16, "resource directory")
        count = sum(struct.unpack_from("<HH", head, 12))
        table = pe.r.exact(base + offset + 16, 8 * count, "resource directory entries")
        for i in range(count):
            label, target = struct.unpack_from("<II", table, 8 * i)
            key: Key = name_at(label & 0x7FFFFFFF) if label & 0x80000000 else label
            if target & 0x80000000:
                if len(path) < 2:
                    directory(target & 0x7FFFFFFF, [*path, key])
                continue
            data_rva, size = struct.unpack("<II", pe.r.exact(base + target, 8, "resource data entry"))
            full = [*path, key, 0, 0][:3]
            entries.append(Entry(full[0], full[1], full[2], data_rva, size))
            if len(entries) >= MAX_ENTRIES:
                raise PEError(f"more than {MAX_ENTRIES} resources")

    directory(0, [])
    return entries


def read(pe: PE, entry: Entry, limit: int) -> bytes:
    offset = pe._at(entry.rva, "resource data")
    return pe.r.exact(offset, min(entry.size, limit), "resource data")


def _first(pe: PE, kind: int) -> Entry | None:
    return next((e for e in pe.resources() if e.type == kind), None)


def _align4(value: int) -> int:
    return (value + 3) & ~3


def _key(blob: bytes, start: int, end: int) -> tuple[str, int]:
    """A NUL-terminated UTF-16 key starting at start; returns it and the offset after the NUL."""
    for at in range(start, end - 1, 2):
        if blob[at : at + 2] == b"\0\0":
            return blob[start:at].decode("utf-16-le", "replace"), at + 2
    raise PEError("unterminated key in the version resource")


def _node(blob: bytes, pos: int, end: int) -> tuple[str, int, int, int, int]:
    """(key, value offset, value length in bytes, children offset, node end) of one VS_VERSIONINFO node."""
    if pos + 6 > end:
        raise PEError("the version resource is truncated")
    length, value_length, kind = struct.unpack_from("<HHH", blob, pos)
    node_end = min(pos + length, end)
    if length < 6:
        raise PEError("a version resource node has no length")
    key, after = _key(blob, pos + 6, node_end)
    value_at = _align4(after)
    size = min(value_length * (2 if kind == 1 else 1), max(node_end - value_at, 0))
    return key, value_at, size, _align4(value_at + size), node_end


def _children(blob: bytes, start: int, end: int) -> list[tuple[str, int, int, int, int]]:
    result, pos = [], start
    while pos + 6 <= end and len(result) < MAX_STRINGS:
        node = _node(blob, pos, end)
        result.append(node)
        previous, pos = pos, _align4(node[4])
        if pos <= previous:
            break
    return result


def version_strings(pe: PE) -> dict[str, str]:
    """CompanyName, ProductName, FileVersion and the other StringFileInfo strings (first table wins), plus
    FixedFileVersion from VS_FIXEDFILEINFO."""
    entry = _first(pe, RT_VERSION)
    if entry is None:
        return {}
    blob = read(pe, entry, VERSION_LIMIT)
    key, value_at, size, children, end = _node(blob, 0, len(blob))
    found: dict[str, str] = {}
    if size >= 52 and struct.unpack_from("<I", blob, value_at)[0] == FIXED_SIGNATURE:
        high, low = struct.unpack_from("<II", blob, value_at + 8)
        found["FixedFileVersion"] = f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"
    for name, _, _, tables_at, table_end in _children(blob, children, end):
        if name != "StringFileInfo":
            continue
        for _, _, _, strings_at, strings_end in _children(blob, tables_at, table_end):
            for item, text_at, _, _, item_end in _children(blob, strings_at, strings_end):
                text = blob[text_at:item_end].decode("utf-16-le", "replace").split("\0", 1)[0].strip()
                found.setdefault(item, text[:512])
    return found


def manifest(pe: PE) -> str | None:
    entry = _first(pe, RT_MANIFEST)
    return read(pe, entry, MANIFEST_LIMIT).decode("utf-8-sig", "replace") if entry else None


def icon(pe: PE) -> bytes | None:
    """The first RT_GROUP_ICON whose RT_ICON images all exist, assembled as an .ico file."""
    images: dict[Any, Entry] = {}
    for entry in pe.resources():
        if entry.type == RT_ICON:
            images.setdefault(entry.name, entry)
    for group in (e for e in pe.resources() if e.type == RT_GROUP_ICON):
        head = read(pe, group, 6 + 14 * MAX_ICONS)
        if len(head) < 6:
            continue
        _, kind, count = struct.unpack_from("<HHH", head)
        count = min(count, MAX_ICONS, (len(head) - 6) // 14)
        if kind != 1 or not count:
            continue
        parts, total = [], 0
        for i in range(count):
            width, height, colors, _, planes, bits, _, ident = struct.unpack_from(
                "<BBBBHHIH", head, 6 + 14 * i
            )
            image = images.get(ident)
            if image is None or total + image.size > ICON_LIMIT:
                break
            data = read(pe, image, image.size)
            total += len(data)
            parts.append((struct.pack("<BBBBHH", width, height, colors, 0, planes, bits), data))
        if len(parts) != count:
            continue
        offset = 6 + 16 * count
        table, blobs = b"", b""
        for prefix, data in parts:
            table += prefix + struct.pack("<II", len(data), offset + len(blobs))
            blobs += data
        return struct.pack("<HHH", 0, 1, count) + table + blobs
    return None
