"""`gameport setup` (DESIGN 5.5 stage 1; `./setup` runs it as `setup --stage1` once stage 0 is done, and it
runs the same way without --stage1): root, stage-0 records, brew-tools, runtime, helpers, gptk, warm-up,
selftest and default, each a journaled step under the global lock, then a doctor summary.

Exit status: 0 when everything is done (also with --no-gptk, which config.json records for later runs, as it
records --no-homebrew; Stage1 reads both back); NEEDS_GPTK_IMAGE
(13) when only the GPTK image is missing, after every other step finished; SELFTEST_FAILED (85) when a
self-test failed, the engine staying unproven and not the default. A --gptk PATH that names no GPTK image
stops a real run before its first step with the code the gptk step would end with, such as 30 or 54.
--dry-run shows every step's plan and changes nothing, even while stage 0 still has Rosetta or Homebrew to
install (R-BOOT-05); --check exits PENDING (3) while a step would run. A second run skips every step and
leaves the manifest unchanged (R-BOOT-04).
"""

from __future__ import annotations

import argparse
import os
from typing import Any

from gameport import defaults, doctor, gptk_find, setup_engines
from gameport import state as state_mod
from gameport.errors import GameportError
from gameport.log import redact
from gameport.setup_engines import EngineSteps
from gameport.setup_steps import Stage1
from gameport.steps import run_steps

OP_ID = "setup"
CHECK_NEXT = {"text": "Run ./setup in the gameport folder to do these steps.", "command": "./setup"}


def mode_of(args: argparse.Namespace) -> str:
    return "check" if args.check else "dry_run" if args.dry_run else "apply"


def _one_root(ctx: Any, args: argparse.Namespace) -> None:
    """The global --root and setup's own --root must not name two folders."""
    if not (args.setup_root and getattr(args, "root", None)):
        return
    own = os.path.abspath(state_mod.expand_home(args.setup_root, ctx.home))
    if os.path.realpath(own) != os.path.realpath(ctx.root):
        raise GameportError(
            "USAGE",
            "the global --root and setup's --root name different folders; give one of them",
            next_step={"command": "gameport setup --help"},
        )


def _default_link_free(ctx: Any) -> None:
    """setup --root DIR links the default root path to DIR: refused (94) while that path is something else."""
    default = state_mod.default_root(ctx.home)
    if os.path.realpath(default) == os.path.realpath(ctx.root):
        return
    shown = redact(default, ctx.home)
    if os.path.islink(default):
        message = f"{shown} already points at another gameport root"
    elif os.path.lexists(default):
        message = f"a gameport root already exists at {shown}"
    else:
        return
    raise GameportError(
        "CONFLICT",
        message,
        next_step="Uninstall that one first (gameport uninstall), or run setup without --root.",
        evidence=[f"{shown} -> {redact(os.path.realpath(default), ctx.home)}"],
    )


def doctor_summary(ctx: Any) -> dict[str, Any]:
    checks = doctor.collect(ctx)
    failing = doctor.first_failure(checks)
    lead = None
    if failing is not None:
        lead = {k: failing.get(k) for k in ("id", "status", "name", "message", "next_step")}
    return {"summary": doctor.counts(checks), "first_failure": lead}


def summary(ctx: Any, stage: Stage1, engines: EngineSteps, result: dict[str, Any]) -> dict[str, Any]:
    root = ctx.state.root
    return {
        "root": redact(root, ctx.home),
        "mode": result["mode"],
        "steps": result["steps"],
        "pending": result.get("pending", []),
        "runtime": stage.runtime_id,
        "engines": {eid: "pass" if engines.proven(eid) else "unproven" for eid in engines.targets()},
        "default_engine": defaults.current(ctx.state),
        "gptk": engines.status_now(),
        "warnings": engines.warnings,
        "provisional_games": engines.provisional,
    }


def absent(engines: EngineSteps) -> bool:
    """No GPTK build, and no --no-gptk given now or recorded earlier (Stage1.no_gptk)."""
    status = engines.status_now() or {}
    return not engines.stage.no_gptk and status.get("status") == setup_engines.ABSENT


def no_image(data: dict[str, Any]) -> GameportError:
    """NEEDS_GPTK_IMAGE (13) with Apple's page, its button and the sign-in note (DESIGN 6.6)."""
    found = gptk_find.no_image()
    step = {
        "text": f'Sign in on Apple\'s Game Porting Toolkit page, click "{found.data["button"]}", then run '
        "./setup again (or gameport gptk import <dmg>).",
        "command": "./setup",
        "url": found.data["page"],
    }
    message = f"setup finished every other step, but {found.message}"
    return GameportError(found.name, message, next_step=step, data={**found.data, **data})


def _message(stage: Stage1, data: dict[str, Any]) -> str:
    default = data["default_engine"]
    if default is None:
        text = "gameport is set up, but no engine has passed its self-test yet, so new games have no default"
    else:
        text = f"gameport is set up: new games use {default}"
    if stage.no_gptk:
        text += "; GPTK was left out (--no-gptk), so games use DXVK and vkd3d"
    return text + "."


def _print_doctor(ctx: Any, report: dict[str, Any]) -> None:
    counts, lead = report["summary"], report["first_failure"]
    ctx.ui.out(f"doctor: {counts['ok']} ok, {counts['warn']} warning(s), {counts['fail']} failed")
    if lead is not None:
        step = lead.get("next_step") or {}
        ctx.ui.out(f"  first failing check: {lead['id']}: {lead.get('message')}")
        if step.get("command") or step.get("text"):
            ctx.ui.out(f"  next: {step.get('command') or step.get('text')}")


def finish(ctx: Any, args: argparse.Namespace, stage: Stage1, engines: EngineSteps, result: dict) -> dict:
    data = summary(ctx, stage, engines, result)
    mode = result["mode"]
    if mode == "check":
        if absent(engines):
            raise no_image(data)
        return {**data, "message": "Nothing to do: every setup step is done."}
    if mode == "dry_run":
        pending, stop = data["pending"], engines.given_image_error()
        text = f"setup would run: {', '.join(pending)}" if pending else "setup has nothing to do"
        if stop is not None:
            text = f"setup would stop with {stop.code} before its first step: {stop.message}"
        return {**data, "message": f"{text}. This was a dry run; nothing was changed."}
    data["doctor"] = doctor_summary(ctx)
    _print_doctor(ctx, data["doctor"])
    failed = [] if args.skip_selftest else engines.failed()
    if failed:
        raise GameportError(
            "SELFTEST_FAILED",
            f"the self-test failed on {', '.join(failed)}: it stays unproven and is not made the default",
            next_step={"command": f"gameport selftest all --engine {failed[0]} --keep-bottle"},
            data=data,
        )
    if absent(engines):
        raise no_image(data)
    return {**data, "message": _message(stage, data)}


def run(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    mode = mode_of(args)
    _one_root(ctx, args)
    state_mod.check_root_suitable(ctx.host, ctx.root, ctx.home, ctx.repo)
    if args.setup_root:
        _default_link_free(ctx)
    stage = Stage1(ctx, args)
    engines = EngineSteps(stage)
    if mode == "apply":
        engines.gptk_preflight()
    with ctx.state.global_lock(ctx.command):
        try:
            result = run_steps(ctx, OP_ID, stage.base_steps() + engines.engine_steps(), mode)
        except GameportError as err:
            if err.name == "PENDING":
                err.next_step = CHECK_NEXT
            raise
        return finish(ctx, args, stage, engines, result)
