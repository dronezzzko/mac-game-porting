"""`gameport setup` (stage 1) through cli.main: every step journaled and idempotent, the no-image path (13),
the self-test outcome (85), --dry-run and --check, --repair of a damaged GPTK copy, --root's link, the
lock, and setup followed by a passing doctor.

The runtime archive and the GPTK image are the synthetic ones the runtime and GPTK tests build (test_runtime,
test_gptk); GPHost emulates curl, tar, ditto, codesign, nm and the mounts on real folders, and FakeMac answers
the host probes with the target Mac's captured texts and plays Homebrew (test_doctor). The helper programs and
the self-test modules are stand-ins that write what the real ones leave behind.
"""

from __future__ import annotations

import io
import json
import os
import sys
import types
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir, tree_snapshot
from tests.unit.test_doctor import FakeMac
from tests.unit.test_gptk import DMG_NAME, GID, build_dmg, build_volume, builds_for
from tests.unit.test_runtime import CURL, DITTO, RUNTIME_ID, TAR, GPHost, diskutil_info, write
from tests.unit.test_runtime_cmd import CliCase

from gameport import (
    brew,
    crossover,
    doctor,
    engine,
    gptk_license,
    gptk_verify,
    layout,
    setup_peers,
    system,
)
from gameport import state as state_mod
from gameport.state import State

NONE_EID = f"{RUNTIME_ID}+none"
GPTK_EID = f"{RUNTIME_ID}+{GID}"
NEWER_GID = "4.0b4-33039000000000-1"
NEWER_DMG = "Evaluation_environment_for_Windows_games_4.0_beta_4.dmg"
HELPERS_KEY = "toolchain-test"
CHANGING_TOOLS = (CURL, TAR, DITTO, "/bin/cp", "/bin/chmod")


class SetupHost(GPHost):
    """GPHost plus FakeMac's Homebrew; a scenario still wins."""

    def __init__(self, scenarios: list | None = None, *, mac: FakeMac, **kwargs: Any) -> None:
        super().__init__(scenarios, **kwargs)
        self.mac = mac

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        answer = None if self._scenario_for(argv) else self.mac.answer(argv)
        if answer is None:
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        return answer


class SetupCase(CliCase):
    def setUp(self) -> None:
        super().setUp()
        self.mac = FakeMac(self)
        self.scenarios.extend(self.mac.scenarios())
        self.results: dict[str, str] = {}
        self.warmed: list[str] = []
        self.proved: list[str] = []
        self.toolchain: list[bool] = []
        helpers = types.ModuleType("gameport.helpers")
        helpers.helper_path = self.helper_path  # type: ignore[attr-defined]
        helpers.ensure_built = self.ensure_built  # type: ignore[attr-defined]
        helpers.launcher_binary = self.launcher_binary  # type: ignore[attr-defined]
        selftest = types.ModuleType("gameport.selftest")
        selftest.warm_up = self.warm_up  # type: ignore[attr-defined]
        selftest.prove_engine = self.prove_engine  # type: ignore[attr-defined]
        self.doctor_checks: list[dict] = []
        self.xattrs: dict[str, dict[str, str]] = {}
        self.applications = make_dir(self, "applications")
        for patcher in (
            mock.patch.dict(sys.modules, {"gameport.helpers": helpers, "gameport.selftest": selftest}),
            mock.patch.object(doctor, "collect", lambda ctx, **kw: list(self.doctor_checks)),
            mock.patch.object(crossover, "SYSTEM_APPLICATIONS", self.applications),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def build_host(self, **kwargs: Any) -> SetupHost:  # type: ignore[override]
        host = SetupHost(self.scenarios, mac=self.mac, dev_dir=self.dev, **kwargs)
        host.served.update(self.served)
        host.images.update(self.images)
        host.xattrs = self.xattrs
        self.hosts.append(host)
        return host

    def helper_path(self, root: str, name: str) -> str | None:
        path = os.path.join(layout.helpers_dir(root, HELPERS_KEY), f"{name}.exe")
        return path if os.path.isfile(path) else None

    def ensure_built(self, ctx: Any, *, keep_toolchain: bool = False, mode: str = "apply") -> dict:
        self.toolchain.append(keep_toolchain)
        for name in setup_peers.HELPERS:
            ctx.host.write_bytes(
                os.path.join(layout.helpers_dir(ctx.state.root, HELPERS_KEY), f"{name}.exe"), b"MZ"
            )
        return {"built": list(setup_peers.HELPERS)}

    def launcher_binary(self, ctx: Any) -> str:
        path = setup_peers.launcher_binary_path(ctx.state.root)
        if not os.path.isfile(path):
            ctx.host.write_bytes(path, b"launcher binary", mode=0o755)
        return path

    def warm_up(self, ctx: Any, eid: str) -> dict:
        self.warmed.append(eid)
        ctx.host.write_bytes(layout.gst_registry(ctx.state.root, eid), b"registry")
        return {"engine": eid}

    def prove_engine(self, ctx: Any, eid: str) -> dict:
        self.proved.append(eid)
        return {"result": self.results.get(eid, "pass")}

    def add_image(self) -> str:
        volume = build_volume(make_dir(self, "image"))
        dmg = build_dmg(os.path.join(self.r.home, "Downloads", DMG_NAME))
        self.images[dmg] = volume
        patcher = mock.patch.object(
            gptk_verify, "load_builds", return_value=builds_for(os.path.join(volume, "redist", "lib"))
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return dmg

    def setup(self, *args: str) -> tuple[int, dict]:
        return self.run_cli("setup", *args)

    def state(self) -> State:
        return State(self.r.root, GPHost(root=self.r.root, home=self.r.home), home=self.r.home)

    def manifest_bytes(self) -> bytes:
        with open(os.path.join(self.r.root, "manifest.json"), "rb") as handle:
            return handle.read()

    def stable_tree(self) -> dict:
        """The root less what every run writes for itself: its log, its journal lines, the lock's holder."""
        volatile = ("logs/", "state/journal", "state/locks")
        return {k: v for k, v in tree_snapshot(self.r.root).items() if not k.startswith(volatile)}

    def statuses(self, envelope: dict) -> dict[str, str]:
        return {step["name"]: step["status"] for step in envelope["data"]["steps"]}

    def commands(self, start: int = 0) -> list[list[str]]:
        return [argv for host in self.hosts[start:] for argv in host.commands()]


class NoImageTest(SetupCase):
    def test_no_image(self) -> None:
        code, env = self.setup()
        self.assertEqual((code, env["name"]), (13, "NEEDS_GPTK_IMAGE"), env)
        self.assertIn("setup finished every other step", env["message"])
        self.assertTrue(env["next_step"]["url"].startswith("https://developer.apple.com/"))
        self.assertIn("Apple Account", env["data"]["note"])
        state = self.state()
        self.assertEqual(
            state.manifest().find("gptk"),
            {"id": "gptk", "kind": "status", "owned": False, "status": "absent"},
        )
        self.assertEqual(engine.selftest_status(self.r.root, NONE_EID), "pass")
        self.assertEqual(state.config()["default_engine"], NONE_EID)
        self.assertEqual(state.manifest().find("brew:winetricks")["owned"], True)
        self.assertEqual((self.warmed, self.proved), ([NONE_EID], [NONE_EID]))
        self.assertTrue(setup_peers.launcher_binary_ready(self.r.root))
        manifest, tree, hosts = self.manifest_bytes(), self.stable_tree(), len(self.hosts)
        code, env = self.setup("--check")
        self.assertEqual((code, env["data"]["pending"]), (13, []), "only the image is missing")
        code, env = self.setup()
        self.assertEqual(code, 13)
        self.assertEqual(set(self.statuses(env).values()), {"skipped"}, "a rerun is a no-op")
        self.assertEqual((self.manifest_bytes(), self.stable_tree()), (manifest, tree))
        self.assertFalse([a for a in self.commands(hosts) if a[0] in CHANGING_TOOLS], "nothing was changed")
        code, env = self.setup("--no-gptk")
        self.assertEqual((code, env["name"]), (0, "OK"), env)
        self.assertIn("--no-gptk", env["message"])
        self.assertTrue(self.state().config()["no_gptk"])
        self.assertEqual(self.state().manifest().find("gptk")["status"], "opted-out")
        dmg = self.add_image()
        code, env = self.setup("--accept-gptk-license", "--gptk", dmg)
        self.assertEqual(code, 0, env)
        state = self.state()
        self.assertEqual(state.manifest().find("gptk")["status"], "imported")
        self.assertEqual(state.manifest().find("gptk")["build"], GID)
        self.assertEqual((state.config()["no_gptk"], state.config()["default_engine"]), (False, GPTK_EID))
        self.assertEqual(engine.selftest_status(self.r.root, GPTK_EID), "pass")
        self.assertEqual(self.warmed, [NONE_EID, GPTK_EID])


class IdempotenceTest(SetupCase):
    def test_second_run_changes_nothing(self) -> None:
        self.add_image()
        code, env = self.setup("--accept-gptk-license")
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["default_engine"], GPTK_EID)
        self.assertEqual(set(self.statuses(env).values()), {"done"})
        manifest, tree, hosts = self.manifest_bytes(), self.stable_tree(), len(self.hosts)
        code, env = self.setup()
        self.assertEqual(code, 0, env)
        self.assertEqual(set(self.statuses(env).values()), {"skipped"})
        self.assertEqual((self.manifest_bytes(), self.stable_tree()), (manifest, tree))
        later = self.commands(hosts)
        self.assertFalse([a for a in later if a[0] in CHANGING_TOOLS])
        self.assertFalse([a for a in later if a[0] == self.mac.brew and a[1] in ("install", "pin")])
        self.assertEqual(
            len(gptk_license.acceptances(self.r.root)), 1, "a rerun does not ask for the licence again"
        )
        code, env = self.setup("--check")
        self.assertEqual((code, env["data"]["pending"]), (0, []))

    def test_an_explicit_image_path(self) -> None:
        dmg = self.add_image()
        code, env = self.setup("--gptk", dmg)
        self.assertEqual((code, env["name"], env["step"]), (14, "NEEDS_GPTK_LICENSE", "licence"))
        code, env = self.setup("--accept-gptk-license", "--gptk", dmg)
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["gptk"], {"status": "imported", "build": GID})
        code, env = self.setup("--gptk", dmg)
        self.assertEqual(
            (code, self.statuses(env)["gptk"]), (0, "skipped"), "the same image is not asked again"
        )
        self.assertEqual(len(gptk_license.acceptances(self.r.root)), 1)

    def test_dry_run_changes_nothing(self) -> None:
        self.mac.without_rosetta()
        self.mac.without_homebrew()
        self.scenarios[:] = [
            s for s in self.scenarios if s["argv_prefix"][0] not in (system.ARCH, system.PKGUTIL)
        ]
        self.scenarios.extend(self.mac.scenarios(rosetta=False))
        before = tree_snapshot(self.r.base)
        out = io.StringIO()
        code = self.run_human(["setup", "--dry-run"], out)
        self.assertEqual(code, 0, out.getvalue())
        text = out.getvalue()
        for step in (
            "root",
            "stage0",
            "brew-tools",
            "runtime",
            "helpers",
            "gptk",
            "warm-up",
            "selftest",
            "default",
        ):
            self.assertIn(f"{step}: would ", text)
        self.assertIn("Rosetta 2 is missing", text)
        self.assertIn("NEEDS_GPTK_IMAGE (13)", text)
        self.assertEqual(tree_snapshot(self.r.base), before, "a dry run changes nothing")
        self.assertFalse([p for h in self.hosts for p in h.planned], "and plans no change of its own")
        self.assertFalse([a for a in self.commands() if a[0] in CHANGING_TOOLS])

    def run_human(self, argv: list[str], out: io.StringIO) -> int:
        return cli_main(argv, self.env, out, self.build_host, self.r.base)

    def test_check_while_work_is_pending(self) -> None:
        code, env = self.setup("--check")
        self.assertEqual((code, env["name"]), (3, "PENDING"))
        self.assertEqual(env["next_step"]["command"], "./setup")
        self.assertIn("runtime", env["data"]["pending"])
        self.assertFalse(os.listdir(self.r.root), "--check writes nothing")
        self.setup("--no-gptk")
        self.assertEqual(self.setup("--check", "--no-gptk")[0], 0)
        code, env = self.setup("--check")
        self.assertEqual(code, 0, "config.json's --no-gptk holds without the flag")


class OutcomeTest(SetupCase):
    def test_selftest_failure_keeps_the_engine_unproven(self) -> None:
        self.add_image()
        self.results[GPTK_EID] = "fail"
        code, env = self.setup("--accept-gptk-license")
        self.assertEqual((code, env["name"]), (85, "SELFTEST_FAILED"), env)
        self.assertEqual(
            env["next_step"]["command"], f"gameport selftest all --engine {GPTK_EID} --keep-bottle"
        )
        self.assertEqual(engine.selftest_status(self.r.root, GPTK_EID), "unproven")
        self.assertEqual(
            self.state().config()["default_engine"], NONE_EID, "only a proven engine is the default"
        )
        self.assertEqual(env["data"]["engines"], {NONE_EID: "pass", GPTK_EID: "unproven"})
        self.results[GPTK_EID] = "pass"
        code, env = self.setup()
        self.assertEqual(code, 0, env)
        self.assertEqual(self.state().config()["default_engine"], GPTK_EID)
        self.assertEqual(self.statuses(env)["runtime"], "skipped")

    def test_a_newer_image_is_warmed_up_and_self_tested(self) -> None:
        self.add_image()
        self.assertEqual(self.setup("--accept-gptk-license")[0], 0)
        volume = build_volume(make_dir(self, "newer image"), version="4.0b4")
        dmg = build_dmg(os.path.join(make_dir(self, "elsewhere"), NEWER_DMG), extra={"plst": []})
        self.images[dmg] = volume
        self.warmed.clear()
        self.proved.clear()
        newer = f"{RUNTIME_ID}+{NEWER_GID}"
        self.results[newer] = "fail"
        code, env = self.setup("--gptk", dmg, "--accept-gptk-license")
        self.assertEqual((code, env["name"]), (85, "SELFTEST_FAILED"), env)
        self.assertEqual((self.warmed, self.proved), ([newer], [newer]), "the engine setup just built")
        self.assertEqual(engine.selftest_status(self.r.root, newer), "unproven")
        self.assertEqual(env["data"]["engines"], {NONE_EID: "pass", GPTK_EID: "pass", newer: "unproven"})
        self.results[newer] = "pass"
        code, env = self.setup()
        self.assertEqual(code, 0, env)
        self.assertEqual(engine.selftest_status(self.r.root, newer), "pass")
        self.assertEqual(env["data"]["default_engine"], GPTK_EID, "the proven default in use is kept")
        code, env = self.setup()
        self.assertEqual((code, set(self.statuses(env).values())), (0, {"skipped"}))

    def test_a_default_the_user_chose_is_kept(self) -> None:
        self.add_image()
        self.assertEqual(self.setup("--accept-gptk-license")[0], 0)
        self.assertEqual(self.run_cli("gptk", "use", "none")[0], 0)
        code, env = self.setup()
        self.assertEqual((code, self.statuses(env)["default"]), (0, "skipped"))
        self.assertEqual(self.state().config()["default_engine"], NONE_EID)

    def test_skip_selftest_sets_no_unproven_default(self) -> None:
        code, env = self.setup("--no-gptk", "--skip-selftest")
        self.assertEqual(code, 0, env)
        self.assertNotIn("selftest", self.statuses(env))
        self.assertEqual((self.proved, env["data"]["default_engine"]), ([], None))
        self.assertIn("no default", env["message"])

    def test_helpers_keep_toolchain_and_offline(self) -> None:
        offline = make_dir(self, "offline")
        write(os.path.join(offline, "Libraries.tar.gz"), max(self.served.values(), key=len))
        self.served.clear()
        code, env = self.setup("--no-gptk", "--keep-toolchain", "--offline", offline)
        self.assertEqual(code, 0, env)
        self.assertEqual(self.toolchain, [True])
        self.assertFalse([a for a in self.commands() if a[0] == CURL], "--offline never downloads")


class RepairTest(SetupCase):
    def test_a_damaged_copy_with_no_image_names_a_spelling_setup_accepts(self) -> None:
        """--repair finds the GPTK copy changed and no image to repair it from: COPY_VERIFY_FAILED (89). Its
        next step puts --repair after `--`: ./setup refuses a stage-1 option before it (exit 2)."""
        dmg = self.add_image()
        self.assertEqual(self.setup("--accept-gptk-license")[0], 0)
        dll = os.path.join(layout.gptk_redist_lib(self.r.root, GID), gptk_verify.WINDOWS_DIR, "d3d12.dll")
        os.chmod(dll, 0o644)
        with open(dll, "ab") as handle:
            handle.write(b"damage")
        os.remove(dmg)
        code, env = self.setup("--repair")
        self.assertEqual((code, env["name"], env["step"]), (89, "COPY_VERIFY_FAILED", "gptk"), env)
        step = env["next_step"]
        self.assertIn("then run ./setup -- --repair.", step["text"])
        self.assertNotIn("./setup --repair", step["text"])
        self.assertEqual(step["command"], "gameport gptk import <dmg>")


class RootTest(SetupCase):
    def test_root_flag_links_the_default_path(self) -> None:
        custom = os.path.join(self.r.base, "custom root")
        del self.env["GAMEPORT_ROOT"]
        code, env = self.run_cli("setup", "--no-gptk", "--root", custom)
        self.assertEqual(code, 0, env)
        default = state_mod.default_root(self.r.home)
        self.assertEqual(
            (os.path.islink(default), os.path.realpath(default)), (True, os.path.realpath(custom))
        )
        self.assertTrue(os.path.isfile(os.path.join(custom, "layout.json")))
        with open(layout.tool_pointer(custom), encoding="utf-8") as handle:
            self.assertIn("bin/gameport", handle.read())
        code, env = self.run_cli("setup", "--no-gptk")
        self.assertEqual((code, set(self.statuses(env).values())), (0, {"skipped"}), "found through the link")

    def test_root_flag_refuses_a_default_path_that_is_taken(self) -> None:
        del self.env["GAMEPORT_ROOT"]
        os.makedirs(os.path.join(state_mod.default_root(self.r.home), "bottles"))
        custom = os.path.join(self.r.base, "custom")
        code, env = self.run_cli("setup", "--root", custom)
        self.assertEqual((code, env["name"]), (94, "CONFLICT"))
        self.assertFalse(os.path.exists(custom), "nothing was written")

    def test_two_different_roots_are_a_usage_error(self) -> None:
        code, env = self.run_cli("--root", self.r.root, "setup", "--root", os.path.join(self.r.base, "other"))
        self.assertEqual((code, env["name"]), (2, "USAGE"))
        self.assertEqual(os.listdir(self.r.root), [])

    def test_root_unsuitable(self) -> None:
        info = diskutil_info().replace("<string>apfs</string>", "<string>smbfs</string>")
        self.scenarios.insert(0, {"argv_prefix": [state_mod.DISKUTIL, "info", "-plist"], "stdout": info})
        code, env = self.setup()
        self.assertEqual((code, env["name"]), (45, "ROOT_UNSUITABLE"))
        self.assertEqual(os.listdir(self.r.root), [])

    def test_lock_held(self) -> None:
        state = self.state()
        state.ensure_layout()
        with state.global_lock("another setup"):
            code, env = self.setup()
        self.assertEqual((code, env["name"]), (91, "LOCKED"))
        self.assertIn("another setup", " ".join(env["data"]["evidence"]))


class StageZeroTest(SetupCase):
    def test_rosetta_missing_stops_at_stage0(self) -> None:
        self.mac.without_rosetta()
        self.scenarios[:0] = self.mac.scenarios(rosetta=False)
        code, env = self.setup()
        self.assertEqual((code, env["name"], env["step"]), (12, "NEEDS_ROSETTA_LICENSE", "stage0"))
        self.assertEqual(env["next_step"]["command"], "./setup")
        self.assertIsNone(self.state().manifest().find("system:rosetta"))

    def test_homebrew_missing_or_left_out(self) -> None:
        self.mac.without_homebrew()
        code, env = self.setup()
        self.assertEqual((code, env["name"], env["step"]), (43, "HOMEBREW_FAILED", "brew-tools"))
        code, env = self.setup("--no-homebrew", "--no-gptk")
        self.assertEqual(code, 0, env)
        self.assertNotIn("brew-tools", self.statuses(env))
        self.assertTrue(self.state().config()["no_homebrew"])
        self.assertIsNone(self.state().manifest().find("homebrew"))

    def test_stage0_records(self) -> None:
        self.env[system.STAGE0_ENV] = "clt rosetta:prompt homebrew"
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        state = self.state()
        clt, rosetta = state.manifest().find("system:clt"), state.manifest().find("system:rosetta")
        self.assertEqual(
            (clt["installed_by_gameport"], clt["version"], clt["owned"]), (True, "27.2.0.0.1792721180", False)
        )
        self.assertEqual((rosetta["installed_by_gameport"], rosetta["license"]), (True, {"via": "prompt"}))
        homebrew = state.manifest().find("homebrew")
        self.assertEqual(
            (homebrew["owned"], homebrew["preexisting"], homebrew["version"]), (True, False, "7.0.14")
        )
        accepted = [a for a in gptk_license.acceptances(self.r.root) if a.get("license") == "rosetta"]
        self.assertEqual([(a["via"], a["macos_build"]) for a in accepted], [("prompt", "26C5035r")])
        with open(layout.host_json(self.r.root), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["build"], "26C5035r")
        manifest = self.manifest_bytes()
        del self.env[system.STAGE0_ENV]
        code, env = self.setup("--no-gptk")
        self.assertEqual((code, self.statuses(env)["stage0"]), (0, "skipped"))
        self.assertEqual(self.manifest_bytes(), manifest, "who installed what survives a rerun")

    def test_adopted_homebrew_and_winetricks(self) -> None:
        self.mac.installed["winetricks"] = "20260125"
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        entry = self.state().manifest().find("brew:winetricks")
        self.assertEqual((entry["owned"], entry["preexisting"], entry["pinned"]), (False, True, False))
        self.assertEqual(self.state().manifest().find("homebrew")["owned"], False)
        self.assertFalse([a for a in self.commands() if a[:2] == [brew.BREW, "install"]])


class OptOutTest(SetupCase):
    """DOC-01: --no-gptk and --no-homebrew are recorded in config.json and hold for every later run, so a
    plain rerun after either is a no-op. --gptk PATH or a GPTK import ends the first, --with-homebrew the
    second."""

    def test_the_gptk_opt_out_holds_until_an_image_is_imported(self) -> None:
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        self.assertEqual(self.setup("--check")[0], 0)
        manifest, tree = self.manifest_bytes(), self.stable_tree()
        dmg = self.add_image()
        code, env = self.setup()
        self.assertEqual(code, 0, env)
        self.assertEqual(set(self.statuses(env).values()), {"skipped"}, "a plain rerun is a no-op")
        self.assertEqual((self.manifest_bytes(), self.stable_tree()), (manifest, tree))
        self.assertIn("--no-gptk", env["message"])
        self.assertTrue(self.state().config()["no_gptk"])
        code, env = self.setup("--accept-gptk-license", "--gptk", dmg)
        self.assertEqual(code, 0, env)
        self.assertEqual(env["data"]["gptk"], {"status": "imported", "build": GID})
        self.assertFalse(self.state().config()["no_gptk"], "the import ends the opt-out")
        self.assertEqual(self.setup("--check")[0], 0)

    def test_a_gptk_import_ends_the_opt_out(self) -> None:
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        dmg = self.add_image()
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license", "--", dmg)
        self.assertEqual(code, 0, env)
        self.assertFalse(self.state().config()["no_gptk"])

    def test_a_failed_import_keeps_the_opt_out(self) -> None:
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        dmg = self.add_image()
        code, env = self.setup("--gptk", dmg)
        self.assertEqual((code, env["name"]), (14, "NEEDS_GPTK_LICENSE"), env)
        self.assertTrue(self.state().config()["no_gptk"])
        self.assertEqual(self.setup("--check")[0], 0)

    def test_the_homebrew_opt_out_holds_until_with_homebrew(self) -> None:
        code, env = self.setup("--no-homebrew", "--no-gptk")
        self.assertEqual(code, 0, env)
        self.assertNotIn("brew-tools", self.statuses(env))
        self.assertEqual(self.setup("--check")[0], 0)
        hosts = len(self.hosts)
        code, env = self.setup()
        self.assertEqual(code, 0, env)
        self.assertNotIn("brew-tools", self.statuses(env))
        self.assertTrue(self.state().config()["no_homebrew"])
        self.assertIsNone(self.state().manifest().find("brew:winetricks"))
        self.assertFalse([a for a in self.commands(hosts) if a[0] == brew.BREW], "Homebrew stays unused")
        code, env = self.setup("--with-homebrew")
        self.assertEqual((code, self.statuses(env)["brew-tools"]), (0, "done"), env)
        self.assertFalse(self.state().config()["no_homebrew"])
        self.assertEqual(self.state().manifest().find("brew:winetricks")["owned"], True)
        self.assertEqual(self.setup("--check")[0], 0)

    def test_no_homebrew_and_with_homebrew_exclude_each_other(self) -> None:
        code, env = self.setup("--no-homebrew", "--with-homebrew")
        self.assertEqual((code, env["name"]), (2, "USAGE"))


class DoctorAfterSetupTest(SetupCase):
    def test_setup_then_doctor_passes(self) -> None:
        self.add_image()
        with mock.patch.object(doctor, "collect", REAL_COLLECT):
            code, env = self.setup("--accept-gptk-license")
            self.assertEqual(code, 0, env)
            self.assertEqual(env["data"]["doctor"]["first_failure"], None, env["data"]["doctor"])
            code, env = self.run_cli("doctor", "--deep")
            self.assertEqual(code, 0, [c for c in env["data"].get("checks", []) if c["status"] != "ok"])
            wineserver = os.path.join(
                layout.runtime_dir(self.r.root, RUNTIME_ID), "wine", "bin", "wineserver"
            )
            os.chmod(os.path.dirname(wineserver), 0o755)
            os.chmod(wineserver, 0o644)
            with open(wineserver, "rb") as handle:
                size = len(handle.read())
            write(wineserver, b"x" * size)
            self.assertEqual(self.run_cli("doctor")[0], 0, "sizes match, so only --deep sees it")
            code, env = self.run_cli("doctor", "--deep")
            self.assertEqual((code, env["data"]["first_failure"]), (89, f"runtime.{RUNTIME_ID}"))
            self.assertEqual(env["next_step"]["command"], f"gameport runtime verify {RUNTIME_ID} --repair")
            code, env = self.setup("--repair")
            self.assertEqual((code, self.statuses(env)["runtime"]), (0, "done"), env)
            self.assertEqual(self.run_cli("doctor", "--deep")[0], 0)

    def test_repair_restores_the_copy_protection(self) -> None:
        self.add_image()
        with mock.patch.object(doctor, "collect", REAL_COLLECT):
            self.assertEqual(self.setup("--accept-gptk-license")[0], 0)
            lib = layout.gptk_redist_lib(self.r.root, GID)
            dll = os.path.join(lib, gptk_verify.WINDOWS_DIR, "d3d12.dll")
            self.xattrs[dll] = {"com.apple.quarantine": "0083;6afddf3c;;"}
            os.chmod(dll, 0o644)
            code, env = self.run_cli("doctor", "--strict")
            self.assertEqual((code, env["data"]["first_failure"]), (53, f"gptk.{GID}"))
            self.assertEqual(env["next_step"]["command"], "gameport setup --repair")
            code, env = self.setup("--repair")
            self.assertEqual((code, self.statuses(env)["gptk"]), (0, "done"), env)
            self.assertNotIn("com.apple.quarantine", self.xattrs.get(dll, {}))
            self.assertFalse(os.stat(dll).st_mode & 0o222)
            self.assertEqual(self.run_cli("doctor", "--strict")[0], 0)

    def test_uninstall_then_setup_again(self) -> None:
        self.add_image()
        with mock.patch.object(doctor, "collect", REAL_COLLECT):
            self.assertEqual(self.setup("--accept-gptk-license")[0], 0)
            code, env = self.run_cli("uninstall", "--confirm", "uninstall")
            self.assertEqual(code, 0, env)
            self.assertFalse(
                os.path.exists(self.r.root), "the read-only runtime and GPTK copies are gone too"
            )
            self.assertIn(
                "winetricks", self.mac.installed, "the formula stays without --remove-brew-formulae"
            )
            code, env = self.setup("--accept-gptk-license")
            self.assertEqual(code, 0, env)
            self.assertEqual(self.state().manifest().find("brew:winetricks")["preexisting"], True)
            self.assertEqual(self.run_cli("doctor")[0], 0)

    def test_doctor_looks_for_crossover_only_in_the_test_folders(self) -> None:
        seen: list[str] = []
        original = crossover.candidates

        def recorded(host: Any, home: str) -> list[str]:
            found = original(host, home)
            seen.extend(found)
            return found

        real_doctor = mock.patch.object(doctor, "collect", REAL_COLLECT)
        with real_doctor, mock.patch.object(crossover, "candidates", recorded):
            self.assertEqual(self.setup("--no-gptk")[0], 0)
        self.assertTrue(seen)
        self.assertEqual([p for p in seen if not p.startswith((self.r.home, self.applications))], [])

    def test_the_doctor_summary_is_shown_and_does_not_fail_setup(self) -> None:
        self.doctor_checks = [
            system.make_check("host.session", "fail", name="NEEDS_GUI_SESSION", message="over SSH")
        ]
        out = io.StringIO()
        code = cli_main(["setup", "--no-gptk"], self.env, out, self.build_host, self.r.base)
        self.assertEqual(code, 0)
        self.assertIn("first failing check: host.session: over SSH", out.getvalue())
        code, env = self.setup("--no-gptk")
        self.assertEqual(env["data"]["doctor"]["first_failure"]["id"], "host.session")


def cli_main(argv: list[str], env: dict, out: io.StringIO, factory: Any, cwd: str) -> int:
    from gameport import cli

    return cli.main(
        argv,
        environ=env,
        stdin=io.StringIO(),
        stdout=out,
        stderr=io.StringIO(),
        host_factory=factory,
        cwd=cwd,
    )


REAL_COLLECT = doctor.collect


if __name__ == "__main__":
    unittest.main()
