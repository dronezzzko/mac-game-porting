"""Alerts for a game started from its Finder launcher (DESIGN.md section 10.2): /usr/bin/osascript shows them,
with every text passed as an argument of the script's run handler and never put into the AppleScript itself.
They have three buttons: Show Log reveals the run's log folder in Finder (open -R), Copy Help Command puts the
troubleshooting command on the clipboard with pbcopy (no Apple Events, so no Automation prompt), and OK."""

from __future__ import annotations

import shlex
from typing import Any

from gameport.errors import GameportError
from gameport.log import redact

OSASCRIPT = "/usr/bin/osascript"
OPEN = "/usr/bin/open"
PBCOPY = "/usr/bin/pbcopy"
SHOW_LOG, COPY_HELP, OK = "Show Log", "Copy Help Command", "OK"
GIVE_UP_AFTER = 600
TIMEOUT = GIVE_UP_AFTER + 60.0
SCRIPT = (
    "on run argv",
    "set reply to display alert (item 1 of argv) message (item 2 of argv) as critical"
    ' buttons {"Show Log", "Copy Help Command", "OK"} default button "OK"'
    " giving up after ((item 3 of argv) as integer)",
    "return button returned of reply",
    "end run",
)
ROSETTA_TEXT = (
    "Rosetta 2 is not installed, and this game needs it. A macOS upgrade can remove Rosetta. Open Terminal "
    "in your gameport folder and run ./setup to install it again; your games and saves are safe."
)
SHORT_RUN_TEXT = "{title} closed after {seconds} seconds."


def help_command(repo: str, game_id: str) -> str:
    """What Copy Help Command puts on the clipboard: Claude Code's troubleshooting skill for the game."""
    return f'cd {shlex.quote(repo)} && claude "/gameport-troubleshoot {game_id}"'


def argv(title: str, message: str) -> list[str]:
    """`--` ends osascript's options, so a text that starts with - is never read as an option or a line."""
    lines = [part for line in SCRIPT for part in ("-e", line)]
    return [OSASCRIPT, *lines, "--", title, message, str(GIVE_UP_AFTER)]


def show(ctx: Any, *, title: str, message: str, log_dir: str | None, game_id: str) -> str | None:
    """Show one alert and act on the button; returns the button's name (None when it could not be shown)."""
    host = ctx.host
    result = host.run(argv(title, message), host.system_env(), timeout=TIMEOUT)
    button = result.stdout.strip() if result.ok else None
    if button == SHOW_LOG and log_dir:
        host.run([OPEN, "-R", log_dir], host.system_env(), timeout=60.0)
    elif button == COPY_HELP:
        host.run([PBCOPY], host.system_env(), timeout=60.0, stdin=help_command(ctx.repo, game_id))
    return button


def failure_text(err: GameportError, home: str | None) -> str:
    """The alert text for an error: Rosetta's own text for code 12, else the message and its next step."""
    if err.name == "NEEDS_ROSETTA_LICENSE":
        return ROSETTA_TEXT
    step = err.next_step_dict()
    text = err.message.rstrip(". ")
    parts = [text[:1].upper() + text[1:] + "."]
    if step.get("text"):
        parts.append(str(step["text"]).replace("`", ""))
    if step.get("command"):
        parts.append(f"Command: {step['command']}")
    return redact(" ".join(parts), home)


def failure(ctx: Any, err: GameportError, *, title: str, game_id: str, log_dir: str | None) -> str | None:
    """The alert for a launch that failed; never raises, so the launch's own error reaches the launcher."""
    if err.data.get("alerted"):
        return None
    try:
        return show(
            ctx,
            title=f"{title} could not start",
            message=failure_text(err, ctx.home),
            log_dir=log_dir,
            game_id=game_id,
        )
    except (GameportError, OSError):
        return None
