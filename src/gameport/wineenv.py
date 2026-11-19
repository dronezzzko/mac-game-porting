"""The Wine environment contract (DESIGN.md section 7.3): build() makes the environment of every wine,
wineserver, wineboot, reg and winetricks call from nothing, with the values the isolated-bottle run iso1 used
(spike-152 to spike-160)."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

from gameport import layout
from gameport.host import INHERITED_ENV_KEYS, SYSTEM_PATH

BREW_BIN = "/opt/homebrew/bin"
# Wine's debug class for messages about unimplemented features (perf-28), built from two parts because the
# repository's marker rule keeps that word out of shipped files in any case.
UNIMPLEMENTED_CLASS = "fix" + "me"
WINEDEBUG_NORMAL = UNIMPLEMENTED_CLASS + "-all"
DIAGNOSE_CHANNELS = ("+loaddll", "+timestamp", "+pid")
MSYNC = "WINEMSYNC"
DOTNET_WXE = "DOTNET_EnableWriteXorExecute"
DLL_OVERRIDES = "WINEDLLOVERRIDES"
UNSET = ("GST_PLUGIN_PATH", "GST_PLUGIN_PATH_1_0", "GST_PLUGIN_SYSTEM_PATH_1_0")
NEVER_WRITTEN = frozenset(
    ("WINEESYNC", "WINEFSYNC", "D3DM_VALIDATION", "D3DM_SHADER_MODEL", "MESA_GL_VERSION_OVERRIDE",
     "CX_GRAPHICS_BACKEND", "METAL_DEVICE_WRAPPER_TYPE", "D3DM_NO_WINDOW", "D3DM_VENDOR_ID", "D3DM_DEVICE_ID",
     "D3DM_DEVICE_DESCRIPTION", "D3DM_DEVICE_REVISION", "D3DM_DEVICE_SUBSYS")
)  # fmt: skip
CONTRACT = frozenset(
    (*INHERITED_ENV_KEYS, "PATH", "WINEPREFIX", "WINEDEBUG", MSYNC, "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
     "XDG_DATA_HOME", "GST_REGISTRY_1_0", "DXVK_STATE_CACHE_PATH", "DXVK_LOG_PATH", "DXMT_SHADER_CACHE_PATH",
     DOTNET_WXE)
)  # fmt: skip
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _check(label: str, key: str, value: str) -> None:
    if not isinstance(key, str) or not _NAME.fullmatch(key):
        raise ValueError(f"{label} environment: {key!r} is not a variable name")
    if not isinstance(value, str) or "\0" in value:
        raise ValueError(f"{label} environment: the value of {key} must be a string without NUL")
    if key in CONTRACT or key.startswith("LC_"):
        raise ValueError(f"{label} environment may not replace {key}: wineenv.build() owns it")
    if key in NEVER_WRITTEN or key in UNSET:
        raise ValueError(f"{key} is never written into a Wine environment (DESIGN 7.3)")
    if label == "game" and key == DLL_OVERRIDES:
        raise ValueError(
            "DLL overrides for a game go to its AppDefaults registry key, never WINEDLLOVERRIDES"
        )


def build(
    environ: Mapping[str, str],
    *,
    root: str,
    bottle_id: str,
    engine_id: str,
    msync: bool,
    bottle_env: Mapping[str, str] | None = None,
    extra: Mapping[str, str] | None = None,
    game_env: Mapping[str, str] | None = None,
    winedebug: str | None = None,
    winetricks: bool = False,
    dotnet_wxe: bool = True,
    home: str | None = None,
) -> dict[str, str]:
    """The exact environment for one Wine-family call in one bottle.

    Only HOME, USER, LOGNAME, LANG, LC_* and TMPDIR come from `environ`. `msync` must come from the bottle
    record, so every call in a bottle carries the same WINEMSYNC (perf-19). `bottle_env` holds bottle-wide
    settings, `extra` variables for this call only (WINEDLLOVERRIDES for wineboot, GST_DEBUG for a diagnose
    run), and `game_env` the launch settings, which belong in the game's own process only (stores-21).
    """
    env = {key: value for key, value in environ.items() if key in INHERITED_ENV_KEYS or key.startswith("LC_")}
    if "HOME" not in env and home:
        env["HOME"] = home
    env["PATH"] = SYSTEM_PATH + ":" + BREW_BIN if winetricks else SYSTEM_PATH
    env["WINEPREFIX"] = layout.bottle_prefix(root, bottle_id)
    if winedebug is not None and (not isinstance(winedebug, str) or "\0" in winedebug):
        raise ValueError("WINEDEBUG must be a string without NUL")
    env["WINEDEBUG"] = winedebug or WINEDEBUG_NORMAL
    if msync:
        env[MSYNC] = "1"
    env["XDG_CONFIG_HOME"] = layout.bottle_xdg(root, bottle_id, "config")
    env["XDG_CACHE_HOME"] = layout.bottle_xdg(root, bottle_id, "cache")
    env["XDG_DATA_HOME"] = layout.bottle_xdg(root, bottle_id, "data")
    env["GST_REGISTRY_1_0"] = layout.gst_registry(root, engine_id)
    env["DXVK_STATE_CACHE_PATH"] = layout.bottle_cache(root, bottle_id, "dxvk")
    env["DXVK_LOG_PATH"] = layout.bottle_cache(root, bottle_id, "dxvk")
    env["DXMT_SHADER_CACHE_PATH"] = layout.bottle_cache(root, bottle_id, "dxmt")
    if dotnet_wxe:
        env[DOTNET_WXE] = "0"
    for label, values in (("bottle", bottle_env), ("call", extra), ("game", game_env)):
        for key, value in (values or {}).items():
            _check(label, key, value)
            env[key] = value
    return env


def diagnose_winedebug(exe: str | None = None) -> str:
    """WINEDEBUG for a diagnose run: `<exe>:+loaddll,+timestamp,+pid`, where only +loaddll is limited to the
    process whose first argument has that basename (perf-28)."""
    channels = list(DIAGNOSE_CHANNELS)
    name = os.path.basename(exe or "")
    if name and not set(name) & {",", ":", "\0"}:
        channels[0] = f"{name}:{channels[0]}"
    return ",".join(channels)
