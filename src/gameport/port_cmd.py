"""`gameport port [options] -- PATH` and `gameport port --resume ID` (DESIGN 5.2, 7.1-7.5, 13.2 step 3).

port inspects the path read-only and enforces the verdict before any bottle exists, shows the plan
(--plan-only stops there; without --yes a non-interactive run is PENDING, 3), then runs journaled steps: the
port record, the bottle, the copy (or the g: drive, or the installer), the baseline settings and the recipe.
Every step probes what is already done, so a rerun is a no-op and `--resume` continues where a run stopped.
The source is only ever read."""

from __future__ import annotations

import os
import types
from typing import Any

from gameport import (
    baseline,
    bottle,
    defaults,
    inspect,
    installer,
    installer_exe,
    layout,
    ledger,
    port_build,
    port_copy,
    port_plan,
    port_state,
    steps,
    winerun,
)
from gameport.errors import GameportError
from gameport.log import utc_iso
from gameport.steps import Step

RECIPE_HANDLER = "gameport.recipe:create_game"
LAUNCH_HANDLER = "gameport.launch:launch_game"
EULA_WORD = "accept"
IGNORED_ON_RESUME = (
    "name", "id", "folder", "installer", "in_place", "engine", "backend", "silent", "accept_installer_eula",
    "recipe", "allow_foreign_source", "verify_copy",
)  # fmt: skip


def _handler(target: str) -> Any:
    from gameport import cli

    return cli.load_handler(target)


def _op(record: dict[str, Any]) -> str:
    return f"port-{record['id']}"


def run(ctx: Any, args: Any) -> dict[str, Any]:
    plan = port_build.build(ctx, args)
    data = port_build.as_data(plan)
    raw = plan.record["source"]["path"]
    approve = {
        "text": "Approve the plan with --yes.",
        "command": port_build.rerun_command(args, raw, yes=True),
    }
    if args.plan_only:
        for line in data["lines"]:
            ctx.ui.out(line)
        report = steps.run_steps(ctx, _op(plan.record), _steps(ctx, plan.record), mode="dry_run")
        message = f"Plan for {plan.record['title']}: nothing was changed"
        return {**data, "steps": report["steps"], "message": message, "next_step": approve}
    if ctx.interactive:
        show = ctx.ui.info if ctx.json else ctx.ui.out
        for line in data["lines"]:
            show(line)
    window = types.SimpleNamespace(**{**vars(args), "silent": False})
    _accept_eula(ctx, plan.record, data, port_build.rerun_command(window, raw, yes=True))
    if not args.yes:
        if not ctx.interactive:
            message = "the plan needs your approval; nothing was changed"
            raise GameportError("PENDING", message, next_step=approve, data=data)
        if not ctx.ui.approve("Go ahead with this plan?"):
            raise GameportError("PENDING", "the plan was not approved; nothing was changed", data=data)
    return _execute(ctx, plan.record, args)


def _accept_eula(ctx: Any, record: dict[str, Any], data: dict[str, Any], window: str) -> None:
    """--silent skips the installer's licence page, so it needs the user's acceptance: --accept-installer-eula
    or `accept` typed at a terminal prompt (DESIGN 7.5, O2); otherwise NEEDS_INSTALLER_EULA (25). The next
    step's command is the window run: gameport never writes the licence flag for the user."""
    info = record.get("installer")
    if not info or info["run"] != "silent" or info.get("eula"):
        return
    text = "Use the installer's own window (drop --silent), or type --accept-installer-eula yourself."
    step = {"text": text, "command": window}
    if not ctx.interactive:
        message = (
            f"--silent hides the licence of {info['file']}; it needs your acceptance, so nothing changed"
        )
        raise GameportError("NEEDS_INSTALLER_EULA", message, next_step=step, data=data)
    question = (
        f"--silent skips the pages of {info['file']} where its licence is shown, and gameport has no copy of "
        "that text. Accept the installer's licence without reading it here?"
    )
    if not ctx.ui.confirm_word(EULA_WORD, question, error_name="NEEDS_INSTALLER_EULA", next_step=step):
        raise GameportError(
            "NEEDS_INSTALLER_EULA", "the installer's licence was not accepted", next_step=step
        )
    info["eula"] = {"via": "prompt", "at": utc_iso()}


def resume(ctx: Any, args: Any) -> dict[str, Any]:
    """Continue a port that stopped; --exe picks the main program while the port has not decided it yet."""
    record = port_state.require(ctx.state, args.resume)
    ignored = ["--" + name.replace("_", "-") for name in IGNORED_ON_RESUME if getattr(args, name, None)]
    if ignored:
        ctx.ui.warn(f"--resume keeps the options the port started with; ignored: {', '.join(ignored)}")
    if args.exe:
        _set_exe(record, args.exe)
    if args.timeout:
        record["timeout"] = int(args.timeout)
    if args.plan_only:
        report = steps.run_steps(ctx, _op(record), _steps(ctx, record), mode="dry_run")
        message = f"the port of {record['id']} would continue; nothing was changed"
        return {
            "id": record["id"],
            "steps": report["steps"],
            "pending": report["pending"],
            "message": message,
        }
    port_state.save(ctx.state, record)
    return _execute(ctx, record, args)


def _set_exe(record: dict[str, Any], exe: str) -> None:
    info = record.get("installer") or {}
    decided = record.get("exe") if record["mode"] != "installer" or info.get("state") == "done" else None
    if decided and decided != exe:
        message = f"the main program of {record['id']} is already {decided}; --exe cannot change it now"
        raise GameportError("USAGE", message)
    record["exe_wanted"] = exe


def _execute(ctx: Any, record: dict[str, Any], args: Any) -> dict[str, Any]:
    summary = steps.run_steps(ctx, _op(record), _steps(ctx, record))
    where = port_state.location(ctx.state, record["id"])
    made = record.get("recipe") or {}
    result = {key: record.get(key) for key in ("title", "bottle", "mode", "engine", "backend", "provisional")}
    result.update(
        id=record["id"],
        game=record["id"],
        auto_backend=record.get("auto_backend"),
        exe=where["exe"],
        exe_windows=where["exe_windows"],
        folder=where["folder"],
        recipe=made.get("recipe"),
        local=made.get("local"),
        steps=summary["steps"],
        message=f"{record['title']} is ported as {record['id']}",
        next_step={
            "text": "Launch it once in a window to check it.",
            "command": f"gameport game launch {record['id']} --test --diagnose",
        },
    )
    if ctx.interactive and not getattr(args, "no_launch", False):
        result["launch"] = _handler(LAUNCH_HANDLER)(ctx, record["id"], test=True)
    return result


def _recorded(state: Any, record: dict[str, Any]) -> bool:
    saved = port_state.load(state, record["id"])
    return saved is not None and port_state.same_port(saved, record)


def _step(name: str, plan: str, apply: Any, done: Any, *, verify: Any = None, **extra: Any) -> Step:
    return Step(name, plan=plan, apply=apply, probe=done, verify=verify or done, **extra)


def _steps(ctx: Any, record: dict[str, Any]) -> list[Step]:
    state, game_id = ctx.state, record["id"]
    exe = os.path.basename(record["exe"]) if record.get("exe") and record["mode"] != "installer" else None
    found = [
        _step(
            "record",
            f"record the port of {record['title']} as {game_id}",
            lambda: port_state.save(state, record),
            lambda: _recorded(state, record),
        ),
        bottle.create_step(ctx, game_id, engine_id=record["engine"], arch=record["arch"], exe=exe),
    ]
    where = port_state.windows_path(record["drive"], record["folder"])
    if record["mode"] == "copy":
        check = "file count, bytes and sha256" if record.get("verify_copy") else "file count and bytes"
        found.append(
            _step(
                "copy",
                f"clone the game into {where} and check its {check}",
                lambda: port_copy.copy_game(ctx, record),
                lambda: port_copy.copied(state, record),
                cleanup=lambda: port_copy.discard_partial(ctx, record),
                error="COPY_VERIFY_FAILED",
            )
        )
    elif record["mode"] == "in-place":
        found.append(
            _step(
                "in-place",
                f"map drive G: to {record['source']['folder']}; the game may write there",
                lambda: port_copy.link_in_place(ctx, record),
                lambda: port_copy.linked(state, record),
                error="WINE_FAILED",
            )
        )
    else:
        info = record["installer"]
        found += [
            _step(
                "stage-installer",
                f"clone {info['file']} and {len(info['parts'])} part(s) into the bottle",
                lambda: installer.stage(ctx, record),
                lambda: installer.staged(state, record),
                error="COPY_VERIFY_FAILED",
            ),
            _step(
                "install",
                f"run {info['file']} ({info['label']}, {info['run']}), then find the main program",
                lambda: _install(ctx, record),
                lambda: _installed(state, record),
                error="INSTALLER_FAILED",
            ),
        ]
    found += [
        _step(
            "baseline",
            "record the main program, the backend per engine and the port's settings",
            lambda: _baseline(ctx, record),
            lambda: _baselined(state, record),
            verify=lambda: _baseline_matches(state, record),
            error="WINE_FAILED",
        ),
        _step(
            "recipe",
            f"write games/{game_id}/recipe.json and local.json",
            lambda: _recipe(ctx, record),
            lambda: _has_recipe(state, record),
        ),
    ]
    return found


def _installed(state: Any, record: dict[str, Any]) -> bool:
    if (record.get("installer") or {}).get("state") != "done" or not record.get("exe"):
        return False
    return os.path.isfile(port_state.location(state, record["id"])["exe_unix"])


def _install(ctx: Any, record: dict[str, Any]) -> None:
    installer.run(ctx, record, installer_exe.listing(ctx.state.root, record["bottle"]))
    try:
        decided = installer_exe.decide(ctx, record, exe=record.get("exe_wanted"))
    except GameportError as err:
        if err.name == "INSTALLER_FAILED":
            record["installer"]["state"] = "failed"
            port_state.save(ctx.state, record)
        raise
    record.update(folder=decided["folder"], exe=decided["exe"], drive=port_state.GAME_DRIVE)
    _adopt_backend(ctx, record, decided["report"])
    installer.finish(ctx, record)


def _adopt_backend(ctx: Any, record: dict[str, Any], report: dict[str, Any]) -> None:
    """An installed game's engine, arch and backend per engine kind, from its inspection (DESIGN 8.3)."""
    wanted = types.SimpleNamespace(
        backend=None if record["backend"] == "auto" else record["backend"],
        engine=record["engine"] if record.get("engine_given") else None,
    )
    choice = port_plan.engine_choice(ctx, wanted, "folder", report)
    same_runtime = layout.split_engine_id(choice["engine"])[0] == layout.split_engine_id(record["engine"])[0]
    record.update(arch=choice["arch"], auto_backend=choice["auto_backend"], provisional=choice["provisional"])
    if same_runtime:
        record["engine"] = choice["engine"]
    record["args"] = record.get("args") or port_build.launch_args(report)
    port_state.save(ctx.state, record)


def _values(record: dict[str, Any]) -> dict[str, Any]:
    values = dict(record.get("settings") or {})
    if record["backend"] != "auto":
        values["backend"] = record["backend"]
    return values


def _settle(ctx: Any, record: dict[str, Any]) -> None:
    """Re-pin an installer's bottle to the engine and arch its installed game needs, as baseline lines; the
    runtime stays the same, so the prefix it booted stays valid."""
    state, bottle_id = ctx.state, record["bottle"]
    with bottle.locked(state, bottle_id, command="port baseline"):
        current = bottle.load(state, bottle_id)
        moved = {key: record[key] for key in ("engine", "arch") if current.get(key) != record[key]}
        if not moved:
            return
        bottle.require_ready(current)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, current)
        if "engine" in moved:
            bottle.require_engine(state, record["engine"])
            state.host.makedirs(os.path.dirname(layout.gst_registry(state.root, record["engine"])))
        bottle.save(state, {**current, **moved})
        for key, value in moved.items():
            before = current.get(key)
            ledger.append_baseline(state, bottle_id, key=key, before=before, after=value, reason="port")


def _baseline(ctx: Any, record: dict[str, Any]) -> None:
    _settle(ctx, record)
    exe = os.path.basename(record["exe"])
    auto = record["auto_backend"]
    baseline.apply_baseline(ctx, record["bottle"], _values(record), auto_backend=auto, exe=exe)
    current = bottle.load(ctx.state, record["bottle"])
    record["baseline"] = {**_bottle_identity(ctx.state, current), "at": utc_iso()}
    port_state.save(ctx.state, record)


def _bottle_identity(state: Any, current: dict[str, Any]) -> dict[str, Any]:
    """This bottle and not an earlier one with the same id: its creation time and its folder's inode."""
    try:
        inode = os.stat(layout.bottle_dir(state.root, current["id"])).st_ino
    except OSError:
        inode = None
    return {"bottle_created_at": current.get("created_at"), "bottle_inode": inode}


def _baselined(state: Any, record: dict[str, Any]) -> bool:
    """Done once applied to this bottle: what the user changes later (an engine switch, a kept setting) is
    theirs, and a rerun of port must not take it back. A bottle made again gets its baseline again."""
    current = bottle.try_load(state, record["bottle"]) if record.get("exe") else None
    if current is None or current["state"] != bottle.READY:
        return False
    applied = record.get("baseline") or {}
    identity = _bottle_identity(state, current)
    if identity["bottle_inode"] is not None and all(applied.get(k) == v for k, v in identity.items()):
        return True
    return _baseline_matches(state, record)


def _baseline_matches(state: Any, record: dict[str, Any]) -> bool:
    current = bottle.try_load(state, record["bottle"]) if record.get("exe") else None
    if current is None or current["state"] != bottle.READY:
        return False
    stored = current.get("settings") or {}
    expected = {
        "exe": os.path.basename(record["exe"]),
        "auto_backend": record.get("auto_backend"),
        "engine": record["engine"],
        "arch": record["arch"],
    }
    same = all(current.get(key) == value for key, value in expected.items())
    return same and all(stored.get(key) == value for key, value in _values(record).items())


def _has_recipe(state: Any, record: dict[str, Any]) -> bool:
    recipe = layout.game_recipe(state.root, record["id"])
    return os.path.isfile(recipe) and os.path.isfile(layout.game_local(state.root, record["id"]))


def _recipe(ctx: Any, record: dict[str, Any]) -> None:
    """recipe.create_game with the game folder's inspection as it runs here (the copy, the install, or the
    source in place); report["port"] says where the game lives. For an install the report's kind is
    "installer" with the installer that ran, and the recipe's install mode is copy: the installed game lives
    in the bottle like a copy."""
    state = ctx.state
    where = port_state.location(state, record["id"])
    options = {"root": state.root, "home": state.home, "default_engine": defaults.current(state)}
    report = inspect.inspect_folder(where["folder"], preselected=record["exe"], **options)
    info = record.get("installer") or {}
    ran = {key: info.get(key) for key in ("type", "label", "file", "parts", "run")} if info else None
    extra = {"kind": record["kind"], "title": record["title"], "provisional": record.get("provisional")}
    report["port"] = {**where, **extra, "installer": ran}
    installed = record["mode"] == "installer"
    if installed:
        report.update(kind="installer", installer=ran)
    made = _handler(RECIPE_HANDLER)(
        ctx,
        record["id"],
        title=record["title"],
        bottle_id=record["bottle"],
        source_path=record["source"]["path"] if installed else record["source"]["folder"],
        mode="copy" if installed else record["mode"],
        exe_relpath=record["exe"],
        args=list(record.get("args") or []),
        settings=_values(record),
        inspection=report,
        game_dir=where["windows_folder"],
    )
    record["recipe"] = {key: made.get(key) for key in ("recipe", "local")} if isinstance(made, dict) else {}
    port_state.save(state, record)
