"""data/pins.json: the single source of truth for every download outside Homebrew (DESIGN 3.4).

Stage 0 reads the Homebrew row itself (`plutil -extract homebrew.sha256 raw`, judge-12); the CLI reads the
rest through this module. A new runtime is one appended row (tools/pin-runtime.py) with "default": false.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from gameport.errors import DATA_DIR, GameportError

PINS_FILE = os.path.join(DATA_DIR, "pins.json")
SCHEMA = 1
SHA256 = re.compile(r"^[0-9a-f]{64}$")
RUNTIME_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ARTIFACTS = ("homebrew", "llvm_mingw")
GATES = (
    "ntdll_exports___wine_unix_call_dispatcher",
    "winemac_exports__macdrv_functions",
    "plist_gptkCapable",
    "gstreamer_media",
)
LAYOUT_PARTS = ("wine", "dxvk", "dxmt")
EXTRACTED_RATIO = 3
_cache: dict[str, dict[str, Any]] = {}


def _https(url: Any) -> bool:
    return isinstance(url, str) and url.startswith("https://") and " " not in url


def _artifact_problems(where: str, row: Any, *, many_urls: bool) -> list[str]:
    if not isinstance(row, dict):
        return [f"{where} is not an object"]
    problems = []
    urls = row.get("urls") if many_urls else [row.get("url")]
    if not isinstance(urls, list) or not urls or not all(_https(u) for u in urls):
        problems.append(f"{where} needs https URLs")
    if not isinstance(row.get("size"), int) or isinstance(row.get("size"), bool) or row["size"] <= 0:
        problems.append(f"{where}.size must be a positive whole number")
    if not isinstance(row.get("sha256"), str) or not SHA256.fullmatch(row["sha256"]):
        problems.append(f"{where}.sha256 must be 64 lower-case hex digits")
    return problems


def _runtime_problems(index: int, row: Any) -> list[str]:
    where = f"runtimes[{index}]"
    problems = _artifact_problems(where, row, many_urls=True)
    if problems and not isinstance(row, dict):
        return problems
    if not isinstance(row.get("id"), str) or not RUNTIME_ID.fullmatch(row["id"]):
        problems.append(f"{where}.id must be a lower-case id")
    if not isinstance(row.get("default"), bool):
        problems.append(f"{where}.default must be true or false")
    layout = row.get("layout")
    if not isinstance(layout, dict) or set(layout) != set(LAYOUT_PARTS):
        problems.append(f"{where}.layout must map exactly {', '.join(LAYOUT_PARTS)}")
    gates = row.get("gates")
    if (
        not isinstance(gates, dict)
        or set(gates) - set(GATES)
        or not all(isinstance(v, bool) for v in gates.values())
    ):
        problems.append(f"{where}.gates must use only {', '.join(GATES)} with true or false")
    if not isinstance(row.get("verified"), list):
        problems.append(f"{where}.verified must be a list")
    if not isinstance(row.get("lgpl_sources"), list) or not all(_https(u) for u in row["lgpl_sources"]):
        problems.append(f"{where}.lgpl_sources must list https URLs")
    return problems


def validate(data: Any) -> list[str]:
    """Every problem with a pins document; an empty list means it is usable."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return [f"pins.json must be an object with schema {SCHEMA}"]
    problems = []
    for name in ARTIFACTS:
        problems += _artifact_problems(name, data.get(name), many_urls=False)
    rows = data.get("runtimes")
    if not isinstance(rows, list) or not rows:
        return [*problems, "runtimes must be a non-empty list"]
    for index, row in enumerate(rows):
        problems += _runtime_problems(index, row)
    ids = [row.get("id") for row in rows if isinstance(row, dict)]
    if len(set(ids)) != len(ids):
        problems.append("runtime ids must be unique")
    if sum(1 for row in rows if isinstance(row, dict) and row.get("default") is True) != 1:
        problems.append("exactly one runtime must be the default")
    media = data.get("media")
    if not isinstance(media, dict) or not all(
        isinstance(media.get(k), list) for k in ("required", "h264_any", "aac_any")
    ):
        problems.append("media must list required, h264_any and aac_any plug-ins")
    return problems


def load(path: str | None = None) -> dict[str, Any]:
    """The validated pins document (data/pins.json unless path is given); a broken one is STATE_INVALID."""
    path = os.path.abspath(path or PINS_FILE)
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise GameportError("STATE_INVALID", f"data/pins.json is unreadable: {exc}") from exc
        problems = validate(data)
        if problems:
            raise GameportError("STATE_INVALID", "data/pins.json is not valid", evidence=problems[:8])
        _cache[path] = data
    return _cache[path]


def _doc(pins: dict[str, Any] | None) -> dict[str, Any]:
    return pins if pins is not None else load()


def runtime_rows(pins: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return list(_doc(pins)["runtimes"])


def runtime_pin(runtime_id: str, pins: dict[str, Any] | None = None) -> dict[str, Any]:
    """The pinned row for runtime_id; an id that is not pinned is UNPINNED_ARTIFACT (57)."""
    rows = runtime_rows(pins)
    for row in rows:
        if row["id"] == runtime_id:
            return row
    raise GameportError(
        "UNPINNED_ARTIFACT",
        f"{runtime_id!r} is not a runtime pinned in data/pins.json",
        choices=[
            {"value": row["id"], "label": f"{row['id']} ({row.get('wine_version', '?')})"} for row in rows
        ],
        data={"runtime": runtime_id},
    )


def is_pinned(runtime_id: str, pins: dict[str, Any] | None = None) -> bool:
    return any(row["id"] == runtime_id for row in runtime_rows(pins))


def default_runtime(pins: dict[str, Any] | None = None) -> dict[str, Any]:
    return next(row for row in runtime_rows(pins) if row["default"])


def artifact(name: str, pins: dict[str, Any] | None = None) -> dict[str, Any]:
    """A single-file pin ("homebrew", "llvm_mingw") with its URL also given as "urls"."""
    if name not in ARTIFACTS:
        raise ValueError(f"unknown artifact {name!r}; pinned: {', '.join(ARTIFACTS)}")
    row = dict(_doc(pins)[name])
    row.setdefault("urls", [row["url"]])
    row.setdefault("id", name)
    return row


def media(pins: dict[str, Any] | None = None) -> dict[str, Any]:
    return dict(_doc(pins)["media"])


def urls(row: dict[str, Any]) -> list[str]:
    """The row's https URLs in mirror order; plain http is never used (DESIGN 3.2)."""
    found = row.get("urls") or ([row["url"]] if row.get("url") else [])
    return [url for url in found if _https(url)]


def extracted_bytes(row: dict[str, Any]) -> int:
    """Space the extracted runtime needs: the measured size when pinned (rel-22), else three times the archive
    (4.8.3 extracts to 2.97 times its archive size)."""
    measured = row.get("extracted_bytes")
    return int(measured) if isinstance(measured, int) and measured > 0 else int(row["size"]) * EXTRACTED_RATIO
