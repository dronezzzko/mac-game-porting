"""Reversible file fixes (DESIGN.md sections 7.4 and 10.1). A fix is data in the recipe (from engine data or a
curated recipe): op move-aside with a glob relative to the game folder. Applying it moves the matching files
of the bottle's own copy into bottles/<id>/disabled/<fix-id>/, after writing a sha256 manifest; it never
renames a file in place, since renamed boot videos still play (unity-06). Reverting moves them back only when
every hash still matches (FILE_CHANGE_FAILED, 88, otherwise). A fix is refused on an in-place game
(INPLACE_CONFLICT, 37): gameport never changes the user's own folder. Each apply and revert is one change in
the bottle's ledger, with its undo step, and is recorded in the recipe."""

from __future__ import annotations

import contextlib
import fnmatch
import json
import os
from typing import Any

from gameport import bottle, changes, gameloc, layout, ledger, recipe
from gameport.errors import GameportError
from gameport.filetree import sha256_file
from gameport.log import utc_iso

MANIFEST = "manifest.json"
FILES = "files"
MAX_FILES = 256
WILDCARDS = set("*?[")


def _game(ctx: Any, game_id: str) -> tuple[str, dict[str, Any], dict[str, Any], gameloc.Location]:
    state = ctx.state
    bottle_id = bottle.bottle_for_game(state, game_id)
    record = bottle.load(state, bottle_id)
    doc = recipe.load(state.root, game_id)
    location = gameloc.locate(
        state.root, game_id, record, recipe.local(state.root, game_id), doc["launch"]["exe"]
    )
    return bottle_id, record, doc, location


def _find(doc: dict[str, Any], fix_id: str) -> dict[str, Any]:
    for fix in doc["fixes"]:
        if fix["id"] == fix_id:
            return fix
    raise GameportError(
        "NOT_FOUND",
        f"the game {doc['id']} has no file fix {fix_id}",
        choices=[fix["id"] for fix in doc["fixes"]],
        next_step={"command": f"gameport game fix {doc['id']} list"},
    )


def _segments_match(parts: list[str], pattern: list[str]) -> bool:
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return any(_segments_match(parts[index:], pattern[1:]) for index in range(len(parts) + 1))
    return (
        bool(parts)
        and fnmatch.fnmatchcase(parts[0].lower(), pattern[0].lower())
        and _segments_match(parts[1:], pattern[1:])
    )


def matches(location: gameloc.Location, glob: str) -> list[str]:
    """Regular files of the game folder whose relative path matches glob (** spans folders; case is
    ignored, as on Windows); links are never followed or moved."""
    pattern = [part for part in glob.replace("\\", "/").split("/") if part not in ("", ".")]
    if not pattern or ".." in pattern:
        raise GameportError("RECIPE_INVALID", f"the fix glob {glob!r} must stay inside the game folder")
    fixed = 0
    while fixed < len(pattern) - 1 and not set(pattern[fixed]) & WILDCARDS and pattern[fixed] != "**":
        fixed += 1
    start = os.path.join(location.unix_dir, *pattern[:fixed])
    found = []
    for dirpath, dirnames, filenames in os.walk(start):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, location.unix_dir).replace(os.sep, "/")
            if not os.path.islink(path) and os.path.isfile(path) and _segments_match(rel.split("/"), pattern):
                found.append(rel)
    if len(found) > MAX_FILES:
        raise GameportError("FILE_CHANGE_FAILED", f"the fix glob {glob!r} matches {len(found)} files")
    return found


def store(root: str, bottle_id: str, fix_id: str) -> str:
    return os.path.join(layout.bottle_disabled(root, bottle_id), fix_id)


def _failed(message: str, evidence: Any = None) -> GameportError:
    return GameportError("FILE_CHANGE_FAILED", message, evidence=evidence)


def move_aside(
    state: Any,
    location: gameloc.Location,
    fix_id: str,
    rels: list[str],
    moved: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Record each file's size and sha256, then move it into disabled/<fix-id>/files/ (same volume). `moved`
    collects the files moved so far; when a failure moved none, the store made here is removed again."""
    moved = [] if moved is None else moved
    folder = store(state.root, location.bottle_id, fix_id)
    if os.path.lexists(folder):
        raise _failed(f"an earlier run left files of the fix {fix_id} aside; revert it first")
    entries = [
        {
            "path": rel,
            "size": os.path.getsize(location.unix_path(rel)),
            "sha256": sha256_file(location.unix_path(rel)),
        }
        for rel in rels
    ]
    manifest = {"fix": fix_id, "game_dir": location.win_dir, "at": utc_iso(), "files": entries}
    state.host.write_json(os.path.join(folder, MANIFEST), manifest)
    try:
        for entry in entries:
            target = os.path.join(folder, FILES, *entry["path"].split("/"))
            state.host.makedirs(os.path.dirname(target))
            try:
                state.host.rename(location.unix_path(entry["path"]), target)
            except OSError as exc:
                raise _failed(f"could not move {entry['path']} aside: {exc.strerror}") from exc
            moved.append(entry["path"])
            if sha256_file(target) != entry["sha256"]:
                raise _failed(f"{entry['path']} changed while it was moved aside")
    except Exception:
        if not moved:
            with contextlib.suppress(OSError, GameportError):
                state.host.remove(folder)
        raise
    return entries


def read_manifest(state: Any, bottle_id: str, fix_id: str) -> dict[str, Any] | None:
    path = os.path.join(store(state.root, bottle_id, fix_id), MANIFEST)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"the record of the fix {fix_id} is unreadable: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise GameportError("STATE_INVALID", f"the record of the fix {fix_id} is damaged")
    return data


def _restore_plan(state: Any, location: gameloc.Location, fix_id: str, files: list[dict]) -> list[tuple]:
    """(stored, target) moves; every hash is checked before anything moves."""
    folder = os.path.join(store(state.root, location.bottle_id, fix_id), FILES)
    moves = []
    for entry in files:
        stored = os.path.join(folder, *entry["path"].split("/"))
        target = location.unix_path(entry["path"])
        here = os.path.isfile(target) and not os.path.islink(target)
        if os.path.lexists(stored):
            if sha256_file(stored) != entry["sha256"]:
                raise _failed(
                    f"the copy of {entry['path']} that gameport moved aside no longer matches its hash"
                )
            if os.path.lexists(target) and not (here and sha256_file(target) == entry["sha256"]):
                raise _failed(
                    f"the game folder now has a different {entry['path']}; gameport left both as they are"
                )
            moves.append((stored, None if os.path.lexists(target) else target))
        elif not (here and sha256_file(target) == entry["sha256"]):
            raise _failed(f"{entry['path']} cannot be put back: the file gameport moved aside is gone")
    return moves


def restore(state: Any, location: gameloc.Location, fix_id: str, moved: list[str] | None = None) -> list[str]:
    """Move every file of the fix back, hash-checked before anything moves; NOTHING_TO_UNDO (96) when it is
    not applied. `moved` collects the files moved back so far."""
    moved = [] if moved is None else moved
    manifest = read_manifest(state, location.bottle_id, fix_id)
    if manifest is None:
        raise GameportError(
            "NOTHING_TO_UNDO",
            f"the fix {fix_id} is not applied",
            next_step={"command": f"gameport game fix {location.game_id} list"},
        )
    moves = _restore_plan(state, location, fix_id, manifest["files"])
    for stored, target in moves:
        if target is not None:
            state.host.makedirs(os.path.dirname(target))
            state.host.rename(stored, target)
            moved.append(target)
    state.host.remove(store(state.root, location.bottle_id, fix_id))
    return [entry["path"] for entry in manifest["files"]]


def _nothing_moved(state: Any, bottle_id: str, change: dict[str, Any], exc: Exception) -> None:
    """A change whose files never moved is failed, not pending: its undo step could not run."""
    why = f"{exc.name}: {exc.message}" if isinstance(exc, GameportError) else f"{type(exc).__name__}: {exc}"
    ledger.append_verdict(state, bottle_id, change["seq"], ledger.FAILED, why)


def _record(state: Any, game_id: str, fix_id: str, files: list[dict[str, Any]], applied: bool) -> None:
    def change(doc: dict[str, Any]) -> None:
        fix = _find(doc, fix_id)
        fix["applied"], fix["files"] = applied, files if applied else []

    recipe.update(state, game_id, change)


def list_fixes(ctx: Any, game_id: str) -> dict[str, Any]:
    """`game fix ID list`: each fix with whether it is applied and how many files it matches now."""
    bottle_id, _, doc, location = _game(ctx, game_id)
    rows = []
    for fix in doc["fixes"]:
        count = (
            len(fix["files"])
            if fix["applied"] or location.in_place
            else len(matches(location, fix["from_glob"]))
        )
        rows.append(
            {
                **{k: fix[k] for k in ("id", "op", "from_glob", "applied", "reason", "offer_on")},
                "files": count,
            }
        )
    note = (
        "this game runs in place from your own folder, so file fixes are refused"
        if location.in_place
        else None
    )
    return {"game": game_id, "bottle": bottle_id, "in_place": location.in_place, "fixes": rows, "note": note}


def _refuse_in_place(location: gameloc.Location, doc: dict[str, Any]) -> None:
    if location.in_place or doc["install"]["mode"] == "in-place":
        raise GameportError(
            "INPLACE_CONFLICT",
            f"{doc['title']} runs in place from your own folder, and gameport never changes it",
            next_step={
                "text": "Port the game again in copy mode (without --in-place); file fixes then work on "
                "the bottle's copy."
            },
        )


def _pending(game_id: str, next_command: str) -> dict[str, Any]:
    return {
        "result": ledger.PENDING,
        "next_step": {
            "text": f"Launch the game, then keep the change with `gameport game confirm {game_id} "
            "--main-menu yes` (or `no`), or `--keep` when it is not about the main menu; or revert it with "
            f"`gameport game undo {game_id}`.",
            "command": next_command,
        },
    }


def apply(ctx: Any, game_id: str, fix_id: str) -> dict[str, Any]:
    """`game fix ID apply FIX`: move the fix's files aside inside the bottle's copy, as one pending change."""
    state = ctx.state
    bottle_id, _, doc, location = _game(ctx, game_id)
    _refuse_in_place(location, doc)
    fix = _find(doc, fix_id)
    if fix["applied"]:
        return {
            "game": game_id,
            "fix": fix_id,
            "changed": False,
            "message": f"the fix {fix_id} is already applied",
        }
    rels = matches(location, fix["from_glob"])
    if not rels:
        raise GameportError("NOT_FOUND", f"no file of the game's copy matches {fix['from_glob']}")
    undo = [{"op": "fix", "action": "revert", "fix": fix_id, "game": game_id}]
    with changes.recorded(
        ctx,
        bottle_id,
        kind="fix",
        key=fix_id,
        before="not applied",
        after="applied",
        undo=undo,
        reason=fix["reason"],
    ) as change:
        moved: list[str] = []
        try:
            files = move_aside(state, location, fix_id, rels, moved)
        except Exception as exc:
            if not moved:
                _nothing_moved(state, bottle_id, change, exc)
            raise
    _record(state, game_id, fix_id, files, True)
    message = f"moved {len(files)} file(s) aside for {fix_id}; launch the game to try it"
    pending = _pending(game_id, f"gameport game launch {game_id}")
    return {
        "game": game_id,
        "bottle": bottle_id,
        "fix": fix_id,
        "change": change["seq"],
        "changed": True,
        "files": [f["path"] for f in files],
        "message": message,
        **pending,
    }


def revert(ctx: Any, game_id: str, fix_id: str) -> dict[str, Any]:
    """`game fix ID revert FIX`: put the files back (hash-checked). A pending apply of this fix is undone;
    a kept one is reverted as a new change."""
    state = ctx.state
    bottle_id, _, doc, location = _game(ctx, game_id)
    _find(doc, fix_id)
    waiting = ledger.pending(state, bottle_id)
    if waiting and waiting["kind"] == "fix" and waiting["key"] == fix_id and waiting["after"] == "applied":
        undone = changes.undo_last(ctx, bottle_id, handlers={"fix": undo_step})
        return {
            "game": game_id,
            "fix": fix_id,
            "undone": undone["undone"],
            "changed": True,
            "message": f"put the files of {fix_id} back (the change is undone)",
        }
    if read_manifest(state, bottle_id, fix_id) is None:
        raise GameportError("NOTHING_TO_UNDO", f"the fix {fix_id} is not applied")
    undo = [{"op": "fix", "action": "apply", "fix": fix_id, "game": game_id}]
    with changes.recorded(
        ctx,
        bottle_id,
        kind="fix",
        key=fix_id,
        before="applied",
        after="not applied",
        undo=undo,
        reason="revert",
    ) as change:
        moved_back: list[str] = []
        try:
            restored = restore(state, location, fix_id, moved_back)
        except Exception as exc:
            if not moved_back:
                _nothing_moved(state, bottle_id, change, exc)
            raise
    _record(state, game_id, fix_id, [], False)
    message = f"put {len(restored)} file(s) of {fix_id} back; launch the game to compare"
    pending = _pending(game_id, f"gameport game launch {game_id}")
    return {
        "game": game_id,
        "bottle": bottle_id,
        "fix": fix_id,
        "change": change["seq"],
        "changed": True,
        "files": restored,
        "message": message,
        **pending,
    }


def undo_step(ctx: Any, bottle_id: str, entry: dict[str, Any], step: dict[str, Any]) -> None:
    """changes.undo_last's handler for {"op": "fix"}: the opposite of what the change did."""
    state = ctx.state
    game_id, fix_id = step["game"], step["fix"]
    record = bottle.load(state, bottle_id)
    doc = recipe.load(state.root, game_id)
    location = gameloc.locate(
        state.root, game_id, record, recipe.local(state.root, game_id), doc["launch"]["exe"]
    )
    if step["action"] == "revert":
        restore(state, location, fix_id)
        _record(state, game_id, fix_id, [], False)
        return
    fix = _find(doc, fix_id)
    files = move_aside(state, location, fix_id, matches(location, fix["from_glob"]))
    _record(state, game_id, fix_id, files, True)
