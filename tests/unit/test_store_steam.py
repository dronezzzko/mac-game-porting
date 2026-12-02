"""store steam: the runtime gate, the allowlisted installer, the nvapi64 scoping, install, a detector that
follows the bottle past the first steam.exe exiting 42, the retry ladder, status, stop and remove. Window
lines follow the measured runs: the updater's BootstrapUpdateUIClass "Steam" window (exp-11) and the
steamwebhelper.exe "Sign in to Steam" window (spike-148)."""

from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import os
import types
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir, make_roots
from tests.unit.bottlekit import GPTK_ENGINE, HOST_ENV, NONE_ENGINE, RUNTIME, WineHost, make_engine
from tests.unit.test_helpers import make_helpers

from gameport import bottle, cli, download, gptk_license, layout, store_steam, store_steam_detect, ui
from gameport import store_steam_client as client
from gameport import store_steam_install as setup
from gameport.errors import GameportError
from gameport.state import State

INSTALLER = b"MZ NSIS SteamSetup stand-in"
STEAM_DIR = ("drive_c", "Program Files (x86)", "Steam")
UPDATING = (
    'window pid=33 visible=1 rect=760,400,1160,620 class="BootstrapUpdateUIClass" title="Steam" '
    'image="C:\\Program Files (x86)\\Steam\\steam.exe"'
)
SIGN_IN = (
    'window pid=88 visible=1 rect=610,335,1310,775 class="SDL_app" title="{title}" '
    'image="C:\\Program Files (x86)\\Steam\\bin\\cef\\cef.win64\\steamwebhelper.exe"'
)
MAIN = (
    'window pid=88 visible=1 rect=100,100,1300,900 class="SDL_app" title="Steam" '
    'image="C:\\Program Files (x86)\\Steam\\bin\\cef\\cef.win64\\steamwebhelper.exe"'
)
TASKS = (
    '"Image Name","PID","Session Name","Session#","Mem Usage"\r\n'
    '"steam.exe","0000012c","Console","1","9 K"\r\n'
)


class SteamHost(WineHost):
    """Steam's part: curl serves the installer, SteamSetup.exe makes Steam.exe and uninstall.exe, a started
    steam.exe keeps the bottle's wineserver up (and shows in `tasklist /FO CSV`) until `steam.exe -shutdown`
    or `wineserver -k`; `wineserver -w` returns only once no client is left, else it times out."""

    def __init__(self, *args: Any, served: bytes = INSTALLER, installs: bool = True, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.served, self.installs = served, installs
        self.alive: set[str] = set()

    @staticmethod
    def free_bytes(path: str) -> int:
        return 10**12

    def _install(self, prefix: str) -> None:
        if self.installs:
            folder = os.path.join(prefix, *STEAM_DIR)
            os.makedirs(os.path.join(folder, "logs"), exist_ok=True)
            for name in ("Steam.exe", "uninstall.exe"):
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(b"MZ")

    def start_client(self, prefix: str) -> None:
        self.alive.add(os.path.realpath(prefix))
        self.running.add(os.path.realpath(prefix))

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        if any(s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios):
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        record = {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        name, prefix = os.path.basename(argv[0]), os.path.realpath(env.get("WINEPREFIX", "/"))
        if argv[0] == "/usr/bin/curl":
            self.calls.append(record)
            with open(argv[argv.index("-o") + 1], "wb") as handle:
                handle.write(self.served)
            return 0, b"", b"", False
        if argv[0] == setup.OSSLSIGNCODE:
            self.calls.append(record)
            return 127, b"", b"osslsigncode: No such file or directory", False
        if argv[0] == "/bin/launchctl":
            self.calls.append(record)
            return 0, b"Aqua\n", b"", False
        if name == "wine" and argv[1:2] == [setup.WIN_INSTALLER]:
            self.calls.append(record)
            self._install(prefix)
            return 0, b"", b"", False
        if name == "wine" and argv[1:3] == [client.STEAM_WIN, "-shutdown"]:
            self.calls.append(record)
            self.alive.discard(prefix)
            return 0, b"", b"", False
        if name == "wine" and argv[1:2] == ["tasklist"]:
            self.calls.append(record)
            rows = TASKS if prefix in self.alive else TASKS.splitlines(keepends=True)[0]
            return 0, rows.encode(), b"", False
        if name == "wineserver" and argv[1] == "-w" and prefix in self.alive:
            self.calls.append(record)
            return -9, b"", b"", True
        if name == "wineserver" and argv[1] in ("-w", "-k"):
            self.alive.discard(prefix)
            self.running.discard(prefix)
        return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)

    def _popen(self, argv, env, cwd, stdout_path, stderr_path):  # type: ignore[override]
        if argv[1:2] == [client.STEAM_WIN]:
            self.start_client(env["WINEPREFIX"])
        elif argv[1:2] == [setup.WIN_INSTALLER]:
            self._install(os.path.realpath(env["WINEPREFIX"]))
        return super()._popen(argv, env, cwd, stdout_path, stderr_path)


class Clock:
    def __init__(self) -> None:
        self.now = 5000.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def args(**values: Any) -> argparse.Namespace:
    return argparse.Namespace(**{"silent": False, "accept_installer_eula": False, "confirm": [], **values})


class SteamCase(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.root, self.home = self.r.root, self.r.home
        self.environ = {**HOST_ENV, "HOME": self.home}
        self.host = SteamHost(root=self.root, home=self.home, environ=self.environ)
        self.state = State(self.root, self.host, home=self.home)
        self.state.ensure_layout()
        make_engine(self.root, GPTK_ENGINE)
        make_engine(self.root, NONE_ENGINE)
        self.state.update_config(default_engine=GPTK_ENGINE)
        make_helpers(self.root)
        self.ui = ui.UI(interactive=False, stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))  # noqa: SIM115
        self.addCleanup(self.ui.stdout.close)
        self.addCleanup(self.ui.stderr.close)
        self.ctx = types.SimpleNamespace(state=self.state, host=self.host, log=None, ui=self.ui)
        data = copy.deepcopy(client.load_data())
        entry = {"sha256": hashlib.sha256(INSTALLER).hexdigest(), "size": len(INSTALLER)}
        data["installer"]["allowlist"] = [entry]
        self.data = data
        self.clock = Clock()
        for target, name, value in (
            (client, "load_data", lambda path=None: self.data),
            (store_steam_detect, "_now", self.clock.time),
            (store_steam_detect, "_sleep", self.clock.sleep),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.wine = os.path.join(layout.engine_dir(self.root, GPTK_ENGINE), "wine", "bin", "wine")
        self.host.add_spawn([self.wine, setup.WIN_INSTALLER], rc=0)
        self.cache = make_dir(self, "user-cache")
        self.host.add(["/usr/bin/getconf", "DARWIN_USER_CACHE_DIR"], stdout=f"{self.cache}/\n")

    def winlist(self, *lines: str, times: int | None = None, replace: bool = False) -> None:
        if replace:
            self.host.scenarios = [
                x for x in self.host.scenarios if "gp-winlist.exe" not in x["argv_prefix"][-1]
            ]
            if not lines:
                return
        text = "".join(f"{line}\n" for line in lines) + f"windows={len(lines)}\n"
        self.host.add([self.wine, "C:\\gameport\\bin\\gp-winlist.exe"], stdout=text, times=times)

    def steam_spawn(self, rc: int = 42, polls: int = 2) -> None:
        self.host.add_spawn([self.wine, client.STEAM_WIN], rc=rc, polls=polls)

    def steam(self, *parts: str) -> str:
        return os.path.join(layout.bottle_prefix(self.root, client.BOTTLE), *STEAM_DIR, *parts)

    def write_log(self, name: str, text: str) -> None:
        with open(self.steam("logs", name), "a", encoding="utf-8") as handle:
            handle.write(text)

    def fail(self, func: Any, **values: Any) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            func(self.ctx, args(**values))
        return caught.exception

    def install_to_sign_in(self, **values: Any) -> GameportError:
        self.winlist(UPDATING, times=3)
        self.winlist(SIGN_IN.format(title="Sign in to Steam"))
        self.steam_spawn()
        return self.fail(store_steam.install, **values)

    def calls(self) -> list[list[str]]:
        return self.host.commands()


class InstallTest(SteamCase):
    def test_silent_needs_eula(self) -> None:
        err = self.fail(store_steam.install, silent=True)
        self.assertEqual((err.code, err.name), (25, "NEEDS_INSTALLER_EULA"))
        self.assertEqual(self.calls(), [], "nothing is downloaded or created")
        self.assertFalse(os.path.exists(layout.bottle_dir(self.root, client.BOTTLE)))

    def test_checksum_mismatch(self) -> None:
        self.host.served = b"MZ something else"
        err = self.fail(store_steam.install, silent=True, accept_installer_eula=True)
        self.assertEqual((err.code, err.name, err.step), (51, "CHECKSUM_MISMATCH", "steam-installer"))
        sha = self.data["installer"]["allowlist"][0]["sha256"]
        self.assertFalse(os.path.exists(download.part_path(self.root, sha)), "the .part file is deleted")
        self.assertFalse(os.path.exists(setup.installer_copy(self.root)))
        curls = [a for a in self.calls() if a[0] == "/usr/bin/curl"]
        self.assertEqual(
            [a[-1] for a in curls], self.data["installer"]["urls"], "both https mirrors were tried"
        )

    def test_runtime_gate(self) -> None:
        old = make_engine(self.root, "winecx-gptk-4.8.1+none")
        self.state.update_config(default_engine=old)
        err = self.fail(store_steam.install)
        self.assertEqual((err.code, err.name), (100, "STORE_RUNTIME_UNSUPPORTED"))
        for eid in ("wine-11.19+none", "winecx-gptk-4.10.0+none", f"{RUNTIME}+none"):
            if eid.startswith("wine-"):
                with self.assertRaises(GameportError):
                    store_steam.gate(eid, self.data)
            else:
                store_steam.gate(eid, self.data)

    def test_silent_install_reaches_the_sign_in_window(self) -> None:
        err = self.install_to_sign_in(silent=True, accept_installer_eula=True)
        self.assertEqual((err.code, err.name), (18, "NEEDS_STORE_SIGN_IN"))
        self.assertEqual(err.next_step_dict()["command"], "gameport store steam status")
        self.assertEqual(err.data["signin_window"]["title"], "Sign in to Steam")
        self.assertEqual((err.data["rung"], err.data["flags"]), (0, []))
        argvs = self.calls()
        installer = next(a for a in argvs if a[1:2] == [setup.WIN_INSTALLER])
        self.assertEqual(installer[2:], ["/S"])
        key = "HKCU\\Software\\Wine\\AppDefaults\\steamwebhelper.exe\\DllOverrides"
        scoping = next(i for i, a in enumerate(argvs) if a[1:4] == ["reg", "add", key])
        self.assertEqual(argvs[scoping][4:10], ["/v", "nvapi64", "/t", "REG_SZ", "/d", ""])
        start = next(i for i, a in enumerate(argvs) if a[1:2] == [client.STEAM_WIN])
        self.assertLess(scoping, start, "nvapi64 is disabled before Steam first starts")
        self.assertEqual(argvs[start][2:], [], "plain steam.exe: no -silent, no -noverifyfiles")
        spawned = next(c for c in self.host.calls if c.get("spawn"))
        self.assertNotIn("WINEDLLOVERRIDES", spawned["env"], "no global override")
        saved = client.read_state(self.root)
        self.assertEqual((saved["worked"], saved["attempts"][-1]["outcome"]), (0, "signin"))
        with open(setup.installer_copy(self.root), "rb") as handle:
            self.assertEqual(handle.read(), INSTALLER)

    def test_follows_the_bottle_after_the_first_steam_exe_exits_42(self) -> None:
        self.install_to_sign_in(silent=True, accept_installer_eula=True)
        spawns = [c for c in self.host.calls if c.get("spawn")]
        self.assertEqual(len(spawns), 1, "steam.exe is started once; its exit 42 is not the end")
        polls = [a for a in self.calls() if a[1:2] == ["C:\\gameport\\bin\\gp-winlist.exe"]]
        self.assertGreaterEqual(len(polls), 6, "the sign-in window must stay up for 30 s")

    def test_window_mode_opens_the_installer(self) -> None:
        self.install_to_sign_in()
        spawned = [c["argv"][1:] for c in self.host.calls if c.get("spawn")]
        self.assertIn([setup.WIN_INSTALLER], spawned)

    def test_silent_install_records_the_eula_before_the_installer_runs(self) -> None:
        on_record: list[list[dict[str, Any]]] = []
        run_installer = setup.run_installer

        def watched(
            ctx: Any, record: dict[str, Any], data: dict[str, Any], *, silent: bool
        ) -> dict[str, Any]:
            on_record.append(gptk_license.acceptances(self.root))
            return run_installer(ctx, record, data, silent=silent)

        with mock.patch.object(setup, "run_installer", watched):
            self.install_to_sign_in(silent=True, accept_installer_eula=True)
        self.assertEqual(len(on_record), 1)
        accepted = on_record[0]
        self.assertEqual(len(accepted), 1, "on record before SteamSetup.exe /S skips its licence page")
        self.assertEqual(
            {k: v for k, v in accepted[0].items() if k != "accepted_at"},
            {"kind": "installer-eula", "bottle": client.BOTTLE, "installer": "SteamSetup.exe",
             "installer_sha256": hashlib.sha256(INSTALLER).hexdigest(), "via": "flag"},
        )  # fmt: skip
        self.assertRegex(accepted[0]["accepted_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(gptk_license.acceptances(self.root), accepted)
        self.assertEqual(self.fail(store_steam.install, silent=True, accept_installer_eula=True).code, 18)
        self.assertEqual(gptk_license.acceptances(self.root), accepted, "no installer ran, nothing accepted")

    def test_window_mode_records_no_acceptance(self) -> None:
        self.install_to_sign_in()
        self.assertEqual(gptk_license.acceptances(self.root), [], "the user answers Steam's own window")

    def test_installer_deadline_is_timeout(self) -> None:
        self.host.spawn_scenarios.clear()
        self.host.add_spawn([self.wine, setup.WIN_INSTALLER], hangs=True)
        self.host.installs = False
        err = self.fail(store_steam.install)
        self.assertEqual((err.code, err.name, err.step), (86, "TIMEOUT", "steam-install"))
        self.assertIn("installer window is still open", err.message)
        self.assertEqual(self.host.signals, [], "the user's installer window is left open")

    def test_silent_installer_deadline_is_timeout(self) -> None:
        self.host.add([self.wine, setup.WIN_INSTALLER, "/S"], delay=900.0)
        err = self.fail(store_steam.install, silent=True, accept_installer_eula=True)
        self.assertEqual((err.code, err.step), (86, "steam-install"))

    def test_no_steam_exe_is_store_install_failed(self) -> None:
        self.host.installs = False
        err = self.fail(store_steam.install, silent=True, accept_installer_eula=True)
        self.assertEqual((err.code, err.name, err.step), (101, "STORE_INSTALL_FAILED", "steam-install"))

    def test_rerun_skips_finished_steps(self) -> None:
        self.install_to_sign_in(silent=True, accept_installer_eula=True)
        before = len(self.calls())
        err = self.fail(store_steam.install, silent=True, accept_installer_eula=True)
        self.assertEqual(err.code, 18)
        later = self.calls()[before:]
        self.assertFalse(any(a[0] == "/usr/bin/curl" or a[1:2] == [setup.WIN_INSTALLER] for a in later))
        self.assertEqual(
            len([c for c in self.host.calls if c.get("spawn")]), 1, "a running client is followed"
        )

    def test_a_game_bottle_named_store_steam_is_left_alone(self) -> None:
        bottle.create(self.ctx, client.BOTTLE, engine_id=GPTK_ENGINE, kind="game", exe="Game.exe")
        err = self.fail(store_steam.install, silent=True, accept_installer_eula=True)
        self.assertEqual((err.code, err.name), (94, "CONFLICT"))
        self.assertFalse(client.installed(self.root, self.data))
        self.assertFalse(
            [a for a in self.calls() if a[0] == "/usr/bin/curl" or a[1:2] == [setup.WIN_INSTALLER]]
        )
        for func in (store_steam.start, store_steam.status, store_steam.stop):
            self.assertEqual(self.fail(func).code, 94)
        self.assertEqual(self.fail(store_steam.remove, confirm=["store-steam"]).code, 94)
        self.assertEqual(bottle.load(self.state, client.BOTTLE)["kind"], "game", "the game's bottle stays")

    def test_steam_shader_cache_entries_are_recorded(self) -> None:
        d3dm = os.path.join(self.cache, "d3dm")
        os.makedirs(os.path.join(d3dm, "steam.exe"))
        original = self.host.start_client

        def start(prefix: str) -> None:
            for name in ("steamwebhelper.exe", "Desperados III.exe"):
                os.makedirs(os.path.join(d3dm, name), exist_ok=True)
            original(prefix)

        with mock.patch.object(self.host, "start_client", start):
            self.assertEqual(self.install_to_sign_in(silent=True, accept_installer_eula=True).code, 18)
        found = [e for e in self.state.manifest(reload=True).entries if e["kind"] == "external-cache"]
        name = "steamwebhelper.exe"
        self.assertEqual(
            [(e["id"], e["path"]) for e in found],
            [(f"external:d3dm-cache:store-steam:{name}", f"$DARWIN_USER_CACHE_DIR/d3dm/{name}")],
            "only a Steam program's entry that appeared after gameport first started Steam",
        )
        self.assertEqual(client.read_state(self.root)["d3dm_before"], ["steam.exe"])

    def test_signature_check(self) -> None:
        cached = os.path.join(self.root, "SteamSetup.exe")
        with open(cached, "wb") as handle:
            handle.write(INSTALLER)
        self.assertEqual(setup.check_signature(self.ctx, cached, self.data)["status"], "skipped")
        argv = [setup.OSSLSIGNCODE, "verify", "-ignore-crl", "-in", cached]
        self.host.add(
            argv, stdout="Signer's certificate:\n Subject: /C=US/O=Valve Corp./CN=Valve Corp.\n", times=1
        )
        self.assertEqual(setup.check_signature(self.ctx, cached, self.data)["status"], "verified")
        self.host.add(argv, rc=1, stdout="Signature verification: failed\n", times=1)
        self.assertEqual(setup.check_signature(self.ctx, cached, self.data)["status"], "warning")


class StartTest(SteamCase):
    def installed(self) -> None:
        self.install_to_sign_in(silent=True, accept_installer_eula=True)
        store_steam.stop(self.ctx, args())
        self.winlist(replace=True)

    def test_crash_loop_moves_down_the_ladder(self) -> None:
        self.installed()
        self.winlist(UPDATING)
        self.steam_spawn(rc=0, polls=50)
        original = store_steam_detect.observe

        def crashing(*a: Any, **k: Any) -> dict[str, Any]:
            if self.clock.now > 5100:
                self.write_log("webhelper.txt", "webhelper crashing too often, stopping restart\n")
            return original(*a, **k)

        with mock.patch.object(store_steam_detect, "observe", crashing):
            err = self.fail(store_steam.start)
        self.assertEqual((err.code, err.name), (102, "STORE_BOOTSTRAP_FAILED"))
        self.assertIn("crashed too often", err.message)
        self.assertIn("-cef-disable-gpu-compositing", err.message)
        self.assertEqual(err.data["next_rung"], 1)
        self.assertTrue(err.data["stopped"]["shutdown"], "the failed client is stopped")
        self.winlist(SIGN_IN.format(title="Sign in to Steam"), replace=True)
        self.steam_spawn()
        self.assertEqual(self.fail(store_steam.start).code, 18)
        last = [c for c in self.host.calls if c.get("spawn")][-1]
        self.assertEqual(last["argv"][2:], ["-cef-disable-gpu-compositing"])
        self.assertEqual(client.read_state(self.root)["worked"], 1)

    def test_crash_after_a_log_rotation_is_seen(self) -> None:
        self.installed()
        self.write_log("webhelper.txt", "webhelper crashing too often, stopping restart\n")
        self.winlist(UPDATING)
        self.steam_spawn(rc=0, polls=10**6)
        original = store_steam_detect.observe
        polls = []

        def rotating(*a: Any, **k: Any) -> dict[str, Any]:
            polls.append(1)
            path = self.steam("logs", "webhelper.txt")
            if len(polls) == 2:
                os.remove(path)
            if len(polls) == 3:
                self.write_log("webhelper.txt", "webhelper crashing too often, stopping restart\n")
            return original(*a, **k)

        with mock.patch.object(store_steam_detect, "observe", rotating):
            err = self.fail(store_steam.start)
        self.assertEqual((err.code, err.data["state"], len(polls)), (102, "crash-loop", 3))

    def test_no_sign_in_window_by_the_deadline(self) -> None:
        self.installed()
        self.winlist(UPDATING)
        self.steam_spawn(rc=0, polls=10**6)
        err = self.fail(store_steam.start)
        self.assertEqual(err.code, 102)
        self.assertIn("within 30 minutes", err.message)
        self.assertGreaterEqual(self.clock.now - 5000, store_steam.START_DEADLINE)

    def test_exhausted_ladder_starts_over(self) -> None:
        self.installed()
        saved = client.read_state(self.root)
        saved.update(worked=None, rung=3)
        client.write_state(self.ctx, saved)
        self.winlist(UPDATING)
        self.steam_spawn(rc=0, polls=10**6)
        err = self.fail(store_steam.start)
        self.assertIn("every rung of the retry ladder has been tried", err.message)
        self.assertEqual((err.data["next_rung"], err.data["exhausted"]), (0, True))

    def test_sign_in_must_be_steady(self) -> None:
        self.installed()
        self.winlist(SIGN_IN.format(title="Sign in to Steam"))
        self.steam_spawn()
        original = store_steam_detect.observe
        seen = []

        def relaunching(*a: Any, **k: Any) -> dict[str, Any]:
            if len(seen) < 3:
                self.write_log("webhelper.txt", "Startup - webhelper launched pid: 9 commandline: x\n")
            seen.append(self.clock.now)
            return original(*a, **k)

        with mock.patch.object(store_steam_detect, "observe", relaunching):
            self.assertEqual(self.fail(store_steam.start).code, 18)
        self.assertGreaterEqual(len(seen), 6, "each new webhelper launch restarts the 30 s")

    def test_localized_title_from_the_client(self) -> None:
        self.installed()
        folder = self.steam("steamui", "localization")
        os.makedirs(folder)
        with open(os.path.join(folder, "steamui_french-json.js"), "w", encoding="utf-8") as handle:
            handle.write('{"SignIn_Title":"Se connecter \\u00e0 Steam","Other":"x"}')
        self.winlist(SIGN_IN.format(title="Se connecter \u00e0 Steam"))
        self.steam_spawn()
        err = self.fail(store_steam.start)
        self.assertEqual((err.code, err.data["signin_window"]["title"]), (18, "Se connecter \u00e0 Steam"))

    def test_start_needs_an_installed_client(self) -> None:
        err = self.fail(store_steam.start)
        self.assertEqual((err.code, err.name), (93, "NOT_FOUND"))


class StatusStopRemoveTest(SteamCase):
    def setUp(self) -> None:
        super().setUp()
        self.install_to_sign_in(silent=True, accept_installer_eula=True)

    def test_status(self) -> None:
        self.assertEqual(self.fail(store_steam.status).code, 18)
        store_steam.stop(self.ctx, args())
        stopped = store_steam.status(self.ctx, args())
        self.assertEqual(
            (stopped["state"], stopped["running"], stopped["signed_in"]), ("stopped", False, False)
        )
        self.steam_spawn(rc=0, polls=10**6)
        store_steam.client.spawn_client(self.ctx, store_steam._record(self.ctx), [])
        self.winlist(MAIN, replace=True)
        self.write_log("connection_log.txt", "[2026-11-18] Connecting\r\n[2026-11-18] Logged On\r\n")
        result = store_steam.status(self.ctx, args())
        self.assertEqual(
            (result["state"], result["signed_in"], result["connection"]), ("signed-in", True, "Logged On")
        )

    def test_stop_shuts_steam_down_only_while_it_runs(self) -> None:
        result = store_steam.stop(self.ctx, args())
        self.assertEqual((result["was_running"], result["shutdown"], result["forced"]), (True, True, False))
        shutdown = [a for a in self.calls() if a[1:3] == [client.STEAM_WIN, "-shutdown"]]
        self.assertEqual(len(shutdown), 1)
        again = store_steam.stop(self.ctx, args())
        self.assertEqual((again["was_running"], again["shutdown"]), (False, False))
        self.assertEqual(len([a for a in self.calls() if a[1:3] == [client.STEAM_WIN, "-shutdown"]]), 1)

    def test_stop_falls_back_to_wineserver_k(self) -> None:
        self.host.add([self.wine, client.STEAM_WIN, "-shutdown"], rc=0, times=1)
        server = os.path.join(layout.engine_dir(self.root, GPTK_ENGINE), "wine", "bin", "wineserver")
        result = store_steam.stop(self.ctx, args())
        self.assertEqual((result["shutdown"], result["forced"]), (True, True))
        self.assertIn([server, "-k"], self.calls())
        self.assertFalse(store_steam.status(self.ctx, args())["running"])

    def test_a_server_that_survives_wineserver_k_is_timeout(self) -> None:
        server = os.path.join(layout.engine_dir(self.root, GPTK_ENGINE), "wine", "bin", "wineserver")
        self.host.add([server, "-k0"], rc=0)
        self.host.add([server, "-w"], delay=600.0)
        self.host.add([server, "-k"], rc=0)
        err = self.fail(store_steam.stop)
        self.assertEqual((err.code, err.name), (86, "TIMEOUT"))
        self.assertEqual(err.next_step_dict()["command"], "gameport store steam stop")

    def test_stop_without_a_client_sends_no_shutdown(self) -> None:
        prefix = os.path.realpath(layout.bottle_prefix(self.root, client.BOTTLE))
        self.host.alive.discard(prefix)
        result = store_steam.stop(self.ctx, args())
        self.assertEqual((result["was_running"], result["shutdown"]), (True, False))
        self.assertFalse([a for a in self.calls() if a[1:3] == [client.STEAM_WIN, "-shutdown"]])

    def test_remove_needs_confirmation(self) -> None:
        err = self.fail(store_steam.remove)
        self.assertEqual((err.code, err.name), (20, "NEEDS_CONFIRMATION"))
        self.assertTrue(os.path.isdir(layout.bottle_dir(self.root, client.BOTTLE)))
        result = store_steam.remove(self.ctx, args(confirm=["store-steam"]))
        self.assertTrue(result["removed"])
        self.assertFalse(os.path.exists(layout.bottle_dir(self.root, client.BOTTLE)))
        self.assertEqual(self.fail(store_steam.status).code, 93)


class CliTest(SteamCase):
    def run_cli(self, *argv: str) -> tuple[int, dict[str, Any]]:
        out = io.StringIO()
        environ = {**self.environ, "GAMEPORT_ROOT": self.root}
        code = cli.main(
            ["--json", *argv],
            environ=environ,
            stdin=io.StringIO(""),
            stdout=out,
            stderr=io.StringIO(),
            host_factory=lambda **kwargs: self.host,
            cwd=self.r.base,
        )
        return code, json.loads(out.getvalue())

    def test_dispatch_and_flags(self) -> None:
        code, envelope = self.run_cli("store", "steam", "install", "--silent")
        self.assertEqual((code, envelope["name"]), (25, "NEEDS_INSTALLER_EULA"))
        code, envelope = self.run_cli("store", "steam", "install", "--accept-installer-eula")
        self.assertEqual((code, envelope["name"]), (2, "USAGE"))
        code, envelope = self.run_cli("store", "steam", "status")
        self.assertEqual((code, envelope["next_step"]["command"]), (93, "gameport store steam install"))
        self.assertIn("`gameport store steam install`", envelope["next_step"]["text"])
        self.winlist(UPDATING, times=3)
        self.winlist(SIGN_IN.format(title="Sign in to Steam"))
        self.steam_spawn()
        code, envelope = self.run_cli("store", "steam", "install", "--silent", "--accept-installer-eula")
        self.assertEqual((code, envelope["name"]), (18, "NEEDS_STORE_SIGN_IN"))
        code, envelope = self.run_cli("store", "steam", "remove")
        self.assertEqual((code, envelope["name"]), (20, "NEEDS_CONFIRMATION"))
        code, envelope = self.run_cli("store", "steam", "remove", "--confirm", "store-steam")
        self.assertEqual((code, envelope["data"]["removed"]), (0, True))

    def test_silent_install_puts_the_eula_into_licenses_json(self) -> None:
        self.winlist(UPDATING, times=3)
        self.winlist(SIGN_IN.format(title="Sign in to Steam"))
        self.steam_spawn()
        code, _ = self.run_cli("store", "steam", "install", "--silent", "--accept-installer-eula")
        self.assertEqual(code, 18)
        with open(layout.licenses_json(self.root), encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["schema"], gptk_license.SCHEMA)
        self.assertEqual(
            [(a["kind"], a["installer"], a["installer_sha256"], a["via"]) for a in saved["acceptances"]],
            [("installer-eula", "SteamSetup.exe", hashlib.sha256(INSTALLER).hexdigest(), "flag")],
        )
