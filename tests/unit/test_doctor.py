"""`gameport doctor`: every check in dependency order, the first failing check's exit code, --strict, --game,
information-only warnings, and nothing written.

FakeMac answers the host probes with the texts captured on the target Mac (macOS 27.3 26C5035r, Apple M6,
32 GB; tests/unit/test_system.py, spike-notes) and plays a stateful Homebrew 7.0.14 (spike-09; `brew list
--versions` rc 1 when a formula is not installed, as test_brew captured). System files live in temporary
folders.
"""

from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import sys
import types
import unittest
from typing import Any
from unittest import mock

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_dir, make_roots, tree_snapshot
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, World
from tests.unit.test_brew import INFO
from tests.unit.test_gptk import DMG_NAME, build_dmg
from tests.unit.test_runtime import DF_OUTPUT, diskutil_info
from tests.unit.test_system import CLANG_VERSION, CLT_RECEIPT, PRIVACY, rosetta_scenarios, sw_vers

from gameport import (
    brew,
    cli,
    crossover,
    doctor,
    doctor_host,
    doctor_items,
    doctor_parts,
    engine,
    gptk_license,
    layout,
    system,
)
from gameport import state as state_mod
from gameport.checks import Check
from gameport.state import State

MEMORY_32_GB = "34359738368\n"


def executable(path: str, text: str = "#!/bin/sh\n") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, 0o755)
    return path


# What `brew install winetricks` added on the target Mac (.evidence/tierb/01-setup-first/brew-after.txt).
PULLED_IN = {"winetricks": {"cabextract": "1.12", "p7zip": "17.06"}}


class FakeMac:
    """A Mac set up as the target Mac is: system files in temporary folders, captured probe answers and a
    Homebrew whose installed formulae, pins and dependents persist across the hosts of one test (a brew
    subcommand named in `refused` fails with rc 1)."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.dev = make_dir(test, "clt")
        for tool in ("python3", "clang", "nm"):
            executable(os.path.join(self.dev, "usr", "bin", tool))
        files = make_dir(test, "system")
        self.rosetta_runtime = executable(os.path.join(files, "libRosettaRuntime"))
        self.brew = executable(os.path.join(files, "opt", "homebrew", "bin", "brew"))
        self.installed: dict[str, str] = {}
        self.pinned: set[str] = set()
        self.dependents: dict[str, list[str]] = {}
        self.refused: set[str] = set()
        for patcher in (
            mock.patch.object(system, "ROSETTA_RUNTIME", self.rosetta_runtime),
            mock.patch.object(system, "GAME_TEST_TOOL", os.path.join(files, "no-game-test-tool")),
            mock.patch.object(brew, "BREW", self.brew),
        ):
            patcher.start()
            test.addCleanup(patcher.stop)

    def without_rosetta(self) -> None:
        os.remove(self.rosetta_runtime)

    def without_homebrew(self) -> None:
        os.remove(self.brew)

    def scenarios(self, *, rosetta: bool = True, memory: str = MEMORY_32_GB) -> list[dict[str, Any]]:
        return [
            *sw_vers(),
            {"argv_prefix": [system.UNAME, "-m"], "stdout": "arm64\n"},
            {"argv_prefix": [system.ID, "-u"], "stdout": "501\n"},
            {"argv_prefix": [system.SYSCTL, "-n", "hw.memsize"], "stdout": memory},
            {"argv_prefix": [system.LAUNCHCTL, "managername"], "stdout": "Aqua\n"},
            {"argv_prefix": [state_mod.DF, "-P"], "stdout": DF_OUTPUT},
            {"argv_prefix": [state_mod.DISKUTIL, "info", "-plist"], "stdout": diskutil_info()},
            {"argv_prefix": [system.XCODE_SELECT, "-p"], "stdout": self.dev + "\n"},
            {"argv_prefix": [system.PKGUTIL, "--pkg-info=" + system.CLT_RECEIPT], "stdout": CLT_RECEIPT},
            {
                "argv_prefix": [os.path.join(self.dev, "usr", "bin", "python3"), "--version"],
                "stdout": "Python 3.9.6\n",
            },
            {
                "argv_prefix": [os.path.join(self.dev, "usr", "bin", "clang"), "--version"],
                "stdout": CLANG_VERSION,
            },
            *rosetta_scenarios(rosetta),
            {"argv_prefix": [system.OSASCRIPT, "-l", "JavaScript", "-e"], "stdout": PRIVACY},
        ]

    def answer(self, argv: list[str]) -> tuple[int, bytes, bytes, bool] | None:
        """Homebrew's answers, kept consistent with what earlier commands installed or pinned."""
        if not argv or argv[0] != self.brew:
            return None
        args, name = argv[1:], argv[-1]
        out = ""
        if args[:1] and args[0] in self.refused:
            return 1, b"", f"Error: brew {args[0]} {name} failed\n".encode(), False
        if args == ["--version"]:
            out = "Homebrew 7.0.14\n"
        elif args[:2] == ["list", "--versions"]:
            if name not in self.installed:
                return 1, b"", b"", False
            out = f"{name} {self.installed[name]}\n"
        elif args == ["list", "--pinned"]:
            out = "".join(f"{f}\n" for f in sorted(self.pinned))
        elif args[:2] == ["info", "--json=v2"]:
            out = INFO
        elif args == ["list", "--formula"]:
            out = "".join(f"{f}\n" for f in sorted(self.installed))
        elif args[:2] == ["install", "--formula"]:
            for dependency, version in PULLED_IN.get(name, {}).items():
                self.installed.setdefault(dependency, version)
            self.installed[name] = "20260125"
        elif args[:1] in (["pin"], ["unpin"]):
            (self.pinned.add if args[0] == "pin" else self.pinned.discard)(name)
        elif args[:2] == ["uses", "--installed"]:
            users = {f for f, deps in PULLED_IN.items() if name in deps and f in self.installed}
            out = "".join(f"{d}\n" for d in sorted(users | set(self.dependents.get(name, []))))
        elif args[:2] == ["uninstall", "--formula"]:
            self.installed.pop(name, None)
        else:
            raise AssertionError(f"FakeMac: unexpected brew command {argv!r}")
        return 0, out.encode(), b"", False


class MacHost(FakeHost):
    """FakeHost plus FakeMac's Homebrew; a scenario still wins."""

    def __init__(self, scenarios: list | None = None, *, mac: FakeMac | None = None, **kwargs: Any) -> None:
        super().__init__(scenarios, **kwargs)
        self.mac = mac

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        matched = any(
            s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios
        )
        answer = None if matched or self.mac is None else self.mac.answer(argv)
        if answer is None:
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        return answer


def fake_module(test: unittest.TestCase, name: str, **functions: Any) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in functions.items():
        setattr(module, key, value)
    patcher = mock.patch.dict(sys.modules, {name: module})
    patcher.start()
    test.addCleanup(patcher.stop)
    return module


class DoctorCase(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.mac = FakeMac(self)
        self.scenarios = self.mac.scenarios()
        self.env = {"HOME": self.r.home, "GAMEPORT_ROOT": self.r.root, "LANG": "en_US.UTF-8"}
        self.hosts: list[MacHost] = []
        self.built: list[str] = []
        fake_module(
            self, "gameport.helpers", helper_path=lambda root, name: name if name in self.built else None
        )
        fake_module(
            self, "gameport.launcher", verify=lambda ctx, game_id: [Check("signature", "ok", "valid")]
        )
        fake_module(self, "gameport.recipe", load=lambda root, game_id: {"provisional": None})
        patcher = mock.patch.object(crossover, "SYSTEM_APPLICATIONS", make_dir(self, "applications"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def factory(self, **kwargs: Any) -> MacHost:
        host = MacHost(self.scenarios, mac=self.mac, **kwargs)
        self.hosts.append(host)
        return host

    def run_cli(self, *argv: str) -> tuple[int, dict]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            ["--json", *argv],
            environ=self.env,
            stdin=io.StringIO(),
            stdout=out,
            stderr=err,
            host_factory=self.factory,
        )
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["code"], code, err.getvalue())
        return code, envelope

    def state(self) -> State:
        return State(self.r.root, FakeHost(root=self.r.root, home=self.r.home), home=self.r.home)

    def checks(self, envelope: dict) -> dict[str, dict]:
        return {item["id"]: item for item in envelope["data"]["checks"]}


class OrderAndExitTest(DoctorCase):
    def test_not_set_up_yet_and_nothing_written(self) -> None:
        before = tree_snapshot(self.r.base)
        code, env = self.run_cli("doctor")
        self.assertEqual((code, env["name"], env["data"]["first_failure"]), (93, "NOT_FOUND", "root.layout"))
        self.assertEqual(env["next_step"]["command"], "./setup")
        ids = [item["id"] for item in env["data"]["checks"]]
        head = ["host.macos", "host.arch", "host.user", "host.memory", "host.session", "host.disk", "root.fs"]
        self.assertEqual(ids[: len(head) + 1], [*head, "root.layout"])
        for later in (
            "clt",
            "python",
            "clang",
            "rosetta",
            "host.upgrade",
            "homebrew",
            "winetricks",
            "privacy",
        ):
            self.assertIn(later, ids)
        self.assertLess(ids.index("rosetta"), ids.index("runtime"))
        self.assertEqual(tree_snapshot(self.r.base), before, "doctor changes nothing")
        self.assertFalse([c for h in self.hosts for c in h.planned], "no change was even planned")

    def test_first_failing_check_in_dependency_order(self) -> None:
        self.state().ensure_layout()
        self.mac.without_rosetta()
        self.scenarios = self.mac.scenarios(rosetta=False)
        code, env = self.run_cli("doctor")
        self.assertEqual(
            (code, env["name"], env["data"]["first_failure"]), (12, "NEEDS_ROSETTA_LICENSE", "rosetta")
        )
        found = self.checks(env)
        self.assertEqual((found["root.layout"]["status"], found["clt"]["status"]), ("ok", "ok"))
        self.assertEqual((found["runtime"]["status"], found["runtime"]["name"]), ("fail", "NOT_FOUND"))
        self.assertEqual(env["next_step"]["command"], "./setup")
        self.assertIn("rosetta", env["message"])

    def test_strict_fails_on_the_first_named_warning(self) -> None:
        self.scenarios = self.mac.scenarios(memory=str(8 * 1024**3) + "\n")
        code, env = self.run_cli("doctor")
        self.assertEqual((code, env["data"]["first_failure"]), (93, "root.layout"))
        self.assertEqual(self.checks(env)["host.memory"]["status"], "warn")
        code, env = self.run_cli("doctor", "--strict")
        self.assertEqual(
            (code, env["name"], env["data"]["first_failure"]), (40, "HOST_UNSUPPORTED", "host.memory")
        )

    def test_exit_codes_from_the_collected_checks(self) -> None:
        canned = [
            system.make_check("host.macos", "ok", version="27.3"),
            system.make_check("host.memory", "warn", name="HOST_UNSUPPORTED", message="8 GB"),
            doctor_host.info_warning("repo.path", "spaces", {"text": "move it"}),
            system.make_check("runtime", "fail", name="NOT_FOUND", message="no runtime"),
        ]
        args = types.SimpleNamespace(deep=False, strict=False, game=None)
        ctx = types.SimpleNamespace(ui=types.SimpleNamespace(out=lambda text: None))
        with mock.patch.object(doctor, "collect", return_value=canned):
            with self.assertRaises(Exception) as caught:
                doctor.run(ctx, args)
            self.assertEqual((caught.exception.code, caught.exception.data["first_failure"]), (93, "runtime"))
            args.strict = True
            with self.assertRaises(Exception) as caught:
                doctor.run(ctx, args)
            self.assertEqual(caught.exception.code, 40)
        info_only = [canned[0], canned[2], system.make_check("privacy", "ok")]
        with mock.patch.object(doctor, "collect", return_value=info_only):
            result = doctor.run(ctx, args)
        self.assertEqual((result["first_failure"], result["summary"]["warn"]), (None, 1))

    def test_a_group_that_cannot_run_is_one_failing_check(self) -> None:
        self.state().ensure_layout()
        with open(self.state().path("config.json"), "w", encoding="utf-8") as handle:
            handle.write("[not an object")
        code, env = self.run_cli("doctor")
        found = self.checks(env)
        self.assertEqual(
            (found["root.layout"]["status"], found["root.layout"]["name"]), ("fail", "STATE_INVALID")
        )
        self.assertEqual((found["homebrew"]["status"], found["homebrew"]["name"]), ("fail", "STATE_INVALID"))
        self.assertEqual((code, env["data"]["first_failure"]), (90, "root.layout"))


class HostChecksTest(DoctorCase):
    def test_root_unsuitable(self) -> None:
        self.state().ensure_layout()
        info = diskutil_info().replace("<string>apfs</string>", "<string>smbfs</string>")
        self.scenarios.insert(0, {"argv_prefix": [state_mod.DISKUTIL, "info", "-plist"], "stdout": info})
        code, env = self.run_cli("doctor")
        self.assertEqual((code, env["data"]["first_failure"]), (45, "root.fs"))

    def test_repo_path_with_spaces_is_information_only(self) -> None:
        ctx = types.SimpleNamespace(repo=os.path.join(self.r.base, "my games", "gameport"), home=self.r.home)
        item = doctor_host._repo_path(ctx)
        self.assertEqual((item["status"], item["name"]), ("warn", None))
        self.assertTrue(item["next_step"]["text"])
        self.assertIsNone(doctor.first_failure([item], strict=True))
        plain = doctor_host._repo_path(types.SimpleNamespace(repo="/opt/gameport", home=self.r.home))
        self.assertEqual(plain["status"], "ok")

    def test_homebrew_and_winetricks_drift(self) -> None:
        state = self.state()
        state.ensure_layout()
        code, env = self.run_cli("doctor")
        found = self.checks(env)
        self.assertEqual((found["homebrew"]["status"], found["homebrew"]["version"]), ("ok", "7.0.14"))
        self.assertEqual(
            (found["winetricks"]["status"], found["winetricks"]["name"]), ("fail", "HOMEBREW_FAILED")
        )
        state.manifest().add_entry(
            {"id": "brew:winetricks", "kind": "brew-formula", "owned": True, "version": "20260125"}
        )
        self.mac.installed["winetricks"] = "20260125"
        self.assertEqual(self.checks(self.run_cli("doctor")[1])["winetricks"]["status"], "ok")
        self.mac.installed["winetricks"] = "20270101"
        self.assertEqual(self.checks(self.run_cli("doctor")[1])["winetricks"]["status"], "warn")

    def test_no_homebrew_opt_out_makes_winetricks_a_warning(self) -> None:
        state = self.state()
        state.ensure_layout()
        state.update_config(no_homebrew=True)
        self.mac.without_homebrew()
        found = self.checks(self.run_cli("doctor")[1])
        self.assertEqual(found["homebrew"]["status"], "skip")
        self.assertEqual(
            (found["winetricks"]["status"], found["winetricks"]["name"]), ("warn", "HOMEBREW_FAILED")
        )
        self.assertIn("./setup --with-homebrew", json.dumps(found["winetricks"]["next_step"]))

    def test_a_macos_upgrade_that_removed_rosetta(self) -> None:
        state = self.state()
        state.ensure_layout()
        record = {"schema": 1, "macos": "27.2", "build": "26C1000", "beta": False, "rosetta": True}
        state.host.write_json(layout.host_json(self.r.root), record)
        self.mac.without_rosetta()
        self.scenarios = self.mac.scenarios(rosetta=False)
        found = self.checks(self.run_cli("doctor")[1])
        self.assertEqual(
            (found["host.upgrade"]["status"], found["host.upgrade"]["name"]),
            ("fail", "NEEDS_ROSETTA_LICENSE"),
        )
        self.assertIn("26C1000", found["host.upgrade"]["message"])


class PartsTest(DoctorCase):
    def scope(self, ctx: Any, **kwargs: Any) -> doctor.Scope:
        return doctor.Scope(ctx, **kwargs)

    def test_component_checks_become_one_named_check(self) -> None:
        items = [
            Check("present", "ok", "installed"),
            Check("quarantine", "warn", "2 entries", repair="clear"),
        ]
        warned = doctor_parts.summarise("runtime.x", "runtime", items)
        self.assertEqual((warned["status"], warned["name"]), ("warn", "QUARANTINE_BLOCKED"))
        self.assertEqual(warned["next_step"]["command"], "gameport setup --repair")
        self.assertEqual([c["id"] for c in warned["checks"]], ["present", "quarantine"])
        failed = doctor_parts.summarise(
            "runtime.x",
            "runtime",
            [*items, Check("files", "fail", "1 difference", "COPY_VERIFY_FAILED", ["changed a"])],
            steps={"COPY_VERIFY_FAILED": {"command": "gameport runtime verify x --repair"}},
        )
        self.assertEqual(
            (failed["status"], failed["name"], failed["evidence"]),
            ("fail", "COPY_VERIFY_FAILED", ["changed a"]),
        )
        self.assertEqual(failed["next_step"]["command"], "gameport runtime verify x --repair")
        selftest = doctor_parts.summarise("engine.e", "engine", [Check("selftest", "warn", "none yet")])
        self.assertEqual(selftest["name"], "SELFTEST_FAILED")

    def test_gptk_absent_is_13_and_a_warning_after_no_gptk(self) -> None:
        world = World(self)
        shutil.rmtree(layout.gptk_root(world.root))
        scope = self.scope(world.ctx)
        absent = doctor_parts.gptk_builds(scope)[0]
        self.assertEqual(
            (absent["id"], absent["status"], absent["name"]), ("gptk", "fail", "NEEDS_GPTK_IMAGE")
        )
        self.assertIn("Apple Account", absent["note"])
        self.assertTrue(absent["next_step"]["url"].startswith("https://developer.apple.com/"))
        world.state.update_config(no_gptk=True)
        self.assertEqual(doctor_parts.gptk_builds(self.scope(world.ctx))[0]["status"], "warn")

    def test_no_default_after_a_passed_selftest_names_the_proven_engine(self) -> None:
        world = World(self)
        world.state.update_config(default_engine=None)
        unproven = [c for c in doctor_parts.engines(self.scope(world.ctx)) if c["id"] == "engine.default"][0]
        self.assertIn("no engine has passed its self-test", unproven["message"])
        runtime_id = layout.split_engine_id(NONE_ENGINE)[0]
        record = {"schema": engine.ENGINE_SCHEMA, "id": NONE_ENGINE, "runtime": runtime_id, "gptk": None,
                  "selftest": {"status": engine.UNPROVEN, "last": None}}  # fmt: skip
        with open(layout.engine_json(world.root, NONE_ENGINE), "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        engine.mark_selftest(world.state, NONE_ENGINE, "pass")
        found = [c for c in doctor_parts.engines(self.scope(world.ctx)) if c["id"] == "engine.default"][0]
        self.assertEqual((found["status"], found["name"]), ("warn", "SELFTEST_FAILED"))
        self.assertIn("no default engine is chosen yet", found["message"])
        self.assertIn(NONE_ENGINE, found["message"])
        self.assertEqual(found["next_step"]["command"], "./setup")

    def test_an_image_waiting_in_downloads_needs_its_licence_then_the_import(self) -> None:
        world = World(self)
        shutil.rmtree(layout.gptk_root(world.root))
        image = build_dmg(os.path.join(world.home, "Downloads", DMG_NAME))
        waiting = doctor_parts.gptk_builds(self.scope(world.ctx))[0]
        self.assertEqual((waiting["status"], waiting["name"]), ("fail", "NEEDS_GPTK_LICENSE"))
        self.assertEqual(waiting["next_step"]["command"], f"gameport gptk import {shlex.quote(image)}")
        self.assertIn("not imported yet", waiting["message"])
        accepted = {"acceptances": [{"license_sha256": gptk_license.image_license_sha256(image)}]}
        world.state.host.write_json(layout.licenses_json(world.root), accepted)
        pending = doctor_parts.gptk_builds(self.scope(world.ctx))[0]
        self.assertEqual((pending["status"], pending["name"]), ("fail", "PENDING"))
        self.assertEqual(pending["next_step"]["command"], f"gameport gptk import {shlex.quote(image)}")

    def test_helpers_and_the_launcher_binary(self) -> None:
        world = World(self)
        found = {c["id"]: c for c in doctor_parts.helpers(self.scope(world.ctx))}
        self.assertEqual((found["helpers"]["status"], found["helpers"]["name"]), ("fail", "SELFTEST_FAILED"))
        self.assertIn("gp-winlist", found["helpers"]["message"])
        self.assertEqual(found["launcher-binary"]["name"], "LAUNCHER_FAILED")
        self.built.extend(doctor_parts.peers.HELPERS)
        executable(doctor_parts.peers.launcher_binary_path(world.root))
        found = {c["id"]: c for c in doctor_parts.helpers(self.scope(world.ctx))}
        self.assertEqual((found["helpers"]["status"], found["launcher-binary"]["status"]), ("ok", "ok"))

    def test_bottles(self) -> None:
        world = World(self)
        world.bottle("demo")
        world.ctx.home = world.home
        check = doctor_items.bottles(self.scope(world.ctx))[0]
        self.assertEqual((check["id"], check["status"], check["version"]), ("bottles.demo", "ok", "game"))
        world.run("demo")
        busy = doctor_items.bottles(self.scope(world.ctx))[0]
        self.assertEqual((busy["status"], busy["name"]), ("warn", "BOTTLE_BUSY"))
        self.assertEqual(busy["next_step"]["command"], "gameport game stop demo")
        os.symlink(world.home, world.prefix("demo", "drive_c", "escape"))
        leaking = doctor_items.bottles(self.scope(world.ctx))[0]
        self.assertEqual((leaking["status"], leaking["name"]), ("fail", "WINE_FAILED"))
        self.assertTrue(any("escape" in line for line in leaking["evidence"]))
        os.makedirs(layout.bottle_dir(world.root, "stray"))
        stray = {c["id"]: c for c in doctor_items.bottles(self.scope(world.ctx))}["bottles.stray"]
        self.assertEqual((stray["status"], stray["name"]), ("fail", "STATE_INVALID"))

    def test_launchers_use_the_launcher_module(self) -> None:
        world = World(self)
        world.ctx.home = world.home
        entry = {
            "id": "launcher:demo",
            "kind": "app-bundle",
            "owned": True,
            "path": os.path.join(world.home, "Demo.app"),
        }
        world.state.manifest().add_entry(entry)
        self.assertEqual(doctor_items.launchers(self.scope(world.ctx))[0]["status"], "ok")
        broken = [Check("signature", "fail", "invalid signature", "LAUNCHER_FAILED")]
        fake_module(self, "gameport.launcher", verify=lambda ctx, game_id: broken)
        check = doctor_items.launchers(self.scope(world.ctx))[0]
        self.assertEqual(
            (check["id"], check["status"], check["name"]), ("launchers.demo", "fail", "LAUNCHER_FAILED")
        )
        self.assertEqual(check["next_step"]["command"], "gameport game launcher demo rebuild")

    def test_a_launcher_whose_tool_is_gone_gets_setup_as_its_next_step(self) -> None:
        """DOC-03: a moved or deleted checkout leaves the root's pointer behind; ./setup in the gameport
        folder writes it again, so that is the next step, not the game list of 93's table text."""
        world = World(self)
        world.ctx.home = world.home
        app = os.path.join(world.home, "Demo.app")
        entry = {"id": "launcher:demo", "kind": "app-bundle", "owned": True, "path": app}
        world.state.manifest().add_entry(entry)
        gone = Check("tool", "fail", "it runs a checkout that is missing", "NOT_FOUND", repair="setup")
        fake_module(self, "gameport.launcher", verify=lambda ctx, game_id: [Check("plist", "ok", "ok"), gone])
        check = doctor_items.launchers(self.scope(world.ctx))[0]
        self.assertEqual((check["status"], check["name"]), ("fail", "NOT_FOUND"))
        self.assertEqual(check["next_step"]["command"], "./setup")
        self.assertIn("gameport folder", check["next_step"]["text"])

    def test_games_on_a_provisional_backend_after_a_gptk_import(self) -> None:
        world = World(self)
        shutil.rmtree(layout.gptk_root(world.root))
        os.makedirs(layout.game_dir(world.root, "demo"))
        self.assertEqual(doctor_items.games(self.scope(world.ctx)), [], "nothing to say before an import")
        world.state.host.write_json(layout.gptk_import_json(world.root, "4.0b3-1-1"), {"files": {}})
        fake_module(self, "gameport.recipe", load=lambda root, game_id: {"provisional": "gptk-absent"})
        check = doctor_items.games(self.scope(world.ctx))[0]
        self.assertEqual((check["id"], check["status"], check["name"]), ("games.demo", "warn", None))
        self.assertEqual(check["next_step"]["command"], "gameport game set demo engine=default")
        self.assertIsNone(doctor.first_failure([check], strict=True), "information only")

    def test_a_game_already_moved_to_a_gptk_engine_is_not_called_provisional(self) -> None:
        world = World(self)
        world.state.host.write_json(layout.gptk_import_json(world.root, "4.0b3-1-1"), {"files": {}})
        fake_module(self, "gameport.recipe", load=lambda root, game_id: {"provisional": "gptk-absent"})
        for engine_id, status in ((GPTK_ENGINE, "ok"), (NONE_ENGINE, "warn")):
            with self.subTest(engine=engine_id):
                shutil.rmtree(layout.bottles_dir(world.root), ignore_errors=True)
                world.bottle("demo", engine_id=engine_id)
                os.makedirs(layout.game_dir(world.root, "demo"), exist_ok=True)
                check = doctor_items.games(self.scope(world.ctx))[0]
                self.assertEqual((check["id"], check["status"]), ("games.demo", status))

    def test_crossover_is_information_only(self) -> None:
        from tests.unit.test_crossover import make_app

        world = World(self)
        world.ctx.home = world.home
        self.assertEqual(doctor_items.crossover(self.scope(world.ctx))[0]["status"], "skip")
        app = make_app(os.path.join(world.home, "Applications"))
        world.host.xattrs[app] = {"com.apple.quarantine": "0083;6afddf3c;;"}
        check = doctor_items.crossover(self.scope(world.ctx))[0]
        self.assertEqual((check["status"], check["name"], check["quarantined"]), ("warn", None, True))
        self.assertEqual(
            (check["version"], check["d3dmetal_version"], check["used_by_default"]), ("26.3.0", "3.0", False)
        )
        self.assertEqual(check["signature"], "not checked", "codesign runs only with --deep")
        self.assertIsNone(doctor.first_failure([check], strict=True))

    def test_game_scope(self) -> None:
        world = World(self)
        world.bottle("demo")
        world.bottle("other", engine_id=NONE_ENGINE)
        world.ctx.home = world.home
        scope = self.scope(world.ctx, game="demo")
        self.assertEqual((scope.bottle, scope.engine), ("demo", GPTK_ENGINE))
        self.assertEqual([c["id"] for c in doctor_items.bottles(scope)], ["bottles.demo"])
        self.assertEqual(
            [c["id"] for c in doctor_parts.engines(scope)],
            [f"engine.{GPTK_ENGINE}", f"gstreamer.{GPTK_ENGINE}"],
        )
        with self.assertRaises(Exception) as caught:
            self.scope(world.ctx, game="nobody")
        self.assertEqual(caught.exception.code, 93)


if __name__ == "__main__":
    unittest.main()
