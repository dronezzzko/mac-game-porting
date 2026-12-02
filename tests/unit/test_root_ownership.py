"""SEC-02 end to end through cli.main: `setup --root` never adopts a folder of the user's whose names match
gameport's layout, so a later uninstall cannot delete what is in it, and setup still takes back the root an
uninstall that kept a bottle leaves (R-BOOT-18). SetupCase is test_setup_cmd's harness (GPHost and FakeMac).
"""

from __future__ import annotations

import os

from tests.support.tmproots import tree_snapshot
from tests.unit.test_runtime import write
from tests.unit.test_setup_cmd import SetupCase

from gameport import bottle, layout
from gameport import state as state_mod


class SetupRootOwnershipTest(SetupCase):
    def test_setup_refuses_a_folder_of_yours_named_like_a_root(self) -> None:
        custom = os.path.join(self.r.base, "Gaming")
        for rel in ("bin/backup.sh", "cache/notes.txt", "logs/2025.txt", "games/My Game/Game.exe"):
            write(os.path.join(custom, *rel.split("/")), b"mine\n")
        before = tree_snapshot(custom)
        del self.env["GAMEPORT_ROOT"]
        code, env = self.run_cli("setup", "--no-gptk", "--root", custom)
        self.assertEqual((code, env["name"]), (45, "ROOT_UNSUITABLE"), env)
        self.assertIn("not gameport's", env["message"])
        self.assertIn(os.path.join(custom, "bin", "backup.sh"), env["data"]["evidence"])
        self.assertEqual(tree_snapshot(custom), before, "nothing was written into the folder")
        self.assertFalse(os.path.lexists(state_mod.default_root(self.r.home)), "and no link points at it")

    def test_setup_takes_back_the_root_an_uninstall_left_with_a_kept_bottle(self) -> None:
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        state = self.state()
        record = bottle.new_record(
            "demo", engine_id="gone+none", kind="game", sync="none", arch="x86_64", exe="Demo.exe"
        )
        bottle.save(state, record)
        save = write(os.path.join(layout.bottle_user_profile(self.r.root, "demo"), "save.dat"), b"save")
        write(layout.game_recipe(self.r.root, "demo"), b"{}")
        write(layout.game_local(self.r.root, "demo"), b'{"bottle": "demo"}')
        code, env = self.run_cli("uninstall", "--confirm", "uninstall")
        self.assertEqual(code, 0, env)
        self.assertEqual(sorted(os.listdir(self.r.root)), ["README.txt", "bottles", "games"])
        code, env = self.setup("--no-gptk")
        self.assertEqual(code, 0, env)
        self.assertTrue(os.path.isfile(os.path.join(self.r.root, "layout.json")))
        self.assertTrue(os.path.isfile(save), "the kept bottle's saved game is still there")
