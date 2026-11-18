from __future__ import annotations

import os
import tempfile
import unittest

from gameport import layout


class EngineIdTests(unittest.TestCase):
    def test_round_trip_with_gptk(self) -> None:
        eid = layout.engine_id("winecx-gptk-4.8.3", "4.0b3-33039000000000-1")
        self.assertEqual(eid, "winecx-gptk-4.8.3+4.0b3-33039000000000-1")
        self.assertEqual(layout.split_engine_id(eid), ("winecx-gptk-4.8.3", "4.0b3-33039000000000-1"))

    def test_round_trip_without_gptk(self) -> None:
        eid = layout.engine_id("winecx-gptk-4.8.3", None)
        self.assertEqual(eid, "winecx-gptk-4.8.3+none")
        self.assertEqual(layout.split_engine_id(eid), ("winecx-gptk-4.8.3", None))

    def test_rejects_malformed_ids(self) -> None:
        for bad in ("winecx", "+none", "winecx+", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                layout.split_engine_id(bad)


class PathTests(unittest.TestCase):
    root = "/r/gameport root"

    def test_engine_paths(self) -> None:
        eid = "rt+g"
        self.assertEqual(layout.engine_wine(self.root, eid), "/r/gameport root/engines/rt+g/wine/bin/wine")
        self.assertEqual(
            layout.engine_wineserver(self.root, eid), "/r/gameport root/engines/rt+g/wine/bin/wineserver"
        )
        self.assertEqual(layout.engine_part(self.root, eid, "dxvk"), "/r/gameport root/engines/rt+g/dxvk")
        self.assertEqual(
            layout.gst_registry(self.root, eid), "/r/gameport root/cache/gst/rt+g/registry.x86_64.bin"
        )
        with self.assertRaises(ValueError):
            layout.engine_part(self.root, eid, "bin")

    def test_bottle_paths(self) -> None:
        self.assertEqual(layout.bottle_prefix(self.root, "b1"), "/r/gameport root/bottles/b1/prefix")
        drive_c = "/r/gameport root/bottles/b1/prefix/drive_c"
        self.assertEqual(layout.bottle_tool_dir(self.root, "b1", "logs"), drive_c + "/gameport/logs")
        self.assertEqual(layout.bottle_user_profile(self.root, "b1"), drive_c + "/users/crossover")
        with self.assertRaises(ValueError):
            layout.bottle_xdg(self.root, "b1", "state")
        with self.assertRaises(ValueError):
            layout.bottle_cache(self.root, "b1", "gst")

    def test_user_dirs_text_quotes_absolute_targets_inside_the_bottle(self) -> None:
        text = layout.user_dirs_text(self.root, "b1")
        lines = text.splitlines()
        self.assertEqual(len(lines), 7)
        self.assertIn('XDG_DESKTOP_DIR="/r/gameport root/bottles/b1/home/Desktop"', lines)
        self.assertIn('XDG_DOWNLOAD_DIR="/r/gameport root/bottles/b1/home/Downloads"', lines)
        for line in lines:
            key, _, value = line.partition("=")
            self.assertTrue(key.startswith("XDG_") and key.endswith("_DIR"))
            self.assertTrue(value.startswith('"/r/gameport root/bottles/b1/home/') and value.endswith('"'))

    def test_windows_path_in_bottle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game = os.path.join(layout.bottle_games_dir(tmp, "b1"), "My Game")
            os.makedirs(game)
            exe = os.path.join(game, "Game.exe")
            open(exe, "wb").close()
            self.assertEqual(layout.windows_path_in_bottle(tmp, "b1", exe), "C:\\Games\\My Game\\Game.exe")
            drive_c = layout.bottle_drive_c(tmp, "b1")
            self.assertEqual(layout.windows_path_in_bottle(tmp, "b1", drive_c), "C:\\")
            with self.assertRaises(ValueError):
                layout.windows_path_in_bottle(tmp, "b1", tmp)


if __name__ == "__main__":
    unittest.main()
