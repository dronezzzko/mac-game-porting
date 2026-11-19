"""Copy and in-place ports through cli.main on real temporary folders (DESIGN 7.4, 14.2): what a copy
records, idempotent reruns, a full disk and a changing source part-way, --verify-copy, the g: drive, the
launch at a terminal, an interrupted copy that resumes, a chain of links out of the game folder and a copy
that fails the isolation check (SEC-05), --recipe FILE and curated recipes, B2's real recipe module, and
DESIGN 14.2's test_source_never_written. A PortHost plays Wine and cp."""

from __future__ import annotations

import errno
import json
import os
import shutil
import stat
import unittest

from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE
from tests.unit.portkit import (
    D3D11,
    INNO,
    UNITY,
    PortWorld,
    installs,
    read_json,
    read_only,
    recipe_doc,
    times,
    tree_snapshot,
)
from tests.unit.test_filetree_links import plant_chain

from gameport import bottle, changes, layout, ledger
from gameport.errors import REPO_DIR
from gameport.host import CP


class CopyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = PortWorld(self)

    def test_a_copy_port_records_everything_and_reruns_as_a_no_op(self) -> None:
        folder = self.p.game(UNITY)
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["data"]["id"], env["data"]["mode"]), (0, "my-game", "copy"), env)
        copied = self.p.drive_c("my-game", "Games", "My Game")
        self.assertEqual(tree_snapshot(copied), tree_snapshot(folder))
        record = self.p.bottle("my-game")
        self.assertEqual(
            (record["state"], record["exe"], record["engine"]), ("ready", "Game.exe", GPTK_ENGINE)
        )
        self.assertEqual(record["auto_backend"], {"gptk": "d3dmetal", "none": "dxvk"})
        self.assertEqual([b["key"] for b in ledger.baselines(self.p.w.state, "my-game")], ["auto_backend"])
        (made,) = self.p.recipes
        self.assertEqual(
            (made["mode"], made["exe_relpath"], made["game_dir"]), ("copy", "Game.exe", "C:\\Games\\My Game")
        )
        self.assertEqual((made["source_path"], made["bottle_id"]), (folder, "my-game"))
        self.assertEqual(made["inspection"]["port"]["folder"], copied)
        self.assertEqual(env["data"]["exe_windows"], "C:\\Games\\My Game\\Game.exe")
        self.assertEqual(self.p.record("my-game")["copy"]["files"], 3)
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual(code, 0, env)
        self.assertEqual({s["status"] for s in env["data"]["steps"]}, {"skipped"})
        self.assertEqual(len(self.p.recipes), 1)

    def test_a_rerun_keeps_what_the_user_changed_later(self) -> None:
        """A finished port reruns as a no-op: a kept engine switch and a kept or pending setting stay as the
        user left them, and no baseline line is added."""
        recipe = os.path.join(self.p.base, "shared.json")
        with open(recipe, "w", encoding="utf-8") as handle:
            json.dump(recipe_doc(settings={"hud.enabled": True}), handle)
        options = ("--yes", "--recipe", recipe, "--", self.p.game(UNITY))
        self.assertEqual(self.p.port(*options)[0], 0)
        ctx = self.p.context()
        changes.switch_engine(ctx, "my-game", NONE_ENGINE)
        changes.keep_pending(ctx, "my-game")
        changes.set_value(ctx, "my-game", "hud.enabled", "off")
        lines = ledger.baselines(ctx.state, "my-game")
        code, env, _ = self.p.port(*options)
        self.assertEqual(code, 0, env)
        self.assertEqual({s["status"] for s in env["data"]["steps"]}, {"skipped"})
        record = self.p.bottle("my-game")
        self.assertEqual(
            (record["engine"], record["settings"].get("hud.enabled", "off")), (NONE_ENGINE, "off")
        )
        self.assertEqual(ledger.baselines(ctx.state, "my-game"), lines)
        self.assertEqual(ledger.pending(ctx.state, "my-game")["key"], "hud.enabled")

    def test_a_finished_port_shows_the_engine_its_bottle_runs_on_now(self) -> None:
        """The plan and the result of a finished port's rerun name the bottle's engine after a later switch,
        and say that the game is already ported, not that an earlier port continues."""
        folder = self.p.game(UNITY)
        self.assertEqual(self.p.port("--yes", "--", folder)[0], 0)
        ctx = self.p.context()
        changes.switch_engine(ctx, "my-game", NONE_ENGINE)
        changes.keep_pending(ctx, "my-game")
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual(code, 0, env)
        lines = env["data"]["lines"]
        self.assertIn(f"Bottle: my-game on the engine {NONE_ENGINE}", lines)
        self.assertTrue(any("already ported as my-game" in line for line in lines), lines)
        self.assertFalse(any("continues" in line for line in lines), lines)
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["data"]["engine"]), (0, NONE_ENGINE), env)

    def test_a_bottle_made_again_gets_its_baseline_again(self) -> None:
        folder = self.p.game(UNITY)
        self.assertEqual(self.p.port("--yes", "--", folder)[0], 0)
        shutil.rmtree(layout.bottle_dir(self.p.root, "my-game"))
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual(code, 0, env)
        statuses = {s["name"]: s["status"] for s in env["data"]["steps"]}
        self.assertEqual((statuses["bottle-my-game"], statuses["baseline"]), ("done", "done"))
        self.assertEqual(self.p.bottle("my-game")["auto_backend"], {"gptk": "d3dmetal", "none": "dxvk"})

    def test_a_finished_port_reruns_even_on_a_full_disk(self) -> None:
        folder = self.p.game(UNITY)
        self.assertEqual(self.p.port("--yes", "--", folder)[0], 0)
        self.p.free = 1024
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["steps"][2], {"name": "copy", "status": "skipped"})

    def test_enospc_mid_copy(self) -> None:
        folder = self.p.game(UNITY)

        def full(argv: list[str]) -> tuple[int, bytes, bytes, bool]:
            os.makedirs(argv[-1])
            shutil.copy2(os.path.join(folder, "Game.exe"), argv[-1])
            return 1, b"", f"cp: {argv[-1]}/UnityPlayer.dll: {os.strerror(errno.ENOSPC)}".encode(), False

        self.p.cp_hook = lambda argv: full(argv) if "-R" in argv and "Games" in argv[-1] else None
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["name"], env["step"]), (44, "DISK_SPACE", "copy"))
        games = self.p.drive_c("my-game", "Games")
        self.assertEqual(os.listdir(games), [])
        self.assertEqual(self.p.bottle("my-game")["state"], "ready")
        self.p.cp_hook = None
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual(code, 0, env)
        self.assertEqual(os.listdir(games), ["My Game"])

    def test_a_source_that_changes_during_the_copy_is_36(self) -> None:
        folder = self.p.game(UNITY)

        def grows(argv: list[str]) -> None:
            if "-R" in argv and "Games" in argv[-1]:
                with open(os.path.join(folder, "new.sav"), "wb") as handle:
                    handle.write(b"written meanwhile")

        self.p.cp_hook = lambda argv: grows(argv)
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["name"], env["step"]), (36, "SOURCE_CHANGED", "copy"))
        self.assertEqual(os.listdir(self.p.drive_c("my-game", "Games")), [])

    def test_verify_copy_catches_a_changed_byte(self) -> None:
        folder = self.p.game(UNITY)

        def corrupt(argv: list[str]) -> tuple[int, bytes, bytes, bool]:
            shutil.copytree(argv[-2], argv[-1], symlinks=True)
            path = os.path.join(argv[-1], "Game_Data", "globalgamemanagers.assets")
            with open(path, "r+b") as handle:
                handle.write(b"y")
            return 0, b"", b"", False

        self.p.cp_hook = lambda argv: corrupt(argv) if "-R" in argv and "Games" in argv[-1] else None
        code, env, _ = self.p.port("--yes", "--verify-copy", "--", folder)
        self.assertEqual((code, env["name"]), (89, "COPY_VERIFY_FAILED"))
        self.assertIn("changed Game_Data/globalgamemanagers.assets: sha256 differs", env["data"]["evidence"])
        self.assertEqual(os.listdir(self.p.drive_c("my-game", "Games")), [])

    def test_in_place_maps_the_g_drive(self) -> None:
        folder = self.p.game(UNITY)
        code, env, _ = self.p.port("--yes", "--in-place", "--", folder)
        self.assertEqual((code, env["data"]["mode"]), (0, "in-place"), env)
        link = os.path.join(layout.bottle_dosdevices(self.p.root, "my-game"), "g:")
        self.assertEqual(os.path.realpath(link), folder)
        self.assertEqual(self.p.bottle("my-game")["in_place"], {"drive": "g:", "target": folder})
        (made,) = self.p.recipes
        self.assertEqual((made["mode"], made["game_dir"]), ("in-place", "G:\\"))
        self.assertFalse(os.path.exists(self.p.drive_c("my-game", "Games", "My Game")))

    def test_a_terminal_port_launches_once_unless_no_launch(self) -> None:
        code, env, _ = self.p.port("--yes", "--", self.p.game(UNITY), stdin="")
        self.assertEqual((code, env["data"]["launch"]), (0, {"launched": "my-game"}))
        self.assertEqual(self.p.launches, [("my-game", {"test": True})])
        code, env, _ = self.p.port("--yes", "--no-launch", "--", self.p.game(UNITY, name="Second"), stdin="")
        self.assertEqual((code, len(self.p.launches)), (0, 1))

    def test_an_interrupted_copy_is_cleaned_up_and_resumes(self) -> None:
        folder = self.p.game(UNITY)

        def interrupted(argv: list[str]) -> None:
            if "-R" in argv and "Games" in argv[-1]:
                os.makedirs(argv[-1])
                raise KeyboardInterrupt

        self.p.cp_hook = interrupted
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["name"]), (130, "INTERRUPTED"))
        self.assertEqual(os.listdir(self.p.drive_c("my-game", "Games")), [])
        self.p.cp_hook = None
        code, env, _ = self.p.port("--resume", "my-game", "--plan-only")
        self.assertEqual((code, env["data"]["pending"]), (0, ["copy", "baseline", "recipe"]))
        code, env, _ = self.p.port("--resume", "my-game")
        self.assertEqual(code, 0, env)
        statuses = {s["name"]: s["status"] for s in env["data"]["steps"]}
        self.assertEqual((statuses["bottle-my-game"], statuses["copy"]), ("skipped", "done"))

    def chained_game(self) -> tuple[str, list[str]]:
        """A game folder whose links climb out by a chain (p1 -> deep/q/.., p2 -> p1/..) to a folder the
        kernel really opens through leak; returns the folder and those links as "path -> target"."""
        folder = self.p.game(UNITY)
        secret = os.path.join(self.p.base, "secret")
        os.makedirs(secret)
        with open(os.path.join(secret, "private.txt"), "w", encoding="utf-8") as handle:
            handle.write("not the game's\n")
        leaving = plant_chain(folder, 2, "/secret")
        with open(os.path.join(folder, "leak", "private.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "not the game's\n")
        return folder, sorted(f"{rel} -> {os.readlink(os.path.join(folder, rel))}" for rel in leaving)

    def test_a_chain_of_links_out_of_the_game_folder_needs_the_opt_in(self) -> None:
        folder, leaving = self.chained_game()
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["name"]), (24, "NEEDS_OPT_IN"), env)
        self.assertEqual(sorted(env["data"]["links"]), leaving)
        code, env, _ = self.p.port("--yes", "--allow-foreign-source", "--", folder)
        self.assertEqual(code, 0, env)
        record = self.p.record("my-game")["copy"]
        self.assertEqual((sorted(record["left_out"]), record["done"]), (["leak", "p1", "p2"], True))
        copy = self.p.drive_c("my-game", "Games", "My Game")
        self.assertEqual(sorted(os.listdir(copy)), ["Game.exe", "Game_Data", "UnityPlayer.dll", "deep"])
        self.assertEqual(os.readlink(os.path.join(copy, "deep", "q")), "..", "a link inside is kept")
        state = self.p.w.state
        self.assertEqual(bottle.isolation_violations(state, bottle.load(state, "my-game")), [])

    def test_in_place_a_chain_of_links_out_needs_the_opt_in(self) -> None:
        folder, leaving = self.chained_game()
        code, env, _ = self.p.port("--yes", "--in-place", "--", folder)
        self.assertEqual((code, env["name"]), (24, "NEEDS_OPT_IN"), env)
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)), "refused before any bottle")
        code, env, _ = self.p.port("--plan-only", "--in-place", "--allow-foreign-source", "--", folder)
        self.assertEqual(code, 0, env)
        warned = [line for line in env["data"]["warnings"] if "can follow this link out" in line]
        self.assertEqual(sorted(line.split(": ", 1)[1] for line in warned), leaving)

    def test_a_copy_that_fails_the_isolation_check_is_neither_published_nor_recorded(self) -> None:
        """The game folder changes between the link check and the copy (a link is retargeted out of it): the
        isolation check runs on the partial copy before the rename, removes it and records nothing, so a
        resume copies again instead of skipping to a bottle that every launch would refuse."""
        folder = self.p.game(UNITY)
        os.symlink("Game_Data", os.path.join(folder, "Saves"))

        def retargeted(argv: list[str]) -> tuple[int, bytes, bytes, bool]:
            shutil.copytree(argv[-2], argv[-1], symlinks=True)
            os.remove(os.path.join(argv[-1], "Saves"))
            os.symlink(self.p.home, os.path.join(argv[-1], "Saves"))
            return 0, b"", b"", False

        self.p.cp_hook = lambda argv: retargeted(argv) if "-R" in argv and "Games" in argv[-1] else None
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["name"], env["step"]), (80, "WINE_FAILED", "copy"), env)
        (line,) = env["data"]["links"]
        self.assertTrue(line.endswith("Games/My Game.partial/Saves -> ~"), line)
        self.assertEqual(os.listdir(self.p.drive_c("my-game", "Games")), [])
        self.assertFalse((self.p.record("my-game").get("copy") or {}).get("done"))
        code, env, _ = self.p.port("--resume", "my-game", "--plan-only")
        self.assertEqual((code, env["data"]["pending"]), (0, ["copy", "baseline", "recipe"]))
        self.p.cp_hook = None
        code, env, _ = self.p.port("--resume", "my-game")
        self.assertEqual(code, 0, env)
        self.assertEqual(os.readlink(self.p.drive_c("my-game", "Games", "My Game", "Saves")), "Game_Data")

    def test_a_recipe_file_sets_the_baseline(self) -> None:
        recipe = os.path.join(self.p.base, "shared.json")
        doc = recipe_doc(
            settings={"hud.enabled": True, "windows.version": "win7"},
            dll_overrides={"dinput8": "n,b"},
            launch={"exe": "Game.exe", "workdir": ".", "args": ["-windowed"], "log_args": []},
        )
        with open(recipe, "w", encoding="utf-8") as handle:
            json.dump(doc, handle)
        code, env, _ = self.p.port("--yes", "--recipe", recipe, "--", self.p.game(UNITY))
        self.assertEqual(code, 0, env)
        stored = self.p.bottle("my-game")["settings"]
        self.assertEqual(
            stored, {"hud.enabled": "on", "windows.version": "win7", "dll_overrides.dinput8": "n,b"}
        )
        self.assertEqual(self.p.recipes[0]["args"], ["-windowed"])
        with open(recipe, "w", encoding="utf-8") as handle:
            handle.write('{"schema": "something/else"}')
        code, env, _ = self.p.port("--plan-only", "--recipe", recipe, "--", self.p.game(UNITY, name="Two"))
        self.assertEqual((code, env["name"]), (97, "RECIPE_INVALID"))

    def test_a_recipe_file_that_breaks_the_recipe_rules_is_97(self) -> None:
        """DESIGN 10.1: unknown settings, bad values, unknown keys and files over 64 KB fail with 97."""
        recipe = os.path.join(self.p.base, "shared.json")
        broken = (
            recipe_doc(settings={"no.such.setting": "on"}),
            recipe_doc(settings={"hud.enabled": 5}),
            recipe_doc(dll_overrides={"dinput8": "zz"}),
            recipe_doc(about="x" * 70_000),
        )
        folder = self.p.game(UNITY)
        for doc in broken:
            with open(recipe, "w", encoding="utf-8") as handle:
                json.dump(doc, handle)
            code, env, _ = self.p.port("--plan-only", "--recipe", recipe, "--", folder)
            self.assertEqual((code, env["name"]), (97, "RECIPE_INVALID"), env)
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))

    def test_resume_of_an_unknown_port_is_93(self) -> None:
        code, env, _ = self.p.port("--resume", "nothing-here")
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))


class RealRecipeTest(unittest.TestCase):
    def test_a_curated_recipe_is_named_in_the_plan_and_sets_the_baseline(self) -> None:
        p = PortWorld(self)
        doc = {"schema": "gameport.recipe/1", "settings": {"hud.enabled": True}, "dll_overrides": {},
               "launch": {"args": ["-screen-fullscreen", "0"]}}  # fmt: skip
        p.curated = (os.path.join(REPO_DIR, "recipes", "my-game.json"), doc)
        code, env, _ = p.port("--yes", "--", p.game(UNITY))
        self.assertEqual(code, 0, env)
        self.assertEqual(p.bottle("my-game")["settings"], {"hud.enabled": "on"})
        self.assertEqual(p.recipes[0]["args"], ["-screen-fullscreen", "0"])
        code, env, _ = p.port("--plan-only", "--", p.game(UNITY))
        self.assertEqual(env["data"]["curated"], "recipes/my-game.json")
        self.assertIn("Recipe: a recipe exists for this game (recipes/my-game.json); its settings are used",
                      env["data"]["lines"])  # fmt: skip

    def test_the_real_recipe_module_records_the_port(self) -> None:
        """The B2 contract: create_game takes port's keywords, game_dir included, and writes both files."""
        p = PortWorld(self, real_recipe=True)
        code, env, _ = p.port("--yes", "--", p.game(UNITY))
        self.assertEqual(code, 0, env)
        local = read_json(env["data"]["local"])
        found = (local["bottle"], local["game_dir"], local["mode"])
        self.assertEqual(found, ("my-game", "C:\\Games\\My Game", "copy"))
        recipe = read_json(env["data"]["recipe"])
        self.assertEqual((recipe["launch"]["exe"], recipe["install"]["mode"]), ("Game.exe", "copy"))


class SourceNeverWrittenTest(unittest.TestCase):
    def test_source_never_written(self) -> None:
        """DESIGN 14.2: a chmod -R a-w fixture through inspect, port (copy and in place) and an installer."""
        p = PortWorld(self)
        folder = p.game({**UNITY, "setup_game.exe": b"MZ not an installer", "Saves/slot1.sav": b"s"})
        installer_dir = p.game({"setup_x.exe": b""}, name="Downloads")
        with open(os.path.join(installer_dir, "setup_x.exe"), "wb") as handle:
            handle.write(INNO)
        with open(os.path.join(installer_dir, "setup_x-1.bin"), "wb") as handle:
            handle.write(b"part" * 100)
        p.spawns.append({"argv_prefix": [p.wine()], "rc": 0})

        p.spawn_hooks.append(installs(p, "installed", {"Game.exe": D3D11}))
        for tree in (folder, installer_dir):
            read_only(tree)
        before = {tree: (tree_snapshot(tree), times(tree)) for tree in (folder, installer_dir)}
        self.assertEqual(p.run("inspect", "--", folder)[0], 0)
        self.assertEqual(p.port("--yes", "--id", "copied", "--", folder)[0], 0)
        self.assertEqual(p.port("--yes", "--id", "linked", "--in-place", "--", folder)[0], 0)
        setup = os.path.join(installer_dir, "setup_x.exe")
        code, env, _ = p.port(
            "--yes", "--id", "installed", "--silent", "--accept-installer-eula", "--", setup
        )
        self.assertEqual(code, 0, env)
        for tree, seen in before.items():
            self.assertEqual((tree_snapshot(tree), times(tree)), seen, tree)
        self.assertFalse(any(CP in argv[0] and argv[-1].startswith(folder) for argv in p.commands(CP)))

    def test_a_copy_of_a_read_only_source_is_writable(self) -> None:
        """cp keeps a read-only source's modes, but the copy is gameport's and games write next to their
        program: after a copy port every file and folder of the copy is writable for the user, while the
        chmod -R a-w source keeps its modes and times, and an in-place game's folder stays as it is."""
        p = PortWorld(self)
        folder = p.game({**UNITY, "Saves/slot1.sav": b"s"})
        read_only(folder)
        before = (tree_snapshot(folder), times(folder))
        self.assertEqual(p.port("--yes", "--id", "copied", "--", folder)[0], 0)
        copy = p.drive_c("copied", "Games", "My Game")
        entries = [copy] + [os.path.join(d, n) for d, ds, fs in os.walk(copy) for n in ds + fs]
        self.assertGreater(len(entries), 4)
        for path in entries:
            self.assertTrue(os.lstat(path).st_mode & stat.S_IWUSR, path)
        with open(os.path.join(copy, "Saves", "slot2.sav"), "wb") as handle:
            handle.write(b"a game writes next to its program")
        self.assertEqual(p.port("--yes", "--id", "linked", "--in-place", "--", folder)[0], 0)
        self.assertEqual((tree_snapshot(folder), times(folder)), before)
        for path in [folder] + [os.path.join(d, n) for d, ds, fs in os.walk(folder) for n in ds + fs]:
            self.assertFalse(os.lstat(path).st_mode & 0o222, path)


if __name__ == "__main__":
    unittest.main()
