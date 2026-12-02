"""The D3DMetal proof (DESIGN 11.4, D-31): the adapter identity on record and D3DMetal mapped in vmmap of
every process whose command line names the program, with outputs shaped like the measured runs (spike-112 to
spike-116, spike-166)."""

from __future__ import annotations

import json
import os
import re
import unittest
from typing import Any
from unittest import mock

from tests.support.tmproots import make_dir
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, RUNTIME, World, make_engine

from gameport import layout, proof
from gameport.errors import GameportError

D3D12_ON_D3DMETAL = """program=gp-d3d12-smoke\r
api=d3d12\r
wine_version=11.19\r
adapter=AMD Compatibility Mode\r
vendor_id=0x1002\r
device_id=0x66AF\r
feature_level=12_1\r
swap_effect=flip_discard\r
"""
D3D12_BUILTIN = """program=gp-d3d12-smoke
adapter=Apple M6
vendor_id=0x106b
device_id=0x0000
feature_level=11_0
swap_effect=flip_discard
"""
PGREP_ARGV = ["/usr/bin/pgrep", "-f", "gp-d3d12-smoke\\.exe"]
PGREP_USAGE = """usage: pgrep [-Lfilnoqvx] [-d delim] [-F pidfile] [-G gid]
             [-P ppid] [-U uid] [-g pgrp] [-t tty] [-u euid]
             pattern ...
"""


def answer_pgrep_as_macos(host: Any, processes: dict[int, str]) -> None:
    """/usr/bin/pgrep -f on this host, as macOS 27.3 runs it (build-115): until `--`, an argument that
    starts with '-' is read as options, so with no pattern left it prints its usage (rc 2); a pattern is an
    extended regular expression searched in each process's command line (rc 0 with the pids, rc 1 when
    none matches)."""
    other = host._spawn

    def spawn(argv, env, cwd, timeout, stdin, stream):
        if argv[0] != proof.PGREP:
            return other(argv, env, cwd, timeout, stdin, stream)
        host.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        rest = list(argv[1:])
        while rest and rest[0].startswith("-"):
            if rest.pop(0) == "--":
                break
        if not rest:
            return 2, b"", PGREP_USAGE.encode(), False
        found = sorted(pid for pid, line in processes.items() if any(re.search(p, line) for p in rest))
        return (0 if found else 1), "".join(f"{pid}\n" for pid in found).encode(), b"", False

    host._spawn = spawn


def vmmap_text(pid: int, *images: str) -> str:
    """A `vmmap -w` listing in the tool's column layout; image paths go last on each line."""
    lines = [
        f"Process:         gp-d3d12-smoke.exe [{pid}]",
        "==== Non-writable regions for process",
        "REGION TYPE    START - END    [ VSIZE  RSDNT  DIRTY   SWAP] PRT/MAX SHRMOD PURGE    REGION DETAIL",
    ]
    for image in images:
        lines.append(
            f"__TEXT   1029c4000-1029c8000    [   16K    16K     0K     0K] r-x/r-x SM=COW          {image}"
        )
    return "\n".join(lines) + "\n"


class Proved(unittest.TestCase):
    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle("st", engine_id=GPTK_ENGINE, exe=None, kind="selftest")
        lib = os.path.realpath(layout.engine_lib(self.w.root, GPTK_ENGINE))
        self.d3dmetal = f"{lib}/external/D3DMetal.framework/Versions/A/D3DMetal"
        self.shared = f"{lib}/external/libd3dshared.dylib"

    def scenario(self, pids: str, maps: dict[int, str]) -> None:
        self.w.host.add(PGREP_ARGV, stdout=pids)
        for pid, text in maps.items():
            self.w.host.add(["/usr/bin/vmmap", "-w", str(pid)], stdout=text)

    def test_capture_checks_every_matching_pid(self) -> None:
        loader, game = 51001, 51002
        self.scenario(
            f"{loader}\n{game}\n",
            {loader: vmmap_text(loader, self.shared), game: vmmap_text(game, self.d3dmetal, self.shared)},
        )
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL)
        self.assertEqual((result["pids"], result["checked_pids"]), ([loader, game], [loader, game]))
        self.assertEqual(len(result["d3dmetal_images"]), 1)
        self.assertTrue(result["d3dmetal_images"][0].endswith("D3DMetal.framework/Versions/A/D3DMetal"))
        self.assertEqual((result["adapter"], result["vendor_id"], result["device_id"]), (
            "AMD Compatibility Mode", "0x1002", "0x66af"))  # fmt: skip
        self.assertEqual((result["signals"], result["proven"], result["reasons"]), (2, True, []))
        self.assertEqual(result["expected"]["gptk"], "4.0b3")

    def test_builtin_adapter_is_one_signal_only(self) -> None:
        self.scenario("51002\n", {51002: vmmap_text(51002, self.d3dmetal)})
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_BUILTIN)
        self.assertEqual(
            (result["signal_adapter"], result["signal_images"], result["proven"]), (False, True, False)
        )
        self.assertIn("'Apple M6'", result["reasons"][0])

    def test_a_libd3dshared_mapping_is_not_proof(self) -> None:
        self.scenario("51002\n", {51002: vmmap_text(51002, self.shared)})
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL)
        self.assertEqual((result["signals"], result["d3dmetal_images"]), (1, []))
        self.assertIn("vmmap showed no D3DMetal.framework/Versions/A/D3DMetal", result["reasons"][0])

    def test_another_wrappers_d3dmetal_does_not_count(self) -> None:
        other = os.path.join(make_dir(self), "Other Wrapper", "lib", "D3DMetal.framework", "Versions", "A")
        self.scenario("51002\n", {51002: vmmap_text(51002, os.path.join(other, "D3DMetal"))})
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL)
        self.assertEqual((result["d3dmetal_images"], len(result["other_d3dmetal_images"])), ([], 1))
        self.assertFalse(result["proven"])

    def test_an_engine_log_with_name_and_device_id_only(self) -> None:
        self.scenario("51002\n", {51002: vmmap_text(51002, self.d3dmetal)})
        unity = {"adapter": "AMD Compatibility Mode", "device_id": "0x66af"}
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", observed=unity)
        self.assertEqual((result["signal_adapter"], result["vendor_id"]), (True, None))
        name_only = proof.capture(
            self.w.ctx, "st", "gp-d3d12-smoke.exe", observed={"adapter": unity["adapter"]}
        )
        self.assertFalse(name_only["signal_adapter"], "the name alone is not the identity")
        other = proof.capture(
            self.w.ctx, "st", "gp-d3d12-smoke.exe", observed={**unity, "device_id": "0x1234"}
        )
        self.assertFalse(other["signal_adapter"])

    def test_no_running_process(self) -> None:
        self.w.host.add(PGREP_ARGV, rc=1)
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL)
        self.assertEqual((result["pids"], result["signals"]), ([], 1))
        self.assertIn("no process named gp-d3d12-smoke.exe was running", result["reasons"])

    def test_an_identity_variable_voids_the_adapter_signal(self) -> None:
        self.scenario("51002\n", {51002: vmmap_text(51002, self.d3dmetal)})
        env = {"WINEPREFIX": "x", "D3DM_VENDOR_ID": "0x1002"}
        result = proof.capture(self.w.ctx, "st", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL, env=env)
        self.assertEqual((result["signal_adapter"], result["proven"]), (False, False))
        self.assertIn("D3DM_VENDOR_ID", result["reasons"][0])

    def test_none_engine_cannot_prove_d3dmetal(self) -> None:
        self.w.bottle("st-none", engine_id=NONE_ENGINE, exe=None, kind="selftest")
        self.scenario("51003\n", {51003: vmmap_text(51003)})
        result = proof.capture(self.w.ctx, "st-none", "gp-d3d12-smoke.exe", report=D3D12_BUILTIN)
        self.assertIsNone(result["expected"])
        self.assertIn("carries no GPTK", result["reasons"][0])

    def test_unknown_gptk_version_relaxes_to_differs_from_the_negative_control(self) -> None:
        eid = make_engine(self.w.root, f"{RUNTIME}+4.1b1-34000000000000-1")
        self.w.bottle("st-new", engine_id=eid, exe=None, kind="selftest")
        lib = os.path.realpath(layout.engine_lib(self.w.root, eid))
        image = f"{lib}/external/D3DMetal.framework/Versions/A/D3DMetal"
        self.scenario("51004\n", {51004: vmmap_text(51004, image)})
        without = proof.capture(self.w.ctx, "st-new", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL)
        self.assertEqual((without["expected"], without["proven"]), (None, False))
        self.assertIn("--negative-control", without["reasons"][0])
        negative = proof.adapter_from_report(D3D12_BUILTIN)
        self.scenario("51004\n", {51004: vmmap_text(51004, image)})
        result = proof.capture(
            self.w.ctx, "st-new", "gp-d3d12-smoke.exe", report=D3D12_ON_D3DMETAL, negative=negative
        )
        self.assertEqual((result["signals"], result["proven"]), (2, True))
        same = proof.capture(
            self.w.ctx, "st-new", "gp-d3d12-smoke.exe", report=D3D12_BUILTIN, negative=negative
        )
        self.assertFalse(same["signal_adapter"])
        bare = proof.capture(
            self.w.ctx, "st-new", "gp-d3d12-smoke.exe", observed={"adapter": "Apple M6"}, negative=negative
        )
        self.assertFalse(bare["signal_adapter"], "the same name without ids does not differ")


class GameVerdictTest(unittest.TestCase):
    """A game launch is proven by D3DMetal in vmmap (signal 2); the adapter its engine log names is evidence
    that may confirm it (level two-signal) or contradict it (not proven), and its absence changes nothing."""

    def setUp(self) -> None:
        self.w = World(self)
        self.w.bottle("game", engine_id=GPTK_ENGINE, exe="Game.exe")
        lib = os.path.realpath(layout.engine_lib(self.w.root, GPTK_ENGINE))
        self.d3dmetal = f"{lib}/external/D3DMetal.framework/Versions/A/D3DMetal"
        self.shared = f"{lib}/external/libd3dshared.dylib"

    def verdict(self, *images: str, observed: dict | None = None, env: dict | None = None) -> dict:
        self.w.host.add(["/usr/bin/pgrep", "-f", "Game\\.exe"], stdout="51001\n51002\n")
        self.w.host.add(["/usr/bin/vmmap", "-w", "51001"], stdout=vmmap_text(51001, self.shared))
        self.w.host.add(["/usr/bin/vmmap", "-w", "51002"], stdout=vmmap_text(51002, *images))
        options = {"observed": observed} if observed is not None else {}
        result = proof.capture(self.w.ctx, "game", "Game.exe", env=env, **options)
        self.w.host.scenarios.clear()
        return proof.game_verdict(result)

    def test_d3dmetal_mapped_without_an_adapter_is_proven_by_images(self) -> None:
        found = self.verdict(self.d3dmetal)
        self.assertEqual((found["proven"], found["level"], found["images"]), (True, "images", True))
        self.assertEqual((found["adapter"], found["adapter_name"], found["signals"]), (None, None, 1))
        self.assertEqual(found["pids"], [51001, 51002])
        self.assertIn("no adapter", found["reasons"][0])

    def test_d3dmetals_own_adapter_makes_it_two_signal(self) -> None:
        unity = {"adapter": "AMD Compatibility Mode", "device_id": "0x66af"}
        found = self.verdict(self.d3dmetal, observed=unity)
        self.assertEqual((found["proven"], found["level"], found["adapter"]), (True, "two-signal", True))
        self.assertEqual((found["signals"], found["reasons"]), (2, []))

    def test_another_adapter_contradicts_d3dmetal(self) -> None:
        for observed in (
            {"adapter": "Apple M6", "vendor_id": "0x106b", "device_id": "0x0000"},
            {"adapter": "AMD Compatibility Mode", "device_id": "0x1234"},
        ):
            with self.subTest(observed=observed):
                found = self.verdict(self.d3dmetal, observed=observed)
                self.assertEqual((found["proven"], found["level"], found["adapter"]), (False, None, False))
                self.assertIn(f"names the adapter {observed['adapter']!r}", found["reasons"][0])

    def test_a_name_without_ids_and_an_identity_variable_are_no_evidence(self) -> None:
        name_only = self.verdict(self.d3dmetal, observed={"adapter": "AMD Compatibility Mode"})
        self.assertEqual(
            (name_only["proven"], name_only["level"], name_only["adapter"]), (True, "images", None)
        )
        apple = {"adapter": "Apple M6", "vendor_id": "0x106b"}
        overridden = self.verdict(self.d3dmetal, observed=apple, env={"D3DM_VENDOR_ID": "0x1002"})
        self.assertEqual((overridden["proven"], overridden["adapter"]), (True, None))
        self.assertIn("D3DM_VENDOR_ID", overridden["reasons"][0])

    def test_no_d3dmetal_image_in_any_matching_process_is_not_proven(self) -> None:
        unity = {"adapter": "AMD Compatibility Mode", "device_id": "0x66af"}
        found = self.verdict(self.shared, observed=unity)
        self.assertEqual((found["proven"], found["images"], found["adapter"]), (False, False, True))
        self.assertIn("vmmap showed no D3DMetal.framework/Versions/A/D3DMetal from", found["reasons"][0])
        self.assertIn("pid 51001, 51002", found["reasons"][0])

    def test_a_gptk_version_not_on_record_judges_only_the_macs_own_gpu(self) -> None:
        eid = make_engine(self.w.root, f"{RUNTIME}+4.1b1-34000000000000-1")
        self.w.bottle("newer", engine_id=eid, exe="Game.exe")
        lib = os.path.realpath(layout.engine_lib(self.w.root, eid))
        image = f"{lib}/external/D3DMetal.framework/Versions/A/D3DMetal"
        for observed, adapter in (
            ({"adapter": "Apple M6", "vendor_id": "0x106b"}, False),
            ({"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002"}, None),
        ):
            with self.subTest(observed=observed):
                self.w.host.add(["/usr/bin/pgrep", "-f", "Game\\.exe"], stdout="51004\n")
                self.w.host.add(["/usr/bin/vmmap", "-w", "51004"], stdout=vmmap_text(51004, image))
                found = proof.game_verdict(proof.capture(self.w.ctx, "newer", "Game.exe", observed=observed))
                self.w.host.scenarios.clear()
                self.assertEqual((found["adapter"], found["proven"]), (adapter, adapter is None))

    def test_a_program_whose_name_starts_with_a_dash_is_found(self) -> None:
        """pgrep reads an argument that starts with '-' as its options (build-115). A game whose main program
        is -game.exe still has its processes found, so D3DMetal mapped in one proves the launch."""
        answer_pgrep_as_macos(
            self.w.host,
            {
                51001: "/x/wine/bin/wine C:\\Games\\game\\-game.exe",
                51002: "C:\\Games\\game\\-game.exe -popupwindow",
                51003: "C:\\Games\\other\\xgame.exe",
                51004: "/bin/zsh -l",
            },
        )
        taken = self.w.host.run([proof.PGREP, "-f", "-game\\.exe"], self.w.host.system_env(), mutates=False)
        self.assertEqual((taken.rc, taken.stdout), (2, ""), "the stand-in reads a leading '-' as options")
        self.assertEqual(proof.find_pids(self.w.host, "xgame.exe"), [51003])
        self.assertEqual(proof.find_pids(self.w.host, "-game.exe"), [51001, 51002])
        self.w.host.add(["/usr/bin/vmmap", "-w", "51001"], stdout=vmmap_text(51001, self.shared))
        self.w.host.add(["/usr/bin/vmmap", "-w", "51002"], stdout=vmmap_text(51002, self.d3dmetal))
        found = proof.game_verdict(proof.capture(self.w.ctx, "game", "-game.exe"))
        self.assertEqual((found["pids"], found["proven"], found["level"]), ([51001, 51002], True, "images"))
        self.assertNotIn("no process named -game.exe was running", found["reasons"])

    def test_the_self_test_still_needs_both_signals(self) -> None:
        """capture() keeps the strict two-signal rule that selftest and selftest_run read."""
        self.w.host.add(["/usr/bin/pgrep", "-f", "Game\\.exe"], stdout="51002\n")
        self.w.host.add(["/usr/bin/vmmap", "-w", "51002"], stdout=vmmap_text(51002, self.d3dmetal))
        result = proof.capture(self.w.ctx, "game", "Game.exe", report="")
        self.assertEqual((result["signals"], result["proven"], result["signal_adapter"]), (1, False, False))
        self.assertEqual(result["reasons"], ["the program reported no adapter"])


class PureTest(unittest.TestCase):
    def test_adapter_from_report_normalises_ids(self) -> None:
        self.assertEqual(
            proof.adapter_from_report(D3D12_ON_D3DMETAL),
            {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002", "device_id": "0x66af",
             "feature_level": "12_1"},
        )  # fmt: skip
        self.assertEqual(proof.adapter_from_report("result=fail\n")["adapter"], None)

    def test_parse_report_last_value_wins_and_ignores_noise(self) -> None:
        text = "warning: cannot open report file x\nresult=fail\nresult=pass\nBad Key=1\nreason=a=b\n"
        self.assertEqual(proof.parse_report(text), {"result": "pass", "reason": "a=b"})

    def test_pgrep_pattern_matches_literally(self) -> None:
        self.assertEqual(proof.pgrep_pattern("gp-d3d12-smoke.exe"), "gp-d3d12-smoke\\.exe")
        self.assertEqual(proof.pgrep_pattern("Game (x64)+[1].exe"), "Game \\(x64\\)\\+\\[1]\\.exe")

    def test_pgrep_pattern_never_starts_with_a_dash(self) -> None:
        """pgrep would read it as options (build-115): a leading '-' becomes a bracket expression that matches
        only the dash itself."""
        for name in ("-game.exe", "--x-.exe", "-"):
            with self.subTest(name=name):
                pattern = proof.pgrep_pattern(name)
                self.assertFalse(pattern.startswith("-"), pattern)
                self.assertIsNotNone(re.fullmatch(pattern, name), pattern)
                self.assertIsNone(re.search(pattern, "x" + name[1:]), pattern)

    def test_mapped_images_keeps_spaces_and_skips_neighbours(self) -> None:
        base = "/Volumes/Games Disk/Application Support/gameport/engines/e/wine/lib/external"
        text = vmmap_text(
            7,
            f"{base}/D3DMetal.framework/Versions/A/D3DMetal",
            f"{base}/D3DMetal.framework/Versions/A/Resources/libmetalirconverter.dylib",
            "/private/var/db/oah/1/2/D3DMetal.aot",
        )
        self.assertEqual(proof.mapped_images(text), [f"{base}/D3DMetal.framework/Versions/A/D3DMetal"])

    def test_mapped_images_never_starts_at_the_protection_column(self) -> None:
        line = (
            "__TEXT  18b01a000-18b0d6000  [  752K   752K     0K     0K] r-x/r-x SM=COW          /usr/lib/dyld"
        )
        self.assertEqual(proof.mapped_images(line, marker="/usr/lib/dyld"), ["/usr/lib/dyld"])
        self.assertEqual(proof.mapped_images("r-x/r-x SM=COW D3DMetal.framework/Versions/A/D3DMetal"), [])

    def test_negative_control(self) -> None:
        identity = {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002", "device_id": "0x66af"}
        builtin = {"adapter": "Apple M6", "vendor_id": "0x106b", "checked_pids": [5], "d3dmetal_images": []}
        self.assertTrue(proof.negative_control({**builtin, "other_d3dmetal_images": []}, identity)["ok"])
        looks = {**builtin, **identity, "other_d3dmetal_images": []}
        self.assertIn("D3DMetal's adapter", proof.negative_control(looks, identity)["reasons"][0])
        mapped = {**builtin, "d3dmetal_images": ["/x/D3DMetal.framework/Versions/A/D3DMetal"]}
        self.assertFalse(proof.negative_control(mapped, identity)["ok"])
        unchecked = {**builtin, "checked_pids": []}
        self.assertIn("vmmap", proof.negative_control(unchecked, identity)["reasons"][0])

    def test_negative_control_needs_the_macs_own_gpu(self) -> None:
        identity = {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002", "device_id": "0x66af"}
        near = {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002", "device_id": "0x0000"}
        near.update(checked_pids=[5], d3dmetal_images=[], other_d3dmetal_images=[])
        self.assertEqual(proof.mac_vendor(), "0x106b")
        check = proof.negative_control(near, identity)
        self.assertFalse(check["ok"], "not D3DMetal's full identity, but not Apple's GPU either (D-31)")
        self.assertIn("not the Mac's own GPU (vendor 0x106b)", check["reasons"][0])
        unknown = proof.negative_control(near, None)
        self.assertFalse(unknown["ok"], "the relaxed signal 1 needs a real +none identity")

    def test_identity_file_on_record(self) -> None:
        data = proof.load_identities()
        row = next(r for r in data["builds"] if r["gptk"] == "4.0b3")
        self.assertEqual((row["adapter"], row["vendor_id"], row["device_id"]), (
            "AMD Compatibility Mode", "0x1002", "0x66af"))  # fmt: skip
        self.assertEqual(proof.image_marker(), "D3DMetal.framework/Versions/A/D3DMetal")
        self.assertIn("D3DM_VENDOR_ID", proof.never_set())

    def test_damaged_identity_file_is_state_invalid(self) -> None:
        path = os.path.join(make_dir(self), "identity.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"builds": [{"adapter": "x"}]}, handle)
        with mock.patch.dict(proof._cache, clear=True), self.assertRaises(GameportError) as caught:
            proof.load_identities(path)
        self.assertEqual((caught.exception.code, caught.exception.name), (90, "STATE_INVALID"))
