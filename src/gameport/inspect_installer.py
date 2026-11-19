"""Read-only installer detection (DESIGN 7.5 "Detection"; data/markers.json "installers").

Inno Setup and NSIS are recognised from their loader resource, magic bytes and setup-data markers within a
bounded part of the file; an MSI from the OLE compound-file signature. Anything else is "unknown", which
runs with its own window only. Installer parts are found by trying <stem>-1.bin, <stem>-2.bin, ... next to
the installer, never by listing its folder.
"""

from __future__ import annotations

import fnmatch
import os
from typing import Any

from gameport import pe, rules
from gameport.inspect_walk import open_read_only

UNKNOWN = "unknown"


def _markers() -> dict[str, Any]:
    return rules.data_file("markers.json")


def _overlay_range(image: pe.PE) -> tuple[int, int] | None:
    overlay = image.overlay()
    if overlay is None:
        return None
    start, end = overlay["offset"], overlay["offset"] + overlay["size"]
    cert = image.certificate()
    if cert and start <= cert["offset"] < end:
        end = cert["offset"]
    return (start, end) if end > start else None


def _holds(image: pe.PE, evidence: dict[str, Any], limit: int) -> bool:
    kind = evidence["kind"]
    if kind == "bytes_at":
        text = evidence["text"].encode("latin-1")
        return image.r.read(int(evidence["offset"]), len(text)) == text
    if kind == "resource":
        return any(e.type == evidence["type"] and e.name == evidence["name"] for e in image.resources())
    if kind == "manifest_contains":
        return evidence["text"] in (image.manifest() or "")
    if kind == "overlay_contains":
        span = _overlay_range(image)
        return bool(span) and image.r.find(evidence["text"].encode("latin-1"), span[0], span[1], limit) >= 0
    return False


def _parts(path: str, limit: int) -> list[str]:
    stem, _ = os.path.splitext(path)
    found = []
    for number in range(1, limit + 1):
        part = f"{stem}-{number}.bin"
        if not os.path.isfile(part) or os.path.islink(part):
            break
        found.append(part)
    return found


def looks_like_installer(name: str, version: dict[str, str] | None = None) -> bool:
    """A name such as setup_x.exe or Install.exe, or a FileDescription that says setup or installer."""
    stem = os.path.splitext(name)[0].lower()
    if any(fnmatch.fnmatchcase(stem, pattern) for pattern in _markers().get("installer_names", [])):
        return True
    description = (version or {}).get("FileDescription", "").lower()
    return "setup" in description or "installer" in description


def detect_installer(path: str) -> dict[str, Any]:
    """{type: inno|nsis|msi|unknown, label, evidence: [labels], parts: [absolute .bin paths],
    looks_like_installer: bool, source} for an .exe or .msi path. Raises OSError if it cannot be read."""
    data = _markers()
    limit = int(data.get("installer_search_bytes", 16 * 1024 * 1024))
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    result: dict[str, Any] = {"type": UNKNOWN, "label": None, "evidence": [], "parts": [], "source": None}
    version: dict[str, str] = {}
    with open_read_only(path) as handle:
        reader = pe.Reader(handle)
        head = reader.read(0, 8)
        for item in data.get("installers", []):
            evidence = [e for e in item["evidence"] if e["kind"] == "file_magic"]
            if any(ext == e["extension"] and head.startswith(bytes.fromhex(e["hex"])) for e in evidence):
                result.update(type=item["type"], label=item["label"], source=item.get("source"))
                result["evidence"] = [e["label"] for e in evidence]
        if result["type"] == UNKNOWN and pe.classify(reader) == "pe":
            try:
                image = pe.PE(reader)
            except pe.PEError:
                image = None
            for item in data.get("installers", []) if image is not None else []:
                found = [
                    e["label"]
                    for e in item["evidence"]
                    if e["kind"] != "file_magic" and _holds(image, e, limit)
                ]
                if found:
                    result.update(
                        type=item["type"], label=item["label"], evidence=found, source=item.get("source")
                    )
                    break
            version = image.version() if image is not None else {}
    if ext == ".exe":
        result["parts"] = _parts(path, int(data.get("installer_parts_max", 99)))
    result["looks_like_installer"] = result["type"] != UNKNOWN or looks_like_installer(name, version)
    return result
