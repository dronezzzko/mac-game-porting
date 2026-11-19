"""The inspection pipeline (DESIGN 8.1-8.6) on synthetic game folders written at test time: engines,
graphics and backend, markers, installers, main-executable ranking, the walk's bounds, hostile files, and
that the source folder is never written."""

from __future__ import annotations

import errno
import itertools
import json
import os
import stat
import struct
import unittest
from typing import Any
from unittest import mock

from tests.support import pebuilder as b
from tests.support.tmproots import make_dir, make_roots, tree_snapshot

from gameport import inspect, inspect_walk, paths, rules, verdict
from gameport.errors import GameportError

GPTK_ENGINE = "winecx-gptk-4.8.3+gptk-4.0b3"
GUI = {"imports": ["KERNEL32.dll"]}
D3D11 = {"imports": ["d3d11.dll", "dxgi.dll"]}
FIELDS = (
    "input",
    "kind",
    "installer",
    "candidates",
    "main_exe",
    "graphics",
    "engine",
    "redists",
    "markers",
    "awacy",
    "verdict",
    "backend",
    "bitness",
    "plan_preview",
    "limits",
)


def version(**strings: str) -> dict[str, Any]:
    return {"resources": b.version_resources(strings)}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.base = make_dir(self, "gp-inspect")
        self.counter = itertools.count()

    def folder(self, files: dict[str, Any], name: str | None = None) -> str:
        return b.write_tree(os.path.join(self.base, name or f"Game {next(self.counter)}"), files)

    def inspect(self, files: dict[str, Any], name: str | None = None, **options: Any) -> dict[str, Any]:
        options.setdefault("default_engine", GPTK_ENGINE)
        return inspect.inspect_folder(self.folder(files, name), **options)

    def tiers(self, report: dict[str, Any]) -> dict[str, str]:
        return {m["id"]: m["tier"] for group in report["markers"].values() for m in group}


class EngineTest(Base):
    def engine(self, report: dict[str, Any]) -> dict[str, Any]:
        self.assertEqual(len(report["engine"]), 1, report["engine"])
        return report["engine"][0]

    def test_unity_mono_with_player_version(self) -> None:
        report = self.inspect(
            {
                "Game.exe": {"imports": ["UnityPlayer.dll"]},
                "UnityPlayer.dll": {"dll": True, **D3D11, **version(FileVersion="2019.4.40f1 (abc)")},
                "Game_Data/globalgamemanagers.assets": b"x",
                "MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll": {"dll": True},
            }
        )
        found = self.engine(report)
        self.assertEqual(
            (found["name"], found["variant"], found["version"]), ("Unity", "Mono", "2019.4.40f1 (abc)")
        )
        self.assertEqual(found["never_disable"], ["d3d12"])

    def test_unity_il2cpp(self) -> None:
        report = self.inspect(
            {
                "Game.exe": GUI,
                "UnityPlayer.dll": {"dll": True},
                "GameAssembly.dll": {"dll": True},
                "Game_Data/il2cpp_data/Metadata/global-metadata.dat": b"x",
            }
        )
        self.assertEqual(self.engine(report)["variant"], "IL2CPP")

    def test_engines_from_file_names(self) -> None:
        cases = {
            "Source": {"bin/vphysics.dll": {"dll": True}},
            "RPG Maker": {"RPG_RT.ini": b"[RPG_RT]"},
            "CryEngine": {"Bin64/CryRenderD3D11.dll": {"dll": True}},
            "id Tech": {"base/gameresources.pk4": b"x"},
            "RE Engine": {"re_chunk_000.pak": b"x"},
            "GameMaker": {"options.ini": b"[x]", "data.win": b"x"},
        }
        for name, files in cases.items():
            with self.subTest(engine=name):
                self.assertEqual(self.engine(self.inspect({"Game.exe": GUI, **files}))["name"], name)

    def test_unreal_from_layout(self) -> None:
        report = self.inspect(
            {
                "MyGame.exe": GUI,
                "MyGame/Binaries/Win64/MyGame-Win64-Shipping.exe": D3D11,
                "Engine/Binaries/ThirdParty/Ogg/Win64/libogg_64.dll": {"dll": True},
            }
        )
        self.assertEqual(self.engine(report)["name"], "Unreal Engine")
        self.assertEqual(report["main_exe"], "MyGame/Binaries/Win64/MyGame-Win64-Shipping.exe")

    def test_godot_pack_beside_the_exe(self) -> None:
        report = self.inspect({"Game.exe": GUI, "Game.pck": b"GDPC" + b"\0" * 16})
        self.assertEqual(self.engine(report)["name"], "Godot")
        main = report["candidates"][0]
        self.assertTrue(any("engine layout" in r for r in main["reasons"]))

    def test_godot_pack_magic_without_a_pair(self) -> None:
        found = self.engine(self.inspect({"Game.exe": GUI, "content.pck": b"GDPC" + b"\0" * 8}))
        self.assertEqual((found["name"], found["rule"]), ("Godot", "pack file magic"))

    def test_godot_embedded_in_the_executable(self) -> None:
        section = self.inspect({"Game.exe": {"sections": [("pck", b"GDPC" + b"\0" * 28, 0x40000040)]}})
        self.assertEqual(self.engine(section)["rule"], "embedded in the executable")
        tail = self.inspect({"Game.exe": {"overlay": b"\0" * 32 + b"GDPC"}})
        self.assertEqual(self.engine(tail)["name"], "Godot")

    def test_unknown_folder_has_no_engine(self) -> None:
        self.assertEqual(self.inspect({"Game.exe": GUI})["engine"], [])


class GraphicsTest(Base):
    def test_a_player_dll_that_loads_direct3d_by_name_goes_to_d3dmetal(self) -> None:
        names = b"\0".join([b"opengl32.dll", b"d3d11.dll", b"D3D12.DLL", "dxgi.dll".encode("utf-16-le")])
        files = {
            "Game.exe": {"imports": ["Player.dll", "KERNEL32.dll"]},
            "Player.dll": {
                "dll": True,
                "imports": ["opengl32.dll"],
                "sections": [(".rdata2", names, b.RDATA)],
            },
        }
        report = self.inspect(files)
        found = {(s["api"], s["how"]) for s in report["graphics"]["sources"] if s["file"] == "Player.dll"}
        self.assertEqual(
            found, {("opengl32", "import"), ("d3d11", "named"), ("d3d12", "named"), ("dxgi", "named")}
        )
        backend = report["backend"]
        self.assertEqual((backend["recommended"], backend["engine"]), ("d3dmetal", GPTK_ENGINE))
        self.assertIn("Player.dll names d3d11.dll and d3d12.dll", backend["why"])
        plain = self.inspect(files, default_engine="winecx-gptk-4.8.3+none")["backend"]
        self.assertEqual((plain["recommended"], plain["engine"]), ("dxvk", "winecx-gptk-4.8.3+none"))

    def test_names_in_code_partial_names_or_beside_a_d3d9_import_change_nothing(self) -> None:
        in_code = {
            "Game.exe": {"imports": ["opengl32.dll"], "sections": [(".text2", b"d3d11.dll\0", b.CODE)]}
        }
        report = self.inspect(in_code)
        self.assertEqual([s["how"] for s in report["graphics"]["sources"]], ["import"])
        self.assertEqual(report["backend"]["recommended"], "wined3d")
        partial = b"xd3d11.dll\0d3d12.dlls\0d3d11\0"
        files = {"Game.exe": {"imports": ["opengl32.dll"], "sections": [(".rdata2", partial, b.RDATA)]}}
        self.assertEqual(self.inspect(files)["backend"]["recommended"], "wined3d")
        legacy = {"Game.exe": {"imports": ["d3d9.dll"], "sections": [(".rdata2", b"d3d11.dll\0", b.RDATA)]}}
        report = self.inspect(legacy)
        self.assertIn(("d3d11", "named"), {(s["api"], s["how"]) for s in report["graphics"]["sources"]})
        self.assertEqual(report["backend"]["recommended"], "wined3d")

    def test_d3d11_goes_to_d3dmetal_with_gptk_and_dxvk_without(self) -> None:
        files = {"Game.exe": D3D11}
        report = self.inspect(files)
        self.assertEqual((report["graphics"]["apis"], report["bitness"]), (["d3d11", "dxgi"], 64))
        self.assertEqual(
            (report["backend"]["recommended"], report["backend"]["engine"]), ("d3dmetal", GPTK_ENGINE)
        )
        plain = self.inspect(files, default_engine="winecx-gptk-4.8.3+none")["backend"]
        self.assertEqual(
            (plain["recommended"], plain["engine"], plain["provisional"]),
            ("dxvk", "winecx-gptk-4.8.3+none", True),
        )
        unset = self.inspect(files, default_engine=None)["backend"]
        self.assertEqual(unset["engine"], None)
        self.assertIn("run setup", unset["why"])

    def test_d3d12_agility_sdk(self) -> None:
        report = self.inspect(
            {
                "Game.exe": {
                    "imports": ["d3d12.dll", "dxgi.dll"],
                    "export_values": {"D3D12SDKVersion": struct.pack("<I", 614)},
                    "export_strings": {"D3D12SDKPath": ".\\D3D12\\"},
                },
                "D3D12/D3D12Core.dll": {"dll": True, **version(CompanyName="Microsoft Corporation")},
            }
        )
        agility = report["graphics"]["agility_sdk"]
        self.assertEqual(
            (agility["version"], agility["path"], agility["dll"]), (614, ".\\D3D12\\", "D3D12/D3D12Core.dll")
        )
        self.assertEqual([h["id"] for h in report["graphics"]["hints"]], ["agility-sdk-dll"])
        self.assertEqual(report["backend"]["recommended"], "d3dmetal")
        no_gptk = self.inspect({"Game.exe": {"imports": ["d3d12.dll"]}}, default_engine="rt+none")["backend"]
        self.assertEqual((no_gptk["recommended"], no_gptk["renderer"]), ("wined3d", "vkd3d"))

    def test_player_dll_apis_are_candidates(self) -> None:
        report = self.inspect(
            {
                "Game.exe": {"imports": ["Player.dll"]},
                "Player.dll": {
                    "dll": True,
                    "imports": ["d3d11.dll"],
                    "delay_imports": ["d3d12.dll", "vulkan-1.dll"],
                },
            }
        )
        graphics = report["graphics"]
        self.assertEqual(graphics["candidates"], ["d3d11", "d3d12", "vulkan-1"])
        self.assertIn({"api": "d3d12", "file": "Player.dll", "how": "delay import"}, graphics["sources"])
        self.assertEqual(report["backend"]["recommended"], "d3dmetal")

    def test_backend_rows(self) -> None:
        cases = [
            ({"machine": "i386", "imports": ["d3d11.dll"]}, "dxvk", "DXVK x32"),
            ({"machine": "i386", "imports": ["d3d9.dll"]}, "wined3d", "wined3d"),
            ({"imports": ["d3d10.dll", "d3d11.dll"]}, "dxvk", "DXVK"),
            ({"imports": ["d3d9.dll"]}, "wined3d", "wined3d"),
            ({"imports": ["opengl32.dll"]}, "wined3d", "wined3d"),
            ({"delay_imports": ["d3d10.dll"], "imports": ["d3d11.dll"]}, "d3dmetal", "D3DMetal"),
            ({"imports": ["vulkan-1.dll"]}, "d3dmetal", "D3DMetal"),
        ]
        for options, recommended, renderer in cases:
            with self.subTest(options=options):
                backend = self.inspect({"Game.exe": options})["backend"]
                self.assertEqual((backend["recommended"], backend["renderer"]), (recommended, renderer))
        self.assertTrue(self.inspect({"Game.exe": {"imports": ["vulkan-1.dll"]}})["backend"]["guess"])
        self.assertEqual(self.inspect({"Game.exe": {"machine": "i386", **D3D11}})["bitness"], 32)

    def test_pix_runtime_hint(self) -> None:
        report = self.inspect({"Game.exe": D3D11, "WinPixEventRuntime.dll": {"dll": True}})
        self.assertEqual([h["id"] for h in report["graphics"]["hints"]], ["pix"])

    def test_proxy_dlls_beside_the_main_exe(self) -> None:
        report = self.inspect(
            {
                "Game.exe": D3D11,
                "d3d11.dll": {"dll": True, **version(CompanyName="DXVK", ProductName="DXVK")},
                "dxgi.dll": {"dll": True},
                "d3d12.dll": {"dll": True, **version(CompanyName="Microsoft Corporation")},
                "d3d9.dll": {"dll": True, **version(ProductName="no company")},
                "d3d10.dll": b"not a PE at all",
                "sub/d3d11.dll": {"dll": True},
            }
        )
        proxies = {p["relpath"]: p for p in report["graphics"]["proxy_dlls"]}
        self.assertEqual(sorted(proxies), ["d3d10.dll", "d3d11.dll", "dxgi.dll"])
        self.assertTrue(proxies["d3d11.dll"]["dxvk"])
        self.assertEqual(proxies["dxgi.dll"]["reason"], "it has no version resource")
        self.assertEqual(proxies["d3d11.dll"]["override"], "d3d11=b")


class MarkerTest(Base):
    def test_anticheat_tiers(self) -> None:
        report = self.inspect(
            {
                "Game.exe": GUI,
                "start_protected_game.exe": GUI,
                "EasyAntiCheat/Settings.json": b"{}",
                "BEService_x64.exe": GUI,
                "gameguard.des": b"x",
            }
        )
        tiers = self.tiers(report)
        self.assertEqual(tiers["eac-eos"], "online-broken")
        self.assertEqual(tiers["AntiCheat.BattlEye"], "online-broken")
        self.assertEqual(tiers["AntiCheat.nProtect_GameGuard"], "per-title")
        self.assertEqual(report["verdict"]["tier"], "online-broken")
        self.assertEqual([r["tier"] for r in report["verdict"]["reasons"]][-1], "per-title")

    def test_kernel_anticheat_is_blocked(self) -> None:
        for name in ("EAAntiCheat.Installer.exe", "Randgrid.sys"):
            with self.subTest(name=name):
                report = self.inspect({"Game.exe": GUI, name: GUI if name.endswith(".exe") else b"x"})
                self.assertEqual(report["verdict"]["tier"], "blocked")

    def test_store_markers(self) -> None:
        report = self.inspect(
            {
                "Game.exe": GUI,
                "uplay_r1_loader64.dll": {"dll": True},
                ".egstore/abc.mancpn": b'{"AppName": "x"}',
                "Redistributables/Rockstar-Games-Launcher.exe": GUI,
                ".build.info": b"x",
            }
        )
        tiers = self.tiers(report)
        for key in ("ubisoft", "epic-store", "Launcher.Rockstar", "battle-net"):
            self.assertEqual(tiers[key], "needs-store", key)
        self.assertEqual(report["markers"]["launchers"][0]["id"], "Launcher.Rockstar")

    def test_steam_api_needs_steam_unless_it_is_a_gog_build(self) -> None:
        steam = self.inspect({"Game.exe": GUI, "steam_api64.dll": {"dll": True}})
        self.assertEqual(self.tiers(steam)["steam-api"], "needs-store")
        gog = self.inspect(
            {
                "Game.exe": GUI,
                "steam_api64.dll": {"dll": True},
                "goggame-123.info": b"{}",
                "Galaxy64.dll": {"dll": True},
            }
        )
        tiers = self.tiers(gog)
        self.assertEqual(
            (tiers["steam-api"], tiers["gog-info"], tiers["gog-galaxy"]), ("info", "info", "info")
        )
        self.assertEqual(gog["verdict"]["tier"], "info")

    def test_steam_drm_wrapper_section_needs_the_store(self) -> None:
        report = self.inspect({"Game.exe": {"sections": [(".bind", b"\0" * 16, 0x40000040)]}})
        self.assertEqual(self.tiers(report)["steam-drm-wrapper"], "needs-store")
        self.assertIn("hint", report["verdict"]["reasons"][0]["text"])

    def test_nothing_found_is_info(self) -> None:
        verdict = self.inspect({"Game.exe": D3D11})["verdict"]
        self.assertEqual((verdict["tier"], len(verdict["reasons"])), ("info", 1))

    def test_redistributables(self) -> None:
        report = self.inspect(
            {
                "Game.exe": GUI,
                "_CommonRedist/vcredist/vc_redist.x64.exe": GUI,
                "DirectX/DXSETUP.exe": GUI,
                "Engine/Extras/Redist/en-us/UE4PrereqSetup_x64.exe": GUI,
            }
        )
        actions = {r["id"]: r["action"] for r in report["redists"]}
        self.assertEqual(
            actions,
            {"directx": "never-run", "vcredist": "run-if-needed", "ue-prereq": "skip", "bundle": "folder"},
        )

    def awacy_game(self, test: Any) -> dict[str, Any]:
        with open(rules.AWACY_FILE, encoding="utf-8") as handle:
            return next(g for g in json.load(handle) if test(g))

    def test_awacy_denied_by_steam_id_blocks(self) -> None:
        game = self.awacy_game(lambda g: g["status"] == "Denied" and (g.get("storeIds") or {}).get("steam"))
        report = self.inspect(
            {"Game.exe": GUI, "steam_appid.txt": game["storeIds"]["steam"].encode() + b"\n"}
        )
        self.assertEqual((report["awacy"]["by"], report["awacy"]["meaning"]), ("steam", "Linux"))
        self.assertEqual(report["verdict"]["tier"], "blocked")

    def test_awacy_by_title_only_warns_except_vanguard(self) -> None:
        def no_ids(g: dict[str, Any]) -> bool:
            return not g.get("storeIds") and g["status"] == "Denied"

        plain = self.awacy_game(lambda g: no_ids(g) and "Vanguard" not in g["anticheats"])
        report = self.inspect({"Game.exe": GUI}, name=plain["name"].replace(":", "").replace("/", " "))
        self.assertEqual((report["awacy"]["by"], report["verdict"]["tier"]), ("name", "per-title"))
        vanguard = self.awacy_game(lambda g: no_ids(g) and "Vanguard" in g["anticheats"])
        self.assertEqual(self.inspect({"Game.exe": GUI}, name=vanguard["name"])["verdict"]["tier"], "blocked")

    def test_epic_namespace_from_the_store_manifest(self) -> None:
        game = self.awacy_game(lambda g: isinstance((g.get("storeIds") or {}).get("epic"), dict))
        manifest = json.dumps({"AppName": "x", "CatalogNamespace": game["storeIds"]["epic"]["namespace"]})
        report = self.inspect({"Game.exe": GUI, ".egstore/1.mancpn": manifest.encode()})
        self.assertEqual((report["awacy"]["by"], report["awacy"]["match"]), ("epic", game["name"]))


class InstallerTest(Base):
    def detect(self, name: str, data: bytes) -> dict[str, Any]:
        return inspect.detect_installer(b.write_bytes(os.path.join(self.base, name), data))

    def test_inno_setup(self) -> None:
        data = b.build_pe(
            machine="i386",
            resources=[(b.RT_RCDATA, 11111, 0, b"rDlPtS" + b"\0" * 20)],
            overlay=b"\0" * 64 + b"Inno Setup Setup Data (6.2.2)" + b"\0" * 32,
        )
        found = self.detect("setup_game.exe", data)
        self.assertEqual((found["type"], len(found["evidence"])), ("inno", 2))
        old = bytearray(b.build_pe(machine="i386"))
        old[0x30:0x34] = b"Inno"
        self.assertEqual(self.detect("old.exe", bytes(old))["type"], "inno")

    def test_nsis(self) -> None:
        manifest = (b.RT_MANIFEST, 1, 0x409, b"<description>Nullsoft Install System v3.0</description>")
        self.assertEqual(self.detect("a.exe", b.build_pe(resources=[manifest]))["type"], "nsis")
        marker = b.build_pe(overlay=b"\xef\xbe\xad\xdeNullsoftInst" + b"\0" * 16)
        self.assertEqual(self.detect("b.exe", marker)["type"], "nsis")

    def test_a_signature_after_the_data_does_not_hide_it(self) -> None:
        data = b.build_pe(overlay=b"NullsoftInst", certificate=b"\0" * 64)
        self.assertEqual(self.detect("signed.exe", data)["type"], "nsis")
        cert_only = b.build_pe(certificate=b"NullsoftInst".ljust(64, b"\0"))
        self.assertEqual(self.detect("cert.exe", cert_only)["type"], "unknown")

    def test_msi(self) -> None:
        found = self.detect("Game.msi", bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 504)
        self.assertEqual(found["type"], "msi")
        self.assertEqual(self.detect("Game.exe", b.build_pe())["type"], "unknown")

    def test_unknown_installer_names_and_descriptions(self) -> None:
        self.assertTrue(self.detect("setup.exe", b.build_pe())["looks_like_installer"])
        described = b.build_pe(**version(FileDescription="Game Installer"))
        self.assertTrue(self.detect("tool.exe", described)["looks_like_installer"])
        self.assertFalse(self.detect("Game.exe", b.build_pe())["looks_like_installer"])

    def test_parts_are_found_by_name_without_listing_the_folder(self) -> None:
        exe = b.write_pe(os.path.join(self.base, "setup_game_(1).exe"))
        for number in (1, 2, 4):
            b.write_bytes(os.path.join(self.base, f"setup_game_(1)-{number}.bin"), b"part")
        with (
            mock.patch("os.scandir", side_effect=AssertionError("listed")),
            mock.patch("os.listdir", side_effect=AssertionError("listed")),
        ):
            found = inspect.detect_installer(exe)
        self.assertEqual(
            [os.path.basename(p) for p in found["parts"]], ["setup_game_(1)-1.bin", "setup_game_(1)-2.bin"]
        )


class RankingTest(Base):
    def ranked(self, report: dict[str, Any]) -> list[str]:
        return [c["relpath"] for c in report["candidates"]]

    def test_gog_primary_play_task_wins(self) -> None:
        info = {
            "name": "Game",
            "playTasks": [
                {"isPrimary": True, "path": "bin\\Real.exe", "type": "FileTask"},
                {"path": "Other.exe", "type": "FileTask"},
            ],
        }
        report = self.inspect(
            {"Other.exe": D3D11, "bin/Real.exe": GUI, "goggame-1.info": json.dumps(info).encode()}
        )
        self.assertEqual(report["main_exe"], "bin/Real.exe")
        self.assertEqual(report["metadata"]["gog"][0]["tasks"][0]["relpath"], "bin/Real.exe")

    def test_eos_settings_names_the_protected_exe(self) -> None:
        settings = json.dumps({"productid": "p", "executable": "Bin\\Win64\\Game.exe"}).encode()
        report = self.inspect(
            {"Launch.exe": D3D11, "Bin/Win64/Game.exe": GUI, "EasyAntiCheat/Settings.json": settings}
        )
        self.assertEqual(report["main_exe"], "Bin/Win64/Game.exe")

    def test_unity_data_folder_and_demotions(self) -> None:
        report = self.inspect(
            {
                "Game.exe": {"imports": ["UnityPlayer.dll"]},
                "UnityPlayer.dll": {"dll": True, **D3D11},
                "Game_Data/x.assets": b"x",
                "UnityCrashHandler64.exe": GUI,
                "unins000.exe": GUI,
                "Tool.exe": {"subsystem": "console"},
                "_CommonRedist/Helper.exe": GUI,
            }
        )
        self.assertEqual(report["main_exe"], "Game.exe")
        scores = {c["relpath"]: c["score"] for c in report["candidates"]}
        self.assertLess(scores["UnityCrashHandler64.exe"], 0)
        self.assertLess(scores["unins000.exe"], 0)
        self.assertLess(scores["Tool.exe"], scores["Game.exe"])
        self.assertLess(scores["_CommonRedist/Helper.exe"], scores["Game.exe"] - 40)

    def test_launcher_in_a_name_is_not_a_demotion(self) -> None:
        report = self.inspect({"GameLauncher.exe": GUI})
        self.assertFalse(any("-80" in r for r in report["candidates"][0]["reasons"]))

    def test_two_similar_programs_are_ambiguous(self) -> None:
        report = self.inspect({"Alpha.exe": D3D11, "Beta.exe": D3D11})
        self.assertTrue(report["ambiguous"])
        self.assertIsNone(report["main_exe"])
        self.assertEqual(len(report["candidates"]), 2)

    def test_shortcut_relative_target(self) -> None:
        link = b.build_lnk(relative_path=".\\bin\\Beta.exe", local_base_path="C:\\Games\\X\\bin\\Beta.exe")
        report = self.inspect({"Alpha.exe": D3D11, "bin/Beta.exe": D3D11, "Play.lnk": link})
        self.assertEqual(report["main_exe"], "bin/Beta.exe")
        self.assertEqual(report["metadata"]["shortcuts"][0]["target"], "bin/Beta.exe")

    def test_name_like_the_folder_alone_is_not_a_clear_lead(self) -> None:
        report = self.inspect({"Some Title.exe": D3D11, "Other.exe": D3D11}, name="Some Title")
        first, second = report["candidates"]
        self.assertEqual((first["relpath"], first["score"] - second["score"]), ("Some Title.exe", 10))
        self.assertTrue(report["ambiguous"])
        product = self.inspect(
            {"a.exe": {**D3D11, **version(ProductName="Other Name")}}, name="Other Name GOTY"
        )
        self.assertTrue(any("resembles the folder" in r for r in product["candidates"][0]["reasons"]))

    def test_preselected_exe_is_the_main_program(self) -> None:
        folder = self.folder({"Alpha.exe": D3D11, "Beta.exe": D3D11})
        report = inspect.inspect_folder(folder, preselected="Beta.exe")
        self.assertEqual((report["main_exe"], report["ambiguous"]), ("Beta.exe", False))
        respelled = inspect.inspect_folder(folder, preselected="./sub/../BETA.EXE")
        self.assertEqual(respelled["main_exe"], "Beta.exe")

    def test_preselected_exe_must_be_a_file_inside_the_folder(self) -> None:
        outside = b.write_tree(os.path.join(self.base, "outside"), {"Other.exe": D3D11})
        folder = self.folder({"Game.exe": D3D11, "sub/x.txt": b"x"})
        os.symlink(outside, os.path.join(folder, "linked"))
        os.symlink(os.path.join(outside, "Other.exe"), os.path.join(folder, "Link.exe"))
        for given in (
            "missing.exe",
            "../outside/Other.exe",
            "/etc/hosts",
            "linked/Other.exe",
            "Link.exe",
            "sub",
        ):
            with self.subTest(given=given), self.assertRaises(GameportError) as caught:
                inspect.inspect_folder(folder, preselected=given)
            self.assertEqual(caught.exception.name, "PATH_NOT_FOUND")


class BoundsTest(Base):
    def test_symlinks_are_never_followed(self) -> None:
        outside = b.write_tree(
            os.path.join(self.base, "outside"), {"Elsewhere.exe": D3D11, "deep/x.dll": {"dll": True}}
        )
        folder = self.folder({"Game.exe": GUI})
        os.symlink(outside, os.path.join(folder, "linked"))
        os.symlink(os.path.join(outside, "Elsewhere.exe"), os.path.join(folder, "Link.exe"))
        report = inspect.inspect_folder(folder)
        self.assertEqual([c["relpath"] for c in report["candidates"]], ["Game.exe"])
        self.assertEqual(report["limits"]["links_not_followed"], 2)

    def test_depth_limit_truncates(self) -> None:
        deep = "/".join(f"d{i}" for i in range(inspect_walk.MAX_DEPTH + 2)) + "/Deep.exe"
        report = self.inspect({"Game.exe": GUI, deep: GUI})
        self.assertTrue(report["limits"]["truncated"])
        self.assertIn(f"depth limit {inspect_walk.MAX_DEPTH}", report["limits"]["why"])
        self.assertEqual([c["relpath"] for c in report["candidates"]], ["Game.exe"])

    def test_max_files_truncates(self) -> None:
        files = {f"data/{i:03}.bin": b"x" for i in range(30)}
        report = self.inspect({"Game.exe": GUI, **files}, max_files=10)
        self.assertEqual(report["limits"]["files_scanned"], 10)
        self.assertEqual(report["limits"]["why"], ["stopped at --max-files 10"])

    def test_more_than_the_entry_limit_is_refused(self) -> None:
        folder = self.folder({f"f{i}.txt": b"x" for i in range(30)})
        with mock.patch.object(inspect_walk, "MAX_ENTRIES", 20), self.assertRaises(GameportError) as caught:
            inspect.inspect_folder(folder)
        self.assertEqual(caught.exception.code, 33)

    def test_time_budget_truncates(self) -> None:
        ticks = itertools.count(step=100.0)
        files = {f"data/{i:04}.bin": b"x" for i in range(600)}
        report = self.inspect({"Game.exe": GUI, **files}, clock=lambda: next(ticks))
        self.assertTrue(report["limits"]["truncated"])
        self.assertTrue(any("time budget" in why for why in report["limits"]["why"]))

    def test_privacy_denial_on_the_folder_is_16(self) -> None:
        folder = self.folder({"Game.exe": GUI})

        class Denying(paths.LocalFS):
            def scandir(self, path: str) -> list[os.DirEntry]:
                raise PermissionError(errno.EPERM, "Operation not permitted", path)

        with self.assertRaises(GameportError) as caught:
            inspect.inspect_folder(folder, fs=Denying())
        self.assertEqual(caught.exception.name, "NEEDS_FILES_ACCESS")

    def test_unreadable_subfolder_is_skipped(self) -> None:
        folder = self.folder({"Game.exe": GUI, "locked/x.dll": {"dll": True}})
        locked = os.path.join(folder, "locked")
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o755)
        report = inspect.inspect_folder(folder)
        self.assertEqual(report["limits"]["unreadable"], 1)
        self.assertEqual(report["main_exe"], "Game.exe")

    def test_hostile_files_do_not_stop_the_scan(self) -> None:
        good = b.build_pe(**D3D11)
        report = self.inspect(
            {
                "Game.exe": good,
                "Truncated.exe": good[:300],
                "Random.exe": bytes(range(256)) * 8,
                "Empty.exe": b"",
                "Header.exe": good[:0x200],
                "Bad.dll": b"MZ" + b"\xff" * 200,
                "Old.exe": b.build_mz("ne"),
            }
        )
        self.assertEqual(report["main_exe"], "Game.exe")
        self.assertEqual(report["executables"]["ne"], ["Old.exe"])
        self.assertIn("Truncated.exe", report["executables"]["unreadable"])
        self.assertNotIn("Truncated.exe", [c["relpath"] for c in report["candidates"]])

    def test_only_unreadable_programs_is_34_not_38(self) -> None:
        report = self.inspect({"Game.exe": b.build_pe(**D3D11)[:300], "data/a.pak": b"x"})
        self.assertEqual((report["candidates"], report["executables"]["unreadable"]), ([], ["Game.exe"]))
        with self.assertRaises(GameportError) as caught:
            verdict.enforce(report)
        self.assertEqual((caught.exception.code, caught.exception.name), (34, "NO_WINDOWS_GAME"))
        self.assertIn("readable", caught.exception.message)
        self.assertIn("Game.exe: unreadable", caught.exception.evidence)

    def test_a_given_unreadable_exe_is_34(self) -> None:
        folder = self.folder({"Game.exe": b.build_pe(**D3D11)[:300], "Tool.exe": GUI})
        report = inspect.inspect_folder(folder, preselected="Game.exe")
        with self.assertRaises(GameportError) as caught:
            verdict.enforce(report)
        self.assertEqual(caught.exception.code, 34)
        self.assertEqual(caught.exception.message, "Game.exe is not a readable Windows program")

    def test_a_cut_short_scan_that_found_nothing_says_so(self) -> None:
        report = self.inspect({**{f"a{i:02}.bin": b"x" for i in range(10)}, "zgame.exe": D3D11}, max_files=3)
        with self.assertRaises(GameportError) as caught:
            verdict.enforce(report)
        self.assertEqual(caught.exception.code, 34)
        self.assertIn("the scan was cut short: stopped at --max-files 3", caught.exception.evidence)

    def test_malformed_metadata_is_a_problem_not_a_crash(self) -> None:
        cases = {
            "goggame-1.info": json.dumps({"name": "G", "playTasks": 5}).encode(),
            "goggame-2.info": json.dumps({"name": "H", "playTasks": True}).encode(),
            "goggame-3.info": b"[" * 5000,
            "EasyAntiCheat/Settings.json": b'{"a":' * 3000 + b"1" + b"}" * 3000,
        }
        report = self.inspect({"Game.exe": D3D11, **cases})
        self.assertEqual(report["main_exe"], "Game.exe")
        self.assertEqual([g["file"] for g in report["metadata"]["gog"]], ["goggame-1.info", "goggame-2.info"])
        problems = report["metadata"]["problems"]
        self.assertEqual(
            sorted(p.split(":")[0] for p in problems), ["EasyAntiCheat/Settings.json", "goggame-3.info"]
        )


class ReportTest(Base):
    def resolved(self, raw: str) -> paths.Resolved:
        return paths.resolve(raw, home=os.path.join(self.base, "home"), probe_contents=False)

    def test_report_has_the_design_8_6_fields(self) -> None:
        folder = self.folder({"Game.exe": D3D11})
        report = inspect.inspect_resolved(self.resolved(folder), root=os.path.join(self.base, "root"))
        self.assertEqual([f for f in FIELDS if f not in report], [])
        self.assertEqual(
            (report["schema"], report["kind"], report["input"]["resolved"]),
            (inspect.SCHEMA, "folder", folder),
        )
        self.assertEqual(set(report["markers"]), {"anticheat", "drm", "store", "launchers"})
        self.assertEqual(set(report["awacy"]) >= {"match", "by", "status", "meaning"}, True)
        self.assertEqual(set(report["plan_preview"]), {"copy_bytes", "same_volume", "free_bytes"})
        self.assertTrue(report["plan_preview"]["same_volume"])
        candidate = report["candidates"][0]
        for key in (
            "relpath",
            "machine",
            "pe",
            "subsystem",
            "score",
            "reasons",
            "imports",
            "delay_imports",
            "exports",
            "clr",
            "version",
        ):
            self.assertIn(key, candidate)
        json.dumps(report)

    def test_a_lone_game_exe_inspects_its_folder(self) -> None:
        folder = self.folder({"Alpha.exe": D3D11, "Beta.exe": D3D11})
        report = inspect.inspect_resolved(self.resolved(os.path.join(folder, "Beta.exe")))
        self.assertEqual((report["kind"], report["main_exe"]), ("exe", "Beta.exe"))

    def test_a_given_exe_is_read_even_past_the_max_files_limit(self) -> None:
        folder = self.folder({**{f"a{i:02}.txt": b"x" for i in range(10)}, "zgame.exe": D3D11})
        report = inspect.inspect_resolved(self.resolved(os.path.join(folder, "zgame.exe")), max_files=2)
        self.assertEqual((report["main_exe"], report["bitness"]), ("zgame.exe", 64))
        self.assertEqual((report["limits"]["truncated"], report["limits"]["files_scanned"]), (True, 2))

    def test_an_installer_is_judged_after_it_runs(self) -> None:
        data = b.build_pe(machine="i386", overlay=b"Inno Setup Setup Data (6.2.2)")
        folder = self.folder({"setup_game.exe": data, "setup_game-1.bin": b"x"})
        report = inspect.inspect_resolved(self.resolved(os.path.join(folder, "setup_game.exe")))
        self.assertEqual(
            (report["kind"], report["installer"]["type"], report["installer"]["parts"]),
            ("installer", "inno", ["setup_game-1.bin"]),
        )
        self.assertEqual((report["main_exe"], report["verdict"]["tier"]), (None, "info"))
        self.assertEqual(report["plan_preview"]["copy_bytes"], len(data) + 1)

    def test_a_setup_like_exe_asks_which_it_is(self) -> None:
        folder = self.folder({"setup.exe": D3D11})
        asked = []

        def choose(question: str, choices: list[dict[str, str]]) -> str:
            asked.append([c["value"] for c in choices])
            return "game"

        report = inspect.inspect_resolved(self.resolved(os.path.join(folder, "setup.exe")), choose=choose)
        self.assertEqual((asked, report["kind"]), ([["installer", "game"]], "exe"))


class SourceNeverWrittenTest(Base):
    def test_source_never_written(self) -> None:
        """DESIGN 14.2: a chmod -R a-w fixture through inspect; the tree hash is unchanged."""
        info = {"name": "Game", "playTasks": [{"isPrimary": True, "path": "Game.exe"}]}
        folder = self.folder(
            {
                "Game.exe": {"imports": ["UnityPlayer.dll"], **version(ProductName="Game")},
                "UnityPlayer.dll": {"dll": True, **D3D11},
                "Game_Data/globalgamemanagers.assets": b"x",
                "goggame-1.info": json.dumps(info).encode(),
                "Play.lnk": b.build_lnk(relative_path=".\\Game.exe"),
                "steam_api64.dll": {"dll": True},
                "setup.exe": b.build_pe(overlay=b"NullsoftInst"),
                "Old.exe": b.build_mz("dos"),
                "Truncated.exe": b.build_pe()[:300],
            }
        )
        roots = make_roots(self)
        for dirpath, dirnames, filenames in os.walk(folder):
            for name in filenames + dirnames:
                full = os.path.join(dirpath, name)
                os.chmod(full, stat.S_IMODE(os.lstat(full).st_mode) & ~0o222)
        os.chmod(folder, stat.S_IMODE(os.lstat(folder).st_mode) & ~0o222)
        before = (tree_snapshot(folder), self.times(folder))
        inspect.inspect_folder(folder, root=roots.root, home=roots.home)
        for raw in (folder, os.path.join(folder, "Game.exe"), os.path.join(folder, "setup.exe")):
            resolved = paths.resolve(raw, home=roots.home, root=roots.root, probe_contents=False)
            inspect.inspect_resolved(resolved, root=roots.root, home=roots.home)
        inspect.detect_installer(os.path.join(folder, "setup.exe"))
        self.assertEqual((tree_snapshot(folder), self.times(folder)), before)

    @staticmethod
    def times(folder: str) -> dict[str, tuple[int, int]]:
        found = {}
        for dirpath, dirnames, filenames in os.walk(folder):
            for name in [".", *dirnames, *filenames]:
                st = os.lstat(os.path.join(dirpath, name))
                found[os.path.relpath(os.path.join(dirpath, name), folder)] = (st.st_mtime_ns, st.st_mode)
        return found


if __name__ == "__main__":
    unittest.main()
