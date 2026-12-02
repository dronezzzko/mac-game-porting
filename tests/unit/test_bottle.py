"""Bottles: creation as run iso1 measured it, resume, the isolation invariant, the busy probe, locks, deletion
that never follows links, one WINEMSYNC value per bottle, and the engine-switch handlers the runtime module
calls."""

from __future__ import annotations

import json
import os
import unittest
from typing import Any

from tests.support.tmproots import tree_snapshot
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, World, write_text
from tests.unit.gamekit import FOLDER, GAME, GameWorld

from gameport import bottle, changes, layout, ledger, recipe, steps, winerun
from gameport.errors import GameportError

FIX = "intro-aside"


def argv_tail(call: dict) -> list[str]:
    return [os.path.basename(call["argv"][0]), *call["argv"][1:]]


class CreateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)

    def test_create_follows_the_measured_steps(self) -> None:
        record = self.w.bottle()
        steps = [argv_tail(c) for c in self.w.calls()]
        self.assertEqual(
            steps,
            [
                ["wine", "wineboot", "--init"],
                ["wineserver", "-w"],
                [
                    "wine",
                    "reg",
                    "add",
                    "HKCU\\Software\\Wine\\DllOverrides",
                    "/v",
                    "winemenubuilder.exe",
                    "/t",
                    "REG_SZ",
                    "/d",
                    "",
                    "/f",
                ],
                ["wineserver", "-w"],
            ],
        )
        boot = self.w.calls()[0]
        self.assertEqual(boot["env"]["WINEDLLOVERRIDES"], "winemenubuilder.exe=")
        self.assertEqual(boot["timeout"], 300.0)
        self.assertNotIn("WINEDLLOVERRIDES", self.w.calls()[2]["env"])
        self.assertEqual(
            (record["state"], record["engine"], record["exe"]), ("ready", GPTK_ENGINE, "Demo Game.exe")
        )
        self.assertEqual(sorted(os.listdir(self.w.prefix("demo", "dosdevices"))), ["c:"])
        self.assertEqual(
            self.w.regvalue("HKCU\\Software\\Wine\\DllOverrides", "winemenubuilder.exe"), ("REG_SZ", "")
        )
        with open(layout.bottle_user_dirs(self.w.root, "demo"), encoding="utf-8") as handle:
            dirs = handle.read()
        self.assertIn(f'XDG_DOCUMENTS_DIR="{layout.bottle_home(self.w.root, "demo", "Documents")}"', dirs)
        self.assertEqual(dirs.count("\n"), 7)
        documents = self.w.prefix("demo", "drive_c", "users", "crossover", "Documents")
        self.assertEqual(os.readlink(documents), layout.bottle_home(self.w.root, "demo", "Documents"))
        for folder in (
            layout.bottle_cache(self.w.root, "demo", "dxvk"),
            layout.bottle_xdg(self.w.root, "demo", "data"),
            os.path.dirname(layout.gst_registry(self.w.root, GPTK_ENGINE)),
        ):
            self.assertTrue(os.path.isdir(folder), folder)
        self.assertEqual(bottle.isolation_violations(self.w.state, record), [])
        self.assertTrue(bottle.is_ready(self.w.state, "demo"))

    def test_create_resumes(self) -> None:
        self.w.bottle()
        count = len(self.w.host.calls)
        self.assertEqual(self.w.bottle()["state"], "ready")
        self.assertEqual(len(self.w.host.calls), count, "a ready bottle is left as it is")
        record = self.w.record()
        record["state"] = "creating"
        bottle.save(self.w.state, record)
        leftover = self.w.prefix("demo", "drive_c", "half-made.txt")
        write_text(leftover, "")
        start = len(self.w.host.calls)
        self.assertEqual(self.w.bottle()["state"], "ready")
        self.assertFalse(os.path.exists(leftover), "a bottle left creating is made again from nothing")
        first = argv_tail(self.w.calls(start)[0])
        self.assertEqual(first, ["wineserver", "-k"], "a server left by the interrupted run is stopped first")

    def test_dirty_after_an_installer_deadline(self) -> None:
        self.w.bottle()
        self.assertEqual(bottle.set_state(self.w.state, "demo", "dirty")["state"], "dirty")
        self.assertFalse(bottle.is_ready(self.w.state, "demo"))
        self.assertEqual(self.w.bottle()["state"], "dirty", "create() leaves a dirty bottle to port --resume")
        with self.assertRaises(GameportError) as caught:
            changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        self.assertEqual((caught.exception.name, caught.exception.code), ("CONFLICT", 94))
        self.assertEqual(caught.exception.next_step_dict()["command"], "gameport port --resume demo")
        bottle.set_state(self.w.state, "demo", "ready")
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        with self.assertRaises(ValueError):
            bottle.set_state(self.w.state, "demo", "creating")

    def test_port_resume_counts_a_dirty_bottle_as_created(self) -> None:
        step = bottle.create_step(self.w.ctx, "demo", engine_id=GPTK_ENGINE, exe="Demo Game.exe")
        steps.run_steps(self.w.ctx, "port-demo", [step])
        bottle.set_state(self.w.state, "demo", "dirty")
        count = len(self.w.host.calls)
        result = steps.run_steps(self.w.ctx, "port-demo", [step])
        self.assertEqual(result["steps"], [{"name": "bottle-demo", "status": "skipped"}])
        self.assertEqual((len(self.w.host.calls), self.w.record()["state"]), (count, "dirty"))

    def test_a_folder_that_is_not_a_bottle_is_left_alone(self) -> None:
        folder = layout.bottle_dir(self.w.root, "other")
        os.makedirs(folder)
        with open(os.path.join(folder, "save.dat"), "w") as handle:
            handle.write("keep me")
        with self.assertRaises(GameportError) as caught:
            self.w.bottle("other")
        self.assertEqual((caught.exception.name, caught.exception.code), ("CONFLICT", 94))
        self.assertEqual(os.listdir(folder), ["save.dat"])

    def test_wineboot_failure_and_timeout(self) -> None:
        wine = layout.engine_wine(self.w.root, GPTK_ENGINE)
        self.w.host.add([wine, "wineboot"], rc=1, stderr="err:process:exec_process failed", times=1)
        with self.assertRaises(GameportError) as caught:
            self.w.bottle()
        self.assertEqual((caught.exception.name, caught.exception.code), ("WINE_FAILED", 80))
        self.assertIn("err:process:exec_process failed", "\n".join(caught.exception.evidence))
        self.assertEqual(self.w.record()["state"], "creating")
        self.w.host.add([wine, "wineboot"], delay=400.0, times=1)
        with self.assertRaises(GameportError) as caught:
            self.w.bottle()
        self.assertEqual((caught.exception.name, caught.exception.code), ("TIMEOUT", 86))
        self.assertEqual(self.w.bottle()["state"], "ready", "the third run rebuilds it")

    def test_bad_values_and_a_missing_engine(self) -> None:
        for options in ({"sync": "esync"}, {"arch": "arm64"}, {"exe": "../x.exe"}, {"exe": "Game.app"}):
            with self.assertRaises(GameportError) as caught:
                self.w.bottle(**options)
            self.assertEqual(caught.exception.code, 2)
        with self.assertRaises(GameportError) as caught:
            self.w.bottle(engine_id="winecx-gptk-9.9.9+none")
        self.assertEqual((caught.exception.name, caught.exception.code), ("NOT_FOUND", 93))
        self.assertFalse(os.path.exists(layout.bottle_dir(self.w.root, "demo")))

    def test_create_step_and_dry_run(self) -> None:
        step = bottle.create_step(self.w.ctx, "stepped", engine_id=NONE_ENGINE)
        self.assertFalse(step.probe())
        self.assertIn("wineboot", step.describe())
        step.apply()
        self.assertTrue(step.verify())
        world = World(self)
        world.host.dry_run = True
        before = tree_snapshot(world.root)
        world.bottle("dry")
        self.assertEqual(tree_snapshot(world.root), before, "a dry run writes nothing")
        self.assertIn("run", [item["op"] for item in world.host.planned])


class IsolationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.record = self.w.bottle()

    def test_isolation_invariant(self) -> None:
        home_docs = os.path.join(self.w.r.outside, "fixture", "home", "Documents")
        os.makedirs(home_docs)
        documents = self.w.prefix("demo", "drive_c", "users", "crossover", "Documents")
        os.remove(documents)
        os.symlink(home_docs, documents)
        os.symlink("/", self.w.prefix("demo", "dosdevices", "z:"))
        with self.assertRaises(GameportError) as caught:
            bottle.check_isolation(self.w.state, self.record)
        err = caught.exception
        self.assertEqual((err.name, err.code), ("WINE_FAILED", 80))
        self.assertEqual(len(err.evidence), 2)
        self.assertIn(f"prefix/drive_c/users/crossover/Documents -> {home_docs}", err.evidence)
        self.assertIn("prefix/dosdevices/z: -> /", err.evidence)
        self.assertEqual(err.data["links"], err.evidence)

    def test_the_wine_default_prefix_would_fail(self) -> None:
        world = World(self)
        world.host.add([layout.engine_wine(world.root, GPTK_ENGINE), "reg"], rc=0)
        os.makedirs(layout.bottle_xdg(world.root, "leaky", "config"))
        record = bottle.new_record(
            "leaky", engine_id=GPTK_ENGINE, kind="game", sync="none", arch="x86_64", exe=None
        )
        world.host._wineboot(winerun.env(world.state, record))
        found = bottle.isolation_violations(world.state, record)
        self.assertEqual(len(found), 7, found)
        self.assertTrue(
            any(line.startswith("prefix/drive_c/users/crossover/Videos -> ~/Movies") for line in found)
        )

    def test_in_place_g_drive_is_the_only_exception(self) -> None:
        source = os.path.join(self.w.r.outside, "My Game")
        os.makedirs(source)
        bottle.link_in_place(self.w.ctx, "demo", source)
        record = self.w.record()
        self.assertEqual(record["in_place"], {"drive": "g:", "target": source})
        self.assertEqual(os.readlink(self.w.prefix("demo", "dosdevices", "g:")), source)
        bottle.check_isolation(self.w.state, record)
        bottle.link_in_place(self.w.ctx, "demo", source)
        elsewhere = os.path.join(self.w.r.outside, "Other")
        os.makedirs(elsewhere)
        os.symlink(elsewhere, self.w.prefix("demo", "dosdevices", "h:"))
        os.remove(self.w.prefix("demo", "dosdevices", "g:"))
        os.symlink(elsewhere, self.w.prefix("demo", "dosdevices", "g:"))
        found = bottle.isolation_violations(self.w.state, record)
        self.assertEqual(
            sorted(found), [f"prefix/dosdevices/g: -> {elsewhere}", f"prefix/dosdevices/h: -> {elsewhere}"]
        )


class BusyAndLockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.record = self.w.bottle()

    def test_bottle_busy(self) -> None:
        self.assertFalse(winerun.is_busy(self.w.state, self.record))
        server = layout.engine_wineserver(self.w.root, GPTK_ENGINE)
        self.w.host.add([server, "-k0"], rc=0)
        self.assertTrue(winerun.is_busy(self.w.state, self.record))
        before = tree_snapshot(layout.bottle_dir(self.w.root, "demo"))
        attempts = (
            lambda: winerun.ensure_idle(self.w.state, self.record),
            lambda: changes.set_value(self.w.ctx, "demo", "hud.enabled", "on"),
            lambda: changes.snapshot(self.w.ctx, "demo"),
            lambda: bottle.delete(self.w.ctx, "demo", confirmed=True),
            lambda: bottle.switch_engine(self.w.ctx, "demo", NONE_ENGINE),
        )
        for attempt in attempts:
            with self.assertRaises(GameportError) as caught:
                attempt()
            err = caught.exception
            self.assertEqual((err.name, err.code), ("BOTTLE_BUSY", 92))
            self.assertEqual(err.next_step_dict()["command"], "gameport game stop demo")
        self.assertEqual(tree_snapshot(layout.bottle_dir(self.w.root, "demo")), before, "nothing changed")
        self.assertEqual(ledger.changes(self.w.state, "demo"), [])
        probe = [c for c in self.w.calls() if c["argv"][1:] == ["-k0"]][-1]
        self.assertEqual(probe["env"]["WINEPREFIX"], layout.bottle_prefix(self.w.root, "demo"))

    def test_a_missing_engine_and_a_hung_server(self) -> None:
        server = layout.engine_wineserver(self.w.root, GPTK_ENGINE)
        self.w.host.add([server, "-k0"], rc=127, stderr="No such file or directory", times=1)
        with self.assertRaises(GameportError) as caught:
            winerun.is_busy(self.w.state, self.record)
        self.assertEqual((caught.exception.name, caught.exception.code), ("NOT_FOUND", 93))
        self.w.host.add([server, "-w"], delay=500.0, times=1)
        with self.assertRaises(GameportError) as caught:
            winerun.wait_idle(self.w.state, self.record)
        self.assertEqual((caught.exception.name, caught.exception.code), ("TIMEOUT", 86))

    def test_locks_are_reentrant_and_exclusive(self) -> None:
        with bottle.locked(self.w.state, "demo"), bottle.locked(self.w.state, "demo"):
            changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        with bottle.locked(self.w.state, "demo", shared=True), self.assertRaises(GameportError) as caught:
            changes.undo_last(self.w.ctx, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("LOCKED", 91))
        with (
            self.w.state.bottle_lock("demo", command="another gameport"),
            self.assertRaises(GameportError) as caught,
        ):
            changes.undo_last(self.w.ctx, "demo")
        self.assertEqual(caught.exception.code, 91)
        self.assertIn("another gameport", caught.exception.evidence[0])
        changes.undo_last(self.w.ctx, "demo")


def _add_fix(doc: dict[str, Any]) -> None:
    videos = f"{FOLDER}_Data/StreamingAssets/**/*.mp4"
    doc["fixes"].append({"id": FIX, "op": "move-aside", "from_glob": videos, "applied": False, "files": [],
                         "reason": "the intro videos", "offer_on": ["video-decode-missing"],
                         "source": None})  # fmt: skip


class LauncherLockTest(unittest.TestCase):
    """A change while a game started from its Finder launcher runs (CR-05): `game launch --from-launcher`
    holds the bottle's shared lock until the game quits, so the change's exclusive lock is refused. That is
    BOTTLE_BUSY (92) with `game stop`, as for a game that runs without the launcher, and nothing changes. The
    shared lock is taken here on a file descriptor of its own, which conflicts as the launcher's process
    would (tool-19, build-120)."""

    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()
        recipe.update(self.w.state, GAME, _add_fix)
        self.assertEqual(self.w.cli("--json", "game", "set", GAME, "d3dmetal.max_fps=60")[0], 0)
        self.assertEqual(self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")[0], 0)
        self.snap = changes.snapshot(self.w.ctx, GAME)["snapshot"]

    def launched(self) -> Any:
        """The bottle's lock as a running `game launch --from-launcher` holds it."""
        return self.w.state.bottle_lock(GAME, shared=True, command="game launch")

    def files(self) -> list[dict[str, Any]]:
        return [
            tree_snapshot(top)
            for top in (layout.bottle_dir(self.w.root, GAME), layout.game_dir(self.w.root, GAME))
        ]

    def assert_busy(self, *argv: str) -> None:
        code, env, _ = self.w.cli("--json", *argv)
        self.assertEqual((code, env["name"]), (92, "BOTTLE_BUSY"), (argv, env["message"]))
        self.assertEqual(env["next_step"]["command"], "gameport game stop demo", argv)

    def test_a_change_while_the_launchers_game_runs_is_92(self) -> None:
        before = self.files()
        self.w.run(GAME)
        with self.launched():
            for argv in (
                ("game", "set", GAME, "hud.enabled=on"),
                ("game", "unset", GAME, "d3dmetal.max_fps"),
                ("game", "undo", GAME),
                ("game", "confirm", GAME, "--main-menu", "yes"),
                ("game", "snapshot", GAME),
                ("game", "restore", GAME, self.snap),
                ("game", "deps", GAME, "add", "cjkfonts"),
                ("game", "fix", GAME, "apply", FIX),
            ):
                self.assert_busy(*argv)
            for attempt in (
                lambda: bottle.switch_engine(self.w.ctx, GAME, NONE_ENGINE),
                lambda: bottle.rollback_engine(self.w.ctx, GAME, "gptk"),
            ):
                with self.assertRaises(GameportError) as caught:
                    attempt()
                self.assertEqual((caught.exception.name, caught.exception.code), ("BOTTLE_BUSY", 92))
        self.assertEqual(self.files(), before, "nothing changed")
        self.w.host.running.clear()
        self.assertEqual(self.w.cli("--json", "game", "fix", GAME, "apply", FIX)[0], 0)
        self.assertEqual(self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "no")[0], 0)
        self.w.run(GAME)
        with self.launched():
            self.assert_busy("game", "fix", GAME, "revert", FIX)
        self.w.host.running.clear()
        self.assertEqual(self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")[0], 0, "once it quit")

    def test_a_launch_that_holds_the_lock_after_its_game_quit_is_named(self) -> None:
        """The launcher's process keeps the lock while its alert about a short run is open: LOCKED (91), and
        the evidence names the launch, not the change command whose record the lock file still holds."""
        with self.launched():
            code, env, _ = self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        self.assertEqual((code, env["name"]), (91, "LOCKED"))
        self.assertEqual(env["message"], "the bottle demo is open for launching; it cannot change now")
        self.assertEqual(
            env["data"]["evidence"], ["held by a launch (a shared lock); the bottle's wineserver is down"]
        )
        self.assertIn("alert", env["next_step"]["text"])
        self.assertIn("lock", env["data"])

    def test_another_change_command_holding_the_lock_is_91(self) -> None:
        """A change command's own Wine programs keep the wineserver up, and `game stop` would end that change
        halfway: the conflict stays LOCKED (91) and names that command."""
        self.w.run(GAME)
        with self.w.state.bottle_lock(GAME, command="game deps"):
            code, env, _ = self.w.cli("--json", "game", "set", GAME, "hud.enabled=on")
        self.assertEqual((code, env["name"]), (91, "LOCKED"))
        self.assertIn("(game deps)", env["data"]["evidence"][0])


class DeleteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_delete_does_not_follow_links(self) -> None:
        source = os.path.join(self.w.r.outside, "fixture", "source", "Demo Game")
        os.makedirs(os.path.join(source, "Data"))
        with open(os.path.join(source, "Demo Game.exe"), "wb") as handle:
            handle.write(b"MZ original")
        home_docs = os.path.join(self.w.r.outside, "fixture", "home", "Documents")
        os.makedirs(home_docs)
        with open(os.path.join(home_docs, "save.dat"), "w") as handle:
            handle.write("precious")
        bottle.link_in_place(self.w.ctx, "demo", source)
        documents = self.w.prefix("demo", "drive_c", "users", "crossover", "Documents")
        os.remove(documents)
        os.symlink(home_docs, documents)
        before = tree_snapshot(self.w.r.outside)
        with self.assertRaises(GameportError) as caught:
            bottle.delete(self.w.ctx, "demo", confirmed=False)
        self.assertEqual((caught.exception.name, caught.exception.code), ("NEEDS_CONFIRMATION", 20))
        self.assertTrue(os.path.isdir(layout.bottle_dir(self.w.root, "demo")))
        self.assertTrue(bottle.delete(self.w.ctx, "demo", confirmed=True))
        self.assertFalse(os.path.lexists(layout.bottle_dir(self.w.root, "demo")))
        self.assertEqual(tree_snapshot(self.w.r.outside), before, "both link targets are untouched")
        with self.assertRaises(GameportError) as caught:
            bottle.delete(self.w.ctx, "demo", confirmed=True)
        self.assertEqual(caught.exception.code, 93)

    def test_a_damaged_bottle_can_still_be_deleted(self) -> None:
        with open(layout.bottle_json(self.w.root, "demo"), "w") as handle:
            handle.write("{not json")
        with self.assertRaises(GameportError) as caught:
            bottle.load(self.w.state, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("STATE_INVALID", 90))
        self.assertTrue(bottle.delete(self.w.ctx, "demo", confirmed=True))


class MsyncTest(unittest.TestCase):
    def test_msync_consistent(self) -> None:
        world = World(self, environ={"WINEMSYNC": "1", "USER": "player"})
        world.bottle("plain")
        world.bottle("synced", sync="msync")
        synced = world.record("synced")
        winerun.run_program(world.state, synced, "C:\\gameport\\bin\\gp-mf-smoke.exe", game=True)
        winerun.is_busy(world.state, synced)
        by_bottle: dict[str, set] = {}
        for call in world.calls():
            name = os.path.basename(os.path.dirname(call["env"]["WINEPREFIX"]))
            by_bottle.setdefault(name, set()).add(call["env"].get("WINEMSYNC"))
        self.assertEqual(by_bottle, {"plain": {None}, "synced": {"1"}})
        start = len(world.host.calls)
        changes.set_value(world.ctx, "synced", "sync", "none")
        after = world.calls(start)
        self.assertEqual(after[0]["argv"][1:], ["-k0"])
        self.assertEqual(after[0]["env"]["WINEMSYNC"], "1")
        self.assertEqual((after[1]["argv"][1:], after[1]["env"].get("WINEMSYNC")), (["-k"], "1"))
        self.assertEqual(world.record("synced")["sync"], "none")
        winerun.run_program(world.state, world.record("synced"), "C:\\x.exe")
        self.assertNotIn("WINEMSYNC", world.host.calls[-1]["env"])
        changes.undo_last(world.ctx, "synced")
        tail = world.calls(start)
        kill = [i for i, c in enumerate(tail) if c["argv"][1:] == ["-k"]]
        self.assertEqual(len(kill), 2, "the server stops before each switch")
        self.assertTrue(all("WINEMSYNC" not in c["env"] for c in tail[kill[0] + 1 : kill[1]]))
        self.assertEqual(tail[kill[1]]["env"].get("WINEMSYNC"), None, "-k runs with the value being left")
        winerun.is_busy(world.state, world.record("synced"))
        self.assertEqual(world.host.calls[-1]["env"]["WINEMSYNC"], "1")


class ProgramTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_launch_settings_reach_only_the_game(self) -> None:
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        changes.keep_pending(self.w.ctx, "demo")
        changes.set_value(self.w.ctx, "demo", "dotnet.wxe_off", "off")
        record = self.w.record()
        argv, game_env = winerun.program_command(
            self.w.state, record, "C:\\Games\\Demo\\Demo Game.exe", ["-x"], game=True
        )
        self.assertEqual(
            argv, [layout.engine_wine(self.w.root, GPTK_ENGINE), "C:\\Games\\Demo\\Demo Game.exe", "-x"]
        )
        self.assertEqual(game_env["MTL_HUD_ENABLED"], "1")
        self.assertNotIn("DOTNET_EnableWriteXorExecute", game_env)
        _, helper_env = winerun.program_command(self.w.state, record, "C:\\gameport\\bin\\gp-winlist.exe")
        self.assertNotIn("MTL_HUD_ENABLED", helper_env)
        self.assertEqual(helper_env["DOTNET_EnableWriteXorExecute"], "0")
        cwd = os.path.join(self.w.prefix(), "drive_c")
        winerun.run_program(self.w.state, record, "C:\\gameport\\bin\\gp-winlist.exe", cwd=cwd, timeout=30)
        call = self.w.host.calls[-1]
        self.assertEqual((call["cwd"], call["timeout"]), (cwd, 30))
        self.assertEqual(winerun.launch_options(self.w.state, record), {"backend": "d3dmetal"})

    def test_bottle_for_game(self) -> None:
        self.assertEqual(bottle.bottle_for_game(self.w.state, "demo"), "demo")
        os.makedirs(layout.game_dir(self.w.root, "shooter"))
        with open(layout.game_local(self.w.root, "shooter"), "w") as handle:
            json.dump({"bottle": "demo"}, handle)
        self.assertEqual(bottle.bottle_for_game(self.w.state, "shooter"), "demo")
        for name, code in (("nothing-here", 93), ("Bad Id", 2)):
            with self.assertRaises(GameportError) as caught:
                bottle.bottle_for_game(self.w.state, name)
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
