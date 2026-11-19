"""`gameport runtime list | install | verify | use | rollback | remove` (DESIGN 5.2, 6.5)."""

from __future__ import annotations

import argparse
import json
from typing import Any

from gameport import defaults, engine, layout, pins, runtime, runtime_check
from gameport import state as state_mod
from gameport.errors import GameportError
from gameport.log import redact


def prepare_root(ctx: Any) -> None:
    """A root that has no layout yet gets the DESIGN 4.1 checks (ROOT_UNSUITABLE, 45) and its layout.json."""
    if ctx.state.layout_version() is None:
        state_mod.check_root_suitable(ctx.host, ctx.root, ctx.home, ctx.repo)
        ctx.state.ensure_layout()


def engine_rows(root: str, eids: list[str], default: str | None) -> list[dict[str, Any]]:
    users = engine.engine_users(root)
    return [
        {
            "id": eid,
            "selftest": engine.selftest_status(root, eid),
            "games": users.get(eid, []),
            "default": eid == default,
        }
        for eid in eids
    ]


def _installed(root: str, row: dict[str, Any]) -> str:
    try:
        record = runtime.read_files(root, row["id"])
    except GameportError:
        return "damaged"
    if record is None:
        return "no"
    return "yes" if record.get("archive", {}).get("sha256") == row["sha256"] else "unpinned build"


def list_(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    root, doc = ctx.state.root, pins.load()
    default = defaults.current(ctx.state)
    all_engines = engine.engine_ids(root)
    rows = []
    for row in pins.runtime_rows(doc):
        mine = [eid for eid in all_engines if layout.split_engine_id(eid)[0] == row["id"]]
        rows.append(
            {
                "id": row["id"],
                "pinned": True,
                "pin_default": row["default"],
                "wine_version": row.get("wine_version"),
                "release": row.get("release"),
                "installed": _installed(root, row),
                "verified": row.get("verified", [])[-1:],
                "engines": engine_rows(root, mine, default),
            }
        )
    for rid in runtime.installed_ids(root):
        if not pins.is_pinned(rid, doc):
            mine = [eid for eid in all_engines if layout.split_engine_id(eid)[0] == rid]
            rows.append(
                {"id": rid, "pinned": False, "installed": "yes", "engines": engine_rows(root, mine, default)}
            )
    for row in rows:
        marks = " (pinned default)" if row.get("pin_default") else ("" if row["pinned"] else " (not pinned)")
        ctx.ui.out(f"{row['id']}{marks}: installed {row['installed']}, {row.get('wine_version') or '?'}")
        for item in row["engines"]:
            users = ", ".join(item["games"]) or "no games"
            flag = " [default]" if item["default"] else ""
            ctx.ui.out(f"  engine {item['id']}{flag}: self-test {item['selftest']}, {users}")
    return {"runtimes": rows, "default_engine": default}


def install(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    pins.runtime_pin(args.id)
    prepare_root(ctx)
    with ctx.state.global_lock(ctx.command):
        result = runtime.install(ctx, args.id)
    result["path"] = redact(result["path"], ctx.home)
    result["message"] = f"The runtime {args.id} is installed and verified."
    return result


def verify(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    ids = [args.id] if args.id else runtime.installed_ids(ctx.state.root)
    if not ids:
        raise GameportError(
            "NOT_FOUND", "no runtime is installed", next_step={"command": "gameport runtime list"}
        )
    if args.repair:
        with ctx.state.global_lock(ctx.command):
            results = [runtime_check.verify(ctx, rid, deep=args.deep, fix=True) for rid in ids]
    else:
        results = [runtime_check.verify(ctx, rid, deep=args.deep, fix=False) for rid in ids]
    for item in results:
        ctx.ui.out(
            f"{item['runtime']}: ok"
            + (f" (repaired: {'; '.join(item['repaired'])})" if item["repaired"] else "")
        )
    return {"runtimes": results}


def engines_in_use(ctx: Any, eids: list[str]) -> list[str]:
    """ "<engine>: <games>" for each engine a game or the default uses (remove refuses those, CONFLICT 94)."""
    users, default = engine.engine_users(ctx.state.root), defaults.current(ctx.state)
    return [
        f"{eid}: " + (", ".join(users.get(eid, [])) or "the default engine")
        for eid in eids
        if users.get(eid) or eid == default
    ]


def game_bottle(root: str, game_id: str) -> str:
    """The game's bottle as the bottle module finds it: games/<id>/local.json "bottle", else the game's id."""
    try:
        with open(layout.game_local(root, game_id), encoding="utf-8") as handle:
            local = json.load(handle)
    except FileNotFoundError:
        return game_id
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"local.json of {game_id} is unreadable: {exc}") from exc
    bottle_id = local.get("bottle") if isinstance(local, dict) else None
    return bottle_id if isinstance(bottle_id, str) and state_mod.valid_id(bottle_id) else game_id


def game_engine(root: str, game_id: str) -> str:
    if not state_mod.valid_id(game_id):
        raise GameportError("USAGE", f"{game_id!r} is not a valid game id")
    bottle_id = game_bottle(root, game_id)
    for eid, bottles in engine.engine_users(root).items():
        if bottle_id in bottles:
            return eid
    raise GameportError(
        "NOT_FOUND", f"there is no game {game_id}", next_step={"command": "gameport game list"}
    )


def use(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    pins.runtime_pin(args.id)
    runtime_check.require_installed(ctx.state.root, args.id)
    with ctx.state.global_lock(ctx.command):
        if args.game:
            gptk_id = layout.split_engine_id(game_engine(ctx.state.root, args.game))[1]
            eid = engine.ensure_engine(ctx, args.id, gptk_id)
            result = defaults.switch_game(ctx, args.game, eid)
            result.setdefault("message", f"{args.game} now runs on {eid}.")
            return result
        eid = defaults.target(ctx.state, "runtime", args.id)
        engine.ensure_engine(ctx, args.id, layout.split_engine_id(eid)[1])
        result = defaults.switch(ctx, "runtime", eid)
    result["message"] = f"New games use {eid}" + ("." if result["changed"] else " (no change).")
    return result


def rollback(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    with ctx.state.global_lock(ctx.command):
        if args.game:
            return defaults.rollback_game(ctx, args.game, "runtime")
        result = defaults.rollback(ctx, "runtime")
    result["message"] = f"New games use {result['default_engine']} again."
    return result


def remove(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """Remove a runtime and its engines; CONFLICT (94) while a game or the default uses it; confirm (20)."""
    root, rid = ctx.state.root, args.id
    runtime_check.require_installed(root, rid)
    with ctx.state.global_lock(ctx.command):
        mine = [eid for eid in engine.engine_ids(root) if layout.split_engine_id(eid)[0] == rid]
        busy = engines_in_use(ctx, mine)
        if busy:
            raise GameportError(
                "CONFLICT",
                f"the runtime {rid} is still in use",
                evidence=busy,
                next_step="Switch those games and the default to another runtime first.",
            )
        question = f"Remove the runtime {rid}" + (f" and its engines {', '.join(mine)}" if mine else "") + "?"
        if not ctx.ui.confirm_word(rid, question, confirmed=args.confirm):
            raise GameportError("NEEDS_CONFIRMATION", f"{rid} was not confirmed; nothing was removed")
        for eid in mine:
            engine.remove_engine(ctx, eid)
        ctx.host.remove(layout.runtime_dir(root, rid))
        ctx.state.manifest().remove_entry(runtime.manifest_id(rid))
    return {
        "removed": [rid, *mine],
        "message": f"Removed the runtime {rid}; its download stays in the cache.",
    }
