"""Files a setting places in a bottle's prefix: MetalFX's nvngx.dll and nvapi64.dll (Apple's Read Me step,
gptk-15), or the DXVK and DXMT DLLs a backend needs (DESIGN.md section 9). The file each one displaces is
moved aside, and both are recorded with sha256 hashes in C:\\gameport\\settings\\<owner>\\, inside the prefix,
so a snapshot of the prefix carries them. Removal puts back exactly what was there, or changes nothing (88).
While any placed file is one of Apple's, the prefix also holds that engine's copy of Apple's notices in
apple-notices/, outside drive_c (gptk-31).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any

from gameport import engine, filetree, gptk_verify, layout
from gameport.errors import GameportError
from gameport.log import redact

MANIFEST = "manifest.json"
ORIGINALS = "originals"
NOTICES = engine.NOTICES
_OWNER = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def store(root: str, bottle_id: str, owner: str = "") -> str:
    if owner and not _OWNER.fullmatch(owner):
        raise ValueError(f"not a placement owner: {owner!r}")
    base = layout.bottle_tool_dir(root, bottle_id, "settings")
    return os.path.join(base, owner) if owner else base


def notices_dir(root: str, bottle_id: str) -> str:
    """prefix/apple-notices/: in the prefix, so a snapshot carries it with the files, and outside drive_c."""
    return os.path.join(layout.bottle_prefix(root, bottle_id), NOTICES)


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _target(root: str, bottle_id: str, rel: str) -> str:
    norm = os.path.normpath(rel)
    if os.path.isabs(norm) or norm == ".." or norm.startswith(".." + os.sep):
        raise ValueError(f"a placed file must stay inside the prefix: {rel!r}")
    return os.path.join(layout.bottle_prefix(root, bottle_id), norm)


def manifest(root: str, bottle_id: str, owner: str) -> dict[str, Any] | None:
    path = os.path.join(store(root, bottle_id, owner), MANIFEST)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"the placement record {owner} is unreadable: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise GameportError("STATE_INVALID", f"the placement record {owner} is damaged")
    return data


def placed(root: str, bottle_id: str) -> dict[str, list[tuple[str, str]]]:
    """What is placed now, per owner: [(source relative to the root, target relative to the prefix)]."""
    base = store(root, bottle_id)
    found: dict[str, list[tuple[str, str]]] = {}
    for owner in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        record = manifest(root, bottle_id, owner) if _OWNER.fullmatch(owner) else None
        if record is not None:
            found[owner] = [(item["source"], item["target"]) for item in record["files"]]
    return found


def _changed(what: str, path: str, home: str | None) -> GameportError:
    return GameportError(
        "FILE_CHANGE_FAILED",
        f"{redact(path, home)} {what}; gameport left it as it is",
        next_step="Restore a snapshot (`gameport game restore <id> <snapshot>`), or delete and port again.",
    )


def place(host: Any, root: str, bottle_id: str, owner: str, specs: list[tuple[str, str]]) -> None:
    """Copy each (engine source, prefix-relative target), moving an existing target into the store first.
    The manifest is written before anything moves, so an interrupted run can be undone the same way."""
    folder = store(root, bottle_id, owner)
    entries, blobs = [], []
    for source, rel in specs:
        target = _target(root, bottle_id, rel)
        with open(source, "rb") as handle:
            data = handle.read()
        original = None
        if os.path.lexists(target):
            if os.path.islink(target) or not os.path.isfile(target):
                raise GameportError("CONFLICT", f"{redact(target, host.home)} is not a regular file")
            original = {"stored": os.path.join(ORIGINALS, os.path.normpath(rel)), "sha256": sha256(target)}
        entries.append({"source": os.path.relpath(source, root), "target": os.path.normpath(rel),
                        "sha256": hashlib.sha256(data).hexdigest(), "original": original})  # fmt: skip
        blobs.append(data)
    host.write_json(os.path.join(folder, MANIFEST), {"owner": owner, "files": entries})
    for entry, data in zip(entries, blobs):
        target = _target(root, bottle_id, entry["target"])
        original = entry["original"]
        if original and os.path.isfile(target) and sha256(target) == original["sha256"]:
            stored = os.path.join(folder, original["stored"])
            host.makedirs(os.path.dirname(stored))
            host.rename(target, stored)
        host.makedirs(os.path.dirname(target))
        host.write_bytes(target, data)


def _digest(path: str) -> str | None:
    if not os.path.lexists(path):
        return None
    return sha256(path) if os.path.isfile(path) and not os.path.islink(path) else ""


def _undo_plan(home: str | None, root: str, bottle_id: str, owner: str, record: dict) -> list[tuple]:
    """(target, remove it?, moved-aside file to put back) per entry; FILE_CHANGE_FAILED before any move."""
    folder = store(root, bottle_id, owner)
    plan = []
    for entry in record["files"]:
        target = _target(root, bottle_id, entry["target"])
        original = entry.get("original")
        stored = os.path.join(folder, original["stored"]) if original else None
        now = _digest(target)
        back = original is not None and now == original["sha256"] and not os.path.lexists(stored)
        if now not in (None, entry["sha256"]) and not back:
            raise _changed("changed after gameport placed it", target, home)
        if stored and os.path.lexists(stored) and _digest(stored) != original["sha256"]:
            raise _changed("no longer matches the file gameport moved aside", stored, home)
        if stored and not os.path.lexists(stored) and not back:
            raise _changed("cannot be put back: the file gameport moved aside is gone", target, home)
        plan.append((target, now == entry["sha256"] and not back, stored if stored and not back else None))
    return plan


def unplace(host: Any, root: str, bottle_id: str, owner: str) -> bool:
    """Remove what owner placed and put the displaced files back, all hashes checked first; False if nothing
    was placed."""
    record = manifest(root, bottle_id, owner)
    if record is None:
        return False
    for target, remove, stored in _undo_plan(host.home, root, bottle_id, owner, record):
        if remove:
            host.remove(target)
        if stored:
            host.rename(stored, target)
    host.remove(store(root, bottle_id, owner))
    return True


def _sync_notices(host: Any, root: str, bottle_id: str, wanted: dict[str, list[tuple[str, str]]]) -> None:
    """The bottle holds the notices of the engine its placed Apple files come from, and none without such."""
    folders = {engine.apple_notices(root, src) for specs in wanted.values() for src, _ in specs}
    source = min((folder for folder in folders if folder), default="")
    want = {
        name: item
        for name, item in (filetree.snapshot(source) if source else {}).items()
        if name in gptk_verify.DOCS and item["type"] == "file"
    }
    target = notices_dir(root, bottle_id)
    if not want:
        host.remove(target)
        return
    if not filetree.differences(want, filetree.snapshot(target)):
        return
    host.remove(target)
    host.makedirs(target)
    for name in sorted(want):
        with open(os.path.join(source, name), "rb") as handle:
            host.write_bytes(os.path.join(target, name), handle.read())


def _placed_now(root: str, bottle_id: str) -> dict[str, list[tuple[str, str]]]:
    """placed() with each source as a path again, in the form sync() and _sync_notices take."""
    return {
        owner: [(os.path.join(root, src), rel) for src, rel in specs]
        for owner, specs in placed(root, bottle_id).items()
    }


def notice_sources(root: str, bottle_id: str) -> set[str]:
    """The apple-notices/ folders of the engines that the Apple files placed in the bottle come from."""
    wanted = _placed_now(root, bottle_id)
    found = {engine.apple_notices(root, src) for specs in wanted.values() for src, _ in specs}
    return {folder for folder in found if folder}


def sync_notices(host: Any, root: str, bottle_id: str) -> None:
    """Bring prefix/apple-notices/ up to date with what is placed now, for an engine whose notices were put
    back after the files were placed. The caller holds the bottle's lock."""
    _sync_notices(host, root, bottle_id, _placed_now(root, bottle_id))


def sync(host: Any, root: str, bottle_id: str, wanted: dict[str, list[tuple[str, str]]]) -> dict[str, list]:
    """Make the placed files match `wanted` ({owner: [(source path, prefix-relative target)]}), and Apple's
    notices with them."""
    have = placed(root, bottle_id)
    want = {owner: [(os.path.relpath(src, root), os.path.normpath(rel)) for src, rel in specs]
            for owner, specs in wanted.items()}  # fmt: skip
    claimed: dict[str, str] = {}
    for owner, specs in want.items():
        for _, rel in specs:
            if claimed.setdefault(rel, owner) != owner:
                raise GameportError("CONFLICT", f"{owner} and {claimed[rel]} both want to place {rel}")
    removed = [owner for owner in sorted(have) if have[owner] != want.get(owner)]
    for owner in removed:
        unplace(host, root, bottle_id, owner)
    added = [owner for owner in sorted(want) if have.get(owner) != want[owner]]
    for owner in added:
        place(host, root, bottle_id, owner, wanted[owner])
    _sync_notices(host, root, bottle_id, wanted)
    return {"placed": added, "removed": removed}
