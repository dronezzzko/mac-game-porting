"""`gameport game ...` (DESIGN.md section 5.2): the handlers behind cli.py's dispatch table (game_cmd:<verb>;
list, set and undo's neighbours are list_ and set_). Changes go through gameport.changes, one at a time;
`game confirm` gives a pending change its kept verdict and, with --main-menu, records in the recipe whether
the main menu was reached; deletions need the game id typed at a terminal or a --confirm the user typed
(NEEDS_CONFIRMATION, 20, otherwise): a bottle holds the game's saved games."""

from __future__ import annotations

import os
import shlex
from typing import Any

from gameport import (
    bottle,
    changes,
    checks,
    fixes,
    game_views,
    layout,
    ledger,
    peers,
    port_state,
    recipe_new,
    runlogs,
    system,
    uninstall_plan,
    winerun,
)
from gameport import diagnose as diagnosis
from gameport import launch as launches
from gameport import launcher as launchers
from gameport import recipe as recipes
from gameport import screenshot as screenshots
from gameport.errors import GameportError
from gameport.log import redact

KEEP_VERDICT = "kept without a main-menu verdict"
PROVISIONAL = "gptk-absent"


def _bottle(ctx: Any, game_id: str) -> str:
    return bottle.bottle_for_game(ctx.state, game_id)


def list_(ctx: Any, args: Any) -> dict[str, Any]:
    return game_views.listing(ctx)


def show(ctx: Any, args: Any) -> dict[str, Any]:
    return game_views.show(ctx, args.id)


def settings(ctx: Any, args: Any) -> dict[str, Any]:
    return {"game": args.id, **changes.describe(ctx, _bottle(ctx, args.id))}


def history(ctx: Any, args: Any) -> dict[str, Any]:
    doc = recipes.try_load(ctx.state.root, args.id) or {}
    return {
        "game": args.id,
        **changes.history(ctx, _bottle(ctx, args.id)),
        "recipe_history": doc.get("history", []),
    }


def logs(ctx: Any, args: Any) -> dict[str, Any]:
    return game_views.logs(ctx, args.id, path_only=args.path, last=args.last)


def launch(ctx: Any, args: Any) -> dict[str, Any]:
    return launches.launch_game(
        ctx,
        args.id,
        test=args.test,
        diagnose=args.diagnose,
        timeout=args.timeout,
        from_launcher=args.from_launcher,
        game_args=list(args.game_args or []),
    )


def stop(ctx: Any, args: Any) -> dict[str, Any]:
    return launches.stop_game(ctx, args.id, force=args.force)


def set_(ctx: Any, args: Any) -> dict[str, Any]:
    bottle_id = _bottle(ctx, args.id)
    return {
        "game": args.id,
        **changes.set_value(ctx, bottle_id, args.key, args.value, experimental=args.experimental),
    }


def unset(ctx: Any, args: Any) -> dict[str, Any]:
    return {"game": args.id, **changes.unset(ctx, _bottle(ctx, args.id), args.key)}


def _change_text(entry: dict[str, Any]) -> str:
    return f"{entry.get('key')}={changes.display(entry.get('after'))}"


def _engine_part(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """What a keep may rewrite in the recipe (_record_kept): engine.requires and the provisional mark."""
    if doc is None:
        return None
    return {"requires": list(doc["engine"].get("requires") or []), "provisional": doc.get("provisional")}


def _undo_engine_part(doc: dict[str, Any], record: dict[str, Any], undone: dict[str, Any]) -> None:
    """An undone engine change that was kept puts the recipe's engine.requires and provisional mark back as
    they were before the keep. A keep recorded without them leaves both to follow the bottle's engine:
    D3DMetal is required only on a GPTK engine, and a +none engine is provisional again when port's pick for
    a GPTK engine is d3dmetal."""
    kept = [found for found in undone.get("verdicts") or [] if found.get("result") == ledger.KEPT]
    if undone.get("kind") != "engine" or not kept:
        return
    before = kept[-1].get("recipe_before")
    if isinstance(before, dict):
        doc["engine"]["requires"] = list(before.get("requires") or [])
        doc["provisional"] = before.get("provisional")
        return
    on_gptk = layout.split_engine_id(record["engine"])[1] is not None
    auto = record.get("auto_backend")
    doc["engine"]["requires"] = ["d3dmetal"] if on_gptk else []
    if on_gptk:
        doc["provisional"] = None
    elif isinstance(auto, dict) and auto.get("gptk") == "d3dmetal":
        doc["provisional"] = PROVISIONAL


def undo(ctx: Any, args: Any) -> dict[str, Any]:
    """`game undo ID [--confirm ID]`: the newest pending or kept change is reverted, and the recipe follows
    the bottle, an undone engine change's keep included (_undo_engine_part). The typed ids go to
    changes.undo_last, which asks before an undo that puts a snapshot back (the saved games roll back with
    it)."""
    game_id = args.id
    bottle_id = _bottle(ctx, game_id)
    result = changes.undo_last(ctx, bottle_id, handlers={"fix": fixes.undo_step}, confirm=args.confirm)
    _recipe_after_undo(ctx, game_id, bottle_id, result["undone"])
    return {"game": game_id, **result}


def rollback_engine(ctx: Any, game_id: str, kind: str) -> dict[str, Any]:
    """`runtime rollback` / `gptk rollback --game G` (defaults.GAME_ROLLBACK_HANDLER): the bottle goes back to
    its previous runtime or GPTK build (bottle.rollback_engine). When that is the undo of the newest change,
    the recipe follows it as after `game undo`; a new switch leaves the recipe to its keep, as `game set`
    does."""
    result = bottle.rollback_engine(ctx, game_id, kind)
    if "undone" in result:
        _recipe_after_undo(ctx, game_id, bottle.bottle_for_game(ctx.state, game_id), result["undone"])
    return {"game": game_id, **result}


def _recipe_after_undo(ctx: Any, game_id: str, bottle_id: str, undone: dict[str, Any]) -> None:
    """The recipe follows the bottle after an undo: its settings, an undone dependency, an undone keep of an
    engine change (_undo_engine_part), and the history."""
    record = bottle.load(ctx.state, bottle_id)

    def change(doc: dict[str, Any]) -> None:
        recipes.sync_from_bottle(doc, record)
        if undone.get("kind") == "deps" and undone.get("key") in doc["bottle"]["deps"]:
            doc["bottle"]["deps"].remove(undone["key"])
        _undo_engine_part(doc, record, undone)
        doc["history"].append(recipes.history_item(_change_text(undone), "undone", "the same or worse"))

    recipes.update(ctx.state, game_id, change)


def fix(ctx: Any, args: Any) -> dict[str, Any]:
    if args.action == "list":
        return fixes.list_fixes(ctx, args.id)
    if args.action == "apply":
        return fixes.apply(ctx, args.id, args.target)
    return fixes.revert(ctx, args.id, args.target)


def deps(ctx: Any, args: Any) -> dict[str, Any]:
    """`game deps ID list|add VERB [--accept-installer-eula]`: the dependency module's allowlist and install
    (snapshot first; a verb under a licence only after the user accepts it)."""
    if args.action == "list":
        return {"game": args.id, **peers.list_deps(ctx, args.id)}
    accepted = bool(args.accept_installer_eula)
    return {"game": args.id, **peers.add_dep(ctx, args.id, args.target, accept_license=accepted)}


def diagnose(ctx: Any, args: Any) -> dict[str, Any]:
    return diagnosis.diagnose(ctx, args.id, run=args.run)


def _checked_on(ctx: Any, record: dict[str, Any]) -> dict[str, Any]:
    """The macOS version, runtime and GPTK version a main-menu verdict was given on."""
    version = system.probe(ctx.host, [system.SW_VERS, "--productVersion"])
    part = recipe_new.engine_part(ctx.state.root, record, [])
    macos = version.stdout.strip() if version.ok else ""
    return {"macos": macos or None, "runtime": part["min_runtime"], "gptk": part["min_gptk"]}


def _record_kept(
    doc: dict[str, Any], record: dict[str, Any], kept: dict[str, Any] | None, verdict: str
) -> None:
    """The recipe follows the bottle after a keep: its settings, a kept dependency or engine, the history. A
    bottle on a GPTK engine is no longer provisional, whenever it was moved there."""
    recipes.sync_from_bottle(doc, record)
    if layout.split_engine_id(record["engine"])[1] is not None:
        doc["provisional"] = None
    if kept:
        if kept.get("kind") == "deps" and kept.get("key") not in doc["bottle"]["deps"]:
            doc["bottle"]["deps"].append(kept["key"])
        if kept.get("kind") == "engine":
            has_gptk = layout.split_engine_id(record["engine"])[1] is not None
            doc["engine"]["requires"] = ["d3dmetal"] if has_gptk else []
        doc["history"].append(recipes.history_item(_change_text(kept), "kept", verdict))


def _keep(ctx: Any, game_id: str) -> dict[str, Any]:
    """`game confirm ID --keep`: the pending change is kept; the recipe's verification and status stay as they
    are, since nobody said whether the main menu is on screen."""
    state = ctx.state
    bottle_id = _bottle(ctx, game_id)
    before = _engine_part(recipes.try_load(state.root, game_id))
    result = changes.keep_pending(ctx, bottle_id, evidence=KEEP_VERDICT, recipe_before=before)
    kept = result.get("kept")
    if kept:
        record = bottle.load(state, bottle_id)
        doc = recipes.update(state, game_id, lambda found: _record_kept(found, record, kept, KEEP_VERDICT))
    else:
        doc = recipes.try_load(state.root, game_id)
    unchanged = "; the main-menu verdict and the status are unchanged" if kept else ""
    return {
        "game": game_id,
        "kept": kept,
        "main_menu": ((doc or {}).get("verification") or {}).get("main_menu"),
        "status": (doc or {}).get("status"),
        "message": result["message"] + unchanged,
    }


def confirm(ctx: Any, args: Any) -> dict[str, Any]:
    """`game confirm ID --main-menu yes|no | --keep`: yes keeps the pending change and records that the main
    menu was reached; no keeps it as better, but not there yet; --keep keeps it and records no menu verdict
    (a tuning change, or a problem that is not about the menu)."""
    if args.keep:
        return _keep(ctx, args.id)
    state, game_id = ctx.state, args.id
    bottle_id = _bottle(ctx, game_id)
    reached = args.main_menu == "yes"
    verdict = "main menu reached" if reached else "better; the main menu is not reached yet"
    before = _engine_part(recipes.try_load(state.root, game_id))
    result = changes.keep_pending(
        ctx, bottle_id, evidence=f"main menu: {args.main_menu}", recipe_before=before
    )
    record = bottle.load(state, bottle_id)
    kept = result.get("kept")
    kept_runs = runlogs.stamps(state.root, bottle_id)
    launch = runlogs.read(runlogs.run_dir(state.root, bottle_id, kept_runs[0])) if kept_runs else {}
    checked_on = _checked_on(ctx, record)

    def change(doc: dict[str, Any]) -> None:
        _record_kept(doc, record, kept, verdict)
        verification = doc["verification"]
        if launch.get("window"):
            verification["window_seen"] = bool(launch["window"].get("seen"))
        if isinstance(launch.get("proof"), dict):
            verification["d3dmetal_proven"] = bool(launch["proof"].get("proven"))
        verification["main_menu"] = "reached" if reached else "not-reached"
        verification["checked_on"] = checked_on
        if reached:
            doc["status"], doc["engine"]["tested_with"] = "working", record["engine"]
            doc["history"].append(recipes.history_item("main menu", "confirmed", f"on {record['engine']}"))
        elif doc["status"] == "untested":
            doc["status"] = "unconfirmed"

    doc = recipes.update(state, game_id, change)
    message = f"{result['message']}; {verdict}" if kept else verdict
    return {
        "game": game_id,
        "kept": kept,
        "main_menu": "reached" if reached else "not-reached",
        "status": (doc or {}).get("status"),
        "message": message,
    }


def recipe(ctx: Any, args: Any) -> dict[str, Any]:
    """`game recipe ID [--export [FILE]]`: show the recipe, or write a validated copy (games/<id>/export/)."""
    if args.export is None:
        doc = recipes.load(ctx.state.root, args.id)
        return {
            "game": args.id,
            "path": redact(layout.game_recipe(ctx.state.root, args.id), ctx.home),
            "recipe": doc,
        }
    path = recipes.export(ctx, args.id, args.export or None)
    shown = redact(path, ctx.home)
    return {
        "game": args.id,
        "exported": shown,
        "message": f"exported the recipe to {shown}; review it before sharing it in {ctx.repo}/recipes/",
        "next_step": {"command": f"gameport recipe validate {shlex.quote(shown)}"},
    }


def screenshot(ctx: Any, args: Any) -> dict[str, Any]:
    """`game screenshot ID`: a PNG of the running game's window in its latest run folder (needs Screen
    Recording, 17)."""
    return screenshots.capture(ctx, args.id)


def launcher(ctx: Any, args: Any) -> dict[str, Any]:
    """`game launcher ID create|verify|rebuild|remove [--dir DIR]`."""
    game_id = args.id
    if args.action == "create":
        app = launchers.create(ctx, game_id, directory=args.dir)
        shown = redact(app, ctx.home)
        return {
            "game": game_id,
            "launcher": shown,
            "message": f"double-click {os.path.basename(app)} in "
            f"{redact(os.path.dirname(app), ctx.home)} to play",
        }
    if args.action == "verify":
        found = launchers.verify(ctx, game_id)
        failed = checks.first_error(found, f"the launcher of {game_id}")
        if failed is not None:
            if next(c for c in found if c.status == "fail").repair == "setup":
                failed.next_step = launchers.TOOL_STEP
            raise failed
        return {"game": game_id, "checks": [c.as_dict() for c in found], "message": "the launcher is intact"}
    if args.action == "rebuild":
        return launchers.rebuild(ctx, game_id, directory=args.dir)
    return launchers.remove(ctx, game_id)


def snapshot(ctx: Any, args: Any) -> dict[str, Any]:
    return {"game": args.id, **changes.snapshot(ctx, _bottle(ctx, args.id))}


def restore(ctx: Any, args: Any) -> dict[str, Any]:
    return {"game": args.id, **changes.restore(ctx, _bottle(ctx, args.id), args.snapshot)}


def _remove_cache(ctx: Any, game_id: str) -> tuple[list[str], list[str]]:
    """(removed, left): only an entry that names one folder in D3DMetal's shared cache folder is deleted; any
    other recorded path stays on disk and in the manifest, as uninstall leaves it."""
    removed, left = [], []
    for entry in runlogs.cache_entries(ctx.state, game_id):
        path = entry.get("path")
        if not isinstance(path, str) or uninstall_plan._d3dm_name(path) is None:
            left.append(str(path))
            continue
        ctx.host.remove(ctx.state.expand_manifest_path(path))
        ctx.state.manifest().remove_entry(entry["id"])
        removed.append(path)
    return removed, left


def delete(ctx: Any, args: Any) -> dict[str, Any]:
    """`game delete ID [--confirm ID]`: the launcher (when unchanged), the game's shader-cache folders in
    D3DMetal's cache, the bottle with its saved games, games/<id>/ and the port record, so `port --resume ID`
    finds nothing stale. Needs the id typed at a terminal, or --confirm ID."""
    state, game_id = ctx.state, args.id
    bottle_id = _bottle(ctx, game_id)
    doc = recipes.try_load(state.root, game_id) or {}
    folder = redact(layout.bottle_dir(state.root, bottle_id), ctx.home)
    question = (
        f"Delete {doc.get('title') or game_id} ({game_id})? Its bottle holds the game's saved games, which "
        "are deleted with it."
    )
    step = {
        "text": f"Run it in Terminal and type {game_id}, or type `--confirm {game_id}` yourself.",
        "command": f"gameport game delete {game_id} --confirm {game_id}",
    }
    if not ctx.ui.confirm_word(game_id, question, confirmed=args.confirm, next_step=step, evidence=[folder]):
        raise GameportError(
            "NEEDS_CONFIRMATION", f"{game_id} was not typed: nothing was deleted", next_step=step
        )
    record = bottle.try_load(state, bottle_id)
    if record is not None:
        winerun.ensure_idle(state, record)
    entry = state.manifest().find(launchers.manifest_id(game_id))
    kept = (
        []
        if entry is None or launchers.remove_owned(ctx, entry)
        else [state.expand_manifest_path(entry["path"])]
    )
    cache, cache_left = _remove_cache(ctx, game_id)
    bottle.delete(ctx, bottle_id, confirmed=True)
    ctx.host.remove(layout.game_dir(state.root, game_id))
    ctx.host.remove(port_state.path(state.root, game_id))
    left = [redact(path, ctx.home) for path in kept]
    message = f"deleted {game_id} and its bottle" + (
        f"; the changed launcher {left[0]} was left" if left else ""
    )
    if cache_left:
        message += f"; left what is not a D3DMetal cache folder: {', '.join(cache_left)}"
    return {
        "game": game_id,
        "deleted": True,
        "bottle": bottle_id,
        "cache_removed": cache,
        "cache_left": cache_left,
        "kept": left,
        "message": message,
    }
