"""Apple's notices beside the Apple files a setting places in a bottle (LIC-03): MetalFX's nvngx.dll and
nvapi64.dll bring the engine's apple-notices/ into the bottle's prefix, outside drive_c, and take them away
again with the files."""

from __future__ import annotations

import os
import types
import unittest

from tests.unit.bottlekit import GPTK, GPTK_ENGINE, World, read_bytes

from gameport import bottle, changes, engine, gptk_verify, layout, placements, snapshots


class BottleNoticesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        self.top = layout.engine_dir(self.w.root, GPTK_ENGINE)
        self.engine_notices = os.path.join(self.top, engine.NOTICES)
        os.makedirs(self.engine_notices)
        for name in gptk_verify.DOCS:
            with open(os.path.join(self.engine_notices, name), "wb") as handle:
                handle.write(b"{\\rtf1 " + name.encode() + b"}")
        self.notices = placements.notices_dir(self.w.root, "demo")

    def test_metalfx_brings_apples_notices_and_undo_takes_them_away(self) -> None:
        changes.set_value(self.w.ctx, "demo", "d3dmetal.metalfx", "on")
        self.assertEqual(sorted(os.listdir(self.notices)), sorted(gptk_verify.DOCS))
        for name in gptk_verify.DOCS:
            self.assertEqual(
                read_bytes(os.path.join(self.notices, name)),
                read_bytes(os.path.join(self.engine_notices, name)),
            )
        prefix = layout.bottle_prefix(self.w.root, "demo")
        self.assertTrue(self.notices.startswith(prefix + os.sep), "a snapshot of the prefix carries them")
        self.assertFalse(self.notices.startswith(layout.bottle_drive_c(self.w.root, "demo") + os.sep))
        changes.undo_last(self.w.ctx, "demo")
        self.assertFalse(os.path.lexists(self.notices))

    def test_a_snapshot_keeps_the_notices_with_the_files(self) -> None:
        changes.set_value(self.w.ctx, "demo", "d3dmetal.metalfx", "on")
        changes.keep_pending(self.w.ctx, "demo")
        name = changes.snapshot(self.w.ctx, "demo")["snapshot"]
        copied = os.path.join(snapshots.folder(self.w.root, "demo", name), placements.NOTICES)
        self.assertEqual(sorted(os.listdir(copied)), sorted(gptk_verify.DOCS))

    def test_files_that_are_not_apples_bring_no_notices(self) -> None:
        dxvk = os.path.join(self.top, "dxvk", "x64", "d3d11.dll")
        wanted = {"backend": [(dxvk, "drive_c/windows/system32/d3d11.dll")]}
        self.assertEqual(placements.sync(self.w.host, self.w.root, "demo", wanted)["placed"], ["backend"])
        self.assertFalse(os.path.lexists(self.notices))

    def test_the_notices_follow_the_engine_they_come_from(self) -> None:
        lib = os.path.join(self.top, "wine", "lib", "wine", "x86_64-windows")
        wanted = {
            "d3dmetal.metalfx": [(os.path.join(lib, "nvngx.dll"), "drive_c/windows/system32/nvngx.dll")]
        }
        placements.sync(self.w.host, self.w.root, "demo", wanted)
        os.remove(os.path.join(self.engine_notices, "Read Me.rtf"))
        with open(os.path.join(self.engine_notices, "License.rtf"), "wb") as handle:
            handle.write(b"{\\rtf1 another licence}")
        placements.sync(self.w.host, self.w.root, "demo", wanted)
        self.assertEqual(sorted(os.listdir(self.notices)), ["Acknowledgements.rtf", "License.rtf"])
        self.assertEqual(read_bytes(os.path.join(self.notices, "License.rtf")), b"{\\rtf1 another licence}")
        placements.sync(self.w.host, self.w.root, "demo", {})
        self.assertFalse(os.path.lexists(self.notices))


class RestoredEngineNoticesTest(unittest.TestCase):
    """An engine whose notices were missing when MetalFX was placed, then restored (`gptk verify --repair`,
    assemble): each bottle with Apple files from that engine gets the notices too, under its own lock."""

    def setUp(self) -> None:
        self.w = World(self)
        self.warnings: list[str] = []
        self.w.ctx.ui = types.SimpleNamespace(warn=self.warnings.append)
        self.w.bottle()
        self.w.bottle("other")
        self.engine_notices = os.path.join(layout.engine_dir(self.w.root, GPTK_ENGINE), engine.NOTICES)
        self.assertFalse(os.path.lexists(self.engine_notices), "an engine assembled before the notices")
        changes.set_value(self.w.ctx, "demo", "d3dmetal.metalfx", "on")
        changes.keep_pending(self.w.ctx, "demo")
        self.notices = placements.notices_dir(self.w.root, "demo")
        self.assertFalse(os.path.lexists(self.notices))
        docs = layout.gptk_docs(self.w.root, GPTK)
        os.makedirs(docs)
        for name in gptk_verify.DOCS:
            with open(os.path.join(docs, name), "wb") as handle:
                handle.write(b"{\\rtf1 " + name.encode() + b"}")
        self.lib = layout.gptk_redist_lib(self.w.root, GPTK)

    def test_restoring_the_engines_notices_brings_them_into_its_bottles(self) -> None:
        self.assertEqual(engine.restore_notices(self.w.ctx, GPTK_ENGINE, self.lib), ["demo"])
        self.assertEqual(sorted(os.listdir(self.notices)), sorted(gptk_verify.DOCS))
        for name in gptk_verify.DOCS:
            self.assertEqual(
                read_bytes(os.path.join(self.notices, name)),
                read_bytes(os.path.join(self.engine_notices, name)),
            )
        self.assertFalse(
            os.path.lexists(placements.notices_dir(self.w.root, "other")), "nothing placed there"
        )
        self.assertEqual(self.warnings, [])

    def test_a_busy_bottle_is_skipped_with_a_warning(self) -> None:
        with bottle.locked(self.w.state, "demo", shared=True, command="game launch"):
            self.assertEqual(engine.restore_notices(self.w.ctx, GPTK_ENGINE, self.lib), [])
        self.assertFalse(os.path.lexists(self.notices))
        self.assertEqual(len(self.warnings), 1)
        self.assertIn("demo", self.warnings[0])
        self.assertEqual(engine.sync_bottle_notices(self.w.ctx, GPTK_ENGINE), ["demo"])
        self.assertEqual(sorted(os.listdir(self.notices)), sorted(gptk_verify.DOCS))


if __name__ == "__main__":
    unittest.main()
