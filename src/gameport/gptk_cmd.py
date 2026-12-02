"""`gameport gptk find | license | import | list | verify | use | rollback | remove` (DESIGN 5.2, 6)."""

from __future__ import annotations

import argparse
import os
from typing import Any

from gameport import (
    checks,
    defaults,
    engine,
    filetree,
    gptk,
    gptk_find,
    gptk_license,
    gptk_store,
    gptk_verify,
    layout,
)
from gameport.errors import GameportError
from gameport.log import redact
from gameport.runtime_cmd import engine_rows, engines_in_use, game_engine, prepare_root

NONE = layout.NO_GPTK
ENGINE_CHECK = "engine:"


def find(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    found = gptk_find.find_images(ctx.home)
    if not found:
        raise gptk_find.no_image()
    for item in found:
        ctx.ui.out(item.label(ctx.home))
    return {
        "images": [{"path": redact(c.path, ctx.home), "kind": c.kind, "version": c.version} for c in found]
    }


def license(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """Read the licence (never mounting), write it as text into the root's cache and say where it is."""
    if args.path:
        candidate = gptk_find.classify(gptk_find.resolve_user_path(ctx, args.path), ctx.home)
    else:
        candidate = gptk_find.choose(ctx, gptk_find.find_images(ctx.home))
    prepare_root(ctx)
    builds = gptk_verify.load_builds()
    lic = gptk_license.read(ctx.host, ctx.state.root, candidate, gptk_verify.known_licenses(builds))
    scope = list(gptk_license.SCOPE) if lic.known else []
    notes = gptk_license.notes(lic, ctx.state.root)
    for line in [*scope, f"Full text: {redact(lic.text_path, ctx.home)}", *notes]:
        ctx.ui.out(line)
    image = {"path": redact(candidate.path, ctx.home), "kind": candidate.kind, "version": candidate.version}
    return {**lic.as_dict(ctx.home), "image": image, "scope": scope, "notes": notes}


def _show_provisional(ctx: Any, gid: str, games: list[dict[str, Any]]) -> None:
    """DESIGN 6.6: the games ported before this import, each with the one change that moves it."""
    if not games:
        return
    ctx.ui.out(
        f"{len(games)} game(s) ported before GPTK was imported still play on DXVK or vkd3d, and nothing "
        "moves them by itself. Move each one with one recorded, reversible change, then test-launch it:"
    )
    if defaults.parts(defaults.current(ctx.state))[1] is None:
        ctx.ui.out(f"Make a GPTK engine the default first: gameport gptk use {gid}")
    for game in games:
        ctx.ui.out(f"  {game['title']} ({game['id']}): {game['command']}")


def import_(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    prepare_root(ctx)
    with ctx.state.global_lock(ctx.command):
        result = gptk.import_image(ctx, args.path, accept_flag=args.accept_gptk_license, use=not args.no_use)
    for line in result["warnings"]:
        ctx.ui.warn(line)
    _show_provisional(ctx, result["gptk"], result["provisional_games"])
    result["message"] = f"GPTK {result['gptk']} is imported" + (
        f"; engine {result['engine']}." if result["engine"] else "."
    )
    return result


def list_(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    root, default = ctx.state.root, defaults.current(ctx.state)
    all_engines = engine.engine_ids(root)
    rows = []
    for gid in gptk_store.imported_ids(root):
        record = gptk_store.read_import(root, gid) or {}
        mine = [eid for eid in all_engines if layout.split_engine_id(eid)[1] == gid]
        rows.append(
            {
                "id": gid,
                "version": record.get("version"),
                "build_status": record.get("build_status"),
                "source": record.get("source"),
                "imported": record.get("imported"),
                "engines": engine_rows(root, mine, default),
            }
        )
        ctx.ui.out(f"{gid}: {record.get('build_status')} build, imported {record.get('imported')}")
        for item in rows[-1]["engines"]:
            games = ", ".join(item["games"]) or "no games"
            ctx.ui.out(f"  engine {item['id']}: self-test {item['selftest']}, {games}")
    if not rows:
        ctx.ui.out("No GPTK build is imported; games use the +none engine (DXVK and vkd3d).")
    return {"gptk": rows, "default_engine": default, "status": "imported" if rows else "absent"}


def _repair(ctx: Any, gid: str, found: list[checks.Check]) -> list[str]:
    done = []
    top = layout.gptk_dir(ctx.state.root, gid)
    for item in found:
        if item.repair == "clear":
            filetree.clear_quarantine(ctx.host, top)
            done.append("removed quarantine from the verified copies")
        elif item.repair == "read-only":
            ctx.host.chmod_tree_readonly(os.path.join(top, "redist"))
            done.append("made the copy read-only again")
    return done


def _engine_checks(ctx: Any, gid: str, *, repair: bool) -> tuple[list[checks.Check], list[str]]:
    """Every engine built from gid must hold the copy byte for byte with its bridges still links; with repair
    a differing one is assembled again (DESIGN 11.2 gptk-dlopen: a bridge copied instead of linked, rt-21), or
    gets only its notices back, and the bottles holding Apple files from it get the same notices."""
    root, found, done = ctx.state.root, [], []
    lib = layout.gptk_redist_lib(root, gid)
    for eid in [e for e in engine.engine_ids(root) if layout.split_engine_id(e)[1] == gid]:
        problems = engine.overlay_problems(layout.engine_dir(root, eid), lib)
        if problems and repair:
            if engine.only_notices(problems):
                bottles = engine.restore_notices(ctx, eid, lib)
                done.append(f"put Apple's notices back into the engine {eid}")
                if bottles:
                    done.append(f"brought Apple's notices up to date in the bottle {', '.join(bottles)}")
            else:
                engine.assemble(ctx, layout.split_engine_id(eid)[0], gid)
                done.append(f"assembled the engine {eid} again")
            problems = engine.overlay_problems(layout.engine_dir(root, eid), lib)
        name, detail = ENGINE_CHECK + eid, f"the engine {eid} differs from the GPTK copy"
        found.append(
            checks.Check(name, "fail", detail, "COPY_VERIFY_FAILED", problems)
            if problems
            else checks.ok(name, "identical to the GPTK copy")
        )
    return found, done


def _verify_one(ctx: Any, gid: str, repair: bool) -> tuple[list[checks.Check], list[str]]:
    found = gptk_store.check_build(ctx, gid)
    if any(c.status == "fail" for c in found):
        return found, []
    if not repair:
        return found + _engine_checks(ctx, gid, repair=False)[0], []
    with ctx.state.global_lock(ctx.command):
        repaired = _repair(ctx, gid, found)
        found = gptk_store.check_build(ctx, gid) if repaired else found
        engines, rebuilt = _engine_checks(ctx, gid, repair=True)
    return found + engines, repaired + rebuilt


def verify(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    ids = [args.id] if args.id else gptk_store.imported_ids(ctx.state.root)
    if not ids:
        raise gptk_find.no_image()
    results = []
    for gid in ids:
        found, repaired = _verify_one(ctx, gid, args.repair)
        error = checks.first_error(found, f"GPTK {gid}")
        if error is not None:
            if next(c for c in found if c.status == "fail").name.startswith(ENGINE_CHECK):
                error.next_step = {"command": f"gameport gptk verify {gid} --repair"}
            elif error.name in ("COPY_VERIFY_FAILED", "QUARANTINE_BLOCKED", "GPTK_IMAGE_INVALID"):
                error.next_step = {
                    "text": "Import the image again; the damaged copy is replaced.",
                    "command": "gameport gptk import <dmg>",
                }
            raise error
        ctx.ui.out(f"{gid}: ok" + (f" (repaired: {'; '.join(repaired)})" if repaired else ""))
        results.append({"gptk": gid, "checks": [c.as_dict() for c in found], "repaired": repaired})
    return {"gptk": results}


def _require_imported(root: str, gid: str) -> None:
    if gid != NONE and gptk_store.read_import(root, gid) is None:
        raise GameportError(
            "NOT_FOUND", f"the GPTK build {gid} is not imported", next_step={"command": "gameport gptk list"}
        )


def use(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    root = ctx.state.root
    _require_imported(root, args.id)
    gptk_id = None if args.id == NONE else args.id
    with ctx.state.global_lock(ctx.command):
        if args.game:
            runtime_id = layout.split_engine_id(game_engine(root, args.game))[0]
            eid = engine.ensure_engine(ctx, runtime_id, gptk_id)
            result = defaults.switch_game(ctx, args.game, eid)
            result.setdefault("message", f"{args.game} now runs on {eid}.")
            return result
        eid = defaults.target(ctx.state, "gptk", gptk_id)
        engine.ensure_engine(ctx, layout.split_engine_id(eid)[0], gptk_id)
        result = defaults.switch(ctx, "gptk", eid)
    result["message"] = f"New games use {eid}" + ("." if result["changed"] else " (no change).")
    return result


def rollback(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    with ctx.state.global_lock(ctx.command):
        if args.game:
            return defaults.rollback_game(ctx, args.game, "gptk")
        result = defaults.rollback(ctx, "gptk")
    result["message"] = f"New games use {result['default_engine']} again."
    return result


def remove(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """Remove an imported build and its engines; CONFLICT (94) while used, then confirmation (20)."""
    root, gid = ctx.state.root, args.id
    if gid == NONE:
        raise GameportError(
            "USAGE", "none is not an imported GPTK build", next_step={"command": "gameport gptk list"}
        )
    _require_imported(root, gid)
    with ctx.state.global_lock(ctx.command):
        mine = [eid for eid in engine.engine_ids(root) if layout.split_engine_id(eid)[1] == gid]
        busy = engines_in_use(ctx, mine)
        if busy:
            raise GameportError(
                "CONFLICT",
                f"GPTK {gid} is still in use",
                evidence=busy,
                next_step="Switch those games and the default first (gameport gptk use none).",
            )
        question = f"Remove GPTK {gid}" + (f" and its engines {', '.join(mine)}" if mine else "") + "?"
        if not ctx.ui.confirm_word(gid, question, confirmed=args.confirm):
            raise GameportError("NEEDS_CONFIRMATION", f"{gid} was not confirmed; nothing was removed")
        for eid in mine:
            engine.remove_engine(ctx, eid)
        ctx.host.remove(layout.gptk_dir(root, gid))
        ctx.state.manifest().remove_entry(gptk_store.manifest_id(gid))
    return {"removed": [gid, *mine], "message": f"Removed GPTK {gid}. Your image is untouched."}
