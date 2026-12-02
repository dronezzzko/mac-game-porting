"""Test programs and the launcher binary: the pinned llvm-mingw fetched and extracted under the root, the four
programs built with the verify.sh sources, libraries and -O2 -Wall -Wextra -Werror, the toolchain deleted,
the launcher binary built once with the CLT clang; gp-winlist's window list (spike-127, spike-148)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import types
import unittest
from typing import Any
from unittest import mock

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_dir, make_roots
from tests.unit.bottlekit import GPTK_ENGINE, World

from gameport import helpers, helpers_build, layout, pins
from gameport.errors import REPO_DIR, GameportError
from gameport.state import State

ARCHIVE = b"llvm-mingw archive stand-in"
SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk"
SIGN_IN = (
    'window pid=88 visible=1 rect=610,335,1310,775 class="SDL_app" title="Sign in to Steam" '
    'image="C:\\Program Files (x86)\\Steam\\bin\\cef\\cef.win64\\steamwebhelper.exe"'
)
GAME = (
    'window pid=91 visible=1 rect=0,0,1280,720 class="UnityWndClass" title="Desperados III" '
    'image="C:\\Games\\Desperados 3 Demo\\Desperados III.exe"'
)


def make_helpers(root: str, names: tuple[str, ...] = helpers_build.NAMES, *, launcher: bool = True) -> str:
    """A finished helpers build for the current key (and the launcher binary), without any compiler."""
    folder = layout.helpers_dir(root, helpers_build.build_key())
    os.makedirs(folder, exist_ok=True)
    programs = {}
    for name in names:
        data = f"MZ built {name}".encode()
        with open(helpers_build.exe_path(folder, name), "wb") as handle:
            handle.write(data)
        programs[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    with open(os.path.join(folder, helpers_build.BUILD_JSON), "w", encoding="utf-8") as handle:
        json.dump({"schema": 1, "programs": programs}, handle)
    if launcher:
        path = helpers_build.launcher_path(root)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(b"launcher binary")
    return folder


def _out(argv: list[str]) -> str:
    return argv[argv.index("-o") + 1]


class BuildHost(FakeHost):
    """curl serves ARCHIVE, tar unpacks a compiler, the compilers write their -o file; FakeHost scenarios
    win."""

    def __init__(self, *args: Any, dev: str, top: str, fail: tuple[str, ...] = (), **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.dev, self.top, self.fail = dev, top, fail

    @staticmethod
    def free_bytes(path: str) -> int:
        return 10**12

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        if any(s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios):
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        record = {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        tool = os.path.basename(argv[0])
        if argv[0] == "/usr/bin/curl":
            self.calls.append(record)
            with open(_out(argv), "wb") as handle:
                handle.write(ARCHIVE)
            return 0, b"", b"", False
        if argv[0] == "/usr/bin/tar":
            self.calls.append(record)
            compiler = os.path.join(argv[argv.index("-C") + 1], self.top, "bin", "x86_64-w64-mingw32-clang")
            os.makedirs(os.path.dirname(compiler))
            with open(compiler, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n")
            return 0, b"", b"", False
        if argv[0] == "/usr/bin/xcode-select":
            self.calls.append(record)
            return 0, f"{self.dev}\n".encode(), b"", False
        if argv[0] == "/usr/bin/xcrun":
            self.calls.append(record)
            return 0, f"{SDK}\n".encode(), b"", False
        if tool in ("x86_64-w64-mingw32-clang", "clang"):
            self.calls.append(record)
            name = os.path.basename(_out(argv)).replace(".partial", "")
            if any(name.startswith(f) for f in self.fail):
                return 1, b"", f"error: {name}: unknown type name\n".encode(), False
            with open(_out(argv), "wb") as handle:
                handle.write(f"built {name}".encode())
            return 0, b"", b"", False
        return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)


class BuildCase(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.dev = make_dir(self, "clt")
        os.makedirs(os.path.join(self.dev, "usr", "bin"))
        with open(os.path.join(self.dev, "usr", "bin", "clang"), "w", encoding="utf-8") as handle:
            handle.write("clang")
        real = pins.load()
        self.row = dict(real["llvm_mingw"], size=len(ARCHIVE), sha256=hashlib.sha256(ARCHIVE).hexdigest())
        patcher = mock.patch.object(pins, "load", return_value={**real, "llvm_mingw": self.row})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.failing: tuple[str, ...] = ()

    def ctx(self, *, dry_run: bool = False) -> types.SimpleNamespace:
        host = BuildHost(
            root=self.r.root,
            home=self.r.home,
            environ={"HOME": self.r.home},
            dev=self.dev,
            top=self.row["top_dir"],
            fail=self.failing,
            dry_run=dry_run,
        )
        state = State(self.r.root, host, home=self.r.home)
        if not dry_run:
            state.ensure_layout()
        return types.SimpleNamespace(state=state, host=host, ui=None, log=None)

    def toolchain(self) -> str:
        return helpers_build.toolchain_dir(self.r.root, self.row)


class EnsureBuiltTest(BuildCase):
    def test_fetch_extract_build_prune_and_launcher(self) -> None:
        ctx = self.ctx()
        result = helpers.ensure_built(ctx)
        argvs = ctx.host.commands()
        curl = next(a for a in argvs if a[0] == "/usr/bin/curl")
        self.assertEqual(curl[1:4], ["-fL", "--proto", "=https"])
        self.assertEqual(curl[-1], self.row["url"])
        tar = next(a for a in argvs if a[0] == "/usr/bin/tar")
        cached = os.path.join(layout.downloads_dir(self.r.root), self.row["sha256"])
        self.assertEqual(tar[1:4], ["-x", "-f", cached])
        builds = [a for a in argvs if os.path.basename(a[0]) == "x86_64-w64-mingw32-clang"]
        compiler = os.path.join(self.toolchain(), self.row["top_dir"], self.row["compiler"])
        testprogs = os.path.join(REPO_DIR, "testprogs")
        self.assertEqual({a[0] for a in builds}, {compiler}, "the compiler is called by its absolute path")
        tails = {os.path.basename(a[a.index("-o") + 1]): a[a.index("-o") + 2 :] for a in builds}
        self.assertEqual(
            tails,
            {
                "gp-d3d11-smoke.exe": [
                    f"{testprogs}/d3d11_smoke.c",
                    f"{testprogs}/common.c",
                    "-ld3d11",
                    "-ldxgi",
                ],
                "gp-d3d12-smoke.exe": [
                    f"{testprogs}/d3d12_smoke.c",
                    f"{testprogs}/common.c",
                    "-ld3d12",
                    "-ldxgi",
                ],
                "gp-mf-smoke.exe": [f"{testprogs}/mf_smoke.c", "-lmfplat", "-lmfuuid", "-lole32"],
                "gp-winlist.exe": [f"{testprogs}/winlist.c"],
            },
        )
        self.assertTrue(all(a[1:5] == ["-O2", "-Wall", "-Wextra", "-Werror"] for a in builds))
        clang = next(a for a in argvs if os.path.basename(a[0]) == "clang")
        self.assertEqual(clang[0], os.path.join(self.dev, "usr", "bin", "clang"))
        self.assertEqual(
            clang[1:12],
            ["-O2", "-Wall", "-Wextra", "-Werror", "-mmacosx-version-min=15.0", "-arch", "arm64",
             "-isysroot", SDK, "-framework", "CoreFoundation"],
        )  # fmt: skip
        self.assertEqual(clang[-1], os.path.join(REPO_DIR, "launcher", "launcher.c"))
        folder = layout.helpers_dir(self.r.root, helpers_build.build_key())
        self.assertEqual(result["helpers"], folder)
        self.assertEqual(sorted(result["programs"]), sorted(helpers_build.NAMES))
        for name in helpers_build.NAMES:
            self.assertEqual(helpers.helper_path(self.r.root, name), helpers_build.exe_path(folder, name))
        with open(os.path.join(folder, "build.json"), encoding="utf-8") as handle:
            record = json.load(handle)
        self.assertEqual(record["toolchain"], {"version": "20261104", "sha256": self.row["sha256"]})
        self.assertFalse(os.path.exists(self.toolchain()), "the toolchain is deleted after the build")
        self.assertFalse(result["toolchain"]["kept"])
        launcher = helpers.launcher_binary(ctx)
        self.assertEqual((result["launcher"], os.path.basename(launcher)), (launcher, "launcher"))
        self.assertIn(os.path.join("cache", "launcher"), launcher)
        ids = {e["id"] for e in ctx.state.manifest(reload=True).entries}
        self.assertTrue({"helpers", "launcher-binary"} <= ids)
        self.assertFalse(os.listdir(layout.tmp_dir(self.r.root)), "no staging is left")

    def test_rerun_is_a_no_op(self) -> None:
        helpers.ensure_built(self.ctx())
        ctx = self.ctx()
        result = helpers.ensure_built(ctx)
        self.assertEqual(ctx.host.commands(), [])
        self.assertEqual({s["status"] for s in result["steps"]}, {"skipped"})

    def test_keep_toolchain(self) -> None:
        result = helpers.ensure_built(self.ctx(), keep_toolchain=True)
        self.assertTrue(result["toolchain"]["kept"])
        self.assertTrue(
            os.path.isfile(os.path.join(self.toolchain(), self.row["top_dir"], self.row["compiler"]))
        )
        ctx = self.ctx()
        helpers.ensure_built(ctx)
        self.assertFalse(os.path.exists(self.toolchain()), "a later run without the flag deletes it")

    def test_check_and_dry_run_change_nothing(self) -> None:
        with self.assertRaises(GameportError) as caught:
            helpers.ensure_built(self.ctx(dry_run=True), mode="check")
        self.assertEqual((caught.exception.code, caught.exception.name), (3, "PENDING"))
        summary = helpers.ensure_built(self.ctx(dry_run=True), mode="dry_run")
        self.assertEqual(summary["pending"], ["helpers-toolchain", "helpers-build", "launcher-binary"])
        self.assertFalse(os.path.exists(layout.helpers_dir(self.r.root, helpers_build.build_key())))
        helpers.ensure_built(self.ctx())
        self.assertEqual(helpers.ensure_built(self.ctx(dry_run=True), mode="check")["pending"], [])

    def test_compile_failure_is_selftest_failed(self) -> None:
        self.failing = ("gp-d3d12-smoke",)
        with self.assertRaises(GameportError) as caught:
            helpers.ensure_built(self.ctx())
        err = caught.exception
        self.assertEqual((err.code, err.name, err.step), (85, "SELFTEST_FAILED", "helpers-build"))
        self.assertIn("unknown type name", "\n".join(err.evidence))
        self.assertIsNone(helpers.helper_path(self.r.root, "gp-d3d12-smoke"))
        self.assertEqual(os.listdir(layout.tmp_dir(self.r.root)), [], "staging is removed")

    def test_launcher_failure_is_launcher_failed(self) -> None:
        self.failing = ("launcher",)
        with self.assertRaises(GameportError) as caught:
            helpers.ensure_built(self.ctx())
        self.assertEqual((caught.exception.code, caught.exception.name), (87, "LAUNCHER_FAILED"))
        self.assertTrue(os.path.isfile(helpers.helper_path(self.r.root, "gp-winlist") or ""))
        self.assertFalse(os.path.exists(helpers_build.launcher_path(self.r.root) + ".partial"))

    def test_launcher_binary_alone_builds_once(self) -> None:
        ctx = self.ctx()
        path = helpers.launcher_binary(ctx)
        self.assertEqual(sum(1 for a in ctx.host.commands() if os.path.basename(a[0]) == "clang"), 1)
        again = self.ctx()
        self.assertEqual(helpers.launcher_binary(again), path)
        self.assertEqual(again.host.commands(), [])

    def test_missing_clt_clang_is_clt_unavailable(self) -> None:
        os.remove(os.path.join(self.dev, "usr", "bin", "clang"))
        with self.assertRaises(GameportError) as caught:
            helpers.launcher_binary(self.ctx())
        self.assertEqual(caught.exception.code, 42)

    def test_helper_path_any_build(self) -> None:
        self.assertIsNone(helpers.helper_path(self.r.root, "gp-winlist", any_build=True))
        old = os.path.join(layout.helpers_dir(self.r.root, "0000000000000000-1111111111111111"))
        os.makedirs(old)
        for name in helpers_build.NAMES:
            with open(helpers_build.exe_path(old, name), "wb") as handle:
                handle.write(b"MZ")
        with open(os.path.join(old, "build.json"), "w", encoding="utf-8") as handle:
            handle.write("{}")
        self.assertIsNone(helpers.helper_path(self.r.root, "gp-winlist"))
        self.assertEqual(
            helpers.helper_path(self.r.root, "gp-winlist", any_build=True), f"{old}/gp-winlist.exe"
        )
        with self.assertRaises(ValueError):
            helpers.helper_path(self.r.root, "gp-unknown")


class RecipeTest(unittest.TestCase):
    def test_sources_and_libraries_match_verify_sh(self) -> None:
        with open(os.path.join(REPO_DIR, "tools", "verify.sh"), encoding="utf-8") as handle:
            lines = re.findall(r"^\s*mingw (gp-\S+)\.exe (.*)$", handle.read(), re.M)
        expected = {
            name: tuple(w.replace("testprogs/", "") for w in rest.split() if not w.startswith("-l"))
            for name, rest in lines
        }
        libs = {name: tuple(w for w in rest.split() if w.startswith("-l")) for name, rest in lines}
        self.assertEqual(expected, {p.name: p.sources for p in helpers_build.PROGRAMS})
        self.assertEqual(libs, {p.name: p.libs for p in helpers_build.PROGRAMS})

    def test_build_testprogs_script_uses_the_same_recipe(self) -> None:
        with open(os.path.join(REPO_DIR, "tools", "build-testprogs.sh"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("-O2 -Wall -Wextra -Werror", text)
        for program in helpers_build.PROGRAMS:
            words = " ".join([*(f"testprogs/{s}" for s in program.sources), *program.libs])
            self.assertIn(f"build {program.name}.exe {words}".rstrip(), text)

    def test_source_hash_follows_the_sources(self) -> None:
        folder = make_dir(self, "testprogs")
        for name in ("common.c", "common.h", "d3d11_smoke.c", "d3d12_smoke.c", "mf_smoke.c", "winlist.c"):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                handle.write(name)
        first = helpers_build.source_sha256(folder)
        with open(os.path.join(folder, "winlist.c"), "a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertNotEqual(first, helpers_build.source_sha256(folder))


class WindowsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle("store-steam", engine_id=GPTK_ENGINE, exe=None, kind="store")
        self.argv = [os.path.join(layout.engine_dir(self.w.root, GPTK_ENGINE), "wine", "bin", "wine")]
        self.argv.append("C:\\gameport\\bin\\gp-winlist.exe")

    def test_parse_measured_lines(self) -> None:
        hidden = 'window pid=5 visible=0 rect=0,0,0,0 class="" title="" image=""'
        text = f"{SIGN_IN}\r\n{GAME}\r\n{hidden}\nwindows=3\n"
        found = helpers.parse_winlist(text)
        self.assertEqual(
            found[0],
            {"pid": 88, "visible": True, "rect": [610, 335, 1310, 775], "class": "SDL_app",
             "title": "Sign in to Steam",
             "image": "C:\\Program Files (x86)\\Steam\\bin\\cef\\cef.win64\\steamwebhelper.exe"},
        )  # fmt: skip
        self.assertEqual(helpers.image_name(found[0]), "steamwebhelper.exe")
        self.assertEqual((found[1]["title"], found[1]["class"]), ("Desperados III", "UnityWndClass"))
        self.assertEqual((found[2]["visible"], helpers.has_area(found[2])), (False, False))
        quoted = helpers.parse_winlist(
            'window pid=1 visible=1 rect=0,0,9,9 class="C" title="He said "hi"" image="x"'
        )
        self.assertEqual(quoted[0]["title"], 'He said "hi"')

    def test_without_the_helper_the_list_is_empty(self) -> None:
        self.assertEqual(helpers.windows(self.w.ctx, "store-steam"), [])

    def test_runs_gp_winlist_inside_the_bottle(self) -> None:
        make_helpers(self.w.root)
        self.w.host.add(self.argv, stdout=f"{SIGN_IN}\nwindows=1\n")
        found = helpers.windows(self.w.ctx, "store-steam")
        self.assertEqual([w["title"] for w in found], ["Sign in to Steam"])
        call = next(c for c in self.w.host.calls if c["argv"][:2] == self.argv)
        self.assertEqual(call["env"]["WINEPREFIX"], layout.bottle_prefix(self.w.root, "store-steam"))
        copy = os.path.join(layout.bottle_tool_dir(self.w.root, "store-steam", "bin"), "gp-winlist.exe")
        with open(copy, "rb") as handle:
            self.assertEqual(handle.read(), b"MZ built gp-winlist")

    def test_a_failing_helper_gives_an_empty_list(self) -> None:
        make_helpers(self.w.root)
        self.w.host.add(self.argv, rc=1, stderr="err:module:import_dll failed\n")
        self.assertEqual(helpers.windows(self.w.ctx, "store-steam", all_windows=True), [])
        call = next(c for c in self.w.host.calls if c["argv"][:2] == self.argv)
        self.assertEqual(call["argv"][2:], ["--all"])

    def test_doctor_checks(self) -> None:
        names = [(c.name, c.status) for c in helpers.doctor_checks(self.w.ctx)]
        self.assertEqual(names, [("helpers", "fail"), ("launcher-binary", "fail")])
        folder = make_helpers(self.w.root)
        self.assertEqual({c.status for c in helpers.doctor_checks(self.w.ctx)}, {"ok"})
        with open(helpers_build.exe_path(folder, "gp-mf-smoke"), "ab") as handle:
            handle.write(b"changed")
        first = helpers.doctor_checks(self.w.ctx)[0]
        self.assertEqual((first.status, first.error), ("fail", "SELFTEST_FAILED"))
        self.assertIn("gp-mf-smoke", first.detail)
