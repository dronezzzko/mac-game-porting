"""Reversible file fixes (DESIGN 10.1, 7.4): move-aside inside the bottle's copy with a sha256 manifest, one
ledger change each, recorded in the recipe; hash-checked revert (88); refused on an in-place game (37)."""

from __future__ import annotations

import os
import unittest

from tests.support.tmproots import tree_snapshot
from tests.unit.gamekit import FOLDER, GAME, GameWorld

from gameport import changes, fixes, layout, ledger, recipe
from gameport.errors import GameportError

FIX = "intro-aside"
VIDEOS = [
    f"{FOLDER}_Data/StreamingAssets/bootup/01_intro.mp4",
    f"{FOLDER}_Data/StreamingAssets/bootup/02_logo.mp4",
]


def add_fix(world: GameWorld, glob: str = f"{FOLDER}_Data/StreamingAssets/**/*.mp4") -> None:
    def change(doc: dict) -> None:
        doc["fixes"].append(
            {
                "id": FIX,
                "op": "move-aside",
                "from_glob": glob,
                "applied": False,
                "files": [],
                "reason": "the intro videos",
                "offer_on": ["video-decode-missing"],
                "source": None,
            }
        )

    recipe.update(world.state, GAME, change)


def code_of(func, *args) -> tuple[str, int]:
    try:
        func(*args)
    except GameportError as err:
        return err.name, err.code
    raise AssertionError("no GameportError")


class FixTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        add_fix(self.w)
        self.store = os.path.join(layout.bottle_disabled(self.w.root, GAME), FIX)

    def test_list_counts_matches(self) -> None:
        listed = fixes.list_fixes(self.w.ctx, GAME)
        self.assertEqual([(f["id"], f["applied"], f["files"]) for f in listed["fixes"]], [(FIX, False, 2)])
        self.assertFalse(listed["in_place"])

    def test_apply_moves_aside_and_records(self) -> None:
        result = fixes.apply(self.w.ctx, GAME, FIX)
        self.assertEqual((result["result"], sorted(result["files"])), ("pending", VIDEOS))
        for rel in VIDEOS:
            self.assertFalse(os.path.exists(os.path.join(self.w.game_dir, rel)))
            self.assertTrue(os.path.isfile(os.path.join(self.store, "files", rel)))
        self.assertTrue(os.path.isfile(os.path.join(self.store, "manifest.json")))
        doc = recipe.load(self.w.root, GAME)
        fix = doc["fixes"][0]
        self.assertTrue(fix["applied"])
        self.assertEqual([f["path"] for f in fix["files"]], VIDEOS)
        entry = ledger.pending(self.w.state, GAME)
        self.assertEqual((entry["kind"], entry["key"], entry["after"]), ("fix", FIX, "applied"))
        self.assertEqual(code_of(fixes.apply, self.w.ctx, GAME, "no-such-fix"), ("NOT_FOUND", 93))

    def test_undo_puts_the_files_back(self) -> None:
        before = tree_snapshot(self.w.game_dir)
        fixes.apply(self.w.ctx, GAME, FIX)
        changes.undo_last(self.w.ctx, GAME, handlers={"fix": fixes.undo_step})
        self.assertEqual(tree_snapshot(self.w.game_dir), before)
        self.assertFalse(os.path.exists(self.store))
        self.assertFalse(recipe.load(self.w.root, GAME)["fixes"][0]["applied"])

    def test_revert_of_a_pending_apply_is_its_undo(self) -> None:
        before = tree_snapshot(self.w.game_dir)
        fixes.apply(self.w.ctx, GAME, FIX)
        result = fixes.revert(self.w.ctx, GAME, FIX)
        self.assertEqual(result["undone"]["key"], FIX)
        self.assertEqual(tree_snapshot(self.w.game_dir), before)
        self.assertEqual([e["result"] for e in ledger.changes(self.w.state, GAME)], ["undone"])

    def test_revert_of_a_kept_fix_is_a_new_change(self) -> None:
        fixes.apply(self.w.ctx, GAME, FIX)
        changes.keep_pending(self.w.ctx, GAME, "main menu: yes")
        result = fixes.revert(self.w.ctx, GAME, FIX)
        self.assertEqual(result["result"], "pending")
        for rel in VIDEOS:
            self.assertTrue(os.path.isfile(os.path.join(self.w.game_dir, rel)))
        self.assertEqual(code_of(fixes.revert, self.w.ctx, GAME, FIX), ("NOTHING_TO_UNDO", 96))
        changes.undo_last(self.w.ctx, GAME, handlers={"fix": fixes.undo_step})
        self.assertTrue(recipe.load(self.w.root, GAME)["fixes"][0]["applied"])
        self.assertFalse(os.path.exists(os.path.join(self.w.game_dir, VIDEOS[0])))

    def test_hash_checked_restore(self) -> None:
        fixes.apply(self.w.ctx, GAME, FIX)
        changes.keep_pending(self.w.ctx, GAME, "main menu: yes")
        with open(os.path.join(self.store, "files", VIDEOS[0]), "ab") as handle:
            handle.write(b"changed")
        self.assertEqual(code_of(fixes.revert, self.w.ctx, GAME, FIX), ("FILE_CHANGE_FAILED", 88))
        self.assertFalse(os.path.exists(os.path.join(self.w.game_dir, VIDEOS[1])), "nothing moved back")

    def test_restore_refuses_a_different_file_in_the_way(self) -> None:
        fixes.apply(self.w.ctx, GAME, FIX)
        changes.keep_pending(self.w.ctx, GAME, "main menu: yes")
        with open(os.path.join(self.w.game_dir, VIDEOS[0]), "wb") as handle:
            handle.write(b"a new file the game wrote")
        self.assertEqual(code_of(fixes.revert, self.w.ctx, GAME, FIX), ("FILE_CHANGE_FAILED", 88))

    def test_a_refused_revert_leaves_no_pending_change(self) -> None:
        """A revert its hash check refuses before anything moved is a failed change, not a pending one: its
        undo (moving the files aside again) could never run while they are still aside."""
        fixes.apply(self.w.ctx, GAME, FIX)
        changes.keep_pending(self.w.ctx, GAME, "main menu: yes")
        in_the_way = os.path.join(self.w.game_dir, VIDEOS[0])
        with open(in_the_way, "wb") as handle:
            handle.write(b"a new file the game wrote")
        self.assertEqual(code_of(fixes.revert, self.w.ctx, GAME, FIX), ("FILE_CHANGE_FAILED", 88))
        self.assertIsNone(ledger.pending(self.w.state, GAME))
        self.assertEqual([e["result"] for e in ledger.changes(self.w.state, GAME)], ["kept", "failed"])
        self.assertTrue(recipe.load(self.w.root, GAME)["fixes"][0]["applied"])
        self.assertTrue(os.path.isfile(os.path.join(self.store, "files", VIDEOS[1])), "nothing moved")
        os.unlink(in_the_way)
        changes.undo_last(self.w.ctx, GAME, handlers={"fix": fixes.undo_step})
        for rel in VIDEOS:
            self.assertTrue(os.path.isfile(os.path.join(self.w.game_dir, rel)))
        self.assertFalse(recipe.load(self.w.root, GAME)["fixes"][0]["applied"])

    def test_a_refused_apply_leaves_no_pending_change(self) -> None:
        os.makedirs(self.store)
        self.assertEqual(code_of(fixes.apply, self.w.ctx, GAME, FIX), ("FILE_CHANGE_FAILED", 88))
        self.assertIsNone(ledger.pending(self.w.state, GAME))
        self.assertEqual([e["result"] for e in ledger.changes(self.w.state, GAME)], ["failed"])
        for rel in VIDEOS:
            self.assertTrue(os.path.isfile(os.path.join(self.w.game_dir, rel)))

    def test_not_applied_cannot_be_reverted(self) -> None:
        self.assertEqual(code_of(fixes.revert, self.w.ctx, GAME, FIX), ("NOTHING_TO_UNDO", 96))

    def test_busy_bottle_and_pending_change_refuse(self) -> None:
        self.w.run(GAME)
        self.assertEqual(code_of(fixes.apply, self.w.ctx, GAME, FIX), ("BOTTLE_BUSY", 92))
        self.w.host.running.clear()
        changes.set_value(self.w.ctx, GAME, "hud.enabled", "on")
        self.assertEqual(code_of(fixes.apply, self.w.ctx, GAME, FIX), ("CONFLICT", 94))

    def test_glob_never_leaves_the_game_folder_or_follows_links(self) -> None:
        outside = os.path.join(self.w.r.outside, "secret.mp4")
        with open(outside, "wb") as handle:
            handle.write(b"x")
        os.symlink(outside, os.path.join(self.w.game_dir, f"{FOLDER}_Data", "StreamingAssets", "link.mp4"))
        location = fixes._game(self.w.ctx, GAME)[3]
        self.assertEqual(fixes.matches(location, f"{FOLDER}_Data/StreamingAssets/**/*.mp4"), VIDEOS)
        self.assertEqual(code_of(fixes.matches, location, "../*.mp4"), ("RECIPE_INVALID", 97))


class InPlaceTest(unittest.TestCase):
    def test_inplace_fix_refused(self) -> None:
        w = GameWorld(self, in_place=True)
        add_fix(w)
        before = tree_snapshot(w.source)
        with self.assertRaises(GameportError) as caught:
            fixes.apply(w.ctx, GAME, FIX)
        self.assertEqual((caught.exception.name, caught.exception.code), ("INPLACE_CONFLICT", 37))
        self.assertIn("copy mode", caught.exception.next_step_dict()["text"])
        self.assertEqual(tree_snapshot(w.source), before)
        self.assertEqual(ledger.changes(w.state, GAME), [])
        w.system()
        code, env, _ = w.cli("--json", "game", "fix", GAME, "apply", FIX)
        self.assertEqual((code, env["name"]), (37, "INPLACE_CONFLICT"))
        self.assertEqual(tree_snapshot(w.source), before)
        self.assertTrue(fixes.list_fixes(w.ctx, GAME)["in_place"])


if __name__ == "__main__":
    unittest.main()
