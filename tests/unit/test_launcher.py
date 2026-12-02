"""The Finder launcher (DESIGN 10.2): the bundle and its Info.plist, the byte-for-byte launcher binary, ad-hoc
signing and verification (87 on failure), the best-effort icon, never overwriting a foreign bundle (94),
removal only when the plist and tree hash still match, verify, rebuild and --dir. LauncherBinaryTest builds
launcher/launcher.c with the Command Line Tools' clang and runs it from a bundle that launcher.create made."""

from __future__ import annotations

import os
import plistlib
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

from tests.support import pebuilder as b
from tests.support.tmproots import remove_tree, tree_snapshot
from tests.unit.gamekit import EXE, GAME, GameWorld

from gameport import helpers_build, launcher, layout, peers, recipe, state
from gameport.errors import GameportError

CODESIGN = "/usr/bin/codesign"
SIGN = [CODESIGN, "--force", "-s", "-"]
VERIFY = [CODESIGN, "--verify", "--strict"]
BINARY = b"\xcf\xfa\xed\xfe launcher binary built from launcher/launcher.c"
PNG = b"\x89PNG\r\n\x1a\n icon image"
ALERT_HOOK = "gameport_test_alert"
ALERT_SOURCE = r"""#include <CoreFoundation/CoreFoundation.h>
#include <stdio.h>

static void field(CFStringRef text)
{
    char buffer[1024];
    fputc('\t', stderr);
    if (text == NULL)
        fputs("-", stderr);
    else if (CFStringGetCString(text, buffer, sizeof buffer, kCFStringEncodingUTF8))
        fputs(buffer, stderr);
    else
        fputs("?", stderr);
}

SInt32 CFUserNotificationDisplayAlert(CFTimeInterval timeout, CFOptionFlags flags, CFURLRef icon,
                                      CFURLRef sound, CFURLRef localization, CFStringRef header,
                                      CFStringRef message, CFStringRef ok, CFStringRef alternate,
                                      CFStringRef other, CFOptionFlags *response)
{
    (void)timeout;
    (void)flags;
    (void)icon;
    (void)sound;
    (void)localization;
    (void)response;
    fputs("alert", stderr);
    field(header);
    field(message);
    field(ok);
    field(alternate);
    field(other);
    fputc('\n', stderr);
    return 0;
}
"""
FINDER_ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
TOOL_MISSING = [
    "This game could not start",
    "gameport is missing or was moved. Run ./setup in your gameport folder; your games and saves are safe.",
    "OK",
    "-",
    "-",
]


def output(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, timeout=120, check=True).stdout.strip()


def build_launcher(folder: str) -> str:
    """launcher/launcher.c built with helpers_build's flags, with CFUserNotificationDisplayAlert renamed to a
    hook that prints each alert to stderr, so no dialog ever appears. The clang is the developer folder's own,
    or, where Xcode is selected as on the CI runners, the one `xcrun --find` names (build-181), as
    tools/verify.sh finds it."""
    hook = os.path.join(folder, "alert.c")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write(ALERT_SOURCE)
    binary = os.path.join(folder, "launcher")
    clang = os.path.join(output(["/usr/bin/xcode-select", "-p"]), "usr", "bin", "clang")
    if not os.access(clang, os.X_OK):
        clang = output(["/usr/bin/xcrun", "--find", "clang"])
    sdk = output(["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"])
    argv = [clang, *helpers_build.CFLAGS, *helpers_build.LAUNCHER_FLAGS, "-isysroot", sdk]
    argv += ["-framework", "CoreFoundation", f"-DCFUserNotificationDisplayAlert={ALERT_HOOK}"]
    argv += ["-o", binary, helpers_build.LAUNCHER_SOURCE, hook]
    built = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    if built.returncode != 0:
        raise AssertionError(f"clang could not build launcher/launcher.c:\n{built.stderr}")
    if "_CFUserNotificationDisplayAlert" in output(["/usr/bin/nm", "-u", binary]).split():
        raise AssertionError("the built launcher would show real alerts")
    return binary


def failure(func, *args, **kwargs) -> GameportError:
    try:
        func(*args, **kwargs)
    except GameportError as err:
        return err
    raise AssertionError("no GameportError")


class LauncherTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()
        self.w.host.provider = self.w.state.extra_allowed
        self.binary = os.path.join(self.w.r.base, "launcher")
        with open(self.binary, "wb") as handle:
            handle.write(BINARY)
        patcher = mock.patch.object(peers, "launcher_binary", return_value=self.binary)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = os.path.join(self.w.r.launcher_dir, "Demo Game.app")
        self.w.state.write_tool_pointer()

    def sign_ok(self) -> None:
        self.w.host.add(SIGN, stderr=f"{self.app}: replacing existing signature\n").add(VERIFY)

    def codesign_calls(self) -> list[list[str]]:
        return [c["argv"] for c in self.w.host.calls if c["argv"][0] == CODESIGN]

    def test_bundle_plist_and_manifest(self) -> None:
        self.sign_ok()
        path = launcher.create(self.w.ctx, GAME)
        self.assertEqual(path, self.app)
        exe = os.path.join(self.app, "Contents", "MacOS", "launcher")
        with open(exe, "rb") as handle:
            self.assertEqual(handle.read(), BINARY, "a byte-for-byte copy")
        self.assertTrue(os.stat(exe).st_mode & stat.S_IXUSR)
        with open(os.path.join(self.app, "Contents", "Info.plist"), "rb") as handle:
            info = plistlib.load(handle)
        expected = {
            "CFBundleIdentifier": "local.gameport.demo",
            "CFBundleName": "Demo Game",
            "CFBundleExecutable": "launcher",
            "CFBundlePackageType": "APPL",
            "LSApplicationCategoryType": "public.app-category.games",
            "LSSupportsGameMode": True,
            "LSMinimumSystemVersion": "15.0",
            "LSUIElement": True,
            "GameportTool": layout.tool_pointer(self.w.root),
            "GameportGameId": GAME,
            "GameportRoot": self.w.root,
        }
        self.assertEqual({k: info.get(k) for k in expected}, expected)
        for key in (
            "NSMicrophoneUsageDescription",
            "NSCameraUsageDescription",
            "NSLocalNetworkUsageDescription",
        ):
            self.assertIn("Demo Game", info[key])
        self.assertNotIn("CFBundleIconFile", info, "no icon in the exe: the generic icon")
        entry = self.w.state.manifest(reload=True).find("launcher:demo")
        self.assertEqual((entry["kind"], entry["owned"]), ("app-bundle", True))
        self.assertEqual(entry["path"], "~/Applications/Gameport/Demo Game.app")
        self.assertEqual(entry["tree_sha256"], launcher.tree_sha256(self.app))
        self.assertEqual(recipe.local(self.w.root, GAME)["launcher"], entry["path"])

    def test_signing_calls_in_order(self) -> None:
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        self.assertEqual(self.codesign_calls(), [SIGN + [self.app], VERIFY + [self.app]])
        self.assertEqual(launcher.create(self.w.ctx, GAME), self.app)
        self.assertEqual(len(self.codesign_calls()), 2, "an intact launcher is kept, never rebuilt")

    def test_signing_failure_is_87_and_leaves_nothing(self) -> None:
        self.w.host.add(
            SIGN, rc=1, stderr=f"{self.app}: bundle format unrecognized, invalid, or unsuitable\n"
        )
        err = failure(launcher.create, self.w.ctx, GAME)
        self.assertEqual((err.name, err.code), ("LAUNCHER_FAILED", 87))
        self.assertFalse(os.path.exists(self.app))
        self.assertIsNone(self.w.state.manifest(reload=True).find("launcher:demo"))

    def test_verify_failure_is_87(self) -> None:
        self.w.host.add(SIGN).add(
            VERIFY, rc=1, stderr=f"{self.app}: a sealed resource is missing or invalid\n"
        )
        self.assertEqual(failure(launcher.create, self.w.ctx, GAME).code, 87)
        self.assertFalse(os.path.exists(self.app))

    def test_unreadable_binary_is_87(self) -> None:
        os.unlink(self.binary)
        self.assertEqual(failure(launcher.create, self.w.ctx, GAME).code, 87)

    def test_no_overwrite_of_a_foreign_bundle(self) -> None:
        os.makedirs(os.path.join(self.app, "Contents"))
        mine = os.path.join(self.app, "Contents", "Info.plist")
        with open(mine, "w", encoding="utf-8") as handle:
            handle.write("someone else's app")
        err = failure(launcher.create, self.w.ctx, GAME)
        self.assertEqual((err.name, err.code), ("CONFLICT", 94))
        with open(mine, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "someone else's app")
        self.assertEqual(self.codesign_calls(), [])
        code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "create")
        self.assertEqual((code, env["name"]), (94, "CONFLICT"))

    def test_removal_only_when_owned(self) -> None:
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        entry = self.w.state.manifest(reload=True).find("launcher:demo")
        extra = os.path.join(self.app, "Contents", "Resources", "added-by-user.txt")
        os.makedirs(os.path.dirname(extra))
        with open(extra, "w", encoding="utf-8") as handle:
            handle.write("mine")
        self.assertFalse(launcher.remove_owned(self.w.ctx, entry))
        self.assertTrue(os.path.isfile(extra))
        self.assertEqual(failure(launcher.remove, self.w.ctx, GAME).code, 94)
        os.unlink(extra)
        os.rmdir(os.path.dirname(extra))
        self.assertTrue(launcher.remove_owned(self.w.ctx, entry))
        self.assertFalse(os.path.exists(self.app))
        self.assertIsNone(self.w.state.manifest(reload=True).find("launcher:demo"))
        self.assertIsNone(recipe.local(self.w.root, GAME)["launcher"])

    def other_bundle(self, info: dict) -> str:
        contents = os.path.join(self.app, "Contents")
        os.makedirs(contents)
        with open(os.path.join(contents, "Info.plist"), "wb") as handle:
            plistlib.dump(info, handle)
        return contents

    def test_a_title_taken_by_another_games_launcher_gets_the_id_added(self) -> None:
        contents = self.other_bundle({"GameportGameId": "demo-copy", "CFBundleName": "Demo Game"})
        before = tree_snapshot(contents)
        self.w.host.add(SIGN).add(VERIFY)
        path = launcher.create(self.w.ctx, GAME)
        self.assertEqual(path, os.path.join(self.w.r.launcher_dir, f"Demo Game ({GAME}).app"))
        self.assertEqual(tree_snapshot(contents), before)
        self.assertEqual(self.w.state.manifest(reload=True).find("launcher:demo")["path"].rsplit("/", 1)[1],
                         f"Demo Game ({GAME}).app")  # fmt: skip

    def test_an_app_gameport_did_not_make_is_still_a_conflict(self) -> None:
        self.other_bundle({"CFBundleName": "Demo Game"})
        with self.assertRaises(GameportError) as caught:
            launcher.create(self.w.ctx, GAME)
        self.assertEqual(caught.exception.name, "CONFLICT")

    def test_a_bundle_with_another_game_id_is_not_owned(self) -> None:
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        entry = dict(self.w.state.manifest(reload=True).find("launcher:demo"), game="other")
        self.assertFalse(launcher.remove_owned(self.w.ctx, entry))
        self.assertTrue(os.path.isdir(self.app))

    def test_verify_checks(self) -> None:
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        found = {c.name: c.status for c in launcher.verify(self.w.ctx, GAME)}
        self.assertEqual(set(found.values()), {"ok"}, found)
        self.w.host.xattrs[self.app] = {"com.apple.quarantine": "0083;6afddf3c;;"}
        quarantine = [c for c in launcher.verify(self.w.ctx, GAME) if c.name == "quarantine"][0]
        self.assertEqual((quarantine.status, quarantine.error), ("fail", "QUARANTINE_BLOCKED"))
        os.unlink(layout.tool_pointer(self.w.root))
        tool = [c for c in launcher.verify(self.w.ctx, GAME) if c.name == "tool"][0]
        self.assertEqual(tool.error, "NOT_FOUND")
        code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "verify")
        self.assertEqual(code, 93)

    def test_verify_reads_the_checkout_the_pointer_runs(self) -> None:
        """DOC-03: the root's bin/gameport outlives a moved or deleted checkout, so the tool check reads the
        checkout's bin/gameport that it execs; a missing one is 93, with ./setup in the gameport folder
        next."""
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        checkout = os.path.join(self.w.r.base, "gameport checkout")
        tool = os.path.join(checkout, "bin", "gameport")
        os.makedirs(os.path.dirname(tool))
        with open(tool, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n")
        os.chmod(tool, 0o755)
        state.State(self.w.root, self.w.host, home=self.w.home, repo=checkout).write_tool_pointer()
        self.assertEqual(state.pointer_target(layout.tool_pointer(self.w.root)), tool)
        found = {c.name: c for c in launcher.verify(self.w.ctx, GAME)}
        self.assertEqual(found["tool"].status, "ok")
        moved = checkout + " moved"
        for gone in ("moved", "deleted"):
            if gone == "moved":
                os.rename(checkout, moved)
            else:
                remove_tree(moved)
            with self.subTest(checkout=gone):
                found = {c.name: c for c in launcher.verify(self.w.ctx, GAME)}
                self.assertEqual((found["tool"].status, found["tool"].error), ("fail", "NOT_FOUND"))
                self.assertIn("the gameport folder was moved or deleted", found["tool"].detail)
                code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "verify")
                self.assertEqual((code, env["name"]), (93, "NOT_FOUND"))
                self.assertEqual(env["next_step"]["command"], "./setup")
                self.assertIn("Run ./setup in the gameport folder", env["next_step"]["text"])

    def test_icon_from_the_exe(self) -> None:
        exe = os.path.join(self.w.game_dir, EXE)
        b.write_pe(exe, resources=b.icon_resources([PNG]))
        original = self.w.host._spawn

        def tools(argv, env, cwd, timeout, stdin, stream):
            if argv[0] in ("/usr/bin/sips", "/usr/bin/iconutil"):
                out = argv[argv.index("--out") + 1] if "--out" in argv else argv[argv.index("-o") + 1]
                with open(out, "wb") as handle:
                    handle.write(b"icns data" if out.endswith(".icns") else PNG)
                self.w.host.calls.append({"argv": list(argv)})
                return 0, b"", b"", False
            return original(argv, env, cwd, timeout, stdin, stream)

        self.w.host._spawn = tools
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        with open(os.path.join(self.app, "Contents", "Resources", "AppIcon.icns"), "rb") as handle:
            self.assertEqual(handle.read(), b"icns data")
        with open(os.path.join(self.app, "Contents", "Info.plist"), "rb") as handle:
            self.assertEqual(plistlib.load(handle)["CFBundleIconFile"], "AppIcon")
        sizes = [c["argv"][2] for c in self.w.host.calls if c["argv"][:2] == ["/usr/bin/sips", "-z"]]
        self.assertEqual(sorted(set(sizes), key=int), ["16", "32", "64", "128", "256", "512", "1024"])
        self.assertFalse(os.path.exists(os.path.join(layout.tmp_dir(self.w.root), "launcher-icon-demo")))

    def test_icon_failure_uses_the_generic_icon(self) -> None:
        b.write_pe(os.path.join(self.w.game_dir, EXE), resources=b.icon_resources([PNG]))
        self.w.host.add(["/usr/bin/sips"], rc=13, stderr="Error: Cannot extract image from file.\n")
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        self.assertFalse(os.path.exists(os.path.join(self.app, "Contents", "Resources")))

    def test_dir_option(self) -> None:
        folder = os.path.join(self.w.r.outside, "My Games")
        os.makedirs(folder)
        app = os.path.join(folder, "Demo Game.app")
        self.w.host.add(SIGN).add(VERIFY)
        code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "create", "--dir", folder)
        self.assertEqual(code, 0, env)
        self.assertTrue(os.path.isfile(os.path.join(app, "Contents", "MacOS", "launcher")))
        self.assertTrue(env["data"]["launcher"].endswith("Demo Game.app"))
        code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "create", "--dir", self.w.source)
        self.assertEqual((code, env["name"]), (33, "PATH_FORBIDDEN"))
        code, env, _ = self.w.cli("--json", "game", "launcher", GAME, "create")
        self.assertEqual((code, env["name"]), (94, "CONFLICT"), "the game already has a launcher elsewhere")

    def test_never_into_the_source_folder(self) -> None:
        err = failure(launcher.create, self.w.ctx, GAME, directory=self.w.source)
        self.assertEqual((err.name, err.code), ("PATH_FORBIDDEN", 33))
        self.assertEqual(os.listdir(self.w.source), sorted(os.listdir(self.w.source)))
        self.assertFalse(os.path.exists(os.path.join(self.w.source, "Demo Game.app")))

    def test_rebuild_warns_about_permissions(self) -> None:
        self.sign_ok()
        launcher.create(self.w.ctx, GAME)
        result = launcher.rebuild(self.w.ctx, GAME)
        self.assertIn("permissions", result["warning"])
        self.assertTrue(os.path.isdir(self.app))
        self.assertEqual(len(self.codesign_calls()), 4)


class LauncherBinaryTest(unittest.TestCase):
    """The launcher binary in a bundle whose GameportTool is the root's bin/gameport pointer, which execs the
    checkout's bin/gameport (state.pointer_script); run with only the PATH that a Finder launch gets."""

    binary = ""

    @classmethod
    def setUpClass(cls) -> None:
        folder = os.path.realpath(tempfile.mkdtemp(prefix="gp-launcher-binary-"))
        cls.addClassCleanup(remove_tree, folder)
        cls.binary = build_launcher(folder)

    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()
        self.w.host.provider = self.w.state.extra_allowed
        patcher = mock.patch.object(peers, "launcher_binary", return_value=self.binary)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.checkout = os.path.join(self.w.r.base, "gameport checkout")
        self.tool_exits(0)
        self.pointer = layout.tool_pointer(self.w.root)
        self.point_at(self.checkout)
        self.w.host.add(SIGN).add(VERIFY)
        self.app = launcher.create(self.w.ctx, GAME)

    def point_at(self, checkout: str) -> None:
        """The root's bin/gameport as setup writes it from the checkout at checkout."""
        state.State(self.w.root, self.w.host, home=self.w.home, repo=checkout).write_tool_pointer()

    def tool_exits(self, code: int) -> str:
        """The checkout's bin/gameport: prints its arguments, then exits with code."""
        tool = os.path.join(self.checkout, "bin", "gameport")
        os.makedirs(os.path.dirname(tool), exist_ok=True)
        with open(tool, "w", encoding="utf-8") as handle:
            handle.write(f'#!/bin/sh\nprintf "%s|" "$@"\nexit {code}\n')
        os.chmod(tool, 0o755)
        return tool

    def open_launcher(self) -> tuple[int, list[list[str]], str]:
        """(exit status, the alerts it showed, what the tool printed)."""
        exe = os.path.join(self.app, "Contents", "MacOS", "launcher")
        with open(exe, "rb") as built, open(self.binary, "rb") as source:
            self.assertEqual(built.read(), source.read(), "the bundle holds the built launcher")
        result = subprocess.run([exe], capture_output=True, text=True, timeout=60, env=FINDER_ENV)
        alerts = [line.split("\t")[1:] for line in result.stderr.splitlines() if line.startswith("alert\t")]
        return result.returncode, alerts, result.stdout

    def test_the_tool_runs_and_its_status_comes_back_without_an_alert(self) -> None:
        self.assertEqual(self.open_launcher(), (0, [], "game|launch|demo|--from-launcher|"))
        self.tool_exits(83)
        self.assertEqual(self.open_launcher(), (83, [], "game|launch|demo|--from-launcher|"))

    def test_a_moved_checkout_shows_the_missing_alert_until_setup_rewrites_the_pointer(self) -> None:
        tree = launcher.tree_sha256(self.app)
        moved = self.checkout + " moved"
        os.rename(self.checkout, moved)
        self.assertEqual(self.open_launcher(), (93, [TOOL_MISSING], ""))
        self.point_at(moved)
        self.assertEqual(self.open_launcher(), (0, [], "game|launch|demo|--from-launcher|"))
        self.assertEqual(launcher.tree_sha256(self.app), tree, "the bundle itself never changes")

    def test_a_deleted_checkout_shows_the_missing_alert(self) -> None:
        remove_tree(self.checkout)
        self.assertEqual(self.open_launcher(), (93, [TOOL_MISSING], ""))

    def test_the_shell_exit_codes_126_and_127_show_the_missing_alert(self) -> None:
        os.chmod(self.tool_exits(0), 0o644)
        self.assertEqual(self.open_launcher(), (93, [TOOL_MISSING], ""))
        for code in (126, 127):
            self.tool_exits(code)
            self.assertEqual(self.open_launcher(), (93, [TOOL_MISSING], "game|launch|demo|--from-launcher|"))

    def test_a_missing_pointer_shows_the_missing_alert_and_runs_nothing(self) -> None:
        os.unlink(self.pointer)
        self.assertEqual(self.open_launcher(), (93, [TOOL_MISSING], ""))


if __name__ == "__main__":
    unittest.main()
