"""Launching and stopping a game (DESIGN 10.2, 11.1, 11.4): the preflight and its codes, the spawned command,
the per-launch log folder, --test and --diagnose (23, 83, 84), plain launches, the launcher flow with its
alerts, D3DMetal shader-cache ownership, `game stop`, and that the source folder is never written."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.gamekit import (
    EXE,
    EXE_WIN,
    GAME,
    GPTK_ENGINE,
    NONE_ENGINE,
    PROVEN,
    RUNTIME,
    WINDOW,
    GameWorld,
    Windows,
    make_read_only,
    write_run,
)

from gameport import alerts, filetree, fixes, launch, layout, peers, recipe, runlogs, settings
from gameport.errors import GameportError

OSASCRIPT = ["/usr/bin/osascript"]


def failure(func, *args, **kwargs) -> GameportError:
    try:
        func(*args, **kwargs)
    except GameportError as err:
        return err
    raise AssertionError("no GameportError")


class LaunchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()

    def launch(self, **options):
        return failure(launch.launch_game, self.w.ctx, GAME, **options)

    def test_test_launch_returns_23_while_the_game_runs(self) -> None:
        self.w.spawn_game(hangs=True, stderr="0024:err:ntoskrnl:ZwLoadDriver failed: c00000e5\n")
        cache = os.path.join(self.w.cache, "d3dm", EXE)
        windows = Windows(self.w.clock, [WINDOW], after=20)
        seen = self.w.peers(windows=windows, on_proof=lambda: os.makedirs(cache, exist_ok=True))
        err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("NEEDS_VISUAL_CHECK", 23))
        self.assertTrue(err.data["running"])
        self.assertEqual(err.data["window"]["title"], WINDOW["title"])
        self.assertTrue(err.data["proof"]["proven"])
        self.assertEqual(err.next_step_dict()["command"], f"gameport game confirm {GAME} --main-menu yes")
        self.assertEqual(self.w.host.signals, [], "the game is never stopped by the launch")
        spawned = self.w.spawned()
        self.assertEqual(len(spawned), 1)
        self.assertEqual(spawned[0]["argv"][:2], [self.w.wine(), EXE_WIN])
        self.assertEqual(spawned[0]["cwd"], self.w.game_dir)
        self.assertEqual(spawned[0]["env"]["WINEPREFIX"], layout.bottle_prefix(self.w.root, GAME))
        run = self.w.latest_run()
        self.assertEqual(spawned[0]["stderr_path"], os.path.join(run, "wine.log"))
        facts = self.w.launch_json()
        self.assertEqual(
            (facts["mode"], facts["window"]["first_s"], facts["backend"]), ("test", 20.0, "d3dmetal")
        )
        self.assertEqual(facts["d3dm_before"], ["GalaxyClient.exe"])
        self.assertEqual(facts["d3dm_new"], [EXE])
        self.assertNotIn("WINEDEBUG", [k for k in facts["env_keys"] if k == "GST_DEBUG"])
        for name in ("wine.log", "windows.txt", "ps.txt", "proof.json", "vmmap.txt"):
            self.assertTrue(os.path.isfile(os.path.join(run, name)), name)
        with open(os.path.join(run, "ps.txt"), encoding="utf-8") as handle:
            self.assertIn(EXE_WIN, handle.read())
        entry = self.w.state.manifest(reload=True).find(f"external:d3dm-cache:{GAME}:{EXE}")
        self.assertEqual((entry["owned"], entry["path"]), (True, f"$DARWIN_USER_CACHE_DIR/d3dm/{EXE}"))
        self.assertIsNone(self.w.state.manifest().find(f"external:d3dm-cache:{GAME}:GalaxyClient.exe"))
        self.assertEqual(seen["proof"][0]["image"], EXE)
        self.assertNotIn("D3DM_VENDOR_ID", seen["proof"][0]["env"])

    def test_diagnose_captures_at_30_and_90_seconds(self) -> None:
        self.w.spawn_game(hangs=True)
        self.w.peers(windows=Windows(self.w.clock, [WINDOW], after=10))
        err = self.launch(test=True, diagnose=True)
        self.assertEqual(err.code, 23)
        env = self.w.spawned()[0]["env"]
        run = self.w.latest_run()
        self.assertEqual(env["WINEDEBUG"], f"{EXE}:+loaddll,+timestamp,+pid")
        self.assertEqual((env["GST_DEBUG"], env["GST_DEBUG_FILE"]), ("WINE:4", os.path.join(run, "gst.log")))
        with open(os.path.join(run, "windows.txt"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("# t+30 s", text)
        self.assertIn("# t+90 s", text)
        self.assertIn('class="UnityWndClass"', text)
        with open(os.path.join(run, "d3dmetal-syslog.txt"), encoding="utf-8") as handle:
            self.assertTrue(handle.read().startswith("Timestamp"))
        log = [c["argv"] for c in self.w.host.calls if c["argv"][0] == "/usr/bin/log"]
        self.assertEqual(log[0][:6], ["/usr/bin/log", "show", "--style", "compact", "--start", log[0][5]])
        self.assertEqual(log[0][-2:], ["--predicate", 'category == "D3DMetal"'])

    def test_early_exit_is_launch_failed(self) -> None:
        self.w.spawn_game(
            rc=1, polls=2, stderr="arch: posix_spawnp: /usr/bin/true: Bad CPU type in executable\n"
        )
        self.w.peers()
        err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("LAUNCH_FAILED", 83))
        self.assertIn("rosetta-missing", err.data["signatures"])
        self.assertEqual(self.w.launch_json()["exit"]["rc"], 1)

    def test_no_window_by_the_deadline_is_launch_failed(self) -> None:
        self.w.spawn_game(hangs=True)
        self.w.peers()
        err = self.launch(test=True, timeout=60)
        self.assertEqual(err.code, 83)
        self.assertIn("showed no window", err.message)
        self.assertTrue(err.data["running"])
        facts = self.w.launch_json()
        self.assertTrue(facts["alive_at_end"])
        self.assertIn("no-window", facts["signatures"])

    def test_unproven_d3dmetal_is_84(self) -> None:
        self.w.spawn_game(hangs=True)
        unproven = dict(
            PROVEN,
            d3dmetal_images=[],
            signals=1,
            proven=False,
            signal_images=False,
            reasons=["vmmap showed no D3DMetal"],
        )
        self.w.peers(windows=Windows(self.w.clock, [WINDOW]), proof=unproven)
        err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("RENDER_UNPROVEN", 84))
        self.assertIn("vmmap showed no D3DMetal", err.message)

    def test_engine_log_adapter_proves_signal_one(self) -> None:
        """Unity's log names the adapter and device id but no vendor (spike-120): with D3DMetal mapped, the
        game proof has both signals, whatever the strict self-test signal said."""
        log_args = ["-logFile", "{logdir_win}\\Player.log"]
        recipe.update(self.w.state, GAME, lambda doc: doc["launch"].update(log_args=log_args))
        self.w.spawn_game(hangs=True)
        expected = {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002", "device_id": "0x66af"}
        partial = dict(
            PROVEN,
            adapter="AMD Compatibility Mode",
            vendor_id=None,
            device_id="0x66af",
            signals=1,
            proven=False,
            signal_adapter=False,
            expected=expected,
        )

        def window_after_the_log(ctx, bottle_id):
            folder = runlogs.prefix_log_dir(self.w.root, GAME, runlogs.stamps(self.w.root, GAME)[0])
            with open(os.path.join(folder, "Player.log"), "w", encoding="utf-8") as handle:
                handle.write("Direct3D:\n    Renderer: AMD Compatibility Mode (ID=0x66af)\n    Vendor:   \n")
            return [dict(WINDOW)]

        seen = self.w.peers(windows=window_after_the_log, proof=partial)
        err = self.launch(test=True)
        self.assertEqual(err.code, 23, err.message)
        found = err.data["proof"]
        self.assertEqual((found["level"], found["images"], found["adapter"]), ("two-signal", True, True))
        self.assertEqual((found["signals"], found["reasons"]), (2, []))
        observed = seen["proof"][-1]["observed"]
        self.assertEqual((observed["adapter"], observed["device_id"]), ("AMD Compatibility Mode", "0x66af"))
        argv = self.w.spawned()[-1]["argv"]
        self.assertEqual(argv[-2], "-logFile")
        self.assertTrue(argv[-1].startswith("C:\\gameport\\logs\\") and argv[-1].endswith("\\Player.log"))
        self.assertTrue(os.path.islink(os.path.join(self.w.latest_run(), "game.log")))

    def test_the_proof_runs_through_proof_capture(self) -> None:
        """A freshly ported Unity game (no curated recipe): peers.proof hands the launch's environment and the
        adapter from the engine log on to the real gameport.proof.capture (pgrep and vmmap are scripted)."""
        lib = os.path.realpath(layout.engine_lib(self.w.root, GPTK_ENGINE))
        image = os.path.join(lib, "external", "D3DMetal.framework", "Versions", "A", "D3DMetal")
        self.w.host.add(["/usr/bin/pgrep", "-f"], stdout="70001\n")
        vmmap = f"__TEXT  10b5c8000-10b5cc000 [ 16K 16K 0K 0K] r-x/r-x SM=COW  {image}\n"
        self.w.host.add(["/usr/bin/vmmap", "-w", "70001"], stdout=vmmap)
        self.w.spawn_game(hangs=True)

        def window_after_the_log(ctx, bottle_id):
            folder = runlogs.prefix_log_dir(self.w.root, GAME, runlogs.stamps(self.w.root, GAME)[0])
            with open(os.path.join(folder, "Player.log"), "w", encoding="utf-8") as handle:
                handle.write("Direct3D:\n    Renderer: AMD Compatibility Mode (ID=0x66af)\n    Vendor:   \n")
            return [dict(WINDOW)]

        with mock.patch.object(peers, "windows", window_after_the_log):
            err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("NEEDS_VISUAL_CHECK", 23), err.message)
        self.assertEqual((err.data["proof"]["signals"], err.data["proof"]["proven"]), (2, True))
        self.assertEqual((err.data["proof"]["adapter"], err.data["proof"]["level"]), (True, "two-signal"))
        self.assertEqual(err.data["proof"]["adapter_name"], "AMD Compatibility Mode")
        vmmaps = [c["argv"] for c in self.w.host.calls if c["argv"][0] == "/usr/bin/vmmap"]
        self.assertEqual(vmmaps, [["/usr/bin/vmmap", "-w", "70001"]])

    def scripted_proof(self, *images: str) -> None:
        """pgrep finds the game as pid 70001, and vmmap of it lists `images` (under the engine's lib)."""
        lib = os.path.realpath(layout.engine_lib(self.w.root, GPTK_ENGINE))
        self.w.host.add(["/usr/bin/pgrep", "-f"], stdout="70001\n")
        lines = "".join(
            f"__TEXT  10b5c8000-10b5cc000 [ 16K 16K 0K 0K] r-x/r-x SM=COW  {os.path.join(lib, rel)}\n"
            for rel in images
        )
        self.w.host.add(["/usr/bin/vmmap", "-w", "70001"], stdout=lines)

    def test_d3dmetal_mapped_in_a_game_without_an_engine_log_is_proven(self) -> None:
        """Most games write no engine log, so they never report an adapter: D3DMetal mapped in the game's
        process is the proof there (level "images"), not RENDER_UNPROVEN (84)."""
        self.scripted_proof("external/D3DMetal.framework/Versions/A/D3DMetal")
        self.w.spawn_game(hangs=True)
        with mock.patch.object(peers, "windows", Windows(self.w.clock, [WINDOW])):
            err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("NEEDS_VISUAL_CHECK", 23), err.message)
        found = err.data["proof"]
        self.assertEqual((found["proven"], found["level"]), (True, "images"))
        self.assertEqual((found["images"], found["adapter"], found["adapter_name"]), (True, None, None))
        self.assertEqual(found["signals"], 1)
        self.assertIn("no adapter", found["reasons"][0])
        self.assertEqual(self.w.launch_json()["proof"]["level"], "images")
        with open(os.path.join(self.w.latest_run(), "proof.json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["level"], "images")

    def test_no_d3dmetal_image_in_any_matching_process_is_84(self) -> None:
        self.scripted_proof("external/libd3dshared.dylib")
        self.w.spawn_game(hangs=True)
        with mock.patch.object(peers, "windows", Windows(self.w.clock, [WINDOW])):
            err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("RENDER_UNPROVEN", 84))
        self.assertIn("vmmap showed no D3DMetal.framework/Versions/A/D3DMetal", err.message)
        self.assertEqual((err.data["proof"]["proven"], err.data["proof"]["level"]), (False, None))

    def test_an_engine_log_naming_another_adapter_is_84(self) -> None:
        """D3DMetal mapped, but the engine log names the Mac's own GPU (as DXVK and vkd3d report it): the
        evidence contradicts D3DMetal, so the launch is RENDER_UNPROVEN even with signal 2 present."""
        self.scripted_proof("external/D3DMetal.framework/Versions/A/D3DMetal")
        self.w.spawn_game(hangs=True)

        def window_after_the_log(ctx, bottle_id):
            folder = runlogs.prefix_log_dir(self.w.root, GAME, runlogs.stamps(self.w.root, GAME)[0])
            with open(os.path.join(folder, "Player.log"), "w", encoding="utf-8") as handle:
                handle.write("Direct3D:\n    Renderer: Apple M6 (ID=0x0)\n    Vendor:   \n")
            return [dict(WINDOW)]

        with mock.patch.object(peers, "windows", window_after_the_log):
            err = self.launch(test=True)
        self.assertEqual((err.name, err.code), ("RENDER_UNPROVEN", 84))
        found = err.data["proof"]
        self.assertEqual((found["images"], found["adapter"], found["proven"]), (True, False, False))
        self.assertIn("names the adapter 'Apple M6', not D3DMetal's 'AMD Compatibility Mode'", err.message)

    def test_failed_launch_verdicts_name_the_game_in_their_next_step(self) -> None:
        """83 and 84 point at `game diagnose` for this game, never at the table's `<id>` placeholder."""
        command = f"gameport game diagnose {GAME}"
        self.w.spawn_game(rc=1, polls=2, times=1)
        self.w.peers()
        exited = self.launch(test=True)
        self.w.host.running.clear()
        self.w.spawn_game(hangs=True)
        no_window = self.launch(test=True, timeout=60)
        self.w.host.running.clear()
        unproven = dict(PROVEN, d3dmetal_images=[], signal_images=False, proven=False)
        self.w.peers(windows=Windows(self.w.clock, [WINDOW]), proof=unproven)
        not_proven = self.launch(test=True)
        self.assertEqual([e.code for e in (exited, no_window, not_proven)], [83, 83, 84])
        for err in (exited, no_window, not_proven):
            self.assertEqual(err.next_step_dict()["command"], command, err.message)
            self.assertNotIn("<id>", err.next_step_dict()["text"])
        self.w.host.running.clear()
        code, env, _ = self.w.cli("--json", "game", "launch", GAME, "--test")
        self.assertEqual((code, env["next_step"]["command"]), (84, command))

    def test_plain_launch_returns_while_running(self) -> None:
        self.w.spawn_game(hangs=True)
        self.w.peers()
        result = launch.launch_game(self.w.ctx, GAME)
        self.assertTrue(result["running"])
        self.assertIn("is starting", result["message"])
        self.assertEqual(self.w.launch_json()["mode"], "plain")

    def test_plain_launch_that_stops_at_once(self) -> None:
        self.w.spawn_game(rc=3, polls=1)
        self.w.peers()
        err = self.launch()
        self.assertEqual((err.name, err.code), ("LAUNCH_FAILED", 83))

    def test_game_arguments_and_launch_settings(self) -> None:
        self.w.spawn_game(hangs=True)
        self.w.peers()
        recipe.update(self.w.state, GAME, lambda doc: doc["launch"].update(args=["-screen-fullscreen", "0"]))
        launch.launch_game(self.w.ctx, GAME, game_args=["-skipintro"])
        log_file = f"C:\\gameport\\logs\\{runlogs.stamps(self.w.root, GAME)[0]}\\Player.log"
        self.assertEqual(
            self.w.spawned()[0]["argv"][2:],
            ["-screen-fullscreen", "0", "-logFile", log_file, "-skipintro"],
        )
        name, spec = settings.key_spec("hud.enabled")
        self.assertEqual(spec["env"]["on"], {"MTL_HUD_ENABLED": "1"})

    def test_logs_are_pruned_to_ten(self) -> None:
        for _ in range(12):
            runlogs.create(self.w.state, GAME)
        self.assertEqual(len(runlogs.stamps(self.w.root, GAME)), runlogs.KEEP)
        self.assertTrue(os.path.islink(os.path.join(layout.bottle_logs(self.w.root, GAME), "latest")))


class PreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)

    def test_no_rosetta_at_launch(self) -> None:
        self.w.system(rosetta=False)
        self.w.host.add(OSASCRIPT, stdout="OK\n")
        self.w.peers()
        err = failure(launch.launch_game, self.w.ctx, GAME, from_launcher=True)
        self.assertEqual((err.name, err.code), ("NEEDS_ROSETTA_LICENSE", 12))
        alert = [c["argv"] for c in self.w.host.calls if c["argv"][0] == "/usr/bin/osascript"]
        self.assertEqual(len(alert), 1)
        self.assertEqual(alert[0][-3:-1], ["Demo Game could not start", alerts.ROSETTA_TEXT])
        self.assertIn("A macOS upgrade can remove Rosetta", alerts.ROSETTA_TEXT)
        self.assertIn("./setup", alerts.ROSETTA_TEXT)
        self.assertIn("display alert (item 1 of argv)", " ".join(alert[0]))
        self.assertEqual(self.w.spawned(), [], "the game is not started")
        self.assertEqual(runlogs.stamps(self.w.root, GAME), [])
        code, env, _ = self.w.cli("--json", "game", "launch", GAME, "--from-launcher")
        self.assertEqual((code, env["name"]), (12, "NEEDS_ROSETTA_LICENSE"))

    def test_outside_the_desktop_session_is_26(self) -> None:
        """A game window opens only in the Mac's desktop (Aqua) session, not over SSH (rel-15): every mode
        stops at 26 before the game starts, instead of an 83 after the whole deadline or a false start."""
        self.w.system(session="Background")
        self.w.spawn_game(hangs=True)
        self.w.peers()
        for mode in ({}, {"test": True}, {"test": True, "diagnose": True}):
            with self.subTest(**mode):
                err = failure(launch.launch_game, self.w.ctx, GAME, **mode)
                self.assertEqual((err.name, err.code), ("NEEDS_GUI_SESSION", 26))
                self.assertIn("not the Mac's desktop session", err.message)
        code, env, _ = self.w.cli(
            "game", "launch", GAME, "--test", "--diagnose", "--json", "--non-interactive"
        )
        self.assertEqual((code, env["name"]), (26, "NEEDS_GUI_SESSION"), env)
        self.assertIn("desktop session", env["next_step"]["text"])
        self.assertEqual(self.w.spawned(), [], "the game is not started")
        self.assertEqual(runlogs.stamps(self.w.root, GAME), [], "no run folder is made")

    def test_gptk_required_on_a_none_engine_is_13(self) -> None:
        w = GameWorld(self, engine=NONE_ENGINE)
        w.system()
        recipe.update(w.state, GAME, lambda doc: doc["engine"].update(requires=["d3dmetal"]))
        err = failure(launch.launch_game, w.ctx, GAME, test=True)
        self.assertEqual((err.name, err.code), ("NEEDS_GPTK_IMAGE", 13))
        self.assertEqual(w.spawned(), [])

    def test_running_bottle_is_92(self) -> None:
        self.w.system()
        self.w.run(GAME)
        self.assertEqual(failure(launch.launch_game, self.w.ctx, GAME).code, 92)

    def test_isolation_violation_is_80(self) -> None:
        self.w.system()
        os.symlink(self.w.r.outside, os.path.join(layout.bottle_drive_c(self.w.root, GAME), "leak"))
        err = failure(launch.launch_game, self.w.ctx, GAME)
        self.assertEqual((err.name, err.code), ("WINE_FAILED", 80))

    def test_changed_engine_file_is_90_and_53_when_quarantined(self) -> None:
        self.w.system()
        wine = self.w.wine()
        with open(wine, "ab") as handle:
            handle.write(b" changed")
        self.assertEqual(failure(launch.launch_game, self.w.ctx, GAME).name, "STATE_INVALID")
        self.w.host.xattrs[wine] = {"com.apple.quarantine": "0083;6afddf3c;;"}
        err = failure(launch.launch_game, self.w.ctx, GAME)
        self.assertEqual((err.name, err.code), ("QUARANTINE_BLOCKED", 53))

    def test_a_linked_wine_loader_matches_its_record(self) -> None:
        """winecx-gptk's wine/bin/wine is a link to ../lib/wine/x86_64-unix/wine, and files.json records a
        link with its target but no size (filetree.snapshot, as runtime install writes it)."""
        self.w.system()
        loaders = []
        for top in (layout.runtime_dir(self.w.root, RUNTIME), layout.engine_dir(self.w.root, GPTK_ENGINE)):
            loader = os.path.join(top, "wine", "lib", "wine", "x86_64-unix", "wine")
            os.makedirs(os.path.dirname(loader), exist_ok=True)
            with open(loader, "wb") as handle:
                handle.write(b"the wine loader")
            os.unlink(os.path.join(top, "wine", "bin", "wine"))
            os.symlink("../lib/wine/x86_64-unix/wine", os.path.join(top, "wine", "bin", "wine"))
            loaders.append(loader)
        snapshot = filetree.snapshot(layout.runtime_dir(self.w.root, RUNTIME), hashes=False)
        link = {"type": "link", "target": "../lib/wine/x86_64-unix/wine"}
        self.assertEqual(snapshot["wine/bin/wine"], link)
        with open(layout.runtime_files_json(self.w.root, RUNTIME), "w", encoding="utf-8") as handle:
            json.dump({"files": snapshot}, handle)
        self.w.spawn_game(hangs=True)
        self.w.peers()
        self.assertTrue(launch.launch_game(self.w.ctx, GAME)["running"])
        self.w.host.running.clear()
        with open(loaders[1], "ab") as handle:
            handle.write(b" changed")
        err = failure(launch.launch_game, self.w.ctx, GAME)
        self.assertEqual((err.name, err.code), ("STATE_INVALID", 90))
        self.assertIn("wine/bin/wine", err.message)

    def test_missing_engine_is_93(self) -> None:
        self.w.system()
        os.unlink(self.w.wine())
        self.assertEqual(failure(launch.launch_game, self.w.ctx, GAME).code, 93)

    def test_launcher_flow_alerts_on_a_short_run(self) -> None:
        self.w.system()
        self.w.spawn_game(rc=0)
        self.w.host.add(OSASCRIPT, stdout="Copy Help Command\n").add(["/usr/bin/pbcopy"])
        self.w.peers()
        err = failure(launch.launch_game, self.w.ctx, GAME, from_launcher=True)
        self.assertEqual(err.code, 83)
        alert = [c for c in self.w.host.calls if c["argv"][0] == "/usr/bin/osascript"]
        self.assertEqual(len(alert), 1, "one alert, not two")
        self.assertIn("closed after 0 seconds", alert[0]["argv"][-2])
        copied = [c for c in self.w.host.calls if c["argv"][0] == "/usr/bin/pbcopy"]
        self.assertEqual(
            copied[0]["stdin"], "cd '/opt/gameport repo' && claude \"/gameport-troubleshoot demo\""
        )

    def test_launcher_flow_alerts_when_the_game_is_gone(self) -> None:
        """A launcher left behind for a game that no longer exists, or whose recipe is damaged, still shows
        an alert: the double-click is the only thing the user did."""
        self.w.system()
        self.w.host.add(OSASCRIPT, stdout="OK\n")
        err = failure(launch.launch_game, self.w.ctx, "gone", from_launcher=True)
        self.assertEqual((err.name, err.code), ("NOT_FOUND", 93))
        with open(layout.game_recipe(self.w.root, GAME), "w", encoding="utf-8") as handle:
            handle.write("{")
        err = failure(launch.launch_game, self.w.ctx, GAME, from_launcher=True)
        self.assertEqual((err.name, err.code), ("STATE_INVALID", 90))
        alerts_shown = [c["argv"] for c in self.w.host.calls if c["argv"][0] == "/usr/bin/osascript"]
        self.assertEqual([a[-3] for a in alerts_shown], ["gone could not start", "demo could not start"])
        self.assertEqual(self.w.spawned(), [])

    def test_alert_texts_are_never_read_as_options(self) -> None:
        """osascript reads an argument after the script that starts with - as one of its options ('-KLAUS-':
        "illegal option -- K", rc 2; '-e...': one more script line); `--` ends its options."""
        self.w.system()
        title = '-ereturn "x" --'
        recipe.update(self.w.state, GAME, lambda doc: doc.update(title=title))
        self.w.spawn_game(rc=0)
        self.w.host.add(OSASCRIPT, stdout="OK\n")
        self.w.peers()
        self.assertEqual(failure(launch.launch_game, self.w.ctx, GAME, from_launcher=True).code, 83)
        argv = [c["argv"] for c in self.w.host.calls if c["argv"][0] == "/usr/bin/osascript"][0]
        end = argv.index("--")
        self.assertEqual(argv[1:end:2], ["-e"] * len(alerts.SCRIPT))
        self.assertEqual(argv[end + 1], title)
        self.assertEqual(len(argv), end + 4)

    def test_launcher_flow_long_run_is_ok(self) -> None:
        self.w.system()
        self.w.spawn_game(rc=0)
        self.w.peers()
        self.w.clock.tick = 40.0
        result = launch.launch_game(self.w.ctx, GAME, from_launcher=True)
        self.assertIn("quit", result["message"])
        self.assertEqual([c for c in self.w.host.calls if c["argv"][0] == "/usr/bin/osascript"], [])
        self.assertIsNone(self.w.launch_json()["window"], "a launcher run never watches for the window")


class StopTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()

    def test_wm_close_first(self) -> None:
        self.w.run(GAME)
        original = self.w.host._spawn

        def close(argv, env, cwd, timeout, stdin, stream):
            if argv[1:2] == ["taskkill"]:
                self.w.host.running.clear()
            return original(argv, env, cwd, timeout, stdin, stream)

        self.w.host._spawn = close
        result = launch.stop_game(self.w.ctx, GAME)
        self.assertEqual(result["how"], "closed")
        kill = [c["argv"] for c in self.w.host.calls if c["argv"][1:2] == ["taskkill"]]
        self.assertEqual(kill, [[self.w.wine(), "taskkill", "/im", EXE]])
        self.assertNotIn(
            ["-k"], [c["argv"][1:] for c in self.w.host.calls if c["argv"][0].endswith("wineserver")]
        )

    def test_kill_after_the_timeout_and_force(self) -> None:
        self.w.run(GAME)
        server = layout.engine_wineserver(self.w.root, self.w.record(GAME)["engine"])
        self.w.host.add([server, "-w"], delay=999.0, times=1)
        self.assertEqual(launch.stop_game(self.w.ctx, GAME)["how"], "killed")
        self.w.run(GAME)
        self.assertEqual(launch.stop_game(self.w.ctx, GAME, force=True)["how"], "killed")
        self.assertFalse(launch.stop_game(self.w.ctx, GAME)["stopped"])

    def test_a_bottle_that_will_not_stop_is_92(self) -> None:
        self.w.run(GAME)
        server = layout.engine_wineserver(self.w.root, self.w.record(GAME)["engine"])
        self.w.host.add([server, "-k0"], rc=0)
        self.w.host.add([server, "-k"], rc=0)
        err = failure(launch.stop_game, self.w.ctx, GAME, force=True)
        self.assertEqual((err.name, err.code), ("BOTTLE_BUSY", 92))


class ShaderCacheTest(unittest.TestCase):
    """D3DMetal's shader-cache folder is shared by every Wine wrapper on the Mac (D-36): a folder that another
    one makes while the game runs is never recorded as the game's, whether a test run, a launcher run or
    `game stop` looks, so `game delete` and uninstall leave it."""

    OTHER = "CrossOverGame.exe"

    def world(self) -> GameWorld:
        w = GameWorld(self)
        w.system()
        return w

    def appear(self, w: GameWorld) -> None:
        """The game's own cache folder and another wrapper's, made while the game runs."""
        for name in (EXE, self.OTHER):
            os.makedirs(os.path.join(w.cache, "d3dm", name), exist_ok=True)

    def owned(self, w: GameWorld) -> list[str]:
        manifest = w.state.manifest(reload=True)
        return [n for n in (EXE, self.OTHER, "GalaxyClient.exe") if manifest.find(runlogs.cache_id(GAME, n))]

    def test_a_test_run_records_only_its_own_program(self) -> None:
        w = self.world()
        w.spawn_game(hangs=True)
        w.peers(windows=Windows(w.clock, [WINDOW], after=20), on_proof=lambda: self.appear(w))
        self.assertEqual(failure(launch.launch_game, w.ctx, GAME, test=True).code, 23)
        self.assertEqual(w.launch_json()["d3dm_new"], [EXE])
        self.assertEqual(self.owned(w), [EXE])
        code, env, _ = w.cli("--json", "game", "delete", GAME, "--confirm", GAME)
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(os.path.join(w.cache, "d3dm", EXE)))
        self.assertTrue(os.path.isdir(os.path.join(w.cache, "d3dm", self.OTHER)), "not the game's")

    def test_a_launcher_run_records_only_its_own_program(self) -> None:
        w = self.world()
        w.spawn_game(rc=0)
        w.peers()
        w.clock.tick = 40.0
        start = w.host._popen

        def running(*args):
            process = start(*args)
            self.appear(w)
            return process

        w.host._popen = running
        self.assertIn("quit", launch.launch_game(w.ctx, GAME, from_launcher=True)["message"])
        self.assertEqual(w.launch_json()["d3dm_new"], [EXE])
        self.assertEqual(self.owned(w), [EXE])

    def test_game_stop_records_only_its_own_program(self) -> None:
        """Both ways of stopping: WM_CLOSE, and --force, which never looks up the game's folder."""
        for force in (False, True):
            with self.subTest(force=force):
                w = self.world()
                w.spawn_game(hangs=True)
                w.peers()
                self.assertTrue(launch.launch_game(w.ctx, GAME)["running"])
                self.appear(w)
                w.run(GAME)
                other = w.host._spawn

                def close(argv, env, cwd, timeout, stdin, stream, w=w, other=other):
                    if argv[1:2] == ["taskkill"]:
                        w.host.running.clear()
                    return other(argv, env, cwd, timeout, stdin, stream)

                w.host._spawn = close
                self.assertTrue(launch.stop_game(w.ctx, GAME, force=force)["stopped"])
                self.assertEqual(w.launch_json()["d3dm_new"], [EXE])
                self.assertEqual(self.owned(w), [EXE])

    def test_game_stop_after_a_run_that_names_no_program_records_nothing(self) -> None:
        """A launch.json that names no program (edited by hand) never makes each new folder the game's."""
        w = self.world()
        folder = write_run(w, {runlogs.LAUNCH_JSON: json.dumps({"d3dm_before": ["GalaxyClient.exe"]})})
        self.appear(w)
        w.run(GAME)
        self.assertTrue(launch.stop_game(w.ctx, GAME, force=True)["stopped"])
        self.assertEqual(runlogs.read(folder)["d3dm_new"], [])
        self.assertEqual(self.owned(w), [])


class SourceTest(unittest.TestCase):
    def test_source_never_written(self) -> None:
        for in_place in (False, True):
            with self.subTest(in_place=in_place):
                w = GameWorld(self, in_place=in_place)
                w.system()
                make_read_only(self, w.source)
                before = tree_snapshot(w.source)
                stat_before = {p: os.lstat(os.path.join(w.source, p)).st_mtime_ns for p in before}
                exe = "G:\\Demo Game.exe" if in_place else EXE_WIN
                w.host.add_spawn([w.wine(), exe], hangs=True)
                w.peers(windows=Windows(w.clock, [dict(WINDOW, image=exe)]))
                self.assertEqual(failure(launch.launch_game, w.ctx, GAME, test=True, diagnose=True).code, 23)
                launch.launch_game(w.ctx, GAME)
                recipe.update(
                    w.state,
                    GAME,
                    lambda doc: doc["fixes"].append(
                        {
                            "id": "intro-aside",
                            "op": "move-aside",
                            "from_glob": "Demo Game_Data/**/*.mp4",
                            "applied": False,
                            "files": [],
                            "reason": "intro",
                            "offer_on": [],
                            "source": None,
                        }
                    ),
                )
                w.host.running.clear()
                if in_place:
                    self.assertEqual(failure(fixes.apply, w.ctx, GAME, "intro-aside").code, 37)
                else:
                    fixes.apply(w.ctx, GAME, "intro-aside")
                    fixes.revert(w.ctx, GAME, "intro-aside")
                self.assertEqual(tree_snapshot(w.source), before)
                after = {p: os.lstat(os.path.join(w.source, p)).st_mtime_ns for p in before}
                self.assertEqual(after, stat_before)
                if in_place:
                    self.assertEqual(w.spawned()[0]["cwd"], w.source)
                writes = [c for c in w.host.calls if any(str(a).startswith(w.source) for a in c["argv"][1:2])]
                self.assertEqual(writes, [])


class ShowLogsTest(unittest.TestCase):
    def test_game_logs_path_and_tails(self) -> None:
        w = GameWorld(self)
        w.system()
        w.spawn_game(hangs=True, stderr="line one\nline two\n")
        w.peers()
        launch.launch_game(w.ctx, GAME)
        code, env, _ = w.cli("--json", "game", "logs", GAME, "--path")
        self.assertEqual(code, 0)
        self.assertTrue(env["data"]["path"].endswith(os.path.basename(w.latest_run())))
        code, env, _ = w.cli("--json", "game", "logs", GAME)
        self.assertEqual(env["data"]["runs"][0]["tails"]["wine.log"], ["line one", "line two"])
        self.assertEqual(json.loads(json.dumps(env["data"]["runs"][0]["mode"])), "plain")


if __name__ == "__main__":
    unittest.main()
