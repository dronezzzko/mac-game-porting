"""The section 7.3 environment contract: built from nothing, exact, never carrying the listed variables."""

from __future__ import annotations

import os
import unittest

from tests.unit.bottlekit import GPTK_ENGINE, World

from gameport import layout, wineenv, winerun

POLLUTED = {
    "WINEPREFIX": "~/.wine",
    "DYLD_INSERT_LIBRARIES": "x",
    "GST_PLUGIN_PATH": "/opt/homebrew/lib/gstreamer-1.0",
    "GST_PLUGIN_PATH_1_0": "/opt/homebrew/lib/gstreamer-1.0",
    "GST_PLUGIN_SYSTEM_PATH_1_0": "/Library/Frameworks/GStreamer.framework",
    "WINEESYNC": "1",
    "WINEMSYNC": "1",
    "WINEDLLOVERRIDES": "dxgi=n",
    "WINEDEBUG": "+all",
    "D3DM_VENDOR_ID": "0x10de",
    "METAL_DEVICE_WRAPPER_TYPE": "1",
    "MTL_HUD_ENABLED": "1",
    "XDG_CONFIG_HOME": "/x/.config",
    "XDG_CACHE_HOME": "/x/.cache",
    "PATH": "/opt/homebrew/bin:/usr/bin:/bin",
    "PYTHONPATH": "/x",
    "SHELL": "/bin/zsh",
    "TERM": "xterm-256color",
    "LANG": "en_US.UTF-8",
    "LC_ALL": "en_US.UTF-8",
    "LC_CTYPE": "UTF-8",
    "USER": "player",
    "LOGNAME": "player",
    "TMPDIR": "/tmp/t/",
}


def expected(root: str, home: str, bottle_id: str, engine_id: str) -> dict[str, str]:
    """The iso1 environment (spike-152), plus the LC_* variables the contract also inherits."""
    cache = layout.bottle_cache(root, bottle_id, "dxvk")
    return {
        "HOME": home,
        "USER": "player",
        "LOGNAME": "player",
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "LC_CTYPE": "UTF-8",
        "TMPDIR": "/tmp/t/",
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "WINEPREFIX": layout.bottle_prefix(root, bottle_id),
        "WINEDEBUG": wineenv.WINEDEBUG_NORMAL,
        "XDG_CONFIG_HOME": layout.bottle_xdg(root, bottle_id, "config"),
        "XDG_CACHE_HOME": layout.bottle_xdg(root, bottle_id, "cache"),
        "XDG_DATA_HOME": layout.bottle_xdg(root, bottle_id, "data"),
        "GST_REGISTRY_1_0": layout.gst_registry(root, engine_id),
        "DXVK_STATE_CACHE_PATH": cache,
        "DXVK_LOG_PATH": cache,
        "DXMT_SHADER_CACHE_PATH": layout.bottle_cache(root, bottle_id, "dxmt"),
        "DOTNET_EnableWriteXorExecute": "0",
    }


class BuildTest(unittest.TestCase):
    root = "/tmp/gp root/r"

    def build(self, **kwargs: object) -> dict[str, str]:
        options = {"root": self.root, "bottle_id": "demo", "engine_id": GPTK_ENGINE, "msync": False}
        options.update(kwargs)
        return wineenv.build(dict(POLLUTED, HOME="/tmp/gp root/home"), **options)  # type: ignore[arg-type]

    def test_env_scrubbing(self) -> None:
        env = self.build()
        self.assertEqual(env, expected(self.root, "/tmp/gp root/home", "demo", GPTK_ENGINE))
        for name in (*wineenv.UNSET, "WINEESYNC", "WINEMSYNC", "WINEDLLOVERRIDES", "DYLD_INSERT_LIBRARIES"):
            self.assertNotIn(name, env)
        self.assertEqual(env["WINEDEBUG"], "fixme-all")

    def test_the_runner_gets_exactly_that_environment(self) -> None:
        world = World(self, environ=dict(POLLUTED))
        world.bottle()
        record = world.record()
        start = len(world.host.calls)
        winerun.run_program(world.state, record, "C:\\gameport\\bin\\gp-d3d12-smoke.exe", ["--seconds", "10"])
        call = world.calls(start)[0]
        self.assertEqual(call["env"], expected(world.root, world.home, "demo", GPTK_ENGINE))
        self.assertEqual(call["argv"][1:], ["C:\\gameport\\bin\\gp-d3d12-smoke.exe", "--seconds", "10"])
        self.assertTrue(
            all("WINEESYNC" not in c["env"] and "GST_PLUGIN_PATH" not in c["env"] for c in world.calls())
        )

    def test_listed_variables_are_never_written(self) -> None:
        for name in sorted(wineenv.NEVER_WRITTEN | set(wineenv.UNSET)):
            for kind in ("extra", "game_env", "bottle_env"):
                with self.assertRaises(ValueError, msg=f"{kind} {name}"):
                    self.build(**{kind: {name: "1"}})
        for owned in ("WINEPREFIX", "WINEMSYNC", "PATH", "XDG_CACHE_HOME", "LC_ALL", "HOME"):
            with self.assertRaises(ValueError):
                self.build(extra={owned: "x"})
        with self.assertRaises(ValueError):
            self.build(game_env={"WINEDLLOVERRIDES": "d3d11=n,b"})
        with self.assertRaises(ValueError):
            self.build(extra={"BAD NAME": "1"})
        self.assertEqual(
            self.build(extra={"WINEDLLOVERRIDES": "winemenubuilder.exe="})["WINEDLLOVERRIDES"],
            "winemenubuilder.exe=",
        )

    def test_msync_game_env_and_options(self) -> None:
        self.assertEqual(self.build(msync=True)["WINEMSYNC"], "1")
        env = self.build(
            game_env={"MTL_HUD_ENABLED": "1"}, dotnet_wxe=False, winetricks=True, winedebug="x:+pid"
        )
        self.assertEqual(env["MTL_HUD_ENABLED"], "1")
        self.assertNotIn("DOTNET_EnableWriteXorExecute", env)
        self.assertEqual(env["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin")
        self.assertEqual(env["WINEDEBUG"], "x:+pid")
        bare = wineenv.build({}, root=self.root, bottle_id="b", engine_id=GPTK_ENGINE, msync=False, home="/h")
        self.assertEqual(bare["HOME"], "/h")
        self.assertNotIn("USER", bare)

    def test_diagnose_winedebug(self) -> None:
        self.assertEqual(
            wineenv.diagnose_winedebug("Demo Game.exe"), "Demo Game.exe:+loaddll,+timestamp,+pid"
        )
        self.assertEqual(wineenv.diagnose_winedebug("odd,name.exe"), "+loaddll,+timestamp,+pid")
        self.assertEqual(wineenv.diagnose_winedebug(None), "+loaddll,+timestamp,+pid")
        self.assertEqual(
            wineenv.diagnose_winedebug(os.path.join("Games", "Game.exe")), "Game.exe:+loaddll,+timestamp,+pid"
        )


if __name__ == "__main__":
    unittest.main()
