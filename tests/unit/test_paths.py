"""The DESIGN 14.3 path-input matrix on real temporary folders; the test names carry the row numbers."""

from __future__ import annotations

import errno
import io
import os
import types
import unicodedata
import unittest
import urllib.parse
from unittest import mock

from tests.support.pebuilder import build_pe, write_bytes, write_pe
from tests.support.tmproots import make_roots

from gameport import cli, paths, ui
from gameport.errors import GameportError

DRAG_SPECIAL = " ()'&$`\"!;|<>*?[]{}#~\\"


def drag(path: str) -> str:
    """The backslash-escaped form Terminal's drag and tab completion produce."""
    return "".join("\\" + c if c in DRAG_SPECIAL else c for c in path)


class DenyingFS(paths.LocalFS):
    """Simulates macOS privacy protection (TCC): EPERM for everything under one folder."""

    def __init__(self, denied: str) -> None:
        self.denied = denied

    def stat(self, path: str) -> os.stat_result:
        if path == self.denied or path.startswith(self.denied + "/"):
            raise PermissionError(errno.EPERM, "Operation not permitted", path)
        return super().stat(path)


class RecordingFS(paths.LocalFS):
    def __init__(self) -> None:
        self.scanned: list[str] = []

    def scandir(self, path: str) -> list[os.DirEntry]:
        self.scanned.append(path)
        return super().scandir(path)


class PathMatrixTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.x = os.path.join(self.r.base, "x")
        os.makedirs(self.x)
        self.home = self.r.home

    def game(self, *parts: str) -> str:
        folder = os.path.join(*parts) if os.path.isabs(parts[0]) else os.path.join(self.x, *parts)
        write_pe(os.path.join(folder, "Game.exe"), imports=["d3d11.dll"])
        return folder

    def resolve(self, raw: str, **options) -> paths.Resolved:
        options.setdefault("cwd", self.r.base)
        return paths.resolve(raw, home=self.home, root=self.r.root, **options)

    def refused(self, name: str, raw: str, **options) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            self.resolve(raw, **options)
        self.assertEqual(caught.exception.name, name, caught.exception.message)
        return caught.exception

    def ctx(self, *, interactive: bool = False, answers: str = "", cwd: str | None = None):
        stderr = io.StringIO()
        sink = ui.UI(interactive=interactive, stdin=io.StringIO(answers), stdout=io.StringIO(), stderr=stderr)
        return types.SimpleNamespace(ui=sink, home=self.home, root=self.r.root, interactive=interactive,
                                     cwd=cwd or self.r.base, stderr=stderr)  # fmt: skip

    def test_row01_plain_path_with_a_space(self) -> None:
        folder = self.game("My Game")
        res = self.resolve(folder)
        self.assertEqual((res.resolved, res.kind, res.folder), (folder, "folder", folder))
        self.assertEqual(res.found["program"], "Game.exe")
        self.assertEqual(res.input_json()["received"], folder)

    def test_row02_tilde_is_expanded(self) -> None:
        folder = self.game(self.home, "x", "My Game")
        self.assertEqual(self.resolve("~/x/My Game").resolved, folder)

    def test_row03_single_quotes_are_stripped_then_expanded(self) -> None:
        folder = self.game(self.home, "x", "My Game")
        self.assertEqual(self.resolve("'~/x/My Game'").resolved, folder)

    def test_row04_double_quotes_and_a_trailing_slash(self) -> None:
        folder = self.game("My Game")
        res = self.resolve(f'"{folder}/"')
        self.assertEqual((res.resolved, res.kind), (folder, "folder"))
        write_bytes(os.path.join(self.x, "file.exe"), build_pe())
        self.refused("PATH_NOT_FOUND", f'"{self.x}/file.exe/"')

    def test_row05_drag_style_escapes(self) -> None:
        exe = write_pe(os.path.join(self.x, "My Game", "Setup (1).exe"))
        res = self.resolve(drag(exe))
        self.assertEqual((res.resolved, res.kind, res.file), (exe, "exe", "Setup (1).exe"))
        self.assertEqual(res.folder, os.path.join(self.x, "My Game"))

    def test_row06_a_paste_with_trailing_spaces_and_newline(self) -> None:
        plain = self.game("Game")
        self.assertEqual(self.resolve(f"{plain}  \n").resolved, plain)
        spaced = self.game("Game  ")
        self.assertEqual(self.resolve(f"{plain}  \n").resolved, spaced)
        self.assertEqual(self.resolve(f"\t{plain}\r\n").resolved, plain)

    def test_row07_file_url(self) -> None:
        folder = self.game("My Game")
        url = "file://" + urllib.parse.quote(folder) + "/"
        self.assertEqual(self.resolve(url).resolved, folder)
        self.assertEqual(self.resolve(url.replace("file://", "file://localhost")).resolved, folder)
        self.refused("PATH_NOT_FOUND", url.replace("file://", "file://server"))

    def test_row08_nfc_input_for_an_nfd_name(self) -> None:
        nfd = unicodedata.normalize("NFD", "Caf\u00e9 Game")
        self.game(nfd)
        res = self.resolve(os.path.join(self.x, unicodedata.normalize("NFC", "Caf\u00e9 Game")))
        self.assertEqual(res.kind, "folder")
        if paths.F_GETPATH is not None:
            self.assertEqual(res.resolved, os.path.join(self.x, nfd), "the name as stored on disk")

    def test_row09_cjk_and_emoji(self) -> None:
        for name in (
            "\u6e38\u620f \u30b2\u30fc\u30e0",
            "\U0001f3ae Game",
            "\U0001f468\u200d\U0001f469\u200d\U0001f467 Family",
        ):
            folder = self.game(name)
            self.assertEqual(self.resolve(folder).resolved, folder, name)

    def test_row10_unquoted_apostrophe(self) -> None:
        folder = self.game("Assassin's Creed")
        self.assertEqual(self.resolve(folder).resolved, folder)
        self.assertEqual(self.resolve(drag(folder)).resolved, folder)

    def test_row11_dollar_and_backticks_are_never_expanded(self) -> None:
        folder = self.game("$HOME", "`id`")
        self.assertEqual(self.resolve(folder).resolved, folder)
        err = self.refused("PATH_NOT_FOUND", os.path.join(self.x, "$HOME", "`whoami`"))
        self.assertIn("readings_tried", err.data["input"])

    def test_row12_relative_paths(self) -> None:
        folder = self.game("Game")
        err = self.refused("PATH_NOT_FOUND", "./Game", cwd=self.x)
        self.assertIn("full path", err.message)
        ctx = self.ctx(interactive=True, answers="y\n", cwd=self.x)
        res = ui.resolve_game_path(ctx, ["./Game"])
        self.assertEqual((res.resolved, res.relative), (folder, True))
        self.assertIn(f"Use {folder}?", ctx.stderr.getvalue())
        declined = self.ctx(interactive=True, answers="n\n", cwd=self.x)
        with self.assertRaises(GameportError) as caught:
            ui.resolve_game_path(declined, ["./Game"])
        self.assertEqual(caught.exception.name, "NEEDS_PATH")

    def test_row13_a_link_is_resolved(self) -> None:
        folder = self.game("Real Game")
        os.symlink(folder, os.path.join(self.x, "link"))
        res = self.resolve(os.path.join(self.x, "link"))
        self.assertEqual((res.resolved, res.path), (folder, os.path.join(self.x, "link")))

    def test_row14_raw_and_unescaped_both_exist(self) -> None:
        literal = self.game("My\\ Game")
        plain = self.game("My Game")
        err = self.refused("NEEDS_CHOICE", os.path.join(self.x, "My\\ Game"))
        self.assertEqual({c["value"] for c in err.choices}, {literal, plain})

    def test_row15_macos_app(self) -> None:
        self.game("Game.app", "Contents")
        err = self.refused("PATH_UNSUPPORTED", os.path.join(self.x, "Game.app"))
        self.assertIn("macOS app", err.message)

    def test_row16_images_and_archives(self) -> None:
        for ext in (".dmg", ".iso", ".zip", ".rar", ".7z"):
            path = write_bytes(os.path.join(self.x, f"game{ext}"), b"not a pe")
            err = self.refused("PATH_UNSUPPORTED", path)
            self.assertEqual(err.next_step_dict()["text"], paths.EXTRACT_FIRST, ext)

    def test_row17_installers(self) -> None:
        exe = write_pe(os.path.join(self.x, "setup_x.exe"), machine="i386")
        res = self.resolve(exe)
        self.assertEqual((res.kind, res.file, res.folder), ("exe", "setup_x.exe", self.x))
        msi = write_bytes(
            os.path.join(self.x, "game.msi"), paths.OLE_MAGIC + b"\xa1\xb1\x1a\xe1" + b"\0" * 504
        )
        self.assertEqual((self.resolve(msi).kind, self.resolve(msi).file), ("msi", "game.msi"))
        self.refused("NO_WINDOWS_GAME", write_bytes(os.path.join(self.x, "fake.msi"), b"PK\3\4"))

    def test_row18_installer_part(self) -> None:
        write_pe(os.path.join(self.x, "setup_x.exe"))
        part = write_bytes(os.path.join(self.x, "setup_x-1.bin"), b"\0" * 64)
        err = self.refused("PATH_UNSUPPORTED", part)
        self.assertIn("pass setup_x.exe", err.next_step_dict()["text"])
        self.assertEqual(err.data["installer"], os.path.join(self.x, "setup_x.exe"))

    def test_row19_a_game_exe_preselects_itself(self) -> None:
        folder = self.game("G")
        res = self.resolve(os.path.join(folder, "Game.exe"))
        self.assertEqual(
            (res.kind, res.folder, res.exe, res.folder_refused), ("exe", folder, "Game.exe", None)
        )
        home_exe = write_pe(os.path.join(self.home, "Game.exe"))
        self.assertIsNotNone(self.resolve(home_exe).folder_refused, "its folder would be the home folder")

    def test_row20_a_folder_without_a_pe(self) -> None:
        folder = os.path.join(self.x, "NotAGame")
        write_bytes(os.path.join(folder, "readme.txt"), b"hello")
        write_bytes(os.path.join(folder, "fake.exe"), b"MZ but nothing else")
        os.symlink(write_pe(os.path.join(self.r.outside, "Elsewhere.exe")), os.path.join(folder, "link.exe"))
        err = self.refused("NO_WINDOWS_GAME", folder)
        self.assertTrue(any(line.startswith("found: ") for line in err.evidence))

    def test_row21_refused_locations(self) -> None:
        os.makedirs(os.path.join(self.r.root, "bottles", "demo"))
        for raw in ("/", "~", "/Applications", self.r.root, os.path.join(self.r.root, "bottles", "demo")):
            self.assertEqual(self.refused("PATH_FORBIDDEN", raw).code, 33, raw)

    def test_row22_foreign_prefix_or_steam_library(self) -> None:
        prefix = os.path.join(self.x, "Bottles", "Other")
        os.makedirs(os.path.join(prefix, "dosdevices"))
        write_bytes(os.path.join(prefix, "system.reg"), b"WINE REGISTRY Version 2\n")
        inside = self.game(prefix, "drive_c", "Games", "G")
        self.assertEqual(self.refused("NEEDS_OPT_IN", inside).code, 24)
        res = self.resolve(inside, allow_foreign=True)
        self.assertEqual((res.kind, res.foreign), ("folder", prefix))
        steam = self.game("Steam", "steamapps", "common", "G")
        self.refused("NEEDS_OPT_IN", steam)
        self.refused("NEEDS_OPT_IN", os.path.join(steam, "Game.exe"))

    def test_row23_nothing_exists(self) -> None:
        err = self.refused("PATH_NOT_FOUND", os.path.join(self.x, "No Such Game"))
        self.assertEqual(err.code, 30)
        self.assertIn(os.path.join(self.x, "No Such Game"), err.data["input"]["readings_tried"])

    def test_row24_empty_non_interactive(self) -> None:
        for given in ([], [""], [" \t "], ["\n"]):
            with self.assertRaises(GameportError) as caught:
                ui.resolve_game_path(self.ctx(), given)
            self.assertEqual(caught.exception.code, 21, given)
        with self.assertRaises(GameportError) as caught:
            paths.normalise("  \n", home=self.home)
        self.assertEqual(caught.exception.code, 21)
        folder = self.game("Prompted")
        prompted = self.ctx(interactive=True, answers=f"\n{drag(folder)}\n")
        self.assertEqual(ui.resolve_game_path(prompted, []).resolved, folder)
        self.assertIn(ui.PATH_PROMPT, prompted.stderr.getvalue())

    def test_row25_two_paths(self) -> None:
        one, two = self.game("One"), self.game("Two")
        with self.assertRaises(GameportError) as caught:
            ui.resolve_game_path(self.ctx(), [one, two])
        self.assertEqual(
            (caught.exception.code, [c["value"] for c in caught.exception.choices]), (22, [one, two])
        )
        picked = ui.resolve_game_path(self.ctx(interactive=True, answers="2\n"), [one, two])
        self.assertEqual(picked.resolved, two)
        err = self.refused("NEEDS_CHOICE", f"{drag(one)} {drag(two)}")
        self.assertEqual([c["value"] for c in err.choices], [one, two])

    def test_row26_windows_path(self) -> None:
        for raw in ("C:\\Games\\X", '"C:\\Games\\X"', "D:/Games/X", "\\\\server\\share\\X"):
            err = self.refused("PATH_UNSUPPORTED", raw)
            self.assertEqual(err.next_step_dict()["text"], paths.WINDOWS_PATH_HINT, raw)

    def test_row27_eperm_and_eacces(self) -> None:
        folder = self.game("Protected", "Game")
        err = self.refused("NEEDS_FILES_ACCESS", folder, fs=DenyingFS(os.path.join(self.x, "Protected")))
        self.assertEqual(err.code, 16)
        if os.geteuid() == 0:
            self.skipTest("root ignores POSIX permissions")
        locked = os.path.join(self.x, "Locked")
        self.game(locked, "Game")
        os.chmod(locked, 0)
        err = self.refused("PATH_NO_PERMISSION", os.path.join(locked, "Game"))
        self.assertEqual(err.code, 32)
        self.assertTrue(err.next_step_dict()["command"].startswith("ls -ld "))

    def test_row28_a_leading_dash_after_double_dash(self) -> None:
        self.assertEqual(cli.parse_argv(["inspect", "--", "-weird"]).path, ["-weird"])
        folder = self.game("-weird")
        self.assertEqual(self.resolve(folder).resolved, folder)
        at_tty = ui.resolve_game_path(self.ctx(interactive=True, answers="y\n", cwd=self.x), ["-weird"])
        self.assertEqual(at_tty.resolved, folder)

    def test_row29_newlines_bidi_and_zero_width(self) -> None:
        for name in ("a\nb", "evil\u202eexe.txt", "zero\u200bwidth"):
            self.refused("PATH_UNSUPPORTED", os.path.join(self.x, name))
            folder = self.game(name)
            self.assertEqual(self.resolve(folder).resolved, folder, repr(name))

    def test_row30_a_folder_that_holds_the_root(self) -> None:
        """The folder above <root> (~/Library/Application Support, or /Volumes/Games after setup --root
        /Volumes/Games/gameport) would put gameport's own bottles and state into the game's copy."""
        container = self.game("Container")
        root = os.path.join(container, "gameport")
        os.makedirs(root)
        linked = os.path.join(self.x, "root-link")
        os.symlink(root, linked)
        for given in (root, linked):
            with self.subTest(root=given):
                with self.assertRaises(GameportError) as caught:
                    paths.resolve(container, home=self.home, root=given, cwd=self.r.base)
                self.assertEqual((caught.exception.code, caught.exception.name), (33, "PATH_FORBIDDEN"))
                self.assertIn("holds the gameport root", caught.exception.message)
                lone = paths.resolve(os.path.join(container, "Game.exe"), home=self.home, root=given)
                self.assertEqual(lone.kind, "exe")
                self.assertIn("holds the gameport root", lone.folder_refused or "")
        self.assertIsNone(paths.refused_reason(os.path.join(container, "game"), root=root))
        self.assertIsNone(paths.refused_reason(self.game("Other"), root=root))

    def test_row31_a_file_that_is_no_folder_exe_or_msi(self) -> None:
        """SPEC 5.2 step 5: anything other than a folder, an .exe or an .msi gives 31 with a hint; an .exe or
        an .msi without its header is still 34 (rows 17 and 20)."""
        cases = {
            "readme.txt": (b"hello", paths.OTHER_FILE_HINT),
            "manual.pdf": (b"%PDF-1.4\n", paths.OTHER_FILE_HINT),
            "no extension": (b"data", paths.OTHER_FILE_HINT),
            "game.dll": (build_pe(dll=True), paths.UNSUPPORTED_HINTS[".dll"]),
            "Start.bat": (b"@echo off\r\n", paths.UNSUPPORTED_HINTS[".bat"]),
            "START.CMD": (b"@echo off\r\n", paths.UNSUPPORTED_HINTS[".cmd"]),
            "install.sh": (b"#!/bin/sh\n", paths.UNSUPPORTED_HINTS[".sh"]),
        }
        for name, (data, hint) in cases.items():
            with self.subTest(name):
                err = self.refused("PATH_UNSUPPORTED", write_bytes(os.path.join(self.x, name), data))
                self.assertEqual((err.code, err.next_step_dict()["text"]), (31, hint))
        err = self.refused("NO_WINDOWS_GAME", write_bytes(os.path.join(self.x, "fake.exe"), b"MZ only"))
        self.assertEqual(err.evidence, ["found: fake.exe (no PE header)"])
        err = self.refused("NO_WINDOWS_GAME", write_bytes(os.path.join(self.x, "fake.msi"), b"PK\3\4"))
        self.assertEqual(err.evidence, ["found: fake.msi (no MSI header)"])


class BoundsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)

    def test_never_globs(self) -> None:
        write_pe(os.path.join(self.r.base, "Game", "Game.exe"))
        with self.assertRaises(GameportError) as caught:
            paths.resolve(os.path.join(self.r.base, "G*"), home=self.r.home)
        self.assertEqual(caught.exception.code, 30)
        star = os.path.join(self.r.base, "*")
        write_pe(os.path.join(star, "Game.exe"))
        self.assertEqual(paths.resolve(star, home=self.r.home).resolved, star)

    def test_only_the_given_folder_is_walked(self) -> None:
        folder = os.path.join(self.r.base, "Game")
        write_pe(os.path.join(folder, "bin", "Game.exe"))
        write_bytes(os.path.join(self.r.base, "sibling", "x.txt"), b"x")
        fs = RecordingFS()
        paths.resolve(folder, home=self.r.home, fs=fs)
        self.assertTrue(fs.scanned and all(p == folder or p.startswith(folder + "/") for p in fs.scanned))
        exe_fs = RecordingFS()
        paths.resolve(os.path.join(folder, "bin", "Game.exe"), home=self.r.home, fs=exe_fs)
        self.assertEqual(exe_fs.scanned, [])

    def test_too_many_files(self) -> None:
        folder = os.path.join(self.r.base, "Huge")
        for index in range(6):
            write_bytes(os.path.join(folder, f"f{index}.dat"), b"x")
        with mock.patch.object(paths, "MAX_ENTRIES", 5), self.assertRaises(GameportError) as caught:
            paths.resolve(folder, home=self.r.home)
        self.assertEqual((caught.exception.code, caught.exception.name), (33, "PATH_FORBIDDEN"))

    def test_invisible_character_sets(self) -> None:
        self.assertEqual(len(paths.BIDI), 12)
        self.assertEqual(len(paths.ZERO_WIDTH), 5)
        self.assertTrue({"\u202e", "\u2066", "\u061c"} <= paths.BIDI)
        self.assertTrue({"\u200b", "\u200d", "\ufeff"} <= paths.ZERO_WIDTH)
        package = os.path.dirname(paths.__file__)
        for name in sorted(os.listdir(package)):
            if name.endswith(".py"):
                with open(os.path.join(package, name), encoding="utf-8") as handle:
                    source = handle.read()
                self.assertFalse(
                    set(source) & (paths.BIDI | paths.ZERO_WIDTH), f"invisible characters in {name}"
                )

    def test_pe_sniffing(self) -> None:
        good = write_pe(os.path.join(self.r.base, "g.exe"), machine="arm64")
        self.assertTrue(paths.is_pe(good))
        dos = write_bytes(os.path.join(self.r.base, "dos.exe"), b"MZ" + b"\0" * 100)
        self.assertFalse(paths.is_pe(dos))
        self.assertFalse(paths.is_pe(write_bytes(os.path.join(self.r.base, "tiny.exe"), b"MZ")))


if __name__ == "__main__":
    unittest.main()
