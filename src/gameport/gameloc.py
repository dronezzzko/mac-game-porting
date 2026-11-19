"""Where a ported game lives in its bottle (DESIGN.md sections 7.1 and 7.4): the game folder,
C:\\Games\\<Folder> for a copy or G:\\ for an in-place game (dosdevices/g: -> the source folder), and
its main program. The Windows folder is machine-local, so it is kept in games/<id>/local.json ("game_dir");
the main program's path relative to that folder is the recipe's launch.exe."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from gameport import layout
from gameport.errors import GameportError

IN_PLACE_DIR = "G:\\"
SKIP_SUFFIX = ".partial"


def win_join(base: str, rel: str) -> str:
    rel = rel.replace("/", "\\").strip("\\")
    return base if not rel or rel == "." else base.rstrip("\\") + "\\" + rel


@dataclass(frozen=True)
class Location:
    game_id: str
    bottle_id: str
    win_dir: str
    unix_dir: str
    exe_rel: str
    in_place: bool

    @property
    def exe_name(self) -> str:
        return self.exe_rel.replace("\\", "/").rsplit("/", 1)[-1]

    @property
    def exe_win(self) -> str:
        return win_join(self.win_dir, self.exe_rel)

    @property
    def exe_unix(self) -> str:
        return os.path.join(self.unix_dir, *self.exe_rel.replace("\\", "/").split("/"))

    def unix_path(self, rel: str) -> str:
        """A path inside the game folder; `rel` may not leave it."""
        parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
        if ".." in parts:
            raise GameportError("USAGE", f"{rel!r} leaves the game folder")
        return os.path.join(self.unix_dir, *parts)


def unix_dir(root: str, record: dict[str, Any], win_dir: str) -> str:
    """The real folder behind a game folder's Windows path in this bottle."""
    drive, rest = win_dir[:2].lower(), win_dir[3:].strip("\\")
    if drive == "c:" and win_dir[2:3] == "\\":
        base = layout.bottle_drive_c(root, record["id"])
    elif drive == "g:" and isinstance((record.get("in_place") or {}).get("target"), str):
        base = record["in_place"]["target"]
    else:
        raise GameportError(
            "STATE_INVALID",
            f"the game folder {win_dir!r} of the bottle {record['id']} is not on C: or its in-place G: drive",
        )
    return os.path.join(base, *rest.split("\\")) if rest else base


def discover(
    root: str,
    record: dict[str, Any],
    *,
    mode: str,
    exe_relpath: str,
    source_path: str,
    game_dir: str | None = None,
) -> str:
    """The game folder's Windows path, for a game that port has just put into the bottle: G:\\ in place;
    otherwise the folder under C:\\Games that holds exe_relpath (the source folder's name wins a tie)."""
    if game_dir:
        candidates = [game_dir]
    elif mode == "in-place":
        candidates = [IN_PLACE_DIR]
    else:
        games = layout.bottle_games_dir(root, record["id"])
        names = sorted(os.listdir(games)) if os.path.isdir(games) else []
        names = [n for n in names if not n.endswith(SKIP_SUFFIX)]
        preferred = os.path.basename(source_path.rstrip("/"))
        names.sort(key=lambda name: name != preferred)
        candidates = [win_join(layout.WIN_GAMES, name) for name in names] + ["C:\\"]
    for win_dir in candidates:
        folder = unix_dir(root, record, win_dir)
        if os.path.isfile(os.path.join(folder, *exe_relpath.split("/"))):
            return win_dir
    raise GameportError(
        "NOT_FOUND",
        f"the game's program {exe_relpath} is not in the bottle {record['id']}",
        evidence=[f"looked in {c}" for c in candidates[:6]],
    )


def locate(
    root: str, game_id: str, record: dict[str, Any], local: dict[str, Any], exe_rel: str | None
) -> Location:
    """The game's location from local.json and the recipe's launch.exe (else the bottle's recorded exe)."""
    exe = exe_rel or record.get("exe")
    if not isinstance(exe, str) or not exe:
        raise GameportError("STATE_INVALID", f"the game {game_id} has no recorded main program")
    win_dir = local.get("game_dir")
    in_place = bool((record.get("in_place") or {}).get("target"))
    if not isinstance(win_dir, str) or not win_dir:
        mode = "in-place" if in_place else "copy"
        win_dir = discover(
            root, record, mode=mode, exe_relpath=exe, source_path=str(local.get("source") or "")
        )
    return Location(game_id, record["id"], win_dir, unix_dir(root, record, win_dir), exe, in_place)
