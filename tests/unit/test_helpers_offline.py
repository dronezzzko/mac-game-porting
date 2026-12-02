"""The helpers build in a `setup --offline DIR` run: llvm-mingw comes from the download cache or DIR (as
typed, from the folder setup ran in, ~ expanded), never over the network (DESIGN.md 3.2). Other runs fetch
it."""

from __future__ import annotations

import os
import types

from tests.support.tmproots import make_dir
from tests.unit.test_helpers import ARCHIVE, BuildCase

from gameport import download, helpers, helpers_build
from gameport.errors import GameportError

CURL = "/usr/bin/curl"


class OfflineBuildTest(BuildCase):
    def offline_ctx(self, folder: str, *, dry_run: bool = False) -> types.SimpleNamespace:
        ctx = self.ctx(dry_run=dry_run)
        ctx.args = types.SimpleNamespace(offline=folder)
        ctx.cwd, ctx.home = self.r.base, self.r.home
        return ctx

    def offered(self, folder: str) -> str:
        path = os.path.join(folder, os.path.basename(self.row["url"]))
        with open(path, "wb") as handle:
            handle.write(ARCHIVE)
        return path

    def curls(self, ctx: types.SimpleNamespace) -> list[list[str]]:
        return [argv for argv in ctx.host.commands() if argv[0] == CURL]

    def test_the_toolchain_comes_from_the_offline_folder(self) -> None:
        archive = self.offered(make_dir(self, "offline"))
        ctx = self.offline_ctx(os.path.relpath(os.path.dirname(archive), self.r.base))
        result = helpers.ensure_built(ctx)
        self.assertEqual(self.curls(ctx), [], "--offline never downloads")
        tar = next(argv for argv in ctx.host.commands() if argv[0] == helpers_build.TAR)
        self.assertEqual(tar[1:4], ["-x", "-f", archive])
        self.assertEqual(sorted(result["programs"]), sorted(helpers_build.NAMES))

    def test_a_folder_under_the_home_folder(self) -> None:
        folder = os.path.join(self.r.home, "offline")
        os.makedirs(folder)
        archive = self.offered(folder)
        ctx = self.offline_ctx("~/offline")
        helpers.ensure_built(ctx)
        self.assertEqual(self.curls(ctx), [])
        tar = next(argv for argv in ctx.host.commands() if argv[0] == helpers_build.TAR)
        self.assertEqual(tar[3], archive)

    def test_the_download_cache_counts_offline_too(self) -> None:
        cached = download.cached_path(self.r.root, self.row["sha256"])
        os.makedirs(os.path.dirname(cached))
        with open(cached, "wb") as handle:
            handle.write(ARCHIVE)
        ctx = self.offline_ctx(make_dir(self, "empty"))
        helpers.ensure_built(ctx)
        self.assertEqual(self.curls(ctx), [])
        tar = next(argv for argv in ctx.host.commands() if argv[0] == helpers_build.TAR)
        self.assertEqual(tar[3], cached)

    def test_nothing_offline_is_network_50_and_no_curl(self) -> None:
        ctx = self.offline_ctx(make_dir(self, "empty"))
        with self.assertRaises(GameportError) as caught:
            helpers.ensure_built(ctx)
        err = caught.exception
        self.assertEqual((err.code, err.name, err.step), (50, "NETWORK", "helpers-toolchain"))
        self.assertIn("offline: llvm-mingw 20261104 is not in the download cache or in", err.message)
        self.assertIn("rerun without --offline", err.next_step_dict()["text"])
        self.assertEqual(self.curls(ctx), [])

    def test_the_plan_says_where_llvm_mingw_comes_from(self) -> None:
        offline = helpers.ensure_built(
            self.offline_ctx(make_dir(self, "offline"), dry_run=True), mode="dry_run"
        )
        online = helpers.ensure_built(self.ctx(dry_run=True), mode="dry_run")
        plans = [
            {s["name"]: s.get("plan") for s in summary["steps"]}["helpers-toolchain"]
            for summary in (offline, online)
        ]
        self.assertEqual(
            plans,
            ["take llvm-mingw 20261104 from the download cache or the --offline folder (sha256-checked) and "
             "extract it", "download llvm-mingw 20261104 (sha256-checked) and extract it"],
        )  # fmt: skip
