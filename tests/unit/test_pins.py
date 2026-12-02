"""data/pins.json and data/gptk-builds.json, their readers, and the two maintainer tools that write them."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.support.tmproots import make_dir
from tests.unit.test_gptk import GID, RTF, build_dmg, build_volume
from tests.unit.test_runtime import GPHost

from gameport import gptk_verify, pins
from gameport.errors import REPO_DIR, GameportError


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), os.path.join(REPO_DIR, "tools", f"{name}.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class PinsFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = pins.load()

    def test_valid_and_as_designed(self) -> None:
        self.assertEqual(pins.validate(self.doc), [])
        default = pins.default_runtime(self.doc)
        self.assertEqual((default["id"], default["size"]), ("winecx-gptk-4.8.3", 479015992))
        self.assertEqual(
            default["sha256"], "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818"
        )
        self.assertEqual(len(pins.urls(default)), 2)
        self.assertEqual(
            default["layout"], {"wine": "Libraries/Wine", "dxvk": "Libraries/DXVK", "dxmt": "Libraries/DXMT"}
        )
        self.assertTrue(all(default["gates"].values()))
        fallback = pins.runtime_pin("winecx-gptk-4.8.1", self.doc)
        self.assertEqual(
            (fallback["default"], fallback["size"], fallback["verified"]), (False, 458712088, [])
        )
        self.assertEqual(default["verified"][0]["gptk"], GID)
        example = default["verified"][-1]["example_game"]
        self.assertIn("main menu reached on D3DMetal", example, "Tier B confirmed it (build-155)")
        self.assertNotIn("not yet", example)

    def test_artifacts_for_stage_0_and_the_toolchain(self) -> None:
        brew = pins.artifact("homebrew", self.doc)
        self.assertEqual(
            (brew["version"], brew["size"], brew["team_id"]), ("7.0.14", 155283700, "927JGANW46")
        )
        self.assertEqual(brew["sha256"], "8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789")
        with open(pins.PINS_FILE, encoding="utf-8") as handle:
            raw = json.load(handle)
        self.assertEqual(
            raw["homebrew"]["sha256"], brew["sha256"], "stage 0 reads homebrew.sha256 with plutil"
        )
        mingw = pins.artifact("llvm_mingw", self.doc)
        self.assertEqual((mingw["size"], mingw["sha256"][:12]), (125261696, "66cbd5178c4a"))
        self.assertEqual(mingw["urls"], [mingw["url"]])
        with self.assertRaises(ValueError):
            pins.artifact("winetricks", self.doc)

    def test_unknown_runtime_is_unpinned(self) -> None:
        with self.assertRaises(GameportError) as caught:
            pins.runtime_pin("wine-stable", self.doc)
        self.assertEqual((caught.exception.name, caught.exception.code), ("UNPINNED_ARTIFACT", 57))
        self.assertFalse(pins.is_pinned("wine-stable", self.doc))

    def test_validation_finds_each_problem(self) -> None:
        cases = {
            "https": lambda d: d["runtimes"][0]["urls"].append("http://example.com/x"),
            "sha256": lambda d: d["runtimes"][0].update(sha256="ABC"),
            "default": lambda d: d["runtimes"][1].update(default=True),
            "layout": lambda d: d["runtimes"][0]["layout"].pop("dxmt"),
            "gates": lambda d: d["runtimes"][0]["gates"].update(made_up=True),
            "unique": lambda d: d["runtimes"][1].update(id=d["runtimes"][0]["id"]),
            "size": lambda d: d["homebrew"].update(size=0),
            "media": lambda d: d.pop("media"),
        }
        for word, change in cases.items():
            with self.subTest(problem=word):
                doc = copy.deepcopy(self.doc)
                change(doc)
                self.assertTrue(any(word in p for p in pins.validate(doc)), pins.validate(doc))
        self.assertEqual(pins.validate({"schema": 2}), ["pins.json must be an object with schema 1"])

    def test_load_rejects_a_broken_file(self) -> None:
        base = make_dir(self, "pins")
        for text in ("{not json", json.dumps({"schema": 1})):
            path = os.path.join(base, "pins.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            pins._cache.pop(path, None)
            with self.subTest(text=text[:8]), self.assertRaises(GameportError) as caught:
                pins.load(path)
            self.assertEqual(caught.exception.name, "STATE_INVALID")

    def test_extracted_bytes(self) -> None:
        self.assertEqual(pins.extracted_bytes(pins.default_runtime(self.doc)), 1422819328)
        self.assertEqual(pins.extracted_bytes({"size": 10}), 30)


class BuildsFileTest(unittest.TestCase):
    def test_the_recorded_4_0b3_build(self) -> None:
        builds = gptk_verify.load_builds()
        build = gptk_verify.find_build(builds, GID)
        self.assertEqual(build["version"]["SourceVersion"], "33039000000000")
        self.assertEqual(
            build["license_sha256"], "5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8"
        )
        files = build["files"]
        self.assertEqual(sum(1 for f in files.values() if f["type"] == "file"), 18)
        self.assertEqual(sum(1 for f in files.values() if f["type"] == "link"), 10)
        self.assertEqual(
            files["external/libd3dshared.dylib"]["sha256"],
            "a70ba718a06c1372e0c7fe747dcd4c3ba6262791ccf0dd5cdebe6a8921c378ef",
        )
        for name in gptk_verify.FORWARDERS:
            self.assertEqual(
                files[f"wine/x86_64-unix/{name}.so"], {"type": "link", "target": gptk_verify.BRIDGE_TARGET}
            )
        self.assertIn(build["license_sha256"], gptk_verify.known_licenses(builds))


class RecordToolTest(unittest.TestCase):
    def test_record_a_volume_and_merge(self) -> None:
        tool = load_tool("record-gptk-build")
        base = make_dir(self, "rec")
        volume = build_volume(base)
        image = build_dmg(os.path.join(base, "image.dmg"))
        record = tool.build_record(volume, image, GPHost(home=base))
        self.assertEqual((record["id"], record["image"]["name"]), (GID, "image.dmg"))
        builds = os.path.join(base, "builds.json")
        with open(builds, "w", encoding="utf-8") as handle:
            json.dump({"schema": 1, "builds": [{"id": GID, "old": True}, {"id": "other"}]}, handle)
        merged = tool.merged(builds, record)
        self.assertEqual([b["id"] for b in merged["builds"]], ["other", GID])
        mismatch = build_dmg(os.path.join(base, "other.dmg"), rtf=RTF + b"x")
        with self.assertRaises(SystemExit):
            tool.build_record(volume, mismatch, GPHost(home=base))

    def test_main_reports_a_bad_volume(self) -> None:
        tool = load_tool("record-gptk-build")
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(tool.main([make_dir(self, "empty")]), 1)
        self.assertIn("layout differs", err.getvalue())


class PinToolTest(unittest.TestCase):
    RELEASE = {
        "immutable": False,
        "assets": [
            {
                "name": "Libraries.tar.gz",
                "size": 479015992,
                "digest": "sha256:08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818",
                "browser_download_url": "https://downloads.example.com/runtime-v4.8.3/Libraries.tar.gz",
            },
            {
                "name": "Libraries.tar.gz.sha256",
                "size": 83,
                "browser_download_url": "https://downloads.example.com/runtime-v4.8.3/Libraries.tar.gz.sha256",
            },
        ],
    }
    SHA_FILE = "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818  Libraries.tar.gz\n"

    def setUp(self) -> None:
        self.tool = load_tool("pin-runtime")

    def test_runtime_id(self) -> None:
        self.assertEqual(self.tool.runtime_id("frankea/winecx-gptk", "runtime-v4.8.3"), "winecx-gptk-4.8.3")
        self.assertEqual(self.tool.runtime_id("dappermint/winecx-gptk", "v4.9.0"), "winecx-gptk-4.9.0")

    def test_digests_must_agree(self) -> None:
        sha = self.tool.expected_sha256(self.RELEASE, "Libraries.tar.gz", self.SHA_FILE)
        self.assertEqual(sha, self.SHA_FILE.split()[0])
        with self.assertRaises(self.tool.PinError):
            self.tool.expected_sha256(self.RELEASE, "Libraries.tar.gz", "0" * 64 + "  Libraries.tar.gz\n")
        with self.assertRaises(self.tool.PinError):
            self.tool.expected_sha256(self.RELEASE, "missing.tar.gz", self.SHA_FILE)

    def test_new_rows_are_never_the_default(self) -> None:
        gates = {"ntdll_exports___wine_unix_call_dispatcher": True, "winemac_exports__macdrv_functions": True}
        row = self.tool.build_row(
            "frankea/winecx-gptk",
            "runtime-v4.8.3",
            self.RELEASE,
            "Libraries.tar.gz",
            self.SHA_FILE.split()[0],
            gates,
        )
        self.assertEqual((row["id"], row["default"], row["verified"]), ("winecx-gptk-4.8.3", False, []))
        doc = copy.deepcopy(pins.load())
        doc["runtimes"].append(dict(row, id="winecx-gptk-test"))
        self.assertEqual(pins.validate(doc), [])

    def test_main_stops_on_a_bad_release(self) -> None:
        base = make_dir(self, "pin")
        saved = os.path.join(base, "release.json")
        with open(saved, "w", encoding="utf-8") as handle:
            json.dump({"assets": []}, handle)
        err, out = io.StringIO(), io.StringIO()
        with redirect_stderr(err), redirect_stdout(out):
            code = self.tool.main(
                ["frankea/winecx-gptk", "runtime-v4.8.3", "--release-json", saved, "--work", base]
            )
        self.assertEqual(code, 1)
        self.assertIn("no asset named", err.getvalue())
        self.assertEqual(os.listdir(base), ["release.json"], "the download folder is removed")
