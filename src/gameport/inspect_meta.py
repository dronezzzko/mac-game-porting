"""Metadata a game folder carries about itself (DESIGN 8.1 step 4; compat rec 5): GOG goggame-*.info play
tasks (compat-34), the executable EasyAntiCheat/Settings.json protects (compat-24), Epic's .egstore/*.mancpn
(compat-35), steam_appid.txt, and the relative targets of shortcuts in the folder (lnk.py).

Every file is read read-only and size-capped; a file that does not parse is listed under `problems` and
otherwise ignored. Paths in the result are relative to the game folder and spelled as on disk.
"""

from __future__ import annotations

import json
import posixpath
import re
from typing import Any

from gameport import lnk, rules
from gameport.inspect_walk import Walk, join, read_head

MAX_SHORTCUTS = 64
MAX_META_FILES = 32
STEAM_APPID = re.compile(r"^\s*(\d{1,10})\s*$")


def _json(walk: Walk, rel: str, limit: int) -> Any:
    raw = read_head(join(walk.folder, rel), limit)
    return json.loads(raw.decode("utf-8-sig"))


def _resolve(files: dict[str, str], base: str, windows_path: str) -> str | None:
    """A Windows-style relative path (backslashes) under base, matched case-insensitively to a file."""
    if not windows_path or ":" in windows_path:
        return None
    joined = posixpath.normpath(posixpath.join(base, windows_path.replace("\\", "/").lstrip("/")))
    if joined.startswith("../") or joined == "..":
        return None
    return files.get(joined.lower())


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return []


def read_metadata(walk: Walk) -> dict[str, Any]:
    """{gog: [...], gog_primary: [relpaths], eos_protected: [relpaths], egstore: [...], steam_appids: [...],
    shortcuts: [...], shortcut_targets: [relpaths], titles: [...], problems: [...]}."""
    meta = rules.data_file("markers.json")["metadata"]
    limit = int(meta.get("max_bytes", 262144))
    files = {f.rel.lower(): f.rel for f in walk.files}
    found: dict[str, Any] = {
        "gog": [],
        "gog_primary": [],
        "eos_protected": [],
        "egstore": [],
        "steam_appids": [],
        "shortcuts": [],
        "shortcut_targets": [],
        "titles": [],
        "problems": [],
    }
    patterns = {
        key: re.compile(meta[key], re.IGNORECASE)
        for key in ("gog_info", "eos_settings", "egstore", "steam_appid", "shortcut")
    }
    counts: dict[str, int] = {}
    for entry in walk.files:
        for key, pattern in patterns.items():
            if not pattern.search(entry.rel):
                continue
            counts[key] = counts.get(key, 0) + 1
            if counts[key] > (MAX_SHORTCUTS if key == "shortcut" else MAX_META_FILES):
                continue
            try:
                READERS[key](walk, entry.rel, files, limit, found)
            except (OSError, ValueError, RecursionError, lnk.LnkError) as exc:
                found["problems"].append(f"{entry.rel}: {exc}")
    for key in ("gog_primary", "eos_protected", "shortcut_targets", "titles", "steam_appids"):
        found[key] = list(dict.fromkeys(found[key]))
    return found


def _gog(walk: Walk, rel: str, files: dict[str, str], limit: int, found: dict[str, Any]) -> None:
    info = _json(walk, rel, limit)
    if not isinstance(info, dict):
        raise ValueError("not a JSON object")
    base = posixpath.dirname(rel)
    tasks = []
    listed = info.get("playTasks")
    for task in listed if isinstance(listed, list) else []:
        if not isinstance(task, dict) or not isinstance(task.get("path"), str):
            continue
        target = _resolve(files, base, task["path"])
        tasks.append(
            {
                "path": task["path"],
                "relpath": target,
                "arguments": task.get("arguments"),
                "working_dir": task.get("workingDir"),
                "primary": task.get("isPrimary") is True,
            }
        )
        if task.get("isPrimary") is True and target:
            found["gog_primary"].append(target)
    found["gog"].append(
        {"file": rel, "name": info.get("name"), "game_id": info.get("gameId"), "tasks": tasks}
    )
    if isinstance(info.get("name"), str):
        found["titles"].append(info["name"])


def _eos(walk: Walk, rel: str, files: dict[str, str], limit: int, found: dict[str, Any]) -> None:
    settings = _json(walk, rel, limit)
    root = posixpath.dirname(posixpath.dirname(rel))
    for text in _strings(settings):
        if text.lower().endswith(".exe"):
            target = _resolve(files, root, text)
            if target:
                found["eos_protected"].append(target)


def _egstore(walk: Walk, rel: str, files: dict[str, str], limit: int, found: dict[str, Any]) -> None:
    manifest = _json(walk, rel, limit)
    if isinstance(manifest, dict):
        entry = {key: manifest.get(key) for key in ("AppName", "CatalogNamespace")}
        entry["file"] = rel
        found["egstore"].append(entry)


def _steam_appid(walk: Walk, rel: str, files: dict[str, str], limit: int, found: dict[str, Any]) -> None:
    text = read_head(join(walk.folder, rel), 64).decode("ascii", "replace")
    match = STEAM_APPID.match(text)
    if match:
        found["steam_appids"].append(match.group(1))


def _shortcut(walk: Walk, rel: str, files: dict[str, str], limit: int, found: dict[str, Any]) -> None:
    info = lnk.parse(read_head(join(walk.folder, rel), limit))
    relative = lnk.resolve_relative(rel, info)
    target = files.get(relative.lower()) if relative else None
    found["shortcuts"].append(
        {
            "file": rel,
            "target": target,
            "arguments": info.get("arguments"),
            "local_base_path": info.get("local_base_path"),
        }
    )
    if target:
        found["shortcut_targets"].append(target)


READERS = {
    "gog_info": _gog,
    "eos_settings": _eos,
    "egstore": _egstore,
    "steam_appid": _steam_appid,
    "shortcut": _shortcut,
}
