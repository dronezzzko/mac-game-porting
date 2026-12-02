"""The main program after an installer ran (DESIGN 7.5). drive_c is listed before the installer first starts
and again afterwards, without windows/ and gameport's own folder. The order: GOG's goggame-*.info primary play
task (through the DESIGN 8.2 ranking, where it scores highest), the target of the new shortcuts (Start Menu
and desktops, read with lnk.py; uninstall entries left out), new programs under the pre-filled destination,
then the ranking of the installed folder. No new program is INSTALLER_FAILED (81); several equally likely ones
are NEEDS_CHOICE (22), answered with `port --resume <id> --exe RELPATH`."""

from __future__ import annotations

import fnmatch
import os
import re
import shlex
from typing import Any

from gameport import defaults, inspect, layout, lnk, rules, verdict
from gameport.errors import GameportError

SKIPPED = ("windows", "gameport")
DRIVE_C = re.compile(r"^[Cc]:\\(.+)$")


def listing(root: str, bottle_id: str) -> list[str]:
    """Every entry under drive_c (relative, "/" separators), links not followed."""
    drive = layout.bottle_drive_c(root, bottle_id)
    found = []
    for dirpath, dirnames, filenames in os.walk(drive):
        rel = os.path.relpath(dirpath, drive)
        if rel == ".":
            dirnames[:] = [name for name in dirnames if name.lower() not in SKIPPED]
        prefix = "" if rel == "." else rel.replace(os.sep, "/") + "/"
        found.extend(prefix + name for name in dirnames + filenames)
    return sorted(found)


def _demoted(rel: str) -> bool:
    patterns = rules.data_file("main-exe.json")["signals"]["demoted_name"]["patterns"]
    stem = os.path.splitext(rel.rsplit("/", 1)[-1])[0].lower()
    return any(fnmatch.fnmatchcase(stem, pattern) for pattern in patterns)


def _shortcut_files(root: str, bottle_id: str, new: list[str]) -> list[str]:
    drive = layout.bottle_drive_c(root, bottle_id)
    files = [os.path.join(drive, *rel.split("/")) for rel in new if rel.lower().endswith(".lnk")]
    home = layout.bottle_home(root, bottle_id)
    for dirpath, _, filenames in os.walk(home):
        files.extend(os.path.join(dirpath, name) for name in filenames if name.lower().endswith(".lnk"))
    return files


def shortcut_targets(root: str, bottle_id: str, new: list[str], exes: list[str]) -> list[str]:
    """New programs that new shortcuts point at, by their C:\\ target (shortcuts made in this bottle)."""
    by_lower = {rel.lower(): rel for rel in exes}
    found: list[str] = []
    for path in _shortcut_files(root, bottle_id, new):
        try:
            with open(path, "rb") as handle:
                info = lnk.parse(handle.read(lnk.MAX_FILE))
        except (OSError, lnk.LnkError):
            continue
        match = DRIVE_C.match(info.get("local_base_path") or "")
        hit = by_lower.get(match.group(1).replace("\\", "/").lower()) if match else None
        if hit and not _demoted(hit) and hit not in found:
            found.append(hit)
    return found


def _top_new(rel: str, before: set[str]) -> str:
    """The highest folder above rel that the installer created, else rel's own folder."""
    parts = rel.split("/")[:-1]
    top = "/".join(parts)
    for index in range(len(parts), 0, -1):
        folder = "/".join(parts[:index])
        if folder in before:
            break
        top = folder
    return top


def game_folder(
    record: dict[str, Any], exes: list[str], targets: list[str], before: set[str], drive: str
) -> str:
    """The installed game's folder under drive_c: the pre-filled C:\\Games\\<id> when programs landed there,
    else the new folder holding the shortcut's target, else the new folder with the most bytes."""
    for rel in exes:
        parts = rel.split("/")
        if len(parts) > 2 and parts[0].lower() == "games" and parts[1].lower() == record["id"].lower():
            return "/".join(parts[:2])
    if targets:
        return _top_new(targets[0], before)
    sizes: dict[str, int] = {}
    for rel in exes:
        folder = _top_new(rel, before)
        sizes[folder] = sizes.get(folder, 0) + _bytes(
            os.path.join(drive, *folder.split("/")) if folder else drive
        )
    return max(sorted(sizes), key=lambda folder: sizes[folder])


def _bytes(folder: str) -> int:
    total = 0
    for dirpath, _, filenames in os.walk(folder):
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not os.path.islink(path):
                total += os.lstat(path).st_size
    return total


def _gog_primary(report: dict[str, Any]) -> str | None:
    """The program of GOG's primary play task in the installed folder (compat-34), if one names a file."""
    for gog in (report.get("metadata") or {}).get("gog", []):
        for task in gog.get("tasks", []):
            if task.get("primary") and task.get("relpath"):
                return str(task["relpath"])
    return None


def _choose(ctx: Any, record: dict[str, Any], report: dict[str, Any]) -> str:
    choices = [
        {
            "value": c["relpath"],
            "label": f"{c['relpath']} (score {c['score']}: {'; '.join(c['reasons'][:3])})",
        }
        for c in report["candidates"][:10]
    ]
    command = f"gameport port --resume {record['id']} --exe {shlex.quote(choices[0]['value'])}"
    try:
        return str(
            ctx.ui.choose(
                "Which installed program starts the game?",
                choices,
                message="the installer added several programs that could be the game; pick one with --exe",
                next_step={
                    "text": "Continue the port with the program that starts the game.",
                    "command": command,
                },
            )["value"]
        )
    except GameportError as err:
        err.data.setdefault("id", record["id"])
        err.data.setdefault("inspect", report)
        raise


def decide(ctx: Any, record: dict[str, Any], *, exe: str | None = None) -> dict[str, Any]:
    """{"folder": relative to drive_c, "exe": relative to that folder, "report": its inspection}."""
    state, bottle_id = ctx.state, record["bottle"]
    drive = layout.bottle_drive_c(state.root, bottle_id)
    before = set(record["installer"].get("before") or [])
    new = [rel for rel in listing(state.root, bottle_id) if rel not in before]
    exes = [
        rel
        for rel in new
        if rel.lower().endswith(".exe")
        and os.path.isfile(os.path.join(drive, *rel.split("/")))
        and not os.path.islink(os.path.join(drive, *rel.split("/")))
    ]
    if not exes:
        log = record["installer"].get("log")
        raise GameportError(
            "INSTALLER_FAILED",
            "the installer finished, but no new program appeared in the bottle",
            evidence=[f"{len(new)} new entries, none of them a .exe", f"log: {log}"],
            next_step={
                "text": "Run the port again and finish every page of the installer.",
                "command": f"gameport port --resume {record['id']}",
            },
            data={"id": record["id"], "log": log},
        )
    targets = shortcut_targets(state.root, bottle_id, new, exes)
    folder = game_folder(record, exes, targets, before, drive)
    unix = os.path.join(drive, *folder.split("/")) if folder else drive
    options = {"root": state.root, "home": state.home, "default_engine": defaults.current(state)}
    report = inspect.inspect_folder(unix, preselected=exe, **options)
    if exe is None:
        inside = [rel[len(folder) + 1 :] for rel in targets if folder and rel.startswith(folder + "/")]
        wanted = _gog_primary(report) or (inside[0] if len(targets) == 1 and inside else None)
        if wanted and wanted != report.get("main_exe"):
            report = inspect.inspect_folder(unix, preselected=wanted, **options)
    verdict.enforce(report)
    if report.get("ambiguous"):
        chosen = _choose(ctx, record, report)
        report = inspect.inspect_folder(unix, preselected=chosen, **options)
        verdict.enforce(report)
    return {"folder": folder, "exe": report["main_exe"], "report": report}
