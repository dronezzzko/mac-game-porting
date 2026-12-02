"""Recipes (DESIGN 10.1): create_game's recipe.json and local.json, the schema and privacy rules (97), the
curated recipes in recipes/, export and `gameport recipe validate`."""

from __future__ import annotations

import copy
import glob
import json
import os
import unittest

from tests.unit.gamekit import EXE, GAME, GPTK_ENGINE, INSPECTION, TITLE, GameWorld

from gameport import layout, recipe, recipe_check, recipe_new
from gameport.errors import REPO_DIR, GameportError


def problems_of(doc: dict) -> list[str]:
    return recipe_check.problems(doc)


class CreateGameTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.doc = recipe.load(self.w.root, GAME)

    def test_recipe_is_portable_and_valid(self) -> None:
        self.assertEqual(problems_of(self.doc), [])
        self.assertEqual((self.doc["id"], self.doc["title"], self.doc["launch"]["exe"]), (GAME, TITLE, EXE))
        self.assertEqual(self.doc["source"]["store"], "gog")
        self.assertEqual(self.doc["source"]["store_ids"], {"gog": "1207658924"})
        self.assertEqual(self.doc["source"]["engine"]["name"], "Unity")
        self.assertEqual(self.doc["engine"]["requires"], ["d3dmetal"])
        self.assertEqual(self.doc["verdict"], {"tier": "info", "markers": ["store:gog-info"]})
        fingerprint = self.doc["source"]["fingerprint"]
        self.assertEqual(fingerprint["file_count"], 4)
        self.assertEqual(len(fingerprint["main_exe_sha256"]), 64)
        text = json.dumps(self.doc)
        for private in (self.w.root, self.w.home, self.w.source, "Demo Game\\\\"):
            self.assertNotIn(private, text)

    def test_local_json_holds_the_machine_local_part(self) -> None:
        local = recipe.local(self.w.root, GAME)
        self.assertEqual(local["source"], self.w.source)
        self.assertEqual(
            (local["bottle"], local["mode"], local["game_dir"]), (GAME, "copy", "C:\\Games\\Demo Game")
        )

    def test_provisional_without_gptk(self) -> None:
        report = copy.deepcopy(INSPECTION)
        report["backend"] = {"recommended": "dxvk", "provisional": True}
        doc = recipe_new.new_recipe(
            GAME,
            TITLE,
            report,
            {"engine": "rt+none", "sync": "none"},
            root=self.w.root,
            mode="copy",
            fp=self.doc["source"]["fingerprint"],
            args=[],
            values={},
        )
        self.assertEqual((doc["provisional"], doc["engine"]["requires"]), ("gptk-absent", []))
        self.assertEqual(problems_of(doc), [])

    def test_the_engine_log_switch_comes_from_engine_data(self) -> None:
        """A Unity player writes its log where -logFile says (unity-40, spike-118), and the D3DMetal proof
        reads the adapter from that log (spike-120), so every new Unity recipe carries the switch."""
        self.assertEqual(self.doc["launch"]["log_args"], ["-logFile", "{logdir_win}\\Player.log"])
        report = dict(copy.deepcopy(INSPECTION), engine=[{"name": "Unreal Engine", "version": None}])
        doc = recipe_new.new_recipe(
            GAME,
            TITLE,
            report,
            self.w.record(GAME),
            root=self.w.root,
            mode="copy",
            fp=self.doc["source"]["fingerprint"],
            args=[],
            values={},
        )
        self.assertEqual(doc["launch"]["log_args"], [])
        curated = copy.deepcopy(self.doc)
        curated["launch"]["log_args"] = []
        merged = copy.deepcopy(self.doc)
        recipe_new.merge_curated(merged, curated, keep_args=True, keep_values=True)
        self.assertEqual(merged["launch"]["log_args"], self.doc["launch"]["log_args"], "never dropped")

    def test_min_gptk_comes_from_the_import_record(self) -> None:
        """gptk import records "version" as D3DMetal's version plist keys (gptk_verify.read_version)."""
        path = layout.gptk_import_json(self.w.root, layout.split_engine_id(GPTK_ENGINE)[1])
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        record["version"] = {
            "CFBundleShortVersionString": "4.0b3",
            "SourceVersion": "33039000000000",
            "BuildVersion": "1",
        }
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        part = recipe_new.engine_part(self.w.root, self.w.record(GAME), ["d3dmetal"])
        self.assertEqual((part["min_runtime"], part["min_gptk"]), ("winecx-gptk-4.8.3", "4.0b3"))
        self.w.system()
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual(code, 0, env)
        checked = recipe.load(self.w.root, GAME)["verification"]["checked_on"]
        self.assertEqual((checked["macos"], checked["gptk"]), ("27.3", "4.0b3"))

    def test_baseline_values_round_trip(self) -> None:
        doc = copy.deepcopy(self.doc)
        doc["settings"] = {"hud.enabled": "on"}
        doc["dll_overrides"] = {"d3d11": "b"}
        doc["launch"]["args"] = ["-screen-fullscreen", "0"]
        values = recipe.baseline_values(doc)
        self.assertEqual(
            values,
            {"hud.enabled": "on", "dll_overrides.d3d11": "b", "launch.args": ["-screen-fullscreen", "0"]},
        )
        record = {"settings": values, "sync": "none"}
        again = copy.deepcopy(self.doc)
        recipe.sync_from_bottle(again, record)
        self.assertEqual((again["settings"], again["dll_overrides"]), (doc["settings"], doc["dll_overrides"]))
        self.assertEqual(again["launch"]["args"], doc["launch"]["args"])

    def test_a_missing_program_is_not_found(self) -> None:
        with self.assertRaises(GameportError) as caught:
            recipe.create_game(
                self.w.ctx,
                "other",
                title="X",
                bottle_id=GAME,
                source_path=self.w.source,
                mode="copy",
                exe_relpath="Missing.exe",
                args=[],
                settings={},
                inspection={},
            )
        self.assertEqual((caught.exception.name, caught.exception.code), ("NOT_FOUND", 93))
        self.assertFalse(os.path.exists(layout.game_dir(self.w.root, "other")))

    def test_curated_recipe_adds_its_log_switch_and_fixes(self) -> None:
        curated = copy.deepcopy(self.doc)
        curated["launch"]["log_args"] = ["-logFile", "{logdir_win}\\Player.log"]
        curated["launch"]["args"] = ["-screen-fullscreen", "0"]
        curated["fixes"] = [
            {
                "id": "intro-aside",
                "op": "move-aside",
                "from_glob": "Demo Game_Data/**/*.mp4",
                "applied": False,
                "files": [],
                "reason": "intro videos",
                "offer_on": ["black-screen"],
                "source": None,
            }
        ]
        folder = os.path.join(self.w.r.base, "curated")
        os.makedirs(folder)
        with open(os.path.join(folder, "demo.json"), "w", encoding="utf-8") as handle:
            json.dump(curated, handle)
        found = recipe_new.find_curated(self.doc["source"]["fingerprint"], folder)
        self.assertIsNotNone(found)
        doc = copy.deepcopy(self.doc)
        recipe_new.merge_curated(doc, found[1], keep_args=False, keep_values=False)
        self.assertEqual(doc["launch"]["log_args"], curated["launch"]["log_args"])
        self.assertEqual(doc["launch"]["args"], ["-screen-fullscreen", "0"])
        self.assertEqual([f["id"] for f in doc["fixes"]], ["intro-aside"])
        other = dict(self.doc["source"]["fingerprint"], main_exe_sha256="0" * 64)
        self.assertIsNone(recipe_new.find_curated(other, folder))


class PrivacyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.doc = recipe.load(self.w.root, GAME)

    def changed(self, **paths: object) -> dict:
        doc = copy.deepcopy(self.doc)
        for where, value in paths.items():
            node = doc
            keys = where.split("__")
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]] = value
        return doc

    def test_recipe_rejects_personal(self) -> None:
        home_path = "/" + "/".join(("Users", "x", "Games", "Demo"))
        address = "@".join(("player", "mail.test"))
        bad = {
            "a home path": self.changed(title=home_path),
            "a tilde path": self.changed(launch__workdir="~/Games"),
            "an e-mail address": self.changed(title=f"Demo by {address}"),
            "a GitHub token": self.changed(title="ghp_" + "a1B2" * 9),
            "a high-entropy word": self.changed(title="Demo k8Jq2mZx9Lr4Tb7Wc1Nv5Hs3Pd6Fy0Ag"),
            "a long hex run": self.changed(launch__args=["-key", "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b"]),
            "a credential key": self.changed(settings={"session": "x"}),
            "a drive path": self.changed(launch__args=["-data", "D:\\Saves"]),
            "another Windows user": self.changed(launch__args=["C:\\users\\alice\\AppData"]),
            "a URL with a query": self.changed(title="see https://example.com/x?user=me"),
            "file contents": self.changed(title="line one\nline two"),
            "an unknown key": self.changed(owner="me"),
        }
        for label, doc in bad.items():
            with self.subTest(label):
                found = problems_of(doc)
                self.assertTrue(found, label)
                with self.assertRaises(GameportError) as caught:
                    recipe_check.require(doc)
                self.assertEqual((caught.exception.name, caught.exception.code), ("RECIPE_INVALID", 97))
        allowed = self.changed(launch__args=["-logFile", "{logdir_win}\\Player.log", "%USERPROFILE%\\x"])
        self.assertEqual(problems_of(allowed), [])
        path = os.path.join(self.w.r.base, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(bad["a home path"], handle)
        self.w.system()
        code, env, _ = self.w.cli("--json", "recipe", "validate", path)
        self.assertEqual((code, env["name"]), (97, "RECIPE_INVALID"))
        self.assertTrue(any("unix path" in line for line in env["data"]["problems"]))

    def test_a_windows_switch_or_a_spaced_tilde_is_not_a_path(self) -> None:
        """CR-01: a GOG play task passes Windows switches such as /nologo (compat-34), and a title may hold
        " ~ ". A one-part word after / names no folder; a real unix or home path is still refused."""
        allowed = {
            "a switch": self.changed(launch__args=["/nologo"]),
            "switches after an argument": self.changed(launch__args=["-dx11", "/high", "/?", "/SILENT"]),
            "a log switch": self.changed(launch__log_args=["/log"]),
            "a tilde between words": self.changed(title="Game ~ Edition"),
            "a switch in the history": self.changed(
                history=[recipe.history_item("launch.args=-dx11 /high", "kept", "main menu reached")]
            ),
        }
        for label, doc in allowed.items():
            with self.subTest(label):
                self.assertEqual(problems_of(doc), [])
        home_path = "/" + "/".join(("Users", "x", "Games"))
        refused = (home_path, "~/Games", "~", "$HOME/x", "${HOME}/x", "-log /tmp/x.log", "/Volumes/G/x",
                   "/private/tmp/x", "/x/y", "/", "//server/share", "/nologo/",
                   "/" + "\\".join(("Users", "x", "Games")), "/Volumes\\G\\x", "/private\\tmp\\x",
                   "/LOG=$HOME", "/dir=~", "/x:${HOME}")  # fmt: skip
        for text in refused:
            with self.subTest(text):
                found = problems_of(self.changed(launch__args=["-x", text]))
                self.assertTrue(any("unix path" in line for line in found), found)

    def test_a_switch_set_on_the_game_reaches_its_recipe(self) -> None:
        """CR-01: game set launch.args=/nologo and then game confirm keep the switch in the recipe and its
        history, where the recipe rules refused it (97) after the ledger had already kept the change."""
        self.w.system()
        code, env, _ = self.w.cli("--json", "game", "set", GAME, "launch.args=/nologo")
        self.assertEqual(code, 0, env)
        code, env, _ = self.w.cli("--json", "game", "confirm", GAME, "--main-menu", "yes")
        self.assertEqual(code, 0, env)
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual((doc["launch"]["args"], doc["status"]), (["/nologo"], "working"))
        self.assertIn("launch.args=/nologo", [item["change"] for item in doc["history"]])

    def test_size_limit(self) -> None:
        doc, found = recipe_check.parse(b" " * (64 * 1024 + 1))
        self.assertIsNone(doc)
        self.assertIn("at most 65536 bytes", found[0])

    def test_unknown_setting_is_refused(self) -> None:
        found = problems_of(self.changed(settings={"no.such.key": "on"}))
        self.assertTrue(any("no.such.key" in line for line in found))

    def test_hashes_may_look_random(self) -> None:
        self.assertEqual(problems_of(self.doc), [])
        self.assertEqual(len(self.doc["source"]["fingerprint"]["main_exe_sha256"]), 64)


class CuratedRecipesTest(unittest.TestCase):
    def test_every_curated_recipe_validates(self) -> None:
        files = sorted(glob.glob(os.path.join(REPO_DIR, "recipes", "*.json")))
        self.assertTrue(files)
        for path in files:
            with self.subTest(os.path.basename(path)), open(path, "rb") as handle:
                doc, found = recipe_check.parse(handle.read())
                self.assertEqual(found, [])
                self.assertEqual(os.path.basename(path), f"{doc['id']}.json")
                self.assertIsNone(doc["engine"]["tested_with"] if doc["status"] != "working" else None)


class ExportAndValidateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()

    def test_export_default_then_validate(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "recipe", GAME, "--export")
        self.assertEqual(code, 0, env)
        exported = env["data"]["exported"]
        self.assertTrue(exported.startswith("~/") or exported.startswith("/"))
        path = os.path.join(layout.game_dir(self.w.root, GAME), "export", f"{GAME}.json")
        self.assertTrue(os.path.isfile(path))
        code, env, _ = self.w.cli("--json", "recipe", "validate", path)
        self.assertEqual((code, env["data"]["id"]), (0, GAME))

    def test_export_to_a_named_file_but_never_into_the_source(self) -> None:
        target = os.path.join(self.w.r.outside, "shared.json")
        code, env, _ = self.w.cli("--json", "game", "recipe", GAME, "--export", target)
        self.assertEqual(code, 0, env)
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["id"], GAME)
        code, env, _ = self.w.cli(
            "--json", "game", "recipe", GAME, "--export", os.path.join(self.w.source, "r.json")
        )
        self.assertEqual((code, env["name"]), (33, "PATH_FORBIDDEN"))
        self.assertFalse(os.path.exists(os.path.join(self.w.source, "r.json")))
        foreign = os.path.join(self.w.r.outside, "notes.json")
        with open(foreign, "w", encoding="utf-8") as handle:
            handle.write('{"id": "something else"}')
        code, env, _ = self.w.cli("--json", "game", "recipe", GAME, "--export", foreign)
        self.assertEqual((code, env["name"]), (94, "CONFLICT"))

    def test_show_recipe(self) -> None:
        code, env, _ = self.w.cli("--json", "game", "recipe", GAME)
        self.assertEqual((code, env["data"]["recipe"]["id"]), (0, GAME))


if __name__ == "__main__":
    unittest.main()
