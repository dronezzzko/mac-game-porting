"""`gameport runtime ...` through cli.main: exit codes, JSON envelopes, locks and confirmations."""

from __future__ import annotations

import io
import json
import os
import sys
import types
import unittest
from unittest import mock

from tests.support.tmproots import make_dir, make_roots
from tests.unit.test_runtime import CURL, RUNTIME_ID, GPHost, build_archive, fake_exports, pins_doc, write

from gameport import cli, gptk_find, gptk_mount, layout, pins, runtime_gates
from gameport.state import State

NONE_EID = f"{RUNTIME_ID}+none"


class CliCase(unittest.TestCase):
    """cli.main with GPHosts, the synthetic pins and fakes for the self-test and bottle modules."""

    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.dev = make_dir(self, "clt")
        write(os.path.join(self.dev, "usr", "bin", "nm"), b"")
        self.env = {"HOME": self.r.home, "GAMEPORT_ROOT": self.r.root, "LANG": "en_US.UTF-8"}
        self.hosts: list[GPHost] = []
        self.served: dict[str, bytes] = {}
        self.images: dict[str, str] = {}
        self.scenarios: list[dict] = []
        archive, self.row = build_archive(make_dir(self, "arch"))
        with open(archive, "rb") as handle:
            self.served = {url: handle.read() for url in self.row["urls"]}
        self.doc = pins_doc(self.row)
        self.selftest_result = "pass"
        selftest = types.ModuleType("gameport.selftest")
        selftest.prove_engine = lambda ctx, eid: {"result": self.selftest_result}  # type: ignore[attr-defined]
        for patcher in (
            mock.patch.object(pins, "load", return_value=self.doc),
            mock.patch.object(runtime_gates, "pe_export_names", fake_exports),
            mock.patch.object(gptk_mount, "is_mount", lambda p: any(h.is_mounted(p) for h in self.hosts)),
            mock.patch.dict(sys.modules, {"gameport.selftest": selftest}),
            mock.patch.object(gptk_find, "VOLUMES", make_dir(self, "volumes")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def build_host(self, **kwargs) -> GPHost:
        host = GPHost(self.scenarios, dev_dir=self.dev, **kwargs)
        host.served.update(self.served)
        host.images.update(self.images)
        self.hosts.append(host)
        return host

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, dict]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            ["--json", *argv],
            environ=self.env,
            stdin=io.StringIO(stdin),
            stdout=out,
            stderr=err,
            host_factory=self.build_host,
            cwd=self.r.base,
        )
        self.assertEqual(out.getvalue().count("\n"), 1, err.getvalue())
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["code"], code)
        return code, envelope

    def state(self) -> State:
        return State(self.r.root, GPHost(root=self.r.root, home=self.r.home), home=self.r.home)


class RuntimeCommandTest(CliCase):
    def test_list_before_and_after_install(self) -> None:
        code, env = self.run_cli("runtime", "list")
        self.assertEqual(code, 0)
        self.assertEqual([(r["id"], r["installed"]) for r in env["data"]["runtimes"]], [(RUNTIME_ID, "no")])
        code, env = self.run_cli("runtime", "install", RUNTIME_ID)
        self.assertEqual((code, env["name"]), (0, "OK"))
        self.assertIn("installed and verified", env["message"])
        code, env = self.run_cli("runtime", "list")
        row = env["data"]["runtimes"][0]
        self.assertEqual(
            (row["installed"], row["engines"][0]["id"], row["engines"][0]["selftest"]),
            ("yes", NONE_EID, "unproven"),
        )

    def test_install_on_a_new_root_checks_the_volume_first(self) -> None:
        os.rmdir(self.r.root)
        code, _ = self.run_cli("runtime", "install", RUNTIME_ID)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(os.path.join(self.r.root, "layout.json")))
        diskutil = [a for h in self.hosts for a in h.commands() if a[:2] == ["/usr/sbin/diskutil", "info"]]
        self.assertTrue(diskutil, "the root's volume was probed")

    def test_unpinned_and_missing(self) -> None:
        self.assertEqual(self.run_cli("runtime", "install", "wine-9000")[0], 57)
        self.assertEqual(self.run_cli("runtime", "use", "wine-9000")[0], 57)
        self.assertEqual(self.run_cli("runtime", "use", RUNTIME_ID)[0], 93)
        self.assertEqual(self.run_cli("runtime", "verify")[0], 93)
        self.assertEqual(self.run_cli("runtime", "remove", RUNTIME_ID)[0], 93)

    def test_network_failure_keeps_the_part_and_says_so(self) -> None:
        self.scenarios.append({"argv_prefix": [CURL], "rc": 28, "stderr": "curl: (28) the transfer stopped"})
        code, env = self.run_cli("runtime", "install", RUNTIME_ID)
        self.assertEqual((code, env["name"], env["step"]), (50, "NETWORK", "download"))
        self.assertEqual(env["next_step"]["url"], "README.md#exit-50")

    def test_verify_and_repair(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        code, env = self.run_cli("runtime", "verify", RUNTIME_ID, "--deep")
        self.assertEqual(code, 0)
        self.assertTrue(all(c["status"] == "ok" for c in env["data"]["runtimes"][0]["checks"]))
        server = os.path.join(layout.runtime_dir(self.r.root, RUNTIME_ID), "wine", "bin", "wineserver")
        os.chmod(os.path.dirname(server), 0o755)
        os.chmod(server, 0o644)
        write(server, b"changed")
        self.assertEqual(self.run_cli("runtime", "verify")[0], 89)
        code, env = self.run_cli("runtime", "verify", "--repair")
        self.assertEqual(
            (code, env["data"]["runtimes"][0]["repaired"]), (0, ["re-extracted the pinned archive"])
        )

    def test_use_rollback_and_remove(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        self.selftest_result = "fail"
        self.assertEqual(self.run_cli("runtime", "use", RUNTIME_ID)[0], 85)
        self.selftest_result = "pass"
        code, env = self.run_cli("runtime", "use", RUNTIME_ID)
        self.assertEqual((code, env["data"]["default_engine"]), (0, NONE_EID))
        self.assertEqual(self.state().config()["default_engine"], NONE_EID)
        self.assertEqual(self.run_cli("runtime", "rollback")[0], 96)
        code, env = self.run_cli("runtime", "remove", RUNTIME_ID)
        self.assertEqual((code, env["name"]), (94, "CONFLICT"))
        self.state().update_config(default_engine=None)
        code, env = self.run_cli("runtime", "remove", RUNTIME_ID)
        self.assertEqual((code, env["name"]), (20, "NEEDS_CONFIRMATION"))
        self.assertTrue(os.path.isdir(layout.runtime_dir(self.r.root, RUNTIME_ID)))
        code, env = self.run_cli("runtime", "remove", RUNTIME_ID, "--confirm", RUNTIME_ID)
        self.assertEqual((code, env["data"]["removed"]), (0, [RUNTIME_ID, NONE_EID]))
        self.assertFalse(os.path.lexists(layout.runtime_dir(self.r.root, RUNTIME_ID)))
        self.assertFalse(os.path.lexists(layout.engine_dir(self.r.root, NONE_EID)))
        self.assertIsNone(self.state().manifest().find(f"runtime:{RUNTIME_ID}"))

    def test_a_game_using_the_runtime_blocks_removal(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        write(layout.bottle_json(self.r.root, "demo"), json.dumps({"engine": NONE_EID}).encode())
        code, env = self.run_cli("runtime", "remove", RUNTIME_ID, "--confirm", RUNTIME_ID)
        self.assertEqual(code, 94)
        self.assertIn(f"{NONE_EID}: demo", env["data"]["evidence"])

    def test_use_for_one_game_goes_to_the_bottle_module(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        write(layout.bottle_json(self.r.root, "demo"), json.dumps({"engine": NONE_EID}).encode())
        calls: list = []
        bottle = types.ModuleType("gameport.bottle")
        bottle.switch_engine = lambda ctx, game, eid: (
            calls.append((game, eid)) or {"game": game, "engine": eid}
        )  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"gameport.bottle": bottle}):
            code, env = self.run_cli("runtime", "use", RUNTIME_ID, "--game", "demo")
        self.assertEqual((code, calls), (0, [("demo", NONE_EID)]))
        self.assertEqual(self.run_cli("runtime", "use", RUNTIME_ID, "--game", "nobody")[0], 93)

    def test_use_for_one_game_follows_its_bottle_in_local_json(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        write(layout.bottle_json(self.r.root, "demo-bottle"), json.dumps({"engine": NONE_EID}).encode())
        write(layout.game_local(self.r.root, "demo"), json.dumps({"bottle": "demo-bottle"}).encode())
        calls: list = []
        bottle = types.ModuleType("gameport.bottle")
        bottle.switch_engine = lambda ctx, game, eid: calls.append((game, eid)) or {"game": game}  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"gameport.bottle": bottle}):
            code, env = self.run_cli("runtime", "use", RUNTIME_ID, "--game", "demo")
        self.assertEqual((code, calls), (0, [("demo", NONE_EID)]), env)
        write(layout.game_local(self.r.root, "demo"), b"not json")
        code, env = self.run_cli("runtime", "use", RUNTIME_ID, "--game", "demo")
        self.assertEqual((code, env["name"]), (90, "STATE_INVALID"))

    def test_a_held_lock(self) -> None:
        state = self.state()
        state.ensure_layout()
        with state.global_lock("another"):
            code, env = self.run_cli("runtime", "install", RUNTIME_ID)
        self.assertEqual((code, env["name"]), (91, "LOCKED"))
