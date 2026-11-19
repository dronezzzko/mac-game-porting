"""gameport.rosetta: sudo routes, the journaled Rosetta install and the macOS-upgrade check, on FakeHost.

Texts are FACTS.md's (plat-18 "Bad CPU type in executable", plat-33 "a password is required") or captured on
the target Mac.
"""

from __future__ import annotations

import json
import os
import types

from tests.unit.test_system import BAD_CPU, NO_ROSETTA_RECEIPT, ROSETTA_RECEIPT, SysrootCase

from gameport import rosetta, steps, system
from gameport.errors import GameportError

PASSWORD_REQUIRED = "sudo: a password is required\n"
SOFTWAREUPDATE_ARGS = ["--install-rosetta", "--agree-to-license"]


class SudoTest(SysrootCase):
    def sudo_n(self, rc: int) -> dict:
        stderr = PASSWORD_REQUIRED if rc else ""
        return {"argv_prefix": [system.SUDO, "-n", self.sys + system.TRUE], "rc": rc, "stderr": stderr}

    def test_sudo_needs_password(self) -> None:
        host = self.host(self.sudo_n(1))
        check = system.sudo_cached(host)
        self.assertEqual(
            (check["status"], check["cached"], check["name"]), ("warn", False, "NEEDS_ADMIN_PASSWORD")
        )
        with self.assertRaises(GameportError) as caught:
            rosetta.admin_route(host, interactive=False, environ={})
        self.assertEqual(caught.exception.code, 10)
        self.assertIn("a password is required", "\n".join(caught.exception.evidence))
        self.assertIn("./setup", caught.exception.next_step_dict()["text"])

    def test_routes(self) -> None:
        self.assertEqual(
            rosetta.admin_route(self.host(self.sudo_n(0)), interactive=False, environ={}), "cached"
        )
        self.assertEqual(
            rosetta.admin_route(self.host(self.sudo_n(1)), interactive=True, environ={}), "terminal"
        )
        askpass = {"SUDO_ASKPASS": "/usr/local/bin/askpass"}
        self.assertEqual(
            rosetta.admin_route(self.host(self.sudo_n(1)), interactive=False, environ=askpass), "askpass"
        )

    def test_sudo_argv(self) -> None:
        host = self.host()
        command = [rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS]
        self.assertEqual(
            rosetta.sudo_argv(host, "cached", command),
            [system.SUDO, "-n", self.sys + rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS],
        )
        self.assertEqual(rosetta.sudo_argv(host, "askpass", command)[1], "-A")
        self.assertEqual(rosetta.sudo_argv(host, "terminal", command)[1], self.sys + rosetta.SOFTWAREUPDATE)
        with self.assertRaises(ValueError):
            rosetta.sudo_argv(host, "su", command)

    def test_askpass_route_gives_sudo_its_helper(self) -> None:
        helper = "/usr/local/bin/askpass"
        install = [system.SUDO, "-A", self.sys + rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS]
        host = self.host({"argv_prefix": install}, environ={"SUDO_ASKPASS": helper})
        rosetta.install(host, accepted_via="flag", route="askpass")
        self.assertEqual(host.calls[-1]["env"].get("SUDO_ASKPASS"), helper)
        cached = [system.SUDO, "-n", self.sys + rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS]
        other = self.host({"argv_prefix": cached}, environ={"SUDO_ASKPASS": helper})
        rosetta.install(other, accepted_via="flag", route="cached")
        self.assertNotIn("SUDO_ASKPASS", other.calls[-1]["env"])
        given = self.host({"argv_prefix": install})
        rosetta.install(given, accepted_via="prompt", route="askpass", environ={"SUDO_ASKPASS": helper})
        self.assertEqual(given.calls[-1]["env"].get("SUDO_ASKPASS"), helper)


class RosettaInstallTest(SysrootCase):
    def missing(self) -> list[dict]:
        return [
            {"argv_prefix": [system.ARCH, "-x86_64"], "rc": 1, "stderr": BAD_CPU},
            {
                "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.RosettaUpdateAuto"],
                "rc": 1,
                "stderr": NO_ROSETTA_RECEIPT,
            },
        ]

    def softwareupdate(self, rc: int) -> dict:
        return {
            "argv_prefix": [system.SUDO, "-n", self.sys + rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS],
            "rc": rc,
        }

    def run_step(self, host, **kwargs) -> tuple[GameportError | None, list[dict]]:
        ctx = types.SimpleNamespace(host=host, root=self.r.root)
        error = None
        try:
            steps.run_steps(ctx, "setup", [rosetta.step(host, **kwargs)])
        except GameportError as exc:
            error = exc
        journal = os.path.join(self.r.root, "state", "journal", "setup.jsonl")
        with open(journal, encoding="utf-8") as handle:
            return error, [json.loads(line) for line in handle]

    def test_no_rosetta_install_fails(self) -> None:
        host = self.host(*self.missing(), self.softwareupdate(1))
        error, events = self.run_step(host, accepted_via="flag", route="cached")
        self.assertIsNotNone(error)
        self.assertEqual((error.code, error.name, error.step), (41, "ROSETTA_UNAVAILABLE", "rosetta"))
        self.assertIn("softwareupdate rc 1", error.message)
        failed = [e for e in events if e["event"] == "failed"]
        self.assertEqual([(e["step"], e["code"]) for e in failed], [("rosetta", 41)])
        self.assertEqual(events[-1], {**events[-1], "event": "op-end", "result": "failed"})

    def test_still_missing_after_softwareupdate(self) -> None:
        host = self.host(*self.missing(), self.softwareupdate(0))
        error, events = self.run_step(host, accepted_via="prompt", route="cached")
        self.assertEqual(
            (error.code, error.message), (41, "Rosetta 2 is still missing after softwareupdate finished")
        )
        self.assertIn("failed", [e["event"] for e in events])

    def test_no_licence_installs_nothing(self) -> None:
        host = self.host(*self.missing())
        error, _ = self.run_step(host, accepted_via=None, route="cached")
        self.assertEqual(error.code, 12)
        self.assertFalse(self.called(host, rosetta.SOFTWAREUPDATE))

    def test_installs_after_acceptance(self) -> None:
        installed = [
            {"argv_prefix": [system.ARCH, "-x86_64"]},
            {
                "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.RosettaUpdateAuto"],
                "stdout": ROSETTA_RECEIPT,
            },
        ]
        self.put(system.ROSETTA_RUNTIME, "runtime", 0o755)
        host = self.host(*[dict(s, times=1) for s in self.missing()], self.softwareupdate(0), *installed)
        error, events = self.run_step(host, accepted_via="flag", route="cached")
        self.assertIsNone(error)
        self.assertEqual([e["event"] for e in events if e.get("step")], ["begin", "done"])
        command = [self.sys + system.SUDO, "-n", self.sys + rosetta.SOFTWAREUPDATE, *SOFTWAREUPDATE_ARGS]
        self.assertIn(command, host.commands())

    def test_step_is_skipped_while_rosetta_is_there(self) -> None:
        self.put(system.ROSETTA_RUNTIME, "runtime", 0o755)
        host = self.host(
            {"argv_prefix": [system.ARCH, "-x86_64"]},
            {
                "argv_prefix": [system.PKGUTIL, "--pkg-info=com.apple.pkg.RosettaUpdateAuto"],
                "stdout": ROSETTA_RECEIPT,
            },
        )
        error, events = self.run_step(host, accepted_via=None, route="cached")
        self.assertIsNone(error)
        self.assertEqual([e["event"] for e in events if e.get("step")], ["skipped"])


class UpgradeTest(SysrootCase):
    def test_host_record_and_upgrade(self) -> None:
        macos = {"version": "27.3", "build": "26C5035r", "beta": True}
        ok, missing = {"status": "ok"}, {"status": "fail", "evidence": ["failed: receipt"]}
        record = rosetta.host_record(macos, ok)
        self.assertEqual({k: record[k] for k in ("macos", "build", "beta", "rosetta")}, {
            "macos": "27.3", "build": "26C5035r", "beta": True, "rosetta": True,
        })  # fmt: skip
        self.assertRegex(record["checked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(rosetta.upgrade(None, macos, missing)["status"], "ok")
        self.assertEqual(rosetta.upgrade(record, macos, missing)["status"], "ok")
        later = {"version": "27.4", "build": "26E100"}
        self.assertIn("changed", rosetta.upgrade(record, later, ok))
        gone = rosetta.upgrade(record, later, missing)
        self.assertEqual((gone["status"], gone["name"]), ("fail", "NEEDS_ROSETTA_LICENSE"))
        self.assertIn("27.3 (26C5035r) to 27.4 (26E100)", gone["message"])
