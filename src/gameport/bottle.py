"""Bottles (DESIGN.md sections 7.1 and 7.2): one isolated Wine prefix per game under <root>/bottles/<id>/,
made the way run iso1 measured it (spike-152 to spike-160): bottle.json, per-bottle locks, creation with
resume, the isolation invariant, the in-place g: drive and deletion that never follows links. Running programs
and the wineserver probe are in winerun.py."""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterator
from typing import Any

from gameport import __version__, layout, registry, wineenv, winerun
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.state import valid_id
from gameport.steps import Step

SCHEMA = "gameport.bottle/1"
CREATING, READY, DIRTY = "creating", "ready", "dirty"
STATES = (CREATING, READY, DIRTY)
KINDS = ("game", "selftest", "store")
ARCHES = ("x86_64", "i386")
SYNC_MODES = ("none", "msync")
WINEBOOT_TIMEOUT = 300.0
MENU_BUILDER = "winemenubuilder.exe"
MENU_BUILDER_OFF = "winemenubuilder.exe="
DLL_OVERRIDES_KEY = "HKCU\\Software\\Wine\\DllOverrides"
IN_PLACE_DRIVE = "g:"
_held: dict[str, list[Any]] = {}


def bottle_for_game(state: Any, game_id: str) -> str:
    """The bottle of a game: games/<id>/local.json "bottle", else a bottle with the game's own id."""
    if not valid_id(game_id):
        raise GameportError("USAGE", f"{game_id!r} is not a valid game id")
    try:
        with open(layout.game_local(state.root, game_id), encoding="utf-8") as handle:
            local = json.load(handle)
    except FileNotFoundError:
        local = {}
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"local.json of {game_id} is unreadable: {exc}") from exc
    bottle_id = local.get("bottle") if isinstance(local, dict) else None
    if isinstance(bottle_id, str) and valid_id(bottle_id):
        return bottle_id
    if os.path.isfile(layout.bottle_json(state.root, game_id)):
        return game_id
    raise GameportError(
        "NOT_FOUND", f"there is no game {game_id}", next_step={"command": "gameport game list"}
    )


def try_load(state: Any, bottle_id: str) -> dict[str, Any] | None:
    path = layout.bottle_json(state.root, bottle_id)
    if not os.path.isfile(path):
        return None
    shown = [redact(path, state.home)]
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        message = f"bottle.json of {bottle_id} is unreadable: {exc}"
        raise GameportError("STATE_INVALID", message, evidence=shown) from exc
    valid = isinstance(data, dict) and data.get("schema") == SCHEMA and data.get("id") == bottle_id
    if not valid or data.get("state") not in STATES or not isinstance(data.get("engine"), str):
        raise GameportError("STATE_INVALID", f"bottle.json of {bottle_id} is damaged", evidence=shown)
    return data


def load(state: Any, bottle_id: str) -> dict[str, Any]:
    record = try_load(state, bottle_id)
    if record is None:
        raise GameportError(
            "NOT_FOUND", f"there is no bottle {bottle_id}", next_step={"command": "gameport game list"}
        )
    return record


def save(state: Any, record: dict[str, Any]) -> None:
    record["updated_at"] = utc_iso()
    state.host.write_json(layout.bottle_json(state.root, record["id"]), record)


def _state_of(state: Any, bottle_id: str) -> str | None:
    try:
        record = try_load(state, bottle_id)
    except GameportError:
        return None
    return None if record is None else record["state"]


def is_ready(state: Any, bottle_id: str) -> bool:
    return _state_of(state, bottle_id) == READY


def is_created(state: Any, bottle_id: str) -> bool:
    """Creation finished: ready, or dirty after an installer deadline, which `port --resume` reruns."""
    return _state_of(state, bottle_id) in (READY, DIRTY)


def set_state(state: Any, bottle_id: str, new_state: str) -> dict[str, Any]:
    """`dirty` after an installer passed its deadline (DESIGN 7.5) and `ready` again once a rerun succeeded;
    `creating` belongs to create() alone."""
    if new_state not in (READY, DIRTY):
        raise ValueError(f"a bottle can be set to {READY} or {DIRTY}, not {new_state!r}")
    with locked(state, bottle_id, command=f"bottle {new_state}"):
        record = load(state, bottle_id)
        if record["state"] == CREATING:
            raise GameportError("CONFLICT", f"the bottle {bottle_id} is still being created")
        record["state"] = new_state
        save(state, record)
    return record


def require_ready(record: dict[str, Any]) -> None:
    if record["state"] != READY:
        raise GameportError(
            "CONFLICT",
            f"the bottle {record['id']} is {record['state']}, not ready",
            next_step={"command": f"gameport port --resume {record['id']}"},
        )


@contextlib.contextmanager
def locked(state: Any, bottle_id: str, *, shared: bool = False, command: str = "gameport") -> Iterator[None]:
    """The bottle's lock (exclusive to change it, shared to launch it), taken once per process: a function
    that runs under a caller's lock takes it again without blocking itself (two flocks in one process
    conflict). A change while a game started from its Finder launcher runs is BOTTLE_BUSY (92), as when the
    game runs without it (_launch_refusal); other conflicts are LOCKED (91)."""
    key = os.path.join(os.path.realpath(state.root), bottle_id)
    held = _held.get(key)
    if held is not None:
        if held[0] and not shared:
            raise GameportError(
                "LOCKED", f"the bottle {bottle_id} is open for launching; it cannot change now"
            )
        held[1] += 1
        try:
            yield
        finally:
            held[1] -= 1
        return
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(state.bottle_lock(bottle_id, shared=shared, command=command))
        except GameportError as err:
            if not shared and err.name == "LOCKED":
                _launch_refusal(state, bottle_id, command, err)
            raise
        _held[key] = [shared, 1]
        try:
            yield
        finally:
            _held.pop(key, None)


def _launch_refusal(state: Any, bottle_id: str, command: str, refused: GameportError) -> None:
    """Raise the right error for an exclusive lock refused while only launches hold the bottle, which a shared
    lock that can still be had shows (build-120): a game started from its Finder launcher keeps the lock until
    it quits, so while the wineserver is up that is BOTTLE_BUSY (92) with `game stop`, and otherwise LOCKED
    (91) naming the launch, since the lock file names only the last exclusive holder. Returns when a change
    command holds the lock (or the probe fails): `refused` stands."""
    try:
        with state.bottle_lock(bottle_id, shared=True, command=command):
            record = try_load(state, bottle_id)
            if record is not None:
                winerun.ensure_idle(state, record)
    except GameportError as err:
        if err.name == "BOTTLE_BUSY":
            raise
        return
    raise GameportError(
        "LOCKED",
        f"the bottle {bottle_id} is open for launching; it cannot change now",
        evidence=["held by a launch (a shared lock); the bottle's wineserver is down"],
        next_step="Close the game launcher's alert if one is open, or wait for the launch to finish, then "
        "rerun.",
        data=refused.data,
    )


def check_exe(exe: str) -> None:
    """The main program's file name, as AppDefaults\\<exe> keys use it: a name ending in .exe, not a path."""
    if not isinstance(exe, str) or not exe.lower().endswith(".exe") or set(exe) & {"/", "\\", "\0"}:
        raise GameportError("USAGE", f"the game's program must be a file name ending in .exe, not {exe!r}")


def _check_new(bottle_id: str, kind: str, sync: str, arch: str, exe: str | None) -> None:
    problems = [] if valid_id(bottle_id) else [f"{bottle_id!r} is not a valid bottle id"]
    for name, value, allowed in (("kind", kind, KINDS), ("sync", sync, SYNC_MODES), ("arch", arch, ARCHES)):
        if value not in allowed:
            problems.append(f"{name} must be one of {', '.join(allowed)}")
    if problems:
        raise GameportError("USAGE", "; ".join(problems))
    if exe is not None:
        check_exe(exe)


def require_engine(state: Any, eid: str) -> None:
    try:
        layout.split_engine_id(eid)
    except ValueError:
        raise GameportError("USAGE", f"{eid!r} is not an engine id") from None
    if not state.host.dry_run and not os.path.isfile(layout.engine_wine(state.root, eid)):
        raise GameportError(
            "NOT_FOUND", f"the engine {eid} is not installed", next_step={"command": "gameport runtime list"}
        )


def new_record(bottle_id: str, *, engine_id: str, kind: str, sync: str, arch: str, exe: str | None) -> dict:
    now = utc_iso()
    return {"schema": SCHEMA, "id": bottle_id, "kind": kind, "state": CREATING, "engine": engine_id,
            "sync": sync, "arch": arch, "exe": exe, "auto_backend": None, "in_place": None, "isolation": None,
            "settings": {}, "created_by": f"gameport {__version__}", "created_at": now,
            "updated_at": now}  # fmt: skip


def _skeleton(state: Any, record: dict[str, Any]) -> None:
    """Step 1: the shell-folder targets and XDG folders inside the bottle, then user-dirs.dirs pointing there.
    mountmgr ignores a target that does not exist, so the folders come first (judge-06)."""
    root, bottle_id, host = state.root, record["id"], state.host
    for name in layout.SHELL_FOLDERS:
        host.makedirs(layout.bottle_home(root, bottle_id, name))
    for kind in ("config", "cache", "data"):
        host.makedirs(layout.bottle_xdg(root, bottle_id, kind))
    for kind in ("dxvk", "dxmt"):
        host.makedirs(layout.bottle_cache(root, bottle_id, kind))
    host.makedirs(os.path.dirname(layout.gst_registry(root, record["engine"])))
    host.write_text(layout.bottle_user_dirs(root, bottle_id), layout.user_dirs_text(root, bottle_id))


def _boot(state: Any, record: dict[str, Any], timeout: float) -> None:
    """Step 2: wineboot --init with winemenubuilder disabled (spike-154), then wineserver -w."""
    environment = winerun.env(state, record, extra={wineenv.DLL_OVERRIDES: MENU_BUILDER_OFF})
    result = state.host.run([winerun.wine(state, record), "wineboot", "--init"], environment, timeout=timeout)
    if result.timed_out:
        raise GameportError(
            "TIMEOUT", f"wineboot --init did not finish within {int(timeout)} s", evidence=result.evidence()
        )
    if not result.ok:
        winerun.engine_missing(record, result)
        raise GameportError(
            "WINE_FAILED", f"wineboot --init failed (rc {result.rc})", evidence=result.evidence()
        )
    winerun.wait_idle(state, record)


def _isolate(state: Any, record: dict[str, Any]) -> None:
    """Step 3: z: removed (Wine makes it only with a new dosdevices, judge-08) and winemenubuilder off for
    good."""
    state.host.remove(os.path.join(layout.bottle_dosdevices(state.root, record["id"]), "z:"))
    environment = winerun.env(state, record)
    registry.write(
        state.host,
        winerun.wine(state, record),
        environment,
        DLL_OVERRIDES_KEY,
        MENU_BUILDER,
        registry.REG_SZ,
        "",
    )
    winerun.wait_idle(state, record)


def create(
    ctx: Any,
    bottle_id: str,
    *,
    engine_id: str,
    kind: str = "game",
    sync: str = "none",
    arch: str = "x86_64",
    exe: str | None = None,
    timeout: float = WINEBOOT_TIMEOUT,
) -> dict[str, Any]:
    """Make the bottle (DESIGN 7.1 steps 1-5); a ready or dirty one is returned as it is, and one left
    `creating` by an earlier run is removed and made again."""
    state, host = ctx.state, ctx.state.host
    _check_new(bottle_id, kind, sync, arch, exe)
    require_engine(state, engine_id)
    with locked(state, bottle_id, command="bottle create"):
        record = try_load(state, bottle_id)
        if record is not None and record["state"] != CREATING:
            return record
        folder = layout.bottle_dir(state.root, bottle_id)
        if record is not None:
            if os.path.isfile(winerun.wineserver(state, record)):
                winerun.stop_server(state, record)
            host.remove(folder)
        elif os.path.lexists(folder) and (
            os.path.islink(folder) or not os.path.isdir(folder) or os.listdir(folder)
        ):
            raise GameportError(
                "CONFLICT",
                f"{redact(folder, state.home)} exists but holds no gameport bottle",
                next_step="Move that folder out of the gameport root, then rerun.",
            )
        record = new_record(bottle_id, engine_id=engine_id, kind=kind, sync=sync, arch=arch, exe=exe)
        host.makedirs(folder)
        save(state, record)
        _skeleton(state, record)
        _boot(state, record, timeout)
        _isolate(state, record)
        check_isolation(state, record)
        record["isolation"] = {"z_drive": "removed", "winemenubuilder": "disabled", "checked_at": utc_iso()}
        record["state"] = READY
        save(state, record)
    return record


def create_step(ctx: Any, bottle_id: str, **options: Any) -> Step:
    """bottle creation as one journaled step for port, selftest and the store route."""
    return Step(
        name=f"bottle-{bottle_id}",
        plan=f"create the bottle {bottle_id} on {options.get('engine_id')}: wineboot, z: removed, "
        "winemenubuilder off, every link checked",
        apply=lambda: create(ctx, bottle_id, **options),
        probe=lambda: is_created(ctx.state, bottle_id),
        verify=lambda: is_created(ctx.state, bottle_id),
        error="WINE_FAILED",
    )


def _links(top: str) -> Iterator[str]:
    if os.path.islink(top):
        yield top
        return
    for dirpath, dirnames, filenames in os.walk(top):
        for name in dirnames + filenames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                yield path


def isolation_violations(state: Any, record: dict[str, Any]) -> list[str]:
    """Links under prefix/drive_c and prefix/dosdevices that resolve outside bottles/<id> (step 4). The only
    exception is the recorded in-place g: drive, and only with its recorded target."""
    bottle_id = record["id"]
    folder = layout.bottle_dir(state.root, bottle_id)
    base = os.path.realpath(folder)
    in_place = record.get("in_place") or {}
    allowed = None
    if in_place.get("drive") == IN_PLACE_DRIVE and isinstance(in_place.get("target"), str):
        entry = os.path.join(layout.bottle_dosdevices(state.root, bottle_id), IN_PLACE_DRIVE)
        allowed = (entry, os.path.realpath(in_place["target"]))
    found = []
    for top in (
        layout.bottle_drive_c(state.root, bottle_id),
        layout.bottle_dosdevices(state.root, bottle_id),
    ):
        for path in _links(top):
            target = os.path.realpath(path)
            if target == base or target.startswith(base + os.sep) or (path, target) == allowed:
                continue
            found.append(f"{os.path.relpath(path, folder)} -> {redact(os.readlink(path), state.home)}")
    return found


def check_isolation(state: Any, record: dict[str, Any]) -> None:
    found = isolation_violations(state, record)
    if found:
        raise GameportError(
            "WINE_FAILED",
            f"{len(found)} link(s) in the bottle {record['id']} lead outside it",
            evidence=found,
            data={"links": found},
            next_step={"command": f"gameport game show {record['id']}"},
        )


def link_in_place(ctx: Any, bottle_id: str, source: str) -> dict[str, Any]:
    """In-place mode (DESIGN 7.4): dosdevices/g: -> the source folder, recorded first so the isolation check
    accepts exactly that link."""
    state = ctx.state
    target = os.path.realpath(source)
    if not os.path.isdir(target):
        raise GameportError("PATH_NOT_FOUND", f"{redact(source, state.home)} is not a folder")
    with locked(state, bottle_id, command="bottle in-place"):
        record = load(state, bottle_id)
        require_ready(record)
        link = os.path.join(layout.bottle_dosdevices(state.root, bottle_id), IN_PLACE_DRIVE)
        record["in_place"] = {"drive": IN_PLACE_DRIVE, "target": target}
        save(state, record)
        if not (os.path.islink(link) and os.path.realpath(link) == target):
            state.host.symlink(target, link, replace=os.path.islink(link))
        check_isolation(state, record)
    return record


def delete(ctx: Any, bottle_id: str, *, confirmed: bool) -> bool:
    """Remove the bottle; links inside it are removed themselves, never followed (host.remove). The caller
    asks for the confirmation (a typed id or --confirm); a running bottle is refused (92)."""
    state = ctx.state
    if not confirmed:
        raise GameportError(
            "NEEDS_CONFIRMATION",
            f"deleting the bottle {bottle_id} also deletes its saved games; it needs a confirmation",
            next_step={"command": f"gameport game delete {bottle_id} --confirm {bottle_id}"},
        )
    folder = layout.bottle_dir(state.root, bottle_id)
    with locked(state, bottle_id, command="bottle delete"):
        if not os.path.lexists(folder):
            raise GameportError("NOT_FOUND", f"there is no bottle {bottle_id}")
        try:
            record = try_load(state, bottle_id)
        except GameportError:
            record = None
        if record is not None:
            winerun.ensure_idle(state, record)
        return bool(state.host.remove(folder))


def switch_engine(ctx: Any, game_id: str, eid: str) -> dict[str, Any]:
    """`runtime use` / `gptk use ID --game G` (DESIGN 6.5): snapshot, re-pin, record in the game's ledger."""
    from gameport import changes  # changes builds on this module

    return changes.switch_engine(ctx, bottle_for_game(ctx.state, game_id), eid)


def rollback_engine(ctx: Any, game_id: str, kind: str) -> dict[str, Any]:
    """`runtime rollback` / `gptk rollback --game G`: back to the game's previous runtime or GPTK build."""
    from gameport import changes

    return changes.rollback_engine(ctx, bottle_for_game(ctx.state, game_id), kind)
