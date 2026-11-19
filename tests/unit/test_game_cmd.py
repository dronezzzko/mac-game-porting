"""`gameport game ...` through cli.main (DESIGN 5.2): one change at a time through `game set` (2, 94), the
confirm and undo semantics the skills rely on, list, show, settings, history, deps, snapshot and restore,
launch and stop, and deleting a game only after its id is typed or --confirm is given (20)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.gamekit import EXE, GAME, GPTK_ENGINE, WINDOW, GameWorld, Windows

from gameport import launcher, layout, ledger, peers, recipe, runlogs


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()

    def test_one_change_at_a_time(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "set", GAME, "hud.enabled=on", "d3dmetal.max_fps=60")
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        self.assertIn("one KEY=VALUE", env["message"])
        code, env, _ = self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        self.assertEqual((code, env["data"]["result"], env["data"]["after"]), (0, "pending", "on"))
        lines = ledger.lines(self.w.state, GAME)
        code, env, _ = self.w.cli("--json", "game", "set", GAME, "d3dmetal.max_fps=60")
        self.assertEqual((code, env["name"]), (94, "CONFLICT"))
        self.assertEqual(env["data"]["pending"]["key"], "hud.enabled")
        self.assertEqual(ledger.lines(self.w.state, GAME), lines, "the refused change wrote nothing")
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")
        self.assertEqual((code, env["data"]["kept"]["key"]), (0, "hud.enabled"))
        code, env, _ = self.w.cli("--json", "game", "set", GAME, "d3dmetal.max_fps=60")
        self.assertEqual(code, 0, env)

    def test_confirm_yes_keeps_and_records_the_main_menu(self) -> None:
        self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual((code, env["data"]["main_menu"], env["data"]["status"]), (0, "reached", "working"))
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual(doc["settings"], {"hud.enabled": "on"})
        self.assertEqual([h["result"] for h in doc["history"]], ["kept", "confirmed"])
        self.assertEqual(doc["history"][0]["change"], "hud.enabled=on")
        self.assertEqual(doc["verification"]["main_menu"], "reached")
        self.assertEqual(doc["verification"]["checked_on"]["macos"], "27.3")
        self.assertEqual(doc["engine"]["tested_with"], GPTK_ENGINE)
        self.assertEqual(ledger.changes(self.w.state, GAME)[0]["result"], "kept")

    def test_confirm_no_keeps_it_as_better(self) -> None:
        self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")
        self.assertEqual((code, env["data"]["main_menu"]), (0, "not-reached"))
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual((doc["status"], doc["history"][-1]["result"]), ("unconfirmed", "kept"))
        self.assertIn("not reached yet", doc["history"][-1]["evidence"])
        self.assertIsNone(doc["engine"]["tested_with"])

    def test_confirm_without_a_change_records_the_menu(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual((code, env["data"]["kept"]), (0, None))
        self.assertEqual(recipe.load(self.w.root, GAME)["status"], "working")

    def test_undo_follows_into_the_recipe(self) -> None:
        self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")
        code, env, _ = self.w.cli("--json", "game", "undo", GAME)
        self.assertEqual((code, env["data"]["undone"]["key"]), (0, "hud.enabled"))
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual((doc["settings"], doc["history"][-1]["result"]), ({}, "undone"))
        code, env, _ = self.w.cli("--json", "game", "undo", GAME)
        self.assertEqual((code, env["name"]), (96, "NOTHING_TO_UNDO"))

    def test_list_show_settings_history(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "list")
        self.assertEqual([g["id"] for g in env["data"]["games"]], [GAME])
        code, env, _ = self.w.cli("--json", "game", "show", GAME)
        data = env["data"]
        self.assertEqual(
            (data["mode"], data["in_place"], data["exe"], data["backend"]), ("copy", False, EXE, "d3dmetal")
        )
        self.assertTrue(data["source"].startswith(self.w.r.base) or data["source"].startswith("~"))
        code, env, _ = self.w.cli("--json", "game", "settings", GAME)
        keys = {row["key"]: row for row in env["data"]["settings"]}
        self.assertEqual(keys["hud.enabled"]["value"], "off")
        self.assertEqual(keys["d3dmetal.frame_generation"]["status"], "experimental")
        code, env, _ = self.w.cli("--json", "game", "history", GAME)
        self.assertEqual((code, env["data"]["changes"], env["data"]["recipe_history"]), (0, [], []))
        code, env, _ = self.w.cli("--json", "game", "show", "missing")
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))

    def test_deps_delegate_to_the_dependency_module(self) -> None:
        calls = []
        listing = mock.patch.object(
            peers, "list_deps", lambda ctx, game: calls.append(("list", game)) or {"deps": []}
        )
        adding = mock.patch.object(
            peers,
            "add_dep",
            lambda ctx, game, verb, **options: calls.append(("add", game, verb, options)) or {},
        )
        with listing, adding:
            self.assertEqual(self.w.cli("--json", "game", "deps", GAME, "list")[0], 0)
            self.assertEqual(self.w.cli("--json", "game", "deps", GAME, "add", "vcrun2022")[0], 0)
            flag = ("--accept-installer-eula",)
            self.assertEqual(self.w.cli("--json", "game", "deps", GAME, "add", "corefonts", *flag)[0], 0)
        self.assertEqual(
            calls,
            [
                ("list", GAME),
                ("add", GAME, "vcrun2022", {"accept_license": False}),
                ("add", GAME, "corefonts", {"accept_license": True}),
            ],
        )
        code, env, _ = self.w.cli("--json", "game", "deps", GAME, "add")
        self.assertEqual(code, 2)
        code, env, _ = self.w.cli("--json", "game", "deps", GAME, "list", "--accept-installer-eula")
        self.assertEqual((code, env["message"]), (2, "game deps: --accept-installer-eula only goes with add"))

    def test_a_dependency_licence_needs_the_flag_or_the_prompt(self) -> None:
        """Through the CLI without a terminal: 25 with the exact command that accepts the licence."""
        brew = ["/opt/homebrew/bin/brew", "list", "--versions", "winetricks"]
        self.w.host.add(brew, stdout="winetricks 20260125\n")
        code, env, _ = self.w.cli("--json", "--non-interactive", "game", "deps", GAME, "add", "corefonts")
        self.assertEqual((code, env["name"]), (25, "NEEDS_INSTALLER_EULA"))
        expected = f"gameport game deps {GAME} add corefonts --accept-installer-eula"
        self.assertEqual(env["next_step"]["command"], expected)
        self.assertIn("TrueType core fonts", env["data"]["license"]["name"])
        self.assertEqual(ledger.changes(self.w.state, GAME), [])

    def test_snapshot_and_restore(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "snapshot", GAME)
        name = env["data"]["snapshot"]
        code, env, _ = self.w.cli("--json", "game", "restore", GAME, name)
        self.assertEqual((code, env["data"]["result"]), (0, "pending"))

    def test_launch_test_and_stop_through_the_cli(self) -> None:
        self.w.spawn_game(hangs=True)
        self.w.peers(windows=Windows(self.w.clock, [WINDOW]))
        code, env, _ = self.w.cli("--json", "game", "launch", GAME, "--test", "--", "-skipintro")
        self.assertEqual((code, env["name"]), (23, "NEEDS_VISUAL_CHECK"))
        self.assertEqual(env["data"]["window"]["class"], "UnityWndClass")
        self.assertEqual(self.w.spawned()[0]["argv"][-1], "-skipintro")
        code, env, _ = self.w.cli("--json", "game", "stop", GAME)
        self.assertEqual((code, env["data"]["running"]), (0, False))
        code, env, _ = self.w.cli("--json", "game", "logs", GAME, "--last", "1")
        self.assertEqual(env["data"]["runs"][0]["mode"], "test")


class DeleteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()
        self.bottle = layout.bottle_dir(self.w.root, GAME)
        self.game = layout.game_dir(self.w.root, GAME)

    def assert_kept(self) -> None:
        self.assertTrue(os.path.isdir(self.bottle))
        self.assertTrue(os.path.isfile(layout.game_recipe(self.w.root, GAME)))

    def test_delete_needs_confirmation(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "delete", GAME)
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))
        self.assertIn("saved games", env["message"])
        self.assertEqual(env["next_step"]["command"], f"gameport game delete {GAME} --confirm {GAME}")
        self.assert_kept()
        code, env, _ = self.w.cli("--json", "game", "delete", GAME, "--confirm", "other")
        self.assertEqual(code, 20)
        self.assert_kept()

    def test_delete_with_confirm_removes_bottle_cache_and_launcher(self) -> None:
        before = tree_snapshot(self.w.source)
        cache = os.path.join(self.w.cache, "d3dm", EXE)
        os.makedirs(cache)
        self.w.state.manifest().add_entry(
            {
                "id": runlogs.cache_id(GAME, EXE),
                "kind": "external-cache",
                "owned": True,
                "path": f"$DARWIN_USER_CACHE_DIR/d3dm/{EXE}",
                "game": GAME,
            }
        )
        app = os.path.join(self.w.r.launcher_dir, "Demo Game.app")
        os.makedirs(os.path.join(app, "Contents"))
        with open(os.path.join(app, "Contents", "Info.plist"), "wb") as handle:
            handle.write(b"x")
        self.w.state.manifest().add_entry(
            {
                "id": launcher.manifest_id(GAME),
                "kind": "app-bundle",
                "owned": True,
                "path": app,
                "game": GAME,
                "tree_sha256": "changed-by-the-user",
            }
        )
        code, env, _ = self.w.cli("--json", "game", "delete", GAME, "--confirm", GAME)
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(self.bottle))
        self.assertFalse(os.path.exists(self.game))
        self.assertFalse(os.path.exists(cache))
        self.assertTrue(os.path.isdir(os.path.join(self.w.cache, "d3dm", "GalaxyClient.exe")), "not ours")
        self.assertTrue(os.path.isdir(app), "a changed launcher is left")
        self.assertEqual(len(env["data"]["kept"]), 1)
        self.assertEqual(tree_snapshot(self.w.source), before)

    def test_delete_at_a_terminal(self) -> None:
        code, _, _ = self.w.cli("game", "delete", GAME, stdin="nope\n", tty=True)
        self.assertEqual(code, 20)
        self.assert_kept()
        code, _, err = self.w.cli("game", "delete", GAME, stdin=f"{GAME}\n", tty=True)
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(self.bottle))

    def test_a_running_game_is_not_deleted(self) -> None:
        self.w.run(GAME)
        code, env, _ = self.w.cli("--json", "game", "delete", GAME, "--confirm", GAME)
        self.assertEqual((code, env["name"]), (92, "BOTTLE_BUSY"))
        self.assert_kept()


if __name__ == "__main__":
    unittest.main()
