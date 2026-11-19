"""`game screenshot ID` (R-VER-08): one PNG of the running game's own window, saved in its latest run folder.

The Screen Recording preflight comes first: without the grant the command is NEEDS_SCREEN_RECORDING (17) and
captures nothing (plat-38). The window is the largest on-screen window, at any layer, owned by a process
whose command line holds the game's exe name (the processes proof.find_pids finds); CoreGraphics' window list
gives owner PIDs and window numbers without the grant (build-104). `screencapture -x -o -l <number>`
captures that window only, silently and without its shadow (build-105), so nothing else on the screen is in
the picture.
"""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import bottle, gameloc, proof, recipe, runlogs, system, winerun
from gameport.errors import GameportError
from gameport.log import redact, utc_stamp

SCREENCAPTURE = "/usr/sbin/screencapture"
# kCGWindowListOptionOnScreenOnly (1) | kCGWindowListExcludeDesktopElements (16), kCGNullWindowID (0)
# (build-104). Every layer is kept: an active full-screen game window sits above the menu bar (layer 26), and
# one that captured the display sits one level above its black shield window (build-107); among windows of
# the same size the topmost is the one on screen.
WINDOWS_JXA = """ObjC.import("CoreGraphics");
var list = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1 | 16, 0))) || [];
JSON.stringify(list.map(function (w) {
  var b = w.kCGWindowBounds || {};
  return {pid: w.kCGWindowOwnerPID, number: w.kCGWindowNumber, layer: w.kCGWindowLayer,
          width: b.Width || 0, height: b.Height || 0};
}));"""
NO_IMAGE = "could not create image"


def windows(host: Any) -> list[dict[str, int]]:
    """On-screen windows as {pid, number, layer, width, height}; [] when the list cannot be read."""
    result = system.probe(host, [system.OSASCRIPT, "-l", "JavaScript", "-e", WINDOWS_JXA])
    lines = result.stdout.strip().splitlines() if result.ok else []
    try:
        items = json.loads(lines[-1]) if lines else []
    except ValueError:
        return []
    found = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        values = [item.get(key) for key in ("pid", "number", "layer", "width", "height")]
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            pid, number, layer, width, height = (int(v) for v in values)
            found.append({"pid": pid, "number": number, "layer": layer, "width": width, "height": height})
    return found


def capture(ctx: Any, game_id: str) -> dict[str, Any]:
    state, host = ctx.state, ctx.host
    bottle_id = bottle.bottle_for_game(state, game_id)
    record = bottle.load(state, bottle_id)
    if not winerun.is_busy(state, record):
        raise GameportError(
            "NOT_FOUND",
            f"{game_id} is not running, so it has no window to capture",
            next_step={
                "text": "Start the game, then take the screenshot.",
                "command": f"gameport game launch {game_id}",
            },
        )
    system.require_screen_recording(system.privacy(host))
    doc = recipe.try_load(state.root, game_id) or {}
    location = gameloc.locate(
        state.root, game_id, record, recipe.local(state.root, game_id), (doc.get("launch") or {}).get("exe")
    )
    pids = sorted(set(proof.find_pids(host, location.exe_name)))
    own = [w for w in windows(host) if w["pid"] in pids]
    if not own:
        raise GameportError(
            "NOT_FOUND",
            f"no window of {location.exe_name} is on screen",
            next_step={
                "text": "Bring the game's window onto this desktop (not minimised), then run this again.",
                "command": f"gameport game screenshot {game_id}",
            },
            evidence=[f"processes: {pids}"],
        )
    window = max(own, key=lambda w: (w["width"] * w["height"], w["layer"]))
    path = os.path.join(runlogs.resolve(state.root, bottle_id), f"screenshot-{utc_stamp()}.png")
    argv = [SCREENCAPTURE, "-x", "-o", "-l", str(window["number"]), path]
    result = host.run(argv, host.system_env(), timeout=system.PROBE_TIMEOUT, writes=(path,))
    if not result.ok or not os.path.isfile(path):
        if NO_IMAGE in result.stderr:
            raise GameportError(
                "NEEDS_SCREEN_RECORDING",
                "macOS refused the screenshot although the preflight allowed it; the app gameport runs in "
                "may need to be quit and opened again after the grant",
                evidence=result.evidence(),
            )
        raise GameportError("INTERNAL", "screencapture did not save the window", evidence=result.evidence())
    return {
        "game": game_id,
        "screenshot": redact(path, ctx.home),
        "window": window,
        "pids": pids,
        "message": f"saved a screenshot of {location.exe_name}'s window",
    }
