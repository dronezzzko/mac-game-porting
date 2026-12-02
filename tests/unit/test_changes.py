"""One change at a time (DESIGN 11.3): game set/unset/undo and the keep verdict through the ledger, registry
values through `wine reg`, placed files with their originals, engine switches, baselines and other modules'
changes."""

from __future__ import annotations

import io
import itertools
import json
import os
import unittest
from unittest import mock

from tests.support.tmproots import tree_snapshot
from tests.unit.bottlekit import (
    GPTK_ENGINE,
    NONE_ENGINE,
    REG_SUCCESS,
    World,
    make_engine,
    read_bytes,
    read_text,
    write_text,
)

from gameport import baseline, bottle, changes, cli, layout, ledger, placements, snapshots, winerun
from gameport.errors import GameportError
from gameport.ui import UI

APP = "HKCU\\Software\\Wine\\AppDefaults\\Demo Game.exe"
SNAPSHOT_NAME = r"[0-9]{8}T[0-9]{6}Z"


def without_terminal(world: World) -> None:
    """The context's UI as a run without a terminal has it: a confirmation word must come in --confirm."""
    world.ctx.ui = UI(stdout=io.StringIO(), stderr=io.StringIO())


def code_of(func, *args, **kwargs) -> tuple[str, int]:
    try:
        func(*args, **kwargs)
    except GameportError as err:
        return err.name, err.code
    raise AssertionError("no GameportError")


class OneChangeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_one_change_at_a_time(self) -> None:
        with self.assertRaises(GameportError) as caught:
            cli.parse_argv(["game", "set", "demo", "hud.enabled=on", "d3dmetal.max_fps=60"])
        self.assertEqual((caught.exception.name, caught.exception.code), ("USAGE", 2))
        first = changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        self.assertEqual((first["result"], first["before"], first["after"]), ("pending", "off", "on"))
        lines = ledger.lines(self.w.state, "demo")
        for attempt in (
            lambda: changes.set_value(self.w.ctx, "demo", "d3dmetal.max_fps", "60"),
            lambda: changes.unset(self.w.ctx, "demo", "hud.enabled"),
            lambda: changes.switch_engine(self.w.ctx, "demo", NONE_ENGINE),
            lambda: changes.restore(self.w.ctx, "demo", changes.snapshot(self.w.ctx, "demo")["snapshot"]),
        ):
            with self.assertRaises(GameportError) as caught:
                attempt()
            err = caught.exception
            self.assertEqual((err.name, err.code), ("CONFLICT", 94))
            self.assertIn("change 1 (hud.enabled=on) has no verdict", err.message)
            self.assertEqual(err.data["pending"]["seq"], 1)
        self.assertEqual(ledger.lines(self.w.state, "demo"), lines, "a refused change writes nothing")
        self.assertEqual(changes.keep_pending(self.w.ctx, "demo", "main menu: yes")["kept"]["seq"], 1)
        self.assertIsNone(changes.keep_pending(self.w.ctx, "demo")["kept"])
        second = changes.set_value(self.w.ctx, "demo", "d3dmetal.max_fps", "60")
        self.assertEqual(second["change"], 2)
        undone = changes.undo_last(self.w.ctx, "demo")
        self.assertEqual(undone["undone"]["key"], "d3dmetal.max_fps")
        self.assertNotIn("d3dmetal.max_fps", self.w.record()["settings"])
        changes.undo_last(self.w.ctx, "demo")
        self.assertEqual(self.w.record()["settings"], {})
        self.assertEqual(code_of(changes.undo_last, self.w.ctx, "demo"), ("NOTHING_TO_UNDO", 96))
        results = [entry["result"] for entry in ledger.changes(self.w.state, "demo")]
        self.assertEqual(results, ["undone", "undone"])
        self.assertEqual(ledger.rejected(self.w.state, "demo"), 2)

    def test_same_value_is_not_a_change(self) -> None:
        self.assertFalse(changes.set_value(self.w.ctx, "demo", "hud.enabled", "off")["changed"])
        self.assertFalse(changes.unset(self.w.ctx, "demo", "windows.version")["changed"])
        self.assertEqual(ledger.changes(self.w.state, "demo"), [])

    def test_unavailable_and_experimental_values_are_refused(self) -> None:
        self.assertEqual(code_of(changes.set_value, self.w.ctx, "demo", "backend", "dxvk"), ("USAGE", 2))
        self.assertEqual(code_of(changes.set_value, self.w.ctx, "demo", "hud.log", "on"), ("USAGE", 2))
        with self.assertRaises(GameportError) as caught:
            changes.set_value(self.w.ctx, "demo", "d3dmetal.frame_generation", "on")
        self.assertIn("--experimental", caught.exception.message)
        self.assertIn("WindowServer", caught.exception.next_step_dict()["text"])
        self.assertEqual(ledger.changes(self.w.state, "demo"), [])
        on = changes.set_value(self.w.ctx, "demo", "d3dmetal.frame_generation", "on", experimental=True)
        self.assertEqual(on["status"], "experimental")
        changes.undo_last(self.w.ctx, "demo")
        changes.unset(self.w.ctx, "demo", "d3dmetal.frame_generation")

    def test_engine_default_and_history(self) -> None:
        changes.set_value(self.w.ctx, "demo", "engine", NONE_ENGINE)
        changes.keep_pending(self.w.ctx, "demo")
        back = changes.set_value(self.w.ctx, "demo", "engine", "default")
        self.assertEqual(back["after"], GPTK_ENGINE)
        history = changes.history(self.w.ctx, "demo")
        self.assertEqual(
            [(c["kind"], c["result"]) for c in history["changes"]],
            [("engine", "kept"), ("engine", "pending")],
        )
        self.assertEqual(history["pending"], 2)
        self.assertEqual(len(history["snapshots"]), 2)
        listing = changes.describe(self.w.ctx, "demo")
        self.assertEqual((listing["engine"], listing["backend"]), (GPTK_ENGINE, "d3dmetal"))
        self.assertIn("change 2", listing["pending"])


class RegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_registry_settings_apply_and_undo(self) -> None:
        start = len(self.w.host.calls)
        changes.set_value(self.w.ctx, "demo", "windows.version", "win7")
        self.assertEqual(self.w.regvalue(APP, "Version"), ("REG_SZ", "win7"))
        tail = [c["argv"][1:] for c in self.w.calls(start)]
        self.assertEqual(
            tail, [["-k0"], ["reg", "add", APP, "/v", "Version", "/t", "REG_SZ", "/d", "win7", "/f"], ["-w"]]
        )
        changes.undo_last(self.w.ctx, "demo")
        self.assertIsNone(self.w.regvalue(APP, "Version"))
        changes.set_value(self.w.ctx, "demo", "display.high_resolution", "on")
        self.assertEqual(self.w.regvalue("HKCU\\Control Panel\\Desktop", "LogPixels"), ("REG_DWORD", "192"))
        self.assertEqual(self.w.regvalue("HKCU\\Software\\Wine\\Mac Driver", "RetinaMode"), ("REG_SZ", "y"))
        changes.keep_pending(self.w.ctx, "demo")
        changes.set_value(self.w.ctx, "demo", "dll_overrides.nvapi64", "")
        self.assertEqual(self.w.regvalue(APP + "\\DllOverrides", "nvapi64"), ("REG_SZ", ""))

    def test_a_value_already_gone_is_fine_and_a_stuck_one_fails(self) -> None:
        changes.set_value(self.w.ctx, "demo", "windows.version", "win7")
        del self.w.host.reg(self.w.prefix())[(APP.lower(), "version")]
        changes.undo_last(self.w.ctx, "demo")
        self.assertEqual(
            [c["argv"][2] for c in self.w.calls() if c["argv"][1:2] == ["reg"]][-2:], ["delete", "query"]
        )
        changes.set_value(self.w.ctx, "demo", "windows.version", "winxp")
        wine = layout.engine_wine(self.w.root, GPTK_ENGINE)
        denied = "reg: Unable to access or create the specified registry key\n"
        self.w.host.add([wine, "reg", "delete"], rc=1, stdout=denied, times=1)
        self.w.host.add([wine, "reg", "query"], rc=0, times=1)
        with self.assertRaises(GameportError) as caught:
            changes.undo_last(self.w.ctx, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("WINE_FAILED", 80))
        self.assertIn(denied.strip(), caught.exception.evidence)
        self.assertEqual(
            ledger.pending(self.w.state, "demo")["after"], "winxp", "still pending: undo can retry"
        )
        changes.undo_last(self.w.ctx, "demo")

    def test_a_failed_change_is_rolled_back_and_marked_failed(self) -> None:
        wine = layout.engine_wine(self.w.root, GPTK_ENGINE)
        denied = "reg: Unable to access or create the specified registry key\n"
        self.w.host.add(
            [wine, "reg", "add", "HKCU\\Software\\Wine\\Mac Driver"], rc=1, stdout=denied, times=1
        )
        with self.assertRaises(GameportError) as caught:
            changes.set_value(self.w.ctx, "demo", "display.high_resolution", "on")
        self.assertEqual(caught.exception.code, 80)
        self.assertEqual([e["result"] for e in ledger.changes(self.w.state, "demo")], ["failed"])
        self.assertEqual(self.w.record()["settings"], {})
        self.assertIsNone(self.w.regvalue("HKCU\\Control Panel\\Desktop", "LogPixels"), "rolled back")
        self.assertEqual(changes.set_value(self.w.ctx, "demo", "display.high_resolution", "on")["change"], 2)

    def test_reg_add_answers_like_reg_exe(self) -> None:
        changes.set_value(self.w.ctx, "demo", "input.option_as_alt", "on")
        adds = [c for c in self.w.calls() if c["argv"][1:3] == ["reg", "add"]]
        self.assertTrue(all("/f" in c["argv"] for c in adds))
        self.assertEqual(REG_SUCCESS, "reg: The operation completed successfully\n")


class PlacementTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        self.originals = {
            name: read_bytes(self.w.system32("demo", name)) for name in ("nvngx.dll", "nvapi64.dll")
        }

    def test_metalfx_places_and_restores_dlls(self) -> None:
        changes.set_value(self.w.ctx, "demo", "d3dmetal.metalfx", "on")
        self.assertEqual(read_bytes(self.w.system32("demo", "nvngx.dll")), b"apple nvngx (MetalFX)")
        self.assertEqual(read_bytes(self.w.system32("demo", "nvapi64.dll")), b"apple nvapi64")
        store = placements.store(self.w.root, "demo", "d3dmetal.metalfx")
        self.assertTrue(store.startswith(self.w.prefix("demo", "drive_c", "gameport", "settings")))
        manifest = placements.manifest(self.w.root, "demo", "d3dmetal.metalfx")
        self.assertEqual(
            [item["target"] for item in manifest["files"]],
            ["drive_c/windows/system32/nvngx.dll", "drive_c/windows/system32/nvapi64.dll"],
        )
        self.assertTrue(all(item["original"]["sha256"] for item in manifest["files"]))
        _, game_env = winerun.program_command(self.w.state, self.w.record(), "C:\\Games\\x.exe", game=True)
        self.assertEqual(game_env["D3DM_ENABLE_METALFX"], "1")
        changes.undo_last(self.w.ctx, "demo")
        for name, data in self.originals.items():
            self.assertEqual(read_bytes(self.w.system32("demo", name)), data, name)
        self.assertFalse(os.path.exists(store))

    def test_a_placed_file_that_changed_is_left_alone(self) -> None:
        changes.set_value(self.w.ctx, "demo", "d3dmetal.metalfx", "on")
        with open(self.w.system32("demo", "nvngx.dll"), "wb") as handle:
            handle.write(b"replaced by a game update")
        with self.assertRaises(GameportError) as caught:
            changes.undo_last(self.w.ctx, "demo")
        self.assertEqual((caught.exception.name, caught.exception.code), ("FILE_CHANGE_FAILED", 88))
        self.assertEqual(read_bytes(self.w.system32("demo", "nvngx.dll")), b"replaced by a game update")

    def test_backend_auto_follows_the_engine(self) -> None:
        baseline.apply_baseline(self.w.ctx, "demo", {"hud.enabled": True}, auto_backend={"none": "dxvk"})
        self.assertEqual(self.w.record()["settings"], {"hud.enabled": "on"})
        self.assertEqual(
            [b["key"] for b in ledger.baselines(self.w.state, "demo")], ["auto_backend", "settings"]
        )
        self.assertEqual(ledger.changes(self.w.state, "demo"), [], "a baseline is not a change")
        changes.switch_engine(self.w.ctx, "demo", NONE_ENGINE)
        self.assertEqual(read_bytes(self.w.system32("demo", "d3d11.dll")), b"dxvk x64 d3d11")
        self.assertEqual(self.w.regvalue(APP + "\\DllOverrides", "d3d11"), ("REG_SZ", "n,b"))
        self.assertIsNone(self.w.regvalue(APP + "\\DllOverrides", "dxgi"), "never dxgi")
        changes.undo_last(self.w.ctx, "demo")
        self.assertEqual(read_bytes(self.w.system32("demo", "d3d11.dll")), b"wine builtin system32 d3d11.dll")
        self.assertIsNone(self.w.regvalue(APP + "\\DllOverrides", "d3d11"))
        self.assertEqual(
            code_of(baseline.apply_baseline, self.w.ctx, "demo", {"backend": "dxmt"}), ("USAGE", 2)
        )
        with self.assertRaises(ValueError):
            baseline.apply_baseline(self.w.ctx, "demo", auto_backend={"gptk": "dxvk"})


class EngineAndSnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        without_terminal(self.w)
        self.other = make_engine(self.w.root, "winecx-gptk-4.8.1+none")

    def test_undo_of_a_runtime_switch_restores_the_snapshot(self) -> None:
        save = self.w.prefix("demo", "drive_c", "users", "crossover", "save.dat")
        with open(save, "w") as handle:
            handle.write("before the switch")
        result = changes.switch_engine(self.w.ctx, "demo", self.other)
        undo = ledger.pending(self.w.state, "demo")["undo"][0]
        self.assertEqual((undo["restore"], undo["snapshot"]), (True, result["snapshot"]))
        with open(save, "w") as handle:
            handle.write("after the switch")
        undone = changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertEqual(read_text(save), "before the switch")
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)
        names = snapshots.names(self.w.root, "demo")
        self.assertTrue(any(n.endswith("-pre-undo") for n in names), "the replaced prefix is kept")
        kept = [n for n in names if n.endswith("-pre-undo")][0]
        self.assertEqual(undone["kept_as"], kept)
        with open(
            os.path.join(snapshots.folder(self.w.root, "demo", kept), "drive_c/users/crossover/save.dat")
        ) as h:
            self.assertEqual(h.read(), "after the switch")

    def test_restore_is_a_change_that_undo_reverts(self) -> None:
        with open(self.w.prefix("demo", "drive_c", "marker"), "w") as handle:
            handle.write("one")
        name = changes.snapshot(self.w.ctx, "demo")["snapshot"]
        with open(self.w.prefix("demo", "drive_c", "marker"), "w") as handle:
            handle.write("two")
        self.assertEqual(
            code_of(changes.restore, self.w.ctx, "demo", "20000101T000000Z-nope"), ("NOT_FOUND", 93)
        )
        restored = changes.restore(self.w.ctx, "demo", name)
        self.assertEqual((restored["kind"], restored["result"]), ("restore", "pending"))
        self.assertEqual(read_text(self.w.prefix("demo", "drive_c", "marker")), "one")
        changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertEqual(read_text(self.w.prefix("demo", "drive_c", "marker")), "two")

    def test_other_modules_record_their_changes(self) -> None:
        snap = changes.snapshot(self.w.ctx, "demo", "pre-deps")["snapshot"]
        undo = [{"op": "snapshot", "name": snap}]
        with changes.recorded(
            self.w.ctx, "demo", kind="deps", key="vcrun2022", before=None, after="installed", undo=undo
        ) as entry:
            os.makedirs(self.w.prefix("demo", "drive_c", "windows", "system32", "vcrun"))
        self.assertEqual((entry["kind"], ledger.pending(self.w.state, "demo")["seq"]), ("deps", entry["seq"]))
        changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertFalse(os.path.exists(self.w.prefix("demo", "drive_c", "windows", "system32", "vcrun")))
        calls = []
        with changes.recorded(
            self.w.ctx,
            "demo",
            kind="fix",
            key="boot-videos-aside",
            before=False,
            after=True,
            undo=[{"op": "fix", "id": "boot-videos-aside"}],
        ):
            pass
        self.assertEqual(code_of(changes.undo_last, self.w.ctx, "demo"), ("STATE_INVALID", 90))
        changes.undo_last(self.w.ctx, "demo", {"fix": lambda ctx, bid, entry, step: calls.append(step["id"])})
        self.assertEqual(calls, ["boot-videos-aside"])


class EngineHandlerTest(unittest.TestCase):
    """The runtime module dispatches `runtime use` / `gptk use --game` to gameport.bottle:switch_engine and
    the rollbacks to gameport.bottle:rollback_engine (defaults.py)."""

    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_switch_engine_and_rollback(self) -> None:
        result = bottle.switch_engine(self.w.ctx, "demo", NONE_ENGINE)
        self.assertEqual(
            (result["before"], result["after"], result["result"]), (GPTK_ENGINE, NONE_ENGINE, "pending")
        )
        self.assertEqual(self.w.record()["engine"], NONE_ENGINE)
        self.assertEqual(snapshots.names(self.w.root, "demo"), [result["snapshot"]])
        self.assertTrue(result["snapshot"].endswith("-pre-switch"))
        self.assertTrue(os.path.isdir(os.path.dirname(layout.gst_registry(self.w.root, NONE_ENGINE))))
        self.assertEqual(bottle.switch_engine(self.w.ctx, "demo", NONE_ENGINE)["changed"], False)
        with self.assertRaises(GameportError) as caught:
            bottle.rollback_engine(self.w.ctx, "demo", "runtime")
        self.assertEqual((caught.exception.name, caught.exception.code), ("NOTHING_TO_UNDO", 96))
        undone = bottle.rollback_engine(self.w.ctx, "demo", "gptk")
        self.assertEqual(undone["undone"]["after"], NONE_ENGINE)
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)
        with self.assertRaises(GameportError) as caught:
            bottle.rollback_engine(self.w.ctx, "demo", "gptk")
        self.assertEqual(caught.exception.code, 96)
        with self.assertRaises(GameportError) as caught:
            bottle.switch_engine(self.w.ctx, "demo", "winecx-gptk-9.9.9+none")
        self.assertEqual(caught.exception.code, 93)


class UndoConfirmTest(unittest.TestCase):
    """An undo that restores a snapshot puts the whole prefix back, saved games included (SEC-03): it needs
    the bottle's id typed at a terminal or given as --confirm (NEEDS_CONFIRMATION, 20, with nothing changed),
    and the prefix it replaces is kept as a pre-undo snapshot that the result names and pruning never
    removes."""

    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()
        clock = (f"20261120T0000{second:02d}Z" for second in itertools.count())
        stamps = mock.patch.object(snapshots, "utc_stamp", side_effect=lambda: next(clock))
        stamps.start()
        self.addCleanup(stamps.stop)
        self.terminal()
        self.save = self.w.prefix(
            "demo", "drive_c", "users", "crossover", "AppData", "Local", "Demo", "save.dat"
        )
        os.makedirs(os.path.dirname(self.save))
        write_text(self.save, "progress v1")
        self.snap = changes.snapshot(self.w.ctx, "demo", "pre-deps")["snapshot"]
        undo = [{"op": "snapshot", "name": self.snap}]
        with changes.recorded(
            self.w.ctx, "demo", kind="deps", key="vcrun2022", before=None, after="installed", undo=undo
        ):
            pass
        changes.keep_pending(self.w.ctx, "demo", "main menu: yes")
        write_text(self.save, "progress v2")

    def terminal(self, typed: str | None = None) -> io.StringIO:
        """No terminal, or one where the user types `typed`; returns what the prompt wrote."""
        err = io.StringIO()
        streams = {"interactive": True, "stdin": io.StringIO(typed)} if typed is not None else {}
        self.w.ctx.ui = UI(stdout=io.StringIO(), stderr=err, **streams)
        return err

    def refused(self, **options) -> GameportError:
        before = tree_snapshot(layout.bottle_dir(self.w.root, "demo"))
        with self.assertRaises(GameportError) as caught:
            changes.undo_last(self.w.ctx, "demo", **options)
        self.assertEqual(tree_snapshot(layout.bottle_dir(self.w.root, "demo")), before, "nothing changed")
        return caught.exception

    def kept_save(self, name: str) -> str:
        return read_text(
            os.path.join(
                snapshots.folder(self.w.root, "demo", name), os.path.relpath(self.save, self.w.prefix())
            )
        )

    def test_without_the_typed_id_nothing_is_undone(self) -> None:
        for options in ({}, {"confirm": None}, {"confirm": ["other-game"]}):
            err = self.refused(**options)
            self.assertEqual((err.name, err.code), ("NEEDS_CONFIRMATION", 20), options)
            self.assertIn("saved games", err.message)
            self.assertIn(f"the snapshot {self.snap}", err.message)
            self.assertRegex(err.message, f"kept as the snapshot {SNAPSHOT_NAME}-pre-undo ")
            self.assertEqual(err.next_step_dict()["command"], "gameport game undo demo --confirm demo")
        self.assertEqual(read_text(self.save), "progress v2")
        self.assertEqual(ledger.undoable(self.w.state, "demo")["result"], "kept")
        prompt = self.terminal("yes\n")
        err = self.refused()
        self.assertEqual((err.name, err.code), ("NEEDS_CONFIRMATION", 20))
        self.assertEqual(err.message, "demo was not typed: nothing was undone")
        self.assertIn("saved games", prompt.getvalue())
        self.assertIn("Type demo to confirm", prompt.getvalue())

    def test_the_id_typed_at_a_terminal_undoes_it_and_keeps_the_bottle_as_it_was(self) -> None:
        prompt = self.terminal("demo\n")
        result = changes.undo_last(self.w.ctx, "demo")
        self.assertIn("saved games", prompt.getvalue())
        kept = result["kept_as"]
        self.assertRegex(kept, f"^{SNAPSHOT_NAME}-pre-undo$")
        self.assertIn(f"kept as the snapshot {kept}", prompt.getvalue())
        self.assertIn(f"kept as the snapshot {kept}", result["message"])
        self.assertIn("saved games", result["message"])
        self.assertEqual(read_text(self.save), "progress v1", "the snapshot's saves are back")
        self.assertEqual(self.kept_save(kept), "progress v2", "the saves since the change are kept")
        entry = ledger.changes(self.w.state, "demo")[-1]
        self.assertEqual((entry["result"], entry["verdicts"][-1]["result"]), ("undone", "undone"))
        self.assertIn(kept, entry["verdicts"][-1]["evidence"])

    def test_confirm_is_the_id_typed_with_the_command(self) -> None:
        result = changes.undo_last(self.w.ctx, "demo", confirm=["demo"])
        self.assertRegex(result["kept_as"], f"^{SNAPSHOT_NAME}-pre-undo$")
        self.assertEqual(read_text(self.save), "progress v1")
        self.assertEqual(self.kept_save(result["kept_as"]), "progress v2")

    def test_an_undo_that_restores_no_snapshot_needs_no_confirmation(self) -> None:
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        result = changes.undo_last(self.w.ctx, "demo")
        self.assertEqual((result["undone"]["key"], result["kept_as"]), ("hud.enabled", None))
        self.assertNotIn("snapshot", result["message"])
        self.assertEqual(read_text(self.save), "progress v2", "a setting's undo leaves the saves alone")
        self.assertIsNone(ledger.changes(self.w.state, "demo")[-1]["verdicts"][-1]["evidence"])

    def test_pre_undo_and_pre_restore_snapshots_outlive_pruning(self) -> None:
        kept = changes.undo_last(self.w.ctx, "demo", confirm=["demo"])["kept_as"]
        before_restore = changes.restore(self.w.ctx, "demo", kept)["kept_as"]
        self.assertEqual(read_text(self.save), "progress v2")
        changes.keep_pending(self.w.ctx, "demo")
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        changes.keep_pending(self.w.ctx, "demo")
        later = [changes.snapshot(self.w.ctx, "demo")["snapshot"] for _ in range(4)]
        names = snapshots.names(self.w.root, "demo")
        self.assertEqual(
            names, [kept, before_restore, *later[1:]], "the newest 3 others are kept besides them"
        )
        self.assertEqual(self.kept_save(kept), "progress v2")
        self.assertEqual(self.kept_save(before_restore), "progress v1")

    def test_a_runtime_switch_and_its_rollback_need_it_and_a_gptk_switch_does_not(self) -> None:
        other = make_engine(self.w.root, "winecx-gptk-4.8.1+none")
        changes.switch_engine(self.w.ctx, "demo", other)
        with self.assertRaises(GameportError) as caught:
            bottle.rollback_engine(self.w.ctx, "demo", "runtime")
        err = caught.exception
        self.assertEqual((err.name, err.code), ("NEEDS_CONFIRMATION", 20))
        self.assertEqual(err.next_step_dict()["command"], "gameport game undo demo --confirm demo")
        self.assertEqual(self.w.record()["engine"], other)
        self.assertEqual(changes.undo_last(self.w.ctx, "demo", confirm=["demo"])["undone"]["after"], other)
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)
        changes.switch_engine(self.w.ctx, "demo", NONE_ENGINE)
        self.assertIsNone(changes.undo_last(self.w.ctx, "demo")["kept_as"], "the same runtime: no snapshot")
        self.assertEqual(self.w.record()["engine"], GPTK_ENGINE)

    def test_two_snapshots_to_restore_in_one_change_are_refused(self) -> None:
        names = [changes.snapshot(self.w.ctx, "demo")["snapshot"] for _ in range(2)]
        undo = [{"op": "snapshot", "name": name} for name in names]
        with changes.recorded(
            self.w.ctx, "demo", kind="deps", key="corefonts", before=None, after="installed", undo=undo
        ):
            pass
        err = self.refused(confirm=["demo"])
        self.assertEqual((err.name, err.code), ("STATE_INVALID", 90))


class LedgerFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle()

    def test_torn_and_damaged_lines(self) -> None:
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        path = layout.bottle_ledger(self.w.root, "demo")
        with open(path, "a") as handle:
            handle.write('{"type": "verdict", "change": 1, "res')
        self.assertEqual(ledger.pending(self.w.state, "demo")["seq"], 1, "a torn last line is skipped")
        with open(path, "a") as handle:
            handle.write("\n" + json.dumps({"type": "verdict", "change": 1, "result": "kept"}) + "\n")
        self.assertEqual(code_of(ledger.changes, self.w.state, "demo"), ("STATE_INVALID", 90))

    def test_a_torn_last_line_does_not_swallow_the_next_record(self) -> None:
        changes.set_value(self.w.ctx, "demo", "hud.enabled", "on")
        with open(layout.bottle_ledger(self.w.root, "demo"), "a") as handle:
            handle.write('{"type": "verdict", "change": 1, "res')
        changes.keep_pending(self.w.ctx, "demo")
        self.assertEqual([entry["result"] for entry in ledger.changes(self.w.state, "demo")], ["kept"])
        self.assertEqual(changes.set_value(self.w.ctx, "demo", "d3dmetal.max_fps", "60")["change"], 2)
        self.assertEqual(len(ledger.lines(self.w.state, "demo")), 3, "the torn fragment is dropped")

    def test_entries_need_undo_steps(self) -> None:
        with self.assertRaises(ValueError):
            ledger.append_change(self.w.state, "demo", kind="setting", key="x", before=1, after=2, undo=[])
        with self.assertRaises(ValueError):
            ledger.append_verdict(self.w.state, "demo", 1, "maybe")


if __name__ == "__main__":
    unittest.main()
