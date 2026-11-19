"""APFS snapshots of a bottle's prefix (DESIGN.md section 7.1): `cp -c -R` clones in snapshots/<UTC>-<reason>/
with a <name>.json beside each one that records the bottle's engine and settings at that moment. The newest 3
are kept, besides every pre-undo and pre-restore snapshot: each holds the prefix an undo or a restore
replaced, saved games included, and is never pruned. Callers hold the bottle's lock and have checked that its
wineserver is down."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from gameport import layout
from gameport.errors import GameportError
from gameport.log import utc_iso, utc_stamp

KEEP = 3
SIDECAR = ".json"
RECORD_KEYS = ("engine", "sync", "settings", "exe", "arch", "auto_backend", "in_place")
_REASON = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_NAME = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[a-z0-9][a-z0-9-]*$")
_NEVER_PRUNED = re.compile(r"^[0-9]{8}T[0-9]{6}Z-pre-(?:undo|restore)(?:-[0-9]+)?$")


def folder(root: str, bottle_id: str, name: str = "") -> str:
    base = layout.bottle_snapshots(root, bottle_id)
    return os.path.join(base, name) if name else base


def names(root: str, bottle_id: str) -> list[str]:
    """Snapshot names, oldest first (the UTC stamp sorts)."""
    base = folder(root, bottle_id)
    entries = os.listdir(base) if os.path.isdir(base) else []
    found = [n for n in entries if _NAME.fullmatch(n) and os.path.isdir(os.path.join(base, n))]
    return sorted(found)


def new_name(root: str, bottle_id: str, reason: str) -> str:
    if not _REASON.fullmatch(reason):
        raise ValueError(f"a snapshot reason is lower-case words joined by '-': {reason!r}")
    stem = f"{utc_stamp()}-{reason}"
    name, number = stem, 1
    while os.path.lexists(folder(root, bottle_id, name)):
        number += 1
        name = f"{stem}-{number}"
    return name


def sidecar(root: str, bottle_id: str, name: str) -> dict[str, Any] | None:
    try:
        with open(folder(root, bottle_id, name) + SIDECAR, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _copy_error(result: Any, what: str) -> GameportError:
    if "No space left" in result.stderr:
        return GameportError("DISK_SPACE", f"the disk filled up while {what}", evidence=result.evidence())
    return GameportError("FILE_CHANGE_FAILED", f"the copy failed while {what}", evidence=result.evidence())


def _write_sidecar(state: Any, bottle_id: str, name: str, record: dict[str, Any], reason: str) -> None:
    data = {"name": name, "reason": reason, "at": utc_iso(), **{key: record.get(key) for key in RECORD_KEYS}}
    state.host.write_json(folder(state.root, bottle_id, name) + SIDECAR, data)


def create(
    state: Any, bottle_id: str, reason: str, record: dict[str, Any], *, protect: tuple[str, ...] = ()
) -> str:
    """Clone prefix/ into a new snapshot, then prune to the newest KEEP (plus `protect` and this one, see
    prune)."""
    prefix = layout.bottle_prefix(state.root, bottle_id)
    if not os.path.isdir(prefix) and not state.host.dry_run:
        raise GameportError("NOT_FOUND", f"the bottle {bottle_id} has no prefix to snapshot")
    name = new_name(state.root, bottle_id, reason)
    target = folder(state.root, bottle_id, name)
    result = state.host.copy_tree_clone(prefix, target)
    if not result.ok:
        state.host.remove(target)
        raise _copy_error(result, f"taking the snapshot {name}")
    _write_sidecar(state, bottle_id, name, record, reason)
    prune(state, bottle_id, protect=(*protect, name))
    return name


def prune(state: Any, bottle_id: str, *, keep: int = KEEP, protect: tuple[str, ...] = ()) -> list[str]:
    """Remove all but the newest `keep` snapshots and `protect`; pre-undo and pre-restore ones are not counted
    and never removed."""
    existing = [name for name in names(state.root, bottle_id) if not _NEVER_PRUNED.fullmatch(name)]
    newest = set(existing[-keep:]) | set(protect)
    removed = [name for name in existing if name not in newest]
    for name in removed:
        state.host.remove(folder(state.root, bottle_id, name))
        state.host.remove(folder(state.root, bottle_id, name) + SIDECAR)
    return removed


def restore(state: Any, bottle_id: str, name: str, record: dict[str, Any], *, keep_current_as: str) -> dict:
    """Make prefix/ the snapshot `name` again. The current prefix is first renamed (same volume, no copy) into
    the snapshot `keep_current_as`, so nothing is lost; it comes back if the copy fails. Returns name's
    sidecar, read first: the pruning afterwards may remove `name` itself."""
    source = folder(state.root, bottle_id, name)
    if not _NAME.fullmatch(name) or not os.path.isdir(source):
        raise GameportError(
            "NOT_FOUND",
            f"the bottle {bottle_id} has no snapshot {name}",
            choices=names(state.root, bottle_id),
            next_step={"command": f"gameport game history {bottle_id}"},
        )
    side = sidecar(state.root, bottle_id, name) or {}
    prefix = layout.bottle_prefix(state.root, bottle_id)
    kept = folder(state.root, bottle_id, keep_current_as)
    if os.path.lexists(prefix):
        state.host.rename(prefix, kept)
        _write_sidecar(state, bottle_id, keep_current_as, record, keep_current_as.split("-", 1)[1])
    result = state.host.copy_tree_clone(source, prefix)
    if not result.ok:
        state.host.remove(prefix)
        if os.path.lexists(kept):
            state.host.rename(kept, prefix)
            state.host.remove(kept + SIDECAR)
        raise _copy_error(result, f"restoring the snapshot {name}")
    prune(state, bottle_id, protect=(keep_current_as,))
    return side
