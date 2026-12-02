"""Engines (a runtime clone with Apple's overlay) and the default engine's switches and rollbacks."""

from __future__ import annotations

import errno
import json
import os
import sys
import types
from unittest import mock

from tests.support.pebuilder import build_pe
from tests.support.tmproots import make_dir
from tests.unit.test_gptk import GID, build_volume, builds_for
from tests.unit.test_runtime import CHMOD, DISPATCHER, DITTO, RUNTIME_ID, RuntimeCase, diskutil_info, write

from gameport import defaults, engine, filetree, gptk, gptk_mount, gptk_verify, layout, placements
from gameport.errors import GameportError

EID = f"{RUNTIME_ID}+{GID}"
NONE_EID = f"{RUNTIME_ID}+none"


class EngineCase(RuntimeCase):
    """An installed runtime, and an imported GPTK build whose import assembled the engine."""

    def setUp(self) -> None:
        super().setUp()
        self.add_runtime()
        self.install()
        self.volume = build_volume(make_dir(self, "vol"))
        self.lib = os.path.join(self.volume, "redist", "lib")
        patcher = mock.patch.object(gptk_mount, "is_mount", self.host.is_mounted)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.result = gptk.import_image(
            self.ctx, self.volume, accept_flag=True, use=False, builds=builds_for(self.lib), pins_doc=self.doc
        )
        self.top = layout.engine_dir(self.r.root, EID)

    def selftest(self, result: str = "pass") -> list:
        seen: list = []
        module = types.ModuleType("gameport.selftest")
        module.prove_engine = lambda ctx, eid: seen.append(eid) or {"result": result}  # type: ignore[attr-defined]
        patcher = mock.patch.dict(sys.modules, {"gameport.selftest": module})
        patcher.start()
        self.addCleanup(patcher.stop)
        return seen


class AssembleTest(EngineCase):
    def test_the_import_assembled_the_engine(self) -> None:
        self.assertEqual(self.result["engine"], EID)
        lib = os.path.join(self.top, "wine", "lib")
        gptk_lib = layout.gptk_redist_lib(self.r.root, GID)
        for rel in ("wine/x86_64-windows/d3d11.dll", "external/libd3dshared.dylib"):
            self.assertEqual(
                filetree.sha256_file(os.path.join(lib, rel)),
                filetree.sha256_file(os.path.join(gptk_lib, rel)),
            )
        self.assertEqual(
            filetree.sha256_file(os.path.join(lib, engine.METALFX_DLL)),
            filetree.sha256_file(os.path.join(gptk_lib, engine.METALFX_SOURCE)),
        )
        self.assertEqual(os.readlink(os.path.join(lib, engine.METALFX_SO)), gptk_verify.BRIDGE_TARGET)
        self.assertEqual(engine.overlay_problems(self.top, gptk_lib), [])
        runtime_dll = os.path.join(
            layout.runtime_dir(self.r.root, RUNTIME_ID), "wine", "lib", "wine", "x86_64-windows", "d3d11.dll"
        )
        self.assertNotEqual(
            filetree.sha256_file(runtime_dll),
            filetree.sha256_file(os.path.join(lib, "wine", "x86_64-windows", "d3d11.dll")),
            "the runtime itself is never changed",
        )
        record = engine.read_engine(self.r.root, EID)
        self.assertEqual(
            (record["runtime"], record["gptk"], record["selftest"]["status"]), (RUNTIME_ID, GID, "unproven")
        )
        self.assertFalse(os.lstat(os.path.join(self.top, "wine")).st_mode & 0o222, "parts are read-only")
        self.assertEqual(self.ctx.state.manifest().find(f"engine:{EID}")["selftest"], "unproven")
        commands = self.host.commands()
        self.assertIn([CHMOD, "-R", "u+w", engine.staging_dir(self.r.root, EID)], commands)
        self.assertIn(
            [DITTO, gptk_lib + "/", os.path.join(engine.staging_dir(self.r.root, EID), "wine", "lib") + "/"],
            commands,
        )
        self.assertFalse(os.path.exists(engine.staging_dir(self.r.root, EID)))

    def test_assemble_is_idempotent_and_repairs_damage(self) -> None:
        before = len(self.host.calls)
        self.assertEqual(engine.assemble(self.ctx, RUNTIME_ID, GID), EID)
        self.assertEqual([a for a in self.host.commands()[before:] if a[0] in (DITTO, "/bin/cp")], [])
        damaged = os.path.join(self.top, "wine", "lib", "wine", "x86_64-windows", "dxgi.dll")
        os.chmod(os.path.dirname(damaged), 0o755)
        os.chmod(damaged, 0o644)
        write(damaged, b"not apple's file")
        failed = [c for c in engine.check_engine(self.ctx, EID) if c.status == "fail"]
        self.assertEqual([(c.name, c.error) for c in failed], [("overlay", "COPY_VERIFY_FAILED")])
        engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual([c for c in engine.check_engine(self.ctx, EID) if c.status == "fail"], [])

    def test_enospc_during_the_clone(self) -> None:
        engine.remove_engine(self.ctx, EID)
        self.host.add(["/bin/cp"], rc=1, stderr=f"cp: x: {os.strerror(errno.ENOSPC)}")
        with self.assertRaises(GameportError) as caught:
            engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual((caught.exception.name, caught.exception.code), ("DISK_SPACE", 44))
        self.assertFalse(os.path.exists(engine.staging_dir(self.r.root, EID)))
        self.assertFalse(os.path.exists(self.top))

    def test_space_check_counts_the_whole_runtime_off_apfs(self) -> None:
        engine.remove_engine(self.ctx, EID)
        overlay = filetree.total_bytes(filetree.snapshot(layout.gptk_redist_lib(self.r.root, GID)))
        with mock.patch.object(self.host, "free_bytes", return_value=overlay + 1):
            engine.assemble(self.ctx, RUNTIME_ID, GID)
        engine.remove_engine(self.ctx, EID)
        self.host.add(["/usr/sbin/diskutil", "info"], stdout=diskutil_info().replace("apfs", "hfs"))
        with (
            mock.patch.object(self.host, "free_bytes", return_value=overlay + 1),
            self.assertRaises(GameportError) as c,
        ):
            engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual(c.exception.name, "DISK_SPACE")

    def test_signatures_are_checked_in_place(self) -> None:
        engine.remove_engine(self.ctx, EID)
        target = os.path.join(engine.staging_dir(self.r.root, EID), "wine", "lib", gptk_verify.FRAMEWORK)
        self.host.add(
            [
                gptk_verify.CODESIGN,
                "--verify",
                "--strict",
                "-R=" + gptk_verify.requirement("com.apple.D3DMetal"),
                target,
            ],
            rc=3,
            stderr="test-requirement: code failed to satisfy specified code requirement(s)",
        )
        with self.assertRaises(GameportError) as caught:
            engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual(caught.exception.name, "SIGNATURE_INVALID")
        self.assertFalse(os.path.exists(self.top))

    def test_the_engine_carries_apples_notices(self) -> None:
        notices = os.path.join(self.top, engine.NOTICES)
        docs = layout.gptk_docs(self.r.root, GID)
        self.assertEqual(sorted(os.listdir(notices)), sorted(gptk_verify.DOCS))
        for name in gptk_verify.DOCS:
            self.assertEqual(
                filetree.sha256_file(os.path.join(notices, name)),
                filetree.sha256_file(os.path.join(docs, name)),
            )
        self.assertFalse(os.lstat(notices).st_mode & 0o222, "the notices are read-only like the parts")

    def test_a_lost_notice_fails_the_check_and_assemble_restores_it(self) -> None:
        notices = os.path.join(self.top, engine.NOTICES)
        os.chmod(notices, 0o755)
        os.remove(os.path.join(notices, "Acknowledgements.rtf"))
        failed = [c for c in engine.check_engine(self.ctx, EID) if c.status == "fail"]
        self.assertEqual([(c.name, c.error) for c in failed], [("overlay", "COPY_VERIFY_FAILED")])
        self.assertEqual(failed[0].evidence, [f"missing {engine.NOTICES}/Acknowledgements.rtf"])
        engine.mark_selftest(self.ctx.state, EID, "pass")
        before = len(self.host.calls)
        engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual([c for c in engine.check_engine(self.ctx, EID) if c.status == "fail"], [])
        self.assertTrue(os.path.isfile(os.path.join(notices, "Acknowledgements.rtf")))
        self.assertEqual(engine.selftest_status(self.r.root, EID), engine.PASS, "the self-test verdict stays")
        copied = [c["argv"][0] for c in self.host.calls[before:] if c["argv"][0] in (engine.DITTO, "/bin/cp")]
        self.assertEqual(copied, [], "only the notices are written; the engine is not assembled again")

    def test_assembling_again_brings_the_notices_into_the_bottles_on_the_engine(self) -> None:
        """A bottle that holds MetalFX's DLLs from this engine but no notices (placed while the engine had
        none) gets the engine's notices when the engine is assembled again."""
        write(layout.bottle_json(self.r.root, "demo"), json.dumps({"id": "demo", "engine": EID}).encode())
        source = os.path.join(layout.engine_lib(self.r.root, EID), engine.METALFX_DLL)
        target = "drive_c/windows/system32/nvngx.dll"
        placements.place(self.host, self.r.root, "demo", "d3dmetal.metalfx", [(source, target)])
        notices = placements.notices_dir(self.r.root, "demo")
        self.assertFalse(os.path.lexists(notices))
        damaged = os.path.join(self.top, "wine", "lib", "wine", "x86_64-windows", "dxgi.dll")
        os.chmod(os.path.dirname(damaged), 0o755)
        os.chmod(damaged, 0o644)
        write(damaged, b"not apple's file")
        engine.assemble(self.ctx, RUNTIME_ID, GID)
        self.assertEqual(sorted(os.listdir(notices)), sorted(gptk_verify.DOCS))
        for name in gptk_verify.DOCS:
            self.assertEqual(
                filetree.sha256_file(os.path.join(notices, name)),
                filetree.sha256_file(os.path.join(self.top, engine.NOTICES, name)),
            )

    def test_files_outside_apples_layout_never_reach_the_engine(self) -> None:
        volume = build_volume(make_dir(self, "newer"), version="4.0b4")
        lib = os.path.join(volume, "redist", "lib")
        exports = [DISPATCHER, "__wine_unix_call", "NtClose"]
        planted = {
            "wine/x86_64-windows/ntdll.dll": build_pe(dll=True, exports=exports, dll_name="planted.dll"),
            "wine/x86_64-unix/winemac.so": b"planted, not Wine's own _macdrv_functions",
        }
        for rel, data in planted.items():
            write(os.path.join(lib, rel), data)
        result = gptk.import_image(
            self.ctx,
            volume,
            accept_flag=True,
            use=False,
            builds={"schema": 1, "builds": []},
            pins_doc=self.doc,
        )
        self.assertEqual(result["build_status"], "unrecognised")
        engine_lib = layout.engine_lib(self.r.root, result["engine"])
        runtime_lib = os.path.join(layout.runtime_dir(self.r.root, RUNTIME_ID), "wine", "lib")
        for rel in planted:
            self.assertEqual(
                filetree.sha256_file(os.path.join(engine_lib, rel)),
                filetree.sha256_file(os.path.join(runtime_lib, rel)),
                f"{rel} is still the runtime's own file",
            )

    def test_preconditions(self) -> None:
        for args in (("not-installed", GID), (RUNTIME_ID, "9.9-1-1")):
            with self.subTest(args=args), self.assertRaises(GameportError) as caught:
                engine.assemble(self.ctx, *args)
            self.assertEqual(caught.exception.name, "NOT_FOUND")
        with self.assertRaises(GameportError):
            engine.ensure_none(self.ctx, "not-installed")


class RecordTest(EngineCase):
    def test_none_engine(self) -> None:
        link = layout.engine_dir(self.r.root, NONE_EID)
        self.assertEqual(os.readlink(link), os.path.join("..", "runtimes", RUNTIME_ID))
        self.assertTrue(
            os.path.isfile(os.path.join(layout.runtime_dir(self.r.root, RUNTIME_ID), "engine.json"))
        )
        self.assertTrue(engine.none_engine_ok(self.r.root, RUNTIME_ID))
        statuses = {c.name: c.status for c in engine.check_engine(self.ctx, NONE_EID)}
        self.assertEqual(statuses, {"present": "ok", "gates": "ok", "selftest": "warn"})

    def test_mark_selftest(self) -> None:
        self.assertEqual(
            engine.mark_selftest(self.ctx.state, EID, "pass", {"d3d12": "pass"})["selftest"]["status"], "pass"
        )
        self.assertEqual(self.ctx.state.manifest().find(f"engine:{EID}")["selftest"], "pass")
        self.assertEqual(engine.selftest_status(self.r.root, EID), "pass")
        self.assertEqual(engine.mark_selftest(self.ctx.state, EID, "fail")["selftest"]["status"], "unproven")
        engine.mark_selftest(self.ctx.state, NONE_EID, "pass")
        self.assertEqual(engine.selftest_status(self.r.root, NONE_EID), "pass")
        with self.assertRaises(ValueError):
            engine.mark_selftest(self.ctx.state, EID, "maybe")
        with self.assertRaises(GameportError):
            engine.mark_selftest(self.ctx.state, "x+y", "pass")

    def test_engine_users_and_ids(self) -> None:
        write(layout.bottle_json(self.r.root, "demo"), json.dumps({"engine": EID}).encode())
        write(layout.bottle_json(self.r.root, "other"), b"not json")
        os.makedirs(layout.bottle_dir(self.r.root, "empty"))
        self.assertEqual(engine.engine_users(self.r.root), {EID: ["demo"]})
        self.assertEqual(engine.engine_ids(self.r.root), [EID, NONE_EID])

    def test_remove_engine(self) -> None:
        self.assertTrue(engine.remove_engine(self.ctx, EID))
        self.assertFalse(os.path.lexists(self.top))
        self.assertIsNone(self.ctx.state.manifest().find(f"engine:{EID}"))


class DefaultsTest(EngineCase):
    def history(self) -> list[dict]:
        return defaults.history(self.r.root)

    def test_switch_needs_a_passing_selftest(self) -> None:
        seen = self.selftest("fail")
        with self.assertRaises(GameportError) as caught:
            defaults.switch(self.ctx, "gptk", EID)
        self.assertEqual((caught.exception.name, caught.exception.code), ("SELFTEST_FAILED", 85))
        self.assertEqual(seen, [EID])
        self.assertIsNone(defaults.current(self.ctx.state))
        self.assertEqual(engine.selftest_status(self.r.root, EID), "unproven")
        self.assertEqual(self.history(), [])

    def test_switch_records_history_and_skips_a_proven_engine(self) -> None:
        seen = self.selftest("pass")
        result = defaults.switch(self.ctx, "gptk", EID)
        self.assertEqual((result["default_engine"], result["previous"], result["changed"]), (EID, None, True))
        self.assertEqual(self.ctx.state.config()["default_engine"], EID)
        self.assertEqual(
            [(h["scope"], h["kind"], h["from"], h["to"], h["seq"]) for h in self.history()],
            [("default", "gptk", None, EID, 1)],
        )
        self.assertFalse(defaults.switch(self.ctx, "gptk", EID)["changed"])
        defaults.switch(self.ctx, "runtime", NONE_EID)
        defaults.switch(self.ctx, "runtime", EID)
        self.assertEqual(seen, [EID, NONE_EID], "a proven engine is not tested again")

    def test_rollback(self) -> None:
        self.selftest("pass")
        with self.assertRaises(GameportError) as caught:
            defaults.rollback(self.ctx, "gptk")
        self.assertEqual((caught.exception.name, caught.exception.code), ("NOTHING_TO_UNDO", 96))
        defaults.switch(self.ctx, "runtime", NONE_EID)
        defaults.switch(self.ctx, "gptk", defaults.target(self.ctx.state, "gptk", GID))
        self.assertEqual(defaults.current(self.ctx.state), EID)
        result = defaults.rollback(self.ctx, "gptk")
        self.assertEqual((result["default_engine"], result["history"]["rollback_of"]), (NONE_EID, 2))
        with self.assertRaises(GameportError):
            defaults.rollback(self.ctx, "gptk")
        with self.assertRaises(GameportError):
            defaults.rollback(self.ctx, "runtime")

    def test_target_keeps_the_other_part(self) -> None:
        self.assertEqual(defaults.target(self.ctx.state, "gptk", GID, self.doc), EID)
        self.ctx.state.update_config(default_engine=EID)
        self.assertEqual(defaults.target(self.ctx.state, "runtime", "other-rt"), f"other-rt+{GID}")
        self.assertEqual(defaults.target(self.ctx.state, "gptk", None), NONE_EID)

    def test_a_damaged_history_line(self) -> None:
        write(layout.history_jsonl(self.r.root), b'{"scope": "default"}\nnot json\n{"scope": "default"}\n')
        with self.assertRaises(GameportError) as caught:
            self.history()
        self.assertEqual(caught.exception.name, "STATE_INVALID")

    def test_game_switches_go_to_the_bottle_module_and_rollbacks_to_the_game_module(self) -> None:
        """A rollback goes through game_cmd, so the recipe follows an undo of a kept engine change."""
        calls: list = []
        module = types.ModuleType("gameport.bottle")
        module.switch_engine = lambda ctx, game, eid: calls.append((game, eid)) or {"game": game}  # type: ignore[attr-defined]
        games = types.ModuleType("gameport.game_cmd")
        games.rollback_engine = lambda ctx, game, kind: calls.append((game, kind)) or {"game": game}  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"gameport.bottle": module, "gameport.game_cmd": games}):
            self.assertEqual(defaults.switch_game(self.ctx, "demo", EID), {"game": "demo"})
            defaults.rollback_game(self.ctx, "demo", "gptk")
        self.assertEqual(calls, [("demo", EID), ("demo", "gptk")])
