"""selftest: the three test programs in a per-engine bottle, the D3DMetal proof on GPTK engines, the DXVK and
vkd3d fallback on +none, the negative control, prove_engine and warm_up. Program outputs follow the measured
runs: D3DMetal "AMD Compatibility Mode" 0x1002/0x66af (spike-112, spike-114), builtin "Apple M6" 0x106b
(spike-47, spike-52), gp-mf-smoke with one H.264 and one AAC decoder (spike-133)."""

from __future__ import annotations

import argparse
import io
import json
import os
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, RUNTIME, World, make_engine
from tests.unit.test_helpers import make_helpers

from gameport import bottle, cli, defaults, engine, layout, selftest, selftest_run
from gameport.errors import GameportError
from gameport.state import State

D3DMETAL = ("AMD Compatibility Mode", "0x1002", "0x66af")
BUILTIN = ("Apple M6", "0x106b", "0x0000")
MEDIA_OK = """program=gp-mf-smoke
mfstartup_hresult=0x00000000
h264_enum_hresult=0x00000000
h264_decoders=1
h264_activate_hresult=0x00000000
aac_enum_hresult=0x00000000
aac_decoders=1
aac_activate_hresult=0x00000000
elapsed_ms=3012
result=pass
"""


def d3d_out(api: str, identity: tuple[str, str, str], level: str, *, fail: str = "") -> str:
    lines = [f"program=gp-{api}-smoke", f"api={api}", "wine_version=11.19", f"adapter={identity[0]}"]
    lines += [f"vendor_id={identity[1]}", f"device_id={identity[2]}"]
    if fail:
        return "\n".join([*lines, f"reason={fail}", "result=fail", "exit_code=12"]) + "\n"
    lines += [
        f"feature_level={level}",
        "swap_effect=flip_discard",
        "frames_presented=934",
        "elapsed_ms=10010",
    ]
    lines += ["readback_center=336699ff", "readback_expected=336699ff", "readback_ok=1", "result=pass"]
    return "\n".join([*lines, "exit_code=0"]) + "\n"


class Clock:
    def __init__(self) -> None:
        self.now, self.slept = 1000.0, []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def configure(host: Any, root: str, *, session: str = "Aqua", cache: str | None = None) -> None:
    host.add(["/bin/launchctl", "managername"], stdout=f"{session}\n")
    if cache is not None:
        host.add(["/usr/bin/getconf", "DARWIN_USER_CACHE_DIR"], stdout=f"{cache}/\n")


def write_record(root: str, eid: str) -> None:
    runtime, gid = layout.split_engine_id(eid)
    record = {"schema": 1, "id": eid, "runtime": runtime, "gptk": gid}
    record["selftest"] = {"status": "unproven", "last": None}
    with open(layout.engine_json(root, eid), "w", encoding="utf-8") as handle:
        json.dump(record, handle)


class Lab:
    """A root with both engines, the built helpers and scripted test programs; pids grow per engine."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.w = World(test)
        self.root, self.host = self.w.root, self.w.host
        with open(layout.runtime_files_json(self.root, RUNTIME), "w", encoding="utf-8") as handle:
            json.dump({"files": {}}, handle)
        for eid in (GPTK_ENGINE, NONE_ENGINE):
            write_record(self.root, eid)
        make_helpers(self.root)
        self.cache = make_dir(test, "user-cache")
        configure(self.host, self.root, cache=self.cache)
        self.clock = Clock()
        for name, func in (("_now", self.clock.time), ("_sleep", self.clock.sleep)):
            patcher = mock.patch.object(selftest_run, name, func)
            patcher.start()
            test.addCleanup(patcher.stop)
        self.pid = 61000

    def wine(self, eid: str) -> str:
        return layout.engine_wine(self.root, eid)

    def image(self, eid: str) -> str:
        lib = os.path.realpath(layout.engine_lib(self.root, eid))
        return f"{lib}/external/D3DMetal.framework/Versions/A/D3DMetal"

    def program(
        self, eid: str, api: str, out: str, *, rc: int = 0, d3dmetal: bool, hangs: bool = False
    ) -> None:
        """One run of a D3D program: its spawn, a pgrep that also finds the loader, and both vmmaps."""
        name = f"gp-{api}-smoke"
        self.host.add_spawn([self.wine(eid), f"C:\\gameport\\bin\\{name}.exe"], rc=rc, stdout=out, polls=3,
                            hangs=hangs, times=1)  # fmt: skip
        loader, game = self.pid + 1, self.pid + 2
        self.pid += 2
        self.host.add(["/usr/bin/pgrep", "-f", f"{name}\\.exe"], stdout=f"{loader}\n{game}\n", times=1)
        self.host.add(["/usr/bin/vmmap", "-w", str(loader)], stdout="Process: wine\n", times=1)
        mapped = f"__TEXT 1-2 [ 16K] r-x/r-x SM=COW          {self.image(eid)}\n" if d3dmetal else ""
        self.host.add(["/usr/bin/vmmap", "-w", str(game)], stdout=f"Process: {name}.exe\n{mapped}", times=1)

    def media(self, eid: str, out: str = MEDIA_OK, rc: int = 0) -> None:
        self.host.add([self.wine(eid), "C:\\gameport\\bin\\gp-mf-smoke.exe"], rc=rc, stdout=out, times=1)

    def gptk_ok(self) -> None:
        self.media(GPTK_ENGINE)
        self.program(GPTK_ENGINE, "d3d11", d3d_out("d3d11", D3DMETAL, "11_1"), d3dmetal=True)
        self.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)

    def none_ok(self, apis: tuple[str, ...] = ("d3d11", "d3d12")) -> None:
        for api in apis:
            self.program(NONE_ENGINE, api, d3d_out(api, BUILTIN, "11_0"), d3dmetal=False)


def args(**values: Any) -> argparse.Namespace:
    base = {"api": "all", "engine": None, "negative_control": False, "keep_bottle": False}
    return argparse.Namespace(**{**base, "require_d3dmetal": False, **values})


def unrecorded_engine(lab: Lab) -> str:
    """An engine on a GPTK version that data/gptk-adapter-identity.json does not list, scripted to render on
    D3DMetal after the +none negative control (which runs first)."""
    eid = make_engine(lab.root, f"{RUNTIME}+4.1b1-34000000000000-1")
    write_record(lab.root, eid)
    lab.none_ok()
    lab.media(eid)
    lab.program(eid, "d3d11", d3d_out("d3d11", D3DMETAL, "11_1"), d3dmetal=True)
    lab.program(eid, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
    return eid


def bottle_exists(root: str, eid: str) -> bool:
    return os.path.isdir(layout.bottle_dir(root, selftest_run.bottle_id(eid)))


class SelftestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab(self)
        self.w = self.lab.w

    def run_selftest(self, **values: Any) -> dict[str, Any]:
        return selftest.run(self.w.ctx, args(**values))

    def failure(self, **values: Any) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            self.run_selftest(**values)
        return caught.exception

    def test_all_pass_with_the_proof_on_the_gptk_engine(self) -> None:
        self.lab.gptk_ok()
        result = self.run_selftest()
        self.assertEqual((result["engine"], result["result"]), (GPTK_ENGINE, "pass"))
        self.assertEqual(list(result["apis"]), ["media", "d3d11", "d3d12"])
        for api, level in (("d3d11", "11_1"), ("d3d12", "12_1")):
            item = result["apis"][api]
            self.assertEqual((item["passed"], item["proven"], item["signals"]), (True, True, 2))
            self.assertEqual((item["adapter"], item["feature_level"]), ("AMD Compatibility Mode", level))
        self.assertEqual(result["apis"]["media"]["h264_decoders"], "1")
        self.assertIn("d3d12 pass (D3DMetal proven)", result["message"])
        self.assertEqual(engine.selftest_status(self.w.root, GPTK_ENGINE), "pass")
        self.assertFalse(bottle_exists(self.w.root, GPTK_ENGINE), "the self-test bottle is removed")
        spawned = [c for c in self.w.host.calls if c.get("spawn")]
        self.assertEqual([c["argv"][2:] for c in spawned], [["--seconds", "10"], ["--seconds", "10"]])
        self.assertTrue(all("WINEDLLOVERRIDES" not in c["env"] for c in spawned))
        self.assertTrue(
            all(c["env"]["WINEPREFIX"].endswith(f"_selftest-{GPTK_ENGINE}/prefix") for c in spawned)
        )
        self.assertTrue(all("D3DM_VENDOR_ID" not in c["env"] for c in spawned))
        logs = os.listdir(layout.logs_dir(self.w.root, "selftest"))
        self.assertEqual(len(logs), 1)
        self.assertTrue(
            self.w.host.unused() == [] or all(p[0] == "/bin/launchctl" for p in self.w.host.unused())
        )

    def test_keep_bottle(self) -> None:
        self.lab.gptk_ok()
        result = self.run_selftest(keep_bottle=True)
        self.assertEqual(result["bottle"], selftest_run.bottle_id(GPTK_ENGINE))
        self.assertTrue(bottle_exists(self.w.root, GPTK_ENGINE))
        copies = os.listdir(layout.bottle_tool_dir(self.w.root, result["bottle"], "bin"))
        self.assertEqual(sorted(copies), ["gp-d3d11-smoke.exe", "gp-d3d12-smoke.exe", "gp-mf-smoke.exe"])

    def test_require_d3dmetal_without_both_signals_is_render_unproven(self) -> None:
        self.lab.media(GPTK_ENGINE)
        self.lab.program(GPTK_ENGINE, "d3d11", d3d_out("d3d11", D3DMETAL, "11_1"), d3dmetal=True)
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=False)
        err = self.failure(require_d3dmetal=True)
        self.assertEqual((err.code, err.name), (84, "RENDER_UNPROVEN"))
        self.assertIn("d3d12", err.message)
        self.assertTrue(any("vmmap showed no" in line for line in err.evidence))
        self.assertEqual(engine.selftest_status(self.w.root, GPTK_ENGINE), "unproven")
        again = f"gameport selftest all --engine {GPTK_ENGINE} --keep-bottle"
        step = err.next_step_dict()
        self.assertEqual(step["command"], again)
        self.assertIn(f"`{again}`", step["text"], "the text names the same command, not a game's")

    def test_unproven_without_the_flag_is_selftest_failed(self) -> None:
        self.lab.media(GPTK_ENGINE)
        self.lab.program(GPTK_ENGINE, "d3d11", d3d_out("d3d11", BUILTIN, "11_0"), d3dmetal=False)
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        err = self.failure()
        self.assertEqual((err.code, err.name), (85, "SELFTEST_FAILED"))
        self.assertIn("D3DMetal unproven", err.message)
        self.assertEqual(err.data["apis"]["d3d11"]["signals"], 0)

    def test_a_failing_program_is_selftest_failed(self) -> None:
        self.lab.media(GPTK_ENGINE)
        self.lab.program(
            GPTK_ENGINE, "d3d11", d3d_out("d3d11", D3DMETAL, "", fail="D3D11CreateDevice failed"), rc=12,
            d3dmetal=True,
        )  # fmt: skip
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        err = self.failure(require_d3dmetal=True)
        self.assertEqual((err.code, err.name), (85, "SELFTEST_FAILED"))
        self.assertIn("d3d11: D3D11CreateDevice failed", err.evidence)
        self.assertEqual(err.data["result"], "fail")
        record = engine.read_engine(self.w.root, GPTK_ENGINE)
        self.assertEqual(record["selftest"]["last"]["result"], "fail")

    def test_a_partial_pass_records_nothing(self) -> None:
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        result = self.run_selftest(api="d3d12")
        self.assertEqual((list(result["apis"]), result["result"]), (["d3d12"], "pass"))
        self.assertIsNone(engine.read_engine(self.w.root, GPTK_ENGINE)["selftest"]["last"])

    def test_media_failure(self) -> None:
        self.lab.media(GPTK_ENGINE, out="program=gp-mf-smoke\nh264_decoders=0\nresult=fail\n", rc=21)
        err = self.failure(api="media")
        self.assertEqual(err.code, 85)
        self.assertIn("media: exit 21 (no H.264 decoder)", err.evidence)

    def test_hung_program_is_stopped_and_fails(self) -> None:
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True, hangs=True)
        err = self.failure(api="d3d12")
        self.assertEqual(err.code, 85)
        self.assertIn("d3d12: it did not exit", err.evidence)
        self.assertIn(9, self.w.host.signals, "the hung program was killed")
        servers = [c["argv"][1] for c in self.w.calls() if os.path.basename(c["argv"][0]) == "wineserver"]
        self.assertGreaterEqual(servers.count("-k"), 2, "wineserver -k after the hang and before the removal")

    def test_none_engine_uses_dxvk_for_d3d11_and_needs_no_proof(self) -> None:
        self.lab.media(NONE_ENGINE)
        self.lab.none_ok()
        result = self.run_selftest(engine=NONE_ENGINE, keep_bottle=True)
        self.assertEqual(result["result"], "pass")
        d3d11 = next(c for c in self.w.host.calls if c.get("spawn") and "gp-d3d11-smoke" in c["argv"][1])
        self.assertEqual(d3d11["env"]["WINEDLLOVERRIDES"], "d3d11,d3d10core=n,b")
        d3d12 = next(c for c in self.w.host.calls if c.get("spawn") and "gp-d3d12-smoke" in c["argv"][1])
        self.assertNotIn("WINEDLLOVERRIDES", d3d12["env"])
        folder = layout.bottle_tool_dir(self.w.root, selftest_run.bottle_id(NONE_ENGINE), "bin")
        with open(os.path.join(folder, "d3d11.dll"), "rb") as handle:
            self.assertEqual(handle.read(), b"dxvk x64 d3d11")
        self.assertTrue(os.path.isfile(os.path.join(folder, "d3d10core.dll")))
        self.assertEqual(engine.selftest_status(self.w.root, NONE_ENGINE), "pass")

    def test_none_engine_with_require_d3dmetal(self) -> None:
        self.lab.none_ok(("d3d12",))
        err = self.failure(engine=NONE_ENGINE, api="d3d12", require_d3dmetal=True)
        self.assertEqual(err.code, 84)
        self.assertTrue(any("carries no GPTK" in line for line in err.evidence))

    def test_negative_control_passes(self) -> None:
        self.lab.none_ok()
        self.lab.gptk_ok()
        result = self.run_selftest(negative_control=True)
        negative = result["negative_control"]
        self.assertEqual((negative["engine"], negative["ok"]), (NONE_ENGINE, True))
        self.assertEqual(negative["apis"]["d3d12"]["adapter"], "Apple M6")
        self.assertFalse(bottle_exists(self.w.root, NONE_ENGINE))
        order = [c["env"]["WINEPREFIX"] for c in self.w.host.calls if c.get("spawn")]
        self.assertIn(f"_selftest-{NONE_ENGINE}", order[0], "the negative control runs first")

    def test_negative_control_that_looks_like_d3dmetal_fails(self) -> None:
        self.lab.program(NONE_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=False)
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        err = self.failure(api="d3d12", negative_control=True)
        self.assertEqual(err.code, 85)
        self.assertIn("negative control", err.message)
        self.assertTrue(any("D3DMetal's adapter" in line for line in err.evidence))

    def test_negative_control_must_show_the_macs_own_gpu(self) -> None:
        near = ("AMD Compatibility Mode", "0x1002", "0x0000")
        self.lab.program(NONE_ENGINE, "d3d12", d3d_out("d3d12", near, "11_0"), d3dmetal=False)
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        err = self.failure(api="d3d12", negative_control=True)
        self.assertEqual(err.code, 85)
        self.assertTrue(any("not the Mac's own GPU (vendor 0x106b)" in line for line in err.evidence))

    def test_an_unrecorded_gptk_version_runs_the_negative_control_itself(self) -> None:
        new = unrecorded_engine(self.lab)
        result = self.run_selftest(engine=new, require_d3dmetal=True)
        self.assertEqual((result["result"], result["negative_control"]["ok"]), ("pass", True))
        self.assertEqual((result["apis"]["d3d11"]["proven"], result["apis"]["d3d12"]["proven"]), (True, True))
        order = [c["env"]["WINEPREFIX"] for c in self.w.host.calls if c.get("spawn")]
        self.assertIn(f"_selftest-{NONE_ENGINE}", order[0], "the negative control runs first, unasked")
        self.assertEqual(engine.selftest_status(self.w.root, new), "pass")

    def test_a_game_bottle_under_the_selftest_id_is_neither_used_nor_deleted(self) -> None:
        bid = selftest_run.bottle_id(GPTK_ENGINE)
        self.w.bottle(bid, engine_id=GPTK_ENGINE, exe="Game.exe", kind="game")
        save = os.path.join(layout.bottle_user_profile(self.w.root, bid), "save.dat")
        with open(save, "w", encoding="utf-8") as handle:
            handle.write("saved game")
        self.lab.gptk_ok()
        err = self.failure()
        self.assertEqual((err.code, err.name), (94, "CONFLICT"))
        self.assertTrue(os.path.isfile(save), "the game's bottle and saves stay")
        self.assertEqual(bottle.load(self.w.state, bid)["kind"], "game")
        self.assertFalse([c for c in self.w.host.calls if c.get("spawn")], "nothing ran in the game's bottle")

    def test_shader_cache_entries_of_the_programs_are_recorded(self) -> None:
        d3dm = os.path.join(self.lab.cache, "d3dm")
        os.makedirs(os.path.join(d3dm, "gp-d3d11-smoke.exe"))
        original = self.w.host._popen

        def popen(argv: list[str], *rest: Any) -> Any:
            for name in (argv[1].rsplit("\\", 1)[-1], "Desperados III.exe"):
                os.makedirs(os.path.join(d3dm, name), exist_ok=True)
            return original(argv, *rest)

        self.lab.gptk_ok()
        with mock.patch.object(self.w.host, "_popen", popen):
            self.run_selftest()
        found = [e for e in self.w.state.manifest(reload=True).entries if e["kind"] == "external-cache"]
        entry = (
            "external:d3dm-cache:_selftest:gp-d3d12-smoke.exe",
            "$DARWIN_USER_CACHE_DIR/d3dm/gp-d3d12-smoke.exe",
        )
        self.assertEqual(
            [(e["id"], e["path"], e["owned"]) for e in found],
            [(*entry, True)],
            "only the program's own new entry: not one that predates the run, nor another program's",
        )

    def test_no_desktop_session(self) -> None:
        self.w.host.scenarios.clear()
        configure(self.w.host, self.w.root, session="Background")
        err = self.failure()
        self.assertEqual((err.code, err.name), (26, "NEEDS_GUI_SESSION"))

    def test_unknown_engine(self) -> None:
        err = self.failure(engine="winecx-gptk-4.8.3+9.9b9-1-1")
        self.assertEqual(err.code, 93)
        self.assertIn(GPTK_ENGINE, [c["value"] for c in err.choices])
        self.assertEqual(self.failure(engine="not-an-engine").code, 2)


class ProveAndWarmUpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lab = Lab(self)
        self.w = self.lab.w

    def test_prove_engine_reports_without_recording(self) -> None:
        self.lab.gptk_ok()
        report = selftest.prove_engine(self.w.ctx, GPTK_ENGINE)
        self.assertEqual((report["result"], report["engine"]), ("pass", GPTK_ENGINE))
        self.assertIsNone(report["negative_control"], "4.0b3's identity is on record")
        self.assertEqual(engine.selftest_status(self.w.root, GPTK_ENGINE), "unproven")

    def test_prove_engine_on_an_unrecorded_gptk_version(self) -> None:
        new = unrecorded_engine(self.lab)
        record = defaults.ensure_proven(self.w.ctx, new)
        self.assertEqual(record["selftest"]["status"], "pass", record)
        details = record["selftest"]["last"]["details"]
        self.assertEqual((details["result"], details["negative_control"]["ok"]), ("pass", True))

    def test_defaults_ensure_proven_calls_prove_engine(self) -> None:
        self.lab.gptk_ok()
        record = defaults.ensure_proven(self.w.ctx, GPTK_ENGINE)
        self.assertEqual(record["selftest"]["status"], "pass")
        self.assertTrue(record["selftest"]["last"]["details"]["apis"]["d3d12"]["proven"])

    def test_prove_engine_failure_is_a_fail_result(self) -> None:
        self.lab.media(GPTK_ENGINE)
        self.lab.program(GPTK_ENGINE, "d3d11", d3d_out("d3d11", D3DMETAL, "11_1"), d3dmetal=False)
        self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        report = selftest.prove_engine(self.w.ctx, GPTK_ENGINE)
        self.assertEqual(report["result"], "fail")
        with self.assertRaises(GameportError) as caught:
            self.lab.media(GPTK_ENGINE)
            self.lab.program(GPTK_ENGINE, "d3d11", d3d_out("d3d11", BUILTIN, "11_0"), d3dmetal=False)
            self.lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
            defaults.ensure_proven(self.w.ctx, GPTK_ENGINE)
        self.assertEqual(caught.exception.code, 85)

    def test_warm_up_runs_gp_mf_smoke_once(self) -> None:
        self.lab.media(GPTK_ENGINE)
        first = selftest.warm_up(self.w.ctx, GPTK_ENGINE)
        self.assertEqual(first["result"], "pass")
        registry = layout.gst_registry(self.w.root, GPTK_ENGINE)
        with open(registry, "wb") as handle:
            handle.write(b"registry")
        second = selftest.warm_up(self.w.ctx, GPTK_ENGINE)
        self.assertEqual(second["result"], "skipped")
        runs = [c for c in self.w.host.calls if c["argv"][1:2] == ["C:\\gameport\\bin\\gp-mf-smoke.exe"]]
        self.assertEqual(len(runs), 1)


class CliTest(unittest.TestCase):
    def test_selftest_through_the_cli(self) -> None:
        lab = Lab(self)
        lab.program(GPTK_ENGINE, "d3d12", d3d_out("d3d12", D3DMETAL, "12_1"), d3dmetal=True)
        hosts = []

        def build(**kwargs: Any) -> Any:
            host = lab.host
            host.dry_run = kwargs.get("dry_run", False)
            hosts.append(host)
            return host

        out = io.StringIO()
        env = {"HOME": lab.w.home, "GAMEPORT_ROOT": lab.root, "LANG": "en_US.UTF-8"}
        code = cli.main(
            ["--json", "selftest", "d3d12", "--engine", GPTK_ENGINE, "--require-d3dmetal"],
            environ=env, stdin=io.StringIO(""), stdout=out, stderr=io.StringIO(), host_factory=build,
            cwd=lab.w.r.base,
        )  # fmt: skip
        envelope = json.loads(out.getvalue())
        self.assertEqual((code, envelope["name"]), (0, "OK"), envelope)
        self.assertTrue(envelope["data"]["apis"]["d3d12"]["proven"])
        self.assertTrue(State(lab.root, lab.host, home=lab.w.home).exists())
