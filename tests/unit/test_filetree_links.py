"""filetree.escaping_links resolves every link as the kernel does, not by its text (SEC-05): a chain of
relative links that climbs out is caught at each link that leaves, dangling and looping links are reported,
links that stay inside are not, and the limit on links is this Mac's own (build-135). Two of its callers
refuse such a chain: the GPTK import (GPTK_IMAGE_INVALID, 54) and the runtime install (RUNTIME_INCOMPATIBLE,
56); port's refusal is in test_port_copy. Real temporary folders with real links; no Wine, no network."""

from __future__ import annotations

import errno
import os
import unittest

from tests.support.tmproots import make_dir
from tests.unit.test_gptk import GptkCase, build_volume
from tests.unit.test_runtime import RUNTIME_ID, TAR, RuntimeCase

from gameport import filetree, layout, runtime


def link(top: str, rel: str, target: str) -> str:
    path = os.path.join(top, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(target, path)
    return path


def write(top: str, rel: str, data: bytes = b"data") -> str:
    path = os.path.join(top, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def plant_chain(folder: str, depth: int, end: str = "") -> list[str]:
    """The review's chain in folder: deep/q -> .. (the folder itself), p1 -> deep/q/.. (inside by its text,
    really the folder's parent), pN -> p(N-1)/.. one level higher each, and leak -> p<depth><end>. Returns
    the links that lead out, every pN and leak; deep/q stays inside."""
    link(folder, "deep/q", "..")
    link(folder, "p1", "deep/q/..")
    for index in range(2, depth + 1):
        link(folder, f"p{index}", f"p{index - 1}/..")
    link(folder, "leak", f"p{depth}{end}")
    return [*(f"p{index}" for index in range(1, depth + 1)), "leak"]


def lines(top: str, rels: list[str]) -> list[str]:
    return sorted(f"{rel} -> {os.readlink(os.path.join(top, *rel.split('/')))}" for rel in rels)


class EscapingLinksTest(unittest.TestCase):
    def check(self, top: str) -> list[str]:
        """escaping_links on a snapshot of top, after proving it sound against the kernel: every link it
        lets through opens and its real path is inside top."""
        tree = filetree.snapshot(top, hashes=False)
        found = filetree.escaping_links(tree)
        reported = {line.split(" -> ", 1)[0] for line in found}
        real_top = os.path.realpath(top)
        for rel, item in tree.items():
            if item["type"] != "link" or rel in reported:
                continue
            path = os.path.join(top, *rel.split("/"))
            os.stat(path)
            real = os.path.realpath(path)
            self.assertTrue(real == real_top or real.startswith(real_top + os.sep), f"{rel} -> {real}")
        return sorted(found)

    def test_two_links_that_climb_out_together(self) -> None:
        base = make_dir(self, "two")
        game = os.path.join(base, "game")
        link(game, "self", ".")
        link(game, "out", "self/..")
        self.assertEqual(os.path.realpath(os.path.join(game, "out")), base, "the kernel leaves the folder")
        self.assertEqual(self.check(game), ["out -> self/.."])

    def test_every_link_of_a_climbing_chain_is_reported(self) -> None:
        base = make_dir(self, "chain")
        game = os.path.join(base, "games", "game")
        write(game, "Game.exe")
        write(base, "secret/private.txt", b"not the game's")
        leaving = plant_chain(game, 40, os.path.join(base, "secret"))
        self.assertEqual(os.path.realpath(os.path.join(game, "p40")), "/")
        self.assertEqual(self.check(game), lines(game, leaving))
        short = os.path.join(base, "short")
        write(short, "Game.exe")
        leaving = plant_chain(short, 1, "/secret")
        with open(os.path.join(short, "leak", "private.txt"), "rb") as handle:
            self.assertEqual(handle.read(), b"not the game's", "the kernel follows the chain out")
        self.assertEqual(self.check(short), lines(short, leaving))

    def test_links_that_stay_inside_are_not_reported(self) -> None:
        """The shapes the runtime and the GPTK image hold (spike-31, gptk-13), and chains that stay inside."""
        top = make_dir(self, "inside")
        write(top, "external/D3DMetal.framework/Versions/A/D3DMetal")
        write(top, "external/D3DMetal.framework/Versions/A/Resources/Info.plist")
        link(top, "external/D3DMetal.framework/Versions/Current", "A")
        link(top, "external/D3DMetal.framework/D3DMetal", "Versions/Current/D3DMetal")
        link(top, "external/D3DMetal.framework/Resources", "Versions/Current/Resources")
        write(top, "external/libd3dshared.dylib")
        link(top, "wine/x86_64-unix/d3d12.so", "../../external/libd3dshared.dylib")
        write(top, "wine/x86_64-unix/wine")
        link(top, "bin/wineloader", "../wine/x86_64-unix/wine")
        write(top, "x/y/z/file.txt")
        link(top, "deep", "x/y/z")
        link(top, "up", "deep/../..")
        link(top, "alias", "x")
        link(top, "through", "alias/y/../y/z/file.txt")
        link(top, "here", ".")
        link(top, "x/y/z/top", "../../..")
        link(top, "loop-free", "here/here/x/y/z/top/up")
        self.assertEqual(os.path.realpath(os.path.join(top, "up")), os.path.join(top, "x"))
        self.assertEqual(self.check(top), [])

    def test_absolute_dangling_and_looping_links_are_reported(self) -> None:
        top = make_dir(self, "broken")
        write(top, "file.txt")
        write(top, "sub/kept.txt")
        bad = {
            "abs": "/usr/lib",
            "abs-inside": os.path.join(top, "file.txt"),
            "back-in": f"../{os.path.basename(top)}/file.txt",
            "gone": "missing.dll",
            "sub/gone": "../sub/missing.dll",
            "into-a-file": "file.txt/more",
            "a": "b",
            "b": "a",
            "me": "me",
            "via-abs": "abs/lib",
        }
        for rel, target in bad.items():
            link(top, rel, target)
        link(top, "fine", "sub/kept.txt")
        self.assertEqual(self.check(top), sorted(f"{rel} -> {target}" for rel, target in bad.items()))

    def test_the_limit_on_links_is_the_kernels(self) -> None:
        """A lookup that follows 32 links opens and is not reported; at 33 macOS gives ELOOP (build-135)."""
        top = make_dir(self, "limit")
        write(top, "target.txt")
        link(top, "l1", "target.txt")
        for index in range(2, 35):
            link(top, f"l{index}", f"l{index - 1}")
        os.stat(os.path.join(top, f"l{filetree.MAX_LINKS}"))
        with self.assertRaises(OSError) as caught:
            os.stat(os.path.join(top, f"l{filetree.MAX_LINKS + 1}"))
        self.assertEqual(caught.exception.errno, errno.ELOOP)
        self.assertEqual(self.check(top), ["l33 -> l32", "l34 -> l33"])

    def test_a_hand_made_tree_takes_unrecorded_folders_as_written(self) -> None:
        tree = {
            "wine/bin/wine": {"type": "link", "target": "../lib/wine/x86_64-unix/wine"},
            "wine/lib/escape": {"type": "link", "target": "../../../../etc"},
            "a/self": {"type": "link", "target": "."},
            "a/out": {"type": "link", "target": "self/../.."},
        }
        self.assertEqual(
            filetree.escaping_links(tree), ["wine/lib/escape -> ../../../../etc", "a/out -> self/../.."]
        )


class GptkLinkChainTest(GptkCase):
    def test_a_chain_out_of_redist_lib_is_refused(self) -> None:
        volume = build_volume(make_dir(self, "chain"))
        write(volume, "redist/planted.dylib", b"outside redist/lib")
        unix = os.path.join(volume, "redist", "lib", "wine", "x86_64-unix")
        link(unix, "d/up", "..")
        link(unix, "c1", "d/up/..")
        link(unix, "c2", "c1/..")
        link(unix, "c3", "c2/..")
        link(unix, "extra.so", "c3/planted.dylib")
        with open(os.path.join(unix, "extra.so"), "rb") as handle:
            self.assertEqual(handle.read(), b"outside redist/lib")
        self.host.images[self.dmg] = volume
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertEqual(err.code, 54)
        self.assertEqual(
            sorted(err.evidence),
            ["wine/x86_64-unix/c3 -> c2/..", "wine/x86_64-unix/extra.so -> c3/planted.dylib"],
        )
        self.assert_nothing_left()


class RuntimeLinkChainTest(RuntimeCase):
    def test_a_chain_out_of_the_runtime_is_refused(self) -> None:
        self.add_runtime()
        real_tar = self.host._tar

        def tar_then_chain(argv: list[str]) -> tuple:
            answer = real_tar(argv)
            lib = os.path.join(argv[argv.index("-C") + 1], "Libraries", "Wine", "lib")
            link(lib, "d/up", "..")
            link(lib, "c1", "d/up/..")
            link(lib, "c2", "c1/..")
            link(lib, "c3", "c2/..")
            link(lib, "leak", "c3/archive")
            return answer

        self.host.handlers[TAR] = tar_then_chain
        err = self.expect("RUNTIME_INCOMPATIBLE", self.install)
        self.assertEqual(err.code, 56)
        self.assertIn("point outside the runtime", err.message)
        self.assertEqual(sorted(err.evidence), ["wine/lib/c3 -> c2/..", "wine/lib/leak -> c3/archive"])
        self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))
        self.assertFalse(os.path.exists(runtime.staging_dir(self.r.root, RUNTIME_ID)))


if __name__ == "__main__":
    unittest.main()
