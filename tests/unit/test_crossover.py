"""gameport.crossover: an existing CrossOver.app is detected and never used; quarantine is 15, a bad
signature 52.

The app folders are synthetic, built at test time with the Info.plist keys gptk-21 read from CrossOver 26.3
(`plutil -p`) and the framework layout of the D3DMetal it bundles (gptk-12, rt-11). codesign's rc 3 text is
the one gptk-23 quotes for CrossOver.app.
"""

from __future__ import annotations

import os
import plistlib
import types
import unittest
from unittest import mock

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_dir, make_roots, tree_snapshot

from gameport import crossover, filetree
from gameport.errors import GameportError

REQUIREMENT_FAILED = "CrossOver.app: code failed to satisfy specified code requirement(s)\n"


def make_app(
    base: str, *, version: str = "26.3.0", build: str = "26.3.0.39832", d3dmetal: str = "3.0"
) -> str:
    app = os.path.join(base, crossover.APP_NAME)
    info = {"CFBundleIdentifier": "com.codeweavers.CrossOver", "CFBundleShortVersionString": version}
    info["CFBundleVersion"] = build
    os.makedirs(os.path.join(app, "Contents"))
    with open(os.path.join(app, *crossover.APP_INFO), "wb") as handle:
        plistlib.dump(info, handle)
    framework = os.path.join(app, *crossover.GPTK_LIB, "external", "D3DMetal.framework")
    resources = os.path.join(framework, "Versions", "A", "Resources")
    os.makedirs(resources)
    with open(os.path.join(resources, "Info.plist"), "wb") as handle:
        plistlib.dump(
            {"CFBundleIdentifier": "com.apple.D3DMetal", "CFBundleShortVersionString": d3dmetal}, handle
        )
    os.symlink("A", os.path.join(framework, "Versions", "Current"))
    os.symlink("Versions/Current/Resources", os.path.join(framework, "Resources"))
    return app


class CrossOverCase(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.system_apps = make_dir(self, "applications")
        patcher = mock.patch.object(crossover, "SYSTEM_APPLICATIONS", self.system_apps)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.host = FakeHost(root=self.r.root, home=self.r.home)
        self.ctx = types.SimpleNamespace(host=self.host, home=self.r.home)

    def signed(self, rc: int = 0, stderr: str = "") -> None:
        self.host.add([crossover.CODESIGN, "--verify", "--strict"], rc=rc, stderr=stderr)

    def expect(self, name: str, info: dict | None) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            crossover.require_openable(info)
        self.assertEqual(caught.exception.name, name, caught.exception.message)
        return caught.exception


class DetectTest(CrossOverCase):
    def test_absent(self) -> None:
        self.assertIsNone(crossover.detect(self.ctx))
        self.assertEqual(self.host.commands(), [])
        self.assertEqual(self.expect("NOT_FOUND", None).code, 93)

    def test_detects_versions_and_never_changes_anything(self) -> None:
        app = make_app(os.path.join(self.r.home, "Applications"))
        self.signed()
        before = tree_snapshot(app)
        info = crossover.detect(self.ctx)
        self.assertEqual(
            (info["path"], info["version"], info["build"], info["d3dmetal_version"]),
            (app, "26.3.0", "26.3.0.39832", "3.0"),
        )
        self.assertEqual((info["shown"], info["quarantined"]), ("~/Applications/CrossOver.app", False))
        self.assertEqual((info["signature"], info["used_by_default"]), ({"status": "valid"}, False))
        self.assertIs(crossover.require_openable(info), info)
        self.assertEqual(tree_snapshot(app), before)
        self.assertEqual(
            self.host.commands(),
            [["/usr/bin/xattr", "-s", app], [crossover.CODESIGN, "--verify", "--strict", app]],
        )

    def test_system_applications_after_the_home_folder(self) -> None:
        system = make_app(self.system_apps, version="26.2.0")
        self.signed()
        self.assertEqual(crossover.detect(self.ctx)["path"], system)
        home = make_app(os.path.join(self.r.home, "Applications"))
        self.assertEqual(crossover.detect(self.ctx)["path"], home)

    def test_crossover_quarantined(self) -> None:
        app = make_app(os.path.join(self.r.home, "Applications"))
        self.signed()
        self.host.xattrs[app] = {filetree.QUARANTINE: "0083;6afddf3c;Safari;"}
        info = crossover.detect(self.ctx)
        self.assertTrue(info["quarantined"])
        err = self.expect("NEEDS_GATEKEEPER_APPROVAL", info)
        self.assertEqual(err.code, 15)
        self.assertIn("Open Anyway", err.next_step_dict()["text"])
        self.assertIn("~/Applications/CrossOver.app", err.message)

    def test_a_broken_signature_is_signature_invalid(self) -> None:
        make_app(os.path.join(self.r.home, "Applications"))
        self.signed(rc=3, stderr=REQUIREMENT_FAILED)
        info = crossover.detect(self.ctx)
        self.assertEqual(info["signature"]["status"], "invalid")
        err = self.expect("SIGNATURE_INVALID", info)
        self.assertEqual(err.code, 52)
        self.assertTrue(any("failed to satisfy" in line for line in err.evidence))

    def test_verify_false_skips_codesign(self) -> None:
        make_app(os.path.join(self.r.home, "Applications"), d3dmetal="")
        info = crossover.detect(self.ctx, verify=False)
        self.assertEqual((info["signature"]["status"], info["d3dmetal_version"]), ("not checked", None))
        self.assertNotIn(crossover.CODESIGN, [argv[0] for argv in self.host.commands()])


if __name__ == "__main__":
    unittest.main()
