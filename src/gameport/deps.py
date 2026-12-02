"""Common Windows dependencies (DESIGN 7.6, D16): `game deps ID list` and `game deps ID add VERB
[--accept-installer-eula]`, which game_cmd dispatches here. Only the verbs in data/deps.json are installed,
never DirectX setup, mf or mf-install. For vcrun2022 the game's own VC_redist installer comes first
(compat-38; /install /quiet /norestart, min-13), else `winetricks -q VERB` from homebrew/core, run with the
bottle's environment plus /opt/homebrew/bin on PATH and WINE naming the engine's wine (winetricks finds the
wineserver beside it). A verb whose data names a licence (Microsoft's, for corefonts, vcrun2022 and
d3dcompiler_47) is installed only after the user accepts it, by typing accept at the prompt or with
--accept-installer-eula (O2), else NEEDS_INSTALLER_EULA (25); the acceptance goes into state/licenses.json.
Each install takes a pre-deps snapshot of the prefix and is recorded in the ledger with "restore the
snapshot" as its undo; a failed one is rolled back, marked failed and reported as DEPENDENCY_FAILED (82)
with its log."""

from __future__ import annotations

import contextlib
import os
import re
from typing import Any

from gameport import (
    bottle,
    brew,
    changes,
    gptk_license,
    layout,
    ledger,
    port_state,
    rules,
    snapshots,
    winerun,
)
from gameport.errors import GameportError
from gameport.host import CP
from gameport.log import utc_iso

DATA = "deps.json"
WINETRICKS_TIMEOUT = 1800.0
REDIST_TIMEOUT = 900.0
SEARCH_DEPTH = 6
SEARCH_ENTRIES = 50_000
ACCEPT_WORD = "accept"
LICENSE_FLAG = "--accept-installer-eula"
LICENSE_KIND = "dependency-license"
LICENSE_KEYS = ("name", "url", "text")


def _data() -> dict[str, Any]:
    return rules.data_file(DATA)


def _spec(verb: str) -> dict[str, Any]:
    data = _data()
    for item in data["verbs"]:
        if item["verb"] == verb:
            return item
    allowed = [item["verb"] for item in data["verbs"]]
    never = next((item for item in data["never"] if item["name"] == verb.lower()), None)
    if never is not None:
        message = f"{verb} is never installed by gameport: {never['why']}"
    else:
        message = f"{verb!r} is not a dependency gameport installs; it installs {', '.join(allowed)}"
    step = {"command": "gameport game deps <id> list"}
    raise GameportError("USAGE", message, choices=allowed, next_step=step, data={"allowed": allowed})


def _patterns(redist_id: str) -> list[re.Pattern[str]]:
    item = next(i for i in rules.data_file("markers.json")["redists"] if i["id"] == redist_id)
    return [re.compile(rx, re.IGNORECASE) for rx in item["any"]]


def bundled(state: Any, game_id: str, spec: dict[str, Any], arch: str) -> str | None:
    """The game's own installer for this verb (vcrun2022: its VC_redist for the game's arch), or None. A
    bounded, read-only walk of the game's folder; links are never followed."""
    rule = spec.get("bundled")
    if not rule or port_state.load(state, game_id) is None:
        return None
    folder = port_state.location(state, game_id)["folder"]
    patterns, seen, found = _patterns(rule["redist"]), 0, []
    for dirpath, dirnames, filenames in os.walk(folder):
        depth = os.path.relpath(dirpath, folder).count(os.sep) + (dirpath != folder)
        if depth >= SEARCH_DEPTH:
            dirnames[:] = []
        for name in filenames:
            seen += 1
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, folder).replace(os.sep, "/")
            if any(p.search(rel) for p in patterns) and not os.path.islink(path):
                found.append(rel)
        if seen > SEARCH_ENTRIES:
            break
    wanted = rule["arch_names"].get(arch, "")
    matching = sorted(rel for rel in found if wanted and wanted in rel.rsplit("/", 1)[-1].lower())
    return os.path.join(folder, *matching[0].split("/")) if matching else None


def license_of(spec: dict[str, Any]) -> dict[str, Any] | None:
    """The licence a verb comes under ({name, url, text} as data/deps.json has them), or None."""
    found = spec.get("license")
    return {key: found.get(key) for key in LICENSE_KEYS} if isinstance(found, dict) else None


def readable(spec: dict[str, Any]) -> bool:
    """Whether the user can read the verb's terms before accepting them: data/deps.json gives a url or a text
    for them and does not mark them "readable": false, as it does for d3dcompiler_47, whose copy carries no
    licence text."""
    found = spec.get("license") or {}
    return bool(found.get("url") or found.get("text")) and found.get("readable") is not False


def _license_lines(spec: dict[str, Any], lic: dict[str, Any]) -> list[str]:
    lines = [f"{spec['label']} ({spec['verb']}) comes under {lic['name']}."]
    if lic.get("url"):
        lines.append(f"Its terms: {lic['url']}")
    if lic.get("text"):
        lines.append(f"Its text: {lic['text']}.")
    if readable(spec):
        return [*lines, "Installing it accepts that licence."]
    return [*lines, "There is no licence text to read; typing accept installs it anyway."]


def acceptance(
    ctx: Any, game_id: str, spec: dict[str, Any], *, flag: bool, own: str | None
) -> dict[str, Any] | None:
    """A verb under a licence needs the user's acceptance: --accept-installer-eula, or accept typed at a
    terminal prompt (O2); otherwise NEEDS_INSTALLER_EULA (25) before anything changes, naming the licence and
    the command that accepts it. The acceptance goes into state/licenses.json, like every licence the user
    accepts; the record (None for a verb without a licence) comes back."""
    lic = license_of(spec)
    if lic is None:
        return None
    verb = spec["verb"]
    prompt = f"type accept at the prompt of `gameport game deps {game_id} add {verb}` in Terminal"
    first = "Read the licence, then"
    if not readable(spec):
        first = "There is no licence text to read; to install it anyway,"
    step = {
        "text": f"{first} {prompt}, or add {LICENSE_FLAG} yourself.",
        "command": f"gameport game deps {game_id} add {verb} {LICENSE_FLAG}",
    }
    data = {"game": game_id, "verb": verb, "license": lic}
    if flag:
        via = "flag"
        ctx.ui.info(f"{lic['name']} is accepted with {LICENSE_FLAG}.")
    elif not ctx.ui.interactive:
        message = f"{spec['label']} comes under {lic['name']}; it needs your acceptance, so nothing changed"
        raise GameportError("NEEDS_INSTALLER_EULA", message, next_step=step, data=data)
    elif ctx.ui.confirm_word(
        ACCEPT_WORD, "\n".join(_license_lines(spec, lic)), error_name="NEEDS_INSTALLER_EULA", next_step=step
    ):
        via = "prompt"
    else:
        message = f"the licence of {spec['label']} was not accepted; nothing was installed"
        raise GameportError("NEEDS_INSTALLER_EULA", message, next_step=step, data=data)
    item = {
        "kind": LICENSE_KIND,
        "game": game_id,
        "verb": verb,
        "license": lic["name"],
        "url": lic.get("url"),
        "installer": os.path.basename(own) if own else None,
        "accepted_at": utc_iso(),
        "via": via,
    }
    path = layout.licenses_json(ctx.state.root)
    known = gptk_license.acceptances(ctx.state.root)
    ctx.host.write_json(path, {"schema": gptk_license.SCHEMA, "acceptances": [*known, item]})
    return item


def _status(state: Any, bottle_id: str, verb: str) -> str | None:
    entries = [
        e for e in ledger.changes(state, bottle_id) if e.get("kind") == "deps" and e.get("key") == verb
    ]
    return entries[-1]["result"] if entries else None


def list_deps(ctx: Any, game_id: str) -> dict[str, Any]:
    """`game deps ID list`: every allowed dependency, where it would come from and what happened to it."""
    state = ctx.state
    bottle_id = bottle.bottle_for_game(state, game_id)
    current = bottle.load(state, bottle_id)
    data = _data()
    rows = []
    for spec in data["verbs"]:
        own = bundled(state, game_id, spec, current.get("arch") or "x86_64")
        folder = port_state.location(state, game_id)["folder"] if own else None
        row = {key: spec[key] for key in ("verb", "label", "when")}
        row["license"] = license_of(spec)
        row["source"] = "bundled" if own else "winetricks"
        row["bundled"] = os.path.relpath(own, folder).replace(os.sep, "/") if own and folder else None
        row["status"] = _status(state, bottle_id, spec["verb"])
        rows.append(row)
    return {
        "game": game_id,
        "bottle": bottle_id,
        "verbs": rows,
        "never": [{"name": item["name"], "why": item["why"]} for item in data["never"]],
        "winetricks": brew.installed_version(ctx.host, data["winetricks"]["formula"]),
        "message": f"{len(rows)} dependencies can be added; `game undo` reverts each one",
    }


def _log(state: Any, bottle_id: str, verb: str) -> str:
    return layout.bottle_tool_dir(state.root, bottle_id, "logs", f"deps-{verb}.log")


def _write_log(state: Any, path: str, result: Any) -> None:
    state.host.makedirs(os.path.dirname(path))
    command = " ".join(result.argv)
    state.host.write_text(
        path, f"$ {command}\nrc {result.rc}\n--- stdout\n{result.stdout}\n--- stderr\n{result.stderr}\n"
    )


def _failed(verb: str, what: str, result: Any, log: str, game_id: str) -> GameportError:
    late = " (it did not finish in time)" if result.timed_out else ""
    return GameportError(
        "DEPENDENCY_FAILED",
        f"{what} for {verb} failed with exit code {result.rc}{late}",
        evidence=[*result.evidence(), f"log: {log}"],
        next_step={"text": "Read the log named above.", "command": f"gameport game deps {game_id} list"},
        data={"verb": verb, "log": log, "rc": result.rc},
    )


def _winetricks_found(ctx: Any) -> bool:
    return brew.installed_version(ctx.host, _data()["winetricks"]["formula"]) is not None


def _winetricks_ready(ctx: Any) -> None:
    if _winetricks_found(ctx):
        return
    if ctx.state.config().get("no_homebrew"):
        text = (
            "gameport was set up with --no-homebrew, which later runs keep, so winetricks is not available; "
            "run ./setup --with-homebrew."
        )
        step = {"text": text, "command": "./setup --with-homebrew"}
    else:
        step = {"text": "Run ./setup again; it installs winetricks from homebrew/core.", "command": "./setup"}
    raise GameportError("HOMEBREW_FAILED", "winetricks is not installed", next_step=step)


def _run_bundled(ctx: Any, bottle_id: str, current: dict[str, Any], source: str, spec: dict[str, Any]) -> Any:
    """Clone the game's own installer into the bottle, run it with its quiet switches, remove the clone."""
    state, host = ctx.state, ctx.host
    name = os.path.basename(source)
    folder = layout.bottle_tool_dir(state.root, bottle_id, "installers", "deps")
    target = os.path.join(folder, name)
    host.makedirs(folder)
    host.remove(target)
    copied = host.run([CP, "-c", source, target], host.system_env(), writes=[target])
    if not copied.ok:
        return copied
    program = f"{layout.WIN_INSTALLERS}\\deps\\{name}"
    result = winerun.run_program(state, current, program, spec["bundled"]["args"], timeout=REDIST_TIMEOUT)
    host.remove(target)
    return result


def _run_winetricks(ctx: Any, bottle_id: str, current: dict[str, Any], verb: str) -> Any:
    state, data = ctx.state, _data()["winetricks"]
    environment = winerun.env(state, current, extra={"WINE": winerun.wine(state, current)}, winetricks=True)
    argv = [data["program"], *data["args"], verb]
    cache = layout.bottle_xdg(state.root, bottle_id, "cache")
    return ctx.host.run(argv, environment, cwd=cache, timeout=WINETRICKS_TIMEOUT)


def _install(
    ctx: Any, game_id: str, bottle_id: str, current: dict[str, Any], spec: dict[str, Any], own: str | None
) -> tuple[str, str]:
    """(source, log): the game's own installer first; winetricks when there is none or it failed."""
    verb, state = spec["verb"], ctx.state
    log = _log(state, bottle_id, verb)
    if own is not None:
        result = _run_bundled(ctx, bottle_id, current, own, spec)
        _write_log(state, log, result)
        if result.ok:
            return "bundled", log
        if not _winetricks_found(ctx):
            raise _failed(verb, f"the game's own {os.path.basename(own)}", result, log, game_id)
        ctx.ui.warn(f"the game's own {os.path.basename(own)} failed (rc {result.rc}); trying winetricks")
    result = _run_winetricks(ctx, bottle_id, current, verb)
    _write_log(state, log, result)
    if not result.ok:
        raise _failed(verb, "winetricks", result, log, game_id)
    return "winetricks", log


def _roll_back(
    ctx: Any,
    game_id: str,
    bottle_id: str,
    current: dict[str, Any],
    snap: str,
    change: dict,
    err: GameportError,
) -> None:
    """Put the pre-deps prefix back and mark the change failed; if that fails, the change stays pending and
    `game undo` restores the snapshot. The error then says which of the two happened."""
    state = ctx.state
    reason = f"{err.name}: {err.message}"
    with contextlib.suppress(Exception):
        winerun.stop_server(state, current)
        keep = snapshots.new_name(state.root, bottle_id, "failed-deps")
        snapshots.restore(state, bottle_id, snap, current, keep_current_as=keep)
        ledger.append_verdict(state, bottle_id, change["seq"], ledger.FAILED, reason)
        err.data["restored"] = snap
    if err.data.get("restored") == snap:
        err.message += "; the bottle is back as it was"
        return
    err.message += "; putting the bottle back failed, so the change waits for `game undo`"
    err.next_step = {
        "text": "Undo the change: it restores the snapshot taken before the install.",
        "command": f"gameport game undo {game_id}",
    }


def add_dep(ctx: Any, game_id: str, verb: str, *, accept_license: bool = False) -> dict[str, Any]:
    """`game deps ID add VERB [--accept-installer-eula]`: one recorded change, refused while the game runs
    (92) or while another change waits for its verdict (94); a verb under a licence first needs the user's
    acceptance (accept_license is the flag), else NEEDS_INSTALLER_EULA (25) with nothing changed."""
    spec = _spec(verb)
    state = ctx.state
    bottle_id = bottle.bottle_for_game(state, game_id)
    with bottle.locked(state, bottle_id, command="game deps"):
        current = bottle.load(state, bottle_id)
        bottle.require_ready(current)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, current)
        own = bundled(state, game_id, spec, current.get("arch") or "x86_64")
        if own is None:
            _winetricks_ready(ctx)
        accepted = acceptance(ctx, game_id, spec, flag=accept_license, own=own)
        snap = changes.snapshot(ctx, bottle_id, "pre-deps")["snapshot"]
        undo = [{"op": "snapshot", "name": snap}]
        entry = {"kind": "deps", "key": verb, "before": None, "after": "installed", "undo": undo}
        with changes.recorded(ctx, bottle_id, reason=spec["when"], **entry) as change:
            try:
                source, log = _install(ctx, game_id, bottle_id, current, spec, own)
                winerun.wait_idle(state, current)
            except GameportError as err:
                _roll_back(ctx, game_id, bottle_id, current, snap, change, err)
                raise
    origin = "the game" if source == "bundled" else "winetricks"
    return {
        "game": game_id,
        "bottle": bottle_id,
        "verb": verb,
        "source": source,
        "change": change["seq"],
        "snapshot": snap,
        "result": ledger.PENDING,
        "license": accepted,
        "log": log,
        "message": f"{spec['label']} is installed (from {origin}); launch the game to try it",
        "next_step": {
            "text": f"Launch the game, then keep it with `gameport game confirm {game_id} --main-menu yes` "
            "(or `no`), or `--keep` when it is not about the main menu; or undo it with "
            f"`gameport game undo {game_id}`.",
            "command": f"gameport game launch {game_id}",
        },
    }
