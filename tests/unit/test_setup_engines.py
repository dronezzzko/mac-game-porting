"""The gptk step of `gameport setup` through cli.main (DESIGN 5.5 stage 1; 6.6): a --gptk PATH that names no
GPTK image is said in the dry run and the check and stops a real run before its first step, and an import
names each game still on a provisional backend with the change that moves it.

The harness is test_setup_cmd's SetupCase: GPHost and FakeMac on real temp folders, the synthetic runtime
archive and GPTK image, and stand-ins for the helper programs and the self-test.
"""

from __future__ import annotations

import io
import os
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir, tree_snapshot
from tests.unit.test_gptk import DMG_NAME
from tests.unit.test_setup_cmd import CHANGING_TOOLS, SetupCase, cli_main

from gameport import gptk

GAMES = [
    {"id": "old-game", "title": "Old Game", "command": "gameport game set old-game engine=default"},
    {"id": "untitled", "title": None, "command": "gameport game set untitled engine=default"},
]
GAME_LINES = (
    "  Old Game (old-game): gameport game set old-game engine=default",
    "  untitled: gameport game set untitled engine=default",
)
LEAD = "2 game(s) ported before GPTK was imported still play on DXVK or vkd3d"
NOT_AN_IMAGE = "is not a GPTK disk image, a mounted GPTK volume or a folder holding redist/lib"


class EngineCase(SetupCase):
    def human(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        code = cli_main(["setup", *argv], self.env, out, self.build_host, self.r.base)
        return code, out.getvalue()


class GivenImageTest(EngineCase):
    """--gptk PATH is read as the gptk step reads it, by stat alone, before setup does anything."""

    def setUp(self) -> None:
        super().setUp()
        self.missing = os.path.join(self.r.home, "Downloads", DMG_NAME)
        self.not_gptk = make_dir(self, "not gptk")

    def test_the_dry_run_and_the_check_say_setup_would_stop(self) -> None:
        cases = (
            (self.missing, f"nothing exists at ~/Downloads/{DMG_NAME}", 30),
            (self.not_gptk, f"{self.not_gptk} {NOT_AN_IMAGE}", 54),
        )
        for path, message, code in cases:
            with self.subTest(code=code):
                stop = f"(setup would stop with {code} before its first step)"
                before = tree_snapshot(self.r.base)
                rc, text = self.human("--dry-run", "--gptk", path)
                self.assertEqual(rc, 0, text)
                line = next(item for item in text.splitlines() if item.startswith("gptk: "))
                self.assertTrue(line.endswith(f", but {message} {stop}"), line)
                self.assertNotIn("show Apple's licence", line, "no import is offered from it")
                self.assertEqual(
                    text.splitlines()[-1],
                    f"setup would stop with {code} before its first step: {message}. This was a dry run; "
                    "nothing was changed.",
                )
                self.assertEqual(tree_snapshot(self.r.base), before, "a dry run changes nothing")
                rc, env = self.setup("--check", "--gptk", path)
                self.assertEqual((rc, env["name"]), (3, "PENDING"), env)
                found = [item for item in env["data"]["evidence"] if item.startswith("gptk: ")]
                self.assertEqual(len(found), 1, env["data"]["evidence"])
                self.assertTrue(found[0].endswith(stop), found[0])

    def test_a_real_run_stops_before_its_first_step(self) -> None:
        cases = ((self.missing, 30, "PATH_NOT_FOUND"), (self.not_gptk, 54, "GPTK_IMAGE_INVALID"))
        for path, code, name in cases:
            with self.subTest(code=code):
                rc, env = self.setup("--accept-gptk-license", "--gptk", path)
                self.assertEqual((rc, env["name"], env["step"]), (code, name, "gptk"), env)
                self.assertEqual(os.listdir(self.r.root), [], "no step began: no journal, lock or record")
                ran = self.commands()
                self.assertFalse([a for a in ran if a[0] in CHANGING_TOOLS], "nothing was downloaded")
                self.assertFalse([a for a in ran if a[0] == self.mac.brew and a[1] == "install"])
                self.assertEqual((self.toolchain, self.warmed, self.proved), ([], [], []))

    def test_a_real_image_is_still_offered_and_imported(self) -> None:
        dmg = self.add_image()
        rc, text = self.human("--dry-run", "--gptk", dmg)
        self.assertEqual(rc, 0, text)
        self.assertIn(f"gptk: would import Apple's GPTK libraries from ~/Downloads/{DMG_NAME}: show", text)
        self.assertTrue(text.splitlines()[-1].startswith("setup would run: root, stage0, "), text)
        rc, env = self.setup("--accept-gptk-license", "--gptk", dmg)
        self.assertEqual((rc, env["data"]["gptk"]["status"]), (0, "imported"), env)


class ProvisionalGamesTest(EngineCase):
    """DESIGN 6.6: after the gptk step imports, setup names each game still on a provisional backend with the
    one change that moves it. import_image is wrapped to return that list, or to leave it out."""

    def import_returns(self, games: list[dict[str, Any]] | None) -> None:
        real = gptk.import_image

        def wrapped(*args: Any, **kwargs: Any) -> dict[str, Any]:
            result = real(*args, **kwargs)
            result.pop("provisional_games", None)
            if games is not None:
                result["provisional_games"] = [dict(game) for game in games]
            return result

        patcher = mock.patch.object(gptk, "import_image", wrapped)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_game_is_named_with_its_command(self) -> None:
        self.add_image()
        self.import_returns(GAMES)
        code, text = self.human("--accept-gptk-license")
        self.assertEqual(code, 0, text)
        lines = text.splitlines()
        lead = next(i for i, line in enumerate(lines) if line.startswith(LEAD))
        self.assertIn("When setup has finished, move each one", lines[lead])
        self.assertEqual(tuple(lines[lead + 1 : lead + 3]), GAME_LINES)

    def test_the_json_data_lists_them_and_a_rerun_imports_nothing(self) -> None:
        self.add_image()
        self.import_returns(GAMES)
        code, env = self.setup("--accept-gptk-license")
        self.assertEqual((code, env["data"]["provisional_games"]), (0, GAMES), env)
        code, env = self.setup()
        self.assertEqual((code, self.statuses(env)["gptk"]), (0, "skipped"), env)
        self.assertEqual(env["data"]["provisional_games"], [])

    def test_an_import_result_without_the_list_names_no_game(self) -> None:
        self.add_image()
        self.import_returns(None)
        code, text = self.human("--accept-gptk-license")
        self.assertEqual(code, 0, text)
        self.assertIn("gameport is set up", text)
        self.assertNotIn("ported before GPTK", text)

    def test_an_import_result_without_the_list_has_none_in_its_data(self) -> None:
        self.add_image()
        self.import_returns(None)
        code, env = self.setup("--accept-gptk-license")
        self.assertEqual((code, env["data"]["gptk"]["status"]), (0, "imported"), env)
        self.assertEqual(env["data"]["provisional_games"], [])


if __name__ == "__main__":
    unittest.main()
