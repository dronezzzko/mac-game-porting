"""doctor's checks of what gameport made per game (DESIGN 5.6, 6.6): each bottle (its engine pin, the
isolation invariant of DESIGN 7.2, winemenubuilder disabled, no wineserver left running), each launcher (the
launcher module's own checks), each game still on a provisional backend after a GPTK import, and an existing
CrossOver, which is information only because gameport never uses it by default (D-20).
"""

from __future__ import annotations

import os
from typing import Any

from gameport import bottle as bottle_mod
from gameport import crossover as crossover_mod
from gameport import gptk_store, layout, winerun
from gameport import setup_peers as peers
from gameport.checks import Check
from gameport.doctor_host import SETUP_STEP, info_warning
from gameport.doctor_parts import guarded, summarise
from gameport.errors import GameportError
from gameport.log import redact
from gameport.state import valid_id
from gameport.system import make_check

PROVISIONAL = "gptk-absent"


def _bottle_items(scope: Any, record: dict[str, Any]) -> list[Check]:
    state = scope.ctx.state
    if not os.path.isfile(layout.engine_wine(state.root, record["engine"])):
        return [Check("engine", "fail", f"its engine {record['engine']} is missing", "NOT_FOUND")]
    items = [Check("engine", "ok", record["engine"])]
    if record["state"] != bottle_mod.READY:
        items.append(Check("state", "warn", f"it is {record['state']}, not ready", "CONFLICT"))
    links = bottle_mod.isolation_violations(state, record)
    items.append(
        Check("isolation", "fail", f"{len(links)} link(s) lead outside the bottle", "WINE_FAILED", links)
        if links
        else Check("isolation", "ok", "every link stays inside the bottle")
    )
    disabled = (record.get("isolation") or {}).get("winemenubuilder") == "disabled"
    if record["state"] == bottle_mod.READY and not disabled:
        items.append(
            Check("winemenubuilder", "fail", "winemenubuilder is not recorded as disabled", "WINE_FAILED")
        )
    if winerun.is_busy(state, record):
        detail = "its wineserver is running: a game is open, or a stale server was left behind"
        items.append(Check("wineserver", "warn", detail, "BOTTLE_BUSY"))
    else:
        items.append(Check("wineserver", "ok", "no wineserver running"))
    return items


def _bottle(scope: Any, bid: str) -> dict[str, Any]:
    record = bottle_mod.try_load(scope.ctx.state, bid)
    if record is None:
        message = f"bottles/{bid} holds no bottle.json"
        return make_check(
            f"bottles.{bid}", "fail", source="bottle.json", name="STATE_INVALID", message=message
        )
    kind = record.get("kind")
    stop: dict[str, Any] = {"command": f"gameport game stop {bid}"}
    if kind == "store":
        stop = {"command": "gameport store steam stop"}
    elif kind == "selftest":
        stop = {"text": "A self-test is running in it; wait for it to finish."}
    steps = {
        "CONFLICT": {"command": f"gameport port --resume {bid}"},
        "BOTTLE_BUSY": stop,
        "WINE_FAILED": {"command": f"gameport game show {bid}"},
    }
    items = _bottle_items(scope, record)
    return summarise(f"bottles.{bid}", "bottles", items, version=kind, source="bottle.json", steps=steps)


def bottles(scope: Any) -> list[dict[str, Any]]:
    folder = layout.bottles_dir(scope.ctx.state.root)
    names = sorted(n for n in os.listdir(folder) if not n.startswith(".")) if os.path.isdir(folder) else []
    if scope.bottle:
        names = [scope.bottle]
    return [guarded(f"bottles.{bid}", "bottle.json", lambda bid=bid: _bottle(scope, bid)) for bid in names]


def _launcher(scope: Any, entry: dict[str, Any]) -> dict[str, Any]:
    game_id = str(entry["id"]).partition(":")[2]
    items = list(peers.call(peers.LAUNCHER_VERIFY, scope.ctx, game_id))
    steps = {"LAUNCHER_FAILED": {"command": f"gameport game launcher {game_id} rebuild"}}
    if any(item.status == "fail" and item.repair == "setup" for item in items):
        steps["NOT_FOUND"] = SETUP_STEP
    return summarise(
        f"launchers.{game_id}",
        "launchers",
        items,
        source=redact(str(entry.get("path", "")), scope.ctx.home) or None,
        steps=steps,
    )


def launchers(scope: Any) -> list[dict[str, Any]]:
    entries = [
        e for e in scope.ctx.state.manifest().entries if e.get("kind") == "app-bundle" and e.get("owned")
    ]
    if scope.game:
        entries = [e for e in entries if e.get("id") == f"launcher:{scope.game}"]
    return [
        guarded(f"launchers.{str(e['id']).partition(':')[2]}", "Info.plist", lambda e=e: _launcher(scope, e))
        for e in entries
    ]


def _on_gptk(state: Any, game_id: str) -> bool:
    """The game's bottle already runs on a GPTK engine (moved after the import); unknown counts as not."""
    try:
        record = bottle_mod.try_load(state, bottle_mod.bottle_for_game(state, game_id))
        return record is not None and layout.split_engine_id(record["engine"])[1] is not None
    except (GameportError, KeyError, ValueError):
        return False


def _game(scope: Any, game_id: str) -> dict[str, Any]:
    recipe = peers.call(peers.RECIPE_LOAD, scope.ctx.state.root, game_id)
    if recipe.get("provisional") != PROVISIONAL or _on_gptk(scope.ctx.state, game_id):
        return make_check(
            f"games.{game_id}",
            "ok",
            version=str((recipe.get("engine") or {}).get("use") or ""),
            source="recipe.json",
        )
    message = (
        f"{game_id} was ported before GPTK was imported, so it plays on DXVK or vkd3d; nothing moves it to "
        "D3DMetal by itself"
    )
    step = {
        "text": "Move it with one recorded, reversible change, then test-launch it.",
        "command": f"gameport game set {game_id} engine=default",
    }
    return info_warning(f"games.{game_id}", message, step, source="recipe.json", provisional=PROVISIONAL)


def games(scope: Any) -> list[dict[str, Any]]:
    root = scope.ctx.state.root
    if not gptk_store.imported_ids(root):
        return []
    folder = layout.games_dir(root)
    names = sorted(n for n in os.listdir(folder) if valid_id(n)) if os.path.isdir(folder) else []
    if scope.game:
        names = [n for n in names if n == scope.game]
    return [guarded(f"games.{gid}", "recipe.json", lambda gid=gid: _game(scope, gid)) for gid in names]


def crossover(scope: Any) -> list[dict[str, Any]]:
    """Information only: gameport does not run games through CrossOver (D-20), so nothing about it fails
    doctor."""
    info = crossover_mod.detect(scope.ctx, verify=scope.deep)
    source = "~/Applications or /Applications"
    if info is None:
        message = "CrossOver is not installed (gameport does not use it)"
        return [make_check("crossover", "skip", source=source, message=message)]
    fields = {
        "version": info["version"],
        "source": info["shown"],
        "build": info["build"],
        "d3dmetal_version": info["d3dmetal_version"],
        "quarantined": info["quarantined"],
        "signature": info["signature"]["status"],
        "used_by_default": False,
    }
    problems = []
    if info["quarantined"]:
        problems.append("it still carries Gatekeeper's quarantine")
    if info["signature"]["status"] == "invalid":
        problems.append("its code signature does not verify")
    if not problems:
        return [make_check("crossover", "ok", **fields)]
    message = f"CrossOver is present, and gameport does not use it: {'; '.join(problems)}"
    step = {"text": "Nothing in gameport needs CrossOver; this is for your information only."}
    return [info_warning("crossover", message, step, **fields)]
