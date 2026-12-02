"""Windows dependencies (DESIGN 7.6, D16): only the data/deps.json allowlist, the game's own VC++ installer
first, winetricks from homebrew/core with the bottle's environment, a pre-deps snapshot and a ledger change
that `game undo` reverts, DEPENDENCY_FAILED (82) with the bottle rolled back, and a licence (Microsoft's, for
corefonts, vcrun2022 and d3dcompiler_47) accepted only at the prompt or with --accept-installer-eula, never
silently (NEEDS_INSTALLER_EULA, 25). The game is ported first with `gameport port`, so its location comes from
the port record."""

from __future__ import annotations

import io
import os
import types
import unittest
from typing import Any
from unittest import mock

from tests.unit.bottlekit import GPTK_ENGINE
from tests.unit.portkit import BREW_LIST, D3D11, WINETRICKS, PortWorld

from gameport import changes, deps, gptk_license, layout, ledger, snapshots
from gameport.errors import REPO_DIR, GameportError
from gameport.state import State
from gameport.ui import UI

REDIST = "_CommonRedist/vcredist/2019"


class DepsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = PortWorld(self)
        files = {
            "Game.exe": D3D11,
            f"{REDIST}/VC_redist.x64.exe": b"vc x64",
            f"{REDIST}/VC_redist.x86.exe": b"vc",
        }
        self.folder = self.p.game(files)
        code, env, _ = self.p.port("--yes", "--", self.folder)
        self.assertEqual(code, 0, env)
        self.fonts = self.p.drive_c("my-game", "windows", "Fonts", "arial.ttf")

    def ctx(self, typed: str | None = None) -> Any:
        """A context without a terminal, or with one where the user types `typed`."""
        host = self.p.factory(root=self.p.root, home=self.p.home, environ=self.p.env)
        state = State(self.p.root, host, home=self.p.home)
        self.err = io.StringIO()
        terminal = {"interactive": True, "stdin": io.StringIO(typed)} if typed is not None else {}
        ui = UI(stdout=io.StringIO(), stderr=self.err, **terminal)
        return types.SimpleNamespace(
            state=state, host=host, ui=ui, log=None, root=self.p.root, home=self.p.home
        )

    def winetricks(self, verb: str, rc: int = 0, *, version: str = "winetricks 20260125\n") -> None:
        self.p.scenarios += [
            {"argv_prefix": BREW_LIST, "rc": 0 if version else 1, "stdout": version},
            {"argv_prefix": [WINETRICKS, "-q", verb], "rc": rc, "stdout": f"Executing load_{verb}\n"},
        ]

        def fonts(argv: list[str], env: dict[str, str]) -> None:
            os.makedirs(os.path.dirname(self.fonts), exist_ok=True)
            with open(self.fonts, "wb") as handle:
                handle.write(b"font")

        self.p.run_hooks[WINETRICKS] = fonts

    def failure(self, func: Any, *args: Any) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            func(*args)
        return caught.exception

    @staticmethod
    def accepted(ctx: Any, verb: str) -> dict[str, Any]:
        """`game deps my-game add VERB --accept-installer-eula`, as the user typed it."""
        return deps.add_dep(ctx, "my-game", verb, accept_license=True)

    def assert_nothing_changed(self, ctx: Any) -> None:
        self.assertEqual(
            (ledger.changes(ctx.state, "my-game"), snapshots.names(self.p.root, "my-game")), ([], [])
        )
        self.assertEqual([c for c in ctx.host.calls if c["argv"][0] == WINETRICKS], [])
        self.assertEqual(gptk_license.acceptances(self.p.root), [])

    def test_a_licence_is_never_accepted_silently(self) -> None:
        """Without a terminal and without --accept-installer-eula, a verb under Microsoft's licence stops with
        25 before anything changes, naming the licence and the exact command that accepts it."""
        for verb in ("corefonts", "vcrun2022", "d3dcompiler_47"):
            with self.subTest(verb=verb):
                self.winetricks(verb)
                ctx = self.ctx()
                err = self.failure(deps.add_dep, ctx, "my-game", verb)
                self.assertEqual((err.name, err.code), ("NEEDS_INSTALLER_EULA", 25))
                lic = err.data["license"]
                self.assertIn("Microsoft", lic["name"])
                self.assertIn(lic["name"], err.message)
                command = f"gameport game deps my-game add {verb} --accept-installer-eula"
                self.assertEqual(err.next_step_dict()["command"], command)
                self.assert_nothing_changed(ctx)
                wine = layout.engine_wine(self.p.root, GPTK_ENGINE)
                self.assertEqual([c for c in ctx.host.calls if c["argv"][0] == wine], [])

    def test_the_flag_accepts_the_licence_and_records_it(self) -> None:
        self.winetricks("corefonts")
        result = self.accepted(self.ctx(), "corefonts")
        (item,) = gptk_license.acceptances(self.p.root)
        self.assertEqual(result["license"], item)
        self.assertEqual(
            (item["kind"], item["game"], item["verb"], item["via"]),
            ("dependency-license", "my-game", "corefonts", "flag"),
        )
        eula = "Microsoft's End-User License Agreement for its TrueType core fonts"
        self.assertEqual(item["license"], eula)
        self.assertTrue(item["accepted_at"])
        self.assertIn("accepted with --accept-installer-eula", self.err.getvalue())

    def test_accept_typed_at_the_prompt(self) -> None:
        ctx = self.ctx(typed="accept\n")
        result = deps.add_dep(ctx, "my-game", "vcrun2022")
        self.assertEqual(result["source"], "bundled")
        shown = self.err.getvalue()
        self.assertIn("the Microsoft Software License Terms of the Visual C++ Redistributable", shown)
        self.assertIn("https://aka.ms/VCRedistLicense", shown)
        self.assertIn("Type accept to confirm", shown)
        (item,) = gptk_license.acceptances(self.p.root)
        self.assertEqual((item["via"], item["installer"]), ("prompt", "VC_redist.x64.exe"))

    def test_only_terms_with_a_text_to_read_are_called_a_licence_to_read_and_accept(self) -> None:
        """LIC-08: the prompt ends "Installing it accepts that licence." and the next step says "Read the
        licence" only for terms the user can read first; d3dcompiler_47's copy carries no licence text, so its
        prompt and next step say that instead."""
        for verb, readable in (("corefonts", True), ("vcrun2022", True), ("d3dcompiler_47", False)):
            with self.subTest(verb=verb):
                self.winetricks(verb)
                ctx = self.ctx(typed="no\n")
                err = self.failure(deps.add_dep, ctx, "my-game", verb)
                self.assertEqual((err.name, err.code), ("NEEDS_INSTALLER_EULA", 25))
                shown = " ".join(self.err.getvalue().split())
                text = err.next_step_dict()["text"]
                self.assertEqual("Installing it accepts that licence." in shown, readable, shown)
                self.assertEqual(text.startswith("Read the licence, then type accept"), readable, text)
                self.assertEqual("There is no licence text to read" in shown, not readable, shown)
                self.assertEqual(text.startswith("There is no licence text to read"), not readable, text)
                self.assert_nothing_changed(ctx)

    def test_anything_else_typed_is_no(self) -> None:
        self.winetricks("corefonts")
        ctx = self.ctx(typed="yes\n")
        err = self.failure(deps.add_dep, ctx, "my-game", "corefonts")
        self.assertEqual((err.name, err.code), ("NEEDS_INSTALLER_EULA", 25))
        self.assertIn("was not accepted", err.message)
        self.assert_nothing_changed(ctx)

    def test_open_licensed_fonts_need_no_acceptance(self) -> None:
        self.winetricks("cjkfonts")
        ctx = self.ctx()
        result = deps.add_dep(ctx, "my-game", "cjkfonts")
        self.assertEqual((result["source"], result["license"]), ("winetricks", None))
        self.assertEqual(gptk_license.acceptances(self.p.root), [])

    def test_every_licence_traces_to_the_fact_log(self) -> None:
        with open(os.path.join(REPO_DIR, "docs", "research", "FACTS.md"), encoding="utf-8") as handle:
            facts = handle.read()
        licensed = {}
        for spec in deps._data()["verbs"]:
            lic = spec.get("license")
            if lic is None:
                continue
            licensed[spec["verb"]] = lic
            self.assertTrue(lic["name"] and lic["facts"], spec["verb"])
            for fact in lic["facts"]:
                self.assertTrue(f"| {fact} |" in facts, f"{spec['verb']}: {fact} is not in FACTS.md")
            if lic.get("url"):
                self.assertIn(lic["url"], facts)
        self.assertEqual(sorted(licensed), ["corefonts", "d3dcompiler_47", "vcrun2022"])

    def test_a_winetricks_verb_is_one_recorded_change_that_undo_reverts(self) -> None:
        self.winetricks("corefonts")
        ctx = self.ctx()
        result = deps.add_dep(ctx, "my-game", "corefonts", accept_license=True)
        self.assertEqual(
            (result["source"], result["result"], result["verb"]), ("winetricks", "pending", "corefonts")
        )
        (call,) = [c for c in ctx.host.calls if c["argv"][0] == WINETRICKS]
        self.assertEqual(call["argv"], [WINETRICKS, "-q", "corefonts"])
        self.assertEqual(call["env"]["WINE"], layout.engine_wine(self.p.root, GPTK_ENGINE))
        self.assertEqual(call["env"]["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin")
        self.assertEqual(call["env"]["WINEPREFIX"], layout.bottle_prefix(self.p.root, "my-game"))
        entry = ledger.pending(ctx.state, "my-game")
        self.assertEqual((entry["kind"], entry["key"]), ("deps", "corefonts"))
        self.assertEqual(entry["undo"], [{"op": "snapshot", "name": result["snapshot"]}])
        self.assertIn(result["snapshot"], snapshots.names(self.p.root, "my-game"))
        with open(result["log"], encoding="utf-8") as handle:
            self.assertIn("rc 0", handle.read())
        self.assertTrue(os.path.isfile(self.fonts))
        changes.undo_last(ctx, "my-game", confirm=["my-game"])
        self.assertFalse(os.path.exists(self.fonts), "undo restored the pre-deps snapshot")
        self.assertEqual(ledger.changes(ctx.state, "my-game")[-1]["result"], "undone")

    def test_the_games_own_vc_redist_comes_first(self) -> None:
        ctx = self.ctx()
        result = deps.add_dep(ctx, "my-game", "vcrun2022", accept_license=True)
        self.assertEqual(result["source"], "bundled")
        wine = layout.engine_wine(self.p.root, GPTK_ENGINE)
        ran = [c["argv"] for c in ctx.host.calls if c["argv"][0] == wine and "installers" in c["argv"][1]]
        self.assertEqual(
            ran,
            [[wine, "C:\\gameport\\installers\\deps\\VC_redist.x64.exe", "/install", "/quiet", "/norestart"]],
        )
        self.assertEqual([c for c in ctx.host.calls if c["argv"][0] in (WINETRICKS, BREW_LIST[0])], [])
        staged = layout.bottle_tool_dir(self.p.root, "my-game", "installers", "deps", "VC_redist.x64.exe")
        self.assertFalse(os.path.exists(staged))

    def test_a_failing_bundled_installer_falls_back_to_winetricks(self) -> None:
        wine = layout.engine_wine(self.p.root, GPTK_ENGINE)
        self.p.scenarios.append(
            {"argv_prefix": [wine, "C:\\gameport\\installers\\deps\\VC_redist.x64.exe"], "rc": 1}
        )
        self.winetricks("vcrun2022")
        ctx = self.ctx()
        self.assertEqual(self.accepted(ctx, "vcrun2022")["source"], "winetricks")
        self.assertIn("VC_redist.x64.exe failed (rc 1); trying winetricks", self.err.getvalue())

    def test_a_failed_verb_is_82_and_the_bottle_is_rolled_back(self) -> None:
        self.winetricks("d3dcompiler_47", rc=1)
        ctx = self.ctx()
        err = self.failure(self.accepted, ctx, "d3dcompiler_47")
        self.assertEqual((err.name, err.code), ("DEPENDENCY_FAILED", 82))
        self.assertTrue(err.message.endswith("; the bottle is back as it was"), err.message)
        self.assertIn("log:", err.evidence[-1])
        self.assertFalse(os.path.exists(self.fonts), "the prefix is back as it was")
        self.assertEqual(ledger.changes(ctx.state, "my-game")[-1]["result"], "failed")
        self.assertIsNone(ledger.pending(ctx.state, "my-game"), "a failed install blocks no later change")

    def test_a_failed_rollback_leaves_the_change_for_undo(self) -> None:
        """When putting the prefix back fails too, 82 says so and points at `game undo` (the change stays)."""
        self.winetricks("corefonts", rc=1)
        ctx = self.ctx()
        broken = GameportError("FILE_CHANGE_FAILED", "the copy failed while restoring the snapshot")
        with mock.patch.object(snapshots, "restore", side_effect=broken):
            err = self.failure(self.accepted, ctx, "corefonts")
        self.assertEqual(err.code, 82)
        self.assertNotIn("back as it was", err.message)
        self.assertIn("waits for `game undo`", err.message)
        self.assertEqual(err.next_step["command"], "gameport game undo my-game")
        self.assertNotIn("restored", err.data)
        self.assertEqual(ledger.pending(ctx.state, "my-game")["key"], "corefonts")
        changes.undo_last(ctx, "my-game", confirm=["my-game"])
        self.assertFalse(os.path.exists(self.fonts), "game undo restored the pre-deps snapshot")

    def test_never_and_unknown_verbs_are_refused(self) -> None:
        ctx = self.ctx()
        for verb in ("mf", "directx9", "mf-install"):
            err = self.failure(deps.add_dep, ctx, "my-game", verb)
            self.assertEqual((err.name, err.code), ("USAGE", 2))
            self.assertIn("never installed", err.message)
        err = self.failure(deps.add_dep, ctx, "my-game", "dotnet48")
        self.assertEqual(
            [c["value"] for c in err.choices], ["corefonts", "vcrun2022", "d3dcompiler_47", "cjkfonts"]
        )
        self.assertEqual(ledger.changes(ctx.state, "my-game"), [])

    def test_missing_winetricks_is_43_before_any_change(self) -> None:
        self.winetricks("corefonts", version="")
        ctx = self.ctx()
        err = self.failure(deps.add_dep, ctx, "my-game", "corefonts")
        self.assertEqual((err.name, err.code), ("HOMEBREW_FAILED", 43))
        self.assertEqual(
            (ledger.changes(ctx.state, "my-game"), snapshots.names(self.p.root, "my-game")), ([], [])
        )
        ctx.state.update_config(no_homebrew=True)
        err = self.failure(deps.add_dep, ctx, "my-game", "corefonts")
        self.assertEqual(err.next_step["command"], "./setup --with-homebrew", "the opt-out holds without it")

    def test_one_change_at_a_time_and_never_while_running(self) -> None:
        self.winetricks("corefonts")
        ctx = self.ctx()
        changes.set_value(ctx, "my-game", "hud.enabled", "on")
        self.assertEqual(self.failure(self.accepted, ctx, "corefonts").code, 94)
        changes.keep_pending(ctx, "my-game")
        ctx.host.running.add(os.path.realpath(layout.bottle_prefix(self.p.root, "my-game")))
        self.assertEqual(self.failure(self.accepted, ctx, "corefonts").name, "BOTTLE_BUSY")

    def test_list_names_the_source_and_what_happened(self) -> None:
        self.winetricks("corefonts")
        ctx = self.ctx()
        deps.add_dep(ctx, "my-game", "corefonts", accept_license=True)
        listed = deps.list_deps(ctx, "my-game")
        rows = {row["verb"]: row for row in listed["verbs"]}
        self.assertEqual(list(rows), ["corefonts", "vcrun2022", "d3dcompiler_47", "cjkfonts"])
        self.assertEqual(
            (rows["vcrun2022"]["source"], rows["vcrun2022"]["bundled"]),
            ("bundled", f"{REDIST}/VC_redist.x64.exe"),
        )
        self.assertEqual((rows["corefonts"]["status"], rows["cjkfonts"]["status"]), ("pending", None))
        self.assertEqual(rows["vcrun2022"]["license"]["url"], "https://aka.ms/VCRedistLicense")
        self.assertIsNone(rows["cjkfonts"]["license"])
        self.assertEqual(listed["winetricks"], "20260125")
        self.assertIn("mf", [item["name"] for item in listed["never"]])


if __name__ == "__main__":
    unittest.main()
