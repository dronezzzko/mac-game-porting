"""`gameport uninstall` (DESIGN 4.5, D-39): lock, plan, confirm, stop the running bottles, then remove only
what gameport owns, every deletion through host.remove (links are removed, never followed).

1. The global lock (LOCKED 91), then the plan from the manifest and the root; --dry-run stops there with 0.
2. The user types `uninstall` at a terminal, or passed `--confirm uninstall`; otherwise NEEDS_CONFIRMATION
   (20) and nothing changes. With --delete-games each bottle is confirmed by its id, typed or with
   `--confirm <id>`.
3. Running bottles are stopped cleanly (a game with WM_CLOSE first, Steam with `steam.exe -shutdown`); one
   that keeps running is BOTTLE_BUSY (92). The plan is then worked out again, because stopping a game
   records the D3DMetal cache folders its run made.
4. Removal: confirmed bottles, unchanged launchers, owned D3DMetal cache folders, the pin setup put on an
   owned formula, owned formulae (only with --remove-brew-formulae and only while nothing else uses them),
   then the root's own entries, layout.json last. Kept bottles stay in bottles/ with their games/<id> records
   and a README. layout.json stays while anything that is not gameport's stays, so the root stays gameport's
   and its commands, ./setup included, still run there. What cannot be removed is listed:
   UNINSTALL_INCOMPLETE (95), with layout.json, and the manifest and logs unless they are what failed, kept so
   a rerun can finish.

`./setup --uninstall` runs this command with the same options.
"""

from __future__ import annotations

import argparse
import os
from typing import Any

from gameport import bottle as bottle_mod
from gameport import brew, gptk_mount, layout, uninstall_plan, winerun
from gameport import setup_peers as peers
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.state import UNINSTALL_README_START, unlink_default_root
from gameport.uninstall_plan import Plan, item

WORD = "uninstall"
CONFIRM_STEP = {
    "text": "Run bin/gameport uninstall in Terminal and type uninstall, or add --confirm uninstall yourself.",
    "command": "gameport uninstall",
}


def confirm(ctx: Any, args: argparse.Namespace) -> list[str]:
    """The user's confirmation; returns the --confirm values that are left for bottle ids."""
    values = list(args.confirm or [])
    if WORD in values:
        values.remove(WORD)
        return values
    if not ctx.interactive:
        raise GameportError(
            "NEEDS_CONFIRMATION",
            "uninstall needs your confirmation; nothing was removed",
            next_step=CONFIRM_STEP,
        )
    if not ctx.ui.confirm_word(WORD, "Uninstall gameport as shown above?"):
        raise GameportError("NEEDS_CONFIRMATION", "uninstall was not confirmed; nothing was removed")
    return values


def doomed_bottles(ctx: Any, args: argparse.Namespace, plan: Plan, values: list[str]) -> set[str]:
    """The bottles to delete: the self-test bottle, plus with --delete-games each one confirmed by its id."""
    doomed = {found.id for found in plan.bottles if not found.holds_saves}
    keep = [found for found in plan.bottles if found.holds_saves]
    if not args.delete_games or not keep:
        return doomed
    if ctx.interactive:
        for found in keep:
            question = f"Delete the bottle {found.id} and the saved games inside it?"
            if ctx.ui.confirm_word(found.id, question, confirmed=values):
                doomed.add(found.id)
        return doomed
    picked = {found.id for found in keep if found.id in values}
    if not picked:
        raise GameportError(
            "NEEDS_CONFIRMATION",
            "--delete-games deletes only the bottles confirmed with --confirm <id>, and none was; nothing "
            "was removed",
            next_step={"text": "Add --confirm <id> for each bottle to delete, or run it in Terminal."},
            choices=[found.id for found in keep],
        )
    return doomed | picked


def game_of(plan: Plan, bottle_id: str) -> str:
    return next((game for game, bid in sorted(plan.games.items()) if bid == bottle_id), bottle_id)


def stop_step(plan: Plan, found: uninstall_plan.Bottle) -> dict[str, Any]:
    """How the user stops a bottle that would not quit: its game, Steam, or a self-test that is running."""
    if found.kind == "store":
        return {"command": "gameport store steam stop"}
    if found.kind == "selftest":
        return {"text": "A self-test is running in it; wait for it to finish, then run uninstall again."}
    return {
        "text": "Quit the game, then run uninstall again.",
        "command": f"gameport game stop {game_of(plan, found.id)}",
    }


def stop_store(ctx: Any, record: dict[str, Any]) -> None:
    """The store client's own quit (`steam.exe -shutdown`, O5), then wineserver -w and, after its timeout, -k;
    a bottle that still runs afterwards is BOTTLE_BUSY in stop_bottles."""
    try:
        peers.call(peers.STORE_STOP, ctx, record, peers.call(peers.STORE_DATA))
    except GameportError as err:
        if err.name != "TIMEOUT":
            raise


def stop_bottles(ctx: Any, plan: Plan) -> list[str]:
    """Stop every running bottle before its engine goes: a game by its quit flow, Steam by its own shutdown,
    a self-test bottle by wineserver -k."""
    stopped = []
    for found in plan.bottles:
        if not found.running or found.record is None:
            continue
        if found.kind == "game":
            peers.call(peers.STOP_GAME, ctx, game_of(plan, found.id))
        elif found.kind == "store":
            stop_store(ctx, found.record)
        else:
            winerun.stop_server(ctx.state, found.record)
        if winerun.is_busy(ctx.state, found.record):
            raise GameportError(
                "BOTTLE_BUSY",
                f"the bottle {found.id} is still running after gameport asked it to quit; nothing was "
                "removed",
                next_step=stop_step(plan, found),
                data={"bottle": found.id},
            )
        stopped.append(found.id)
    return stopped


class Remover:
    """Carries out a confirmed plan and reports what was removed, kept and left."""

    def __init__(self, ctx: Any, args: argparse.Namespace, plan: Plan, doomed: set[str]) -> None:
        self.ctx, self.args, self.plan, self.doomed = ctx, args, plan, doomed
        self.state, self.host, self.home = ctx.state, ctx.host, ctx.home
        self.removed: list[dict[str, Any]] = []
        self.kept: list[dict[str, Any]] = []
        self.left: list[dict[str, Any]] = []
        self.gone_ids: set[str] = set()
        self.warnings: list[str] = []

    def remove(self, what: str, path: str, entry_id: str | None = None) -> bool:
        try:
            self.host.remove(path)
        except (GameportError, OSError) as exc:
            reason = exc.message if isinstance(exc, GameportError) else str(exc)
            self.left.append(item(what, path, self.home, reason))
            return False
        self.removed.append(item(what, path, self.home))
        if entry_id:
            self.gone_ids.add(entry_id)
        return True

    def bottles(self) -> None:
        kept = set()
        for found in self.plan.bottles:
            if found.id not in self.doomed:
                kept.add(found.id)
                why = "its saved games are inside; delete it with --delete-games --confirm " + found.id
                self.kept.append(item(f"bottle {found.id}", found.path, self.home, why))
                continue
            try:
                with bottle_mod.locked(self.state, found.id, command="uninstall"):
                    self.remove(f"bottle {found.id}", found.path)
            except GameportError as err:
                self.left.append(item(f"bottle {found.id}", found.path, self.home, err.message))
        folder = layout.bottles_dir(self.state.root)
        if not kept and os.path.isdir(folder) and not os.listdir(folder):
            self.remove("the bottles folder", folder)
        for game, bottle_id in sorted(self.plan.games.items()):
            path = layout.game_dir(self.state.root, game)
            if bottle_id in kept:
                self.kept.append(
                    item(
                        f"the record of {game}", path, self.home, f"it belongs to the kept bottle {bottle_id}"
                    )
                )
            else:
                self.remove(f"the record of {game}", path)

    def outside(self) -> None:
        state = self.state
        for entry in self.plan.launchers:
            path = uninstall_plan.entry_path(state, entry)
            what = f"launcher {entry.get('id')}"
            if path is None or not os.path.lexists(path):
                self.gone_ids.add(entry["id"])
                continue
            try:
                removed = bool(peers.call(peers.LAUNCHER_REMOVE, self.ctx, entry))
            except GameportError as err:
                self.left.append(item(what, path, self.home, err.message))
                continue
            if removed:
                self.removed.append(item(what, path, self.home))
                self.gone_ids.add(entry["id"])
            else:
                why = (
                    "it changed since gameport made it (or is not gameport's): remove it yourself if you wish"
                )
                self.left.append(item(what, path, self.home, why))
        for entry in self.plan.caches:
            path = uninstall_plan.entry_path(state, entry) or ""
            if not os.path.lexists(path):
                self.gone_ids.add(entry["id"])
            else:
                self.remove("D3DMetal shader cache", path, entry["id"])
        if self.plan.stage0_note and os.path.isfile(self.plan.stage0_note):
            self.host.allow(self.plan.stage0_note, tree=False)
            self.remove("./setup's note of what it installed", self.plan.stage0_note)
        for entry in self.plan.outside:
            path = uninstall_plan.entry_path(state, entry)
            if path is None or not os.path.lexists(path):
                self.gone_ids.add(entry["id"])
                continue
            why = "gameport removes only launchers and D3DMetal caches outside its root; remove it yourself"
            self.left.append(item(f"{entry.get('kind')} {entry.get('id')}", path, self.home, why))

    def record_pin(self, formula: str, report: dict[str, Any] | None) -> None:
        if report is None:
            return
        what = uninstall_plan.pin_what(formula)
        if report["unpinned"]:
            self.removed.append(item(what, None, self.home))
        else:
            self.left.append(item(what, None, self.home, report["reason"], report["command"]))

    def formulae(self) -> None:
        for entry in self.plan.formulae:
            formula = str(entry["id"]).partition(":")[2]
            name = f"Homebrew formula {formula}"
            if not self.args.remove_brew_formulae:
                self.record_pin(formula, brew.unpin_owned(self.host, entry))
                why = "add --remove-brew-formulae to remove it, if nothing else uses it"
                self.kept.append(item(name, None, self.home, why, uninstall_plan.formula_command(entry)))
                continue
            report = brew.remove_formula(self.host, entry)
            if report.get("unpinned"):
                self.removed.append(item(uninstall_plan.pin_what(formula), None, self.home))
            if report["removed"]:
                self.removed.append(item(name, None, self.home, report.get("reason")))
                self.gone_ids.add(entry["id"])
            else:
                self.left.append(item(name, None, self.home, report.get("reason"), report.get("command")))

    def root_paths(self) -> None:
        self.warnings += gptk_mount.detach_stale(self.host, self.state.root)
        for path, what in self.plan.paths.items():
            self.remove(what, path)
        for folder, what in self.plan.emptied.items():
            if os.path.isdir(folder) and not os.path.islink(folder) and not os.listdir(folder):
                self.remove(what, folder)
        for path in self.plan.readme:
            self.remove("the earlier README", path)
        if self.plan.downloads:
            self.kept.append(item("downloads", self.plan.downloads, self.home, "--keep-downloads"))
        if self.plan.crossover_bottles:
            why = uninstall_plan.CROSSOVER_WHY
            self.kept.append(item("CrossOver bottles", self.plan.crossover_bottles, self.home, why))
        for name in self.plan.foreign:
            self.kept.append(
                item(
                    "not gameport's",
                    os.path.join(self.state.root, name),
                    self.home,
                    "gameport did not make it",
                )
            )
        if self.plan.kept_layout:
            why = uninstall_plan.KEPT_LAYOUT_WHY
            self.kept.append(item("layout.json", self.plan.kept_layout, self.home, why))

    def keep_record(self) -> None:
        """Something is left: the manifest keeps what is not gone and the logs stay, so a rerun can finish."""
        manifest = self.state.manifest()
        kept = []
        for entry in manifest.entries:
            path = uninstall_plan.entry_path(self.state, entry)
            within = path is not None and uninstall_plan.inside(path, self.state.root)
            if entry.get("id") in self.gone_ids or (within and not os.path.lexists(path or "")):
                continue
            kept.append(entry)
        manifest.data["entries"] = kept
        if os.path.isfile(self.state.path("manifest.json")):
            manifest.save()

    def readme_text(self) -> str:
        lines = [f"{UNINSTALL_README_START}{utc_iso()}. These were kept here:", ""]
        lines += [
            f"  {entry['what']}: {entry['path'] or ''} ({entry['why']})"
            for entry in self.kept
            if entry["path"]
        ]
        foreign = any(entry["what"] == "not gameport's" for entry in self.kept)
        lines += [
            "",
            "A bottle's saved games are inside it, under prefix/drive_c/users/crossover.",
            "Run ./setup in the gameport folder to install gameport again; it uses what is kept here.",
            *(
                [
                    "Files that are not gameport's are listed above, and gameport leaves them alone. While "
                    "they are here, layout.json stays too, so this folder is still gameport's: ./setup and "
                    "every gameport command still work here. To remove layout.json as well, move those files "
                    "out, then run gameport uninstall again."
                ]
                if foreign
                else []
            ),
            "To delete a kept bottle and its saved games: gameport uninstall --delete-games --confirm <id>",
        ]
        return "\n".join(lines) + "\n"

    def finish_root(self) -> str | None:
        """Nothing is left: the state goes too, layout.json last and only once the rest is gone, so a root
        that still holds some of it stays gameport's for a rerun. A root that keeps things gets a README
        (never in place of a README.txt of the user's: gameport's earlier one is gone by now); an empty one
        goes."""
        root = self.state.root
        for path, what in self.plan.last.items():
            if self.left and os.path.basename(path) == uninstall_plan.LAYOUT_JSON:
                return None
            self.remove(what, path)
        if os.path.isdir(root) and os.listdir(root):
            readme = os.path.join(root, uninstall_plan.README)
            return None if os.path.lexists(readme) else self.host.write_text(readme, self.readme_text())
        if os.path.isdir(root) and not self.remove("the gameport root", root):
            return None
        link = self.plan.default_link
        if link and unlink_default_root(self.host, self.home, expected_target=root):
            self.removed.append(item("the link to the custom root", link, self.home))
        return None

    def launcher_folder(self) -> None:
        folder = self.plan.launcher_dir
        if folder and os.path.isdir(folder) and not os.path.islink(folder) and not os.listdir(folder):
            self.remove("the launcher folder", folder)

    def run(self) -> dict[str, Any]:
        self.bottles()
        self.outside()
        self.formulae()
        self.root_paths()
        readme = None
        if self.left:
            self.keep_record()
        else:
            readme = self.finish_root()
        self.launcher_folder()
        return {
            "removed": self.removed,
            "kept": self.kept,
            "left": self.left,
            "warnings": self.warnings,
            "readme": redact(readme, self.home) if readme else None,
            "never_touched": [
                item(what, path, self.home, how) for what, path, how in uninstall_plan.NEVER_TOUCHED
            ],
        }


def report_lines(report: dict[str, Any]) -> list[str]:
    out = []
    for title, key in (("removed", "removed"), ("kept", "kept"), ("left", "left")):
        for entry in report[key]:
            where = f" ({entry['path']})" if entry["path"] else ""
            why = f": {entry['why']}" if entry["why"] else ""
            out.append(f"{title}: {entry['what']}{where}{why}")
    return out


def _uninstall(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    plan = uninstall_plan.build(ctx, args)
    shown = uninstall_plan.describe(ctx, args, plan)
    for line in uninstall_plan.lines(shown):
        ctx.ui.out(line)
    if plan.empty():
        return {"plan": shown, "message": "Nothing of gameport's is installed here; nothing was changed."}
    if args.dry_run:
        return {"plan": shown, "message": "This is what uninstall would do; nothing was changed."}
    values = confirm(ctx, args)
    doomed = doomed_bottles(ctx, args, plan, values)
    stopped = stop_bottles(ctx, plan)
    if stopped:
        ctx.state.manifest(reload=True)
        plan = uninstall_plan.build(ctx, args)
    report = Remover(ctx, args, plan, doomed).run()
    for line in report_lines(report):
        ctx.ui.out(line)
    return {"plan": shown, "stopped": stopped, **report}


def run(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    if os.path.isdir(ctx.state.root):
        with ctx.state.global_lock(ctx.command):
            result = _uninstall(ctx, args)
    else:
        result = _uninstall(ctx, args)
    if result.get("left"):
        left = result["left"]
        raise GameportError(
            "UNINSTALL_INCOMPLETE",
            f"uninstall removed what it could, but {len(left)} item(s) are left",
            evidence=[f"{entry['what']}: {entry['path'] or ''} ({entry['why']})" for entry in left],
            data=result,
        )
    if "message" in result:
        return result
    kept = [entry for entry in result["kept"] if entry["what"].startswith("bottle ")]
    text = "gameport is uninstalled."
    if kept:
        folder = redact(layout.bottles_dir(ctx.state.root), ctx.home)
        text += f" {len(kept)} bottle(s) with their saved games are kept in {folder}."
    return {**result, "message": text}
