"""Every path under the gameport root (DESIGN.md section 4.2, section 7.1), in one place.

Runtimes are normalised at install time: the archive's own sub-trees (for winecx-gptk, Libraries/Wine,
Libraries/DXVK and Libraries/DXMT, per the pin row's "layout" map) become wine/, dxvk/ and dxmt/ under
runtimes/<runtime-id>/. Engines are APFS clones of a runtime, so they share that shape.
"""

from __future__ import annotations

import os

NO_GPTK = "none"
SHELL_FOLDERS = ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos", "Templates")
USER_DIRS_KEYS = (
    ("XDG_DESKTOP_DIR", "Desktop"),
    ("XDG_DOCUMENTS_DIR", "Documents"),
    ("XDG_DOWNLOAD_DIR", "Downloads"),
    ("XDG_MUSIC_DIR", "Music"),
    ("XDG_PICTURES_DIR", "Pictures"),
    ("XDG_VIDEOS_DIR", "Videos"),
    ("XDG_TEMPLATES_DIR", "Templates"),
)
RUNTIME_PARTS = ("wine", "dxvk", "dxmt")
WINDOWS_USER = "crossover"
WIN_GAMES = "C:\\Games"
WIN_TOOL = "C:\\gameport"
WIN_TOOL_BIN = "C:\\gameport\\bin"
WIN_TOOL_LOGS = "C:\\gameport\\logs"
WIN_INSTALLERS = "C:\\gameport\\installers"


def _join(root: str, *parts: str) -> str:
    return os.path.join(root, *parts)


def engine_id(runtime_id: str, gptk_id: str | None) -> str:
    return f"{runtime_id}+{gptk_id or NO_GPTK}"


def split_engine_id(eid: str) -> tuple[str, str | None]:
    runtime_id, sep, gptk_id = eid.partition("+")
    if not sep or not runtime_id or not gptk_id:
        raise ValueError(f"not an engine id: {eid!r}")
    return runtime_id, None if gptk_id == NO_GPTK else gptk_id


def runtimes_dir(root: str) -> str:
    return _join(root, "runtimes")


def runtime_dir(root: str, runtime_id: str) -> str:
    return _join(root, "runtimes", runtime_id)


def runtime_files_json(root: str, runtime_id: str) -> str:
    return _join(root, "runtimes", runtime_id, "files.json")


def gptk_root(root: str) -> str:
    return _join(root, "gptk")


def gptk_dir(root: str, gptk_id: str) -> str:
    return _join(root, "gptk", gptk_id)


def gptk_redist_lib(root: str, gptk_id: str) -> str:
    return _join(root, "gptk", gptk_id, "redist", "lib")


def gptk_docs(root: str, gptk_id: str) -> str:
    return _join(root, "gptk", gptk_id, "docs")


def gptk_import_json(root: str, gptk_id: str) -> str:
    return _join(root, "gptk", gptk_id, "import.json")


def engines_dir(root: str) -> str:
    return _join(root, "engines")


def engine_dir(root: str, eid: str) -> str:
    return _join(root, "engines", eid)


def engine_json(root: str, eid: str) -> str:
    return _join(root, "engines", eid, "engine.json")


def engine_part(root: str, eid: str, part: str) -> str:
    if part not in RUNTIME_PARTS:
        raise ValueError(f"unknown runtime part: {part!r}")
    return _join(root, "engines", eid, part)


def engine_wine(root: str, eid: str) -> str:
    return _join(root, "engines", eid, "wine", "bin", "wine")


def engine_wineserver(root: str, eid: str) -> str:
    return _join(root, "engines", eid, "wine", "bin", "wineserver")


def engine_lib(root: str, eid: str) -> str:
    return _join(root, "engines", eid, "wine", "lib")


def gst_registry(root: str, eid: str) -> str:
    return _join(root, "cache", "gst", eid, "registry.x86_64.bin")


def downloads_dir(root: str) -> str:
    return _join(root, "cache", "downloads")


def gptk_license_text(root: str, sha256: str) -> str:
    return _join(root, "cache", f"gptk-license-{sha256}.txt")


def launcher_cache(root: str, source_sha256: str) -> str:
    return _join(root, "cache", "launcher", source_sha256, "launcher")


def helpers_dir(root: str, key: str) -> str:
    return _join(root, "helpers", key)


def tool_pointer(root: str) -> str:
    return _join(root, "bin", "gameport")


def state_dir(root: str) -> str:
    return _join(root, "state")


def history_jsonl(root: str) -> str:
    return _join(root, "state", "history.jsonl")


def licenses_json(root: str) -> str:
    return _join(root, "state", "licenses.json")


def host_json(root: str) -> str:
    return _join(root, "state", "host.json")


def tmp_dir(root: str) -> str:
    return _join(root, "tmp")


def mnt_dir(root: str, op_id: str) -> str:
    return _join(root, "mnt", op_id)


def logs_dir(root: str, kind: str) -> str:
    return _join(root, "logs", kind)


def bottles_dir(root: str) -> str:
    return _join(root, "bottles")


def bottle_dir(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id)


def bottle_prefix(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix")


def bottle_json(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "bottle.json")


def bottle_ledger(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "ledger.jsonl")


def bottle_home(root: str, bottle_id: str, folder: str | None = None) -> str:
    base = _join(root, "bottles", bottle_id, "home")
    return base if folder is None else os.path.join(base, folder)


def bottle_xdg(root: str, bottle_id: str, kind: str) -> str:
    if kind not in ("config", "cache", "data"):
        raise ValueError(f"unknown XDG kind: {kind!r}")
    return _join(root, "bottles", bottle_id, "xdg", kind)


def bottle_user_dirs(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "xdg", "config", "user-dirs.dirs")


def bottle_cache(root: str, bottle_id: str, kind: str) -> str:
    if kind not in ("dxvk", "dxmt"):
        raise ValueError(f"unknown cache kind: {kind!r}")
    return _join(root, "bottles", bottle_id, "cache", kind)


def bottle_logs(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "logs")


def bottle_snapshots(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "snapshots")


def bottle_disabled(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "disabled")


def bottle_exchange(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "exchange")


def bottle_drive_c(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "drive_c")


def bottle_dosdevices(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "dosdevices")


def bottle_tool_dir(root: str, bottle_id: str, *parts: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "drive_c", "gameport", *parts)


def bottle_games_dir(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "drive_c", "Games")


def bottle_system32(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "drive_c", "windows", "system32")


def bottle_user_profile(root: str, bottle_id: str) -> str:
    return _join(root, "bottles", bottle_id, "prefix", "drive_c", "users", WINDOWS_USER)


def games_dir(root: str) -> str:
    return _join(root, "games")


def game_dir(root: str, game_id: str) -> str:
    return _join(root, "games", game_id)


def game_recipe(root: str, game_id: str) -> str:
    return _join(root, "games", game_id, "recipe.json")


def game_local(root: str, game_id: str) -> str:
    return _join(root, "games", game_id, "local.json")


def user_dirs_text(root: str, bottle_id: str) -> str:
    lines = [f'{key}="{bottle_home(root, bottle_id, folder)}"' for key, folder in USER_DIRS_KEYS]
    return "\n".join(lines) + "\n"


def windows_path_in_bottle(root: str, bottle_id: str, path: str) -> str:
    drive_c = os.path.realpath(bottle_drive_c(root, bottle_id))
    real = os.path.realpath(path)
    if real != drive_c and not real.startswith(drive_c + os.sep):
        raise ValueError(f"not inside the bottle's C: drive: {path!r}")
    rel = os.path.relpath(real, drive_c)
    return "C:\\" if rel == "." else "C:\\" + rel.replace(os.sep, "\\")
