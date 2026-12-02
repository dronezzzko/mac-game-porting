"""`gameport game ...` through cli.main (DESIGN 5.2): one change at a time through `game set` (2, 94), the
confirm and undo semantics the skills rely on, list, show, settings, history, deps, snapshot and restore,
launch and stop, and deleting a game only after its id is typed or --confirm is given (20)."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.gamekit import EXE, GAME, GPTK_ENGINE, NONE_ENGINE, WINDOW, GameWorld, Windows, write_run

from gameport import bottle, changes, gptk, launch_prep, launcher, layout, ledger, peers, recipe, runlogs
from gameport.errors import GameportError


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

    def test_keeping_a_move_to_gptk_clears_the_provisional_mark(self) -> None:
        world = GameWorld(self, engine=NONE_ENGINE)
        world.system()
        doc = recipe.load(world.root, GAME)
        doc["provisional"] = "gptk-absent"
        recipe.save(world.state, GAME, doc)
        changes.switch_engine(world.ctx, GAME, GPTK_ENGINE)
        code, env, _ = world.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual(code, 0, env)
        doc = recipe.load(world.root, GAME)
        self.assertEqual((doc["provisional"], doc["engine"]["requires"]), (None, ["d3dmetal"]))

    def test_a_confirm_on_a_gptk_bottle_clears_a_stale_provisional_mark(self) -> None:
        """A game moved to GPTK before that move cleared the mark keeps gptk-absent in its recipe; the next
        confirm, with no change pending, follows the bottle's engine."""
        doc = recipe.load(self.w.root, GAME)
        doc["provisional"] = "gptk-absent"
        recipe.save(self.w.state, GAME, doc)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual(code, 0, env)
        self.assertIsNone(recipe.load(self.w.root, GAME)["provisional"])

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

    def test_confirm_keep_keeps_the_change_and_leaves_the_verification(self) -> None:
        """A tuning keep, or "better" for a problem that is not about the menu, records no menu verdict, even
        when the last launch saw the window and proved D3DMetal."""
        write_run(
            self.w, {runlogs.LAUNCH_JSON: json.dumps({"window": {"seen": True}, "proof": {"proven": True}})}
        )
        self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--keep", "--main-menu", "yes")
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        self.assertEqual(ledger.pending(self.w.state, GAME)["key"], "hud.enabled", "nothing was kept")
        before = recipe.load(self.w.root, GAME)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--keep")
        self.assertEqual((code, env["data"]["kept"]["key"]), (0, "hud.enabled"), env)
        self.assertEqual(ledger.changes(self.w.state, GAME)[0]["result"], "kept")
        self.assertIsNone(ledger.pending(self.w.state, GAME))
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual(doc["settings"], {"hud.enabled": "on"})
        self.assertEqual((doc["verification"], doc["status"]), (before["verification"], before["status"]))
        self.assertEqual(doc["engine"], before["engine"])
        self.assertEqual([(h["change"], h["result"]) for h in doc["history"]], [("hud.enabled=on", "kept")])
        self.assertNotIn("reached", doc["history"][0]["evidence"])
        data = env["data"]
        self.assertEqual((data["main_menu"], data["status"]), ("unconfirmed", "untested"))
        self.assertIn("kept", env["message"])

    def test_confirm_keep_on_a_working_game_adds_no_menu_entry(self) -> None:
        self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.w.cli("--json", "game", "set", GAME, "cpu.advertise_avx=on")
        before = recipe.load(self.w.root, GAME)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--keep")
        self.assertEqual(code, 0, env)
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual((doc["status"], doc["verification"]), ("working", before["verification"]))
        self.assertEqual([h["result"] for h in doc["history"]], ["confirmed", "kept"])
        self.assertEqual((env["data"]["main_menu"], env["data"]["status"]), ("reached", "working"))

    def test_confirm_keep_without_a_pending_change_records_nothing(self) -> None:
        path = layout.game_recipe(self.w.root, GAME)
        with open(path, "rb") as handle:
            before = handle.read()
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--keep")
        self.assertEqual((code, env["data"]["kept"]), (0, None))
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), before)
        self.assertEqual(ledger.changes(self.w.state, GAME), [])

    def test_undo_follows_into_the_recipe(self) -> None:
        real, received = changes.undo_last, []

        def undo_last(ctx, bottle_id, handlers=None, *, confirm):
            received.append(confirm)
            return real(ctx, bottle_id, handlers)

        self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")
        with mock.patch.object(changes, "undo_last", undo_last):
            code, env, _ = self.w.cli("--json", "game", "undo", GAME)
            self.assertEqual((code, env["data"]["undone"]["key"]), (0, "hud.enabled"))
            doc = recipe.load(self.w.root, GAME)
            self.assertEqual((doc["settings"], doc["history"][-1]["result"]), ({}, "undone"))
            code, env, _ = self.w.cli("--json", "game", "undo", GAME)
            self.assertEqual((code, env["name"]), (96, "NOTHING_TO_UNDO"))
        self.assertEqual(received, [[], []])

    def test_undo_hands_the_typed_confirmation_to_the_change_module(self) -> None:
        """An undo that puts a snapshot back rolls saved games back too, so changes.undo_last gets the ids the
        user typed with --confirm; when it refuses, the recipe stays as it was."""
        seen = []
        undone = {
            "seq": 1,
            "kind": "deps",
            "key": "vcrun2022",
            "before": None,
            "after": "installed",
            "at": None,
        }

        def undo_last(ctx, bottle_id, handlers=None, *, confirm):
            seen.append((bottle_id, confirm, sorted(handlers or {})))
            if GAME not in confirm:
                raise GameportError("NEEDS_CONFIRMATION", f"{bottle_id} was not typed: nothing was undone")
            return {"bottle": bottle_id, "undone": undone, "message": "undid change 1"}

        before = recipe.load(self.w.root, GAME)
        with mock.patch.object(changes, "undo_last", undo_last):
            code, env, _ = self.w.cli("--json", "game", "undo", GAME)
            self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))
            self.assertEqual(recipe.load(self.w.root, GAME), before)
            code, env, _ = self.w.cli("--json", "game", "undo", GAME, "--confirm", GAME)
            self.assertEqual((code, env["data"]["undone"]["key"]), (0, "vcrun2022"), env)
        self.assertEqual(seen, [(GAME, [], ["fix"]), (GAME, [GAME], ["fix"])])
        self.assertEqual(recipe.load(self.w.root, GAME)["history"][-1]["result"], "undone")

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


class UndoKeptEngineTest(unittest.TestCase):
    """An undo of a kept engine change puts back what the keep wrote into the recipe: engine.requires and the
    provisional mark, so a game moved back to its +none engine launches and is listed for GPTK again."""

    def setUp(self) -> None:
        self.w = GameWorld(self, engine=NONE_ENGINE)
        self.w.system()
        doc = recipe.load(self.w.root, GAME)
        doc["provisional"], doc["engine"]["requires"] = "gptk-absent", []
        recipe.save(self.w.state, GAME, doc)

    def engine_part(self) -> tuple[object, object]:
        doc = recipe.load(self.w.root, GAME)
        return doc["provisional"], doc["engine"]["requires"]

    def move_to_gptk_and_back(self, *verdict: str) -> None:
        code, env, _ = self.w.cli("--json", "game", "set", GAME, f"engine={GPTK_ENGINE}")
        self.assertEqual(code, 0, env)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, *verdict)
        self.assertEqual(code, 0, env)
        self.assertEqual(self.engine_part(), (None, ["d3dmetal"]))
        code, env, _ = self.w.cli("--json", "game", "undo", GAME)
        self.assertEqual(code, 0, env)

    def assert_back_on_the_fallback(self) -> None:
        record = bottle.load(self.w.state, GAME)
        self.assertEqual(record["engine"], NONE_ENGINE)
        self.assertEqual(self.engine_part(), ("gptk-absent", []))
        self.assertEqual([g["id"] for g in gptk.provisional_games(self.w.state)], [GAME])
        launch_prep.check_gptk(self.w.ctx, record, recipe.load(self.w.root, GAME))

    def test_keep_then_undo(self) -> None:
        self.move_to_gptk_and_back("--keep")
        self.assert_back_on_the_fallback()

    def test_main_menu_no_then_undo(self) -> None:
        self.move_to_gptk_and_back("--main-menu", "no")
        self.assert_back_on_the_fallback()

    def test_a_keep_recorded_before_the_values_were_follows_the_engine(self) -> None:
        """A keep recorded without the recipe's earlier values: requires follows the engine, and the mark
        comes back on a +none engine when port's pick for a GPTK engine is D3DMetal."""
        record = bottle.load(self.w.state, GAME)
        bottle.save(self.w.state, dict(record, auto_backend={"gptk": "d3dmetal", "none": "dxvk"}))
        self.w.cli("--json", "game", "set", GAME, f"engine={GPTK_ENGINE}")
        self.w.cli("--json", "game", "confirm", GAME, "--keep")
        path = ledger.path(self.w.state, GAME)
        with open(path, encoding="utf-8") as handle:
            items = [json.loads(line) for line in handle.read().splitlines()]
        self.assertTrue(any("recipe_before" in item for item in items), "the keep records the earlier values")
        with open(path, "w", encoding="utf-8") as handle:
            for item in items:
                item.pop("recipe_before", None)
                handle.write(json.dumps(item) + "\n")
        code, env, _ = self.w.cli("--json", "game", "undo", GAME)
        self.assertEqual(code, 0, env)
        self.assert_back_on_the_fallback()

    def test_undo_of_a_kept_move_off_gptk_needs_d3dmetal_again(self) -> None:
        world = GameWorld(self)
        world.system()
        world.cli("--json", "game", "set", GAME, f"engine={NONE_ENGINE}")
        world.cli("--json", "game", "confirm", GAME, "--keep")
        doc = recipe.load(world.root, GAME)
        self.assertEqual((doc["provisional"], doc["engine"]["requires"]), (None, []))
        code, env, _ = world.cli("--json", "game", "undo", GAME)
        self.assertEqual(code, 0, env)
        doc = recipe.load(world.root, GAME)
        self.assertEqual((doc["provisional"], doc["engine"]["requires"]), (None, ["d3dmetal"]))

    def test_undo_of_a_pending_move_leaves_the_recipe_as_it_was(self) -> None:
        self.w.cli("--json", "game", "set", GAME, f"engine={GPTK_ENGINE}")
        code, env, _ = self.w.cli("--json", "game", "undo", GAME)
        self.assertEqual(code, 0, env)
        self.assert_back_on_the_fallback()

    def test_a_gptk_rollback_that_undoes_a_kept_move_puts_the_recipe_back(self) -> None:
        """`gptk rollback --game` undoes the newest engine change through the same ledger undo as `game undo`
        (changes.rollback_engine), so the recipe follows the same way."""
        self.move_to_gptk_and_keep()
        code, env, _ = self.w.cli("--json", "gptk", "rollback", "--game", GAME)
        self.assertEqual(code, 0, env)
        self.assertIn("undone", env["data"])
        self.assert_back_on_the_fallback()
        self.assertIn("undone", recipe.load(self.w.root, GAME)["history"][-1]["result"])

    def move_to_gptk_and_keep(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "set", GAME, f"engine={GPTK_ENGINE}")
        self.assertEqual(code, 0, env)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--keep")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.engine_part(), (None, ["d3dmetal"]))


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

    def test_delete_removes_only_folders_directly_below_the_shader_cache(self) -> None:
        """A cache entry of the game whose path is not one folder in $DARWIN_USER_CACHE_DIR/d3dm/ is never
        deleted: not the shared folder itself, not a path that climbs out of it, not a nested one, not a home
        folder."""
        shared = os.path.join(self.w.cache, "d3dm")
        ours = os.path.join(shared, EXE)
        os.makedirs(ours)
        kept = {
            "all": ("$DARWIN_USER_CACHE_DIR/d3dm/", os.path.join(shared, "GalaxyClient.exe")),
            "up": ("$DARWIN_USER_CACHE_DIR/d3dm/../precious", os.path.join(self.w.cache, "precious")),
            "nested": ("$DARWIN_USER_CACHE_DIR/d3dm/Other.exe/x", os.path.join(shared, "Other.exe", "x")),
            "saves": ("~/Documents/My Saves", os.path.join(self.w.home, "Documents", "My Saves")),
        }
        entries = {EXE: f"$DARWIN_USER_CACHE_DIR/d3dm/{EXE}", **{k: path for k, (path, _) in kept.items()}}
        for _, folder in kept.values():
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "mine.txt"), "w") as handle:
                handle.write("not gameport's")
        manifest = self.w.state.manifest()
        for name, path in entries.items():
            entry = {
                "id": runlogs.cache_id(GAME, name),
                "kind": "external-cache",
                "owned": True,
                "path": path,
            }
            manifest.add_entry({**entry, "game": GAME})
        code, env, _ = self.w.cli("--json", "game", "delete", GAME, "--confirm", GAME)
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(ours))
        for _, folder in kept.values():
            self.assertTrue(os.path.isfile(os.path.join(folder, "mine.txt")), folder)
        self.assertEqual(env["data"]["cache_removed"], [entries[EXE]])
        left = sorted(path for path, _ in kept.values())
        self.assertEqual(sorted(env["data"]["cache_left"]), left)
        self.assertIn("not a D3DMetal cache folder", env["message"])
        self.w.state.manifest(reload=True)
        self.assertEqual(sorted(e["path"] for e in runlogs.cache_entries(self.w.state, GAME)), left)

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
