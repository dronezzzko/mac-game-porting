"""rules.py: the vendored SteamDB rules (compile, pins, matching, the deducing pass), AreWeAntiCheatYet
lookups, and the Detect It Easy-derived PE signatures on synthetic files."""

from __future__ import annotations

import collections
import re
import struct
import sys
import unittest
from unittest import mock

from tests.support import pebuilder as b

from gameport import pe, rules
from gameport.errors import GameportError

PLAIN = 0x40000040


def hits_for(*paths: str) -> dict[str, list[str]]:
    return rules.steamdb().match(list(paths))


def protector_ids(data: bytes) -> list[str]:
    return [hit["id"] for hit in rules.protector_hits(pe.PE(data))]


def sections(*names: str) -> list[tuple[str, bytes, int]]:
    return [(name, b"\0" * 16, PLAIN) for name in names]


class SteamDBTest(unittest.TestCase):
    def test_steamdb_rules_compile_on_this_python(self) -> None:
        compiled = rules.steamdb()
        self.assertEqual(len(compiled.rules), 401)
        for rule in compiled.rules:
            with self.subTest(rule=rule.key, line=rule.line):
                re.compile(rule.pattern, re.IGNORECASE)

    def test_section_counts_match_compat_10(self) -> None:
        counts = collections.Counter(rule.section for rule in rules.steamdb().rules)
        expected = {"Evidence": 25, "Engine": 199, "Container": 1, "Emulator": 2, "AntiCheat": 22, "SDK": 141}
        self.assertEqual(counts, {**expected, "Launcher": 11})

    def test_vendored_files_match_their_pins(self) -> None:
        self.assertEqual(rules.file_sha256(rules.STEAMDB_FILE), rules.STEAMDB_SHA256)
        self.assertEqual(rules.file_sha256(rules.AWACY_FILE), rules.AWACY_SHA256)

    def test_the_three_rewrites_are_what_python_3_9_needs(self) -> None:
        """compat-13: eight rules fail to compile on 3.9.6 as written; compat-48: three rewrites fix them."""
        with open(rules.STEAMDB_FILE, encoding="utf-8") as handle:
            raw = [
                (name.strip(), value.split(" ;", 1)[0].strip())
                for name, sep, value in (line.partition("=") for line in handle)
                if sep and not name.startswith((";", "["))
            ]
        needing = [(name, value) for name, value in raw if any(old in value for old, _ in rules.REWRITES)]
        self.assertEqual(len(needing), 8)
        if sys.version_info < (3, 11):
            for name, value in needing:
                with self.subTest(name=name), self.assertRaises(re.error):
                    re.compile(value)

    def test_parse_rejects_lines_outside_sections(self) -> None:
        with self.assertRaises(ValueError):
            rules.parse_steamdb("Name = x\n")
        self.assertEqual(rules.parse_steamdb("; c\n[S]\nA[] = a ; x\nA[] = b\n")[1].pattern, "b")

    def test_matches_on_relative_paths_case_insensitively(self) -> None:
        found = hits_for(
            "UNITYPLAYER.DLL",
            "Game_Data/globalgamemanagers.assets",
            "EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe",
            "Punkbuster/",
            "Engine/Binaries/ThirdParty/x.dll",
            "bin/vphysics.dll",
        )
        self.assertEqual(found["Engine.Unity"], ["UNITYPLAYER.DLL", "Game_Data/globalgamemanagers.assets"])
        self.assertIn("AntiCheat.EasyAntiCheat", found)
        self.assertIn("AntiCheat.PunkBuster", found)
        self.assertIn("Engine.Unreal", found)
        self.assertIn("Engine.Source", found)

    def test_anchored_rules_match_only_at_the_top(self) -> None:
        self.assertIn("Engine.Amazon_Lumberyard", hits_for("bootstrap.cfg"))
        self.assertNotIn("Engine.Amazon_Lumberyard", hits_for("sub/bootstrap.cfg"))

    def test_rewritten_rules_still_match(self) -> None:
        self.assertIn("Engine.RPGMaker", hits_for("rgss104e.dll"))
        self.assertIn("SDK.NVIDIA_PhysX", hits_for("bin/PhysX3_x64.dll"))
        self.assertIn("Evidence.SND_OGG", hits_for("snd_jump.ogg"))

    def test_evidence_is_capped(self) -> None:
        found = hits_for(*[f"d/{i}.uasset" for i in range(20)])
        self.assertEqual(len(found["Engine.Unreal"]), rules.MAX_EVIDENCE)


class DeduceTest(unittest.TestCase):
    def deduce(self, *paths: str) -> str | None:
        found = hits_for(*paths)
        return rules.deduce(set(found), list(paths), rules.data_file("engines.json")["deduce"])

    def test_second_pass_over_evidence(self) -> None:
        self.assertEqual(self.deduce("options.ini", "data.win"), "Engine.GameMaker")
        self.assertIsNone(self.deduce("options.ini"))
        self.assertEqual(self.deduce("baseq3/pak0.pk3"), "Engine.idTech")
        self.assertEqual(self.deduce("System/Core.u"), "Engine.Unreal")
        self.assertEqual(self.deduce("data/x.bif", "dialog.tlk", "a.rim"), "Engine.Aurora")
        self.assertEqual(self.deduce("data/x.bif", "dialog.tlk"), "Engine.Infinity")
        self.assertEqual(self.deduce("a.hdll"), "Engine.Heaps")
        self.assertIsNone(self.deduce("a.hdll", "lime.hdll"))

    def test_godot_pairs(self) -> None:
        self.assertEqual(self.deduce("Game.exe", "Game.pck"), "Engine.Godot")
        self.assertEqual(self.deduce("bin/data.pck"), "Engine.Godot")
        self.assertIsNone(self.deduce("Game.exe", "other.pck"))
        self.assertTrue(rules.godot_pairs(["sub/Play.x86_64", "sub/Play.pck"]))
        self.assertFalse(rules.godot_pairs([]))


class AwacyTest(unittest.TestCase):
    def test_lookup_by_store_id_then_title(self) -> None:
        by_steam = rules.awacy().lookup(steam=["976730"])
        self.assertEqual(
            (by_steam["by"], by_steam["status"], by_steam["meaning"]), ("steam", "Supported", "Linux")
        )
        by_epic = rules.awacy().lookup(epic=["CBD5B3D310A54B12BF3FE8C41994174F"])
        self.assertEqual((by_epic["match"], by_epic["by"], by_epic["status"]), ("Valorant", "epic", "Denied"))
        by_name = rules.awacy().lookup(titles=["HALO   the Master Chief Collection™"])
        self.assertEqual((by_name["by"], by_name["match"]), ("name", "Halo: The Master Chief Collection"))
        self.assertIsNone(rules.awacy().lookup(steam=["0"], titles=["", "no such game title here"]))

    def test_store_ids_win_over_titles(self) -> None:
        found = rules.awacy().lookup(steam=["976730"], titles=["Valorant"])
        self.assertEqual(found["by"], "steam")

    def test_normalise_title(self) -> None:
        self.assertEqual(rules.normalise_title("Title: Sub™ — GOTY"), "title sub goty")


class ProtectorTest(unittest.TestCase):
    def test_clean_pe_has_no_hits(self) -> None:
        self.assertEqual(protector_ids(b.build_pe(imports=["KERNEL32.dll"])), [])

    def test_steam_drm_wrapper_bind_section(self) -> None:
        hit = rules.protector_hits(pe.PE(b.build_pe(sections=sections(".bind"))))[0]
        self.assertEqual((hit["id"], hit["tier"], hit["kind"]), ("steam-drm-wrapper", "needs-store", "drm"))

    def test_steam_drm_wrapper_entry_point(self) -> None:
        pattern = rules.protectors()[0]["rules"][2]["ep"][0]
        code = bytes(0x90 if x is None else x for x in rules.byte_pattern(pattern))
        self.assertIn("steam-drm-wrapper", protector_ids(b.build_pe(code=code)))

    def test_denuvo_hints(self) -> None:
        many = sections(*[f".s{i}" for i in range(9)]) + sections(".edata")
        steam = b.build_pe(imports=["steam_api64.dll"], sections=many)
        self.assertIn("denuvo", protector_ids(steam))
        self.assertNotIn(
            "denuvo", protector_ids(b.build_pe(imports=["steam_api64.dll"], sections=sections(".edata")))
        )
        marker = [(".s0", b"\0" * 64 + b"denuvo_atd" + b"\0" * 6 + b"\0" * 16, PLAIN)]
        self.assertIn("denuvo", protector_ids(b.build_pe(sections=many + marker)))
        dotnet = b.build_pe(imports=["steam_api64.dll"], sections=many, clr=True)
        self.assertNotIn("denuvo", protector_ids(dotnet))
        origin = b.build_pe(imports=["Core/Activation64.dll"])
        self.assertIn("denuvo", protector_ids(origin))

    def test_denuvo_anticheat_marker_export(self) -> None:
        data = b.build_pe(exports=["ANTICHEAT_OBFUSCATE_X_CODEMARKER"])
        hit = next(h for h in rules.protector_hits(pe.PE(data)) if h["id"] == "denuvo-anticheat")
        self.assertEqual((hit["kind"], hit["tier"]), ("anticheat", "per-title"))

    def test_securom(self) -> None:
        last = rules.protector_hits(pe.PE(b.build_pe(sections=sections(".securom"))))
        self.assertEqual([(h["id"], h["version"]) for h in last], [("securom", "pre-8.03.03")])
        self.assertIn("securom", protector_ids(b.build_pe(overlay=b"AddD\x03" + b"\0" * 8)))
        self.assertIn("securom", protector_ids(b.build_pe(sections=sections(".cms_t", ".data"))))

    def test_safedisc_entry_point(self) -> None:
        pattern = next(p for p in rules.protectors() if p["id"] == "safedisc")["rules"][0]["ep"][0]
        code = bytes(0x11 if x is None else x for x in rules.byte_pattern(pattern))
        self.assertIn("safedisc", protector_ids(b.build_pe(machine="i386", code=code)))

    def test_starforce(self) -> None:
        self.assertIn(
            "starforce", protector_ids(b.build_pe(imports=["protect.dll"], sections=sections(".ps4")))
        )
        ordinal = b.build_pe(imports={"x.dll": [1]}, sections=sections(".ps4"))
        self.assertIn("starforce", protector_ids(ordinal))
        self.assertNotIn("starforce", protector_ids(b.build_pe(imports=["protect.dll"])))

    def test_vmprotect_numbered_sections(self) -> None:
        self.assertIn("vmprotect", protector_ids(b.build_pe(sections=sections(".vmp0"))))
        self.assertIn("vmprotect", protector_ids(b.build_pe(sections=sections(".abc0", ".abc1", ".abc2"))))
        self.assertNotIn("vmprotect", protector_ids(b.build_pe(sections=sections(".abc1", ".abc2"))))

    def test_arxan_entry_point(self) -> None:
        pattern = next(p for p in rules.protectors() if p["id"] == "arxan")["rules"][0]["ep"][0]
        code = bytes(rules.byte_pattern(pattern))
        self.assertIn("arxan", protector_ids(b.build_pe(code=code)))
        self.assertNotIn("arxan", protector_ids(b.build_pe(machine="i386", code=code)))

    def test_battleye_binary(self) -> None:
        signed = b.build_pe(imports=["ntdll.dll"], sections=sections(".be0", ".be1"), certificate=b"\0" * 16)
        self.assertIn("battleye-binary", protector_ids(signed))
        unsigned = b.build_pe(imports=["ntdll.dll"], sections=sections(".be0", ".be1"))
        self.assertNotIn("battleye-binary", protector_ids(unsigned))

    def test_byte_patterns(self) -> None:
        self.assertEqual(rules.byte_pattern("e8 ?? 00"), [0xE8, None, 0])
        self.assertTrue(rules.pattern_at(b"\xe8\x12\x00\x01", [0xE8, None, 0]))
        self.assertFalse(rules.pattern_at(b"\xe8", [0xE8, None]))
        with self.assertRaises(ValueError):
            rules.byte_pattern("e8 0")

    def test_unknown_condition_in_the_data_is_an_internal_error(self) -> None:
        rules.protectors.cache_clear()
        self.addCleanup(rules.protectors.cache_clear)
        bad = {"protectors": [{"id": "x", "rules": [{"made_up": True}]}]}
        with (
            mock.patch.object(rules, "load_json", return_value=bad),
            self.assertRaises(GameportError) as caught,
        ):
            rules.protectors()
        self.assertEqual(caught.exception.name, "INTERNAL")


class DataFileTest(unittest.TestCase):
    def test_data_files_are_json_objects_with_sources(self) -> None:
        for name in ("markers.json", "engines.json", "main-exe.json"):
            with self.subTest(name=name):
                data = rules.data_file(name)
                self.assertEqual(data["schema"], 1)
        for item in [*rules.data_file("markers.json")["files"], *rules.protectors()]:
            with self.subTest(item=item["id"]):
                self.assertTrue(item["source"])
        for engine in rules.data_file("engines.json")["engines"]:
            self.assertTrue(engine["source"], engine["id"])

    def test_every_marker_regex_compiles(self) -> None:
        markers = rules.data_file("markers.json")
        patterns = [
            p
            for item in markers["files"] + markers["redists"]
            for p in item.get("any", []) + item.get("all", [])
        ]
        patterns += list(markers["metadata"].values())[:5]
        for engine in rules.data_file("engines.json")["engines"]:
            patterns += engine.get("files", []) + [
                r["pattern"] for r in engine.get("layout", []) if "pattern" in r
            ]
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                re.compile(pattern)

    def test_unreadable_data_file_is_internal(self) -> None:
        with self.assertRaises(GameportError) as caught:
            rules.load_json("/nonexistent/data.json")
        self.assertEqual(caught.exception.name, "INTERNAL")
        self.assertIn("unreadable", caught.exception.message)

    def test_protector_patterns_parse(self) -> None:
        for item in rules.protectors():
            for rule in item["rules"]:
                for text in rule.get("ep", []):
                    rules.byte_pattern(text)
                if "bytes_in_image" in rule:
                    bytes.fromhex(rule["bytes_in_image"])
        self.assertEqual(struct.calcsize("<I"), 4)


if __name__ == "__main__":
    unittest.main()
