"""`game undo` of a kept dependency install through cli.main (SEC-03): the undo restores the pre-deps
snapshot, which takes the whole prefix back, the copy-mode game folder and the saved games in it included. So
it needs the game's id typed at a terminal (NEEDS_CONFIRMATION, 20, with nothing changed otherwise), and the
prefix it replaces is kept as a pre-undo snapshot that the result names, later snapshots never prune and
`game restore` brings back."""

from __future__ import annotations

import itertools
import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.portkit import D3D11, PortWorld

from gameport import layout, snapshots

GAME = "my-game"
REDIST = "_CommonRedist/vcredist/2019"


def write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


class UndoOfADependencyTest(unittest.TestCase):
    def setUp(self) -> None:
        clock = (f"20261119T01{minute:02d}00Z" for minute in itertools.count())
        stamps = mock.patch.object(snapshots, "utc_stamp", side_effect=lambda: next(clock))
        stamps.start()
        self.addCleanup(stamps.stop)
        self.p = PortWorld(self, real_recipe=True)
        files = {
            "Game.exe": D3D11,
            f"{REDIST}/VC_redist.x64.exe": b"vc x64",
            f"{REDIST}/VC_redist.x86.exe": b"vc",
        }
        code, env, _ = self.p.port("--yes", "--", self.p.game(files))
        self.assertEqual(code, 0, env)
        profile = self.p.drive_c(GAME, "users", "crossover")
        self.saves = [
            os.path.join(profile, "AppData", "Local", "My Game", "user", "userData.save"),
            self.p.drive_c(GAME, "Games", "My Game", "Saves", "slot1.sav"),
        ]
        self.play("v1")
        code, env, _ = self.p.run("game", "deps", GAME, "add", "vcrun2022", "--accept-installer-eula")
        self.assertEqual((code, env["data"]["source"]), (0, "bundled"), env)
        self.p.scenarios.append({"argv_prefix": ["/usr/bin/sw_vers", "--productVersion"], "stdout": "27.3\n"})
        code, env, _ = self.p.run("game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual(code, 0, env)
        self.play("v2")

    def play(self, version: str) -> None:
        for path in self.saves:
            write(path, f"progress {version}".encode())

    def saved(self) -> list[bytes]:
        return [read(path) for path in self.saves]

    def game_files(self) -> list[dict]:
        return [
            tree_snapshot(top)
            for top in (layout.bottle_dir(self.p.root, GAME), layout.game_dir(self.p.root, GAME))
        ]

    def test_undo_needs_the_typed_id_and_keeps_what_it_replaces(self) -> None:
        before = self.game_files()
        code, env, _ = self.p.run("game", "undo", GAME)
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"), env["message"])
        self.assertIn("saved games", env["message"])
        self.assertEqual(env["next_step"]["command"], f"gameport game undo {GAME} --confirm {GAME}")
        self.assertEqual(self.game_files(), before, "nothing was undone")
        self.assertEqual(self.saved(), [b"progress v2"] * 2)
        code, env, prompt = self.p.run("game", "undo", GAME, stdin=f"{GAME}\n")
        self.assertEqual(code, 0, env)
        self.assertIn(f"Type {GAME} to confirm", prompt)
        kept = env["data"]["kept_as"]
        self.assertRegex(kept, "^[0-9]{8}T[0-9]{6}Z-pre-undo$")
        self.assertIn(kept, env["message"])
        self.assertEqual(self.saved(), [b"progress v1"] * 2, "the pre-deps snapshot's saves are back")
        for _ in range(3):
            self.assertEqual(self.p.run("game", "snapshot", GAME)[0], 0)
        code, env, _ = self.p.run("game", "history", GAME)
        self.assertIn(kept, env["data"]["snapshots"], "later snapshots never prune it")
        code, env, _ = self.p.run("game", "restore", GAME, kept)
        self.assertEqual(code, 0, env)
        self.assertEqual(self.saved(), [b"progress v2"] * 2, "the saves made since the change are back")


if __name__ == "__main__":
    unittest.main()
