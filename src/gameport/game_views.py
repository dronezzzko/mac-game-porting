"""What `game list`, `game show` and `game logs` report (DESIGN.md sections 5.2 and 10.2): read-only views
over games/<id>/ (recipe.json, local.json), the bottle record, its ledger and its per-launch log folders."""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import bottle, effects, layout, ledger, recipe, runlogs
from gameport.errors import GameportError
from gameport.log import redact

TAIL_LINES = 40
LOG_FILES = ("wine.log", "game.log", "gst.log", "d3dmetal-syslog.txt")


def _tail(folder: str, name: str, lines: int = TAIL_LINES) -> list[str] | None:
    text = runlogs.text(folder, name, limit=256 * 1024)
    return None if text is None else text.splitlines()[-lines:]


def run_summary(folder: str, home: str | None) -> dict[str, Any]:
    launch = runlogs.read(folder)
    window = launch.get("window") or {}
    proof = launch.get("proof") or {}
    return {
        "run": os.path.basename(folder),
        "path": redact(folder, home),
        "mode": launch.get("mode"),
        "started_at": launch.get("started_at"),
        "exit": launch.get("exit"),
        "window": bool(window.get("seen")) if window else None,
        "d3dmetal_proven": proof.get("proven") if proof else None,
        "signatures": launch.get("signatures", []),
        "files": sorted(n for n in os.listdir(folder) if n != runlogs.LAUNCH_JSON),
    }


def _record(state: Any, bottle_id: str) -> dict[str, Any] | None:
    try:
        return bottle.try_load(state, bottle_id)
    except GameportError:
        return None


def _row(ctx: Any, game_id: str) -> dict[str, Any]:
    state = ctx.state
    try:
        doc = recipe.load(state.root, game_id)
    except GameportError as err:
        return {"id": game_id, "title": None, "status": "damaged", "problem": err.message}
    local = recipe.local(state.root, game_id)
    bottle_id = local.get("bottle") or game_id
    record = _record(state, bottle_id) or {}
    kept = runlogs.stamps(state.root, bottle_id)
    return {
        "id": game_id,
        "title": doc["title"],
        "bottle": bottle_id,
        "engine": record.get("engine"),
        "mode": doc["install"]["mode"],
        "status": doc["status"],
        "main_menu": doc["verification"]["main_menu"],
        "launcher": local.get("launcher"),
        "last_run": kept[0] if kept else None,
    }


def listing(ctx: Any) -> dict[str, Any]:
    """Every ported game, and game bottles that have no recipe yet (a port that has not finished)."""
    state = ctx.state
    ids = recipe.game_ids(state.root)
    rows = [_row(ctx, game_id) for game_id in ids]
    named = {row.get("bottle") for row in rows} | set(ids)
    folder = layout.bottles_dir(state.root)
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        record = _record(state, name)
        if record and record.get("kind") == "game" and name not in named:
            rows.append(
                {
                    "id": name,
                    "title": None,
                    "bottle": name,
                    "engine": record.get("engine"),
                    "status": "unfinished",
                    "state": record.get("state"),
                }
            )
    for row in rows:
        ctx.ui.out(f"{row['id']}: {row.get('title') or '(no recipe)'} - {row.get('status')}")
    return {"games": rows, "message": f"{len(rows)} game(s)"}


def show(ctx: Any, game_id: str) -> dict[str, Any]:
    state, home = ctx.state, ctx.home
    bottle_id = bottle.bottle_for_game(state, game_id)
    record = bottle.load(state, bottle_id)
    doc = recipe.try_load(state.root, game_id) or {}
    local = recipe.local(state.root, game_id)
    kept = runlogs.stamps(state.root, bottle_id)
    pending = ledger.pending(state, bottle_id)
    facts = effects.engine_facts(state.root, record["engine"])
    in_place = bool((record.get("in_place") or {}).get("target"))
    source = local.get("source")
    data = {
        "game": game_id,
        "title": doc.get("title"),
        "bottle": bottle_id,
        "state": record["state"],
        "engine": record["engine"],
        "backend": effects.effects(record, facts).launch.get("backend"),
        "sync": record.get("sync"),
        "mode": "in-place" if in_place else "copy",
        "in_place": in_place,
        "source": redact(source, home) if isinstance(source, str) else None,
        "game_dir": local.get("game_dir"),
        "exe": (doc.get("launch") or {}).get("exe") or record.get("exe"),
        "status": doc.get("status"),
        "main_menu": (doc.get("verification") or {}).get("main_menu"),
        "provisional": doc.get("provisional"),
        "settings": record.get("settings") or {},
        "fixes": [{"id": f["id"], "applied": f["applied"]} for f in doc.get("fixes") or []],
        "pending": None if pending is None else ledger.describe(pending),
        "launcher": local.get("launcher"),
        "recipe": redact(layout.game_recipe(state.root, game_id), home) if doc else None,
        "last_run": run_summary(runlogs.run_dir(state.root, bottle_id, kept[0]), home) if kept else None,
    }
    ctx.ui.out(json.dumps(data, indent=2, ensure_ascii=False))
    return data


def logs(ctx: Any, game_id: str, *, path_only: bool = False, last: int | None = None) -> dict[str, Any]:
    """The kept launch logs, newest first, with the tails of the newest `last` runs' logs (default 1)."""
    state, home = ctx.state, ctx.home
    bottle_id = bottle.bottle_for_game(state, game_id)
    kept = runlogs.stamps(state.root, bottle_id)
    if path_only:
        folder = runlogs.resolve(state.root, bottle_id) if kept else layout.bottle_logs(state.root, bottle_id)
        shown = redact(folder, home)
        return {"game": game_id, "path": shown, "message": shown}
    if not kept:
        runlogs.resolve(state.root, bottle_id)
    runs = [run_summary(runlogs.run_dir(state.root, bottle_id, stamp), home) for stamp in kept]
    for index, stamp in enumerate(kept[: last or 1]):
        folder = runlogs.run_dir(state.root, bottle_id, stamp)
        runs[index]["tails"] = {
            name: _tail(folder, name) for name in LOG_FILES if _tail(folder, name) is not None
        }
    for run in runs:
        ctx.ui.out(f"{run['run']}: {run['mode']}, exit {run['exit']}, window {run['window']} ({run['path']})")
        for name, lines in (run.get("tails") or {}).items():
            ctx.ui.out(f"--- {name}")
            for line in lines:
                ctx.ui.out(line)
    return {"game": game_id, "runs": runs, "message": f"{len(runs)} launch log(s) kept"}
