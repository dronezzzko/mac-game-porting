"""gameport.system: the host checks for doctor and setup, on FakeHost with a temporary system root.

Command outputs are the ones captured on the target Mac (macOS 27.3, 26C5035r) or quoted in FACTS.md; the
system root keeps file probes such as Rosetta's runtime file away from the real Mac's files.
"""

from __future__ import annotations

import json
import os
import re
import unittest

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_dir, make_roots

from gameport import errors, system
from gameport.errors import GameportError

CLT = "/Library/Developer/CommandLineTools"
CLT_RECEIPT = (
    "package-id: com.apple.pkg.CLTools_Executables\nversion: 27.2.0.0.1792721180\nvolume: /\nlocation: /\n"
    "install-time: 1794507592\n"
)
ROSETTA_RECEIPT = (
    "package-id: com.apple.pkg.RosettaUpdateAuto\nversion: 1.0.0.0.1793430928\nvolume: /\nlocation: /\n"
    "install-time: 1794675627\n"
)
NO_ROSETTA_RECEIPT = "No receipt for 'com.apple.pkg.RosettaUpdateAuto' found at '/'.\n"
BAD_CPU = "arch: posix_spawnp: /usr/bin/true: Bad CPU type in executable\n"
CLANG_VERSION = (
    "Apple clang version 21.0.0 (clang-2100.4.1.1)\nTarget: arm64-apple-darwin27.3.0\nThread model: posix\n"
    "InstalledDir: /Library/Developer/CommandLineTools/usr/bin\n"
)
GAME_TEST_STATUS = "Configured: disabled\nActive:     Game Test Mode inactive\n"
PRIVACY = '{"screen":false,"listen":true,"mic":"0"}\n'
SHIM_TEXT = "xcrun: error: missing DEVELOPER_DIR path: /nonexistent\n"


class SysrootCase(unittest.TestCase):
    """A FakeHost whose system root is a temporary folder: scenarios name plain system paths."""

    def setUp(self) -> None:
        self.r = make_roots(self)
        self.sys = make_dir(self, "sysroot")

    def host(self, *scenarios: dict, environ: dict | None = None) -> FakeHost:
        prefixed = []
        for scenario in scenarios:
            argv = list(scenario["argv_prefix"])
            prefixed.append({**scenario, "argv_prefix": [self.sys + argv[0], *argv[1:]]})
        env = {"HOME": self.r.home, **(environ or {})}
        return FakeHost(prefixed, root=self.r.root, home=self.r.home, environ=env, sysroot=self.sys)

    def put(self, path: str, text: str = "#!/bin/sh\n", mode: int = 0o755) -> str:
        full = self.sys + path
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(full, mode)
        return full

    def called(self, host: FakeHost, tool: str) -> bool:
        return any(argv[0] == self.sys + tool or self.sys + tool in argv for argv in host.commands())

    def assert_raises_code(self, check: dict, code: int, **kwargs: bool) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            system.require(check, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


def sw_vers(version: str = "27.3", build: str = "26C5035r") -> list[dict]:
    return [
        {"argv_prefix": [system.SW_VERS, "--productVersion"], "stdout": version + "\n"},
        {"argv_prefix": [system.SW_VERS, "--buildVersion"], "stdout": build + "\n"},
    ]


def clt_present() -> list[dict]:
    return [
        {"argv_prefix": [system.XCODE_SELECT, "-p"], "stdout": CLT + "\n"},
        {
            "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.CLTools_Executables"],
            "stdout": CLT_RECEIPT,
        },
    ]


def rosetta_scenarios(installed: bool) -> list[dict]:
    if installed:
        return [
            {"argv_prefix": [system.ARCH, "-x86_64"]},
            {
                "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.RosettaUpdateAuto"],
                "stdout": ROSETTA_RECEIPT,
            },
        ]
    return [
        {"argv_prefix": [system.ARCH, "-x86_64"], "rc": 1, "stderr": BAD_CPU},
        {
            "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.RosettaUpdateAuto"],
            "rc": 1,
            "stderr": NO_ROSETTA_RECEIPT,
        },
    ]


class MacosTest(SysrootCase):
    def test_version_build_and_no_beta(self) -> None:
        check = system.macos(self.host(*sw_vers()))
        self.assertEqual((check["status"], check["version"], check["build"]), ("ok", "27.3", "26C5035r"))
        self.assertFalse(check["beta"])
        self.assertNotIn("game_test_mode", check)

    def test_beta_shows_game_test_mode(self) -> None:
        self.put(system.GAME_TEST_TOOL)
        host = self.host(
            *sw_vers(), {"argv_prefix": [system.GAME_TEST_TOOL, "status"], "stdout": GAME_TEST_STATUS}
        )
        check = system.macos(host)
        self.assertEqual(check["status"], "ok")
        self.assertTrue(check["beta"])
        self.assertEqual(check["game_test_mode"], ["Configured: disabled", "Active: Game Test Mode inactive"])

    def test_older_than_15_is_host_unsupported(self) -> None:
        check = system.macos(self.host(*sw_vers("14.6", "23G93")))
        self.assertEqual((check["status"], check["name"]), ("fail", "HOST_UNSUPPORTED"))
        self.assert_raises_code(check, 40)
        self.assertEqual(system.macos(self.host(*sw_vers("15.0", "24A335")))["status"], "ok")

    def test_28_warns_that_rosetta_is_for_games_only(self) -> None:
        check = system.macos(self.host(*sw_vers("28.0", "27A100")))
        self.assertEqual(check["status"], "warn")
        self.assertIn("only for certain older games", check["message"])
        self.assertEqual(system.require(check), check)
        self.assert_raises_code(check, 40, warn=True)

    def test_unreadable_version_fails(self) -> None:
        host = self.host({"argv_prefix": [system.SW_VERS], "rc": 1})
        self.assertEqual(system.macos(host)["status"], "fail")

    def test_parse_version(self) -> None:
        self.assertEqual(system.parse_version("27.3"), (27, 3))
        self.assertEqual(system.parse_version("15"), (15, 0))
        self.assertEqual(system.parse_version("26.0.1"), (26, 0, 1))
        self.assertIsNone(system.parse_version("macOS"))
        self.assertIsNone(system.parse_version(None))


class HostTest(SysrootCase):
    def test_arch_must_be_arm64(self) -> None:
        ok = system.arch(self.host({"argv_prefix": [system.UNAME, "-m"], "stdout": "arm64\n"}))
        self.assertEqual((ok["status"], ok["version"]), ("ok", "arm64"))
        intel = system.arch(self.host({"argv_prefix": [system.UNAME, "-m"], "stdout": "x86_64\n"}))
        self.assertEqual(intel["status"], "fail")
        self.assertIn("Apple silicon", intel["message"])
        self.assert_raises_code(intel, 40)

    def test_root_is_refused(self) -> None:
        root = system.account(self.host({"argv_prefix": [system.ID, "-u"], "stdout": "0\n"}))
        self.assertEqual((root["status"], root["name"]), ("fail", "HOST_UNSUPPORTED"))
        self.assert_raises_code(root, 40)
        user = system.account(self.host({"argv_prefix": [system.ID, "-u"], "stdout": "501\n"}))
        self.assertEqual((user["status"], user["uid"]), ("ok", 501))

    def test_memory_below_16_gb_warns(self) -> None:
        big = system.memory(
            self.host({"argv_prefix": [system.SYSCTL, "-n", "hw.memsize"], "stdout": "34359738368\n"})
        )
        self.assertEqual((big["status"], big["version"]), ("ok", "32 GB"))
        small = system.memory(self.host({"argv_prefix": [system.SYSCTL], "stdout": str(8 * 1024**3) + "\n"}))
        self.assertEqual((small["status"], small["version"]), ("warn", "8 GB"))
        self.assertIn("16 GB", small["message"])
        unknown = system.memory(self.host({"argv_prefix": [system.SYSCTL], "rc": 1}))
        self.assertEqual(unknown["status"], "skip")

    def test_desktop_session(self) -> None:
        aqua = system.session(
            self.host({"argv_prefix": [system.LAUNCHCTL, "managername"], "stdout": "Aqua\n"})
        )
        self.assertEqual((aqua["status"], aqua["version"]), ("ok", "Aqua"))
        other = system.session(self.host({"argv_prefix": [system.LAUNCHCTL], "stdout": "ssh-test\n"}))
        self.assertEqual((other["status"], other["name"]), ("warn", "NEEDS_GUI_SESSION"))
        self.assertEqual(system.require(other), other)
        error = self.assert_raises_code(other, 26, warn=True)
        self.assertIn("not over SSH", error.next_step_dict()["text"])

    def test_disk_space(self) -> None:
        host = self.host()
        ok = system.disk(host, self.r.root, 1)
        self.assertEqual(ok["status"], "ok")
        short = system.disk(host, os.path.join(self.r.root, "not", "yet"), 1 << 62)
        self.assertEqual((short["status"], short["name"]), ("fail", "DISK_SPACE"))
        self.assertIn("are needed", short["message"])
        self.assert_raises_code(short, 44)


class CommandLineToolsTest(SysrootCase):
    def test_no_clt(self) -> None:
        host = self.host(
            {"argv_prefix": [system.XCODE_SELECT, "-p"], "rc": 2},
            {"argv_prefix": ["/usr/bin/python3"], "rc": 1, "stderr": SHIM_TEXT},
        )
        tools = system.clt(host)
        self.assertEqual((tools["status"], tools["name"]), ("fail", "CLT_UNAVAILABLE"))
        error = self.assert_raises_code(tools, 42)
        self.assertIn("./setup", error.next_step_dict()["text"])
        self.assertEqual(system.python(host, tools, {})["status"], "skip")
        self.assertEqual(system.clang(host, tools)["status"], "skip")
        self.assertFalse(self.called(host, "/usr/bin/python3"), "the /usr/bin/python3 shim must never run")

    def test_clt_python_and_clang(self) -> None:
        self.put(CLT + "/usr/bin/python3")
        self.put(CLT + "/usr/bin/clang")
        host = self.host(
            *clt_present(),
            {"argv_prefix": [CLT + "/usr/bin/python3", "--version"], "stdout": "Python 3.9.6\n"},
            {"argv_prefix": [CLT + "/usr/bin/clang", "--version"], "stdout": CLANG_VERSION},
        )
        tools = system.clt(host)
        self.assertEqual(
            (tools["status"], tools["version"], tools["developer_dir"]), ("ok", "27.2.0.0.1792721180", CLT)
        )
        py = system.python(host, tools, {})
        self.assertEqual((py["status"], py["version"], py["source"]), ("ok", "3.9.6", "Command Line Tools"))
        self.assertEqual(system.clang(host, tools)["version"], "21.0.0")

    def test_old_or_missing_python_is_clt_unavailable(self) -> None:
        tools = {"status": "ok", "developer_dir": CLT}
        missing = system.python(self.host(), tools, {})
        self.assertEqual((missing["status"], missing["name"]), ("fail", "CLT_UNAVAILABLE"))
        self.put(CLT + "/usr/bin/python3")
        old = self.host({"argv_prefix": [CLT + "/usr/bin/python3", "--version"], "stdout": "Python 3.8.9\n"})
        check = system.python(old, tools, {})
        self.assertEqual((check["status"], check["version"]), ("fail", "3.8.9"))
        self.assert_raises_code(check, 42)

    def test_gameport_python_is_checked_instead(self) -> None:
        other = "/opt/python/bin/python3.12"
        self.put(other)
        host = self.host({"argv_prefix": [other, "--version"], "stdout": "Python 3.12.3\n"})
        check = system.python(host, {"status": "fail"}, {"GAMEPORT_PYTHON": other})
        self.assertEqual(
            (check["status"], check["version"], check["source"]), ("ok", "3.12.3", "GAMEPORT_PYTHON")
        )

    def test_missing_clang_is_clt_unavailable(self) -> None:
        check = system.clang(self.host(), {"status": "ok", "developer_dir": CLT})
        self.assertEqual((check["status"], check["name"]), ("fail", "CLT_UNAVAILABLE"))


class RosettaTest(SysrootCase):
    def test_rosetta_installed(self) -> None:
        self.put(system.ROSETTA_RUNTIME, "runtime", 0o755)
        host = self.host(*rosetta_scenarios(True))
        check = system.rosetta(host)
        self.assertEqual((check["status"], check["version"]), ("ok", "1.0.0.0.1793430928"))
        self.assertEqual(host.commands()[0], [self.sys + system.ARCH, "-x86_64", self.sys + system.TRUE])

    def test_no_rosetta_noninteractive(self) -> None:
        host = self.host(*rosetta_scenarios(False))
        check = system.rosetta(host)
        self.assertEqual((check["status"], check["name"]), ("fail", "NEEDS_ROSETTA_LICENSE"))
        self.assertIn("Bad CPU type in executable", "\n".join(check["evidence"]))
        error = self.assert_raises_code(check, 12)
        self.assertIn("--agree-rosetta-license", error.next_step_dict()["text"])
        self.assertFalse(any("softwareupdate" in arg for argv in host.commands() for arg in argv))

    def test_each_of_the_three_checks_counts(self) -> None:
        os.makedirs(os.path.dirname(self.sys + system.ROSETTA_RUNTIME))
        os.symlink("/usr/libexec/rosetta/runtime", self.sys + system.ROSETTA_RUNTIME)
        check = system.rosetta(self.host(*rosetta_scenarios(True)))
        self.assertEqual(check["status"], "fail")
        self.assertEqual(
            check["checks"], {"x86_64 program runs": True, "receipt": True, "runtime file": False}
        )


class AdminTest(SysrootCase):
    def test_not_admin(self) -> None:
        host = self.host(
            {"argv_prefix": [system.ID, "-un"], "stdout": "tester\n"},
            {
                "argv_prefix": [system.DSEDITGROUP, "-o", "checkmember", "-m", "tester", "admin"],
                "rc": 67,
                "stdout": "no tester is NOT a member of admin\n",
            },
        )
        check = system.admin(host)
        self.assertEqual((check["status"], check["name"]), ("fail", "NOT_ADMIN_ACCOUNT"))
        self.assertIn("is NOT a member of admin", "\n".join(check["evidence"]))
        error = self.assert_raises_code(check, 46)
        self.assertIn("administrator", error.next_step_dict()["text"])
        self.assertFalse(self.called(host, system.SUDO))

    def test_member_and_unknown_answers(self) -> None:
        member = system.admin(
            self.host({"argv_prefix": [system.DSEDITGROUP], "stdout": "yes tester is a member of admin\n"}),
            "tester",
        )
        self.assertEqual(member["status"], "ok")
        odd = system.admin(self.host({"argv_prefix": [system.DSEDITGROUP], "rc": 64}), "tester")
        self.assertEqual((odd["status"], odd["name"]), ("warn", None))
        self.assertEqual(system.require(odd, warn=True), odd)


class PrivacyTest(SysrootCase):
    def test_preflight(self) -> None:
        host = self.host({"argv_prefix": [system.OSASCRIPT, "-l", "JavaScript", "-e"], "stdout": PRIVACY})
        check = system.privacy(host)
        self.assertEqual(check["status"], "ok")
        self.assertEqual(
            (check["screen_recording"], check["input_monitoring"], check["microphone"]),
            (False, True, "not determined"),
        )
        self.assertIn("CGPreflightScreenCaptureAccess", host.commands()[0][-1])
        with self.assertRaises(GameportError) as caught:
            system.require_screen_recording(check)
        self.assertEqual(caught.exception.code, 17)
        granted = {**check, "screen_recording": True}
        self.assertEqual(system.require_screen_recording(granted), granted)

    def test_failed_preflight_is_a_skip(self) -> None:
        host = self.host({"argv_prefix": [system.OSASCRIPT], "rc": 1, "stderr": "execution error"})
        check = system.privacy(host)
        self.assertEqual(check["status"], "skip")
        self.assertEqual(system.require(check), check)
        with self.assertRaises(GameportError):
            system.require_screen_recording(check)


class RecordTest(SysrootCase):
    def test_stage0_installed(self) -> None:
        env = {"GAMEPORT_STAGE0_INSTALLED": "clt rosetta:prompt homebrew other"}
        self.assertEqual(system.stage0_installed(env), {"clt": "", "rosetta": "prompt", "homebrew": ""})
        self.assertEqual(system.stage0_installed({}), {})

    def test_host_checks_in_dependency_order(self) -> None:
        host = self.host(
            *sw_vers(),
            {"argv_prefix": [system.UNAME, "-m"], "stdout": "arm64\n"},
            {"argv_prefix": [system.ID, "-u"], "stdout": "501\n"},
            {"argv_prefix": [system.SYSCTL], "stdout": "34359738368\n"},
            {"argv_prefix": [system.LAUNCHCTL], "stdout": "Aqua\n"},
            {"argv_prefix": [system.XCODE_SELECT, "-p"], "rc": 2},
            *rosetta_scenarios(False),
        )
        checks = system.host_checks(host, environ={}, disk_path=self.r.root, disk_need=1)
        order = "host.macos host.arch host.user host.memory host.session host.disk clt python clang rosetta"
        self.assertEqual([c["id"] for c in checks], order.split())
        self.assertEqual([c["status"] for c in checks[-4:]], ["fail", "skip", "skip", "fail"])
        json.dumps(checks)


def stage0_constants(text: str) -> dict[str, int]:
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^EX_([A-Z0-9_]+)=(\d+)$", text, re.MULTILINE)}


class Stage0ConstantsTest(unittest.TestCase):
    def test_stage0_constants_equal_exit_codes_json(self) -> None:
        with open(os.path.join(errors.REPO_DIR, "setup"), encoding="utf-8") as handle:
            text = handle.read()
        constants = stage0_constants(text)
        table = errors.load_table()
        by_name = {row["name"]: row["code"] for row in table["codes"]}
        self.assertEqual({name: by_name.get(name) for name in constants}, constants)
        self.assertEqual(sorted(constants.values()), table["stage0_codes"])
        used = set(re.findall(r"\$\{?EX_([A-Z0-9_]+)", text))
        self.assertEqual(used - set(constants), set(), "setup uses an exit-code name it does not define")
        self.assertEqual(set(constants) - used, set(), "setup defines an exit code it never uses")


if __name__ == "__main__":
    unittest.main()
