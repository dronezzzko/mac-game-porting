"""Copy mode and in-place mode (DESIGN 7.4). A copy is `cp -c -R` (an APFS clone on the root's volume, else
a real copy, rel-09) into prefix/drive_c/Games/<Folder>.partial, checked by file count and bytes
(SOURCE_CHANGED, 36), with --verify-copy by sha256 on both sides (COPY_VERIFY_FAILED, 89) and by the bottle's
isolation check (WINE_FAILED, 80), made writable for the user (cp keeps a read-only source's modes, and games
write next to their program), then renamed into place and recorded as done. A full disk part-way is
DISK_SPACE (44); a failed copy or check removes the partial copy. In place, dosdevices/g: points at the
source. Nothing here writes to the source: it is only read."""

from __future__ import annotations

import errno
import os
from typing import Any

from gameport import bottle, download, filetree, layout, port_plan, port_state
from gameport.errors import GameportError
from gameport.log import redact

PARTIAL = ".partial"
NO_PERMISSION = os.strerror(errno.EPERM)
ACCESS_DENIED = os.strerror(errno.EACCES)


def destination(root: str, record: dict[str, Any]) -> str:
    return os.path.join(layout.bottle_drive_c(root, record["bottle"]), *record["folder"].split("/"))


def copied(state: Any, record: dict[str, Any]) -> bool:
    done = (record.get("copy") or {}).get("done")
    return bool(done) and os.path.isdir(destination(state.root, record))


def discard_partial(ctx: Any, record: dict[str, Any]) -> None:
    ctx.host.remove(destination(ctx.state.root, record) + PARTIAL)


def copy_error(ctx: Any, result: Any, folder: str, what: str) -> GameportError:
    """What a failed cp means: a full disk (44), a macOS privacy denial (16), no permission (32), else 89."""
    evidence = result.evidence()
    if download.is_no_space(result.stderr):
        return download.disk_full(ctx.host, folder, what, evidence)
    if NO_PERMISSION in result.stderr:
        return GameportError(
            "NEEDS_FILES_ACCESS",
            f"macOS did not allow reading the game's files while {what}",
            evidence=evidence,
        )
    if ACCESS_DENIED in result.stderr:
        return GameportError(
            "PATH_NO_PERMISSION", f"a file could not be read while {what}", evidence=evidence
        )
    return GameportError(
        "COPY_VERIFY_FAILED",
        f"the copy failed while {what}; the partial copy was removed",
        evidence=evidence,
        next_step="Rerun the port; it starts the copy again.",
    )


def _changed(source: dict[str, int], copy: dict[str, int], home: str, folder: str) -> GameportError:
    return GameportError(
        "SOURCE_CHANGED",
        "the game folder changed while it was being copied; the partial copy was removed",
        evidence=[
            f"{redact(folder, home)}: {source['files']} files, {source['bytes']} bytes before the copy",
            f"the copy: {copy['files']} files, {copy['bytes']} bytes",
        ],
    )


def copy_game(ctx: Any, record: dict[str, Any]) -> dict[str, Any]:
    """Clone the source into Games/<Folder>.partial, check it, and rename it into place."""
    state, host = ctx.state, ctx.host
    source = record["source"]["folder"]
    final = destination(state.root, record)
    partial = final + PARTIAL
    with bottle.locked(state, record["bottle"], command="port copy"):
        tree, outside = port_plan.source_tree(ctx, source, allow_foreign=bool(record.get("allow_foreign")))
        want = port_plan.counts(tree, outside)
        host.remove(partial)
        host.remove(final)
        result = host.copy_tree_clone(source, partial)
        if not result.ok:
            host.remove(partial)
            raise copy_error(ctx, result, os.path.dirname(final), "copying the game into its bottle")
        left_out = [line.split(" -> ", 1)[0] for line in outside]
        for rel in left_out:
            host.remove(os.path.join(partial, *rel.split("/")))
        got = port_plan.counts(filetree.snapshot(partial, hashes=False))
        if got != want:
            host.remove(partial)
            raise _changed(want, got, state.home, source)
        if record.get("verify_copy"):
            _verify(ctx, source, partial, set(left_out))
        _require_isolated(ctx, record, partial)
        host.chmod_tree_user_writable(partial)
        host.rename(partial, final)
        record["copy"] = {
            **want,
            "verified": bool(record.get("verify_copy")),
            "left_out": left_out,
            "done": True,
        }
        port_state.save(state, record)
    return record["copy"]


def _require_isolated(ctx: Any, record: dict[str, Any], partial: str) -> None:
    """The bottle, the partial copy included, passes the isolation check (WINE_FAILED, 80) before the copy
    is renamed into place and recorded as done; otherwise the partial copy is removed, so a rerun copies
    again."""
    try:
        bottle.check_isolation(ctx.state, bottle.load(ctx.state, record["bottle"]))
    except GameportError:
        ctx.host.remove(partial)
        raise


def _verify(ctx: Any, source: str, partial: str, left_out: set[str]) -> None:
    """--verify-copy: every file's sha256 on both sides (COPY_VERIFY_FAILED, 89, on any difference)."""
    expected = filetree.snapshot(source, hashes=True, exclude=lambda rel: rel in left_out)
    actual = filetree.snapshot(partial, hashes=True)
    diffs = filetree.differences(expected, actual)
    if diffs:
        ctx.host.remove(partial)
        raise GameportError(
            "COPY_VERIFY_FAILED",
            f"the copy differs from the game folder in {len(diffs)} place(s); the partial copy was removed",
            evidence=diffs[:10],
            next_step="Rerun the port; it copies the game again.",
        )


def linked(state: Any, record: dict[str, Any]) -> bool:
    """In place: the bottle records the source as its g: drive and the link points there."""
    current = bottle.try_load(state, record["bottle"])
    target = os.path.realpath(record["source"]["folder"])
    in_place = (current or {}).get("in_place") or {}
    link = os.path.join(layout.bottle_dosdevices(state.root, record["bottle"]), bottle.IN_PLACE_DRIVE)
    return in_place.get("target") == target and os.path.islink(link) and os.path.realpath(link) == target


def link_in_place(ctx: Any, record: dict[str, Any]) -> None:
    port_plan.source_tree(ctx, record["source"]["folder"], allow_foreign=bool(record.get("allow_foreign")))
    bottle.link_in_place(ctx, record["bottle"], record["source"]["folder"])
