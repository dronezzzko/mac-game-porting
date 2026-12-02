"""Following the Steam bottle to its sign-in window (DESIGN.md 12; DECISIONS.md D-35).

The detector follows the bottle, never the first PID: the first steam.exe exits 42 after its self-update and
the client relaunches (spike-145, spike-147). Each poll takes the bottle's wineserver probe, gp-winlist's
visible windows (spike-148: class SDL_app, title "Sign in to Steam", image steamwebhelper.exe) and Steam's own
logs in the bottle: "Startup - webhelper launched" lines in logs/webhelper.txt, "webhelper crashing too
often" in any log, and the last state word of logs/connection_log.txt (stores-32). Only state words are read;
no credential, account name or line is copied out.

States: updating (a BootstrapUpdateUIClass window, exp-11), webhelper, signin (a visible sign-in window with
a non-empty rect, steady for 30 s with no new webhelper launch), signed-in (connection "Logged On" with a
Steam web-helper window and no sign-in window), crash-loop, stopped.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from gameport import helpers, store_steam_client, winerun

POLL = 10.0
STEADY = 30.0
GONE_GRACE = 60.0
MAX_READ = 8 * 1024 * 1024
WEBHELPER = "steamwebhelper.exe"
_SIGN_IN = re.compile(r'"SignIn_Title"\s*:\s*"((?:[^"\\]|\\.)*)"')
_sleep = time.sleep
_now = time.monotonic


def _read(path: str | None, limit: int = MAX_READ) -> str:
    """The last `limit` bytes of a log (or the head of a localization file), as text; "" when absent."""
    if path is None:
        return ""
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            handle.seek(max(0, size - limit))
            return handle.read().decode("utf-8", "replace")
    except OSError:
        return ""


class Titles:
    """The sign-in window titles: English and German on record (spike-148, stores-44), plus every
    `"SignIn_Title"` in the installed client's steamui/localization/steamui_*-json.js, once they exist."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.builtin = list(data["sign_in_titles"])
        self.found: list[str] = []

    def refresh(self, steam: str | None) -> list[str]:
        if not self.found:
            folder = store_steam_client.find_ci(steam, *self.data["localization_dir"])
            names = sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []
            for name in names:
                low = name.lower()
                if low.startswith("steamui_") and low.endswith("-json.js"):
                    self.found += _sign_in_titles(_read(os.path.join(folder, name)))
        return list(dict.fromkeys(self.builtin + self.found))


def _sign_in_titles(text: str) -> list[str]:
    found = []
    for match in _SIGN_IN.finditer(text):
        try:
            found.append(json.loads(f'"{match.group(1)}"'))
        except ValueError:
            continue
    return found


def _logs(steam: str | None) -> str | None:
    return store_steam_client.find_ci(steam, "logs")


def webhelper_launches(steam: str | None, data: dict[str, Any]) -> int:
    log = store_steam_client.find_ci(_logs(steam), "webhelper.txt")
    return _read(log).count(data["webhelper_launched"])


def crash_lines(steam: str | None, data: dict[str, Any]) -> int:
    """How often Steam logged "webhelper crashing too often" (stores-32), over every logs/*.txt."""
    folder = _logs(steam)
    names = sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []
    text = "".join(_read(os.path.join(folder, n)) for n in names if n.lower().endswith(".txt"))
    return text.count(data["crash_loop"])


def connection_state(steam: str | None, data: dict[str, Any]) -> str | None:
    """The last connection state word in logs/connection_log.txt (Connecting ... Logged Off), or None."""
    words = sorted(data["connection_states"], key=len, reverse=True)
    pattern = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b")
    hits = pattern.findall(_read(store_steam_client.find_ci(_logs(steam), "connection_log.txt")))
    return hits[-1] if hits else None


def observe(ctx: Any, record: dict[str, Any], data: dict[str, Any], titles: Titles) -> dict[str, Any]:
    """One look at the bottle; gp-winlist runs only while its wineserver is up."""
    steam = store_steam_client.steam_dir(ctx.state.root, data)
    running = winerun.is_busy(ctx.state, record)
    shown = helpers.windows(ctx, record["id"]) if running else []
    visible = [w for w in shown if w["visible"] and helpers.has_area(w)]
    names = titles.refresh(steam)
    signin = next((w for w in visible if w["title"] in names), None)
    connection = connection_state(steam, data)
    helper_up = any(helpers.image_name(w).lower() == WEBHELPER for w in visible)
    updating = any(w["class"] == data["updater_class"] for w in visible)
    launches = webhelper_launches(steam, data)
    if signin is not None:
        state = "signin"
    elif running and connection == data["signed_in_state"] and helper_up:
        state = "signed-in"
    elif running and updating:
        state = "updating"
    elif running and launches and store_steam_client.find_ci(steam, *data["webhelper"]):
        state = "webhelper"
    else:
        state = "starting" if running else "stopped"
    window = {k: signin[k] for k in ("class", "title", "rect", "image")} if signin else None
    return {
        "state": state,
        "running": running,
        "signin_window": window,
        "visible_windows": len(visible),
        "window_classes": sorted({w["class"] for w in visible}),
        "webhelper_launches": launches,
        "crash_lines": crash_lines(steam, data),
        "connection": connection,
    }


def follow(ctx: Any, record: dict[str, Any], data: dict[str, Any], *, deadline: float) -> dict[str, Any]:
    """Poll until signin (steady), signed-in, a new crash-loop line, Steam gone for 60 s, or the deadline."""
    titles = Titles(data)
    steam = store_steam_client.steam_dir(ctx.state.root, data)
    crashes = crash_lines(steam, data)
    started = _now()
    signin_since: float | None = None
    launches_then = -1
    gone_since: float | None = None
    polls = 0
    while True:
        snap = observe(ctx, record, data, titles)
        polls += 1
        now = _now()
        crashed, crashes = snap["crash_lines"] > crashes, snap["crash_lines"]
        outcome = None
        if crashed:
            outcome = "crash-loop"
        elif snap["state"] == "signed-in":
            outcome = "signed-in"
        elif snap["state"] == "signin":
            if signin_since is None or snap["webhelper_launches"] != launches_then:
                signin_since, launches_then = now, snap["webhelper_launches"]
            elif now - signin_since >= STEADY:
                outcome = "signin"
        else:
            signin_since = None
        if outcome is None and not snap["running"]:
            gone_since = now if gone_since is None else gone_since
            outcome = "exited" if now - gone_since >= GONE_GRACE else None
        elif snap["running"]:
            gone_since = None
        if outcome is None and now - started >= deadline:
            outcome = "timeout"
        if outcome is not None:
            return {**snap, "outcome": outcome, "seconds": round(now - started, 1), "polls": polls}
        _sleep(POLL)
