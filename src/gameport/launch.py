"""Starting and stopping a game (DESIGN.md sections 10.2 and 11.1).

launch_game() runs the preflight, starts the game with Host.spawn in its own session from its working folder,
and writes a per-launch log folder. Then, by mode:
- plain (`game launch ID`): returns after a short check that the game did not stop at once;
- --test / --diagnose: watches the bottle until the game's window is up (and, with --diagnose, captures
  windows, processes and vmmap at t+30 s and t+90 s), takes the D3DMetal proof (proof.game_verdict: D3DMetal
  mapped in the game, with the adapter in its engine log as evidence), and returns while the game keeps
  running: NEEDS_VISUAL_CHECK (23) when every automatic check passed, LAUNCH_FAILED (83) when it exited early
  or showed no window by the deadline, RENDER_UNPROVEN (84) when D3DMetal is required but no D3DMetal image
  is mapped in a process running the game, or its engine log names another adapter;
- --from-launcher: waits until the game and the bottle's wineserver are gone, then alerts when it ran less
  than 30 s or a failure signature matched. The D3DMetal shader-cache folder is listed before each launch, and
  a new entry named after the game's program is recorded as the game's when the launch, `game stop` or the
  next launch looks again; any other new entry is left alone, since another Wine wrapper may have made it
  (D-36). stop_game() sends
  WM_CLOSE (`wine taskkill /im <exe>`; the game quit in 1 s, spike-128) and ends the wineserver only after a
  timeout."""

from __future__ import annotations

import os
from typing import Any

from gameport import alerts, bottle, gameloc, launch_prep, layout, peers, recipe, runlogs, signatures, winerun
from gameport.errors import GameportError
from gameport.launch_watch import Session, capture, visible, watch
from gameport.launch_watch import now as _now
from gameport.launch_watch import sleep as _pause
from gameport.launch_watch import syslog as _syslog
from gameport.log import redact, utc_iso

DEADLINE_SECONDS = 180.0
GRACE_SECONDS = 5.0
SHORT_RUN_SECONDS = 30.0
STOP_TIMEOUT = 30.0
IDLE_WAIT = 30.0
STDERR, STDOUT = "wine.log", "stdout.log"
PROOF_KEYS = (
    "proven", "level", "images", "adapter", "adapter_name", "device_id", "signals", "d3dmetal_images",
    "reasons",
)  # fmt: skip


def _summary(session: Session) -> dict[str, Any]:
    proof = session.proof or {}
    run = redact(session.plan.run, session.ctx.home)
    return {
        "game": session.game_id,
        "bottle": session.record["id"],
        "run": run,
        "pid": session.process.pid,
        "running": session.process.poll() is None,
        "window": session.facts.get("window"),
        "proof": {k: proof.get(k) for k in PROOF_KEYS} if proof else None,
        "signatures": session.facts.get("signatures", []),
        "notices": session.facts.get("notices", []),
    }


def _finish(session: Session, before: list[str], *, watched: bool = True) -> None:
    """Save the run's end. A run that never watched for the window (the launcher's) records no window
    verdict, so neither diagnose nor `game confirm` reads one into it."""
    window = None
    if watched:
        window = {"seen": True, **session.window} if session.window else {"seen": False}
    new = runlogs.record_new_cache(
        session.ctx.state, session.game_id, before, only=session.plan.location.exe_name
    )
    session.save(
        window=window,
        proof=session.proof,
        observed_s=round(session.elapsed(), 1),
        alive_at_end=session.process.poll() is None,
        d3dm_new=new,
    )
    session.save(signatures=signatures.failures(session.plan.run, session.ctx.home))


def _diagnose_step(game_id: str) -> dict[str, str]:
    """The next step of a failed launch, with the game's own id (exit-codes.json says `<id>`)."""
    command = f"gameport game diagnose {game_id}"
    return {"text": f"Run `{command}`.", "command": command}


def _verdict(session: Session) -> GameportError:
    data = _summary(session)
    title, game_id = session.title, session.game_id
    end = session.facts.get("exit")
    matched = ", ".join(data["signatures"]) or "no known failure signature"
    step = _diagnose_step(game_id)
    if end:
        return GameportError(
            "LAUNCH_FAILED",
            f"{title} exited after {end['after_s']:.0f} s (code {end['rc']}); {matched}",
            next_step=step,
            data=data,
        )
    if session.window is None:
        return GameportError(
            "LAUNCH_FAILED",
            f"{title} showed no window within {session.elapsed():.0f} s and is still running ({matched}); "
            f"`gameport game stop {game_id}` ends it",
            next_step=step,
            data=data,
        )
    if session.plan.requires_d3dmetal and not (session.proof or {}).get("proven"):
        reasons = "; ".join((session.proof or {}).get("reasons") or ["no proof was taken"])
        return GameportError(
            "RENDER_UNPROVEN",
            f"{title} is running, but D3DMetal is not proven: {reasons}",
            next_step=step,
            data=data,
        )
    return GameportError(
        "NEEDS_VISUAL_CHECK",
        f"{title} is running and its window is up; only you can tell whether the main menu is on screen",
        next_step={"command": f"gameport game confirm {game_id} --main-menu yes"},
        data=data,
    )


def _plain(session: Session) -> dict[str, Any]:
    while session.elapsed() < GRACE_SECONDS and session.process.poll() is None:
        _pause(1.0)
    rc = session.process.poll()
    if rc is not None and (rc != 0 or not winerun.is_busy(session.ctx.state, session.record)):
        session.save(exit={"rc": rc, "after_s": round(session.elapsed(), 1)})
        session.save(signatures=signatures.failures(session.plan.run, session.ctx.home))
        raise _verdict(session)
    return {
        **_summary(session),
        "message": f"{session.title} is starting",
        "next_step": {
            "text": f"Quit the game when you are done, or run `gameport game stop {session.game_id}`."
        },
    }


def _until_exit(session: Session, before: list[str]) -> dict[str, Any]:
    """--from-launcher: wait for the game and its bottle, then alert on a short run or a failure signature."""
    rc = session.process.wait()
    while True:
        try:
            winerun.wait_idle(session.ctx.state, session.record, timeout=IDLE_WAIT)
            break
        except GameportError as err:
            if err.name != "TIMEOUT" or not visible(peers.windows(session.ctx, session.record["id"])):
                break
    seconds = session.elapsed()
    session.facts["exit"] = {"rc": rc, "after_s": round(seconds, 1)}
    _finish(session, before, watched=False)
    found = session.facts.get("signatures") or []
    if seconds >= SHORT_RUN_SECONDS and not found:
        return {**_summary(session), "message": f"{session.title} ran for {seconds:.0f} s and quit"}
    text = alerts.SHORT_RUN_TEXT.format(title=session.title, seconds=int(seconds))
    if found:
        text += " The log matches: " + ", ".join(found) + "."
    alerts.show(
        session.ctx,
        title=session.title,
        message=text + " Copy Help Command asks Claude Code to look into it.",
        log_dir=session.plan.run,
        game_id=session.game_id,
    )
    err = _verdict(session)
    err.data["alerted"] = True
    raise err


def _spawn(session: Session) -> None:
    host, plan = session.ctx.host, session.plan
    try:
        session.process = host.spawn(
            plan.argv,
            plan.env,
            plan.cwd,
            stdout_path=os.path.join(plan.run, STDOUT),
            stderr_path=os.path.join(plan.run, STDERR),
        )
    except OSError as exc:
        host.append_text(os.path.join(plan.run, STDERR), f"gameport could not start wine: {exc}\n")
        session.save(exit={"rc": None, "after_s": 0.0}, spawn_error=str(exc))
        raise GameportError(
            "LAUNCH_FAILED",
            f"wine could not be started: {exc}",
            next_step=_diagnose_step(session.game_id),
            data=_summary_safe(session),
        ) from exc
    session.started = _now()
    session.save(pid=session.process.pid, started_at=utc_iso())


def _summary_safe(session: Session) -> dict[str, Any]:
    return {"game": session.game_id, "run": redact(session.plan.run, session.ctx.home)}


def _mode(test: bool, diagnose: bool, from_launcher: bool) -> str:
    return "launcher" if from_launcher else "diagnose" if diagnose else "test" if test else "plain"


def launch_game(
    ctx: Any,
    game_id: str,
    *,
    test: bool = False,
    diagnose: bool = False,
    timeout: float | None = None,
    from_launcher: bool = False,
    game_args: Any = (),
) -> dict[str, Any]:
    """Preflight, start and (by mode) watch the game; see the module docstring for what each mode returns."""
    state = ctx.state
    title, bottle_id, run_dir = game_id, None, None
    try:
        bottle_id = bottle.bottle_for_game(state, game_id)
        doc = recipe.try_load(state.root, game_id) or {}
        title = str(doc.get("title") or game_id)
        with bottle.locked(state, bottle_id, shared=True, command="game launch"):
            record = bottle.load(state, bottle_id)
            exe = (doc.get("launch") or {}).get("exe")
            location = gameloc.locate(state.root, game_id, record, recipe.local(state.root, game_id), exe)
            kept = runlogs.stamps(state.root, bottle_id)
            previous = runlogs.read(runlogs.run_dir(state.root, bottle_id, kept[0])) if kept else {}
            runlogs.record_new_cache(state, game_id, previous.get("d3dm_before"), only=location.exe_name)
            pre = launch_prep.preflight(ctx, record, doc, previous)
            stamp, run_dir = runlogs.create(state, bottle_id)
            plan = launch_prep.command(
                ctx,
                record,
                doc,
                location,
                stamp=stamp,
                run=run_dir,
                diagnose=diagnose,
                game_args=list(game_args),
            )
            session = Session(ctx, game_id, title, record, plan)
            if plan.game_log:
                session.facts["game_log"] = runlogs.link_game_log(
                    state, bottle_id, stamp, run_dir, plan.game_log
                )
            before = runlogs.cache_listing(state)
            session.save(
                game=game_id,
                bottle=bottle_id,
                run=stamp,
                mode=_mode(test, diagnose, from_launcher),
                diagnose=diagnose,
                argv=plan.argv,
                d3dm_before=before,
                **pre,
            )
            _spawn(session)
            if from_launcher:
                return _until_exit(session, before)
            if not (test or diagnose):
                return _plain(session)
            watch(session, deadline=float(timeout or DEADLINE_SECONDS), diagnose=diagnose)
            if (
                session.window is not None
                and not session.proof_after_window
                and session.process.poll() is None
            ):
                capture(session, f"window at t+{session.window['first_s']:.0f} s")
            if diagnose:
                _syslog(session)
            _finish(session, before)
            raise _verdict(session)
    except GameportError as err:
        if from_launcher:
            folder = run_dir or (layout.bottle_logs(state.root, bottle_id) if bottle_id else None)
            alerts.failure(ctx, err, title=title, game_id=game_id, log_dir=folder)
        raise


def stop_game(ctx: Any, game_id: str, *, force: bool = False) -> dict[str, Any]:
    """`game stop ID`: WM_CLOSE first (wine taskkill /im <exe>), wineserver -k after STOP_TIMEOUT or with
    --force; BOTTLE_BUSY (92) when the bottle still runs afterwards."""
    state = ctx.state
    bottle_id = bottle.bottle_for_game(state, game_id)
    record = bottle.load(state, bottle_id)
    doc = recipe.try_load(state.root, game_id) or {}
    if not winerun.is_busy(state, record):
        return {"game": game_id, "running": False, "stopped": False, "message": f"{game_id} is not running"}
    how = "killed"
    if not force:
        location = gameloc.locate(
            state.root,
            game_id,
            record,
            recipe.local(state.root, game_id),
            (doc.get("launch") or {}).get("exe"),
        )
        winerun.run_program(state, record, "taskkill", ["/im", location.exe_name], timeout=STOP_TIMEOUT)
        try:
            winerun.wait_idle(state, record, timeout=STOP_TIMEOUT)
            how = "closed"
        except GameportError as err:
            if err.name != "TIMEOUT":
                raise
    if how == "killed":
        winerun.stop_server(state, record)
    if winerun.is_busy(state, record):
        raise GameportError(
            "BOTTLE_BUSY",
            f"the bottle {bottle_id} still runs after wineserver -k",
            next_step={"text": "Quit the game from its own menu, or restart the Mac if it is stuck."},
        )
    kept = runlogs.stamps(state.root, bottle_id)
    if kept:
        folder = runlogs.run_dir(state.root, bottle_id, kept[0])
        launch = runlogs.read(folder)
        new = []
        if launch.get("exe"):
            new = runlogs.record_new_cache(state, game_id, launch.get("d3dm_before"), only=launch["exe"])
        runlogs.update(state, folder, stopped={"how": how, "at": utc_iso()}, d3dm_new=new)
    verb = "closed (WM_CLOSE)" if how == "closed" else "stopped (wineserver -k)"
    return {"game": game_id, "running": False, "stopped": True, "how": how, "message": f"{game_id} {verb}"}
