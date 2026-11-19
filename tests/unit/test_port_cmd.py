"""`gameport port` through cli.main on real temporary folders (DESIGN 5.2, 5.4, 7.4, 8.5, 14.2): the path
flow with typed, quoted and Finder-dragged paths, the plan and its approval, copy and in-place ports, the
verdict before any bottle, the space pre-check, a full disk and a changing source part-way, resume and
idempotent reruns. A PortHost plays Wine and cp; recipe.create_game is a stand-in that records its call."""

from __future__ import annotations

import json
import os
import shutil
import types
import unittest

from tests.support import pebuilder as b
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE
from tests.unit.portkit import D3D9_32, D3D11, D3D12, UNITY, PortWorld, read_json

from gameport import layout, paths, port_plan, selftest_run, store_steam_client


class PathFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = PortWorld(self)

    def test_dragged_path_with_spaces_through_plan_only(self) -> None:
        folder = self.p.game(UNITY, name="My Game (Demo)")
        dragged = folder.replace(" ", "\\ ").replace("(", "\\(").replace(")", "\\)")
        code, env, _ = self.p.port("--plan-only", "--", dragged)
        self.assertEqual((code, env["name"]), (0, "OK"), env)
        data = env["data"]
        self.assertEqual(
            (data["source"]["folder"], data["mode"], data["id"]), (folder, "copy", "my-game-demo")
        )
        self.assertEqual(data["input"]["received"], dragged)
        self.assertIn(dragged, data["input"]["readings_tried"])
        self.assertEqual(data["destination"], "C:\\Games\\My Game (Demo)")
        self.assertEqual({s["status"] for s in data["steps"]}, {"pending"})
        self.assertIn("--yes", env["next_step"]["command"])
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))

    def test_quoted_tilde_path_with_a_trailing_newline(self) -> None:
        folder = self.p.game({"Game.exe": D3D11}, name="Assassin's Game")
        os.makedirs(os.path.join(self.p.home, "Games"))
        moved = os.path.join(self.p.home, "Games", "Assassin's Game")
        shutil.move(folder, moved)
        code, env, _ = self.p.port("--plan-only", "--", "'~/Games/Assassin'\\''s Game'\n")
        self.assertEqual(code, 30, env)
        code, env, _ = self.p.port("--plan-only", "--", '"~/Games/Assassin\'s Game"\n')
        self.assertEqual((code, env["data"]["source"]["folder"]), (0, moved), env)

    def test_no_path_without_a_terminal_is_21(self) -> None:
        code, env, _ = self.p.run("--non-interactive", "port", "--plan-only")
        self.assertEqual((code, env["name"]), (21, "NEEDS_PATH"))

    def test_a_terminal_prompts_for_the_path(self) -> None:
        folder = self.p.game({"Game.exe": D3D11})
        code, env, err = self.p.port("--plan-only", stdin=folder + "\n")
        self.assertEqual((code, env["data"]["source"]["folder"]), (0, folder), err)
        self.assertIn("Drag the game's folder or its installer into this window", err)

    def test_a_lone_game_exe_ports_its_folder(self) -> None:
        folder = self.p.game({"Bin/Game.exe": D3D11, "Bin/Tool.exe": {"subsystem": "console"}})
        code, env, _ = self.p.port("--plan-only", "--", os.path.join(folder, "Bin", "Game.exe"))
        self.assertEqual(code, 0, env)
        data = env["data"]
        self.assertEqual(
            (data["source"]["folder"], data["main_exe"]), (os.path.join(folder, "Bin"), "Game.exe")
        )

    def test_a_folder_that_holds_the_root_is_refused(self) -> None:
        """CR-02: the folder above the gameport root would copy gameport's own bottles and state into the new
        bottle, and in place it would show them to the game; a lone game .exe there is refused as well."""
        self.p.game(UNITY)
        lone = b.write_pe(os.path.join(self.p.base, "Game.exe"), **D3D11)
        before = self.p.snapshot_root()
        for given in (self.p.base, lone):
            with self.subTest(path=os.path.basename(given)):
                code, env, _ = self.p.port("--plan-only", "--", given)
                self.assertEqual((code, env["name"]), (33, "PATH_FORBIDDEN"), env)
                self.assertIn("holds the gameport root", env["message"])
        self.assertEqual(self.p.snapshot_root(), before)

    def test_a_lone_file_that_is_not_a_program(self) -> None:
        """CR-07: SPEC 5.2 step 5 gives 31 with a hint for a file that is not a folder, an .exe or an .msi; a
        DOS program keeps its plain 38 whatever its name says."""
        folder = self.p.game({"readme.txt": b"read me", "GAME.COM": b.build_mz("dos")}, name="Old")
        code, env, _ = self.p.port("--plan-only", "--", os.path.join(folder, "readme.txt"))
        self.assertEqual((code, env["name"]), (31, "PATH_UNSUPPORTED"), env)
        self.assertEqual(env["next_step"]["text"], paths.OTHER_FILE_HINT)
        code, env, _ = self.p.port("--plan-only", "--", os.path.join(folder, "GAME.COM"))
        self.assertEqual((code, env["name"]), (38, "GAME_UNSUPPORTED"), env)
        self.assertIn("GAME.COM is a DOS program", env["message"])


class GogArgumentsTest(unittest.TestCase):
    def test_a_windows_switch_and_a_spaced_tilde_title_reach_the_recipe(self) -> None:
        """CR-01: the GOG primary play task's arguments become launch.args (compat-34). A Windows switch such
        as /nologo and a title with " ~ " pass the recipe rules, so the port's last step writes the recipe."""
        p = PortWorld(self, real_recipe=True)
        task = {"isPrimary": True, "path": "Game.exe", "type": "FileTask", "arguments": "/nologo /high"}
        info = json.dumps({"name": "Switch ~ Edition", "playTasks": [task]}).encode()
        code, env, _ = p.port("--yes", "--", p.game({"Game.exe": D3D11, "goggame-1.info": info}))
        self.assertEqual(code, 0, env)
        recipe = read_json(env["data"]["recipe"])
        self.assertEqual(
            (recipe["title"], recipe["launch"]["args"]), ("Switch ~ Edition", ["/nologo", "/high"])
        )
        self.assertTrue(os.path.isfile(env["data"]["local"]))


class PlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = PortWorld(self)

    def test_plan_only_changes_nothing(self) -> None:
        folder = self.p.game(UNITY)
        before = self.p.snapshot_root()
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual(code, 0)
        self.assertEqual(self.p.snapshot_root(), before)
        lines = env["data"]["lines"]
        self.assertTrue(lines[0].startswith("Port 'My Game' as my-game"))
        self.assertIn(f"Bottle: my-game on the engine {GPTK_ENGINE}", lines)
        self.assertTrue(any(line.startswith("Backend: auto -> D3DMetal") for line in lines), lines)
        self.assertEqual(env["data"]["backend"]["auto_backend"], {"gptk": "d3dmetal", "none": "dxvk"})
        self.assertEqual([c["argv"][0] for h in self.p.hosts for c in h.calls], ["/usr/bin/xattr"])

    def test_without_a_default_engine_the_plan_names_the_installed_ones(self) -> None:
        self.p.w.state.update_config(default_engine=None)
        folder = self.p.game(UNITY)
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))
        self.assertIn("no default engine is chosen yet", env["message"])
        self.assertNotIn("installed yet", env["message"])
        self.assertEqual(env["next_step"]["command"], "./setup")
        for eid in (GPTK_ENGINE, NONE_ENGINE):
            self.assertIn(eid, env["next_step"]["text"])
        code, env, _ = self.p.port("--plan-only", "--engine", NONE_ENGINE, "--", folder)
        self.assertEqual(code, 0, env)
        self.assertIn(f"Bottle: my-game on the engine {NONE_ENGINE}", env["data"]["lines"])

    def test_without_any_engine_the_plan_says_so(self) -> None:
        self.p.w.state.update_config(default_engine=None)
        shutil.rmtree(layout.engines_dir(self.p.root))
        shutil.rmtree(layout.runtimes_dir(self.p.root))
        code, env, _ = self.p.port("--plan-only", "--", self.p.game(UNITY))
        self.assertEqual((code, env["message"]), (93, "no engine is installed yet"))
        self.assertEqual(
            (env["next_step"]["text"], env["next_step"]["command"]),
            ("Run ./setup; it installs the engine a port needs.", "./setup"),
        )

    def test_non_interactive_without_yes_is_pending(self) -> None:
        folder = self.p.game(UNITY)
        code, env, _ = self.p.port("--non-interactive", "--", folder)
        self.assertEqual((code, env["name"]), (3, "PENDING"))
        self.assertIn("--yes", env["next_step"]["command"])
        self.assertTrue(env["data"]["lines"])
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))

    def test_a_terminal_answer_no_changes_nothing(self) -> None:
        folder = self.p.game(UNITY)
        code, env, err = self.p.port("--", folder, stdin="n\n")
        self.assertEqual((code, env["message"]), (3, "the plan was not approved; nothing was changed"))
        self.assertIn("Go ahead with this plan? [y/N]", err)
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))

    def test_anticheat_blocked(self) -> None:
        folder = self.p.game({"Game.exe": D3D11, "EAAntiCheat.Installer.exe": D3D11})
        code, env, _ = self.p.port("--yes", "--", folder)
        self.assertEqual((code, env["name"]), (35, "VERDICT_BLOCKED"))
        self.assertIn("EA Javelin", env["message"])
        for made in (layout.bottles_dir(self.p.root), layout.games_dir(self.p.root)):
            self.assertFalse(os.path.exists(made))
        self.assertFalse(os.path.exists(os.path.join(layout.state_dir(self.p.root), "ports")))
        self.assertEqual(self.p.spawned(), [])

    def test_without_gptk_the_plan_names_the_fallback(self) -> None:
        p = PortWorld(self, gptk=False)
        cases = (
            ("Game11", D3D11, "DXVK", "dxvk", "gptk-absent"),
            ("Game12", D3D12, "vkd3d (Wine's Direct3D 12)", "vkd3d", "gptk-absent"),
            ("Game10", {"imports": ["d3d10.dll"]}, "DXVK", "dxvk", None),
            ("Game9", {"imports": ["d3d9.dll"]}, "wined3d (Wine's OpenGL renderer)", "wined3d", None),
        )
        for name, exe, renderer, value, provisional in cases:
            code, env, _ = p.port("--plan-only", "--", p.game({f"{name}.exe": exe}, name=name))
            self.assertEqual(code, 0, env)
            data = env["data"]
            expected = (
                f"Backend: D3DMetal is not available: GPTK is not imported. This game will use {renderer}."
            )
            self.assertIn(expected, data["lines"], name)
            self.assertEqual((data["engine"], data["provisional"]), (NONE_ENGINE, provisional), name)
            self.assertEqual(data["backend"]["auto_backend"]["none"], value, name)
        code, env, _ = self.p.port(
            "--plan-only", "--", self.p.game({"Game10.exe": {"imports": ["d3d10.dll"]}})
        )
        self.assertEqual((env["data"]["engine"], env["data"]["backend"]["resolved"]), (NONE_ENGINE, "dxvk"))

    def test_older_and_32_bit_games_go_to_the_none_engine(self) -> None:
        code, env, _ = self.p.port("--plan-only", "--", self.p.game({"Old.exe": D3D9_32}, name="Old"))
        self.assertEqual(code, 0, env)
        data = env["data"]
        self.assertEqual((data["engine"], data["backend"]["resolved"]), (NONE_ENGINE, "wined3d"))
        self.assertEqual(data["backend"]["auto_backend"], {"gptk": "d3dmetal", "none": "wined3d"})
        self.assertIn("Main program: Old.exe (32-bit)", data["lines"])

    def test_an_ambiguous_main_program_offers_choices(self) -> None:
        folder = self.p.game({"Alpha.exe": D3D11, "Beta.exe": D3D11}, name="Pair")
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["name"]), (22, "NEEDS_CHOICE"))
        self.assertEqual(sorted(c["value"] for c in env["choices"]), ["Alpha.exe", "Beta.exe"])
        self.assertIn("--exe Alpha.exe", env["next_step"]["command"])
        code, env, _ = self.p.port("--plan-only", "--exe", "Beta.exe", "--", folder)
        self.assertEqual((code, env["data"]["main_exe"]), (0, "Beta.exe"))

    def test_a_terminal_picks_the_main_program(self) -> None:
        folder = self.p.game({"Alpha.exe": D3D11, "Beta.exe": D3D11}, name="Pair")
        code, env, err = self.p.port("--plan-only", "--", folder, stdin="2\n")
        self.assertEqual((code, env["data"]["main_exe"]), (0, "Beta.exe"), err)
        self.assertIn("Which program starts the game?", err)

    def test_disk_precheck(self) -> None:
        self.p.free = 1024
        code, env, _ = self.p.port("--yes", "--", self.p.game(UNITY))
        self.assertEqual((code, env["name"]), (44, "DISK_SPACE"))
        self.assertEqual(env["data"]["needed_bytes"], 2 * 1024**3)
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))

    def test_links_out_of_the_game_folder_need_an_opt_in(self) -> None:
        folder = self.p.game(UNITY)
        os.symlink(self.p.home, os.path.join(folder, "Saves"))
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["name"]), (24, "NEEDS_OPT_IN"))
        code, env, _ = self.p.port("--plan-only", "--allow-foreign-source", "--", folder)
        self.assertEqual(code, 0, env)
        self.assertIn(
            "left out of the copy (it leads outside the game folder): Saves -> ~", env["data"]["warnings"]
        )
        code, env, _ = self.p.port("--plan-only", "--in-place", "--allow-foreign-source", "--", folder)
        self.assertEqual(code, 0, env)
        warnings = env["data"]["warnings"]
        self.assertIn("in place, the game can follow this link out of its folder: Saves -> ~", warnings)
        self.assertFalse(any("left out of the copy" in w for w in warnings), warnings)

    def test_a_game_inside_another_wine_prefix_needs_the_opt_in_and_is_always_copied(self) -> None:
        prefix = os.path.join(self.p.base, "Other Bottle")
        for name in ("system.reg", "dosdevices/c:"):
            os.makedirs(os.path.dirname(os.path.join(prefix, name)), exist_ok=True)
        with open(os.path.join(prefix, "system.reg"), "w", encoding="utf-8") as handle:
            handle.write("WINE REGISTRY Version 2\n")
        folder = os.path.join(prefix, "drive_c", "Games", "Inside")
        self.p.game(UNITY, name="unused")
        os.makedirs(folder)
        for rel in ("Game.exe",):
            shutil.copy2(os.path.join(self.p.base, "games", "unused", rel), os.path.join(folder, rel))
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["name"]), (24, "NEEDS_OPT_IN"))
        code, env, _ = self.p.port("--plan-only", "--allow-foreign-source", "--in-place", "--", folder)
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        self.assertIn("always copied", env["message"])
        code, env, _ = self.p.port("--plan-only", "--allow-foreign-source", "--", folder)
        self.assertEqual((code, env["data"]["mode"]), (0, "copy"))

    def test_backends_that_cannot_be_planned(self) -> None:
        folder = self.p.game(UNITY)
        code, env, _ = self.p.port("--plan-only", "--backend", "dxmt", "--", folder)
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        self.assertIn("--experimental", env["message"])
        p = PortWorld(self, gptk=False)
        code, env, _ = p.port("--plan-only", "--backend", "d3dmetal", "--", p.game(UNITY))
        self.assertEqual((code, env["name"]), (13, "NEEDS_GPTK_IMAGE"))
        code, env, _ = p.port("--plan-only", "--backend", "wined3d", "--", p.game(UNITY, name="Other"))
        self.assertEqual(
            (code, env["data"]["engine"], env["data"]["backend"]["resolved"]), (0, NONE_ENGINE, "wined3d")
        )

    def test_quarantine_on_the_source_is_reported_and_kept(self) -> None:
        folder = self.p.game(UNITY)
        self.p.xattrs[folder] = {"com.apple.quarantine": "0083;6740a2b1;Safari;"}
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual(code, 0)
        note = "1 item(s) in the game folder carry macOS quarantine; it is kept as it is, never stripped"
        self.assertIn(note, env["data"]["warnings"])
        self.assertEqual([c for c in self.p.commands("/usr/bin/xattr") if "-d" in c], [])

    def test_another_game_with_the_same_id_is_94(self) -> None:
        code, env, _ = self.p.port("--yes", "--", self.p.game(UNITY))
        self.assertEqual(code, 0, env)
        other = self.p.game({"Game.exe": D3D11}, name="Elsewhere")
        code, env, _ = self.p.port("--plan-only", "--id", "my-game", "--", other)
        self.assertEqual((code, env["name"], env["data"]["id"]), (94, "CONFLICT", "my-game"))

    def test_a_game_never_gets_a_reserved_id(self) -> None:
        """store-steam is the Steam bottle, and _selftest* the self-tests' bottles and shader-cache owner: a
        title that slugs to one gets a suffix, and a typed --id that is one is a usage error."""
        folder = self.p.game({"Game.exe": D3D11}, name="Store Steam")
        code, env, _ = self.p.port("--plan-only", "--", folder)
        self.assertEqual((code, env["data"]["id"]), (0, "store-steam-2"), env)
        derived = types.SimpleNamespace(id=None)
        self.assertEqual(port_plan.game_id_of(derived, "store steam!"), "store-steam-2")
        self.assertEqual(port_plan.game_id_of(derived, "_Selftest x"), "selftest-x")
        for given in ("store-steam", "_selftest", "_selftest-runtime+none", "_selftestgame"):
            with self.subTest(id=given):
                code, env, _ = self.p.port("--plan-only", "--id", given, "--", folder)
                self.assertEqual((code, env["name"]), (2, "USAGE"), env)
                self.assertIn("reserved", env["message"])
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))
        self.assertEqual(port_plan.RESERVED_IDS, (store_steam_client.BOTTLE,))
        self.assertTrue(selftest_run.bottle_id("x").startswith(port_plan.RESERVED_PREFIXES))
        self.assertTrue(selftest_run.CACHE_OWNER.startswith(port_plan.RESERVED_PREFIXES))


if __name__ == "__main__":
    unittest.main()
