"""Running a game's installer in its bottle (DESIGN 7.5). Every part with the installer's stem (setup_x.exe
plus setup_x-1.bin) is cloned into prefix/drive_c/gameport/installers/<id>/ and run from there, never from the
user's folder. The installer's own window is the default, so the user sees the vendor's licence; that window
opens only in the desktop session, so elsewhere (over SSH) the port stops with NEEDS_GUI_SESSION (26) before
the installer starts. Without a terminal it starts detached and the port stops with NEEDS_INSTALLER_WINDOW
(19) until `port --resume <id>`. --silent uses the type's documented switches and needs the user's EULA
acceptance (25, checked by the plan), recorded with the sha256 of the staged copy it runs.

Success is a new main program, not an exit code (installer_exe.py); Inno Setup's fatal (1, 3, 4, 7, 8) and
cancel (2, 5) codes are INSTALLER_FAILED (81, rel-02). A silent run whose drive_c stops growing while a
window is visible is a stalled dialog (19, with the titles); past the deadline it is TIMEOUT (86), the bottle
is dirty and the next run starts the installer again."""

from __future__ import annotations

import importlib
import os
import time
from typing import Any

from gameport import bottle, filetree, gptk_license, layout, port_copy, port_state, system, winerun
from gameport.errors import GameportError
from gameport.host import CP, RunResult
from gameport.log import redact, utc_iso

INNO_FATAL = frozenset((1, 3, 4, 7, 8))
INNO_CANCELLED = frozenset((2, 5))
INNO_SILENT = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
POLL_SECONDS = 5.0
STALL_SECONDS = 300.0
RESUME_WAIT = 120.0
LOG_NAME = "installer-wine.log"
EULA_KIND = "installer-eula"


class Clock:
    """Wall time, because a deadline set by one run is checked by the next (`port --resume`)."""

    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


CLOCK = Clock()


def staging_dir(root: str, game_id: str) -> str:
    return layout.bottle_tool_dir(root, game_id, "installers", game_id)


def staged_windows(game_id: str, name: str) -> str:
    return f"{layout.WIN_INSTALLERS}\\{game_id}\\{name}"


def log_path(root: str, game_id: str) -> str:
    return layout.bottle_tool_dir(root, game_id, "logs", LOG_NAME)


def command(record: dict[str, Any]) -> tuple[str, list[str]]:
    """The program and arguments: Inno /SP- /DIR= /LOG= (rel-01), NSIS /D= last and unquoted (rel-03), MSI
    through Wine's msiexec /i ... /l (rel-04), each with its silent switches only for a silent run."""
    info, game_id = record["installer"], record["id"]
    silent = info["run"] == "silent"
    staged = staged_windows(game_id, info["file"])
    target = info["destination"]
    if info["type"] == "inno":
        args = ["/SP-", f"/DIR={target}", f"/LOG={layout.WIN_TOOL_LOGS}\\install.log"]
        return staged, args + (list(INNO_SILENT) if silent else [])
    if info["type"] == "nsis":
        return staged, (["/S"] if silent else []) + [f"/D={target}"]
    if info["type"] == "msi":
        return "msiexec", [
            "/i",
            staged,
            "/l",
            f"{layout.WIN_TOOL_LOGS}\\msi.log",
            *(["/qn"] if silent else []),
        ]
    return staged, []


def _names(record: dict[str, Any]) -> list[str]:
    info = record["installer"]
    return [info["file"], *info.get("parts", [])]


def staged(state: Any, record: dict[str, Any]) -> bool:
    """Every part is in the staging folder with the size it was checked at (the source's size before the
    first staging), or the install is already done. Once staged, the original is no longer needed: it may
    sit on a volume that has since been ejected."""
    info = record.get("installer") or {}
    if info.get("state") == "done":
        return True
    folder, source = staging_dir(state.root, record["id"]), record["source"]["folder"]
    sizes = info.get("sizes") or {}
    for name in _names(record):
        copy, original = os.path.join(folder, name), os.path.join(source, name)
        want = sizes.get(name)
        if want is None:
            if not os.path.isfile(original):
                return False
            want = os.path.getsize(original)
        if not os.path.isfile(copy) or os.path.getsize(copy) != want:
            return False
    return True


def _missing_parts(record: dict[str, Any]) -> list[str]:
    source = record["source"]["folder"]
    return [name for name in _names(record) if not os.path.isfile(os.path.join(source, name))]


def stage(ctx: Any, record: dict[str, Any]) -> None:
    """Clone the installer and its parts into the bottle (`cp -c`, rel-09); the originals are only read."""
    state, host = ctx.state, ctx.host
    info = record["installer"]
    missing = _missing_parts(record)
    if missing:
        shown = redact(record["source"]["folder"], ctx.home)
        raise GameportError(
            "PATH_NOT_FOUND",
            f"the installer's files are no longer in {shown}",
            evidence=[f"missing: {name}" for name in missing],
            next_step="Put the installer back where it was (or attach its volume again), then rerun.",
        )
    folder = staging_dir(state.root, record["id"])
    info.pop("sizes", None)
    host.remove(folder)
    host.makedirs(folder)
    for name in _names(record):
        source, target = os.path.join(record["source"]["folder"], name), os.path.join(folder, name)
        result = host.run([CP, "-c", source, target], host.system_env(), writes=[target])
        if not result.ok:
            host.remove(folder)
            raise port_copy.copy_error(ctx, result, folder, "copying the installer into the bottle")
    if not staged(state, record):
        host.remove(folder)
        raise GameportError("COPY_VERIFY_FAILED", "the installer's copy in the bottle has the wrong size")
    info["sizes"] = {name: os.path.getsize(os.path.join(folder, name)) for name in _names(record)}
    info["state"] = "staged"
    port_state.save(state, record)


def record_eula(ctx: Any, record: dict[str, Any]) -> None:
    """A silent run's EULA acceptance goes into state/licenses.json, like every licence the user accepts, with
    the sha256 of the staged copy that runs: the original may be gone by then (staged())."""
    info = record["installer"]
    eula = info.get("eula")
    if not eula or eula.get("recorded"):
        return
    staged_copy = os.path.join(staging_dir(ctx.state.root, record["id"]), info["file"])
    item = {
        "kind": EULA_KIND,
        "game": record["id"],
        "installer": info["file"],
        "installer_sha256": filetree.sha256_file(staged_copy),
        "accepted_at": eula["at"],
        "via": eula["via"],
    }
    path = layout.licenses_json(ctx.state.root)
    known = gptk_license.acceptances(ctx.state.root)
    ctx.host.write_json(path, {"schema": gptk_license.SCHEMA, "acceptances": [*known, item]})
    eula["recorded"] = True
    port_state.save(ctx.state, record)


def windows(ctx: Any, bottle_id: str) -> list[dict[str, Any]]:
    """gp-winlist's windows (helpers.windows); none are known while that module is not built."""
    try:
        helpers = importlib.import_module("gameport.helpers")
    except ModuleNotFoundError as exc:
        if exc.name != "gameport.helpers":
            raise
        return []
    return list(helpers.windows(ctx, bottle_id))


def _titles(found: list[dict[str, Any]]) -> list[str]:
    return [
        f"{w.get('title') or '(no title)'} ({w.get('image') or w.get('class') or 'unknown program'})"
        for w in found
    ]


def needs_window(
    record: dict[str, Any], message: str, found: list[dict[str, Any]] | None = None
) -> GameportError:
    titles = _titles(found or [])
    return GameportError(
        "NEEDS_INSTALLER_WINDOW",
        message,
        next_step={
            "text": "Finish the installer window, then continue the port.",
            "command": f"gameport port --resume {record['id']}",
        },
        evidence=[f"window: {t}" for t in titles] or None,
        data={"id": record["id"], "installer": record["installer"]["file"], "windows": titles},
    )


def _deadline(ctx: Any, record: dict[str, Any], current: dict[str, Any], process: Any) -> GameportError:
    """Past the deadline: stop what runs, mark the bottle dirty; the next run starts the installer again."""
    if process is not None:
        process.kill()
    winerun.stop_server(ctx.state, current)
    bottle.set_state(ctx.state, record["bottle"], bottle.DIRTY)
    record["installer"]["state"] = "timeout"
    port_state.save(ctx.state, record)
    minutes = max(1, int(record["timeout"] // 60))
    return GameportError(
        "TIMEOUT",
        f"the installer did not finish within {minutes} min; the bottle is marked dirty",
        next_step={
            "text": "Rerun to start the installer again.",
            "command": f"gameport port --resume {record['id']}",
        },
        data={"id": record["id"]},
    )


def _drive_bytes(folder: str) -> int:
    return filetree.total_bytes(filetree.snapshot(folder, hashes=False))


def _wait_idle(ctx: Any, record: dict[str, Any], current: dict[str, Any], seconds: float) -> None:
    try:
        winerun.wait_idle(ctx.state, current, timeout=max(1.0, seconds))
    except GameportError as err:
        if err.name != "TIMEOUT":
            raise
        raise _deadline(ctx, record, current, None) from None


def _watch(ctx: Any, record: dict[str, Any], current: dict[str, Any], process: Any) -> int | None:
    """Wait for the installer: its exit, a stalled silent dialog (19) or the deadline (86)."""
    info = record["installer"]
    deadline = float(info["started_at"]) + float(record["timeout"])
    silent = info["run"] == "silent"
    drive = layout.bottle_drive_c(ctx.state.root, record["bottle"])
    size, grew = _drive_bytes(drive), CLOCK.now()
    while True:
        rc = process.poll()
        if rc is not None:
            break
        now = CLOCK.now()
        if now >= deadline:
            raise _deadline(ctx, record, current, process)
        if silent:
            latest = _drive_bytes(drive)
            if latest != size:
                size, grew = latest, now
            elif now - grew >= STALL_SECONDS:
                visible = [w for w in windows(ctx, record["bottle"]) if w.get("visible")]
                if visible:
                    minutes = int(STALL_SECONDS // 60)
                    message = (
                        f"the silent installer stopped at a dialog: nothing was written for {minutes} min"
                    )
                    raise needs_window(record, message, visible)
        CLOCK.sleep(max(0.0, min(POLL_SECONDS, deadline - now)))
    _wait_idle(ctx, record, current, deadline - CLOCK.now())
    return rc


def _wait_earlier(ctx: Any, record: dict[str, Any], current: dict[str, Any]) -> None:
    """An installer an earlier run started (19): wait a bounded time for the bottle to go idle."""
    if not winerun.is_busy(ctx.state, current):
        return
    deadline = float(record["installer"]["started_at"]) + float(record["timeout"])
    if CLOCK.now() >= deadline:
        raise _deadline(ctx, record, current, None)
    try:
        winerun.wait_idle(ctx.state, current, timeout=max(1.0, min(RESUME_WAIT, deadline - CLOCK.now())))
    except GameportError as err:
        if err.name != "TIMEOUT":
            raise
        if CLOCK.now() >= deadline:
            raise _deadline(ctx, record, current, None) from None
        found = [w for w in windows(ctx, record["bottle"]) if w.get("visible")]
        raise needs_window(record, "the installer is still running", found) from None


def _start(ctx: Any, record: dict[str, Any], current: dict[str, Any], before: list[str]) -> Any:
    state, host, info = ctx.state, ctx.host, record["installer"]
    if info.get("before") is None:
        info["before"] = before
    program, args = command(record)
    argv, environment = winerun.program_command(state, current, program, args)
    log = log_path(state.root, record["id"])
    host.makedirs(os.path.dirname(log))
    process = host.spawn(
        argv, environment, cwd=staging_dir(state.root, record["id"]), stdout_path=log, stderr_path=log
    )
    if process.pid is None and process.returncode not in (None, 0):
        winerun.engine_missing(current, RunResult(argv, int(process.returncode)))
    info.update(state="running", started_at=CLOCK.now(), pid=process.pid, rc=None, log=log)
    port_state.save(state, record)
    return process


def judge(record: dict[str, Any], rc: int | None) -> None:
    """Inno Setup's documented failure codes (rel-02); other types are judged by a new program alone."""
    info = record["installer"]
    if rc is None or info["type"] != "inno" or rc not in INNO_FATAL | INNO_CANCELLED:
        return
    what = "was cancelled" if rc in INNO_CANCELLED else "stopped with a fatal error"
    retry = " without --silent" if info["run"] == "silent" else ""
    raise GameportError(
        "INSTALLER_FAILED",
        f"the installer {what} (exit code {rc})",
        evidence=[f"{info['file']} rc {rc}", f"log: {info.get('log')}"],
        next_step={
            "text": f"Read the log, then run the port again{retry}.",
            "command": f"gameport port --resume {record['id']}",
        },
        data={"id": record["id"], "rc": rc, "log": info.get("log")},
    )


def run(ctx: Any, record: dict[str, Any], before: list[str]) -> int | None:
    """Start the installer (or pick up the one an earlier run started) and return its exit status, or None
    when another run started it. `before` is drive_c's listing for installer_exe.decide()."""
    info = record["installer"]
    if info.get("state") in ("finished", "done"):
        return info.get("rc")
    with bottle.locked(ctx.state, record["bottle"], command="port install"):
        current = bottle.load(ctx.state, record["bottle"])
        if info.get("state") == "running":
            _wait_earlier(ctx, record, current)
            rc = None
        else:
            if info["run"] == "window":
                system.require(system.session(ctx.host), warn=True)
            if current["state"] == bottle.DIRTY or info.get("state") == "timeout":
                winerun.stop_server(ctx.state, current)
            record_eula(ctx, record)
            process = _start(ctx, record, current, before)
            if info["run"] == "window" and not ctx.interactive:
                raise needs_window(record, f"the installer's window is open: {info['file']}")
            ctx.ui.info(
                f"waiting for the installer ({info['label']}); the deadline is {int(record['timeout'])} s"
            )
            rc = _watch(ctx, record, current, process)
        info.update(state="finished", rc=rc, finished_at=utc_iso())
        port_state.save(ctx.state, record)
        try:
            judge(record, rc)
        except GameportError:
            info["state"] = "failed"
            port_state.save(ctx.state, record)
            raise
    return rc


def finish(ctx: Any, record: dict[str, Any]) -> None:
    """After a successful install: the staged copy goes, and a dirty bottle is ready again."""
    ctx.host.remove(staging_dir(ctx.state.root, record["id"]))
    current = bottle.load(ctx.state, record["bottle"])
    if current["state"] == bottle.DIRTY:
        bottle.set_state(ctx.state, record["bottle"], bottle.READY)
    record["installer"]["state"] = "done"
    port_state.save(ctx.state, record)
