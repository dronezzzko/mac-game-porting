"""Per-launch logs (DESIGN.md section 10.2): bottles/<id>/logs/<UTC>/ holds launch.json, wine.log (stderr),
stdout.log, windows.txt, ps.txt, proof.json and, in diagnose runs, gst.log and d3dmetal-syslog.txt; `latest`
links to the newest run and the newest 10 are kept. A game engine's own log (a recipe's log_args) is written
inside the prefix at C:\\gameport\\logs\\<UTC>\\, since the bottle has no z: drive, and game.log in the run
folder links to it.

D3DMetal's shader cache lives outside the root, one folder per program name, shared with every other Wine
wrapper on the Mac (spike-167 to spike-169): the folder is listed before each launch, and only the entries
that appear afterwards are recorded on the game as owned in the manifest."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from gameport import layout
from gameport.errors import GameportError
from gameport.log import redact, utc_stamp

KEEP = 10
LATEST = "latest"
LAUNCH_JSON = "launch.json"
GAME_LOG = "game.log"
SCHEMA = "gameport.launch/1"
STAMP = re.compile(r"^[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?$")
SHADER_CACHE_FOLDER = "d3dm"
CACHE_VAR = "$DARWIN_USER_CACHE_DIR"
CACHE_KIND = "external-cache"


def stamps(root: str, bottle_id: str) -> list[str]:
    """The kept runs, newest first."""
    folder = layout.bottle_logs(root, bottle_id)
    names = os.listdir(folder) if os.path.isdir(folder) else []
    found = [n for n in names if STAMP.match(n) and os.path.isdir(os.path.join(folder, n))]
    return sorted(found, reverse=True)


def run_dir(root: str, bottle_id: str, stamp: str) -> str:
    return os.path.join(layout.bottle_logs(root, bottle_id), stamp)


def resolve(root: str, bottle_id: str, run: str | None = None) -> str:
    """The run folder for `--run latest|UTC`; NOT_FOUND (93) before the first launch."""
    kept = stamps(root, bottle_id)
    wanted = kept[0] if run in (None, "", LATEST) and kept else run
    if wanted not in kept:
        what = "no launch logs yet" if not kept else f"no launch log {run}"
        raise GameportError(
            "NOT_FOUND",
            f"the bottle {bottle_id} has {what}",
            choices=kept[:KEEP],
            next_step={"command": f"gameport game launch {bottle_id} --test --diagnose"},
        )
    return run_dir(root, bottle_id, wanted)


def win_log_dir(stamp: str) -> str:
    return f"{layout.WIN_TOOL_LOGS}\\{stamp}"


def prefix_log_dir(root: str, bottle_id: str, stamp: str) -> str:
    return layout.bottle_tool_dir(root, bottle_id, "logs", stamp)


def create(state: Any, bottle_id: str) -> tuple[str, str]:
    """A new run folder (and its in-prefix log folder); `latest` moves to it and old runs are pruned."""
    base = layout.bottle_logs(state.root, bottle_id)
    stamp, number = utc_stamp(), 1
    while os.path.lexists(os.path.join(base, stamp if number == 1 else f"{stamp}-{number}")):
        number += 1
    stamp = stamp if number == 1 else f"{stamp}-{number}"
    folder = state.host.makedirs(os.path.join(base, stamp))
    state.host.makedirs(prefix_log_dir(state.root, bottle_id, stamp))
    link = os.path.join(base, LATEST)
    state.host.symlink(stamp, link, replace=os.path.islink(link))
    for old in stamps(state.root, bottle_id)[KEEP:]:
        state.host.remove(run_dir(state.root, bottle_id, old))
        state.host.remove(prefix_log_dir(state.root, bottle_id, old))
    return stamp, folder


def read(folder: str) -> dict[str, Any]:
    """launch.json of a run, or {} when the run has none yet."""
    path = os.path.join(folder, LAUNCH_JSON)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"{path} is unreadable: {exc}") from exc
    return data if isinstance(data, dict) else {}


def write(state: Any, folder: str, data: dict[str, Any]) -> dict[str, Any]:
    state.host.write_json(os.path.join(folder, LAUNCH_JSON), {"schema": SCHEMA, **data})
    return data


def update(state: Any, folder: str, **values: Any) -> dict[str, Any]:
    data = read(folder)
    data.update(values)
    return write(state, folder, data)


def text(folder: str, name: str, limit: int = 4 << 20) -> str | None:
    """A run file's text (its last `limit` bytes), following game.log's link into the prefix."""
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        handle.seek(max(0, os.path.getsize(path) - limit))
        return handle.read().decode("utf-8", "replace")


def link_game_log(state: Any, bottle_id: str, stamp: str, folder: str, name: str) -> str:
    """game.log in the run folder -> the engine log the game writes inside the prefix."""
    target = os.path.join(prefix_log_dir(state.root, bottle_id, stamp), name)
    state.host.symlink(os.path.relpath(target, folder), os.path.join(folder, GAME_LOG))
    return target


def cache_root(state: Any) -> str:
    return os.path.join(state.darwin_user_cache_dir(), SHADER_CACHE_FOLDER)


def cache_listing(state: Any) -> list[str]:
    """The entries of D3DMetal's shader-cache folder; empty when it does not exist yet."""
    try:
        folder = cache_root(state)
    except GameportError:
        return []
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def cache_id(game_id: str, name: str) -> str:
    return f"external:d3dm-cache:{game_id}:{name}"


def record_new_cache(
    state: Any, game_id: str, before: list[str] | None, *, only: str | None = None
) -> list[str]:
    """Record the shader-cache entries that appeared since `before` as owned by this game; with `only`, just
    an entry of that program name (a catch-up after the launch itself ended)."""
    if before is None:
        return []
    manifest = state.manifest()
    new = [name for name in cache_listing(state) if name not in set(before)]
    if only is not None:
        new = [name for name in new if name.lower() == only.lower()]
    for name in new:
        if manifest.find(cache_id(game_id, name)) is None:
            manifest.add_entry(
                {
                    "id": cache_id(game_id, name),
                    "kind": CACHE_KIND,
                    "owned": True,
                    "path": f"{CACHE_VAR}/{SHADER_CACHE_FOLDER}/{name}",
                    "game": game_id,
                }
            )
    return new


def cache_entries(state: Any, game_id: str) -> list[dict[str, Any]]:
    prefix = cache_id(game_id, "")
    return [dict(e) for e in state.manifest().entries if str(e.get("id", "")).startswith(prefix)]


def shown(path: str, home: str | None) -> str:
    return redact(path, home)
