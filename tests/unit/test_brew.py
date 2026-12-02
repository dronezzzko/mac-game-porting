"""gameport.brew: adopting Homebrew, installing, pinning and unpinning winetricks, removal and drift, on
FakeHost.

Texts: `brew --version` (spike-09), `brew list --versions` (devtools-18's format; nothing and rc 1 when not
installed), `brew info --json=v2 winetricks` (plat-09; captured on the target Mac), `brew uses --installed`
(one dependent per line, as captured).
"""

from __future__ import annotations

import json

from tests.unit.test_system import SysrootCase

from gameport import brew
from gameport.errors import GameportError

INFO = json.dumps({
    "formulae": [{
        "name": "winetricks", "full_name": "winetricks", "tap": "homebrew/core",
        "versions": {"stable": "20260125", "head": "HEAD", "bottle": True},
    }],
    "casks": [],
})  # fmt: skip


def call(*args: str, **fields) -> dict:
    return {"argv_prefix": [brew.BREW, *args], **fields}


VERSION = call("--version", stdout="Homebrew 7.0.14\n")
NOT_INSTALLED = call("list", "--versions", "winetricks", rc=1)
INSTALLED = call("list", "--versions", "winetricks", stdout="winetricks 20260125\n")
NOT_PINNED = call("list", "--pinned")
PINNED = call("list", "--pinned", stdout="winetricks\n")
BEFORE_INSTALL = call("list", "--formula", stdout="git\ngh\n")
AFTER_INSTALL = call("list", "--formula", stdout="cabextract\ngh\ngit\np7zip\nwinetricks\n")
PULLED_VERSIONS = (
    call("list", "--versions", "cabextract", stdout="cabextract 1.12\n"),
    call("list", "--versions", "p7zip", stdout="p7zip 17.06\n"),
)
OWNED = {
    "id": "brew:winetricks",
    "kind": "brew-formula",
    "owned": True,
    "preexisting": False,
    "version": "20260125",
}
ADOPTED = {**OWNED, "owned": False, "preexisting": True}
PINNED_OWNED = {**OWNED, "pinned": True}
UNPIN_COMMAND = "/opt/homebrew/bin/brew unpin winetricks"


class BrewCase(SysrootCase):
    def brew_host(self, *scenarios: dict, environ: dict | None = None):
        self.put(brew.BREW)
        return self.host(*scenarios, environ=environ)

    def brew_calls(self, host) -> list[list[str]]:
        return [argv[1:] for argv in host.commands() if argv[0] == self.sys + brew.BREW]

    def assert_brew_env(self, host) -> None:
        calls = [c for c in host.calls if c["argv"][0] == self.sys + brew.BREW]
        self.assertTrue(calls)
        for item in calls:
            env = item["env"]
            values = [env.get(k) for k in ("HOMEBREW_NO_AUTO_UPDATE", "HOMEBREW_NO_INSTALL_UPGRADE")]
            self.assertEqual([*values, env.get("HOMEBREW_NO_ANALYTICS")], ["1", "1", "1"], item["argv"])
            self.assertEqual(env["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin")


class DetectTest(BrewCase):
    def test_adopts_existing_homebrew(self) -> None:
        host = self.brew_host(VERSION)
        check = brew.detect(host)
        self.assertEqual(
            (check["status"], check["version"], check["prefix"]), ("ok", "7.0.14", "/opt/homebrew")
        )
        self.assert_brew_env(host)
        entry = brew.homebrew_entry(check, {})
        self.assertEqual((entry["owned"], entry["preexisting"], entry["version"]), (False, True, "7.0.14"))
        self.assertNotIn("path", entry)

    def test_owned_only_when_stage0_installed_it(self) -> None:
        entry = brew.homebrew_entry(
            {"version": "7.0.14"}, {"GAMEPORT_STAGE0_INSTALLED": "rosetta:flag homebrew"}
        )
        self.assertEqual((entry["owned"], entry["preexisting"]), (True, False))
        self.assertNotIn("path", entry)

    def test_rerun_keeps_who_installed_homebrew(self) -> None:
        check = {"version": "7.0.14"}
        installed = brew.homebrew_entry(check, {"GAMEPORT_STAGE0_INSTALLED": "homebrew"})
        rerun = brew.homebrew_entry(check, {}, previous=installed)
        self.assertEqual((rerun["owned"], rerun["preexisting"]), (True, False))
        adopted = brew.homebrew_entry(check, {})
        self.assertEqual((adopted["owned"], adopted["preexisting"]), (False, True))
        again = brew.homebrew_entry(check, {}, previous=adopted)
        self.assertEqual((again["owned"], again["preexisting"]), (False, True))

    def test_missing_or_broken_homebrew(self) -> None:
        missing = brew.detect(self.host())
        self.assertEqual((missing["status"], missing["name"]), ("fail", "HOMEBREW_FAILED"))
        self.assertEqual(brew.detect(self.host(), opted_out=True)["status"], "skip")
        with self.assertRaises(GameportError) as caught:
            brew.ensure_formula(self.host(), "winetricks")
        self.assertEqual(caught.exception.code, 43)
        broken = brew.detect(self.brew_host(call("--version", rc=1)))
        self.assertEqual((broken["status"], broken["name"]), ("fail", "HOMEBREW_FAILED"))


class EnsureFormulaTest(BrewCase):
    def test_installs_winetricks_from_core_and_pins_it(self) -> None:
        host = self.brew_host(
            dict(NOT_INSTALLED, times=1),
            call("info", "--json=v2", "winetricks", stdout=INFO),
            dict(BEFORE_INSTALL, times=1),
            call("install", "--formula", "winetricks"),
            INSTALLED,
            AFTER_INSTALL,
            *PULLED_VERSIONS,
            NOT_PINNED,
            call("pin", "winetricks"),
        )
        entry = brew.ensure_formula(host, "winetricks")
        pulled_in = entry.pop("pulled_in")
        self.assertEqual(entry, {**OWNED, "tap": "homebrew/core", "pinned": True})
        self.assertEqual([d["id"] for d in pulled_in], ["brew:cabextract", "brew:p7zip"])
        self.assertEqual(
            self.brew_calls(host)[:6],
            [
                ["list", "--versions", "winetricks"],
                ["info", "--json=v2", "winetricks"],
                ["list", "--formula"],
                ["install", "--formula", "winetricks"],
                ["list", "--versions", "winetricks"],
                ["list", "--formula"],
            ],
        )
        self.assertEqual(self.brew_calls(host)[-2:], [["list", "--pinned"], ["pin", "winetricks"]])
        self.assert_brew_env(host)

    def test_the_formulae_an_install_pulls_in_are_owned_and_unpinned(self) -> None:
        host = self.brew_host(
            dict(NOT_INSTALLED, times=1),
            call("info", "--json=v2", "winetricks", stdout=INFO),
            dict(BEFORE_INSTALL, times=1),
            call("install", "--formula", "winetricks"),
            INSTALLED,
            AFTER_INSTALL,
            *PULLED_VERSIONS,
            NOT_PINNED,
            call("pin", "winetricks"),
        )
        pulled_in = brew.ensure_formula(host, "winetricks")["pulled_in"]
        self.assertEqual(
            [
                (d["id"], d["version"], d["owned"], d["preexisting"], d["pinned"], d["dependency_of"])
                for d in pulled_in
            ],
            [
                ("brew:cabextract", "1.12", True, False, False, "winetricks"),
                ("brew:p7zip", "17.06", True, False, False, "winetricks"),
            ],
        )
        self.assertNotIn(["pin", "cabextract"], self.brew_calls(host))

    def test_a_formula_already_installed_pulls_nothing_in(self) -> None:
        host = self.brew_host(INSTALLED, NOT_PINNED)
        self.assertNotIn("pulled_in", brew.ensure_formula(host, "winetricks"))
        self.assertNotIn(["list", "--formula"], self.brew_calls(host))

    def test_adopts_a_formula_installed_before_gameport(self) -> None:
        host = self.brew_host(INSTALLED, NOT_PINNED)
        entry = brew.ensure_formula(host, "winetricks")
        self.assertEqual((entry["owned"], entry["preexisting"], entry["pinned"]), (False, True, False))
        self.assertNotIn(["pin", "winetricks"], self.brew_calls(host))
        self.assertNotIn("install", [argv[0] for argv in self.brew_calls(host)])

    def test_rerun_keeps_ownership_and_pins_again(self) -> None:
        host = self.brew_host(INSTALLED, NOT_PINNED, call("pin", "winetricks"))
        entry = brew.ensure_formula(host, "winetricks", previous=OWNED)
        self.assertEqual((entry["owned"], entry["pinned"]), (True, True))
        self.assertIn(["pin", "winetricks"], self.brew_calls(host))
        quiet = self.brew_host(INSTALLED, PINNED)
        self.assertTrue(brew.ensure_formula(quiet, "winetricks", previous=OWNED)["pinned"])
        self.assertNotIn(["pin", "winetricks"], self.brew_calls(quiet))
        self.assertTrue(brew.formula_done(quiet, "winetricks", OWNED))
        self.assertFalse(brew.formula_done(self.brew_host(NOT_INSTALLED), "winetricks", OWNED))
        self.assertFalse(brew.formula_done(quiet, "winetricks", None))

    def test_install_failure_is_homebrew_failed(self) -> None:
        host = self.brew_host(
            NOT_INSTALLED,
            call("info", "--json=v2", "winetricks", stdout=INFO),
            BEFORE_INSTALL,
            call(
                "install", "--formula", "winetricks", rc=1, stderr="Error: winetricks: no bottle available\n"
            ),
        )
        with self.assertRaises(GameportError) as caught:
            brew.ensure_formula(host, "winetricks")
        self.assertEqual((caught.exception.code, caught.exception.name), (43, "HOMEBREW_FAILED"))
        self.assertIn("brew install winetricks failed (rc 1)", caught.exception.message)

    def test_only_homebrew_core(self) -> None:
        tapped = json.loads(INFO)
        tapped["formulae"][0]["tap"] = "someone/wine"
        host = self.brew_host(
            NOT_INSTALLED, call("info", "--json=v2", "winetricks", stdout=json.dumps(tapped))
        )
        with self.assertRaises(GameportError) as caught:
            brew.ensure_formula(host, "winetricks")
        self.assertEqual(caught.exception.code, 43)
        self.assertNotIn("install", [argv[0] for argv in self.brew_calls(host)])
        with self.assertRaises(ValueError):
            brew.ensure_formula(host, "wine-stable")

    def test_plan_names_the_formula(self) -> None:
        self.assertIn("brew install winetricks from homebrew/core", brew.plan("winetricks"))


class RemoveTest(BrewCase):
    def test_removes_an_owned_formula_nothing_uses(self) -> None:
        host = self.brew_host(
            INSTALLED, call("uses", "--installed", "winetricks"), PINNED, call("unpin", "winetricks"),
            call("uninstall", "--formula", "winetricks"),
        )  # fmt: skip
        report = brew.remove_formula(host, OWNED)
        self.assertEqual((report["removed"], report["reason"], report["command"]), (True, "removed", None))
        self.assertEqual(
            self.brew_calls(host)[-2:], [["unpin", "winetricks"], ["uninstall", "--formula", "winetricks"]]
        )
        self.assert_brew_env(host)
        uninstall = [c for c in host.calls if c["argv"][1:2] == ["uninstall"]][0]
        self.assertEqual(
            uninstall["env"].get("HOMEBREW_NO_AUTOREMOVE"),
            "1",
            "brew uninstall must not autoremove the Mac's other unused dependencies (build-108)",
        )

    def test_keeps_a_formula_another_one_uses(self) -> None:
        host = self.brew_host(INSTALLED, call("uses", "--installed", "winetricks", stdout="other-tool\n"))
        report = brew.remove_formula(host, OWNED)
        self.assertEqual((report["removed"], report["dependents"]), (False, ["other-tool"]))
        self.assertIn("other-tool", report["reason"])
        self.assertEqual(report["command"], "/opt/homebrew/bin/brew uninstall --formula winetricks")
        self.assertNotIn("uninstall", [argv[0] for argv in self.brew_calls(host)])

    def test_never_removes_an_adopted_formula(self) -> None:
        host = self.brew_host()
        report = brew.remove_formula(host, ADOPTED)
        self.assertFalse(report["removed"])
        self.assertEqual(host.commands(), [])

    def test_the_pin_gameport_made_goes_even_when_the_formula_stays(self) -> None:
        host = self.brew_host(
            INSTALLED, PINNED, call("unpin", "winetricks"),
            call("uses", "--installed", "winetricks", stdout="other-tool\n"),
        )  # fmt: skip
        report = brew.remove_formula(host, PINNED_OWNED)
        self.assertEqual(
            (report["removed"], report["dependents"], report["unpinned"]), (False, ["other-tool"], True)
        )
        self.assertEqual(
            self.brew_calls(host),
            [
                ["list", "--versions", "winetricks"],
                ["list", "--pinned"],
                ["unpin", "winetricks"],
                ["uses", "--installed", "winetricks"],
            ],
        )

    def test_removing_a_formula_gameport_pinned_unpins_it_once(self) -> None:
        host = self.brew_host(
            INSTALLED, PINNED, call("unpin", "winetricks"), call("uses", "--installed", "winetricks"),
            call("uninstall", "--formula", "winetricks"),
        )  # fmt: skip
        report = brew.remove_formula(host, PINNED_OWNED)
        self.assertEqual((report["removed"], report["reason"]), (True, "removed"))
        self.assertEqual(
            [argv for argv in self.brew_calls(host) if argv[0] in ("unpin", "uninstall")],
            [["unpin", "winetricks"], ["uninstall", "--formula", "winetricks"]],
        )

    def test_a_pin_that_will_not_come_off_keeps_the_formula(self) -> None:
        host = self.brew_host(INSTALLED, PINNED, call("unpin", "winetricks", rc=1, stderr="Error: busy\n"))
        report = brew.remove_formula(host, PINNED_OWNED)
        self.assertEqual((report["removed"], report["command"]), (False, UNPIN_COMMAND))
        self.assertIn("brew unpin winetricks failed (rc 1)", report["reason"])
        self.assertEqual(
            [argv[0] for argv in self.brew_calls(host)], ["list", "list", "unpin"], "nothing after the unpin"
        )


class UnpinTest(BrewCase):
    def test_takes_off_only_the_pin_gameport_made(self) -> None:
        host = self.brew_host(PINNED, call("unpin", "winetricks"))
        self.assertEqual(
            brew.unpin_owned(host, PINNED_OWNED),
            {"id": "brew:winetricks", "unpinned": True, "reason": "unpinned", "command": None},
        )
        self.assertEqual(self.brew_calls(host), [["list", "--pinned"], ["unpin", "winetricks"]])
        self.assert_brew_env(host)
        for label, entry, listed in (
            ("unpinned since", PINNED_OWNED, NOT_PINNED),
            ("a pin of the user's own", {**OWNED, "pinned": False}, PINNED),
            ("no pin recorded", OWNED, PINNED),
            ("adopted", {**ADOPTED, "pinned": True}, PINNED),
        ):
            quiet = self.brew_host(listed)
            self.assertIsNone(brew.unpin_owned(quiet, entry), label)
            self.assertNotIn("unpin", [argv[0] for argv in self.brew_calls(quiet)], label)

    def test_without_homebrew_there_is_no_pin(self) -> None:
        host = self.host()
        self.assertIsNone(brew.unpin_owned(host, PINNED_OWNED))
        self.assertEqual(host.commands(), [])

    def test_a_failed_unpin_is_reported_with_the_command(self) -> None:
        host = self.brew_host(PINNED, call("unpin", "winetricks", rc=1, stderr="Error: busy\n"))
        report = brew.unpin_owned(host, PINNED_OWNED)
        self.assertEqual((report["unpinned"], report["command"]), (False, UNPIN_COMMAND))
        self.assertEqual(report["reason"], "brew unpin winetricks failed (rc 1)")
        self.assertTrue(report["evidence"])

    def test_failed_uninstall_is_reported(self) -> None:
        host = self.brew_host(
            INSTALLED, call("uses", "--installed", "winetricks"), NOT_PINNED,
            call("uninstall", "--formula", "winetricks", rc=1),
        )  # fmt: skip
        report = brew.remove_formula(host, OWNED)
        self.assertEqual(report["removed"], False)
        self.assertIn("rc 1", report["reason"])
        gone = brew.remove_formula(self.brew_host(NOT_INSTALLED), OWNED)
        self.assertEqual((gone["removed"], gone["reason"]), (True, "already removed"))


class DriftTest(BrewCase):
    def test_drift(self) -> None:
        same = brew.drift(self.brew_host(INSTALLED, PINNED), OWNED)
        self.assertEqual(
            (same["id"], same["status"], same["version"], same["pinned"]),
            ("winetricks", "ok", "20260125", True),
        )
        newer = call("list", "--versions", "winetricks", stdout="winetricks 20270101\n")
        drifted = brew.drift(self.brew_host(newer), OWNED)
        self.assertEqual((drifted["status"], drifted["version"]), ("warn", "20270101"))
        self.assertIn("recorded 20260125", drifted["message"])
        gone = brew.drift(self.brew_host(NOT_INSTALLED), OWNED)
        self.assertEqual((gone["status"], gone["name"]), ("fail", "HOMEBREW_FAILED"))
