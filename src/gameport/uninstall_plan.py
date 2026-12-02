"""What `gameport uninstall` removes, keeps and never touches (DESIGN 4.5, D-39, R-BOOT-16, R-BOOT-17), worked
out from the manifest and the root without changing anything.

Only what gameport owns goes: the root's own folders, the launchers the manifest records (and only while they
are unchanged), the D3DMetal shader-cache folders the manifest owns, the pin setup put on a formula it
installed, and with --remove-brew-formulae the formulae gameport installed. In bin/, cache/ and games/ only
gameport's own entries go, so a file of the user's there stays. Bottles hold saved games and stay unless the
user deletes them one by one; the self-test bottle holds none and goes. A bottle is what the root rule calls
one (state.bottle_record: a valid id holding bottle.json); anything else in bottles/ is not gameport's and
stays. While anything that is not gameport's stays, layout.json stays too, so the root rule still finds a
gameport root and every command still runs there. Anything the manifest marks owned outside the root that is
not a launcher or a D3DMetal cache folder is never removed: it is reported as left for the user.
"""

from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass, field
from typing import Any

from gameport import bottle as bottle_mod
from gameport import layout, system, winerun
from gameport.errors import GameportError
from gameport.log import redact
from gameport.state import (
    DEFAULT_LAUNCHER_DIR,
    FINDER_FILE,
    ROOT_ENTRIES,
    UNINSTALL_README,
    bottle_record,
    default_root,
    expand_home,
    game_record,
    is_uninstall_readme,
    valid_id,
)

REMOVED = {
    "engines": "the engines",
    "runtimes": "the Wine runtimes",
    "gptk": "the imported GPTK copies",
    "helpers": "the Windows test programs",
    "tmp": "the staging folder",
    "mnt": "the private mount points",
    FINDER_FILE: "Finder's .DS_Store",
}
LAYOUT_JSON = "layout.json"
LAST = {
    "logs": "the logs",
    "state": "the journals, history, licence records and locks",
    "config.json": "config.json",
    "manifest.json": "the install manifest",
    LAYOUT_JSON: "layout.json",
}
BIN, BOTTLES, CROSSOVER_BOTTLES, GAMES, CACHE, DOWNLOADS = (
    "bin",
    "bottles",
    "crossover-bottles",
    "games",
    "cache",
    "downloads",
)
EMPTIED = {BIN: "the bin folder", CACHE: "the cache folder"}
README = UNINSTALL_README
D3DM = "$DARWIN_USER_CACHE_DIR/d3dm/"
SELFTEST = "selftest"
CROSSOVER_WHY = "bottles CrossOver ran for gameport; they may hold saved games"
KEPT_LAYOUT_WHY = (
    "files that are not gameport's stay here, so the folder stays gameport's and its commands and ./setup "
    "still work in it"
)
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
    """paths, last and emptied map each path to what the plan and the report call it; last ends with
    layout.json, and emptied lists the folders that go only once nothing is left in them. While anything that
    is not gameport's stays (foreign), layout.json stays too (kept_layout), so the root rule still finds a
    gameport root there and every command, ./setup included, still runs in it."""

    root: str
    bottles: list[Bottle] = field(default_factory=list)
    launchers: list[dict[str, Any]] = field(default_factory=list)
    caches: list[dict[str, Any]] = field(default_factory=list)
    formulae: list[dict[str, Any]] = field(default_factory=list)
    outside: list[dict[str, Any]] = field(default_factory=list)
    paths: dict[str, str] = field(default_factory=dict)
    last: dict[str, str] = field(default_factory=dict)
    emptied: dict[str, str] = field(default_factory=dict)
    games: dict[str, str] = field(default_factory=dict)
    foreign: list[str] = field(default_factory=list)
    readme: list[str] = field(default_factory=list)
    downloads: str | None = None
    crossover_bottles: str | None = None
    default_link: str | None = None
    launcher_dir: str | None = None
    stage0_note: str | None = None
    kept_layout: str | None = None

    def empty(self) -> bool:
        work = (self.bottles, self.launchers, self.caches, self.formulae, self.outside, self.paths, self.last)
        return not any(work) and not (
            self.emptied or self.games or self.default_link or self.readme or self.stage0_note
        )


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


def _bottles(state: Any, plan: Plan) -> None:
    """gameport's bottles (state.bottle_record, as the root rule reads them: a valid id holding bottle.json).
    Anything else in bottles/ is not gameport's and stays; Finder's .DS_Store goes."""
    folder = layout.bottles_dir(state.root)
    if not os.path.isdir(folder) or os.path.islink(folder):
        return
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name == FINDER_FILE:
            plan.paths[path] = REMOVED[FINDER_FILE]
            continue
        if not bottle_record(state.root, name):
            plan.foreign.append(os.path.join(BOTTLES, name))
            continue
        try:
            record = bottle_mod.try_load(state, name)
        except GameportError:
            record = None
        plan.bottles.append(Bottle(name, path, record, _running(state, record)))
    plan.emptied[folder] = "the bottles folder"


def _games(plan: Plan) -> None:
    """gameport's game records (state.game_record): game id -> bottle id, from games/<id>/local.json
    ("bottle"), else the game's own id. Anything else in games/ is not gameport's and stays."""
    root = plan.root
    folder = layout.games_dir(root)
    if not os.path.isdir(folder) or os.path.islink(folder):
        return
    for name in sorted(os.listdir(folder)):
        if name == FINDER_FILE:
            plan.paths[os.path.join(folder, name)] = REMOVED[FINDER_FILE]
            continue
        if not game_record(root, name):
            plan.foreign.append(os.path.join(GAMES, name))
            continue
        try:
            with open(layout.game_local(root, name), encoding="utf-8") as handle:
                local = json.load(handle)
        except (OSError, ValueError):
            local = {}
        bottle_id = local.get("bottle") if isinstance(local, dict) else None
        plan.games[name] = bottle_id if isinstance(bottle_id, str) and valid_id(bottle_id) else name
    plan.emptied[folder] = "the games folder"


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


def _own_inside(root: str, name: str) -> list[tuple[str, str]]:
    """(name pattern, what) for gameport's own entries in <root>/bin or <root>/cache, from the paths layout.py
    (and the modules that write next to them) give them."""
    from gameport import helpers_build

    if name == BIN:
        paths = [(layout.tool_pointer(root), "the bin/gameport pointer")]
    else:
        licence = layout.gptk_license_text(root, "*")
        paths = [
            (layout.downloads_dir(root), "the downloads"),
            (layout.gst_registry(root, "*"), "the GStreamer registries"),
            (layout.launcher_cache(root, "*"), "the launcher binary"),
            (licence, "a GPTK licence text"),
            (os.path.splitext(licence)[0] + ".rtf", "a GPTK licence text (RTF, from the image)"),
            (helpers_build.toolchain_dir(root, {"version": "*"}), "the llvm-mingw toolchain"),
        ]
    folder = os.path.join(root, name)
    own = [(os.path.relpath(path, folder).split(os.sep)[0], what) for path, what in paths]
    return [*own, (FINDER_FILE, REMOVED[FINDER_FILE])]


def _inside(plan: Plan, name: str, keep_downloads: bool) -> None:
    """bin/ and cache/: gameport's own entries go, anything else stays, and the folder goes once empty."""
    folder = os.path.join(plan.root, name)
    own = _own_inside(plan.root, name)
    for child in sorted(os.listdir(folder)):
        path = os.path.join(folder, child)
        what = next((what for pattern, what in own if fnmatch.fnmatchcase(child, pattern)), None)
        if what is None:
            plan.foreign.append(os.path.join(name, child))
        elif name == CACHE and child == DOWNLOADS and keep_downloads:
            plan.downloads = path
        else:
            plan.paths[path] = what
    plan.emptied[folder] = EMPTIED[name]


def _root_entries(plan: Plan, keep_downloads: bool) -> None:
    root = plan.root
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    for name in names:
        path = os.path.join(root, name)
        if name in EMPTIED and os.path.isdir(path) and not os.path.islink(path):
            _inside(plan, name, keep_downloads)
        elif name in REMOVED:
            plan.paths[path] = REMOVED[name]
        elif name in LAST:
            plan.last[path] = LAST[name]
        elif name == README and is_uninstall_readme(path):
            plan.readme.append(path)
        elif name == CROSSOVER_BOTTLES:
            plan.crossover_bottles = path
        else:
            not_a_folder = os.path.islink(path) or not os.path.isdir(path)
            if name not in ROOT_ENTRIES or name in EMPTIED or (name in (BOTTLES, GAMES) and not_a_folder):
                plan.foreign.append(name)
    layout_json = os.path.join(root, LAYOUT_JSON)
    if layout_json in plan.last:
        last = plan.last.pop(layout_json)
        if plan.foreign:
            plan.kept_layout = layout_json
        else:
            plan.last[layout_json] = last


def build(ctx: Any, args: Any) -> Plan:
    state, home = ctx.state, ctx.home
    plan = Plan(state.root)
    if os.path.isdir(state.root):
        _bottles(state, plan)
        _games(plan)
        _entries(state, plan)
        _root_entries(plan, bool(args.keep_downloads))
    default = default_root(home)
    if os.path.islink(default) and os.path.realpath(default) == os.path.realpath(state.root):
        plan.default_link = default
    launchers = state.launcher_dir()
    if os.path.abspath(launchers) == os.path.abspath(expand_home(DEFAULT_LAUNCHER_DIR, home)):
        plan.launcher_dir = launchers
    note = os.path.join(home, *system.STAGE0_NOTE)
    if os.path.isfile(note) and not os.path.islink(note):
        plan.stage0_note = note
    return plan


def entry_path(state: Any, entry: dict[str, Any]) -> str | None:
    path = entry.get("path")
    return state.expand_manifest_path(path) if isinstance(path, str) else None


def item(what: str, path: str | None, home: str, why: str | None = None, command: str | None = None) -> dict:
    return {"what": what, "path": redact(path, home) if path else None, "why": why, "command": command}


def formula_command(entry: dict[str, Any]) -> str:
    from gameport import brew

    return f"{brew.BREW} uninstall --formula {str(entry['id']).partition(':')[2]}"


def pin_what(formula: str) -> str:
    return f"the pin setup put on Homebrew formula {formula}"


def _game_records(plan: Plan, args: Any, home: str) -> tuple[list[dict], list[dict]]:
    """Each game record, removed with its bottle or kept with it (Remover.bottles)."""
    remove, keep = [], []
    saves = {found.id for found in plan.bottles if found.holds_saves}
    for game, bottle_id in sorted(plan.games.items()):
        path = layout.game_dir(plan.root, game)
        if bottle_id not in saves:
            remove.append(item(f"the record of {game}", path, home))
        elif args.delete_games:
            remove.append(item(f"the record of {game}, once you confirm {bottle_id}", path, home))
        else:
            keep.append(
                item(f"the record of {game}", path, home, f"it belongs to the kept bottle {bottle_id}")
            )
    return remove, keep


def describe(ctx: Any, args: Any, plan: Plan) -> dict[str, Any]:
    """The plan as the user sees it: what goes, what stays and why, what stops first, what stays untouched."""
    home, state = ctx.home, ctx.state
    remove, keep = [], []
    for path, what in {**plan.paths, **plan.last}.items():
        remove.append(item(what, path, home))
    for entry in plan.launchers:
        remove.append(item("launcher (only while unchanged)", entry_path(state, entry), home))
    for entry in plan.caches:
        remove.append(item("D3DMetal shader cache", entry_path(state, entry), home))
    for entry in plan.formulae:
        name = str(entry["id"]).partition(":")[2]
        if entry.get("pinned"):
            remove.append(item(pin_what(name), None, home))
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
    records = _game_records(plan, args, home)
    remove += records[0]
    keep += records[1]
    if plan.downloads:
        keep.append(item("downloads", plan.downloads, home, "--keep-downloads"))
    if plan.crossover_bottles:
        keep.append(item("CrossOver bottles", plan.crossover_bottles, home, CROSSOVER_WHY))
    for name in plan.foreign:
        keep.append(item("not gameport's", os.path.join(plan.root, name), home, "gameport did not make it"))
    if plan.kept_layout:
        keep.append(item("layout.json", plan.kept_layout, home, KEPT_LAYOUT_WHY))
    for entry in plan.outside:
        why = (
            "gameport removes only launchers and D3DMetal cache folders outside its root; remove it yourself"
        )
        keep.append(item(f"{entry.get('kind')} {entry.get('id')}", entry_path(state, entry), home, why))
    if plan.default_link:
        remove.append(item("the link to the custom root, once the root is empty", plan.default_link, home))
    if plan.stage0_note:
        remove.append(item("./setup's note of what it installed, not yet recorded", plan.stage0_note, home))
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
