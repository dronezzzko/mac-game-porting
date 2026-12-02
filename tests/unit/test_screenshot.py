"""`gameport game screenshot ID` on a GameWorld: the running check, the Screen Recording preflight (17), the
choice of the game's own window, and where the picture goes."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from tests.unit.bottlekit import WineHost
from tests.unit.gamekit import EXE, GAME, GameWorld, write_run

from gameport import proof, screenshot, system

GRANTED = '{"screen": true, "listen": true, "mic": "3"}\n'
DENIED = '{"screen": false, "listen": true, "mic": "3"}\n'
GAME_PIDS = (70001, 70002)


class ScreenshotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.run_folder = write_run(self.w, {})
        self.shots: list[list[str]] = []
        original = WineHost._spawn

        def shoot(host, argv, env, cwd, timeout, stdin, stream):
            result = original(host, argv, env, cwd, timeout, stdin, stream)
            if argv[0] == screenshot.SCREENCAPTURE:
                self.shots.append(list(argv))
                if result[0] == 0:
                    with open(argv[-1], "wb") as handle:
                        handle.write(b"\x89PNG\r\n\x1a\n")
            return result

        patcher = mock.patch.object(WineHost, "_spawn", shoot)
        patcher.start()
        self.addCleanup(patcher.stop)

    def privacy(self, stdout: str) -> None:
        self.w.host.add([system.OSASCRIPT, "-l", "JavaScript", "-e", system.PRIVACY_JXA], stdout=stdout)

    def windows(self, items: list[dict[str, int]]) -> None:
        self.w.host.add(
            [system.OSASCRIPT, "-l", "JavaScript", "-e", screenshot.WINDOWS_JXA],
            stdout=json.dumps(items) + "\n",
        )
        self.w.host.add([proof.PGREP, "-f", proof.pgrep_pattern(EXE)], stdout="\n".join(map(str, GAME_PIDS)))

    def test_a_game_that_is_not_running_has_nothing_to_capture(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))
        self.assertEqual(env["next_step"]["command"], f"gameport game launch {GAME}")
        self.assertEqual(self.shots, [])

    def test_without_screen_recording_it_is_17_and_captures_nothing(self) -> None:
        self.w.run(GAME)
        self.privacy(DENIED)
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["name"]), (17, "NEEDS_SCREEN_RECORDING"))
        self.assertIn("Screen", env["next_step"]["text"])
        self.assertEqual(self.shots, [])

    def test_the_largest_window_of_the_game_goes_into_the_latest_run(self) -> None:
        self.w.run(GAME)
        self.privacy(GRANTED)
        self.windows(
            [
                {"pid": 691, "number": 21, "layer": 0, "width": 1920, "height": 1049},
                {"pid": GAME_PIDS[1], "number": 796, "layer": 0, "width": 640, "height": 480},
                {"pid": GAME_PIDS[1], "number": 797, "layer": 0, "width": 1920, "height": 1080},
            ]
        )
        self.w.host.add([screenshot.SCREENCAPTURE], rc=0)
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["window"]["number"], 797)
        self.assertEqual(env["data"]["pids"], list(GAME_PIDS))
        [argv] = self.shots
        self.assertEqual(argv[:5], [screenshot.SCREENCAPTURE, "-x", "-o", "-l", "797"])
        self.assertEqual(os.path.dirname(argv[-1]), self.run_folder)
        self.assertTrue(os.path.basename(argv[-1]).startswith("screenshot-"))
        self.assertTrue(os.path.isfile(argv[-1]))

    def test_a_game_window_raised_above_the_menu_bar_is_still_its_window(self) -> None:
        self.w.run(GAME)
        self.privacy(GRANTED)
        self.windows(
            [
                {"pid": GAME_PIDS[0], "number": 957, "width": 1920, "height": 30, "layer": 0},
                {"pid": GAME_PIDS[0], "number": 950, "width": 1920, "height": 1080, "layer": 26},
            ]
        )
        self.w.host.add([screenshot.SCREENCAPTURE], rc=0)
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["data"]["window"]["number"]), (0, 950), env)
        self.assertEqual(env["data"]["window"]["layer"], 26)

    def test_a_captured_display_shows_the_window_above_its_shield(self) -> None:
        self.w.run(GAME)
        self.privacy(GRANTED)
        shield = 2147483628
        self.windows(
            [
                {"pid": GAME_PIDS[0], "number": 950, "width": 1920, "height": 1080, "layer": shield + 1},
                {"pid": GAME_PIDS[0], "number": 982, "width": 1920, "height": 1080, "layer": shield},
            ]
        )
        self.w.host.add([screenshot.SCREENCAPTURE], rc=0)
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["data"]["window"]["number"]), (0, 950), env)

    def test_no_window_of_the_game_on_screen_is_93(self) -> None:
        self.w.run(GAME)
        self.privacy(GRANTED)
        self.windows([{"pid": 691, "number": 21, "layer": 0, "width": 1920, "height": 1049}])
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))
        self.assertIn(f"no window of {EXE}", env["message"])
        self.assertEqual(self.shots, [])

    def test_a_refused_capture_after_the_preflight_is_17(self) -> None:
        self.w.run(GAME)
        self.privacy(GRANTED)
        self.windows([{"pid": GAME_PIDS[0], "number": 797, "layer": 0, "width": 1920, "height": 1080}])
        self.w.host.add([screenshot.SCREENCAPTURE], rc=1, stderr="could not create image from display\n")
        code, env, _ = self.w.cli("--json", "game", "screenshot", GAME)
        self.assertEqual((code, env["name"]), (17, "NEEDS_SCREEN_RECORDING"))
        self.assertEqual(len(self.shots), 1)
        self.assertEqual([n for n in os.listdir(self.run_folder) if n.startswith("screenshot-")], [])

    def test_an_unreadable_window_list_names_no_window(self) -> None:
        self.w.host.add([system.OSASCRIPT, "-l", "JavaScript", "-e", screenshot.WINDOWS_JXA], stdout="oops\n")
        self.assertEqual(screenshot.windows(self.w.host), [])


if __name__ == "__main__":
    unittest.main()
