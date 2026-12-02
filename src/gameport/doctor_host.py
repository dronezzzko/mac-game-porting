"""doctor's checks of the Mac itself (DESIGN 5.6): macOS, the CPU, the account, memory, the desktop session
and free space; the root (DESIGN 4.1) and its layout; the repository path (R-HEALTH-03); the Command Line
Tools with python3 and clang; Rosetta 2 and a macOS upgrade since setup last looked (plat-16); Homebrew and
the formulae gameport recorded; and the privacy state, which is information only (plat-38)."""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import brew, download, layout, pins, rosetta, runtime, system
from gameport import state as state_mod
from gameport.errors import GameportError
from gameport.log import redact
from gameport.system import make_check

SHELL_SPECIAL = set(" \t\n'\"\\$`!*?[]{}()<>|&;#~%")
SETUP_STEP = {"text": "Run ./setup in the gameport folder.", "command": "./setup"}


def info_warning(check_id: str, message: str, step: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """A warning that names no exit code: shown with its next step, never a reason to fail (even --strict)."""
    item = make_check(check_id, "warn", message=message, **fields)
    item["next_step"] = {"text": None, "command": None, "url": None, **step}
    return item


def pending_bytes(root: str) -> int:
    """Space setup still needs for the pinned default runtime: its archive (unless cached) and extraction."""
    row = pins.default_runtime()
    if runtime.is_installed(root, row):
        return 0
    need = pins.extracted_bytes(row)
    if not os.path.isfile(download.cached_path(root, row["sha256"])):
        need += int(row["size"])
    return need


def host(scope: Any) -> list[dict[str, Any]]:
    h, root = scope.ctx.host, scope.ctx.state.root
    checks = [system.macos(h), system.arch(h), system.account(h), system.memory(h), system.session(h)]
    try:
        need = pending_bytes(root)
    except GameportError:
        need = 0
    return [*checks, system.disk(h, root, need)]


def _root_fs(ctx: Any) -> dict[str, Any]:
    shown = redact(ctx.root, ctx.home)
    try:
        volume = state_mod.check_root_suitable(ctx.host, ctx.root, ctx.home, ctx.repo)
    except GameportError as err:
        return make_check(
            "root.fs",
            "fail",
            source="diskutil info",
            name=err.name,
            message=err.message,
            evidence=err.evidence,
            path=shown,
        )
    return make_check(
        "root.fs",
        "ok",
        version=volume["filesystem_name"],
        source="diskutil info",
        path=shown,
        mount_point=volume["mount_point"],
    )


def _root_layout(ctx: Any) -> dict[str, Any]:
    state, shown = ctx.state, redact(ctx.root, ctx.home)
    try:
        version = state.layout_version()
        if version is None:
            return make_check(
                "root.layout",
                "fail",
                source="layout.json",
                name="NOT_FOUND",
                message=f"gameport is not set up in {shown} yet",
                next_step=SETUP_STEP,
            )
        state.check_layout()
        state.manifest()
        state.config()
    except GameportError as err:
        return make_check(
            "root.layout",
            "fail",
            source="layout.json",
            name=err.name,
            message=err.message,
            evidence=err.evidence,
        )
    return make_check("root.layout", "ok", version=f"layout {version}", source="layout.json", path=shown)


def _repo_path(ctx: Any) -> dict[str, Any]:
    shown = redact(ctx.repo, ctx.home)
    if not SHELL_SPECIAL & set(ctx.repo):
        return make_check("repo.path", "ok", source="the gameport folder", path=shown)
    message = (
        f"the gameport folder's path ({shown}) holds spaces or characters a shell treats specially, so "
        "Claude Code's permission rules for the skills may not match it"
    )
    step = {"text": "If a skill keeps asking for permission, move the gameport folder to a plain path."}
    return info_warning("repo.path", message, step, source="the gameport folder", path=shown)


def root(scope: Any) -> list[dict[str, Any]]:
    return [_root_fs(scope.ctx), _root_layout(scope.ctx), _repo_path(scope.ctx)]


def _previous_host(root_dir: str) -> dict[str, Any] | None:
    try:
        with open(layout.host_json(root_dir), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def tools(scope: Any) -> list[dict[str, Any]]:
    ctx = scope.ctx
    h = ctx.host
    clt = system.clt(h)
    rosetta_check = system.rosetta(h)
    macos = scope.results.get("host.macos") or system.macos(h)
    upgrade = rosetta.upgrade(_previous_host(ctx.state.root), macos, rosetta_check)
    return [clt, system.python(h, clt, ctx.environ), system.clang(h, clt), rosetta_check, upgrade]


def _formula(scope: Any, formula: str, opted_out: bool) -> dict[str, Any]:
    h = scope.ctx.host
    entry = scope.ctx.state.manifest().find(f"brew:{formula}")
    if entry is not None:
        return brew.drift(h, entry)
    if opted_out:
        message = (
            f"{formula} is not installed: gameport was set up with --no-homebrew, so `game deps` cannot add "
            "Windows dependencies"
        )
        step = f"Run ./setup --with-homebrew to install {formula}; a plain ./setup keeps --no-homebrew."
        return make_check(
            formula, "warn", source=brew.CORE_TAP, name="HOMEBREW_FAILED", message=message, next_step=step
        )
    step = {"text": f"Run ./setup; it installs {formula} with Homebrew.", "command": "./setup"}
    return make_check(
        formula,
        "fail",
        source=brew.CORE_TAP,
        name="HOMEBREW_FAILED",
        message=f"{formula} is not installed",
        next_step=step,
    )


def homebrew(scope: Any) -> list[dict[str, Any]]:
    opted_out = bool(scope.ctx.state.config().get("no_homebrew"))
    found = [brew.detect(scope.ctx.host, opted_out=opted_out)]
    return found + [_formula(scope, formula, opted_out) for formula in brew.FORMULAE]


def privacy(scope: Any) -> list[dict[str, Any]]:
    return [system.privacy(scope.ctx.host)]
