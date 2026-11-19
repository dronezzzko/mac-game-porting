"""lnk.py: MS-SHLLINK shortcuts built at test time, their relative targets, and broken shortcuts."""

from __future__ import annotations

import contextlib
import struct
import unittest

from tests.support.pebuilder import build_lnk

from gameport import lnk


class ParseTest(unittest.TestCase):
    def test_unicode_string_data(self) -> None:
        info = lnk.parse(
            build_lnk(
                name="Play the game",
                relative_path=".\\Bin\\Game.exe",
                working_dir="C:\\Games\\X",
                arguments="-windowed -lang \u00e9",
                icon_location="Game.ico",
            )
        )
        self.assertEqual(info["name"], "Play the game")
        self.assertEqual(info["relative_path"], ".\\Bin\\Game.exe")
        self.assertEqual(info["working_dir"], "C:\\Games\\X")
        self.assertEqual(info["arguments"], "-windowed -lang \u00e9")
        self.assertEqual(info["icon_location"], "Game.ico")
        self.assertIsNone(info["local_base_path"])

    def test_ansi_strings(self) -> None:
        info = lnk.parse(build_lnk(relative_path="..\\Game.exe", arguments="-x", unicode=False))
        self.assertEqual((info["relative_path"], info["arguments"]), ("..\\Game.exe", "-x"))

    def test_link_info_local_base_path(self) -> None:
        info = lnk.parse(build_lnk(local_base_path="C:\\Games\\X\\Game.exe", relative_path=".\\Game.exe"))
        self.assertEqual(info["local_base_path"], "C:\\Games\\X\\Game.exe")
        self.assertEqual(info["common_path_suffix"], "")

    def test_target_id_list_is_skipped(self) -> None:
        plain = bytearray(build_lnk(relative_path=".\\Game.exe"))
        flags = struct.unpack_from("<I", plain, 0x14)[0] | lnk.HAS_ID_LIST
        struct.pack_into("<I", plain, 0x14, flags)
        id_list = struct.pack("<H", 6) + struct.pack("<H", 4) + b"ab" + b"\0\0"
        data = bytes(plain[: lnk.HEADER_SIZE]) + id_list + bytes(plain[lnk.HEADER_SIZE :])
        self.assertEqual(lnk.parse(data)["relative_path"], ".\\Game.exe")

    def test_not_a_shortcut(self) -> None:
        for data in (b"", b"\x4c\0\0\0" + b"\0" * 72, b"MZ" + b"\0" * 100):
            with self.subTest(data=data[:4]), self.assertRaises(lnk.LnkError):
                lnk.parse(data)

    def test_every_truncation_raises_lnk_error_only(self) -> None:
        data = build_lnk(local_base_path="C:\\G\\g.exe", relative_path=".\\g.exe", arguments="-a", name="n")
        for length in range(len(data)):
            with self.subTest(length=length), contextlib.suppress(lnk.LnkError):
                lnk.parse(data[:length])

    def test_link_info_offsets_outside_the_structure(self) -> None:
        data = bytearray(build_lnk(local_base_path="C:\\G\\g.exe"))
        struct.pack_into("<I", data, lnk.HEADER_SIZE + 0x10, 0xFFFF)
        with self.assertRaises(lnk.LnkError):
            lnk.parse(bytes(data))


class RelativeTargetTest(unittest.TestCase):
    def target(self, link: str, relative: str | None) -> str | None:
        return lnk.resolve_relative(link, {"relative_path": relative})

    def test_relative_paths_inside_the_folder(self) -> None:
        self.assertEqual(self.target("Play.lnk", ".\\Game.exe"), "Game.exe")
        self.assertEqual(self.target("Links/Play.lnk", "..\\Bin\\Game.exe"), "Bin/Game.exe")
        self.assertEqual(self.target("Play.lnk", "Bin\\Win64\\Game.exe"), "Bin/Win64/Game.exe")

    def test_targets_that_leave_the_folder_or_are_absolute_are_ignored(self) -> None:
        self.assertIsNone(self.target("Play.lnk", "..\\..\\Other\\x.exe"))
        self.assertIsNone(self.target("Play.lnk", "C:\\Games\\x.exe"))
        self.assertIsNone(self.target("Play.lnk", "\\\\server\\share\\x.exe"))
        self.assertIsNone(self.target("Play.lnk", None))
        self.assertIsNone(self.target("Play.lnk", "."))


if __name__ == "__main__":
    unittest.main()
