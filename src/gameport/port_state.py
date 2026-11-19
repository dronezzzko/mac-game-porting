"""The port record: what `gameport port` decided for one game, kept in <root>/state/ports/<id>.json so a
run that stops (an installer window, a deadline, a full disk, Ctrl-C) continues with `port --resume <id>`
(DESIGN 5.1, 7.5). It holds the source path, so it is machine-local and never exported. location() tells
other modules where a ported game's files are, as unix and Windows paths."""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import layout
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.state import valid_id

SCHEMA = "gameport.port/1"
MODES = ("copy", "in-place", "installer")
IN_PLACE_DRIVE = "G:"
GAME_DRIVE = "C:"


def path(root: str, game_id: str) -> str:
    return os.path.join(layout.state_dir(root), "ports", f"{game_id}.json")


def load(state: Any, game_id: str) -> dict[str, Any] | None:
    """The record, or None when this id was never ported; a damaged file is STATE_INVALID (90)."""
    if not valid_id(game_id):
        raise GameportError("USAGE", f"{game_id!r} is not a valid game id")
    file = path(state.root, game_id)
    if not os.path.isfile(file):
        return None
    try:
        with open(file, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError(
            "STATE_INVALID",
            f"the port record of {game_id} is unreadable: {exc}",
            evidence=[redact(file, state.home)],
        ) from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("id") != game_id:
        raise GameportError("STATE_INVALID", f"the port record of {game_id} is damaged")
    if data.get("mode") not in MODES:
        raise GameportError("STATE_INVALID", f"the port record of {game_id} names no known mode")
    return data


def require(state: Any, game_id: str) -> dict[str, Any]:
    record = load(state, game_id)
    if record is None:
        raise GameportError(
            "NOT_FOUND",
            f"there is no port of {game_id} to resume",
            next_step={
                "text": "Start the port with the game's folder or installer.",
                "command": "gameport port -- PATH",
            },
        )
    return record


def save(state: Any, record: dict[str, Any]) -> dict[str, Any]:
    record["updated_at"] = utc_iso()
    state.host.write_json(path(state.root, record["id"]), record)
    return record


def live(state: Any, game_id: str) -> bool:
    """Something of this game exists: its bottle or its games/<id> folder (a record alone is left over)."""
    return os.path.isfile(layout.bottle_json(state.root, game_id)) or os.path.lexists(
        layout.game_dir(state.root, game_id)
    )


def same_port(record: dict[str, Any], other: dict[str, Any]) -> bool:
    """Two records describe the same port when the source, its kind and the mode agree."""
    keys = ("kind", "mode")
    return all(record.get(k) == other.get(k) for k in keys) and record["source"] == other["source"]


def windows_path(drive: str, rel: str) -> str:
    rel = rel.strip("/")
    return f"{drive}\\" + rel.replace("/", "\\") if rel else f"{drive}\\"


def location(state: Any, game_id: str) -> dict[str, Any]:
    """Where a ported game lives: {mode, drive, folder (unix), windows_folder, exe, exe_unix, exe_windows}.
    The game folder is C:\\<folder> inside the bottle for a copy or an install, and G:\\ (the source folder
    itself) in place; exe is the main program relative to that folder, None until an installer has run."""
    record = require(state, game_id)
    bottle_id = record.get("bottle") or game_id
    drive = record.get("drive") or GAME_DRIVE
    if drive == IN_PLACE_DRIVE:
        folder = record["source"]["folder"]
    else:
        folder = os.path.join(layout.bottle_drive_c(state.root, bottle_id), *record["folder"].split("/"))
    win = windows_path(drive, "" if drive == IN_PLACE_DRIVE else record["folder"])
    exe = record.get("exe")
    return {
        "game": game_id,
        "bottle": bottle_id,
        "mode": record["mode"],
        "drive": drive,
        "folder": folder,
        "windows_folder": win,
        "exe": exe,
        "exe_unix": os.path.join(folder, *exe.split("/")) if exe else None,
        "exe_windows": (win.rstrip("\\") + "\\" + exe.replace("/", "\\")) if exe else None,
    }
