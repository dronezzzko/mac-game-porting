"""`gameport uninstall` through cli.main: only what gameport owns goes, bottles stay unless confirmed one by
one, running bottles stop first, a changed launcher is left (95), and nothing changes without a confirmation.

The installed state is built at test time: bottlekit's World (engines, a WineHost that plays Wine and its
wineserver) with real bottles, a manifest like DESIGN 4.4's, a launcher bundle, D3DMetal cache folders under a
temporary DARWIN_USER_CACHE_DIR, and FakeMac's Homebrew (test_doctor). The launcher and launch modules are
stand-ins with the contracts the launcher builder implements.
"""

from __future__ import annotations

import io
import json
import os
import sys
import types
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir, tree_snapshot
from tests.unit.bottlekit import GPTK, GPTK_ENGINE, HOST_ENV, NONE_ENGINE, RUNTIME, WineHost, World
from tests.unit.test_doctor import FakeMac
from tests.unit.test_store_steam import TASKS

from gameport import bottle, brew, cli, helpers_build, layout, runlogs, state, system
from gameport import store_steam_client as steam_client
from gameport.state import State

APP = "Demo Game.app"
OWNED_CACHE = "Demo Game.exe"
STORE = "store-steam"
PIN = "the pin setup put on Homebrew formula winetricks"


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


class UninstallHost(WineHost):
    """WineHost plus FakeMac's Homebrew and a Steam client: while its prefix is in `steam`, steam.exe shows in
    `tasklist /FO CSV` and keeps `wineserver -w` waiting until `steam.exe -shutdown` (test_store_steam)."""

    def __init__(self, scenarios: list | None = None, *, mac: FakeMac, **kwargs: Any) -> None:
        super().__init__(scenarios, **kwargs)
        self.mac = mac
        self.steam: set[str] = set()
        self.refused: set[str] = set()

    def remove(self, path: str) -> bool:
        """Host.remove, except that removing a path in `refused` fails with EPERM, as macOS does for a
        protected folder."""
        if os.path.abspath(path) in self.refused:
            raise PermissionError(1, "Operation not permitted", path)
        return super().remove(path)

    def _steam(self, argv: list[str], env: dict) -> tuple[int, bytes, bytes, bool] | None:
        name, prefix = os.path.basename(argv[0]), os.path.realpath(env.get("WINEPREFIX", "/"))
        if name == "wine" and argv[1:3] == [steam_client.STEAM_WIN, "-shutdown"]:
            self.steam.discard(prefix)
            return 0, b"", b"", False
        if name == "wine" and argv[1:2] == ["tasklist"]:
            rows = TASKS if prefix in self.steam else TASKS.splitlines(keepends=True)[0]
            return 0, rows.encode(), b"", False
        if name == "wineserver" and argv[1] == "-w":
            if prefix in self.steam:
                return -9, b"", b"", True
            self.running.discard(prefix)
        return None

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        matched = any(
            s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios
        )
        answer = None if matched else self.mac.answer(argv) or self._steam(argv, env)
        if answer is None:
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        return answer


def write(path: str, data: bytes = b"data") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


class UninstallCase(unittest.TestCase):
    def setUp(self) -> None:
        self.world = World(self)
        self.root, self.home = self.world.root, self.world.home
        self.mac = FakeMac(self)
        self.mac.installed["winetricks"] = "20260125"
        self.mac.pinned.add("winetricks")
        self.cache = make_dir(self, "darwin-cache")
        self.scenarios = [
            {"argv_prefix": [state.GETCONF, "DARWIN_USER_CACHE_DIR"], "stdout": self.cache + "/"}
        ]
        self.env = {**HOST_ENV, "HOME": self.home, "GAMEPORT_ROOT": self.root}
        self.hosts: list[UninstallHost] = []
        self.stops: list[str] = []
        self.stop_works = True
        self.changed_launcher = False
        self.cache_at_stop: str | None = None
        self.steam: set[str] = set()
        self.refused: set[str] = set()
        launcher = types.ModuleType("gameport.launcher")
        launcher.remove_owned = self.remove_owned  # type: ignore[attr-defined]
        launch = types.ModuleType("gameport.launch")
        launch.stop_game = self.stop_game  # type: ignore[attr-defined]
        patcher = mock.patch.dict(sys.modules, {"gameport.launcher": launcher, "gameport.launch": launch})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.populate()

    def populate(self) -> None:
        world, root = self.world, self.root
        world.bottle("demo")
        world.bottle("_selftest", kind="selftest", exe=None)
        self.save = write(
            world.prefix("demo", "drive_c", "users", "crossover", "AppData", "Local", "Demo", "save.dat")
        )
        self.app = os.path.join(self.home, "Applications", "Gameport", APP)
        write(os.path.join(self.app, "Contents", "Info.plist"), b"GameportGameId demo")
        self.owned_cache = write(os.path.join(self.cache, "d3dm", OWNED_CACHE, "shaders.cache"))
        self.other_cache = write(os.path.join(self.cache, "d3dm", "Other.exe", "shaders.cache"))
        self.download = write(os.path.join(layout.downloads_dir(root), "a" * 64))
        write(os.path.join(root, "logs", "cli", "earlier-setup.log"))
        write(os.path.join(layout.helpers_dir(root, "key"), "gp-winlist.exe"), b"MZ")
        write(layout.game_local(root, "demo"), json.dumps({"bottle": "demo"}).encode())
        write(layout.game_recipe(root, "demo"), b"{}")
        world.state.write_tool_pointer()
        manifest = world.state.manifest()
        for entry in (
            {"id": "system:clt", "kind": "system", "owned": False, "version": "27.2.0.0.1792721180"},
            {"id": "homebrew", "kind": "homebrew", "owned": False, "preexisting": True, "version": "7.0.14"},
            {
                "id": "brew:winetricks",
                "kind": "brew-formula",
                "owned": True,
                "preexisting": False,
                "version": "20260125",
                "pinned": True,
            },
            {
                "id": f"runtime:{RUNTIME}",
                "kind": "dir",
                "owned": True,
                "path": layout.runtime_dir(root, RUNTIME),
            },
            {"id": f"download:{'a' * 64}", "kind": "file", "owned": True, "path": self.download},
            {"id": f"gptk:{GPTK}", "kind": "dir", "owned": True, "path": layout.gptk_dir(root, GPTK)},
            {
                "id": f"engine:{GPTK_ENGINE}",
                "kind": "dir",
                "owned": True,
                "path": layout.engine_dir(root, GPTK_ENGINE),
            },
            {
                "id": f"engine:{NONE_ENGINE}",
                "kind": "link",
                "owned": True,
                "path": layout.engine_dir(root, NONE_ENGINE),
            },
            {
                "id": "launcher:demo",
                "kind": "app-bundle",
                "owned": True,
                "path": self.app,
                "bundle_id": "local.gameport.demo",
            },
            {
                "id": "external:d3dm-cache:demo",
                "kind": "external-cache",
                "owned": True,
                "path": f"$DARWIN_USER_CACHE_DIR/d3dm/{OWNED_CACHE}",
            },
        ):
            manifest.add_entry(entry)

    def remove_owned(self, ctx: Any, entry: dict) -> bool:
        path = ctx.state.expand_manifest_path(entry["path"])
        if self.changed_launcher:
            return False
        ctx.host.remove(path)
        return True

    def stop_game(self, ctx: Any, game_id: str, *, force: bool = False) -> dict:
        """launch.stop_game's contract; like it, a stopped run records the shader-cache folders it made."""
        self.stops.append(game_id)
        if self.cache_at_stop:
            before = runlogs.cache_listing(ctx.state)
            write(os.path.join(self.cache, "d3dm", self.cache_at_stop, "shaders.cache"))
            runlogs.record_new_cache(ctx.state, game_id, before)
        if self.stop_works:
            self.world.host.running.discard(os.path.realpath(layout.bottle_prefix(self.root, game_id)))
        return {"stopped": self.stop_works}

    def factory(self, **kwargs: Any) -> UninstallHost:
        host = UninstallHost(self.scenarios, mac=self.mac, **kwargs)
        host.running = self.world.host.running
        host.registry = self.world.host.registry
        host.steam = self.steam
        host.refused = self.refused
        self.hosts.append(host)
        return host

    def run_cli(self, *argv: str, stdin: io.StringIO | None = None, tty: bool = False) -> tuple[int, dict]:
        out = Tty() if tty else io.StringIO()
        err = io.StringIO()
        code = cli.main(
            ["--json", *argv],
            environ=self.env,
            stdin=stdin or io.StringIO(),
            stdout=out,
            stderr=err,
            host_factory=self.factory,
            cwd=self.home,
        )
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["code"], code, err.getvalue())
        return code, envelope

    def everything(self) -> dict:
        """The root (less each command's own log and lock files), the launcher folder and the cache."""
        own = ("state/locks", "logs/cli/")
        root = {k: v for k, v in tree_snapshot(self.root).items() if not k.startswith(own) or "earlier" in k}
        return {
            "root": root,
            "apps": tree_snapshot(os.path.join(self.home, "Applications")),
            "cache": tree_snapshot(self.cache),
        }

    def brew_changes(self) -> list[list[str]]:
        return [
            a
            for h in self.hosts
            for a in h.commands()
            if a[0] == self.mac.brew and a[1] in ("uninstall", "unpin")
        ]


class OwnedOnlyTest(UninstallCase):
    def test_uninstall_owned_only(self) -> None:
        before = self.everything()
        code, env = self.run_cli("uninstall")
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))
        self.assertIn("nothing was removed", env["message"])
        self.assertEqual(env["next_step"]["command"], "gameport uninstall")
        self.assertEqual(self.everything(), before, "nothing changes without the confirmation")
        code, env = self.run_cli("uninstall", "--dry-run")
        self.assertEqual(code, 0)
        plan = env["data"]["plan"]
        self.assertIn("the Wine runtimes", [item["what"] for item in plan["remove"]])
        self.assertIn(PIN, [item["what"] for item in plan["remove"]])
        self.assertIn("bottle demo", [item["what"] for item in plan["keep"]])
        self.assertIn("Homebrew itself", [item["what"] for item in plan["never_touched"]])
        self.assertEqual(self.everything(), before, "a dry run changes nothing")
        self.assertEqual(self.brew_changes(), [], "a dry run unpins nothing")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (0, "OK"), env)
        self.assertEqual(sorted(os.listdir(self.root)), ["README.txt", "bottles", "games"])
        self.assertEqual(
            os.listdir(layout.bottles_dir(self.root)), ["demo"], "the self-test bottle holds no saves"
        )
        self.assertTrue(os.path.isfile(self.save), "the game's saved games are kept")
        self.assertEqual(os.listdir(layout.games_dir(self.root)), ["demo"])
        self.assertFalse(os.path.lexists(os.path.join(self.home, "Applications", "Gameport")))
        self.assertFalse(os.path.exists(os.path.dirname(self.owned_cache)), "the owned D3DMetal cache goes")
        self.assertTrue(os.path.isfile(self.other_cache), "an entry gameport does not own stays")
        self.assertEqual(
            self.brew_changes(),
            [[self.mac.brew, "unpin", "winetricks"]],
            "no formula is removed without --remove-brew-formulae; only the pin setup put on it goes",
        )
        self.assertEqual((self.mac.pinned, self.mac.installed.get("winetricks")), (set(), "20260125"))
        self.assertIn(PIN, [item["what"] for item in env["data"]["removed"]])
        kept = {item["what"]: item for item in env["data"]["kept"]}
        self.assertEqual(
            kept["Homebrew formula winetricks"]["command"], f"{self.mac.brew} uninstall --formula winetricks"
        )
        with open(os.path.join(self.root, "README.txt"), encoding="utf-8") as handle:
            readme = handle.read()
        self.assertIn("bottle demo", readme)
        self.assertIn("./setup", readme)
        self.assertIn("1 bottle(s)", env["message"])
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, "a second uninstall finds only the kept bottle")
        self.assertTrue(os.path.isfile(self.save))

    def test_setups_stage0_note_is_listed_and_removed(self) -> None:
        note = os.path.join(self.home, *system.STAGE0_NOTE)
        os.makedirs(os.path.dirname(note), exist_ok=True)
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("rosetta:prompt\n")
        code, env = self.run_cli("uninstall", "--dry-run")
        listed = [
            i
            for i in env["data"]["plan"]["remove"]
            if i["path"] == "~/Library/Caches/gameport-stage0-installed"
        ]
        self.assertEqual((code, len(listed)), (0, 1), env["data"]["plan"]["remove"])
        self.assertTrue(os.path.isfile(note), "a dry run removes nothing")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(note))
        self.assertTrue(os.path.isdir(os.path.dirname(note)), "only the note goes, not ~/Library/Caches")

    def test_the_readme_says_gameport_leaves_what_is_not_its_own_alone(self) -> None:
        stray = os.path.join(self.root, "notes.txt")
        with open(stray, "w", encoding="utf-8") as handle:
            handle.write("mine")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        with open(os.path.join(self.root, "README.txt"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("notes.txt", text)
        self.assertIn("gameport leaves them alone", text)
        self.assertNotIn("(45)", text, "setup no longer refuses this folder")
        self.assertTrue(os.path.isfile(os.path.join(self.root, "layout.json")))

    def test_remove_brew_formulae_only_when_nothing_uses_them(self) -> None:
        self.mac.dependents["winetricks"] = ["some-other-formula"]
        code, env = self.run_cli("uninstall", "--confirm", "uninstall", "--remove-brew-formulae")
        self.assertEqual((code, env["name"]), (95, "UNINSTALL_INCOMPLETE"), env)
        self.assertIn("still used by some-other-formula", " ".join(env["data"]["evidence"]))
        self.assertEqual(
            self.brew_changes(),
            [[self.mac.brew, "unpin", "winetricks"]],
            "the pin setup put on it goes, although the formula stays",
        )
        self.assertNotIn("winetricks", self.mac.pinned)
        self.assertIn(PIN, [item["what"] for item in env["data"]["removed"]])
        self.assertTrue(
            os.path.isfile(os.path.join(self.root, "layout.json")), "the record stays for a rerun"
        )
        remaining = State(self.root, self.world.host, home=self.home).manifest()
        self.assertIsNotNone(remaining.find("brew:winetricks"))
        self.assertIsNone(remaining.find(f"runtime:{RUNTIME}"))
        self.assertTrue(os.listdir(os.path.join(self.root, "logs", "cli")), "the logs stay")
        self.mac.dependents.clear()
        code, env = self.run_cli("uninstall", "--confirm", "uninstall", "--remove-brew-formulae")
        self.assertEqual(code, 0, env)
        self.assertEqual(
            self.brew_changes(),
            [[self.mac.brew, "unpin", "winetricks"], [self.mac.brew, "uninstall", "--formula", "winetricks"]],
        )
        self.assertNotIn("winetricks", self.mac.installed)

    def test_formulae_an_install_pulled_in_are_removed_after_it(self) -> None:
        manifest = self.world.state.manifest()
        primary = manifest.find("brew:winetricks")
        manifest.remove_entry("brew:winetricks")
        for name, version in (("cabextract", "1.12"), ("p7zip", "17.06")):
            self.mac.installed[name] = version
            entry = brew.formula_entry(
                name, owned=True, version=version, is_pinned=False, dependency_of="winetricks"
            )
            manifest.add_entry(entry)
        manifest.add_entry(primary)
        manifest.save()
        code, env = self.run_cli("uninstall", "--confirm", "uninstall", "--remove-brew-formulae")
        self.assertEqual(code, 0, env)
        self.assertEqual(
            self.brew_changes(),
            [
                [self.mac.brew, "unpin", "winetricks"],
                [self.mac.brew, "uninstall", "--formula", "winetricks"],
                [self.mac.brew, "uninstall", "--formula", "cabextract"],
                [self.mac.brew, "uninstall", "--formula", "p7zip"],
            ],
        )
        for name in ("winetricks", "cabextract", "p7zip"):
            self.assertNotIn(name, self.mac.installed)

    def test_a_pin_that_cannot_be_removed_is_left(self) -> None:
        self.mac.refused.add("unpin")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (95, "UNINSTALL_INCOMPLETE"), env)
        left = {item["what"]: item for item in env["data"]["left"]}
        self.assertEqual(sorted(left), [PIN])
        self.assertEqual(left[PIN]["command"], f"{self.mac.brew} unpin winetricks")
        self.assertIn("rc 1", left[PIN]["why"])
        self.assertEqual(self.mac.pinned, {"winetricks"})
        remaining = State(self.root, self.world.host, home=self.home).manifest()
        self.assertIsNotNone(remaining.find("brew:winetricks"), "the record stays for a rerun")
        self.mac.refused.clear()
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.mac.pinned, set())

    def test_a_pin_gameport_did_not_make_stays(self) -> None:
        manifest = self.world.state.manifest()
        manifest.add_entry({**manifest.find("brew:winetricks"), "pinned": False})
        code, env = self.run_cli("uninstall", "--dry-run")
        self.assertNotIn(PIN, [item["what"] for item in env["data"]["plan"]["remove"]])
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.brew_changes(), [])
        self.assertEqual(self.mac.pinned, {"winetricks"}, "a pin of your own stays")

    def test_adopted_formulae_and_homebrew_are_never_removed(self) -> None:
        manifest = self.world.state.manifest()
        manifest.add_entry({**manifest.find("brew:winetricks"), "owned": False, "preexisting": True})
        code, env = self.run_cli("uninstall", "--confirm", "uninstall", "--remove-brew-formulae")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.brew_changes(), [])
        self.assertIn("winetricks", self.mac.installed)

    def test_keep_downloads(self) -> None:
        code, env = self.run_cli("uninstall", "--confirm", "uninstall", "--keep-downloads")
        self.assertEqual(code, 0, env)
        self.assertTrue(os.path.isfile(self.download))
        self.assertEqual(os.listdir(os.path.join(self.root, "cache")), ["downloads"])
        self.assertIn("downloads", [item["what"] for item in env["data"]["kept"]])


class OwnershipTest(UninstallCase):
    """SEC-02: in bin/, cache/ and games/ only gameport's own entries go; the plan names every game record."""

    def populate(self) -> None:
        super().populate()
        root = self.root
        self.mine = [
            write(os.path.join(root, "README.md"), b"my readme\n"),
            write(os.path.join(root, "bin", "backup.sh"), b"#!/bin/sh\necho mine\n"),
            write(os.path.join(root, "cache", "notes.txt"), b"my notes\n"),
            write(os.path.join(root, "games", "Desperados Copy", "Game.exe"), b"MZ my own copy"),
            write(os.path.join(root, "games", "old-saves", "slot1.sav"), b"save"),
        ]
        self.theirs = [
            os.path.join(root, *parts)
            for parts in (
                ("README.md",),
                ("bin", "backup.sh"),
                ("cache", "notes.txt"),
                ("games", "Desperados Copy"),
                ("games", "old-saves"),
            )
        ]
        toolchain = helpers_build.toolchain_dir(root, {"version": "20261117"})
        self.own = [
            write(layout.gst_registry(root, GPTK_ENGINE), b"registry"),
            write(layout.launcher_cache(root, "c" * 64), b"launcher"),
            write(os.path.join(toolchain, "bin", "clang"), b"clang"),
            write(layout.gptk_license_text(root, "b" * 64), b"licence"),
        ]
        write(layout.game_recipe(root, "old-game"), b"{}")

    def test_only_gameport_entries_go_and_the_plan_names_every_game_record(self) -> None:
        code, env = self.run_cli("uninstall", "--dry-run")
        self.assertEqual(code, 0, env)
        plan = env["data"]["plan"]
        removes = {item["what"]: item["path"] for item in plan["remove"]}
        self.assertEqual(removes["the record of old-game"], layout.game_dir(self.root, "old-game"))
        self.assertEqual(removes["the bin/gameport pointer"], layout.tool_pointer(self.root))
        keeps = [(item["what"], item["path"]) for item in plan["keep"]]
        self.assertIn(("the record of demo", layout.game_dir(self.root, "demo")), keeps)
        for path in self.theirs:
            self.assertIn(("not gameport's", path), keeps)
        code, env = self.run_cli("uninstall", "--delete-games", "--dry-run")
        removes = {item["what"]: item["path"] for item in env["data"]["plan"]["remove"]}
        self.assertEqual(
            removes["the record of demo, once you confirm demo"], layout.game_dir(self.root, "demo")
        )
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        for path in self.mine:
            self.assertTrue(os.path.isfile(path), path)
        for path in self.own:
            self.assertFalse(os.path.lexists(path), path)
        self.assertEqual(os.listdir(os.path.join(self.root, "bin")), ["backup.sh"])
        self.assertEqual(os.listdir(os.path.join(self.root, "cache")), ["notes.txt"])
        self.assertEqual(
            sorted(os.listdir(layout.games_dir(self.root))), ["Desperados Copy", "demo", "old-saves"]
        )
        with open(os.path.join(self.root, "README.txt"), encoding="utf-8") as handle:
            readme = handle.read()
        for path in self.theirs:
            self.assertIn(path, readme)

    def test_a_readme_txt_of_yours_is_never_replaced(self) -> None:
        theirs = write(os.path.join(self.root, "README.txt"), b"my notes\n")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertIn(("not gameport's", theirs), [(i["what"], i["path"]) for i in env["data"]["kept"]])
        with open(theirs, "rb") as handle:
            self.assertEqual(handle.read(), b"my notes\n")
        self.assertIsNone(env["data"]["readme"])


class KeptForeignTest(UninstallCase):
    """COR-02: uninstall and the root rule (state.stray_entries) agree on what is gameport's. A folder under
    bottles/ without bottle.json is not a bottle; while anything that is not gameport's stays, so does
    layout.json, and the commands the README offers still run in that root."""

    def readme(self) -> str:
        with open(os.path.join(self.root, "README.txt"), encoding="utf-8") as handle:
            return handle.read()

    def assert_the_root_stays_usable(self) -> None:
        layout_json = os.path.join(self.root, "layout.json")
        self.assertTrue(os.path.isfile(layout_json))
        self.assertIn("gameport leaves them alone", self.readme())
        self.assertNotIn("(45)", self.readme())
        self.assertEqual(self.run_cli("game", "list")[0], 0)
        code, env = self.run_cli("uninstall", "--delete-games", "--confirm", "uninstall", "--confirm", "demo")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(self.save), "the README's delete command works")
        self.assertTrue(os.path.isfile(layout_json), "what is not gameport's is still here")

    def test_a_file_of_yours_in_bin_keeps_the_root_gameports(self) -> None:
        mine = write(os.path.join(self.root, "bin", "backup.sh"), b"mine\n")
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        kept = [(item["what"], item["path"]) for item in env["data"]["kept"]]
        self.assertIn(("not gameport's", mine), kept)
        self.assertIn("layout.json", [what for what, _ in kept])
        self.assert_the_root_stays_usable()
        self.assertTrue(os.path.isfile(mine))

    def test_a_folder_under_bottles_without_bottle_json_is_not_a_bottle(self) -> None:
        backup = write(os.path.join(layout.bottles_dir(self.root), "backup", "prefix", "save.dat"), b"x")
        spaced = write(os.path.join(layout.bottles_dir(self.root), "My Backup", "save.dat"), b"y")
        code, env = self.run_cli("uninstall", "--dry-run")
        keeps = [(item["what"], item["path"]) for item in env["data"]["plan"]["keep"]]
        for name in ("backup", "My Backup"):
            self.assertIn(("not gameport's", os.path.join(layout.bottles_dir(self.root), name)), keeps)
        self.assertNotIn("bottle backup", [what for what, _ in keeps])
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(env["message"].count("1 bottle(s)"), 1, env["message"])
        self.assertIn("My Backup", self.readme())
        self.assert_the_root_stays_usable()
        self.assertTrue(os.path.isfile(backup) and os.path.isfile(spaced))

    def test_finders_file_in_bottles_is_gameports_to_remove(self) -> None:
        write(os.path.join(layout.bottles_dir(self.root), ".DS_Store"), b"finder")
        code, env = self.run_cli("uninstall", "--delete-games", "--confirm", "uninstall", "--confirm", "demo")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(self.root), "nothing of the user's was there, so the root goes")


class BottlesTest(UninstallCase):
    def test_delete_games_needs_each_id(self) -> None:
        source = make_dir(self, "game source")
        write(os.path.join(source, "Game.exe"), b"MZ")
        bottle.link_in_place(self.world.ctx, "demo", source)
        before = self.everything()
        code, env = self.run_cli("uninstall", "--delete-games", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))
        self.assertEqual([c["value"] for c in env["choices"]], ["demo"])
        self.assertEqual(self.everything(), before)
        code, env = self.run_cli("uninstall", "--delete-games", "--confirm", "uninstall", "--confirm", "demo")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(self.root), "nothing is left, so the root goes too")
        self.assertTrue(os.path.isfile(os.path.join(source, "Game.exe")), "the in-place source is untouched")

    def test_interactive_confirmations_are_typed(self) -> None:
        self.world.bottle("second", engine_id=NONE_ENGINE)
        stdin = Tty("uninstall\nno\nsecond\n")
        code, env = self.run_cli("uninstall", "--delete-games", stdin=stdin, tty=True)
        self.assertEqual(code, 0, env)
        self.assertEqual(
            sorted(os.listdir(layout.bottles_dir(self.root))), ["demo"], "only the typed id goes"
        )
        code, env = self.run_cli("uninstall", stdin=Tty("not now\n"), tty=True)
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))

    def test_running_bottles_are_stopped_first(self) -> None:
        self.world.run("demo")
        self.world.run("_selftest")
        self.stop_works = False
        before = self.everything()
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (92, "BOTTLE_BUSY"))
        self.assertEqual(env["next_step"]["command"], "gameport game stop demo")
        self.assertEqual(self.stops, ["demo"], "a game quits through its own quit flow")
        selftest_prefix = os.path.realpath(layout.bottle_prefix(self.root, "_selftest"))
        self.assertNotIn(selftest_prefix, self.world.host.running, "the self-test bottle got wineserver -k")
        self.assertEqual(self.everything(), before, "nothing is removed while a bottle runs")
        self.stop_works = True
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["stopped"], ["demo"])
        self.assertTrue(os.path.isfile(self.save))

    def test_a_running_steam_bottle_is_shut_down_cleanly(self) -> None:
        self.world.bottle(STORE, kind="store", exe=None, engine_id=NONE_ENGINE)
        prefix = os.path.realpath(layout.bottle_prefix(self.root, STORE))
        self.world.run(STORE)
        self.steam.add(prefix)
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        sent = [
            c["argv"][1:]
            for h in self.hosts
            for c in h.calls
            if os.path.realpath(c["env"].get("WINEPREFIX", "/")) == prefix and c["argv"][1:] != ["-k0"]
        ]
        self.assertIn([steam_client.STEAM_WIN, "-shutdown"], sent)
        self.assertNotIn(["-k"], sent, "Steam quits by itself; it is not killed")
        self.assertEqual(env["data"]["stopped"], [STORE])
        self.assertTrue(os.path.isdir(layout.bottle_dir(self.root, STORE)), "the Steam bottle is kept")

    def test_cache_folders_recorded_while_stopping_are_removed(self) -> None:
        self.world.run("demo")
        self.cache_at_stop = "Fresh Game.exe"
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.stops, ["demo"])
        self.assertFalse(os.path.lexists(os.path.join(self.cache, "d3dm", self.cache_at_stop)))
        self.assertTrue(os.path.isfile(self.other_cache), "an entry gameport does not own stays")


class LeftTest(UninstallCase):
    def test_a_changed_launcher_is_left(self) -> None:
        self.changed_launcher = True
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (95, "UNINSTALL_INCOMPLETE"), env)
        self.assertTrue(any("launcher:demo" in line for line in env["data"]["evidence"]))
        self.assertTrue(os.path.isdir(self.app), "a launcher the user changed is never removed")
        manifest = State(self.root, self.world.host, home=self.home).manifest()
        self.assertEqual(
            sorted(e["id"] for e in manifest.entries),
            ["brew:winetricks", "homebrew", "launcher:demo", "system:clt"],
        )
        self.changed_launcher = False
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(self.app))
        self.assertFalse(os.path.exists(os.path.join(self.root, "layout.json")))

    def test_an_owned_path_outside_the_root_is_left_until_it_is_gone(self) -> None:
        outside = make_dir(self, "outside")
        entry = {"id": "extra:folder", "kind": "dir", "owned": True, "path": outside}
        self.world.state.manifest().add_entry(entry)
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (95, "UNINSTALL_INCOMPLETE"), env)
        self.assertTrue(os.path.isdir(outside), "gameport never removes it")
        os.rmdir(outside)
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)

    def test_layout_json_goes_last_so_a_rerun_still_finds_the_root(self) -> None:
        self.refused.add(os.path.join(self.root, "logs"))
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (95, "UNINSTALL_INCOMPLETE"), env)
        self.assertEqual([item["what"] for item in env["data"]["left"]], ["the logs"])
        self.assertTrue(os.path.isfile(os.path.join(self.root, "layout.json")), "the root stays gameport's")
        self.refused.clear()
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(sorted(os.listdir(self.root)), ["README.txt", "bottles", "games"])

    def test_lock_held(self) -> None:
        with self.world.state.global_lock("gameport setup"):
            code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual((code, env["name"]), (91, "LOCKED"))
        self.assertTrue(os.path.isdir(layout.runtime_dir(self.root, RUNTIME)))


class RootTest(unittest.TestCase):
    def setUp(self) -> None:
        self.world = World(self)
        self.env = {**HOST_ENV, "HOME": self.world.home}

    def run_cli(self, *argv: str) -> tuple[int, dict]:
        out = io.StringIO()
        code = cli.main(
            ["--json", *argv], environ=self.env, stdin=io.StringIO(), stdout=out, stderr=io.StringIO()
        )
        return code, json.loads(out.getvalue())

    def test_nothing_installed(self) -> None:
        self.env["GAMEPORT_ROOT"] = os.path.join(self.world.r.base, "never set up")
        code, env = self.run_cli("uninstall")
        self.assertEqual(code, 0, env)
        self.assertIn("Nothing of gameport's", env["message"])
        self.assertFalse(os.path.exists(self.env["GAMEPORT_ROOT"]))

    def test_the_link_to_a_custom_root_goes_with_it(self) -> None:
        root = self.world.root
        for name in os.listdir(layout.bottles_dir(root)) if os.path.isdir(layout.bottles_dir(root)) else []:
            bottle.delete(self.world.ctx, name, confirmed=True)
        default = state.default_root(self.world.home)
        os.symlink(root, default)
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(root))
        self.assertFalse(os.path.lexists(default))


if __name__ == "__main__":
    unittest.main()
