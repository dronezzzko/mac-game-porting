"""`gameport store steam install [--silent --accept-installer-eula] | start | status | stop |
remove [--confirm store-steam]`: the secondary, best-effort store route (DESIGN.md 12, O5; SPEC R-GAME-18,
R-GAME-19; DECISIONS.md D-23, D-35).

Steam runs only on a winecx-gptk 4.8.3 or later runtime (STORE_RUNTIME_UNSUPPORTED 100, stores rec 1), in
its own bottle on the default engine. Reaching the sign-in window is NEEDS_STORE_SIGN_IN (18): signing in
is the user's step, in Steam's own window. A web-helper crash loop, or no sign-in window by the 30-minute
deadline, is STORE_BOOTSTRAP_FAILED (102), and the next start tries the next rung of the retry ladder
(-cef-disable-gpu-compositing, -cef-disable-gpu, -no-cef-sandbox; stores-12, stores-13). gameport never
asks for, reads or stores a Steam credential.
"""

from __future__ import annotations

import argparse
import re
from typing import Any

from gameport import bottle, defaults, filetree, gptk_license, layout, proof, system
from gameport import store_steam_client as client
from gameport import store_steam_detect as detect
from gameport import store_steam_install as setup
from gameport.errors import GameportError
from gameport.installer import EULA_KIND
from gameport.log import utc_iso
from gameport.steps import Step, run_steps

BOTTLE = client.BOTTLE
KIND = "store"
OP_INSTALL = "store-steam-install"
FIRST_RUN_DEADLINE = 1800.0
START_DEADLINE = 1800.0
STATUS = "gameport store steam status"
START = "gameport store steam start"


def _record(ctx: Any) -> dict[str, Any] | None:
    """bottles/store-steam, which must be a store bottle: a game ported with `--id store-steam` is never
    changed, started or removed by the store route (CONFLICT, 94)."""
    record = bottle.try_load(ctx.state, BOTTLE)
    if record is not None and record.get("kind") != KIND:
        raise GameportError(
            "CONFLICT",
            f"the bottle {BOTTLE} is a {record.get('kind')} bottle, not the Steam bottle; the store route "
            "leaves it as it is",
            next_step={
                "text": f"Port that game again under another --id, so Steam can use {BOTTLE}.",
                "command": None,
            },
        )
    return record


def store_engine(ctx: Any) -> str:
    """The Steam bottle's own engine, or for a new bottle the default engine."""
    record = _record(ctx)
    eid = record["engine"] if record else defaults.current(ctx.state)
    if not eid:
        raise GameportError(
            "NOT_FOUND",
            "there is no default engine for the Steam bottle yet",
            next_step={
                "text": "Run ./setup first; it installs the runtime and makes the default engine.",
                "command": None,
            },
        )
    return eid


def gate(eid: str, data: dict[str, Any]) -> None:
    """STORE_RUNTIME_UNSUPPORTED (100) for any runtime other than winecx-gptk 4.8.3 or later."""
    runtime_id, _ = layout.split_engine_id(eid)
    family, minimum = data["runtime"]["family"], tuple(data["runtime"]["min_version"])
    match = re.fullmatch(re.escape(family) + r"-(\d+)\.(\d+)\.(\d+)", runtime_id)
    if match is None or tuple(int(n) for n in match.groups()) < minimum:
        wanted = f"{family} {'.'.join(str(n) for n in minimum)}"
        raise GameportError(
            "STORE_RUNTIME_UNSUPPORTED",
            f"the Steam route needs a {wanted} or later runtime, and the engine is {eid}",
            data={"engine": eid},
        )


def _bottle_record(ctx: Any, data: dict[str, Any], *, installed: bool = True) -> dict[str, Any]:
    """The Steam bottle's record; NOT_FOUND (93) without the bottle, or (installed=True) without Steam."""
    record = _record(ctx)
    if record is None or (installed and not client.installed(ctx.state.root, data)):
        raise GameportError(
            "NOT_FOUND",
            "there is no Steam bottle yet" if record is None else "Steam is not installed in its bottle yet",
            next_step={
                "text": "Install Steam first with `gameport store steam install`.",
                "command": "gameport store steam install",
            },
        )
    return record


def record_eula(ctx: Any, data: dict[str, Any]) -> dict[str, Any]:
    """--accept-installer-eula: the acceptance goes into state/licenses.json, with the sha256 of the
    allowlisted copy about to run, before SteamSetup.exe /S skips its licence page (SPEC.md 5.4 Records)."""
    root = ctx.state.root
    item = {
        "kind": EULA_KIND,
        "bottle": BOTTLE,
        "installer": data["installer"]["name"],
        "installer_sha256": filetree.sha256_file(setup.installer_copy(root)),
        "accepted_at": utc_iso(),
        "via": "flag",
    }
    accepted = [*gptk_license.acceptances(root), item]
    ctx.host.write_json(layout.licenses_json(root), {"schema": gptk_license.SCHEMA, "acceptances": accepted})
    return item


def _steps(ctx: Any, eid: str, data: dict[str, Any], silent: bool, notes: dict[str, Any]) -> list[Step]:
    state = ctx.state

    def record() -> dict[str, Any]:
        return bottle.load(state, BOTTLE)

    def fetch() -> None:
        notes["installer"] = setup.fetch(ctx, data)

    def install() -> None:
        if silent:
            record_eula(ctx, data)
        notes["install"] = setup.run_installer(ctx, record(), data, silent=silent)

    how = "SteamSetup.exe /S (you accepted Steam's licence)" if silent else "SteamSetup.exe in its own window"
    return [
        bottle.create_step(ctx, BOTTLE, engine_id=eid, kind=KIND),
        Step(
            name="steam-installer",
            plan="download SteamSetup.exe from Valve's CDN and accept it only with an allowlisted sha256",
            apply=fetch,
            probe=lambda: setup.fetched(ctx, data),
            verify=lambda: setup.fetched(ctx, data),
            error="CHECKSUM_MISMATCH",
        ),
        Step(
            name="steam-scoping",
            plan="disable nvapi64 for steamwebhelper.exe only (its AppDefaults DllOverrides key)",
            apply=lambda: setup.scope(ctx, record(), data),
            probe=lambda: setup.scoped(ctx, record(), data),
            verify=lambda: setup.scoped(ctx, record(), data),
            error="WINE_FAILED",
        ),
        Step(
            name="steam-install",
            plan=f"run {how} into C:\\Program Files (x86)\\Steam",
            apply=install,
            probe=lambda: client.installed(state.root, data),
            verify=lambda: client.installed(state.root, data),
            error="STORE_INSTALL_FAILED",
        ),
    ]


def _rung_text(flags: list[str]) -> str:
    return " ".join(flags) if flags else "no extra flags"


def launch(
    ctx: Any,
    record: dict[str, Any],
    data: dict[str, Any],
    *,
    deadline: float,
    cache_before: list[str] | None = None,
) -> dict[str, Any]:
    """Start the client (unless it already runs) and follow the bottle; 18, 102 or the signed-in state.
    D3DMetal shader-cache entries of Steam's programs that appeared since gameport first started Steam here
    (`cache_before`, kept in store.json) are recorded as owned (DESIGN 4.3, D-36)."""
    ladder = data["ladder"]
    saved = client.read_state(ctx.state.root)
    rung: int | None = client.current_rung(saved, ladder)
    if saved.get("d3dm_before") is None:
        saved["d3dm_before"] = (
            cache_before if cache_before is not None else proof.shader_cache_names(ctx.state)
        )
    if client.steam_running(ctx, record):
        rung = None
    else:
        client.spawn_client(ctx, record, list(ladder[rung]))
    outcome = detect.follow(ctx, record, data, deadline=deadline)
    saved = client.record_attempt(ctx, saved, ladder, rung, outcome["outcome"], outcome["seconds"])
    client.record_cache(ctx, data, saved.get("d3dm_before"))
    info = {"state": outcome["outcome"], "rung": rung, "flags": ladder[rung] if rung is not None else None}
    info.update({k: outcome[k] for k in ("signin_window", "connection", "webhelper_launches", "seconds")})
    if outcome["outcome"] == "signin":
        raise GameportError(
            "NEEDS_STORE_SIGN_IN",
            "Steam is running and its sign-in window is open; sign in there yourself (gameport never "
            "sees what you type)",
            data=info,
        )
    if outcome["outcome"] == "signed-in":
        return {"message": "Steam is running and signed in", "next_step": None, **info}
    stopped = client.stop_client(ctx, record, data)
    reasons = {
        "crash-loop": "Steam's web helper crashed too often and stopped restarting",
        "timeout": f"no Steam sign-in window appeared within {int(deadline // 60)} minutes",
        "exited": "Steam exited without showing its sign-in window",
    }
    upcoming = (
        "every rung of the retry ladder has been tried"
        if saved.get("exhausted")
        else (f"the next start tries {_rung_text(ladder[saved['rung']])}")
    )
    raise GameportError(
        "STORE_BOOTSTRAP_FAILED",
        f"{reasons.get(outcome['outcome'], 'Steam did not start')}; {upcoming}",
        data={
            **info,
            "stopped": stopped,
            "next_rung": saved["rung"],
            "exhausted": bool(saved.get("exhausted")),
        },
    )


def install(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """store steam install: gate, bottle, installer, scoping, install, then the first start."""
    if args.silent and not args.accept_installer_eula:
        raise GameportError(
            "NEEDS_INSTALLER_EULA",
            "--silent skips Steam's installer window and its licence page, so it needs "
            "--accept-installer-eula",
            next_step={"command": "gameport store steam install"},
        )
    data = client.load_data()
    eid = store_engine(ctx)
    gate(eid, data)
    system.require(system.session(ctx.host), warn=True)
    notes: dict[str, Any] = {}
    with bottle.locked(ctx.state, BOTTLE, command="store steam install"):
        before = proof.shader_cache_names(ctx.state)
        summary = run_steps(ctx, OP_INSTALL, _steps(ctx, eid, data, bool(args.silent), notes))
        record = bottle.load(ctx.state, BOTTLE)
        result = launch(ctx, record, data, deadline=FIRST_RUN_DEADLINE, cache_before=before)
    return {**result, "engine": eid, "steps": summary["steps"], **notes}


def start(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """store steam start: follow a running client, or start it with the current ladder rung."""
    data = client.load_data()
    record = _bottle_record(ctx, data)
    gate(record["engine"], data)
    system.require(system.session(ctx.host), warn=True)
    with bottle.locked(ctx.state, BOTTLE, shared=True, command="store steam start"):
        return launch(ctx, record, data, deadline=START_DEADLINE)


def status(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """store steam status: one look at the bottle; 0 once signed in, 18 while the sign-in window is up."""
    data = client.load_data()
    record = _bottle_record(ctx, data)
    snap = detect.observe(ctx, record, data, detect.Titles(data))
    info = {k: snap[k] for k in ("state", "running", "connection", "signin_window", "visible_windows")}
    info["signed_in"] = snap["state"] == "signed-in"
    if snap["state"] == "signin":
        raise GameportError("NEEDS_STORE_SIGN_IN", "Steam's sign-in window is open", data=info)
    if snap["state"] == "signed-in":
        return {"message": "Steam is running and signed in", **info}
    if not snap["running"]:
        return {"message": "Steam is not running", "next_step": {"command": START}, **info}
    return {"message": f"Steam is starting ({snap['state']})", "next_step": {"command": STATUS}, **info}


def stop(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """store steam stop: steam.exe -shutdown while it runs, then wineserver -w, then -k after a timeout."""
    data = client.load_data()
    record = _bottle_record(ctx, data, installed=False)
    with bottle.locked(ctx.state, BOTTLE, shared=True, command="store steam stop"):
        result = client.stop_client(ctx, record, data)
    message = "Steam stopped" if result["was_running"] else "Steam was not running"
    return {"message": message + (" (wineserver -k after the timeout)" if result["forced"] else ""), **result}


def remove(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """store steam remove: the whole Steam bottle, after a typed confirmation (at a terminal, or
    --confirm store-steam)."""
    data = client.load_data()
    record = _bottle_record(ctx, data, installed=False)
    question = "This deletes the Steam bottle with every game installed in it and Steam's sign-in state."
    confirm = {"command": "gameport store steam remove --confirm store-steam"}
    if not ctx.ui.confirm_word(BOTTLE, question, confirmed=args.confirm, next_step=confirm):
        raise GameportError("NEEDS_CONFIRMATION", "the Steam bottle was not removed", next_step=confirm)
    with bottle.locked(ctx.state, BOTTLE, command="store steam remove"):
        stopped = client.stop_client(ctx, record, data)
        bottle.delete(ctx, BOTTLE, confirmed=True)
    return {"message": "the Steam bottle was removed", "removed": True, "stopped": stopped}
