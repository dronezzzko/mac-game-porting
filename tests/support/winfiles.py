"""Synthetic Windows payloads for tests, built at test time: VS_VERSIONINFO and group-icon resources for
pebuilder.build_pe(resources=...), and MS-SHLLINK shortcuts (.lnk)."""

from __future__ import annotations

import struct
from collections.abc import Iterable, Mapping
from typing import Any, Union

RT_ICON, RT_GROUP_ICON, RT_VERSION = 3, 14, 16
LNK_CLSID = bytes.fromhex("0114020000000000c000000000000046")

ResourceKey = Union[int, str]


def _align(value: int, to: int) -> int:
    return (value + to - 1) // to * to


def _version_node(
    key: str, value: bytes = b"", kind: int = 0, children: Iterable[bytes] = (), length: int | None = None
) -> bytes:
    head = struct.pack("<HHH", 0, 0, kind) + key.encode("utf-16-le") + b"\0\0"
    head += b"\0" * (_align(len(head), 4) - len(head))
    body = head + value
    kids = b""
    for child in children:
        kids += child + b"\0" * (_align(len(child), 4) - len(child))
    if kids:
        body += b"\0" * (_align(len(body), 4) - len(body)) + kids
    out = bytearray(body)
    struct.pack_into("<HH", out, 0, len(out), len(value) if length is None else length)
    return bytes(out)


def version_resource(
    strings: Mapping[str, str] | None = None,
    file_version: tuple[int, int, int, int] = (1, 0, 0, 0),
    table: str = "040904b0",
) -> bytes:
    """A VS_VERSIONINFO blob (RT_VERSION payload) with a VS_FIXEDFILEINFO and one StringFileInfo table."""
    major, minor, patch, build = file_version
    ms, ls = (major << 16) | minor, (patch << 16) | build
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls, 0x3F, 0, 0x40004, 1, 0, 0, 0)
    entries = [
        _version_node(name, text.encode("utf-16-le") + b"\0\0", 1, length=len(text) + 1)
        for name, text in (strings or {}).items()
    ]
    string_info = _version_node(
        "StringFileInfo", kind=1, children=[_version_node(table, kind=1, children=entries)]
    )
    var_info = _version_node(
        "VarFileInfo", kind=1, children=[_version_node("Translation", b"\x09\x04\xb0\x04")]
    )
    return _version_node("VS_VERSION_INFO", fixed, 0, [string_info, var_info])


def version_resources(
    strings: Mapping[str, str] | None = None, **options: Any
) -> list[tuple[int, int, int, bytes]]:
    """resources=[...] entries for build_pe: one RT_VERSION resource."""
    return [(RT_VERSION, 1, 0x409, version_resource(strings, **options))]


def icon_resources(images: Iterable[bytes], group: ResourceKey = 1, size: int = 32) -> list[tuple]:
    """RT_ICON entries (ids 1..n) and one RT_GROUP_ICON that lists them."""
    images = list(images)
    entries = [(RT_ICON, index + 1, 0x409, data) for index, data in enumerate(images)]
    head = struct.pack("<HHH", 0, 1, len(images))
    for index, data in enumerate(images):
        head += struct.pack("<BBBBHHIH", size, size, 0, 0, 1, 32, len(data), index + 1)
    return [*entries, (RT_GROUP_ICON, group, 0x409, head)]


def build_lnk(
    *,
    relative_path: str | None = None,
    local_base_path: str | None = None,
    working_dir: str | None = None,
    arguments: str | None = None,
    name: str | None = None,
    icon_location: str | None = None,
    unicode: bool = True,
) -> bytes:
    """A Windows shortcut per MS-SHLLINK: header, optional LinkInfo (a local base path), StringData."""
    texts = [
        (0x04, name),
        (0x08, relative_path),
        (0x10, working_dir),
        (0x20, arguments),
        (0x40, icon_location),
    ]
    flags = (0x80 if unicode else 0) | (0x02 if local_base_path else 0)
    flags |= sum(bit for bit, value in texts if value is not None)
    header = struct.pack("<I16sIIQQQIIIHHII", 0x4C, LNK_CLSID, flags, 0x20, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0)
    body = b""
    if local_base_path:
        volume = struct.pack("<IIII", 0x11, 3, 0x1234, 0x10) + b"\0"
        path = local_base_path.encode("latin-1") + b"\0"
        info_header = 0x1C
        local_at = info_header + len(volume)
        suffix_at = local_at + len(path)
        size = suffix_at + 1
        body += struct.pack("<IIIIIII", size, info_header, 1, info_header, local_at, 0, suffix_at)
        body += volume + path + b"\0"
    for _, value in texts:
        if value is None:
            continue
        raw = value.encode("utf-16-le") if unicode else value.encode("latin-1")
        body += struct.pack("<H", len(value)) + raw
    return header + body + b"\0\0\0\0"
