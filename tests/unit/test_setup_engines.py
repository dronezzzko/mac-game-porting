"""The gptk step of `gameport setup` through cli.main (DESIGN 5.5 stage 1): a --gptk PATH that names no
GPTK image is said in the dry run and the check and stops a real run before its first step.

The harness is test_setup_cmd's SetupCase: GPHost and FakeMac on real temp folders, the synthetic runtime
archive and GPTK image, and stand-ins for the helper programs and the self-test.
"""

from __future__ import annotations

import io
import os
import unittest

from tests.support.tmproots import make_dir, tree_snapshot
from tests.unit.test_gptk import DMG_NAME
from tests.unit.test_setup_cmd import CHANGING_TOOLS, SetupCase, cli_main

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


if __name__ == "__main__":
    unittest.main()
