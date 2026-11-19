"""Imported GPTK builds in gptk/<gptk-id>/: their import.json records and their checks (DESIGN 4.2, 5.6)."""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import checks, filetree, gptk_license, gptk_verify, layout
from gameport.checks import Check
from gameport.errors import GameportError


def manifest_id(gid: str) -> str:
    return f"gptk:{gid}"


def read_import(root: str, gid: str) -> dict[str, Any] | None:
    path = layout.gptk_import_json(root, gid)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"import.json of GPTK {gid} is unreadable: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise GameportError("STATE_INVALID", f"import.json of GPTK {gid} is damaged")
    return data


def imported_ids(root: str) -> list[str]:
    folder = layout.gptk_root(root)
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if os.path.isfile(layout.gptk_import_json(root, n)))


def intact(root: str, gid: str, expected: filetree.Tree | None = None) -> bool:
    """Imported, and the copy on disk equals its record (and expected) exactly: sha256s and link targets."""
    try:
        record = read_import(root, gid)
    except GameportError:
        return False
    if record is None:
        return False
    actual = filetree.snapshot(layout.gptk_redist_lib(root, gid))
    want = record["files"] if expected is None else expected
    return not filetree.differences(want, actual) and not filetree.differences(record["files"], actual)


def d3dm_names(root: str, gid: str) -> list[str]:
    """The D3DM_* names recorded at import: settings offer only these (DESIGN 6.3, R-GAME-05)."""
    record = read_import(root, gid) or {}
    names = record.get("d3dm_names", [])
    return [str(name) for name in names] if isinstance(names, list) else []


def check_build(ctx: Any, gid: str) -> list[Check]:
    """`gptk verify` and doctor's gptk.<id>: the files against import.json, the layout and bridges, Apple's
    signatures in place, the known build, the licence acceptance on record, and read-only."""
    root, host = ctx.state.root, ctx.host
    record = read_import(root, gid)
    if record is None:
        return [Check("present", "fail", f"the GPTK build {gid} is not imported", "NOT_FOUND")]
    lib = layout.gptk_redist_lib(root, gid)
    found = [checks.ok("present", f"imported {record.get('imported', '')}".strip())]
    recorded = {f"redist/lib/{rel}": item for rel, item in record["files"].items()}
    found += checks.integrity(
        host,
        layout.gptk_dir(root, gid),
        recorded,
        deep=True,
        exclude=lambda rel: not rel.startswith("redist/lib/"),
    )
    if any(c.status == "fail" for c in found):
        return found
    for name, func in (
        ("layout", lambda: gptk_verify.check_layout(lib)),
        ("signatures", lambda: gptk_verify.check_signatures(host, lib)),
    ):
        try:
            func()
        except GameportError as err:
            return [*found, Check(name, "fail", err.message, err.name, err.evidence)]
        found.append(checks.ok(name, "Apple's files verify"))
    known = record.get("build_status") == "known"
    found.append(
        checks.ok("build", "a recorded Apple build")
        if known
        else Check("build", "warn", "not a build gameport has on record (PE hashes unrecognised)")
    )
    accepted = {item.get("license_sha256") for item in gptk_license.acceptances(root)}
    on_record = record.get("license", {}).get("license_sha256") in accepted
    found.append(
        checks.ok("licence", "acceptance on record")
        if on_record
        else Check("licence", "warn", "no licence acceptance is on record for this copy")
    )
    writable = checks.writable_entries(layout.gptk_dir(root, gid), ("redist",))
    found.append(
        Check(
            "read-only",
            "warn",
            f"{len(writable)} entries are writable",
            evidence=writable[:10],
            repair="read-only",
        )
        if writable
        else checks.ok("read-only", "read-only")
    )
    return found
