"""`gameport setup --offline DIR` through cli.main takes both pinned archives, the runtime's and llvm-mingw's,
from the download cache or DIR, and never runs curl (DESIGN.md 3.2).

SetupCase otherwise stands in for gameport.helpers; here the real module builds the test programs and the
launcher binary from a stand-in llvm-mingw archive (same URL, top folder and compiler as the pin): GPHost
extracts it, and the compilers this host emulates write their -o file.
"""

from __future__ import annotations

import hashlib
import io
import os
import sys
import tarfile
from typing import Any

from tests.support.tmproots import make_dir
from tests.unit.test_runtime import CURL, RUNTIME_ID, write
from tests.unit.test_setup_cmd import SetupCase, SetupHost

from gameport import helpers, helpers_build, runtime

SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk"
COMPILERS = ("x86_64-w64-mingw32-clang", "clang")


class BuildingHost(SetupHost):
    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        built = os.path.basename(argv[0]) in COMPILERS
        if argv[0] != helpers_build.XCRUN and not built:
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        if not built:
            return 0, f"{SDK}\n".encode(), b"", False
        out = argv[argv.index("-o") + 1]
        write(out, b"MZ built")
        os.chmod(out, 0o755)
        return 0, b"", b"", False


class OfflineSetupTest(SetupCase):
    def setUp(self) -> None:
        super().setUp()
        sys.modules["gameport.helpers"] = helpers
        write(os.path.join(self.dev, "usr", "bin", "clang"), b"clang")
        row = dict(self.doc["llvm_mingw"])
        self.archive = os.path.join(make_dir(self, "llvm"), os.path.basename(row["url"]))
        with tarfile.open(self.archive, "w:xz") as tar:
            data = b"#!/bin/sh\n"
            info = tarfile.TarInfo(f"{row['top_dir']}/{row['compiler']}")
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
        with open(self.archive, "rb") as handle:
            self.blob = handle.read()
        self.doc["llvm_mingw"] = dict(row, size=len(self.blob), sha256=hashlib.sha256(self.blob).hexdigest())
        self.offline = make_dir(self, "offline")
        write(os.path.join(self.offline, "Libraries.tar.gz"), max(self.served.values(), key=len))
        self.served = {row["url"]: self.blob}

    def build_host(self, **kwargs: Any) -> SetupHost:  # type: ignore[override]
        host = BuildingHost(self.scenarios, mac=self.mac, dev_dir=self.dev, **kwargs)
        host.served.update(self.served)
        host.curl_failures = [(6, 0)] * 10
        host.images.update(self.images)
        host.xattrs = self.xattrs
        self.hosts.append(host)
        return host

    def offer_llvm_mingw(self) -> None:
        write(os.path.join(self.offline, os.path.basename(self.archive)), self.blob)

    def curls(self) -> list[list[str]]:
        return [argv for argv in self.commands() if argv[0] == CURL]

    def test_both_archives_come_from_the_offline_folder(self) -> None:
        self.offer_llvm_mingw()
        code, env = self.setup("--no-gptk", "--offline", os.path.relpath(self.offline, self.r.base))
        self.assertEqual(code, 0, env)
        self.assertEqual(self.curls(), [], "--offline never downloads")
        for name in helpers_build.NAMES:
            self.assertTrue(helpers.helper_path(self.r.root, name), name)
        self.assertEqual(self.state().manifest().find("helpers")["kind"], "dir")

    def test_without_llvm_mingw_in_the_folder_setup_stops_with_50(self) -> None:
        code, env = self.setup("--no-gptk", "--offline", self.offline)
        self.assertEqual((code, env["name"]), (50, "NETWORK"), env)
        self.assertIn("offline: llvm-mingw 20261104 is not in the download cache or in", env["message"])
        self.assertEqual(self.curls(), [])
        runtime_entry = self.state().manifest().find(runtime.manifest_id(RUNTIME_ID))
        self.assertIsNotNone(runtime_entry, "the runtime came from the folder")

    def test_the_dry_run_says_where_llvm_mingw_comes_from(self) -> None:
        code, env = self.setup("--dry-run", "--no-gptk", "--offline", self.offline)
        self.assertEqual(code, 0, env)
        plan = next(step["plan"] for step in env["data"]["steps"] if step["name"] == "helpers")
        self.assertIn("take the pinned llvm-mingw from the download cache or the --offline folder", plan)
        self.assertEqual(self.curls(), [])
