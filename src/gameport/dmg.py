"""The UDIF trailer ("koly") of a disk image and the licence resources its XML points at, read unmounted.

Apple's evaluation-environment image carries its licence as resources LPic 5000, 'RTF ' 5002 ("English SLA")
and STR# 5002 (gptk-41, spike-69). XMLOffset and XMLLength are big-endian u64 at bytes 216-231 of the last 512
(judge-13). hdiutil mounted the image without showing that licence (spike-71), so gameport shows it itself.
"""

from __future__ import annotations

import hashlib
import os
import plistlib
import struct
from dataclasses import dataclass
from typing import Any

KOLY = b"koly"
TRAILER_SIZE = 512
XML_AT = 216
MAX_XML_BYTES = 64 * 1024 * 1024
LICENSE_KINDS = ("RTF ", "TEXT")
LPIC_BASE_ID = 5000
ENGLISH_REGION = 0
ENGLISH_NAME = "English SLA"


class ImageError(ValueError):
    """The file is not a readable UDIF image (no trailer, a cut-off download, a broken XML plist)."""


@dataclass
class Trailer:
    version: int
    header_size: int
    flags: int
    data_fork_offset: int
    data_fork_length: int
    xml_offset: int
    xml_length: int
    image_size: int


@dataclass
class License:
    kind: str
    res_id: int
    name: str
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def plain_text(self) -> str | None:
        """'TEXT' resources are classic Mac text; 'RTF ' needs textutil (the caller converts it)."""
        if self.kind != "TEXT":
            return None
        return self.data.decode("mac_roman").replace("\r\n", "\n").replace("\r", "\n")


def read_trailer(path: str) -> Trailer:
    size = os.path.getsize(path)
    if size < TRAILER_SIZE:
        raise ImageError(f"{size} bytes is too small for a disk image")
    with open(path, "rb") as handle:
        handle.seek(size - TRAILER_SIZE)
        block = handle.read(TRAILER_SIZE)
    if block[:4] != KOLY:
        raise ImageError(
            "no UDIF trailer (koly) at the end of the file: not a disk image, or a partial download"
        )
    version, header_size, flags = struct.unpack_from(">III", block, 4)
    data_offset, data_length = struct.unpack_from(">QQ", block, 24)
    xml_offset, xml_length = struct.unpack_from(">QQ", block, XML_AT)
    return Trailer(version, header_size, flags, data_offset, data_length, xml_offset, xml_length, size)


def read_plist(path: str) -> dict[str, Any]:
    """The trailer's XML property list (it holds the resource fork and the block map)."""
    trailer = read_trailer(path)
    end = trailer.xml_offset + trailer.xml_length
    if trailer.xml_length == 0:
        return {}
    if trailer.xml_length > MAX_XML_BYTES or end > trailer.image_size - TRAILER_SIZE:
        raise ImageError("the trailer points outside the file: the image is damaged or incomplete")
    with open(path, "rb") as handle:
        handle.seek(trailer.xml_offset)
        raw = handle.read(trailer.xml_length)
    try:
        data = plistlib.loads(raw)
    except Exception as exc:
        raise ImageError(f"the image's XML property list does not parse: {exc}") from exc
    if not isinstance(data, dict):
        raise ImageError("the image's XML property list is not a dictionary")
    return data


def resource_fork(path: str) -> dict[str, list[dict[str, Any]]]:
    fork = read_plist(path).get("resource-fork", {})
    if not isinstance(fork, dict):
        return {}
    return {
        str(kind): [r for r in items if isinstance(r, dict)]
        for kind, items in fork.items()
        if isinstance(items, list)
    }


def parse_lpic(data: bytes) -> tuple[int, list[tuple[int, int, int]]]:
    """LPic: default language, then (region code, resource-id offset, two-byte flag) entries."""
    if len(data) < 4:
        raise ImageError("the LPic resource is truncated")
    default, count = struct.unpack_from(">HH", data, 0)
    entries = []
    for index in range(count):
        at = 4 + index * 6
        if at + 6 > len(data):
            break
        entries.append(struct.unpack_from(">HHH", data, at))
    return default, entries


def _res_id(resource: dict[str, Any]) -> int | None:
    try:
        return int(str(resource.get("ID")))
    except ValueError:
        return None


def _english_ids(fork: dict[str, list[dict[str, Any]]]) -> list[int]:
    """Resource ids LPic gives for English, then the id its default language uses."""
    ids: list[int] = []
    for resource in fork.get("LPic", []):
        data = resource.get("Data")
        if not isinstance(data, bytes):
            continue
        default, entries = parse_lpic(data)
        ids += [LPIC_BASE_ID + offset for region, offset, _ in entries if region == ENGLISH_REGION]
        ids += [LPIC_BASE_ID + offset for region, offset, _ in entries if region == default]
    return ids


def find_license(fork: dict[str, list[dict[str, Any]]]) -> License | None:
    """The English licence: the LPic English id as 'RTF ', then as 'TEXT'; then one named "English SLA";
    then the first 'RTF ' or 'TEXT' resource. None when the image carries no licence."""
    candidates: list[tuple[str, dict[str, Any]]] = [
        (kind, r) for kind in LICENSE_KINDS for r in fork.get(kind, []) if isinstance(r.get("Data"), bytes)
    ]
    if not candidates:
        return None
    ranked = [c for res in _english_ids(fork) for c in candidates if _res_id(c[1]) == res]
    ranked += [c for c in candidates if c[1].get("Name") == ENGLISH_NAME]
    kind, chosen = (ranked or candidates)[0]
    return License(kind, _res_id(chosen) or 0, str(chosen.get("Name") or ""), chosen["Data"])


def read_license(path: str) -> License | None:
    return find_license(resource_fork(path))
