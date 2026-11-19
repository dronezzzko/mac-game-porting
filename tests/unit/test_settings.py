"""The settings schema (DESIGN 9): every key parses, maps to something and cites facts; what each setting does
on a GPTK engine and on the +none engine; D3DM_* settings only when the import recorded the name (R-GAME-05).
"""

from __future__ import annotations

import json
import os
import re
import unittest

from tests.support.tmproots import make_dir
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, make_engine

from gameport import effects, layout, settings
from gameport.errors import REPO_DIR, GameportError

FACTS_FILE = os.path.join(REPO_DIR, "docs", "research", "FACTS.md")
APP = "HKCU\\Software\\Wine\\AppDefaults\\Demo Game.exe"
SAMPLES = {
    "backend": "dxmt",
    "hud.enabled": "on",
    "hud.log": "on",
    "hud.elements": "fps, gputime",
    "hud.scale": "0.50",
    "hud.opacity": ".8",
    "hud.alignment": "bottomleft",
    "d3dmetal.max_fps": "60",
    "d3dmetal.raytracing": "off",
    "d3dmetal.metal4": "off",
    "d3dmetal.metalfx": "on",
    "d3dmetal.frame_generation": "on",
    "d3dmetal.libd3dshared_path": "on",
    "cpu.advertise_avx": "on",
    "sync": "msync",
    "windows.version": "win7",
    "display.high_resolution": "on",
    "display.capture_fullscreen": "on",
    "display.vsync": "off",
    "input.option_as_alt": "on",
    "input.command_as_ctrl": "on",
    "dotnet.wxe_off": "off",
    "media.disable_gst_bytestream": "on",
    "debug.metal_validation": "shaders",
    "launch.args": "-screen-fullscreen 0 '-logFile' \"C:\\gameport\\logs\\Player.log\"",
    "launch.workdir": "Bin/x64",
    "engine": NONE_ENGINE,
}
EXPECTED = {
    "hud.enabled": {"env": {"MTL_HUD_ENABLED": "1"}},
    "hud.log": {"env": {"MTL_HUD_LOG_ENABLED": "1"}},
    "hud.elements": {"env": {"MTL_HUD_ELEMENTS": "fps,gputime"}},
    "hud.scale": {"env": {"MTL_HUD_SCALE": "0.5"}},
    "hud.opacity": {"env": {"MTL_HUD_OPACITY": "0.8"}},
    "hud.alignment": {"env": {"MTL_HUD_ALIGNMENT": "bottomleft"}},
    "d3dmetal.max_fps": {"env": {"D3DM_MAX_FPS": "60"}},
    "d3dmetal.raytracing": {"env": {"D3DM_SUPPORT_DXR": "0"}},
    "d3dmetal.metal4": {"env": {"D3DM_MTL4": "0"}},
    "d3dmetal.metalfx": {
        "env": {"D3DM_ENABLE_METALFX": "1"},
        "files": [
            ("wine/lib/wine/x86_64-windows/nvngx.dll", "drive_c/windows/system32/nvngx.dll"),
            ("wine/lib/wine/x86_64-windows/nvapi64.dll", "drive_c/windows/system32/nvapi64.dll"),
        ],
    },
    "d3dmetal.frame_generation": {"env": {"CX_ACTIVE_GRAPHICS_BACKEND": "d3dmetal"}},
    "d3dmetal.libd3dshared_path": {
        "bottle_env": {"CX_APPLEGPTK_LIBD3DSHARED_PATH": "LIB/external/libd3dshared.dylib"}
    },
    "cpu.advertise_avx": {"env": {"ROSETTA_ADVERTISE_AVX": "1"}},
    "windows.version": {"reg": {(APP, "Version"): ("REG_SZ", "win7")}},
    "display.high_resolution": {
        "reg": {
            ("HKCU\\Software\\Wine\\Mac Driver", "RetinaMode"): ("REG_SZ", "y"),
            ("HKCU\\Control Panel\\Desktop", "LogPixels"): ("REG_DWORD", "192"),
        }
    },
    "display.capture_fullscreen": {
        "reg": {(APP + "\\Mac Driver", "CaptureDisplaysForFullscreen"): ("REG_SZ", "y")}
    },
    "display.vsync": {"reg": {(APP + "\\Mac Driver", "AllowVerticalSync"): ("REG_SZ", "n")}},
    "input.option_as_alt": {
        "reg": {
            (APP + "\\Mac Driver", "LeftOptionIsAlt"): ("REG_SZ", "y"),
            (APP + "\\Mac Driver", "RightOptionIsAlt"): ("REG_SZ", "y"),
        }
    },
    "input.command_as_ctrl": {
        "reg": {
            (APP + "\\Mac Driver", "LeftCommandIsCtrl"): ("REG_SZ", "y"),
            (APP + "\\Mac Driver", "RightCommandIsCtrl"): ("REG_SZ", "y"),
        }
    },
    "media.disable_gst_bytestream": {
        "reg": {("HKCU\\Software\\Wine\\MediaFoundation", "DisableGstByteStreamHandler"): ("REG_DWORD", "1")}
    },
    "debug.metal_validation": {
        "env": {
            "MTL_DEBUG_LAYER": "1",
            "MTL_DEBUG_LAYER_ERROR_MODE": "nslog",
            "MTL_SHADER_VALIDATION": "1",
            "MTL_SHADER_VALIDATION_REPORT_TO_STDERR": "1",
        }
    },
    "backend": {
        "reg": {(APP + "\\DllOverrides", dll): ("REG_SZ", "n,b") for dll in ("d3d11", "dxgi", "d3d10core")},
        "files": [
            (f"dxmt/x64/{dll}.dll", f"drive_c/windows/system32/{dll}.dll")
            for dll in ("d3d11", "dxgi", "d3d10core")
        ],
    },
}


def record(**settings_values: object) -> dict:
    return {
        "id": "demo",
        "engine": GPTK_ENGINE,
        "sync": "none",
        "arch": "x86_64",
        "exe": "Demo Game.exe",
        "auto_backend": None,
        "settings": dict(settings_values),
    }


class SchemaTest(unittest.TestCase):
    def test_schema_is_complete(self) -> None:
        data = settings.load_schema()
        self.assertEqual(settings.schema_problems(data), [])
        keys = [spec["key"] for spec in data["keys"]]
        for key in (
            "hud.enabled",
            "d3dmetal.max_fps",
            "d3dmetal.metalfx",
            "d3dmetal.raytracing",
            "cpu.advertise_avx",
            "d3dmetal.metal4",
            "sync",
            "windows.version",
            "dll_overrides.*",
            "display.high_resolution",
            "backend",
            "d3dmetal.frame_generation",
            "engine",
        ):
            self.assertIn(key, keys)
        self.assertEqual(set(SAMPLES) | {"dll_overrides.*"}, set(keys), "every key has a sample value below")
        broken = json.loads(json.dumps(data))
        broken["keys"][2].pop("env")
        broken["keys"][3]["scope"] = "global"
        self.assertEqual(len(settings.schema_problems(broken)), 2)

    def test_every_variable_and_fact_is_in_the_fact_log(self) -> None:
        with open(FACTS_FILE, encoding="utf-8") as handle:
            facts = handle.read()
        with open(settings.SCHEMA_FILE, encoding="utf-8") as handle:
            text = handle.read()
        names = set(re.findall(r"\b(?:D3DM|MTL|CX|ROSETTA|DOTNET|WINE)[A-Za-z0-9_]*\b", text))
        missing = sorted(n for n in names if not re.search(rf"(?<![A-Za-z0-9_]){n}(?![A-Za-z0-9_])", facts))
        self.assertEqual(missing, [])
        ids = {fact for spec in settings.specs() for fact in spec["facts"]}
        ids |= {fact for info in settings.load_schema()["backends"].values() for fact in info["facts"]}
        self.assertEqual(sorted(i for i in ids if f"| {i} |" not in facts), [])


class ParseTest(unittest.TestCase):
    def parse(self, key: str, raw: object) -> object:
        name, spec = settings.key_spec(key)
        return settings.coerce(name, spec, raw)

    def assert_usage(self, key: str, raw: object) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            self.parse(key, raw)
        self.assertEqual((caught.exception.name, caught.exception.code), ("USAGE", 2))
        return caught.exception

    def test_values(self) -> None:
        cases = [
            ("hud.enabled", "ON", "on"),
            ("hud.enabled", True, "on"),
            ("hud.enabled", False, "off"),
            ("d3dmetal.max_fps", "060", "60"),
            ("d3dmetal.max_fps", 120, "120"),
            ("hud.scale", "0.50", "0.5"),
            ("hud.scale", 1, "1"),
            ("hud.elements", "FPS ,gputime", "fps,gputime"),
            ("sync", "msync", "msync"),
            ("dll_overrides.d3d11", "n, b", "n,b"),
            ("dll_overrides.d3d11", "", ""),
            ("dll_overrides.d3d11", "default", "default"),
            ("launch.args", "-a 'b c'", ["-a", "b c"]),
            ("launch.args", "", []),
            ("launch.args", ["-x", "y z"], ["-x", "y z"]),
            ("launch.workdir", "Bin/./x64/", "Bin/x64"),
            ("engine", NONE_ENGINE, NONE_ENGINE),
            ("engine", "default", "default"),
            ("windows.version", "Win10", "win10"),
            ("d3dmetal.raytracing", "default", "default"),
        ]
        for key, raw, wanted in cases:
            self.assertEqual(self.parse(key, raw), wanted, f"{key}={raw!r}")

    def test_bad_values_are_usage_errors(self) -> None:
        cases = [
            ("hud.enabled", "yes"),
            ("d3dmetal.max_fps", "0"),
            ("d3dmetal.max_fps", "1e3"),
            ("d3dmetal.max_fps", "²"),
            ("hud.scale", "1.5"),
            ("hud.scale", "nan"),
            ("hud.elements", "fps,fps"),
            ("hud.elements", "speed"),
            ("dll_overrides.d3d11", "native"),
            ("launch.args", "'unbalanced"),
            ("launch.workdir", "../up"),
            ("launch.workdir", "/abs"),
            ("launch.workdir", "C:\\Games"),
            ("engine", "Not An Engine"),
            ("windows.version", "win95"),
            ("hud.enabled", 1),
            ("launch.args", [1]),
        ]
        for key, raw in cases:
            err = self.assert_usage(key, raw)
            self.assertIn("allowed", err.data)

    def test_keys(self) -> None:
        self.assertEqual(settings.key_spec("dll_overrides.D3D11.dll")[0], "dll_overrides.d3d11")
        self.assertEqual(settings.key_spec(" hud.enabled ")[0], "hud.enabled")
        for key in ("hud.enable", "dll_overrides.", "dll_overrides.a/b", "dll_overrides.*", ""):
            with self.assertRaises(GameportError) as caught:
                settings.key_spec(key)
            self.assertEqual(caught.exception.code, 2)
        with self.assertRaises(GameportError) as caught:
            settings.key_spec("hud.enable")
        self.assertIn("hud.enabled", caught.exception.message)

    def test_with_value_stores_only_what_differs_from_the_default(self) -> None:
        base = record()
        name, spec = settings.key_spec("hud.enabled")
        on = settings.with_value(base, name, spec, "on")
        self.assertEqual((on["settings"], base["settings"]), ({"hud.enabled": "on"}, {}))
        self.assertEqual(settings.with_value(on, name, spec, "off")["settings"], {})
        sync = settings.key_spec("sync")[1]
        self.assertEqual(settings.with_value(base, "sync", sync, "msync")["sync"], "msync")
        self.assertEqual(settings.value(base, "engine", settings.key_spec("engine")[1]), GPTK_ENGINE)


class EffectsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = make_dir(self, "gp root")
        make_engine(self.root, GPTK_ENGINE)
        make_engine(self.root, NONE_ENGINE)
        self.gptk = effects.engine_facts(self.root, GPTK_ENGINE)
        self.none = effects.engine_facts(self.root, NONE_ENGINE)

    def effects_of(self, rec: dict, facts: effects.EngineFacts | None = None) -> effects.Effects:
        return effects.effects(rec, facts or self.gptk)

    def test_every_key_maps_and_its_default_does_nothing(self) -> None:
        lib = layout.engine_lib(self.root, GPTK_ENGINE)
        empty = self.effects_of(record())
        self.assertEqual((empty.game_env, empty.bottle_env, empty.reg, empty.files), ({}, {}, {}, {}))
        for key, wanted in EXPECTED.items():
            name, spec = settings.key_spec(key)
            value = settings.coerce(name, spec, SAMPLES[key])
            extra = {"hud.enabled": "on"} if key == "hud.log" else {}
            rec = settings.with_value(record(**extra), name, spec, value)
            eff = self.effects_of(rec)
            self.assertEqual(eff.inactive, {}, key)
            env = {k: v for k, v in eff.game_env.items() if k != "MTL_HUD_ENABLED" or key == "hud.enabled"}
            self.assertEqual(env, wanted.get("env", {}), key)
            bottle_env = {k: v.replace(lib, "LIB") for k, v in eff.bottle_env.items()}
            self.assertEqual(bottle_env, wanted.get("bottle_env", {}), key)
            self.assertEqual(eff.reg, wanted.get("reg", {}), key)
            files = [
                (os.path.relpath(src, layout.engine_dir(self.root, GPTK_ENGINE)), rel)
                for specs in eff.files.values()
                for src, rel in specs
            ]
            self.assertEqual(files, wanted.get("files", []), key)
        dotnet = self.effects_of(record(**{"dotnet.wxe_off": "off"}))
        self.assertFalse(dotnet.dotnet_wxe)
        self.assertTrue(self.effects_of(record()).dotnet_wxe)
        launch = self.effects_of(record(**{"launch.args": ["-a"], "launch.workdir": "Bin"})).launch
        self.assertEqual(launch, {"backend": "d3dmetal", "args": ["-a"], "workdir": "Bin"})

    def test_d3dm_settings_need_the_recorded_name(self) -> None:
        rec = record(**{"d3dmetal.max_fps": "60", "d3dmetal.metal4": "off"})
        self.assertEqual(self.effects_of(rec).game_env, {"D3DM_MAX_FPS": "60", "D3DM_MTL4": "0"})
        older = effects.EngineFacts(
            self.root, GPTK_ENGINE, "winecx-gptk-4.8.3", "4.0b3-33039000000000-1", frozenset({"D3DM_MTL4"})
        )
        eff = effects.effects(rec, older)
        self.assertEqual(eff.game_env, {"D3DM_MTL4": "0"})
        self.assertEqual(
            eff.inactive["d3dmetal.max_fps"], ["the imported D3DMetal build has no D3DM_MAX_FPS"]
        )
        os.remove(layout.gptk_import_json(self.root, "4.0b3-33039000000000-1"))
        unknown = effects.engine_facts(self.root, GPTK_ENGINE)
        self.assertIsNone(unknown.d3dm_names)
        self.assertIn("did not record", effects.effects(rec, unknown).inactive["d3dmetal.max_fps"][0])
        none = effects.effects(dict(rec, engine=NONE_ENGINE), self.none)
        self.assertEqual(none.game_env, {})
        self.assertIn("GPTK", none.inactive["d3dmetal.metal4"][0])

    def test_frame_generation_is_experimental_and_labelled(self) -> None:
        name, spec = settings.key_spec("d3dmetal.frame_generation")
        self.assertTrue(settings.experimental(spec, "on"))
        self.assertFalse(settings.experimental(spec, "off"))
        self.assertEqual(spec["status"], "experimental")
        self.assertIn("Unconfirmed", spec["note"])
        self.assertIn("WindowServer", spec["warning"])
        self.assertIn("gptk-48", spec["facts"])
        rec = record(**{name: "on"})
        self.assertEqual(self.effects_of(rec).game_env, {"CX_ACTIVE_GRAPHICS_BACKEND": "d3dmetal"})
        self.assertEqual(self.effects_of(rec).bottle_env, {}, "never bottle-wide")
        self.assertTrue(settings.experimental(settings.key_spec("backend")[1], "dxmt"))

    def test_backend_resolution(self) -> None:
        self.assertEqual(self.effects_of(record()).launch["backend"], "d3dmetal")
        rec = dict(record(), engine=NONE_ENGINE, auto_backend={"gptk": "d3dmetal", "none": "dxvk"})
        eff = effects.effects(rec, self.none)
        runtime = layout.runtime_dir(self.root, "winecx-gptk-4.8.3")
        files = [(os.path.relpath(os.path.realpath(src), runtime), rel) for src, rel in eff.files["backend"]]
        self.assertEqual(
            files,
            [
                ("dxvk/x64/d3d11.dll", "drive_c/windows/system32/d3d11.dll"),
                ("dxvk/x64/d3d10core.dll", "drive_c/windows/system32/d3d10core.dll"),
            ],
        )
        self.assertEqual(
            eff.reg,
            {
                (APP + "\\DllOverrides", "d3d11"): ("REG_SZ", "n,b"),
                (APP + "\\DllOverrides", "d3d10core"): ("REG_SZ", "n,b"),
            },
        )
        i386 = effects.effects(dict(rec, arch="i386"), self.none)
        self.assertEqual(
            [rel for _, rel in i386.files["backend"]],
            ["drive_c/windows/syswow64/d3d11.dll", "drive_c/windows/syswow64/d3d10core.dll"],
        )
        on_gptk = self.effects_of(dict(rec, engine=GPTK_ENGINE))
        self.assertEqual((on_gptk.files, on_gptk.reg, on_gptk.launch["backend"]), ({}, {}, "d3dmetal"))
        explicit = self.effects_of(record(backend="dxvk"))
        self.assertIn("+none engine", explicit.inactive["backend"][0])
        self.assertEqual(explicit.files, {})
        override = effects.effects(dict(rec, settings={"dll_overrides.d3d11": "b"}), self.none)
        self.assertEqual(
            override.reg[(APP + "\\DllOverrides", "d3d11")], ("REG_SZ", "b"), "the explicit one wins"
        )
        no_exe = effects.effects(dict(rec, exe=None), self.none)
        self.assertEqual(no_exe.files, {})
        self.assertIn("main program", no_exe.inactive["backend"][0])

    def test_requirements_of_values(self) -> None:
        hud_log = settings.key_spec("hud.log")
        self.assertEqual(
            effects.blockers(*hud_log, "on", record(), self.gptk), ["needs hud.enabled=on first"]
        )
        fx = settings.key_spec("d3dmetal.metalfx")
        self.assertEqual(effects.blockers(*fx, "on", record(), self.gptk), [])
        self.assertIn("64-bit", effects.blockers(*fx, "on", dict(record(), arch="i386"), self.gptk)[0])
        os.remove(
            os.path.join(layout.engine_dir(self.root, GPTK_ENGINE), "wine/lib/wine/x86_64-windows/nvngx.dll")
        )
        self.assertIn(
            "has no wine/lib/wine/x86_64-windows/nvngx.dll",
            effects.blockers(*fx, "on", record(), self.gptk)[0],
        )

    def test_describe_lists_values_availability_and_status(self) -> None:
        rows = {
            row["key"]: row for row in effects.describe(record(**{"dll_overrides.nvapi64": ""}), self.none)
        }
        self.assertIn("dll_overrides.<dll>", rows)
        self.assertEqual(rows["dll_overrides.nvapi64"]["value"], "")
        backend = {item["value"]: item for item in rows["backend"]["values"]}
        self.assertTrue(backend["dxvk"]["available"])
        self.assertFalse(backend["d3dmetal"]["available"])
        self.assertTrue(backend["dxmt"]["experimental"])
        self.assertFalse(rows["d3dmetal.metal4"]["available"])
        self.assertEqual(rows["d3dmetal.frame_generation"]["status"], "experimental")
        self.assertIn("warning", rows["d3dmetal.frame_generation"])
        self.assertEqual(rows["hud.scale"]["min"], 0.0)
        self.assertEqual(rows["sync"]["value"], "none")


if __name__ == "__main__":
    unittest.main()
