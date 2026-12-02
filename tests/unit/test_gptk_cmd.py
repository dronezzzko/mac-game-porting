"""`gameport gptk ...` through cli.main: find, license, import, list, verify, use, rollback and remove."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shlex
import shutil
from unittest import mock

from tests.support.tmproots import make_dir
from tests.unit.test_gptk import DMG_NAME, GID, RTF, build_dmg, build_volume, builds_for, plant_game
from tests.unit.test_runtime import RUNTIME_ID, write
from tests.unit.test_runtime_cmd import CliCase

from gameport import cli, engine, filetree, gptk_license, gptk_verify, layout, placements

EID = f"{RUNTIME_ID}+{GID}"
NONE_EID = f"{RUNTIME_ID}+none"


class GptkCommandTest(CliCase):
    def setUp(self) -> None:
        super().setUp()
        self.volume = build_volume(self.r.outside)
        self.dmg = build_dmg(os.path.join(self.r.home, "Downloads", DMG_NAME))
        self.images[self.dmg] = self.volume
        builds = builds_for(os.path.join(self.volume, "redist", "lib"))
        patcher = mock.patch.object(gptk_verify, "load_builds", return_value=builds)
        patcher.start()
        self.addCleanup(patcher.stop)

    def imported(self) -> str:
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license", "--no-use", "--", self.dmg)
        self.assertEqual(code, 0, env)
        return layout.gptk_dir(self.r.root, GID)

    def test_find(self) -> None:
        code, env = self.run_cli("gptk", "find")
        self.assertEqual((code, env["data"]["images"][0]["kind"]), (0, "dmg"))
        self.assertEqual(env["data"]["images"][0]["path"], f"~/Downloads/{DMG_NAME}")
        os.remove(self.dmg)
        code, env = self.run_cli("gptk", "find")
        self.assertEqual((code, env["name"]), (13, "NEEDS_GPTK_IMAGE"))
        self.assertEqual(env["next_step"]["url"], "https://developer.apple.com/games/game-porting-toolkit/")
        self.assertIn("Apple Account", env["data"]["note"])

    def test_license_shows_where_the_text_is_and_mounts_nothing(self) -> None:
        code, env = self.run_cli("gptk", "license")
        self.assertEqual(code, 0)
        sha = hashlib.sha256(RTF).hexdigest()
        self.assertEqual((env["data"]["license_sha256"], env["data"]["known_license"]), (sha, True))
        self.assertTrue(os.path.isfile(gptk_license.text_path(self.r.root, sha)))
        self.assertTrue(env["data"]["scope"])
        self.assertEqual(self.hosts[-1].mounted, set())
        self.assertFalse([a for h in self.hosts for a in h.commands() if "attach" in a])

    def test_license_accepts_a_finder_dragged_image_path(self) -> None:
        spaced = os.path.join(self.r.home, "Downloads", "My GPTK Copy", DMG_NAME)
        os.makedirs(os.path.dirname(spaced))
        shutil.copyfile(self.dmg, spaced)
        for raw in (spaced.replace(" ", "\\ "), f"'{spaced}'", "~/Downloads/My GPTK Copy/" + DMG_NAME):
            with self.subTest(raw=raw):
                code, env = self.run_cli("gptk", "license", "--", raw)
                self.assertEqual(code, 0, env)
                self.assertEqual(env["data"]["license_sha256"], hashlib.sha256(RTF).hexdigest())

    def test_import_needs_the_licence_then_lists(self) -> None:
        code, env = self.run_cli("gptk", "import", "--", self.dmg)
        self.assertEqual((code, env["name"], env["step"]), (14, "NEEDS_GPTK_LICENSE", "licence"))
        sha = hashlib.sha256(RTF).hexdigest()
        self.assertEqual(env["data"]["license_path"], gptk_license.text_path(self.r.root, sha))
        self.assertEqual(env["next_step"]["command"], f"gameport gptk import {shlex.quote(self.dmg)}")
        self.assertFalse(os.path.exists(layout.gptk_root(self.r.root)))
        self.imported()
        code, env = self.run_cli("gptk", "list")
        row = env["data"]["gptk"][0]
        self.assertEqual(
            (code, row["id"], row["build_status"], env["data"]["status"]), (0, GID, "known", "imported")
        )

    def test_list_without_any_build(self) -> None:
        code, env = self.run_cli("gptk", "list")
        self.assertEqual((code, env["data"]["status"], env["data"]["gptk"]), (0, "absent", []))

    def test_verify(self) -> None:
        self.imported()
        code, env = self.run_cli("gptk", "verify", GID)
        self.assertEqual(code, 0)
        statuses = {c["id"]: c["status"] for c in env["data"]["gptk"][0]["checks"]}
        self.assertEqual(statuses["files"], "ok")
        self.assertEqual(statuses["licence"], "ok")
        self.assertEqual(self.run_cli("gptk", "verify", "9.9-1-1")[0], 93)

    def damage(self, top: str) -> str:
        path = os.path.join(top, "redist", "lib", gptk_verify.WINDOWS_DIR, "d3d12.dll")
        os.chmod(os.path.dirname(path), 0o755)
        os.chmod(path, 0o644)
        write(path, b"modified")
        return path

    def test_gatekeeper_block(self) -> None:
        path = self.damage(self.imported())
        self.scenarios.append(
            {
                "argv_prefix": [gptk_verify.SPCTL],
                "rc": 3,
                "stderr": f"{path}: rejected\nsource=no usable signature\n",
            }
        )
        original = self.build_host

        def quarantined_host(**kwargs):
            host = original(**kwargs)
            host.xattrs[path] = {filetree.QUARANTINE: "0083;6afddf3c;;"}
            return host

        self.build_host = quarantined_host  # type: ignore[method-assign]
        code, env = self.run_cli("gptk", "verify", GID)
        self.assertEqual((code, env["name"]), (53, "QUARANTINE_BLOCKED"))
        self.assertTrue(any("rejected" in line for line in env["data"]["evidence"]))
        self.assertEqual(env["next_step"]["command"], "gameport gptk import <dmg>")

    def test_damage_without_quarantine(self) -> None:
        self.damage(self.imported())
        code, env = self.run_cli("gptk", "verify", GID, "--repair")
        self.assertEqual((code, env["name"]), (89, "COPY_VERIFY_FAILED"))

    def test_repair_clears_quarantine_on_verified_copies(self) -> None:
        top = self.imported()
        dylib = os.path.join(top, "redist", "lib", gptk_verify.DYLIB)
        original = self.build_host
        removed: list = []

        def quarantined_host(**kwargs):
            host = original(**kwargs)
            host.xattrs[dylib] = {filetree.QUARANTINE: "0083;6afddf3c;;"}
            removed.append(host)
            return host

        self.build_host = quarantined_host  # type: ignore[method-assign]
        code, env = self.run_cli("gptk", "verify", "--repair")
        self.assertEqual(
            (code, env["data"]["gptk"][0]["repaired"]), (0, ["removed quarantine from the verified copies"])
        )
        self.assertNotIn(filetree.QUARANTINE, removed[-1].xattrs[dylib])

    def test_repair_assembles_an_engine_whose_bridge_was_copied(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        self.imported()
        bridge = os.path.join(layout.engine_lib(self.r.root, EID), gptk_verify.UNIX_DIR, "d3d11.so")
        os.chmod(os.path.dirname(bridge), 0o755)
        os.remove(bridge)
        write(bridge, b"a copy of libd3dshared")
        code, env = self.run_cli("gptk", "verify", GID)
        self.assertEqual((code, env["name"]), (89, "COPY_VERIFY_FAILED"))
        self.assertEqual(env["next_step"]["command"], f"gameport gptk verify {GID} --repair")
        code, env = self.run_cli("gptk", "verify", GID, "--repair")
        result = env["data"]["gptk"][0]
        self.assertEqual((code, result["repaired"]), (0, [f"assembled the engine {EID} again"]))
        self.assertEqual(os.readlink(bridge), gptk_verify.BRIDGE_TARGET)
        self.assertEqual({c["id"]: c["status"] for c in result["checks"]}[f"engine:{EID}"], "ok")

    def test_an_engine_made_before_notices_travelled_gets_them_back_and_keeps_its_self_test(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        self.imported()
        notices = os.path.join(layout.engine_dir(self.r.root, EID), engine.NOTICES)
        os.chmod(notices, 0o755)
        shutil.rmtree(notices)
        engine.mark_selftest(self.state(), EID, "pass")
        code, env = self.run_cli("gptk", "verify", GID)
        self.assertEqual((code, env["name"]), (89, "COPY_VERIFY_FAILED"))
        self.assertEqual(env["next_step"]["command"], f"gameport gptk verify {GID} --repair")
        self.assertIn("puts back an engine's lost or changed notices", env["next_step"]["text"])
        self.assertNotIn("staging copy was discarded", env["next_step"]["text"], "nothing was staged here")
        calls = len(self.hosts[-1].calls) if self.hosts else 0
        code, env = self.run_cli("gptk", "verify", GID, "--repair")
        result = env["data"]["gptk"][0]
        self.assertEqual((code, result["repaired"]), (0, [f"put Apple's notices back into the engine {EID}"]))
        self.assertEqual(engine.selftest_status(self.r.root, EID), engine.PASS)
        self.assertEqual(sorted(os.listdir(notices)), sorted(gptk_verify.DOCS))
        self.assertFalse(os.access(notices, os.W_OK), "apple-notices/ is read-only again")
        rebuilt = [c["argv"][0] for c in self.hosts[-1].calls if c["argv"][0] in (engine.DITTO, "/bin/cp")]
        self.assertEqual(rebuilt, [], f"no reassembly after {calls} earlier calls")

    def test_the_repair_brings_the_notices_into_the_bottles_that_hold_apples_files(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        self.imported()
        notices = os.path.join(layout.engine_dir(self.r.root, EID), engine.NOTICES)
        os.chmod(notices, 0o755)
        shutil.rmtree(notices)
        write(layout.bottle_json(self.r.root, "demo"), json.dumps({"id": "demo", "engine": EID}).encode())
        source = os.path.join(layout.engine_lib(self.r.root, EID), engine.METALFX_DLL)
        placements.place(
            self.state().host, self.r.root, "demo", "d3dmetal.metalfx", [(source, "drive_c/nvngx.dll")]
        )
        code, env = self.run_cli("gptk", "verify", GID, "--repair")
        self.assertEqual(code, 0, env)
        self.assertEqual(
            env["data"]["gptk"][0]["repaired"],
            [
                f"put Apple's notices back into the engine {EID}",
                "brought Apple's notices up to date in the bottle demo",
            ],
        )
        bottle_notices = placements.notices_dir(self.r.root, "demo")
        self.assertEqual(sorted(os.listdir(bottle_notices)), sorted(gptk_verify.DOCS))

    def test_use_rollback_remove(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        self.imported()
        self.assertTrue(os.path.isdir(layout.engine_dir(self.r.root, EID)))
        self.assertEqual(self.run_cli("gptk", "use", "9.9-1-1")[0], 93)
        self.assertEqual(self.run_cli("gptk", "remove", "none", "--confirm", "none")[0], 2)
        code, env = self.run_cli("gptk", "use", GID)
        self.assertEqual((code, env["data"]["default_engine"]), (0, EID))
        code, env = self.run_cli("gptk", "use", "none")
        self.assertEqual(env["data"]["default_engine"], NONE_EID)
        code, env = self.run_cli("gptk", "rollback")
        self.assertEqual((code, env["data"]["default_engine"]), (0, EID))
        self.assertEqual(self.run_cli("gptk", "remove", GID, "--confirm", GID)[0], 94)
        self.run_cli("gptk", "use", "none")
        self.assertEqual(self.run_cli("gptk", "remove", GID)[0], 20)
        code, env = self.run_cli("gptk", "remove", GID, "--confirm", GID)
        self.assertEqual((code, env["data"]["removed"]), (0, [GID, EID]))
        self.assertFalse(os.path.exists(layout.gptk_dir(self.r.root, GID)))
        self.assertTrue(os.path.isfile(self.dmg), "the user's image is untouched")

    def test_import_makes_the_default_after_a_selftest(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license", "--", self.dmg)
        self.assertEqual((code, env["data"]["engine"]), (0, EID))
        self.assertEqual(env["data"]["default"]["default_engine"], EID)

    def human(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            list(argv),
            environ=self.env,
            stdin=io.StringIO(""),
            stdout=out,
            stderr=err,
            host_factory=self.build_host,
            cwd=self.r.base,
        )
        return code, out.getvalue(), err.getvalue()

    def test_import_lists_the_games_to_move_from_their_provisional_backend(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        plant_game(self.r.root, "old-game", engine_id=NONE_EID, provisional=True)
        move = "gameport game set old-game engine=default"
        code, out, err = self.human("gptk", "import", "--accept-gptk-license", "--", self.dmg)
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.splitlines()[-2:],
            [f"  Demo Game (old-game): {move}", f"GPTK {GID} is imported; engine {EID}."],
        )
        self.assertNotIn("Make a GPTK engine the default first", out)
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license", "--", self.dmg)
        self.assertEqual(env["data"]["provisional_games"][0]["command"], move)

    def test_import_says_to_make_a_gptk_engine_the_default_first(self) -> None:
        self.run_cli("runtime", "install", RUNTIME_ID)
        plant_game(self.r.root, "old-game", engine_id=NONE_EID, provisional=True)
        code, out, err = self.human("gptk", "import", "--accept-gptk-license", "--no-use", "--", self.dmg)
        self.assertEqual(code, 0, err)
        self.assertIn(f"Make a GPTK engine the default first: gameport gptk use {GID}", out.splitlines())

    def test_import_without_a_runtime_warns(self) -> None:
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license", "--", self.dmg)
        self.assertEqual((code, env["data"]["engine"]), (0, None))
        self.assertTrue(any("not installed" in w for w in env["data"]["warnings"]))

    def test_several_images_without_a_terminal(self) -> None:
        other = build_dmg(
            os.path.join(self.r.home, "Downloads", "Evaluation_environment_for_Windows_games_4.0_beta_2.dmg")
        )
        self.images[other] = build_volume(make_dir(self, "b2"))
        code, env = self.run_cli("gptk", "import", "--accept-gptk-license")
        self.assertEqual((code, env["name"], len(env["choices"])), (22, "NEEDS_CHOICE", 2))
