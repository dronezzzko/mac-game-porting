"""Recipes (DESIGN.md section 10.1): games/<id>/recipe.json, the portable gameport.recipe/1 description of
how a game is installed and run, and games/<id>/local.json, the machine-local part (source path, bottle, game
folder in the bottle, launcher) that is never exported. Curated, shareable recipes live in <repo>/recipes/.
Validation is in recipe_check.py, building a new recipe in recipe_new.py."""

from __future__ import annotations

import json
import os
from typing import Any, Callable

from gameport import bottle, gameloc, layout, paths, recipe_check, recipe_new
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.state import valid_id

LOCAL_SCHEMA = "gameport.local/1"
EXPORT_FOLDER = "export"
MODES = {"copy": "copy", "in-place": "in-place", "in_place": "in-place", "inplace": "in-place"}
find_curated = recipe_new.find_curated
fingerprint = recipe_new.fingerprint


def _read(path: str, what: str) -> Any:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"{what} is unreadable: {exc}") from exc


def try_load(root: str, game_id: str) -> dict[str, Any] | None:
    """games/<id>/recipe.json, validated; None when the game has none."""
    path = layout.game_recipe(root, game_id)
    if not os.path.isfile(path):
        return None
    doc = _read(path, f"the recipe of {game_id}")
    recipe_check.require(doc, what=f"the recipe of {game_id}")
    return doc


def load(root: str, game_id: str) -> dict[str, Any]:
    """The game's recipe: NOT_FOUND (93), STATE_INVALID (90) or RECIPE_INVALID (97) when it cannot be used."""
    doc = try_load(root, game_id)
    if doc is None:
        raise GameportError(
            "NOT_FOUND", f"the game {game_id} has no recipe", next_step={"command": "gameport game list"}
        )
    return doc


def local(root: str, game_id: str) -> dict[str, Any]:
    """games/<id>/local.json, or {} when the game has none."""
    path = layout.game_local(root, game_id)
    data = _read(path, f"local.json of {game_id}") if os.path.isfile(path) else {}
    if not isinstance(data, dict):
        raise GameportError("STATE_INVALID", f"local.json of {game_id} is damaged")
    return data


def save(state: Any, game_id: str, doc: dict[str, Any]) -> str:
    recipe_check.require(doc, what=f"the recipe of {game_id}")
    return state.host.write_json(layout.game_recipe(state.root, game_id), doc)


def save_local(state: Any, game_id: str, data: dict[str, Any]) -> str:
    return state.host.write_json(layout.game_local(state.root, game_id), {**data, "updated_at": utc_iso()})


def update(state: Any, game_id: str, change: Callable[[dict[str, Any]], None]) -> dict[str, Any] | None:
    """Load, change and save the recipe; None when the game has no recipe."""
    doc = try_load(state.root, game_id)
    if doc is None:
        return None
    change(doc)
    save(state, game_id, doc)
    return doc


def update_local(state: Any, game_id: str, **values: Any) -> dict[str, Any]:
    data = local(state.root, game_id)
    data.update(values)
    save_local(state, game_id, data)
    return data


def game_ids(root: str) -> list[str]:
    folder = layout.games_dir(root)
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    return [n for n in names if valid_id(n) and os.path.isfile(layout.game_recipe(root, n))]


def history_item(change: str, result: str, evidence: str | None = None) -> dict[str, Any]:
    shown = evidence[:300] if evidence else None
    return {"at": utc_iso(), "change": change[:300], "result": result, "evidence": shown}


def baseline_values(doc: dict[str, Any]) -> dict[str, Any]:
    """The settings a recipe asks for, in the form baseline.apply_baseline(values=...) takes (port)."""
    values = dict(doc.get("settings") or {})
    prefix = recipe_new.DLL_PREFIX
    values.update({prefix + dll: order for dll, order in (doc.get("dll_overrides") or {}).items()})
    launch, box = doc.get("launch") or {}, doc.get("bottle") or {}
    if launch.get("args"):
        values["launch.args"] = list(launch["args"])
    if launch.get("workdir") not in (None, "", "."):
        values["launch.workdir"] = launch["workdir"]
    if box.get("windows_version") not in (None, "inherit"):
        values["windows.version"] = box["windows_version"]
    if box.get("sync") == "msync":
        values["sync"] = "msync"
    return values


def sync_from_bottle(doc: dict[str, Any], record: dict[str, Any]) -> None:
    """Copy the bottle's current settings into the recipe (after a kept or an undone change)."""
    plain, dlls, moved = recipe_new.split_settings(record.get("settings") or {})
    doc["settings"], doc["dll_overrides"] = plain, dlls
    if "launch.args" in moved:
        doc["launch"]["args"] = list(moved["launch.args"])
    if "launch.workdir" in moved:
        doc["launch"]["workdir"] = moved["launch.workdir"]
    doc["bottle"]["windows_version"] = moved.get("windows.version", "inherit")
    doc["bottle"]["sync"] = record.get("sync") or "none"


def create_game(
    ctx: Any,
    game_id: str,
    *,
    title: str,
    bottle_id: str,
    source_path: str,
    mode: str,
    exe_relpath: str,
    args: list[str] | None,
    settings: dict[str, Any] | None,
    inspection: dict[str, Any] | None,
    game_dir: str | None = None,
) -> dict[str, str]:
    """Write games/<id>/recipe.json and games/<id>/local.json for a game port has put into its bottle.
    exe_relpath is relative to the game folder; game_dir (its Windows path) is found when not given."""
    state = ctx.state
    if not valid_id(game_id) or mode not in MODES:
        raise GameportError("USAGE", f"cannot record the game {game_id!r} in mode {mode!r}")
    exe_rel, mode = exe_relpath.replace("\\", "/").strip("/"), MODES[mode]
    record = bottle.load(state, bottle_id)
    win_dir = gameloc.discover(
        state.root, record, mode=mode, exe_relpath=exe_rel, source_path=source_path, game_dir=game_dir
    )
    fp = recipe_new.fingerprint(gameloc.unix_dir(state.root, record, win_dir), exe_rel)
    report = inspection or {}
    values = recipe_new.canonical(settings)
    doc = recipe_new.new_recipe(
        game_id,
        title,
        report,
        record,
        root=state.root,
        mode=mode,
        fp=fp,
        args=list(args or []),
        values=values,
    )
    doc["fixes"] = recipe_new.engine_fixes(report, exe_rel)
    curated = recipe_new.find_curated(fp)
    if curated is not None:
        recipe_new.merge_curated(doc, curated[1], keep_args=bool(args), keep_values=bool(settings))
    recipe_path = save(state, game_id, doc)
    data = {
        "schema": LOCAL_SCHEMA,
        "game": game_id,
        "bottle": bottle_id,
        "source": os.path.abspath(source_path),
        "mode": mode,
        "game_dir": win_dir,
        "launcher": None,
        "curated": curated[0] if curated else None,
        "created_at": utc_iso(),
    }
    return {"recipe": recipe_path, "local": save_local(state, game_id, data)}


def _inside(path: str, folder: str) -> bool:
    base = os.path.realpath(folder).rstrip(os.sep)
    return path == base or path.startswith(base + os.sep)


def _export_target(ctx: Any, game_id: str, target: str) -> str:
    """The file the user named for --export: a reading whose folder exists, never inside the game's source."""
    for reading in paths.readings(target.strip(), ctx.home):
        path = reading if os.path.isabs(reading) else os.path.abspath(os.path.join(ctx.cwd, reading))
        if os.path.isdir(os.path.dirname(path)) and not os.path.isdir(path):
            break
    else:
        raise GameportError("PATH_NOT_FOUND", f"the folder for {target!r} does not exist")
    real = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    source = local(ctx.state.root, game_id).get("source")
    if isinstance(source, str) and _inside(real, source):
        raise GameportError(
            "PATH_FORBIDDEN",
            "gameport never writes into the game's own folder",
            next_step="Choose another file name for the exported recipe.",
        )
    if os.path.lexists(real):
        try:
            with open(real, encoding="utf-8") as handle:
                same = json.load(handle).get("id") == game_id
        except (OSError, ValueError, AttributeError):
            same = False
        if not same:
            raise GameportError("CONFLICT", f"{redact(real, ctx.home)} exists and is not this game's recipe")
    ctx.host.allow(os.path.dirname(real), tree=False)
    ctx.host.allow(real, tree=False)
    return real


def export(ctx: Any, game_id: str, target: str | None) -> str:
    """Write a validated copy of the recipe: games/<id>/export/<id>.json, or the file the user named."""
    doc = load(ctx.state.root, game_id)
    if target:
        path = _export_target(ctx, game_id, target)
    else:
        path = os.path.join(layout.game_dir(ctx.state.root, game_id), EXPORT_FOLDER, f"{game_id}.json")
    return ctx.host.write_json(path, doc)


def import_file(ctx: Any, raw: str) -> tuple[str, dict[str, Any]]:
    """A recipe file the user names (`port --recipe FILE`, `recipe validate FILE`): the path read the way
    every typed, pasted or dragged path is (DESIGN 5.4), then the schema and privacy rules (97)."""
    path = paths.normalise(raw, home=ctx.home, cwd=ctx.cwd, interactive=ctx.interactive).resolved
    shown = redact(path, ctx.home)
    if not os.path.isfile(path):
        raise GameportError("PATH_NOT_FOUND", f"{shown} is not a file")
    with open(path, "rb") as handle:
        doc, found = recipe_check.parse(handle.read())
    if found:
        raise recipe_check.invalid(found, shown)
    return path, doc


def validate_cmd(ctx: Any, args: Any) -> dict[str, Any]:
    """`gameport recipe validate FILE`: the schema and privacy rules, RECIPE_INVALID (97) on any problem."""
    path, doc = import_file(ctx, args.file)
    shown = redact(path, ctx.home)
    return {
        "valid": True,
        "path": shown,
        "id": doc["id"],
        "title": doc["title"],
        "message": f"{shown} is a valid {recipe_check.RECIPE_SCHEMA} recipe",
    }
