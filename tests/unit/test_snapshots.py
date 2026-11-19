"""Snapshots of a prefix (newest 3 kept besides every pre-undo and pre-restore one, failures leave the prefix
as it was) and the placement store's recovery."""

from __future__ import annotations

import io
import itertools
import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.bottlekit import GPTK_ENGINE, World, make_engine

from gameport import changes, layout, placements, snapshots
from gameport.errors import GameportError
from gameport.host import CP
from gameport.ui import UI


class SnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.record = self.w.bottle()

    def take(self, reason: str, stamp: str, protect: tuple[str, ...] = ()) -> str:
        with mock.patch.object(snapshots, "utc_stamp", return_value=stamp):
            return snapshots.create(self.w.state, "demo", reason, self.record, protect=protect)

    def test_newest_three_are_kept(self) -> None:
        names = [self.take("manual", f"2026111{i}T000000Z") for i in range(5)]
        self.assertEqual(snapshots.names(self.w.root, "demo"), names[2:])
        self.assertFalse(os.path.exists(snapshots.folder(self.w.root, "demo", names[0]) + ".json"))
        kept = self.take("pre-deps", "20261116T000000Z", protect=(names[2],))
        self.assertEqual(snapshots.names(self.w.root, "demo"), [names[2], names[3], names[4], kept])
        side = snapshots.sidecar(self.w.root, "demo", kept)
        self.assertEqual(
            (side["engine"], side["reason"], side["exe"]), (GPTK_ENGINE, "pre-deps", "Demo Game.exe")
        )
        same = self.take("manual", "20261116T000000Z")
        self.assertEqual(same, "20261116T000000Z-manual")
        self.assertEqual(self.take("manual", "20261116T000000Z"), "20261116T000000Z-manual-2")
        with self.assertRaises(ValueError):
            self.take("Bad Reason", "20261117T000000Z")

    def test_pre_undo_and_pre_restore_snapshots_are_never_pruned(self) -> None:
        """They hold the prefix an undo or a restore replaced, saved games included (SEC-03), and do not count
        towards the newest 3."""
        kept = [
            self.take("pre-undo", "20261110T000000Z"),
            self.take("pre-restore", "20261111T000000Z"),
            self.take("pre-undo", "20261111T000000Z"),
        ]
        self.assertEqual(kept[2], "20261111T000000Z-pre-undo")
        self.assertEqual(self.take("pre-undo", "20261111T000000Z"), "20261111T000000Z-pre-undo-2")
        kept.append("20261111T000000Z-pre-undo-2")
        others = [self.take(reason, f"2026111{i}T000000Z") for i, reason in enumerate(("manual",) * 3, 2)]
        others += [self.take("pre-deps", "20261115T000000Z"), self.take("pre-switch", "20261116T000000Z")]
        self.assertEqual(snapshots.names(self.w.root, "demo"), sorted([*kept, *others[2:]]))
        self.assertEqual(snapshots.prune(self.w.state, "demo"), [])
        self.assertEqual(snapshots.prune(self.w.state, "demo", keep=1), others[2:4])
        self.assertEqual(snapshots.names(self.w.root, "demo"), sorted([*kept, others[4]]))

    def test_a_full_disk_leaves_no_partial_snapshot(self) -> None:
        self.w.host.add([CP], rc=1, stderr="cp: write error: No space left on device", times=1)
        with self.assertRaises(GameportError) as caught:
            changes.snapshot(self.w.ctx, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("DISK_SPACE", 44))
        self.assertEqual(snapshots.names(self.w.root, "demo"), [])
        self.w.host.add([CP], rc=1, stderr="cp: Operation not permitted", times=1)
        with self.assertRaises(GameportError) as caught:
            changes.snapshot(self.w.ctx, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("FILE_CHANGE_FAILED", 88))

    def test_a_failed_restore_puts_the_prefix_back(self) -> None:
        name = changes.snapshot(self.w.ctx, "demo")["snapshot"]
        with open(self.w.prefix("demo", "drive_c", "marker"), "w") as handle:
            handle.write("current")
        before = tree_snapshot(self.w.prefix())
        self.w.host.add([CP], rc=1, stderr="cp: write error: No space left on device", times=1)
        with self.assertRaises(GameportError) as caught:
            changes.restore(self.w.ctx, "demo", name)
        self.assertEqual(caught.exception.code, 44)
        self.assertEqual(tree_snapshot(self.w.prefix()), before)
        self.assertEqual(snapshots.names(self.w.root, "demo"), [name])
        self.assertEqual(changes.history(self.w.ctx, "demo")["changes"][0]["result"], "failed")
        with self.assertRaises(GameportError) as caught:
            snapshots.restore(self.w.state, "demo", "../../escape", self.record, keep_current_as="x")
        self.assertEqual(caught.exception.code, 93)


class RestoreRecordTest(unittest.TestCase):
    """A restore brings back the record its snapshot saved, also when pruning then drops that snapshot."""

    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        self.w.ctx.ui = UI(stdout=io.StringIO(), stderr=io.StringIO())
        clock = (f"20261120T0000{second:02d}Z" for second in itertools.count())
        stamps = mock.patch.object(snapshots, "utc_stamp", side_effect=lambda: next(clock))
        stamps.start()
        self.addCleanup(stamps.stop)

    def test_undo_of_a_switch_after_three_snapshots_restores_the_engine(self) -> None:
        switched = changes.switch_engine(
            self.w.ctx, "demo", make_engine(self.w.root, "winecx-gptk-4.8.1+none")
        )
        changes.keep_pending(self.w.ctx, "demo")
        for _ in range(3):
            changes.snapshot(self.w.ctx, "demo")
        changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)
        self.assertNotIn(switched["snapshot"], snapshots.names(self.w.root, "demo"), "pruned after use")

    def test_an_engine_undo_without_a_sidecar_still_restores_the_pin(self) -> None:
        switched = changes.switch_engine(
            self.w.ctx, "demo", make_engine(self.w.root, "winecx-gptk-4.8.1+none")
        )
        os.remove(snapshots.folder(self.w.root, "demo", switched["snapshot"]) + snapshots.SIDECAR)
        changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)

    def test_restoring_an_old_snapshot_brings_back_its_settings(self) -> None:
        old = changes.snapshot(self.w.ctx, "demo")["snapshot"]
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        changes.keep_pending(self.w.ctx, "demo")
        changes.snapshot(self.w.ctx, "demo")
        changes.snapshot(self.w.ctx, "demo")
        changes.restore(self.w.ctx, "demo", old)
        self.assertEqual(self.w.record()["settings"], {})


class PlacementStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        lib = os.path.join(layout.engine_lib(self.w.root, GPTK_ENGINE), "wine", "x86_64-windows")
        self.specs = [
            (os.path.join(lib, "nvngx.dll"), "drive_c/windows/system32/nvngx.dll"),
            (os.path.join(lib, "nvapi64.dll"), "drive_c/windows/system32/new.dll"),
        ]
        self.before = tree_snapshot(self.w.prefix("demo", "drive_c", "windows"))

    def test_place_and_unplace_round_trip_with_a_new_file(self) -> None:
        placements.place(self.w.host, self.w.root, "demo", "d3dmetal.metalfx", self.specs)
        self.assertTrue(os.path.isfile(self.w.system32("demo", "new.dll")))
        self.assertEqual(sorted(placements.placed(self.w.root, "demo")), ["d3dmetal.metalfx"])
        self.assertTrue(placements.unplace(self.w.host, self.w.root, "demo", "d3dmetal.metalfx"))
        self.assertEqual(tree_snapshot(self.w.prefix("demo", "drive_c", "windows")), self.before)
        self.assertFalse(placements.unplace(self.w.host, self.w.root, "demo", "d3dmetal.metalfx"))

    def test_an_interrupted_place_is_undone_the_same_way(self) -> None:
        real_rename = self.w.host.rename
        calls = []

        def rename_then_stop(src: str, dst: str, overwrite: bool = False) -> str:
            calls.append(src)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real_rename(src, dst, overwrite)

        with mock.patch.object(self.w.host, "rename", rename_then_stop), self.assertRaises(KeyboardInterrupt):
            placements.place(
                self.w.host,
                self.w.root,
                "demo",
                "backend",
                [
                    (self.specs[0][0], "drive_c/windows/system32/d3d11.dll"),
                    (self.specs[1][0], "drive_c/windows/system32/dxgi.dll"),
                ],
            )
        self.assertTrue(placements.unplace(self.w.host, self.w.root, "demo", "backend"))
        self.assertEqual(tree_snapshot(self.w.prefix("demo", "drive_c", "windows")), self.before)

    def test_two_owners_may_not_place_one_file(self) -> None:
        wanted = {"backend": [self.specs[0]], "d3dmetal.metalfx": [self.specs[0]]}
        with self.assertRaises(GameportError) as caught:
            placements.sync(self.w.host, self.w.root, "demo", wanted)
        self.assertEqual((caught.exception.name, caught.exception.code), ("CONFLICT", 94))
        with self.assertRaises(ValueError):
            placements.place(self.w.host, self.w.root, "demo", "x", [(self.specs[0][0], "../escape.dll")])
        with self.assertRaises(ValueError):
            placements.store(self.w.root, "demo", "Bad Owner")

    def test_a_missing_original_is_reported(self) -> None:
        placements.place(self.w.host, self.w.root, "demo", "d3dmetal.metalfx", self.specs[:1])
        stored = os.path.join(
            placements.store(self.w.root, "demo", "d3dmetal.metalfx"),
            "originals",
            "drive_c/windows/system32/nvngx.dll",
        )
        os.remove(stored)
        before = tree_snapshot(self.w.prefix())
        with self.assertRaises(GameportError) as caught:
            placements.unplace(self.w.host, self.w.root, "demo", "d3dmetal.metalfx")
        self.assertEqual(caught.exception.code, 88)
        self.assertEqual(
            tree_snapshot(self.w.prefix()), before, "nothing is changed when an original is gone"
        )

    def test_an_identical_file_interrupted_before_its_move_is_kept(self) -> None:
        source = self.w.system32("demo", "dxgi.dll")
        copy_of_original = os.path.join(layout.engine_lib(self.w.root, GPTK_ENGINE), "same-as-dxgi.dll")
        with open(source, "rb") as src, open(copy_of_original, "wb") as dst:
            dst.write(src.read())
        with (
            mock.patch.object(self.w.host, "rename", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            placements.place(
                self.w.host,
                self.w.root,
                "demo",
                "backend",
                [(copy_of_original, "drive_c/windows/system32/dxgi.dll")],
            )
        placements.unplace(self.w.host, self.w.root, "demo", "backend")
        self.assertEqual(tree_snapshot(self.w.prefix("demo", "drive_c", "windows")), self.before)


if __name__ == "__main__":
    unittest.main()
