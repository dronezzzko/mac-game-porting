"""Installers through `gameport port` (DESIGN 7.5, 14.2): staging every part in the bottle, the installer's
own window without a terminal (19, then --resume) and outside the desktop session (26), silent runs and their
EULA (25, recorded from the staged copy), Inno Setup's exit codes (81), no new program (81), a stalled dialog
(19 with the titles), the deadline (86, dirty, rerun), and finding the main program among the new files. The
PortHost plays Wine; a spawn hook plays the installer."""

from __future__ import annotations

import errno
import hashlib
import importlib
import json
import os
import shutil
import signal
import unittest
from typing import Any
from unittest import mock

from tests.support import pebuilder as b
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE
from tests.unit.portkit import D3D9_32, D3D11, INNO, MSI, NSIS, PortWorld, installs, read_json, write_game

from gameport import installer, layout, ledger, port_state, steps, system

GAME = {"Game.exe": D3D11, "Game_Data/level.assets": b"x" * 64}


class InstallerWorld(PortWorld):
    """A PortWorld whose Mac answers `launchctl managername` with `session` (Aqua in the desktop, build-65);
    change self.session["stdout"] to move to another session for the next command."""

    def __init__(self, test: unittest.TestCase, *, session: str = "Aqua", **options: Any) -> None:
        super().__init__(test, **options)
        self.session = {"argv_prefix": [system.LAUNCHCTL, "managername"], "stdout": f"{session}\n"}
        self.scenarios.append(self.session)

    def setup(self, data: bytes = INNO, *, name: str = "setup_game.exe", parts: int = 1) -> str:
        folder = os.path.join(self.base, "Downloads")
        files = {
            name: data,
            **{f"{os.path.splitext(name)[0]}-{n}.bin": b"part" * 50 for n in range(1, parts + 1)},
        }
        write_game(folder, files)
        return os.path.join(folder, name)

    def installer_runs(self, **spawn: Any) -> None:
        self.spawns.append({"argv_prefix": [self.wine()], **spawn})


class StagingAndCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = InstallerWorld(self)

    def test_parts_are_cloned_and_the_window_run_prefills_the_folder(self) -> None:
        setup = self.p.setup(parts=2)
        self.p.installer_runs(hangs=True)
        code, env, _ = self.p.port("--yes", "--", setup)
        self.assertEqual(code, 19, env)
        staged = layout.bottle_tool_dir(self.p.root, "game", "installers", "game")
        self.assertEqual(
            sorted(os.listdir(staged)), ["setup_game-1.bin", "setup_game-2.bin", "setup_game.exe"]
        )
        (argv,) = self.p.spawned()
        self.assertEqual(argv[0], self.p.wine())
        self.assertEqual(
            argv[1:],
            ["C:\\gameport\\installers\\game\\setup_game.exe", "/SP-", "/DIR=C:\\Games\\game",
             "/LOG=C:\\gameport\\logs\\install.log"],
        )  # fmt: skip

    def test_a_full_disk_while_staging_is_44_and_leaves_no_staging(self) -> None:
        setup = self.p.setup(parts=1)
        enospc = (1, b"", f"cp: {os.strerror(errno.ENOSPC)}".encode(), False)
        self.p.cp_hook = lambda argv: enospc if argv[-1].endswith("-1.bin") else None
        code, env, _ = self.p.port("--yes", "--", setup)
        self.assertEqual((code, env["name"], env["step"]), (44, "DISK_SPACE", "stage-installer"))
        self.assertFalse(os.path.exists(installer.staging_dir(self.p.root, "game")))
        self.assertEqual(self.p.spawned(), [])

    def test_switches_per_installer_type(self) -> None:
        def record(kind: str, run: str) -> dict[str, Any]:
            info = {"type": kind, "file": "x.exe", "parts": [], "run": run, "destination": "C:\\Games\\g"}
            return {"id": "g", "installer": info}

        silent_inno = installer.command(record("inno", "silent"))[1]
        self.assertEqual(silent_inno[-3:], ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        self.assertEqual(
            installer.command(record("nsis", "silent")),
            ("C:\\gameport\\installers\\g\\x.exe", ["/S", "/D=C:\\Games\\g"]),
        )
        self.assertEqual(installer.command(record("nsis", "window"))[1], ["/D=C:\\Games\\g"])
        program, args = installer.command(record("msi", "silent"))
        self.assertEqual(
            (program, args),
            (
                "msiexec",
                ["/i", "C:\\gameport\\installers\\g\\x.exe", "/l", "C:\\gameport\\logs\\msi.log", "/qn"],
            ),
        )
        self.assertEqual(
            installer.command(record("unknown", "window")), ("C:\\gameport\\installers\\g\\x.exe", [])
        )

    def test_an_msi_installs_through_msiexec(self) -> None:
        setup = self.p.setup(MSI, name="Game.msi", parts=0)
        code, env, _ = self.p.port("--plan-only", "--", setup)
        self.assertEqual(code, 0, env)
        install = [line for line in env["data"]["lines"] if line.startswith("Install:")]
        self.assertEqual(
            install, ["Install: in its own window, into the folder it chooses itself (the main program is "
                      "decided afterwards)"],
        )  # fmt: skip
        self.p.installer_runs(rc=0)
        self.p.spawn_hooks.append(installs(self.p, "game", GAME, folder=None))
        code, env, _ = self.p.port("--yes", "--silent", "--accept-installer-eula", "--", setup)
        self.assertEqual(code, 0, env)
        (argv,) = self.p.spawned()
        self.assertEqual(argv[1:3], ["msiexec", "/i"])


class InstallerOutcomeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = InstallerWorld(self)
        self.setup = self.p.setup()

    def silent(self, *extra: str) -> tuple[int, dict[str, Any], str]:
        return self.p.port("--yes", "--silent", "--accept-installer-eula", *extra, "--", self.setup)

    def test_installer_window_noninteractive(self) -> None:
        self.p.installer_runs(hangs=True)
        code, env, _ = self.p.port("--yes", "--", self.setup)
        self.assertEqual((code, env["name"]), (19, "NEEDS_INSTALLER_WINDOW"))
        self.assertEqual(
            (env["data"]["id"], env["next_step"]["command"]), ("game", "gameport port --resume game")
        )
        self.assertEqual(self.p.record("game")["installer"]["state"], "running")
        write_game(self.p.drive_c("game", "Games", "game"), GAME)
        code, env, _ = self.p.port("--resume", "game")
        self.assertEqual(code, 0, env)
        self.assertEqual(
            (env["data"]["exe"], env["data"]["exe_windows"]), ("Game.exe", "C:\\Games\\game\\Game.exe")
        )
        self.assertEqual(len(self.p.spawned()), 1, "the resumed run starts no second installer")
        self.assertFalse(os.path.exists(installer.staging_dir(self.p.root, "game")))
        (made,) = self.p.recipes
        self.assertEqual((made["mode"], made["game_dir"]), ("copy", "C:\\Games\\game"))
        self.assertEqual(made["inspection"]["port"]["installer"]["type"], "inno")
        self.assertEqual(self.p.bottle("game")["exe"], "Game.exe")

    def test_at_a_terminal_the_port_waits_for_the_installer_window(self) -> None:
        self.p.installer_runs(rc=0, polls=3)
        self.p.spawn_hooks.append(installs(self.p, "game", GAME))
        code, env, err = self.p.port("--yes", "--no-launch", "--", self.setup, stdin="")
        self.assertEqual(code, 0, env)
        self.assertIn("waiting for the installer (Inno Setup)", err)
        self.assertEqual(self.p.clock.slept, 3 * installer.POLL_SECONDS)
        self.assertEqual(self.p.record("game")["installer"]["rc"], 0)

    def test_a_resume_needs_only_the_staged_copy(self) -> None:
        """Once staged, the installer may be gone (an ejected volume, a moved download): --resume continues
        from the copy in the bottle; with that copy gone as well it names the missing files (30)."""
        self.p.installer_runs(hangs=True)
        self.assertEqual(self.p.port("--yes", "--", self.setup)[0], 19)
        shutil.rmtree(os.path.dirname(self.setup))
        write_game(self.p.drive_c("game", "Games", "game"), GAME)
        code, env, _ = self.p.port("--resume", "game")
        self.assertEqual(code, 0, env)
        self.assertEqual(len(self.p.spawned()), 1)
        other = InstallerWorld(self)
        setup = other.setup(name="setup_other.exe")
        other.installer_runs(hangs=True)
        self.assertEqual(other.port("--yes", "--", setup)[0], 19)
        shutil.rmtree(os.path.dirname(setup))
        shutil.rmtree(installer.staging_dir(other.root, "other"))
        code, env, _ = other.port("--resume", "other")
        self.assertEqual((code, env["name"], env["step"]), (30, "PATH_NOT_FOUND", "stage-installer"), env)
        self.assertIn("missing: setup_other.exe", env["data"]["evidence"])

    def test_a_silent_resume_without_the_original_records_the_eula_from_the_staged_copy(self) -> None:
        """Stopped after staging, before the acceptance was recorded, and the original then gone (an ejected
        volume): the resumed silent run records the acceptance with the sha256 of the installer it runs, the
        copy in the bottle, and only then starts it."""
        self.p.installer_runs(rc=0)
        self.p.spawn_hooks.append(installs(self.p, "game", GAME))
        recorded_at_start = []

        def accepted_so_far(argv: list[str], env: dict[str, str]) -> None:
            path = layout.licenses_json(self.p.root)
            items = read_json(path)["acceptances"] if os.path.isfile(path) else []
            recorded_at_start.append([item["kind"] for item in items])

        self.p.spawn_hooks.append(accepted_so_far)
        with mock.patch.object(installer, "run", side_effect=steps.Signalled(signal.SIGINT)):
            code, env, _ = self.silent()
        self.assertEqual((code, env["name"], env["step"]), (130, "INTERRUPTED", "install"), env)
        self.assertEqual(self.p.record("game")["installer"]["state"], "staged")
        shutil.rmtree(os.path.dirname(self.setup))
        code, env, _ = self.p.port("--resume", "game")
        self.assertEqual(code, 0, env)
        self.assertEqual(len(self.p.spawned()), 1)
        self.assertEqual(recorded_at_start, [["installer-eula"]], "accepted before the installer starts")
        (item,) = read_json(layout.licenses_json(self.p.root))["acceptances"]
        self.assertEqual((item["kind"], item["installer"]), ("installer-eula", "setup_game.exe"))
        self.assertEqual(item["installer_sha256"], hashlib.sha256(INNO).hexdigest())

    def test_a_still_open_installer_window_is_19_again(self) -> None:
        self.p.installer_runs(hangs=True)
        self.assertEqual(self.p.port("--yes", "--", self.setup)[0], 19)
        prefix = layout.bottle_prefix(self.p.root, "game")
        server = layout.engine_wineserver(self.p.root, GPTK_ENGINE)
        self.p.scenarios += [
            {"argv_prefix": [server, "-k0"], "rc": 0},
            {"argv_prefix": [server, "-w"], "delay": 999},
        ]
        windows = [
            {"visible": True, "title": "Setup - Game", "image": "C:\\gameport\\installers\\game\\setup.tmp"}
        ]
        with mock.patch.object(installer, "windows", return_value=windows):
            code, env, _ = self.p.port("--resume", "game")
        self.assertEqual((code, env["name"]), (19, "NEEDS_INSTALLER_WINDOW"), env)
        self.assertEqual(env["data"]["windows"], ["Setup - Game (C:\\gameport\\installers\\game\\setup.tmp)"])
        self.assertTrue(os.path.isdir(prefix))

    def test_installer_failed_inno_rc4(self) -> None:
        self.p.installer_runs(rc=4)
        code, env, _ = self.silent()
        self.assertEqual((code, env["name"], env["step"]), (81, "INSTALLER_FAILED", "install"))
        self.assertIn("fatal error (exit code 4)", env["message"])
        self.assertIn("without --silent", env["next_step"]["text"])
        self.assertEqual(self.p.record("game")["installer"]["state"], "failed")

    def test_installer_cancelled_rc5(self) -> None:
        self.p.installer_runs(rc=5)
        code, env, _ = self.silent()
        self.assertEqual((code, env["name"]), (81, "INSTALLER_FAILED"))
        self.assertIn("was cancelled (exit code 5)", env["message"])

    def test_installer_no_new_exe(self) -> None:
        self.p.installer_runs(rc=0)
        code, env, _ = self.silent()
        self.assertEqual((code, env["name"]), (81, "INSTALLER_FAILED"))
        self.assertIn("no new program", env["message"])
        self.p.spawn_hooks.append(installs(self.p, "game", GAME))
        code, env, _ = self.p.port("--resume", "game")
        self.assertEqual(code, 0, env)
        self.assertEqual(len(self.p.spawned()), 2, "after 81 the rerun starts the installer again")

    def test_installer_stalled_dialog(self) -> None:
        self.p.installer_runs(hangs=True)
        dialog = [
            {"pid": 7, "visible": True, "title": "Insert disk 2", "class": "#32770", "image": "setup.tmp"}
        ]
        with mock.patch.object(installer, "windows", return_value=dialog) as asked:
            code, env, _ = self.silent()
        self.assertEqual((code, env["name"]), (19, "NEEDS_INSTALLER_WINDOW"))
        self.assertIn("stopped at a dialog", env["message"])
        self.assertEqual(env["data"]["windows"], ["Insert disk 2 (setup.tmp)"])
        self.assertIn("window: Insert disk 2 (setup.tmp)", env["data"]["evidence"])
        self.assertGreaterEqual(self.p.clock.slept, installer.STALL_SECONDS)
        self.assertTrue(asked.called)

    def test_installer_timeout(self) -> None:
        self.p.installer_runs(hangs=True, times=1)
        with mock.patch.object(installer, "windows", return_value=[]):
            code, env, _ = self.silent("--timeout", "600")
        self.assertEqual((code, env["name"]), (86, "TIMEOUT"))
        self.assertEqual(env["next_step"]["command"], "gameport port --resume game")
        self.assertEqual(self.p.bottle("game")["state"], "dirty")
        self.assertEqual(self.p.record("game")["installer"]["state"], "timeout")
        self.assertIn(9, self.p.hosts[-1].signals)
        self.p.spawns.clear()
        self.p.installer_runs(rc=0)
        self.p.spawn_hooks.append(installs(self.p, "game", GAME))
        code, env, _ = self.p.port("--resume", "game")
        self.assertEqual(code, 0, env)
        self.assertEqual(len(self.p.spawned()), 2, "--resume reran the installer")
        self.assertEqual(self.p.bottle("game")["state"], "ready")

    def test_silent_needs_eula(self) -> None:
        code, env, _ = self.p.port("--yes", "--silent", "--", self.setup)
        self.assertEqual((code, env["name"]), (25, "NEEDS_INSTALLER_EULA"))
        self.assertNotIn("--accept-installer-eula", env["next_step"]["command"])
        self.assertFalse(os.path.exists(layout.bottles_dir(self.p.root)))
        code, env, _ = self.p.port("--plan-only", "--silent", "--", self.setup)
        self.assertEqual(code, 0)
        self.assertTrue(any("--silent needs your acceptance" in w for w in env["data"]["warnings"]))

    def test_a_terminal_eula_prompt_records_the_acceptance(self) -> None:
        self.p.installer_runs(rc=0)
        self.p.spawn_hooks.append(installs(self.p, "game", GAME))
        code, env, err = self.p.port("--yes", "--silent", "--no-launch", "--", self.setup, stdin="accept\n")
        self.assertEqual(code, 0, env)
        self.assertIn("Type accept to confirm", err)
        (item,) = read_json(layout.licenses_json(self.p.root))["acceptances"]
        self.assertEqual(
            (item["kind"], item["via"], item["installer"]), ("installer-eula", "prompt", "setup_game.exe")
        )
        self.assertEqual(len(item["installer_sha256"]), 64)

    def test_silent_is_only_for_known_types(self) -> None:
        setup = self.p.setup(b.build_pe(machine="i386"), name="Game_v1.exe", parts=0)
        code, env, _ = self.p.port("--plan-only", "--installer", "--silent", "--", setup)
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        code, env, _ = self.p.port("--plan-only", "--installer", "--", setup)
        self.assertEqual((code, env["data"]["installer"]["type"]), (0, "unknown"))


class DesktopSessionTest(unittest.TestCase):
    """An installer's window opens only in the Mac's desktop (Aqua) session, not over SSH (rel-15):
    outside it a window run stops at 26 before the installer starts, with or without a terminal, instead
    of 19 for a window that never opens or a wait until the deadline (86) that marks the bottle dirty."""

    def test_a_window_run_outside_the_desktop_session_is_26(self) -> None:
        p = InstallerWorld(self, session="Background")
        setup = p.setup()
        p.installer_runs(hangs=True)
        for argv, stdin in ((("--yes", "--", setup), None), (("--resume", "game"), "")):
            with self.subTest(argv=argv, terminal=stdin is not None):
                code, env, _ = p.port(*argv, stdin=stdin)
                self.assertEqual((code, env["name"], env["step"]), (26, "NEEDS_GUI_SESSION", "install"), env)
                self.assertIn("not the Mac's desktop session", env["message"])
        self.assertEqual(p.spawned(), [], "the installer is not started")
        self.assertEqual(p.clock.slept, 0.0, "nothing waits for a window that cannot open")
        self.assertEqual(p.record("game")["installer"]["state"], "staged")
        self.assertEqual(p.bottle("game")["state"], "ready")
        p.session["stdout"] = "Aqua\n"
        code, env, _ = p.port("--resume", "game")
        self.assertEqual((code, env["name"]), (19, "NEEDS_INSTALLER_WINDOW"), env)
        self.assertEqual(len(p.spawned()), 1, "from the desktop session the installer starts")


class MainProgramTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = InstallerWorld(self)
        self.setup = self.p.setup(NSIS, name="Setup.exe", parts=0)
        self.p.installer_runs(rc=0)

    def port(self, *extra: str) -> tuple[int, dict[str, Any], str]:
        options = ("--yes", "--id", "game", "--silent", "--accept-installer-eula")
        return self.p.port(*options, *extra, "--", self.setup)

    def test_a_new_shortcut_picks_the_main_program(self) -> None:
        files = {"Launcher.exe": D3D11, "Bin/Game.exe": D3D11, "Tools/Editor.exe": D3D11}
        self.p.spawn_hooks.append(installs(self.p, "game", files))

        def shortcut(argv: list[str], env: dict[str, str]) -> None:
            menu = os.path.join(
                env["WINEPREFIX"], "drive_c", "ProgramData", "Microsoft", "Windows", "Start Menu"
            )
            target = "C:\\Games\\game\\Bin\\Game.exe"
            write_game(
                menu, {"Game.lnk": b.build_lnk(local_base_path=target), "Uninstall.lnk": b"not a link"}
            )

        self.p.spawn_hooks.append(shortcut)
        code, env, _ = self.port()
        self.assertEqual((code, env["data"]["exe"]), (0, "Bin/Game.exe"), env)

    def test_several_programs_need_a_choice_then_resume_with_exe(self) -> None:
        self.p.spawn_hooks.append(installs(self.p, "game", {"Alpha.exe": D3D11, "Beta.exe": D3D11}))
        code, env, _ = self.port()
        self.assertEqual((code, env["name"], env["data"]["id"]), (22, "NEEDS_CHOICE", "game"))
        self.assertEqual(sorted(c["value"] for c in env["choices"]), ["Alpha.exe", "Beta.exe"])
        self.assertIn("gameport port --resume game --exe", env["next_step"]["command"])
        code, env, _ = self.p.port("--resume", "game", "--exe", "Beta.exe")
        self.assertEqual((code, env["data"]["exe"]), (0, "Beta.exe"), env)
        self.assertEqual(len(self.p.spawned()), 1, "the installer ran once")

    def test_gog_metadata_picks_the_program_and_its_arguments(self) -> None:
        task = {"isPrimary": True, "path": "Bin\\Real.exe", "arguments": '-gog "x y"'}
        info = json.dumps({"name": "Gog Game", "playTasks": [task]})
        files = {"Launcher.exe": D3D11, "Bin/Real.exe": D3D11, "goggame-1207.info": info.encode()}
        self.p.spawn_hooks.append(installs(self.p, "game", files))
        launcher = b.build_lnk(local_base_path="C:\\Games\\game\\Launcher.exe")
        self.p.spawn_hooks.append(
            lambda argv, env: write_game(
                self.p.drive_c("game", "users", "Public", "Desktop"), {"Play.lnk": launcher}
            )
        )
        code, env, _ = self.port()
        self.assertEqual((code, env["data"]["exe"]), (0, "Bin/Real.exe"), env)
        self.assertEqual(self.p.recipes[0]["args"], ["-gog", "x y"])

    def test_a_32_bit_install_moves_to_the_none_engine(self) -> None:
        self.p.spawn_hooks.append(installs(self.p, "game", {"Old.exe": D3D9_32}))
        code, env, _ = self.port()
        self.assertEqual(code, 0, env)
        record = self.p.bottle("game")
        self.assertEqual((record["engine"], record["arch"]), (NONE_ENGINE, "i386"))
        self.assertEqual(record["auto_backend"], {"gptk": "d3dmetal", "none": "wined3d"})
        keys = [line["key"] for line in ledger.baselines(self.p.w.state, "game")]
        self.assertEqual(keys[:2], ["engine", "arch"])

    def test_a_game_installed_outside_the_prefilled_folder(self) -> None:
        def wineboot(argv: list[str], env: dict[str, str]) -> None:
            if argv[1:3] == ["wineboot", "--init"]:
                os.makedirs(os.path.join(env["WINEPREFIX"], "drive_c", "Program Files", "Common Files"))

        def elsewhere(argv: list[str], env: dict[str, str]) -> None:
            files = os.path.join(env["WINEPREFIX"], "drive_c", "Program Files", "Vendor", "Game")
            write_game(files, {"Game.exe": D3D11, "data.pak": b"x" * 500})

        self.p.run_hooks[self.p.wine()] = wineboot
        self.p.spawn_hooks.append(elsewhere)
        code, env, _ = self.port()
        self.assertEqual(code, 0, env)
        data = env["data"]
        self.assertEqual(
            (data["exe"], data["exe_windows"]), ("Game/Game.exe", "C:\\Program Files\\Vendor\\Game\\Game.exe")
        )
        (made,) = self.p.recipes
        self.assertEqual(made["game_dir"], "C:\\Program Files\\Vendor")


class DeleteForgetsThePortTest(unittest.TestCase):
    def test_a_deleted_game_leaves_no_port_to_resume(self) -> None:
        """`game delete` removes state/ports/<id>.json too: a later `port --resume <id>` must not trust the
        stale installer state, which the wave B review saw end in a spurious INSTALLER_FAILED (81).
        game_cmd binds gameport.launch when it is first imported, so it is imported before PortWorld stands
        in for that module."""
        importlib.import_module("gameport.game_cmd")
        p = InstallerWorld(self, real_recipe=True)
        setup = p.setup()
        p.installer_runs(hangs=True)
        self.assertEqual(p.port("--yes", "--", setup)[0], 19)
        record = port_state.path(p.root, "game")
        self.assertTrue(os.path.isfile(record))
        code, env, _ = p.run("game", "delete", "game", "--confirm", "game")
        self.assertEqual(code, 0, env)
        self.assertFalse(os.path.exists(record), "the port record goes with the game")
        self.assertFalse(os.path.exists(layout.bottle_dir(p.root, "game")))
        code, env, _ = p.port("--resume", "game")
        self.assertEqual((code, env["name"]), (93, "NOT_FOUND"), env)
        self.assertIn("there is no port of game to resume", env["message"])
        self.assertEqual(len(p.spawned()), 1, "no installer ran again")


if __name__ == "__main__":
    unittest.main()
