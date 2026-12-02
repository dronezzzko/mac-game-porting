"""`gameport inspect` through cli.main with a FakeHost (no scenario: inspect runs no program), on real
temporary folders: the JSON report, the five-line summary, and every way inspect stops (35, 38, 34, 22,
21, 30)."""

from __future__ import annotations

import io
import json
import os
import types
import unittest
from typing import Any
from unittest import mock

from tests.support import pebuilder as b
from tests.support.fakehost import host_factory
from tests.support.tmproots import make_roots
from tests.unit.bottlekit import NONE_ENGINE, make_engine

from gameport import cli, inspect, inspect_cmd, paths
from gameport.host import Host
from gameport.state import State
from gameport.ui import UI

D3D11 = {"imports": ["d3d11.dll", "dxgi.dll"]}
UNITY = {
    "Game.exe": {"imports": ["UnityPlayer.dll"]},
    "UnityPlayer.dll": {"dll": True, **D3D11},
    "Game_Data/globalgamemanagers.assets": b"x",
}


class InspectCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.env = {"HOME": self.r.home, "GAMEPORT_ROOT": self.r.root, "LANG": "en_US.UTF-8"}
        with open(os.path.join(self.r.root, "layout.json"), "w", encoding="utf-8") as handle:
            handle.write('{"layout": 1}\n')
        self.hosts: list[Any] = []

    def game(self, files: dict[str, Any], name: str = "My Game") -> str:
        return b.write_tree(os.path.join(self.r.base, "games", name), files)

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            list(argv),
            environ=self.env,
            stdin=io.StringIO(stdin),
            stdout=out,
            stderr=err,
            host_factory=host_factory(created=self.hosts),
            cwd=self.r.base,
        )
        return code, out.getvalue(), err.getvalue()

    def envelope(self, *argv: str) -> tuple[int, dict[str, Any]]:
        code, out, _ = self.run_cli("--json", "inspect", *argv)
        self.assertEqual(out.count("\n"), 1)
        return code, json.loads(out)

    def assert_nothing_run(self) -> None:
        self.assertEqual([h.calls for h in self.hosts], [[]])

    def test_anticheat_blocked(self) -> None:
        folder = self.game({"Game.exe": D3D11, "EAAntiCheat.Installer.exe": D3D11})
        code, env = self.envelope("--", folder)
        self.assertEqual((code, env["name"]), (35, "VERDICT_BLOCKED"))
        self.assertIn("EA Javelin", env["message"])
        self.assertEqual(env["data"]["inspect"]["verdict"]["tier"], "blocked")
        self.assertIn("never offers a bypass", env["next_step"]["text"])
        self.assertFalse(os.path.exists(os.path.join(self.r.root, "bottles")))
        self.assertEqual(sorted(os.listdir(self.r.root)), ["layout.json", "logs"])
        self.assert_nothing_run()

    def test_json_report_for_a_folder(self) -> None:
        make_engine(self.r.root, NONE_ENGINE)
        folder = self.game(UNITY)
        code, env = self.envelope("--", folder)
        self.assertEqual((code, env["ok"]), (0, True))
        data = env["data"]
        self.assertEqual(
            (data["schema"], data["kind"], data["main_exe"]), ("gameport.inspect/1", "folder", "Game.exe")
        )
        self.assertEqual(data["engine"][0]["name"], "Unity")
        self.assertEqual(data["input"]["resolved"], folder)
        self.assertEqual(env["next_step"]["command"], f"gameport port -- '{folder}'")
        self.assert_nothing_run()

    def test_human_summary_is_five_lines(self) -> None:
        make_engine(self.r.root, NONE_ENGINE)
        folder = self.game(UNITY)
        code, out, _ = self.run_cli("inspect", "--", folder)
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(
            [line.split(" ")[0] for line in lines[:5]],
            ["Inspected", "Main", "Engine:", "Verdict:", "Backend:"],
        )
        self.assertEqual(lines[0], f"Inspected {folder} as a folder (4 entries).")
        self.assertEqual(lines[5], "next step: Port it into its own bottle.")

    def test_before_setup_the_next_step_is_setup(self) -> None:
        """plan-only-needs-setup: every port, --plan-only included, exits 93 until ./setup has installed an
        engine, so with none installed inspect names ./setup instead of a port that cannot run yet."""
        folder = self.game(UNITY)
        code, env = self.envelope("--", folder)
        step = {
            "text": "Run ./setup first; it installs the engine a port needs.",
            "command": "./setup",
            "url": None,
        }
        self.assertEqual((code, env["next_step"]), (0, step))
        code, out, _ = self.run_cli("inspect", "--", folder)
        self.assertEqual((code, out.splitlines()[5:]), (0, [f"next step: {step['text']}", "  ./setup"]))
        self.assertEqual([h.calls for h in self.hosts], [[], []])

    def test_the_summary_names_the_renderer_when_the_setting_differs(self) -> None:
        folder = self.game({"Game.exe": {"imports": ["d3d12.dll", "dxgi.dll"]}})
        code, out, _ = self.run_cli("inspect", "--", folder)
        backend = [line for line in out.splitlines() if line.startswith("Backend:")]
        self.assertEqual(code, 0)
        self.assertTrue(backend[0].startswith("Backend: wined3d, rendering with vkd3d ("), backend)
        code, out, _ = self.run_cli("inspect", "--", self.game({"Game.exe": D3D11}, "Other Game"))
        backend = [line for line in out.splitlines() if line.startswith("Backend:")]
        self.assertTrue(backend[0].startswith("Backend: dxvk ("), backend)

    def test_arm64_game_is_unsupported(self) -> None:
        code, env = self.envelope("--", self.game({"Game.exe": {"machine": "arm64", **D3D11}}))
        self.assertEqual((code, env["name"]), (38, "GAME_UNSUPPORTED"))
        self.assertIn("arm64", env["message"])

    def test_sixteen_bit_and_dos_programs_are_unsupported(self) -> None:
        folder = self.game({"GAME.EXE": b.build_mz("ne"), "dos/SETUP.EXE": b.build_mz("dos")})
        code, env = self.envelope("--", os.path.join(folder, "GAME.EXE"))
        self.assertEqual((code, env["name"]), (38, "GAME_UNSUPPORTED"))
        self.assertIn("16-bit", env["message"])
        code, env = self.envelope("--", folder)
        self.assertEqual((code, env["name"]), (38, "GAME_UNSUPPORTED"))
        self.assertEqual(
            sorted(env["data"]["evidence"]),
            ["GAME.EXE is a 16-bit Windows program", "dos/SETUP.EXE is a DOS program"],
        )

    def test_a_lone_file_that_is_no_program_is_31_and_a_dos_program_stays_38(self) -> None:
        """CR-07: a document, a library or a script gives 31 with a hint (SPEC 5.2 step 5); a DOS program is
        38 whatever its extension, as a DOS .exe is."""
        folder = self.game(
            {"readme.txt": b"x", "game.dll": {"dll": True, **D3D11}, "GAME.COM": b.build_mz("dos")}
        )
        for name, hint in (
            ("readme.txt", paths.OTHER_FILE_HINT),
            ("game.dll", paths.UNSUPPORTED_HINTS[".dll"]),
        ):
            with self.subTest(name):
                code, env = self.envelope("--", os.path.join(folder, name))
                self.assertEqual(
                    (code, env["name"], env["next_step"]["text"]), (31, "PATH_UNSUPPORTED", hint)
                )
        code, env = self.envelope("--", os.path.join(folder, "GAME.COM"))
        self.assertEqual((code, env["name"]), (38, "GAME_UNSUPPORTED"))
        self.assertIn("GAME.COM is a DOS program", env["message"])

    def test_folder_without_programs_is_34(self) -> None:
        code, env = self.envelope("--", self.game({"readme.txt": b"x", "data/a.pak": b"x"}))
        self.assertEqual((code, env["name"]), (34, "NO_WINDOWS_GAME"))
        self.assertEqual(env["data"]["evidence"], ["found: .txt x1, .pak x1"])

    def test_a_cut_short_game_exe_is_34_not_unsupported(self) -> None:
        folder = self.game({"Game.exe": b.build_pe(**D3D11)[:300]})
        for path in (folder, os.path.join(folder, "Game.exe")):
            with self.subTest(path=os.path.basename(path)):
                code, env = self.envelope("--", path)
                self.assertEqual((code, env["name"]), (34, "NO_WINDOWS_GAME"))
                self.assertIn("Game.exe: unreadable", env["data"]["evidence"])
                self.assertNotIn("None", env["message"])
        self.assertEqual([h.calls for h in self.hosts], [[], []])

    def test_ambiguous_main_program_without_a_terminal_is_22(self) -> None:
        code, env = self.envelope("--", self.game({"Alpha.exe": D3D11, "Beta.exe": D3D11}))
        self.assertEqual((code, env["name"]), (22, "NEEDS_CHOICE"))
        self.assertEqual(sorted(c["value"] for c in env["choices"]), ["Alpha.exe", "Beta.exe"])
        self.assertIn("inspect", env["data"])

    def test_ambiguous_main_program_at_a_terminal(self) -> None:
        folder = self.game({"Alpha.exe": D3D11, "Beta.exe": D3D11})
        out, err = io.StringIO(), io.StringIO()
        ui = UI(interactive=True, stdin=io.StringIO("2\n"), stdout=out, stderr=err)
        host = Host(root=self.r.root, home=self.r.home, environ=self.env)
        ctx = types.SimpleNamespace(
            ui=ui,
            home=self.r.home,
            root=self.r.root,
            interactive=True,
            cwd=self.r.base,
            state=State(self.r.root, host, home=self.r.home),
        )
        result = inspect_cmd.run(ctx, types.SimpleNamespace(path=[folder], max_files=None))
        self.assertIn("Which program starts the game?", err.getvalue())
        self.assertIn("  2. Beta.exe (score", err.getvalue())
        self.assertEqual(
            (result["main_exe"], result["ambiguous"], result["kind"]), ("Beta.exe", False, "folder")
        )
        self.assertTrue(out.getvalue().splitlines()[1].startswith("Main program: Beta.exe (x86_64"))

    def test_no_path_without_a_terminal_is_21(self) -> None:
        code, env = self.envelope()
        self.assertEqual((code, env["name"]), (21, "NEEDS_PATH"))

    def test_missing_path_is_30(self) -> None:
        code, env = self.envelope("--", os.path.join(self.r.base, "no such game"))
        self.assertEqual((code, env["name"]), (30, "PATH_NOT_FOUND"))

    def test_installer(self) -> None:
        folder = self.game(
            {
                "setup_game.exe": b.build_pe(machine="i386", overlay=b"Inno Setup Setup Data (6.0.0)"),
                "setup_game-1.bin": b"data",
            }
        )
        code, env = self.envelope("--", os.path.join(folder, "setup_game.exe"))
        self.assertEqual(
            (code, env["data"]["kind"], env["data"]["installer"]["type"]), (0, "installer", "inno")
        )
        self.assertEqual(env["data"]["installer"]["parts"], ["setup_game-1.bin"])

    def test_setup_like_program_without_a_terminal_asks_which_it_is(self) -> None:
        folder = self.game({"setup.exe": D3D11})
        code, env = self.envelope("--", os.path.join(folder, "setup.exe"))
        self.assertEqual((code, env["name"]), (22, "NEEDS_CHOICE"))
        self.assertEqual([c["value"] for c in env["choices"]], ["installer", "game"])

    def test_path_matrix_rows_15_to_22(self) -> None:
        """DESIGN 14.3 rows 15-22, as the inspect command sees them."""
        base = os.path.join(self.r.base, "matrix")
        inno = b.build_pe(machine="i386", overlay=b"Inno Setup Setup Data (6.0.0)")
        b.write_tree(
            base,
            {
                "Mac.app/Contents/Info.plist": b"x",
                "image.dmg": b"x",
                "setup_x.exe": inno,
                "setup_x-1.bin": b"x",
                "Game.msi": bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 64,
                "Game/Game.exe": D3D11,
                "Empty/readme.txt": b"x",
                "prefix/system.reg": b"x",
                "prefix/dosdevices/c:": None,
                "prefix/drive_c/G/G.exe": D3D11,
                "lib/steamapps/common/G/G.exe": D3D11,
            },
        )
        cases = {
            "Mac.app": 31,
            "image.dmg": 31,
            "setup_x-1.bin": 31,
            "Empty": 34,
            "prefix/drive_c/G": 24,
            "lib/steamapps/common/G": 24,
            "setup_x.exe": 0,
            "Game.msi": 0,
            "Game/Game.exe": 0,
        }
        for rel, expected in cases.items():
            with self.subTest(row=rel):
                code, env = self.envelope("--", os.path.join(base, rel))
                self.assertEqual(code, expected, env["message"])
        _, env = self.envelope("--", os.path.join(base, "setup_x-1.bin"))
        self.assertIn("setup_x.exe", env["next_step"]["text"])
        _, env = self.envelope("--", os.path.join(base, "Game/Game.exe"))
        self.assertEqual((env["data"]["kind"], env["data"]["main_exe"]), ("exe", "Game.exe"))
        _, env = self.envelope("--", os.path.join(base, "Game.msi"))
        self.assertEqual((env["data"]["kind"], env["data"]["installer"]["type"]), ("installer", "msi"))
        for forbidden in ("/", self.r.home, self.r.root):
            with self.subTest(row=forbidden):
                self.assertEqual(self.envelope("--", forbidden)[0], 33)

    def test_a_lone_game_exe_in_the_home_folder_is_33_not_a_home_walk(self) -> None:
        game = b.write_pe(os.path.join(self.r.home, "Game.exe"), **D3D11)
        b.write_pe(os.path.join(self.r.home, "setup_x.exe"), overlay=b"NullsoftInst")
        with mock.patch.object(inspect.inspect_walk, "walk", side_effect=AssertionError("walked")):
            code, env = self.envelope("--", game)
            self.assertEqual((code, env["name"]), (33, "PATH_FORBIDDEN"))
            code, env = self.envelope("--", os.path.join(self.r.home, "setup_x.exe"))
        self.assertEqual(
            (code, env["data"]["kind"], env["data"]["installer"]["type"]), (0, "installer", "nsis")
        )

    def test_max_files_truncates(self) -> None:
        folder = self.game({**UNITY, **{f"data/{i:02}.bin": b"x" for i in range(20)}})
        code, env = self.envelope("--max-files", "5", "--", folder)
        self.assertEqual(code, 0)
        self.assertEqual(
            (env["data"]["limits"]["files_scanned"], env["data"]["limits"]["truncated"]), (5, True)
        )


if __name__ == "__main__":
    unittest.main()
