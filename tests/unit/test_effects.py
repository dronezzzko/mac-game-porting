"""What `game settings` offers and what a launch runs on: a D3DM_* setting only with its recorded name
(R-GAME-05), the backend the engine itself runs when the chosen one cannot apply, and no dxmt through auto
(DESIGN 8.3)."""

from __future__ import annotations

import unittest

from tests.unit.bottlekit import GPTK, GPTK_ENGINE, NONE_ENGINE, RUNTIME, World, make_engine

from gameport import changes, effects, settings, winerun


class OfferTest(unittest.TestCase):
    def test_d3dm_settings_are_offered_only_with_their_recorded_name(self) -> None:
        world = World(self)
        make_engine(world.root, GPTK_ENGINE, d3dm_names=["D3DM_MTL4"])
        world.bottle()
        rows = {row["key"]: row for row in changes.describe(world.ctx, "demo")["settings"]}
        self.assertFalse(rows["d3dmetal.max_fps"]["available"])
        self.assertEqual(
            rows["d3dmetal.max_fps"]["reasons"], ["the imported D3DMetal build has no D3DM_MAX_FPS"]
        )
        self.assertTrue(rows["d3dmetal.metal4"]["available"])
        self.assertTrue(rows["hud.scale"]["available"])
        self.assertEqual(rows["launch.args"]["reasons"], [])
        unrecorded = effects.EngineFacts(world.root, GPTK_ENGINE, RUNTIME, GPTK, None)
        rows = {row["key"]: row for row in effects.describe(world.record(), unrecorded)}
        self.assertFalse(rows["d3dmetal.max_fps"]["available"])
        none = effects.engine_facts(world.root, NONE_ENGINE)
        rows = {row["key"]: row for row in effects.describe(dict(world.record(), engine=NONE_ENGINE), none)}
        self.assertIn("GPTK", rows["d3dmetal.max_fps"]["reasons"][0])


class BackendTest(unittest.TestCase):
    def test_a_backend_that_cannot_apply_leaves_the_engines_own(self) -> None:
        world = World(self)
        world.bottle(engine_id=NONE_ENGINE)
        changes.set_value(world.ctx, "demo", "backend", "dxvk")
        changes.keep_pending(world.ctx, "demo")
        self.assertEqual(winerun.launch_options(world.state, world.record()), {"backend": "dxvk"})
        changes.switch_engine(world.ctx, "demo", GPTK_ENGINE)
        record = world.record()
        facts = effects.engine_facts(world.root, GPTK_ENGINE)
        self.assertIn("+none engine", effects.effects(record, facts).inactive["backend"][0])
        self.assertEqual(winerun.launch_options(world.state, record), {"backend": "d3dmetal"})
        self.assertEqual(changes.describe(world.ctx, "demo")["backend"], "d3dmetal")
        no_exe = effects.effects(
            dict(record, engine=NONE_ENGINE, exe=None), effects.engine_facts(world.root, NONE_ENGINE)
        )
        self.assertEqual((no_exe.files, no_exe.launch["backend"]), ({}, "wined3d"))

    def test_auto_never_picks_dxmt(self) -> None:
        for auto in ({"gptk": "dxmt"}, {"none": "dxmt"}):
            with self.assertRaises(ValueError):
                settings.check_auto_backend(auto)
        self.assertEqual(settings.check_auto_backend({"none": "vkd3d"}), {"none": "vkd3d"})


if __name__ == "__main__":
    unittest.main()
