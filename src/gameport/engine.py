"""Engines: a runtime with Apple's redist/lib laid over an APFS clone of it, unmodified (DESIGN 6.4, D8).

`<runtime>+<gptk-id>` is assembled in <root>/tmp staging the way spike B did (spike-105 to spike-108):
clone the runtime with `cp -c -R`, `ditto` the imported redist/lib over wine/lib, add the MetalFX names from
Apple's Read Me (nvngx.dll a byte-identical copy of nvngx-on-metalfx.dll, nvngx.so a symlink to
libd3dshared; gptk-15), copy Apple's three notices into apple-notices/ beside it (gptk-31), check, make it
read-only and rename it into engines/. `<runtime>+none` is a link to the runtime itself.
Each engine's engine.json records its self-test: "unproven" until a self-test passes (mark_selftest).
"""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import checks, download, filetree, gptk_verify, layout, runtime_gates
from gameport import state as state_mod
from gameport.checks import Check
from gameport.errors import GameportError
from gameport.log import utc_iso

ENGINE_SCHEMA = 1
CHMOD = "/bin/chmod"
DITTO = "/usr/bin/ditto"
LIB = "wine/lib"
METALFX_SOURCE = "wine/x86_64-windows/nvngx-on-metalfx.dll"
METALFX_DLL = "wine/x86_64-windows/nvngx.dll"
METALFX_SO = "wine/x86_64-unix/nvngx.so"
NOTICES = "apple-notices"
PASS, UNPROVEN = "pass", "unproven"


def manifest_id(eid: str) -> str:
    return f"engine:{eid}"


def staging_dir(root: str, eid: str) -> str:
    return os.path.join(layout.tmp_dir(root), f"engine-{eid}")


def read_engine(root: str, eid: str) -> dict[str, Any] | None:
    path = layout.engine_json(root, eid)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"engine.json of {eid} is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise GameportError("STATE_INVALID", f"engine.json of {eid} is damaged")
    return data


def _new_record(eid: str, runtime_id: str, gptk_id: str | None, **extra: Any) -> dict[str, Any]:
    return {
        "schema": ENGINE_SCHEMA,
        "id": eid,
        "runtime": runtime_id,
        "gptk": gptk_id,
        "created": utc_iso(),
        "selftest": {"status": UNPROVEN, "last": None},
        **extra,
    }


def engine_ids(root: str) -> list[str]:
    folder = layout.engines_dir(root)
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if "+" in name and not name.startswith("."))


def runtime_installed(root: str, runtime_id: str) -> bool:
    return os.path.isfile(layout.runtime_files_json(root, runtime_id))


def none_engine_ok(root: str, runtime_id: str) -> bool:
    eid = layout.engine_id(runtime_id, None)
    link = layout.engine_dir(root, eid)
    target = os.path.join("..", "runtimes", runtime_id)
    linked = os.path.islink(link) and os.readlink(link) == target
    return linked and runtime_installed(root, runtime_id) and os.path.isfile(layout.engine_json(root, eid))


def _record_manifest(ctx: Any, eid: str, kind: str, status: str) -> None:
    ctx.state.manifest().add_entry(
        {
            "id": manifest_id(eid),
            "kind": kind,
            "owned": True,
            "path": layout.engine_dir(ctx.state.root, eid),
            "selftest": status,
        }
    )


def ensure_none(ctx: Any, runtime_id: str) -> str:
    """engines/<runtime>+none -> ../runtimes/<runtime>, with its engine.json kept in the runtime folder."""
    root, host = ctx.state.root, ctx.host
    eid = layout.engine_id(runtime_id, None)
    if not runtime_installed(root, runtime_id):
        raise GameportError(
            "NOT_FOUND",
            f"the runtime {runtime_id} is not installed",
            next_step={"command": f"gameport runtime install {runtime_id}"},
        )
    link = layout.engine_dir(root, eid)
    host.makedirs(layout.engines_dir(root))
    host.symlink(os.path.join("..", "runtimes", runtime_id), link, replace=os.path.islink(link))
    record = read_engine(root, eid) if not host.dry_run else None
    if record is None:
        record = _new_record(eid, runtime_id, None)
        host.write_json(layout.engine_json(root, eid), record)
    _record_manifest(ctx, eid, "link", record["selftest"]["status"])
    return eid


def _gptk_lib(root: str, gptk_id: str) -> str:
    lib = layout.gptk_redist_lib(root, gptk_id)
    if not os.path.isfile(layout.gptk_import_json(root, gptk_id)) or not os.path.isdir(lib):
        raise GameportError(
            "NOT_FOUND",
            f"the GPTK build {gptk_id} is not imported",
            next_step={"command": "gameport gptk import <dmg>"},
        )
    return lib


def _space_needed(ctx: Any, runtime_id: str, overlay: filetree.Tree) -> int:
    """The overlay, plus the whole runtime unless the root is on APFS, where `cp -c` clones (rel-09)."""
    needed = filetree.total_bytes(overlay)
    try:
        filesystem = state_mod.probe_volume(ctx.host, ctx.state.root)["filesystem"]
    except GameportError:
        filesystem = ""
    if filesystem != "apfs":
        needed += sum(int(r.get("size", 0)) for r in _runtime_files(ctx.state.root, runtime_id).values())
    return needed


def _runtime_files(root: str, runtime_id: str) -> filetree.Tree:
    with open(layout.runtime_files_json(root, runtime_id), encoding="utf-8") as handle:
        return json.load(handle).get("files", {})


def _run(ctx: Any, argv: list[str], stage: str, what: str) -> None:
    result = ctx.host.run(argv, ctx.host.system_env(), writes=[stage])
    if not result.ok:
        if download.is_no_space(result.stderr):
            raise download.disk_full(ctx.host, layout.tmp_dir(ctx.state.root), what, result.evidence())
        tool = os.path.basename(argv[0])
        raise GameportError("INTERNAL", f"{tool} failed while {what}", evidence=result.evidence())


def _gptk_docs(lib: str) -> str:
    """gptk/<id>/docs/ beside the imported gptk/<id>/redist/lib."""
    return os.path.join(os.path.dirname(os.path.dirname(lib)), "docs")


def _notices_tree(folder: str, names: tuple[str, ...] | None = None) -> filetree.Tree:
    tree = filetree.snapshot(folder)
    return {f"{NOTICES}/{rel}": item for rel, item in tree.items() if names is None or rel in names}


def overlay_problems(engine_root: str, lib: str) -> list[str]:
    """Everything that differs from Apple's copy: overlay bytes and links, the MetalFX names, the bridges,
    and Apple's notices, which must equal the copy's own."""
    gptk_tree = filetree.snapshot(lib)
    engine_lib = os.path.join(engine_root, LIB)
    actual = {rel: filetree.entry(os.path.join(engine_lib, rel)) for rel in gptk_tree}
    present = {rel: item for rel, item in actual.items() if item is not None}
    problems = filetree.differences(gptk_tree, present, extra=False)
    dll = filetree.entry(os.path.join(engine_lib, METALFX_DLL))
    if dll is None or dll.get("sha256") != gptk_tree.get(METALFX_SOURCE, {}).get("sha256"):
        problems.append(f"{METALFX_DLL} is not a byte-identical copy of {METALFX_SOURCE}")
    notices = filetree.differences(
        _notices_tree(_gptk_docs(lib), gptk_verify.DOCS), _notices_tree(os.path.join(engine_root, NOTICES))
    )
    return problems + gptk_verify.check_bridges(engine_lib, extra=("nvngx",)) + notices


def apple_notices(root: str, path: str) -> str | None:
    """The apple-notices/ folder of the GPTK engine that holds path as one of Apple's files (redist/lib's
    layout or a MetalFX name), or None for any other file."""
    rel = os.path.relpath(os.path.abspath(path), layout.engines_dir(root)).replace(os.sep, "/")
    eid, _, inner = rel.partition("/")
    member = inner[len(LIB) + 1 :] if inner.startswith(LIB + "/") else ""
    if eid in ("", ".", "..") or not member:
        return None
    try:
        gptk_id = layout.split_engine_id(eid)[1]
    except ValueError:
        return None
    if gptk_id is None or not (gptk_verify.in_layout(member) or member in (METALFX_DLL, METALFX_SO)):
        return None
    return os.path.join(layout.engine_dir(root, eid), NOTICES)


def _clone(ctx: Any, runtime_id: str, stage: str) -> None:
    """`cp -c -R` of each runtime part (an APFS clone, else a full copy), then make the clone writable."""
    host, tmp = ctx.host, layout.tmp_dir(ctx.state.root)
    host.makedirs(stage)
    for part in layout.RUNTIME_PARTS:
        source = os.path.join(layout.runtime_dir(ctx.state.root, runtime_id), part)
        result = host.copy_tree_clone(source, os.path.join(stage, part))
        if not result.ok:
            if download.is_no_space(result.stderr):
                raise download.disk_full(host, tmp, f"cloning {runtime_id}", result.evidence())
            raise GameportError("INTERNAL", f"cp could not clone {runtime_id}", evidence=result.evidence())
    _run(ctx, [CHMOD, "-R", "u+w", stage], stage, "making the clone writable")


def _overlay(ctx: Any, lib: str, stage: str, gptk_id: str) -> None:
    """Apple's redist/lib over wine/lib with ditto, then the Read Me's MetalFX names (gptk-15)."""
    engine_lib = os.path.join(stage, LIB)
    _run(ctx, [DITTO, lib + "/", engine_lib + "/"], stage, f"laying {gptk_id} over the clone")
    source, target = os.path.join(engine_lib, METALFX_SOURCE), os.path.join(engine_lib, METALFX_DLL)
    _run(ctx, [DITTO, source, target], stage, "copying nvngx-on-metalfx.dll to nvngx.dll")
    ctx.host.remove(os.path.join(engine_lib, METALFX_SO))
    ctx.host.symlink(gptk_verify.BRIDGE_TARGET, os.path.join(engine_lib, METALFX_SO))


def _add_notices(ctx: Any, lib: str, stage: str) -> None:
    """Apple's notices travel with every copy of its files (gptk-31): the copy's own, into apple-notices/."""
    docs, notices = _gptk_docs(lib), ctx.host.makedirs(os.path.join(stage, NOTICES))
    for name in gptk_verify.DOCS:
        source = os.path.join(docs, name)
        if os.path.isfile(source) and not os.path.islink(source):
            with open(source, "rb") as handle:
                ctx.host.write_bytes(os.path.join(notices, name), handle.read())


def only_notices(problems: list[str]) -> bool:
    """The engine's files match Apple's copy and only apple-notices/ is missing or differs."""
    return bool(problems) and all(f"{NOTICES}/" in problem for problem in problems)


def sync_bottle_notices(ctx: Any, eid: str) -> list[str]:
    """Bring Apple's notices in each bottle on eid that holds Apple files placed from it up to date with the
    engine's apple-notices/ (placements' own sync), each under its bottle's lock. A busy bottle is skipped
    with a warning; its next recorded change brings them. Returns the bottles brought up to date."""
    from gameport import bottle, placements  # both build on this module

    root, done = ctx.state.root, []
    folder = os.path.join(layout.engine_dir(root, eid), NOTICES)
    for bottle_id in engine_users(root).get(eid, []):
        if not state_mod.valid_id(bottle_id) or folder not in placements.notice_sources(root, bottle_id):
            continue
        try:
            with bottle.locked(ctx.state, bottle_id, command="engine notices"):
                placements.sync_notices(ctx.host, root, bottle_id)
        except GameportError as err:
            if err.name not in ("LOCKED", "BOTTLE_BUSY"):
                raise
            ctx.ui.warn(
                f"the bottle {bottle_id} is in use, so Apple's notices in it were not brought up to date "
                f"with the engine {eid}; its next change brings them, or run this again once it is free"
            )
            continue
        done.append(bottle_id)
    return done


def restore_notices(ctx: Any, eid: str, lib: str) -> list[str]:
    """Put Apple's notices back beside an engine's files (an engine assembled before they travelled with it,
    or a notice changed since), then into the bottles that hold Apple files from it (sync_bottle_notices,
    whose list it returns). Only apple-notices/ is rewritten, so the engine and its self-test stay."""
    top = layout.engine_dir(ctx.state.root, eid)
    folder = os.path.join(top, NOTICES)
    if os.path.lexists(folder):
        ctx.host.chmod_tree_user_writable(folder)
        ctx.host.remove(folder)
    _add_notices(ctx, lib, top)
    ctx.host.chmod_tree_readonly(folder)
    return sync_bottle_notices(ctx, eid)


def _check_assembled(ctx: Any, stage: str, lib: str, eid: str) -> None:
    problems = overlay_problems(stage, lib)
    problems += [f"{g.name}: {g.detail}" for g in runtime_gates.export_gates(ctx.host, stage) if not g.ok]
    if problems:
        message = f"the engine {eid} does not match Apple's files"
        raise GameportError("COPY_VERIFY_FAILED", message, evidence=problems)
    gptk_verify.check_signatures(ctx.host, os.path.join(stage, LIB))


def assemble(ctx: Any, runtime_id: str, gptk_id: str) -> str:
    """Build engines/<runtime>+<gptk-id>; a valid engine is kept as it is. Every failure removes staging."""
    root, host = ctx.state.root, ctx.host
    eid = layout.engine_id(runtime_id, gptk_id)
    if not runtime_installed(root, runtime_id):
        raise GameportError(
            "NOT_FOUND",
            f"the runtime {runtime_id} is not installed",
            next_step={"command": f"gameport runtime install {runtime_id}"},
        )
    lib = _gptk_lib(root, gptk_id)
    final = layout.engine_dir(root, eid)
    if read_engine(root, eid) is not None:
        problems = overlay_problems(final, lib)
        if not problems:
            return eid
        if only_notices(problems) and not host.dry_run:
            restore_notices(ctx, eid, lib)
            return eid
    stage = staging_dir(root, eid)
    host.remove(stage)
    if host.dry_run:
        return eid
    try:
        tmp = host.makedirs(layout.tmp_dir(root))
        needed = _space_needed(ctx, runtime_id, filetree.snapshot(lib))
        download.require_space(host, tmp, needed, f"assembling {eid}")
        _clone(ctx, runtime_id, stage)
        _overlay(ctx, lib, stage, gptk_id)
        _add_notices(ctx, lib, stage)
        _check_assembled(ctx, stage, lib, eid)
        overlay = {"from": os.path.relpath(lib, root), "metalfx": {"dll": METALFX_DLL, "so": METALFX_SO}}
        host.write_json(
            os.path.join(stage, "engine.json"), _new_record(eid, runtime_id, gptk_id, overlay=overlay)
        )
        for part in (*layout.RUNTIME_PARTS, NOTICES):
            host.chmod_tree_readonly(os.path.join(stage, part))
        filetree.publish(host, stage, final)
    except BaseException:
        host.remove(stage)
        raise
    _record_manifest(ctx, eid, "dir", UNPROVEN)
    sync_bottle_notices(ctx, eid)
    return eid


def ensure_engine(ctx: Any, runtime_id: str, gptk_id: str | None) -> str:
    return ensure_none(ctx, runtime_id) if gptk_id is None else assemble(ctx, runtime_id, gptk_id)


def mark_selftest(state: Any, eid: str, result: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    """Record a self-test: "pass" makes the engine verified; "fail" keeps (or puts) it at "unproven"."""
    if result not in ("pass", "fail"):
        raise ValueError("result must be pass or fail")
    record = read_engine(state.root, eid)
    if record is None:
        raise GameportError("NOT_FOUND", f"there is no engine {eid}")
    record["selftest"] = {
        "status": PASS if result == "pass" else UNPROVEN,
        "last": {"result": result, "at": utc_iso(), "details": details or {}},
    }
    state.host.write_json(layout.engine_json(state.root, eid), record)
    entry = state.manifest().find(manifest_id(eid))
    if entry is not None:
        state.manifest().add_entry({**entry, "selftest": record["selftest"]["status"]})
    return record


def selftest_status(root: str, eid: str) -> str | None:
    record = read_engine(root, eid)
    return None if record is None else str(record.get("selftest", {}).get("status", UNPROVEN))


def engine_users(root: str) -> dict[str, list[str]]:
    """Which bottles pin which engine: bottles/<id>/bottle.json's "engine" (written by the bottle module)."""
    users: dict[str, list[str]] = {}
    folder = layout.bottles_dir(root)
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            with open(layout.bottle_json(root, name), encoding="utf-8") as handle:
                pinned = json.load(handle).get("engine")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(pinned, str):
            users.setdefault(pinned, []).append(name)
    return users


def check_engine(ctx: Any, eid: str) -> list[Check]:
    """doctor's engine.<id>: present, overlay identical to the GPTK copy, gates, signatures, self-test."""
    root, host = ctx.state.root, ctx.host
    runtime_id, gptk_id = layout.split_engine_id(eid)
    record = read_engine(root, eid)
    if record is None:
        return [Check("present", "fail", f"engine {eid} is missing", "NOT_FOUND")]
    found = [checks.ok("present", f"engine {eid}")]
    top = layout.engine_dir(root, eid)
    if gptk_id is not None:
        problems = overlay_problems(top, _gptk_lib(root, gptk_id))
        found.append(
            Check("overlay", "fail", "the overlay differs from the GPTK copy", "COPY_VERIFY_FAILED", problems)
            if problems
            else checks.ok("overlay", "identical to the imported GPTK files")
        )
    failed = [g for g in runtime_gates.export_gates(host, top) if not g.ok]
    found.append(
        Check("gates", "fail", ", ".join(g.detail for g in failed), "RUNTIME_INCOMPATIBLE")
        if failed
        else checks.ok("gates", "runtime exports present")
    )
    if gptk_id is not None:
        try:
            gptk_verify.check_signatures(host, os.path.join(top, LIB))
            found.append(checks.ok("signatures", "Apple's signatures verify in place"))
        except GameportError as err:
            found.append(Check("signatures", "fail", err.message, err.name, err.evidence))
    status = record.get("selftest", {}).get("status", UNPROVEN)
    found.append(
        checks.ok("selftest", "passed")
        if status == PASS
        else Check("selftest", "warn", "no self-test has passed yet", repair="selftest")
    )
    return found


def remove_engine(ctx: Any, eid: str) -> bool:
    removed = ctx.host.remove(layout.engine_dir(ctx.state.root, eid))
    ctx.state.manifest().remove_entry(manifest_id(eid))
    return removed
