"""The Windows test programs and the launcher binary (DESIGN.md 3.1, 14.5): where the built files are, copying
them into a bottle's C:\\gameport\\bin, and gp-winlist's window list (stores-45, spike-127, spike-148).

The build itself is in helpers_build.py; ensure_built, helper_path and launcher_binary are re-exported here.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from typing import Any

from gameport import bottle, checks, filetree, helpers_build, layout, winerun
from gameport.checks import Check
from gameport.errors import GameportError

NAMES = helpers_build.NAMES
WINLIST = "gp-winlist"
WINLIST_TIMEOUT = 60.0
_WINDOW = re.compile(
    r"^window pid=(?P<pid>\d+) visible=(?P<visible>[01]) "
    r"rect=(?P<l>-?\d+),(?P<t>-?\d+),(?P<r>-?\d+),(?P<b>-?\d+) "
    r'class="(?P<cls>.*?)" title="(?P<title>.*)" image="(?P<image>.*)"$'
)


def helper_path(root: str, name: str, *, any_build: bool = False) -> str | None:
    """The built exe of gp-d3d11-smoke, gp-d3d12-smoke, gp-mf-smoke or gp-winlist, or None (not built)."""
    return helpers_build.helper_path(root, name, any_build=any_build)


def ensure_built(ctx: Any, *, keep_toolchain: bool = False, mode: str = "apply") -> dict[str, Any]:
    """Build the four test programs and the launcher binary when missing (setup's helpers step)."""
    return helpers_build.ensure_built(ctx, keep_toolchain=keep_toolchain, mode=mode)


def launcher_binary(ctx: Any) -> str:
    """The launcher binary, built once with the Command Line Tools' clang (cache/launcher/<sha>/launcher)."""
    return helpers_build.launcher_binary(ctx)


def windows_path(name: str) -> str:
    """The Windows path of a test program copied into a bottle: C:\\gameport\\bin\\<name>.exe."""
    return f"{layout.WIN_TOOL_BIN}\\{name}.exe"


def _same(path: str, data: bytes) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read() == data
    except OSError:
        return False


def stage_files(ctx: Any, bottle_id: str, files: Iterable[tuple[str, str]]) -> list[str]:
    """Copy (source path, file name) pairs into the bottle's C:\\gameport\\bin; unchanged copies stay."""
    folder = layout.bottle_tool_dir(ctx.state.root, bottle_id, "bin")
    copied = []
    for source, name in files:
        with open(source, "rb") as handle:
            data = handle.read()
        target = os.path.join(folder, name)
        if not _same(target, data):
            ctx.host.makedirs(folder)
            ctx.host.write_bytes(target, data)
        copied.append(target)
    return copied


def stage(ctx: Any, bottle_id: str, names: Iterable[str], *, any_build: bool = False) -> dict[str, str]:
    """Copy built test programs into the bottle; returns {name: Windows path}. Not built: SELFTEST_FAILED."""
    found = {}
    for name in names:
        source = helper_path(ctx.state.root, name, any_build=any_build)
        if source is None:
            raise GameportError(
                "SELFTEST_FAILED",
                f"the test program {name} is not built",
                next_step={
                    "text": "Run `gameport setup`; it builds the test programs.",
                    "command": "gameport setup",
                },
            )
        found[name] = source
    stage_files(ctx, bottle_id, [(path, os.path.basename(path)) for path in found.values()])
    return {name: windows_path(name) for name in found}


def parse_winlist(text: str) -> list[dict[str, Any]]:
    """gp-winlist lines `window pid=... visible=... rect=l,t,r,b class="..." title="..." image="..."`."""
    found = []
    for line in (text or "").splitlines():
        match = _WINDOW.match(line.rstrip("\r"))
        if match is None:
            continue
        rect = [int(match.group(k)) for k in ("l", "t", "r", "b")]
        found.append(
            {
                "pid": int(match.group("pid")),
                "visible": match.group("visible") == "1",
                "rect": rect,
                "class": match.group("cls"),
                "title": match.group("title"),
                "image": match.group("image"),
            }
        )
    return found


def has_area(window: dict[str, Any]) -> bool:
    left, top, right, bottom = window["rect"]
    return right > left and bottom > top


def image_name(window: dict[str, Any]) -> str:
    """The file name of a window's process image (a Windows path such as C:\\...\\steamwebhelper.exe)."""
    return str(window.get("image", "")).replace("/", "\\").rsplit("\\", 1)[-1]


def windows(
    ctx: Any, bottle_id: str, *, all_windows: bool = False, timeout: float = WINLIST_TIMEOUT
) -> list[dict[str, Any]]:
    """The bottle's top-level windows from gp-winlist (visible ones unless all_windows), as
    {"pid", "visible", "rect", "class", "title", "image"}; empty when the helper is missing or fails.
    It runs inside the bottle's own wineserver; the caller holds the bottle's lock."""
    if helper_path(ctx.state.root, WINLIST, any_build=True) is None:
        return []
    record = bottle.load(ctx.state, bottle_id)
    program = stage(ctx, bottle_id, [WINLIST], any_build=True)[WINLIST]
    args = ["--all"] if all_windows else []
    result = winerun.run_program(ctx.state, record, program, args, timeout=timeout)
    if not result.ok:
        log = getattr(ctx, "log", None)
        if log is not None:
            log.warn("gp-winlist failed: " + " | ".join(result.evidence(4)))
        return []
    return parse_winlist(result.stdout)


def _build_check(folder: str, key: str) -> Check:
    if not helpers_build.is_build(folder):
        detail = "the test programs are not built for this checkout"
        return Check("helpers", "fail", detail, "SELFTEST_FAILED", repair="helpers")
    try:
        with open(os.path.join(folder, helpers_build.BUILD_JSON), encoding="utf-8") as handle:
            programs = json.load(handle)["programs"]
        changed = [
            name
            for name in NAMES
            if filetree.sha256_file(helpers_build.exe_path(folder, name)) != programs[name]["sha256"]
        ]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return Check("helpers", "fail", f"the build record is unreadable: {exc}", "STATE_INVALID")
    if changed:
        detail = "changed since they were built: " + ", ".join(changed)
        return Check("helpers", "fail", detail, "SELFTEST_FAILED", repair="helpers")
    return checks.ok("helpers", f"{len(NAMES)} test programs built ({key})")


def doctor_checks(ctx: Any) -> list[Check]:
    """doctor's `helpers` and `launcher-binary` checks: the current build is present and unchanged."""
    root = ctx.state.root
    key = helpers_build.build_key()
    found = [_build_check(layout.helpers_dir(root, key), key)]
    launcher = helpers_build.launcher_path(root)
    found.append(
        checks.ok("launcher-binary", "built")
        if os.path.isfile(launcher)
        else Check("launcher-binary", "fail", "the launcher binary is not built", "LAUNCHER_FAILED")
    )
    return found
