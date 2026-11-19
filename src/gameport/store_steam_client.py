"""The Windows Steam client in its own bottle, bottles/store-steam (DESIGN.md 12, O5; DECISIONS.md D-23,
D-35).

Measured on 4.8.3 + 4.0b3 (spike-142 to spike-151): `SteamSetup.exe /S` installed in 3 s, the first
`steam.exe` exited 42 after a self-update and the client relaunched itself, and `steam.exe -shutdown` ended
every Steam process within 3 s. A process list comes from the bottle's own wineserver: `wine tasklist /FO
CSV`, run only while a `wineserver -k0` probe says it is up (stores-27, stores-29). This module never reads
Steam's credentials, config, registry.vdf or userdata.
"""

from __future__ import annotations

import csv
import io
import json
import os
from typing import Any

from gameport import layout, procs, runlogs, winerun
from gameport.errors import DATA_DIR, GameportError
from gameport.log import utc_iso, utc_stamp

DATA_FILE = os.path.join(DATA_DIR, "store-steam.json")
BOTTLE = "store-steam"
STATE_NAME = "store.json"
STEAM_WIN = "C:\\Program Files (x86)\\Steam\\steam.exe"
TASKLIST_ARGS = ("/FO", "CSV")
TASKLIST_TIMEOUT = 60.0
SHUTDOWN_TIMEOUT = 120.0
STOP_WAIT = 60.0
KEEP_ATTEMPTS = 10
_cache: dict[str, dict[str, Any]] = {}


def load_data(path: str | None = None) -> dict[str, Any]:
    """data/store-steam.json, validated; a broken file is STATE_INVALID (90)."""
    path = os.path.abspath(path or DATA_FILE)
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise GameportError("STATE_INVALID", f"data/store-steam.json is unreadable: {exc}") from exc
        installer = data.get("installer") if isinstance(data, dict) else None
        allow = installer.get("allowlist") if isinstance(installer, dict) else None
        urls = installer.get("urls") if isinstance(installer, dict) else None
        if not allow or not urls or not all(u.startswith("https://") for u in urls) or not data.get("ladder"):
            raise GameportError("STATE_INVALID", "data/store-steam.json is damaged")
        _cache[path] = data
    return _cache[path]


def find_ci(parent: str | None, *names: str) -> str | None:
    """parent/names... matched case-insensitively (the installer made Steam.exe, exp-11), or None."""
    path = parent
    for name in names:
        if path is None:
            return None
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            return None
        match = name if name in entries else next((e for e in entries if e.lower() == name.lower()), None)
        path = None if match is None else os.path.join(path, match)
    return path


def steam_dir(root: str, data: dict[str, Any]) -> str | None:
    """drive_c/Program Files (x86)/Steam in the store bottle, when it exists."""
    found = find_ci(layout.bottle_drive_c(root, BOTTLE), *data["install_dir"])
    return found if found is not None and os.path.isdir(found) else None


def installed(root: str, data: dict[str, Any]) -> bool:
    """steam.exe and uninstall.exe exist: the evidence of an install, never the installer's rc (stores-07)."""
    folder = steam_dir(root, data)
    return folder is not None and all(
        os.path.isfile(find_ci(folder, name) or "") for name in data["installed_files"]
    )


def parse_tasklist(text: str) -> list[str]:
    """Lower-case image names from `tasklist /FO CSV` (the image name is its first column)."""
    names = []
    for row in csv.reader(io.StringIO(text or "")):
        if row and row[0].strip().lower().endswith(".exe"):
            names.append(row[0].strip().lower())
    return names


def processes(ctx: Any, record: dict[str, Any]) -> list[str]:
    """The Windows processes of the bottle; empty while its wineserver is down (nothing is started then)."""
    if not winerun.is_busy(ctx.state, record):
        return []
    result = winerun.run_program(ctx.state, record, "tasklist", TASKLIST_ARGS, timeout=TASKLIST_TIMEOUT)
    return parse_tasklist(result.stdout) if result.ok else []


def steam_running(ctx: Any, record: dict[str, Any]) -> bool:
    return "steam.exe" in processes(ctx, record)


def state_path(root: str) -> str:
    return os.path.join(layout.bottle_dir(root, BOTTLE), STATE_NAME)


def read_state(root: str) -> dict[str, Any]:
    """bottles/store-steam/store.json: the retry-ladder rung to try next, the rung that worked, attempts,
    and D3DMetal's shader-cache entries as they were before gameport first started Steam (d3dm_before)."""
    try:
        with open(state_path(root), encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"store.json of the Steam bottle is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise GameportError("STATE_INVALID", "store.json of the Steam bottle is damaged")
    data.setdefault("schema", 1)
    data.setdefault("rung", 0)
    data.setdefault("worked", None)
    data.setdefault("attempts", [])
    data.setdefault("d3dm_before", None)
    return data


def record_cache(ctx: Any, data: dict[str, Any], before: list[str] | None) -> list[str]:
    """Steam's programs' D3DMetal shader-cache entries (spike-169) that appeared since `before`, recorded as
    owned by the Steam bottle so uninstall removes them (DESIGN 4.3, D-36); nothing without `before`."""
    found: list[str] = []
    for name in data["d3dm_cache_names"]:
        found += runlogs.record_new_cache(ctx.state, BOTTLE, before, only=name)
    return found


def write_state(ctx: Any, data: dict[str, Any]) -> None:
    data["attempts"] = data["attempts"][-KEEP_ATTEMPTS:]
    ctx.host.write_json(state_path(ctx.state.root), data)


def current_rung(data: dict[str, Any], ladder: list[list[str]]) -> int:
    rung = data["worked"] if isinstance(data.get("worked"), int) else data.get("rung", 0)
    return rung if isinstance(rung, int) and 0 <= rung < len(ladder) else 0


def record_attempt(
    ctx: Any, data: dict[str, Any], ladder: list[list[str]], rung: int | None, state: str, seconds: float
) -> dict[str, Any]:
    """Note one start; a failure moves the next start one rung down the ladder (DESIGN 12)."""
    data["attempts"].append({"at": utc_iso(), "rung": rung, "outcome": state, "seconds": round(seconds)})
    ok = state in ("signin", "signed-in")
    if rung is not None and ok:
        data["worked"], data["rung"], data["exhausted"] = rung, rung, False
    elif rung is not None:
        data["worked"] = None
        data["rung"] = rung + 1 if rung + 1 < len(ladder) else 0
        data["exhausted"] = rung + 1 >= len(ladder)
    write_state(ctx, data)
    return data


def spawn_client(ctx: Any, record: dict[str, Any], flags: list[str]) -> procs.HostProcess:
    """Start plain steam.exe (no -silent, no -noverifyfiles; stores rec 6) with this rung's flags."""
    folder = os.path.join(layout.bottle_logs(ctx.state.root, BOTTLE), f"{utc_stamp()}-steam")
    ctx.host.makedirs(folder)
    argv, env = winerun.program_command(ctx.state, record, STEAM_WIN, flags)
    return ctx.host.spawn(
        argv,
        env,
        stdout_path=os.path.join(folder, "steam.out"),
        stderr_path=os.path.join(folder, "steam.err"),
    )


def stop_client(ctx: Any, record: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """`steam.exe -shutdown` only while steam.exe runs (without a client it starts a 3-4 minute verify,
    stores-48), then `wineserver -w` with a timeout, then `wineserver -k` (stores rec 11)."""
    state = ctx.state
    if not winerun.is_busy(state, record):
        return {"was_running": False, "shutdown": False, "forced": False}
    sent = False
    if steam_running(ctx, record):
        result = winerun.run_program(
            state, record, STEAM_WIN, [data["shutdown_flag"]], timeout=SHUTDOWN_TIMEOUT
        )
        sent = not result.timed_out
    forced = False
    try:
        winerun.wait_idle(state, record, timeout=STOP_WAIT)
    except GameportError as err:
        if err.name != "TIMEOUT":
            raise
        winerun.stop_server(state, record)
        forced = True
    if winerun.is_busy(state, record):
        raise GameportError(
            "TIMEOUT",
            "the Steam bottle's wineserver is still running after steam.exe -shutdown and wineserver -k",
            next_step={"command": "gameport store steam stop"},
        )
    return {"was_running": True, "shutdown": sent, "forced": forced}
