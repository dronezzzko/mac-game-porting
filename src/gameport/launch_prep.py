"""Before a game starts (DESIGN.md section 10.2, run flow step 1, and section 11.1): the preflight checks,
each with its own exit code, and the game's command line: the main program's Windows path, the section 7.3
environment plus the game's launch settings (game process only), its working folder and arguments, the engine
log switch from the recipe, and in a diagnose run WINEDEBUG=<exe>:+loaddll,+timestamp,+pid with
GST_DEBUG=WINE:4 and GST_DEBUG_FILE in the run folder (perf-28, unity-37)."""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
from dataclasses import dataclass, field
from typing import Any

from gameport import (
    bottle,
    engine,
    filetree,
    gameloc,
    layout,
    ledger,
    runlogs,
    runtime,
    system,
    wineenv,
    winerun,
)
from gameport.errors import GameportError
from gameport.filetree import QUARANTINE

MIN_FREE_BYTES = 1 << 30
KEY_FILES = ("wine/bin/wine", "wine/bin/wineserver")
MAX_LINKS = 8
GST_DIAGNOSE = "WINE:4"
LOG_DIR_VAR = "{logdir_win}"


@dataclass
class Plan:
    argv: list[str]
    env: dict[str, str]
    cwd: str
    location: gameloc.Location
    backend: str
    requires_d3dmetal: bool
    stamp: str
    run: str
    game_log: str | None = None
    facts: dict[str, Any] = field(default_factory=dict)


def rosetta(host: Any) -> dict[str, Any]:
    """Rosetta's three checks (plat-18), every launch: a macOS upgrade removes it (plat-16)."""
    return system.require(system.rosetta(host))


def _engine_error(name: str, message: str, runtime_id: str) -> GameportError:
    command = f"gameport runtime verify {runtime_id} --repair"
    return GameportError(name, message, next_step={"command": command})


def _follow(top: str, rel: str, record_files: dict[str, Any]) -> tuple[str, bool]:
    """The file a key file stands for and whether it matches the record. A link is compared as a link (its
    target) and followed inside the engine, as the runtime records it: winecx-gptk's wine/bin/wine is a link
    to ../lib/wine/x86_64-unix/wine, recorded with its target and no size."""
    path = top
    for _ in range(MAX_LINKS):
        path = os.path.join(top, *rel.split("/"))
        want, have = record_files.get(rel) or {}, filetree.entry(path, hashes=False)
        if have is None or have["type"] != want.get("type"):
            return path, False
        if have["type"] == "file":
            return path, have["size"] == want.get("size")
        if have["type"] != "link" or have["target"] != want.get("target"):
            return path, False
        rel = posixpath.normpath(posixpath.join(posixpath.dirname(rel), have["target"]))
        if rel == ".." or rel.startswith(("../", "/")):
            return path, False
    return path, False


def check_engine(ctx: Any, record: dict[str, Any]) -> list[str]:
    """The engine exists and its key files match the runtime's record: 93 missing, 53 quarantined and
    changed, 90 otherwise changed. Returns the key files that carry quarantine but are unchanged."""
    root, eid = ctx.state.root, record["engine"]
    runtime_id, gptk_id = layout.split_engine_id(eid)
    top = layout.engine_dir(root, eid)
    if not os.path.isfile(layout.engine_wine(root, eid)):
        raise GameportError(
            "NOT_FOUND",
            f"the engine {eid} of this game is not installed",
            next_step={"command": "gameport runtime list"},
        )
    record_files = (runtime.read_files(root, runtime_id) or {}).get("files")
    if not isinstance(record_files, dict):
        raise _engine_error("STATE_INVALID", f"the runtime {runtime_id} has no file record", runtime_id)
    quarantined = []
    for rel in KEY_FILES:
        path, intact = _follow(top, rel, record_files)
        marked = QUARANTINE in ctx.host.list_xattrs(path)
        if not intact:
            name = "QUARANTINE_BLOCKED" if marked else "STATE_INVALID"
            raise _engine_error(name, f"{rel} of the engine {eid} does not match its record", runtime_id)
        if marked:
            quarantined.append(rel)
    if gptk_id is not None:
        engine.read_engine(root, eid)
    return quarantined


def _moved_here(state: Any, record: dict[str, Any]) -> bool:
    """The bottle is on its engine because of a recorded engine change that is pending or kept."""
    return any(
        e["kind"] == "engine"
        and e["after"] == record["engine"]
        and e["result"] in (ledger.PENDING, ledger.KEPT)
        for e in ledger.changes(state, record["id"])
    )


def check_gptk(ctx: Any, record: dict[str, Any], doc: dict[str, Any]) -> None:
    """NEEDS_GPTK_IMAGE (13) when the recipe needs D3DMetal and the bottle's engine has no imported GPTK
    build, unless the user moved the game to the engine without GPTK on purpose (a recorded change)."""
    if "d3dmetal" not in ((doc.get("engine") or {}).get("requires") or []):
        return
    _, gptk_id = layout.split_engine_id(record["engine"])
    if gptk_id is None and _moved_here(ctx.state, record):
        return
    if gptk_id is None or not os.path.isfile(layout.gptk_import_json(ctx.state.root, gptk_id)):
        raise GameportError(
            "NEEDS_GPTK_IMAGE",
            f"this game needs D3DMetal, and its engine {record['engine']} has no GPTK libraries",
            next_step={
                "text": "Import your GPTK image, then move the game with "
                f"`gameport game set {record['id']} engine=default`.",
                "command": "gameport gptk import <dmg>",
            },
        )


def preflight(ctx: Any, record: dict[str, Any], doc: dict[str, Any], previous: dict[str, Any]) -> dict:
    """Every check of the run flow's step 1, in order: the desktop session, since a game window cannot open
    over SSH (26), Rosetta (12), the engine (93, 53, 90), GPTK when the recipe needs D3DMetal (13), a ready
    bottle (94) that is not running (92), the isolation rule (80) and free space (44); then the notice that a
    changed macOS build makes the first start slow."""
    state = ctx.state
    system.require(system.session(ctx.host), warn=True)
    rosetta(ctx.host)
    quarantined = check_engine(ctx, record)
    check_gptk(ctx, record, doc)
    bottle.require_ready(record)
    winerun.ensure_idle(state, record)
    bottle.check_isolation(state, record)
    system.require(system.disk(ctx.host, state.root, MIN_FREE_BYTES))
    build = macos_build(ctx.host)
    changed = bool(previous.get("macos_build")) and previous.get("macos_build") != build
    notices = []
    if changed:
        notices.append(
            "macOS was updated since the last launch: the first start may take about 2 minutes while "
            "Rosetta translates the libraries again"
        )
    return {
        "macos_build": build,
        "macos_build_changed": changed,
        "notices": notices,
        "engine_quarantine": quarantined,
    }


def macos_build(host: Any) -> str | None:
    """`sw_vers --buildVersion` (26C5035r on the target Mac, spike-01)."""
    result = system.probe(host, [system.SW_VERS, "--buildVersion"])
    return (result.stdout.strip() or None) if result.ok else None


def _registry_new(root: str, eid: str) -> bool:
    path = layout.gst_registry(root, eid)
    return not os.path.isfile(path) or os.path.getsize(path) == 0


def _log_args(doc: dict[str, Any], stamp: str) -> tuple[list[str], str | None]:
    """The recipe's engine log switch, pointed at C:\\gameport\\logs\\<UTC>\\; and that log's file name."""
    found, name = [], None
    for arg in (doc.get("launch") or {}).get("log_args") or []:
        if LOG_DIR_VAR in arg:
            tail = arg.split(LOG_DIR_VAR, 1)[1].lstrip("\\/")
            name = tail.replace("\\", "/").rsplit("/", 1)[-1] or name
        found.append(arg.replace(LOG_DIR_VAR, runlogs.win_log_dir(stamp)))
    return found, name


def command(
    ctx: Any,
    record: dict[str, Any],
    doc: dict[str, Any],
    location: gameloc.Location,
    *,
    stamp: str,
    run: str,
    diagnose: bool,
    game_args: list[str],
) -> Plan:
    """argv, env and working folder of the game, with the facts launch.json records about them."""
    state = ctx.state
    options = winerun.launch_options(state, record)
    launch = doc.get("launch") or {}
    args = list(options.get("args") or launch.get("args") or [])
    log_args, game_log = _log_args(doc, stamp)
    workdir = options.get("workdir") or launch.get("workdir") or "."
    cwd = os.path.dirname(location.exe_unix) if workdir == "." else location.unix_path(workdir)
    winedebug = wineenv.diagnose_winedebug(location.exe_name) if diagnose else None
    extra = {"GST_DEBUG": GST_DIAGNOSE, "GST_DEBUG_FILE": os.path.join(run, "gst.log")} if diagnose else None
    argv, env = winerun.program_command(
        state,
        record,
        location.exe_win,
        [*args, *log_args, *game_args],
        game=True,
        winedebug=winedebug,
        extra=extra,
    )
    backend = str(options.get("backend") or "")
    requires = "d3dmetal" in ((doc.get("engine") or {}).get("requires") or []) or backend == "d3dmetal"
    stored = record.get("settings") or {}
    facts = {
        "engine": record["engine"],
        "gptk": layout.split_engine_id(record["engine"])[1] is not None,
        "backend": backend,
        "requires_d3dmetal": requires,
        "exe": location.exe_name,
        "cwd": cwd,
        "env_keys": sorted(env),
        "settings": stored,
        "settings_hash": hashlib.sha256(json.dumps(stored, sort_keys=True).encode()).hexdigest(),
        "engine_name": ((doc.get("source") or {}).get("engine") or {}).get("name"),
        "markers": list((doc.get("verdict") or {}).get("markers") or []),
        "registry_new": _registry_new(state.root, record["engine"]),
    }
    return Plan(argv, env, cwd, location, backend, requires, stamp, run, game_log, facts)
