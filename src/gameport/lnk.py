"""A pure, bounded reader for Windows shortcuts (.lnk, MS-SHLLINK) and their targets (DESIGN 7.5, 8.2).

Only a shortcut's RELATIVE_PATH (relative to the shortcut's own folder) is ever resolved, and only inside
the folder being inspected; an absolute LocalBasePath names a path on the Windows machine that made the
shortcut, so it is reported but never looked up on this Mac.
"""

from __future__ import annotations

import posixpath
import struct
from typing import Any

HEADER_SIZE = 0x4C
LINK_CLSID = bytes.fromhex("0114020000000000c000000000000046")
HAS_ID_LIST, HAS_LINK_INFO, IS_UNICODE = 0x01, 0x02, 0x80
STRING_FIELDS = (
    (0x04, "name"),
    (0x08, "relative_path"),
    (0x10, "working_dir"),
    (0x20, "arguments"),
    (0x40, "icon_location"),
)
VOLUME_AND_LOCAL_PATH = 0x01
UNICODE_OFFSETS_HEADER = 0x24
MAX_FILE = 256 * 1024
MAX_CHARS = 32767


class LnkError(ValueError):
    """Not a Windows shortcut, or a truncated or inconsistent one."""


def _u16(data: bytes, at: int) -> int:
    if at < 0 or at + 2 > len(data):
        raise LnkError(f"truncated at offset {at}")
    return int(struct.unpack_from("<H", data, at)[0])


def _u32(data: bytes, at: int) -> int:
    if at < 0 or at + 4 > len(data):
        raise LnkError(f"truncated at offset {at}")
    return int(struct.unpack_from("<I", data, at)[0])


def _cstring(data: bytes, start: int, end: int, wide: bool) -> str:
    if not 0 <= start < end <= len(data):
        raise LnkError(f"a LinkInfo string at offset {start} is outside the structure")
    width = 2 if wide else 1
    for at in range(start, end - width + 1, width):
        if data[at : at + width] == b"\0" * width:
            raw = data[start:at]
            return raw.decode("utf-16-le", "replace") if wide else raw.decode("cp1252", "replace")
    raise LnkError(f"an unterminated LinkInfo string at offset {start}")


def _link_info(data: bytes, pos: int, result: dict[str, Any]) -> int:
    size, header, flags = _u32(data, pos), _u32(data, pos + 4), _u32(data, pos + 8)
    end = pos + size
    if size < 0x1C or header < 0x1C or end > len(data):
        raise LnkError("the LinkInfo structure is truncated")
    wide = header >= UNICODE_OFFSETS_HEADER
    if flags & VOLUME_AND_LOCAL_PATH:
        unicode_at = _u32(data, pos + 0x1C) if wide else 0
        local = (pos + unicode_at, True) if unicode_at else (pos + _u32(data, pos + 0x10), False)
        result["local_base_path"] = _cstring(data, local[0], end, local[1])
    suffix_unicode = _u32(data, pos + 0x20) if wide else 0
    suffix = (pos + suffix_unicode, True) if suffix_unicode else (pos + _u32(data, pos + 0x18), False)
    if suffix[0] > pos:
        result["common_path_suffix"] = _cstring(data, suffix[0], end, suffix[1])
    return end


def parse(data: bytes) -> dict[str, Any]:
    """{name, relative_path, working_dir, arguments, icon_location, local_base_path, common_path_suffix}
    from a .lnk file's bytes; fields the shortcut lacks are None. Raises LnkError."""
    data = bytes(data[:MAX_FILE])
    if len(data) < HEADER_SIZE or _u32(data, 0) != HEADER_SIZE or data[4:20] != LINK_CLSID:
        raise LnkError("not a Windows shortcut (MS-SHLLINK header)")
    flags = _u32(data, 0x14)
    result: dict[str, Any] = {key: None for _, key in STRING_FIELDS}
    result.update(local_base_path=None, common_path_suffix=None)
    pos = HEADER_SIZE
    if flags & HAS_ID_LIST:
        pos += 2 + _u16(data, pos)
    if flags & HAS_LINK_INFO:
        pos = _link_info(data, pos, result)
    width = 2 if flags & IS_UNICODE else 1
    for bit, key in STRING_FIELDS:
        if not flags & bit:
            continue
        count = min(_u16(data, pos), MAX_CHARS)
        raw = data[pos + 2 : pos + 2 + width * count]
        if len(raw) != width * count:
            raise LnkError(f"the {key} string is truncated")
        result[key] = raw.decode("utf-16-le" if width == 2 else "cp1252", "replace")
        pos += 2 + width * count
    return result


def resolve_relative(link_relpath: str, info: dict[str, Any]) -> str | None:
    """The target as a path relative to the inspected folder, from RELATIVE_PATH and the shortcut's own
    relative path ('Sub/Play.lnk'); None when there is none or it would leave the folder."""
    relative = info.get("relative_path")
    if not relative or ":" in relative or relative.startswith(("\\", "/")):
        return None
    joined = posixpath.join(posixpath.dirname(link_relpath), relative.replace("\\", "/"))
    normal = posixpath.normpath(joined)
    if normal in (".", "..") or normal.startswith("../") or normal.startswith("/"):
        return None
    return normal
