"""The launcher's icon (DESIGN.md section 10.2), best effort: the main program's first group icon
(pe.PE.icon() gives it as .ico bytes) becomes a PNG with sips, each size of an AppIcon.iconset with `sips -z`,
and an .icns with `iconutil -c icns`. sips and iconutil are base-system tools (min-08). The work happens in
the root's tmp folder; any failure gives None, and the launcher then shows the generic app icon."""

from __future__ import annotations

import os
from typing import Any

from gameport import layout, pe

SIPS = "/usr/bin/sips"
ICONUTIL = "/usr/bin/iconutil"
SIZES = (16, 32, 128, 256, 512)
TIMEOUT = 60.0


def work_dir(root: str, game_id: str) -> str:
    return os.path.join(layout.tmp_dir(root), f"launcher-icon-{game_id}")


def _icon_bytes(exe: str) -> bytes | None:
    try:
        with open(exe, "rb") as handle:
            return pe.PE(handle).icon()
    except (OSError, pe.PEError):
        return None


def _convert(ctx: Any, work: str, data: bytes) -> bytes | None:
    host, env = ctx.host, ctx.host.system_env()
    ico, png = os.path.join(work, "icon.ico"), os.path.join(work, "icon.png")
    host.write_bytes(ico, data)
    if not host.run([SIPS, "-s", "format", "png", ico, "--out", png], env, timeout=TIMEOUT, writes=[png]).ok:
        return None
    iconset = host.makedirs(os.path.join(work, "AppIcon.iconset"))
    for size in SIZES:
        for scale, suffix in ((1, ""), (2, "@2x")):
            out = os.path.join(iconset, f"icon_{size}x{size}{suffix}.png")
            pixels = str(size * scale)
            if not host.run(
                [SIPS, "-z", pixels, pixels, png, "--out", out], env, timeout=TIMEOUT, writes=[out]
            ).ok:
                return None
    icns = os.path.join(work, "AppIcon.icns")
    if not host.run([ICONUTIL, "-c", "icns", iconset, "-o", icns], env, timeout=TIMEOUT, writes=[icns]).ok:
        return None
    try:
        with open(icns, "rb") as handle:
            return handle.read() or None
    except OSError:
        return None


def build(ctx: Any, game_id: str, exe: str) -> bytes | None:
    """The .icns bytes for the launcher of the game whose main program is `exe`, or None."""
    data = _icon_bytes(exe)
    if not data:
        return None
    work = work_dir(ctx.state.root, game_id)
    ctx.host.remove(work)
    ctx.host.makedirs(work)
    try:
        return _convert(ctx, work, data)
    finally:
        ctx.host.remove(work)
