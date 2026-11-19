"""What `gameport uninstall` removes, keeps and never touches (DESIGN 4.5, D-39, R-BOOT-16, R-BOOT-17), worked
out from the manifest and the root without changing anything.

Only what gameport owns goes: the root's own folders, the launchers the manifest records (and only while they
are unchanged), the D3DMetal shader-cache folders the manifest owns, and with --remove-brew-formulae the
formulae gameport installed. Bottles hold saved games and stay unless the user deletes them one by one;
the self-test bottle holds none and goes. Anything the manifest marks owned outside the root that is not a
launcher or a D3DMetal cache folder is never removed: it is reported as left for the user.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from gameport import bottle as bottle_mod
from gameport import layout, winerun
from gameport.errors import GameportError
from gameport.log import redact
from gameport.state import DEFAULT_LAUNCHER_DIR, ROOT_ENTRIES, default_root, expand_home, valid_id

REMOVED = {
    "engines": "the engines",
    "runtimes": "the Wine runtimes",
    "gptk": "the imported GPTK copies",
    "helpers": "the Windows test programs",
    "cache": "the caches and downloads",
    "bin": "the bin/gameport pointer",
    "tmp": "the staging folder",
    "mnt": "the private mount points",
    ".DS_Store": "Finder's .DS_Store",
}
LAST = {
    "logs": "the logs",
    "state": "the journals, history, licence records and locks",
    "config.json": "config.json",
    "manifest.json": "the install manifest",
    "layout.json": "layout.json",
}
BOTTLES, CROSSOVER_BOTTLES, GAMES, CACHE, DOWNLOADS = (
    "bottles",
    "crossover-bottles",
    "games",
    "cache",
    "downloads",
)
README = "README.txt"
D3DM = "$DARWIN_USER_CACHE_DIR/d3dm/"
SELFTEST = "selftest"
CROSSOVER_WHY = "bottles CrossOver ran for gameport; they may hold saved games"
NEVER_TOUCHED = (
    ("Homebrew itself", "/opt/homebrew",
     "your other software may use it; Homebrew's own documentation explains how to remove it"),
    ("the Command Line Tools", "/Library/Developer/CommandLineTools",
     "Apple's developer tools; Apple's documentation explains how to remove them"),
    ("Rosetta 2", None, "part of macOS"),
    ("CrossOver", None,
     "remove CrossOver.app in Finder if you no longer want it; its own bottles stay in "
     "~/Library/Application Support/CrossOver/Bottles"),
    ("Whisky bottles, Steam libraries and other Wine prefixes", None, "their own apps remove them"),
    ("the GPTK disk image", None,
     "the image you downloaded from Apple stays where you saved it; delete it in Finder if you no longer "
     "need it"),
    ("your game folders", None, "gameport only read them, and they are unchanged"),
)  # fmt: skip


@dataclass
class Bottle:
    id: str
    path: str
    record: dict[str, Any] | None
    running: bool

    @property
    def kind(self) -> str | None:
        return None if self.record is None else self.record.get("kind")

    @property
    def holds_saves(self) -> bool:
        return self.kind != SELFTEST


@dataclass
class Plan:
    root: str
    bottles: list[Bottle] = field(default_factory=list)
    launchers: list[dict[str, Any]] = field(default_factory=list)
    caches: list[dict[str, Any]] = field(default_factory=list)
    formulae: list[dict[str, Any]] = field(default_factory=list)
    outside: list[dict[str, Any]] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    last: list[str] = field(default_factory=list)
    games: dict[str, str] = field(default_factory=dict)
    foreign: list[str] = field(default_factory=list)
    readme: list[str] = field(default_factory=list)
    downloads: str | None = None
    crossover_bottles: str | None = None
    default_link: str | None = None
    launcher_dir: str | None = None

    def empty(self) -> bool:
        work = (self.bottles, self.launchers, self.caches, self.formulae, self.outside, self.paths, self.last)
        return not any(work) and not self.games and not self.default_link and not self.readme


def inside(path: str, root: str) -> bool:
    real, base = os.path.realpath(path), os.path.realpath(root)
    return real == base or real.startswith(base + os.sep)


def _running(state: Any, record: dict[str, Any] | None) -> bool:
    """A bottle whose engine's wineserver is gone cannot be running; a probe that times out counts as busy."""
    if record is None or not os.path.isfile(winerun.wineserver(state, record)):
        return False
    try:
        return winerun.is_busy(state, record)
    except GameportError as err:
        return err.name == "TIMEOUT"


def _bottles(state: Any) -> list[Bottle]:
    folder = layout.bottles_dir(state.root)
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        if name.startswith(".") or not valid_id(name) or not os.path.isdir(path) or os.path.islink(path):
            continue
        try:
            record = bottle_mod.try_load(state, name)
        except GameportError:
            record = None
        found.append(Bottle(name, path, record, _running(state, record)))
    return found


def _games(root: str) -> dict[str, str]:
    """game id -> bottle id, from games/<id>/local.json ("bottle"), else the game's own id."""
    folder = layout.games_dir(root)
    found = {}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            with open(layout.game_local(root, name), encoding="utf-8") as handle:
                local = json.load(handle)
        except (OSError, ValueError):
            local = {}
        bottle_id = local.get("bottle") if isinstance(local, dict) else None
        found[name] = bottle_id if isinstance(bottle_id, str) and valid_id(bottle_id) else name
    return found


def _entries(state: Any, plan: Plan) -> None:
    """Sort the manifest's owned entries: launchers, D3DMetal caches, formulae, and owned paths outside."""
    for entry in state.manifest().entries:
        kind, path = entry.get("kind"), entry.get("path")
        if not entry.get("owned"):
            continue
        if kind == "app-bundle":
            plan.launchers.append(entry)
        elif kind == "brew-formula" and not entry.get("preexisting"):
            plan.formulae.append(entry)
            plan.formulae.sort(key=lambda found: 1 if found.get("dependency_of") else 0)
        elif kind == "external-cache" and isinstance(path, str) and _d3dm_name(path):
            plan.caches.append(entry)
        elif isinstance(path, str) and not inside(state.expand_manifest_path(path), state.root):
            plan.outside.append(entry)


def _d3dm_name(value: str) -> str | None:
    """The one folder name a manifest path names below D3DMetal's cache (DESIGN 4.3), else None."""
    name = value[len(D3DM) :] if value.startswith(D3DM) else ""
    return name if name and "/" not in name and name not in (".", "..") else None


def _root_entries(plan: Plan, keep_downloads: bool) -> None:
    root = plan.root
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    for name in names:
        path = os.path.join(root, name)
        if name == CACHE and keep_downloads and os.path.isdir(os.path.join(path, DOWNLOADS)):
            plan.downloads = os.path.join(path, DOWNLOADS)
            plan.paths += [os.path.join(path, n) for n in sorted(os.listdir(path)) if n != DOWNLOADS]
        elif name in REMOVED:
            plan.paths.append(path)
        elif name in LAST:
            plan.last.append(path)
        elif name.upper().startswith("README"):
            plan.readme.append(path)
        elif name == CROSSOVER_BOTTLES:
            plan.crossover_bottles = path
        elif name not in ROOT_ENTRIES:
            plan.foreign.append(name)


def build(ctx: Any, args: Any) -> Plan:
    state, home = ctx.state, ctx.home
    plan = Plan(state.root)
    if os.path.isdir(state.root):
        plan.bottles = _bottles(state)
        plan.games = _games(state.root)
        _entries(state, plan)
        _root_entries(plan, bool(args.keep_downloads))
    default = default_root(home)
    if os.path.islink(default) and os.path.realpath(default) == os.path.realpath(state.root):
        plan.default_link = default
    launchers = state.launcher_dir()
    if os.path.abspath(launchers) == os.path.abspath(expand_home(DEFAULT_LAUNCHER_DIR, home)):
        plan.launcher_dir = launchers
    return plan


def entry_path(state: Any, entry: dict[str, Any]) -> str | None:
    path = entry.get("path")
    return state.expand_manifest_path(path) if isinstance(path, str) else None


def item(what: str, path: str | None, home: str, why: str | None = None, command: str | None = None) -> dict:
    return {"what": what, "path": redact(path, home) if path else None, "why": why, "command": command}


def formula_command(entry: dict[str, Any]) -> str:
    from gameport import brew

    return f"{brew.BREW} uninstall --formula {str(entry['id']).partition(':')[2]}"


def describe(ctx: Any, args: Any, plan: Plan) -> dict[str, Any]:
    """The plan as the user sees it: what goes, what stays and why, what stops first, what stays untouched."""
    home, state = ctx.home, ctx.state
    remove, keep = [], []
    for path in plan.paths + plan.last:
        name = os.path.basename(path)
        remove.append(item(REMOVED.get(name) or LAST.get(name) or f"cache/{name}", path, home))
    for entry in plan.launchers:
        remove.append(item("launcher (only while unchanged)", entry_path(state, entry), home))
    for entry in plan.caches:
        remove.append(item("D3DMetal shader cache", entry_path(state, entry), home))
    for entry in plan.formulae:
        name = str(entry["id"]).partition(":")[2]
        if args.remove_brew_formulae:
            remove.append(item(f"Homebrew formula {name} (only if nothing else uses it)", None, home))
        else:
            why = "add --remove-brew-formulae to remove it, if nothing else uses it"
            keep.append(item(f"Homebrew formula {name}", None, home, why, formula_command(entry)))
    for found in plan.bottles:
        if not found.holds_saves:
            remove.append(item("the self-test bottle", found.path, home))
        elif args.delete_games:
            remove.append(
                item(f"bottle {found.id} and its saved games, once you confirm {found.id}", found.path, home)
            )
        else:
            keep.append(
                item(
                    f"bottle {found.id}",
                    found.path,
                    home,
                    "its saved games are inside; --delete-games deletes it",
                )
            )
    if plan.downloads:
        keep.append(item("downloads", plan.downloads, home, "--keep-downloads"))
    if plan.crossover_bottles:
        keep.append(item("CrossOver bottles", plan.crossover_bottles, home, CROSSOVER_WHY))
    for name in plan.foreign:
        keep.append(item("not gameport's", os.path.join(plan.root, name), home, "gameport did not make it"))
    for entry in plan.outside:
        why = (
            "gameport removes only launchers and D3DMetal cache folders outside its root; remove it yourself"
        )
        keep.append(item(f"{entry.get('kind')} {entry.get('id')}", entry_path(state, entry), home, why))
    if plan.default_link:
        remove.append(item("the link to the custom root, once the root is empty", plan.default_link, home))
    never = [item(what, path, home, how) for what, path, how in NEVER_TOUCHED]
    stop = [found.id for found in plan.bottles if found.running]
    return {
        "root": redact(plan.root, home),
        "remove": remove,
        "keep": keep,
        "stop": stop,
        "never_touched": never,
    }


def lines(shown: dict[str, Any]) -> list[str]:
    out = [f"gameport uninstall, root {shown['root']}"]
    if shown["stop"]:
        out.append("stops first: " + ", ".join(shown["stop"]))
    for title, key in (("removes", "remove"), ("keeps", "keep"), ("never touches", "never_touched")):
        if shown[key]:
            out.append(f"{title}:")
            for entry in shown[key]:
                where = f" ({entry['path']})" if entry["path"] else ""
                why = f": {entry['why']}" if entry["why"] else ""
                out.append(f"  {entry['what']}{where}{why}")
    return out
