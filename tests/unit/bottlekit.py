"""Test kit for bottles: a FakeHost that plays Wine's part, an engine fixture and a ready-made bottle.

WineHost answers Wine-family commands the way the measured runs saw them, and runs no Wine: - `wine wineboot
--init` makes the prefix run iso1 found (spike-155, spike-157): system32 with Wine's own DLL files,
users/crossover/{Documents,Downloads,Music,Pictures,Videos} linked to the user-dirs.dirs targets that
XDG_CONFIG_HOME names (judge-06), or to $HOME when that file is missing (spike-44, judge-07; Videos ->
~/Movies), Desktop as a folder holding "My Mac Desktop", and dosdevices c: -> ../drive_c, z: -> / (spike-45);
- `wine reg add|delete|query` keeps a registry per WINEPREFIX and answers with reg.exe's own messages and exit
codes (Wine 11.19 programs/reg: reg.rc STRING_SUCCESS and STRING_VALUE_NONEXIST, rc 1 on failure, on stdout);
- `wineserver -k0` exits 0 only while the prefix is in `running` (stores-27), `-k` ends it, `-w` returns 0; -
any other `wine <program>` exits 0. Scenarios given to FakeHost still win over all of this."""

from __future__ import annotations

import json
import os
import types
import unittest
from typing import Any

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_roots

from gameport import bottle, layout
from gameport.state import State

RUNTIME = "winecx-gptk-4.8.3"
GPTK = "4.0b3-33039000000000-1"
GPTK_ENGINE = f"{RUNTIME}+{GPTK}"
NONE_ENGINE = f"{RUNTIME}+none"
D3DM_NAMES = ["D3DM_ENABLE_METALFX", "D3DM_MAX_FPS", "D3DM_MTL4", "D3DM_SUPPORT_DXR"]
REG_SUCCESS = "reg: The operation completed successfully\n"
REG_ABSENT = "reg: Unable to find the specified registry value\n"
WINE_DLLS = ("nvapi64.dll", "nvngx.dll", "d3d11.dll", "d3d10core.dll", "dxgi.dll")
HOME_LINKS = (
    ("Documents", "XDG_DOCUMENTS_DIR", "Documents"),
    ("Downloads", "XDG_DOWNLOAD_DIR", "Downloads"),
    ("Music", "XDG_MUSIC_DIR", "Music"),
    ("Pictures", "XDG_PICTURES_DIR", "Pictures"),
    ("Videos", "XDG_VIDEOS_DIR", "Movies"),
)
HOST_ENV = {"USER": "player", "LOGNAME": "player", "LANG": "en_US.UTF-8", "TMPDIR": "/tmp/t/"}


def _flag(args: list[str], name: str) -> str | None:
    return args[args.index(name) + 1] if name in args else None


class WineHost(FakeHost):
    def __init__(self, scenarios: list[dict[str, Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(scenarios, **kwargs)
        self.registry: dict[str, dict[tuple[str, str], tuple[str, str]]] = {}
        self.running: set[str] = set()

    def reg(self, prefix: str) -> dict[tuple[str, str], tuple[str, str]]:
        return self.registry.setdefault(os.path.realpath(prefix), {})

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        if any(s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios):
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        name = os.path.basename(argv[0])
        if name not in ("wine", "wineserver"):
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        prefix = env["WINEPREFIX"]
        if name == "wineserver":
            return self._server(argv[1], prefix)
        if argv[1:3] == ["wineboot", "--init"]:
            self._wineboot(env)
            return 0, b"", b"", False
        if argv[1] == "reg":
            return self._reg(argv[2:], prefix)
        return 0, b"", b"", False

    def _server(self, flag: str, prefix: str) -> tuple[int, bytes, bytes, bool]:
        up = os.path.realpath(prefix) in self.running
        if flag == "-k":
            self.running.discard(os.path.realpath(prefix))
        return (0 if up or flag == "-w" else 1), b"", b"", False

    def _reg(self, args: list[str], prefix: str) -> tuple[int, bytes, bytes, bool]:
        verb, key = args[0], args[1]
        name = _flag(args, "/v") or ""
        table = self.reg(prefix)
        place = (key.lower(), name.lower())
        if verb in ("add", "delete") and "/f" not in args:
            raise AssertionError(f"reg {verb} without /f waits for an answer on stdin: {args!r}")
        if verb == "add":
            table[place] = (_flag(args, "/t") or "REG_SZ", _flag(args, "/d") or "")
            return 0, REG_SUCCESS.encode(), b"", False
        if verb in ("delete", "query") and place not in table:
            return 1, ("\n" + REG_ABSENT if verb == "query" else REG_ABSENT).encode(), b"", False
        if verb == "delete":
            del table[place]
            return 0, REG_SUCCESS.encode(), b"", False
        return 0, b"", b"", False

    def _wineboot(self, env: dict[str, str]) -> None:
        prefix = env["WINEPREFIX"]
        windows = os.path.join(prefix, "drive_c", "windows")
        for folder in ("system32", "syswow64"):
            os.makedirs(os.path.join(windows, folder))
            for dll in WINE_DLLS:
                with open(os.path.join(windows, folder, dll), "wb") as handle:
                    handle.write(f"wine builtin {folder} {dll}".encode())
        targets = {}
        dirs = os.path.join(env.get("XDG_CONFIG_HOME", ""), "user-dirs.dirs")
        if os.path.isfile(dirs):
            for line in read_text(dirs).splitlines():
                key, _, value = line.strip().partition("=")
                targets[key] = value.strip('"')
        profile = os.path.join(prefix, "drive_c", "users", "crossover")
        os.makedirs(os.path.join(profile, "Desktop"))
        for folder, key, home_name in HOME_LINKS:
            target = targets.get(key)
            if not target or not os.path.isdir(target):
                target = os.path.join(env["HOME"], home_name)
            os.symlink(target, os.path.join(profile, folder))
        desktop = targets.get("XDG_DESKTOP_DIR") or os.path.join(env["HOME"], "Desktop")
        os.symlink(desktop, os.path.join(profile, "Desktop", "My Mac Desktop"))
        dosdevices = os.path.join(prefix, "dosdevices")
        os.makedirs(dosdevices)
        os.symlink("../drive_c", os.path.join(dosdevices, "c:"))
        os.symlink("/", os.path.join(dosdevices, "z:"))
        for hive in ("system.reg", "user.reg", "userdef.reg"):
            with open(os.path.join(prefix, hive), "w", encoding="utf-8") as handle:
                handle.write("WINE REGISTRY Version 2\n")


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def make_engine(root: str, eid: str, *, d3dm_names: list[str] | None = None) -> str:
    """A runtime-shaped engine (wine/, dxvk/, dxmt/) with stand-in files; a +none engine is a link to its
    runtime and a GPTK engine also has Apple's names and an import record (gptk/<id>/import.json)."""
    runtime_id, gptk_id = layout.split_engine_id(eid)
    top = layout.engine_dir(root, eid) if gptk_id else layout.runtime_dir(root, runtime_id)
    parts = {
        "wine/bin/wine": b"wine",
        "wine/bin/wineserver": b"wineserver",
        "wine/lib/wine/x86_64-windows/winemetal.dll": b"winemetal builtin",
        "dxvk/x64/d3d11.dll": b"dxvk x64 d3d11",
        "dxvk/x64/d3d10core.dll": b"dxvk x64 d3d10core",
        "dxvk/x32/d3d11.dll": b"dxvk x32 d3d11",
        "dxvk/x32/d3d10core.dll": b"dxvk x32 d3d10core",
        "dxmt/x64/d3d11.dll": b"dxmt d3d11",
        "dxmt/x64/dxgi.dll": b"dxmt dxgi",
        "dxmt/x64/d3d10core.dll": b"dxmt d3d10core",
    }
    if gptk_id:
        parts.update(
            {
                "wine/lib/wine/x86_64-windows/nvngx.dll": b"apple nvngx (MetalFX)",
                "wine/lib/wine/x86_64-windows/nvapi64.dll": b"apple nvapi64",
                "wine/lib/external/libd3dshared.dylib": b"apple libd3dshared",
            }
        )
    for rel, data in parts.items():
        _write(os.path.join(top, rel), data)
    if gptk_id is None:
        os.makedirs(layout.engines_dir(root), exist_ok=True)
        link = layout.engine_dir(root, eid)
        if not os.path.lexists(link):
            os.symlink(os.path.join("..", "runtimes", runtime_id), link)
    else:
        record = {"d3dm_names": list(D3DM_NAMES if d3dm_names is None else d3dm_names)}
        _write(layout.gptk_import_json(root, gptk_id), json.dumps(record).encode())
    return eid


class World:
    """A root with both engines, a WineHost and a State, and a context for the bottle and change functions."""

    def __init__(
        self, test: unittest.TestCase, *, spaced: bool = True, environ: dict[str, str] | None = None
    ):
        self.r = make_roots(test, spaced=spaced)
        self.root, self.home = self.r.root, self.r.home
        for folder in ("Documents", "Downloads", "Music", "Pictures", "Movies", "Desktop"):
            os.makedirs(os.path.join(self.home, folder))
        self.environ = dict(HOST_ENV if environ is None else environ)
        self.environ.setdefault("HOME", self.home)
        self.host = WineHost(root=self.root, home=self.home, environ=self.environ)
        self.state = State(self.root, self.host, home=self.home)
        self.state.ensure_layout()
        make_engine(self.root, GPTK_ENGINE)
        make_engine(self.root, NONE_ENGINE)
        self.state.update_config(default_engine=GPTK_ENGINE)
        self.ctx = types.SimpleNamespace(state=self.state, host=self.host, log=None, ui=None, home=self.home)

    def bottle(self, bottle_id: str = "demo", **options: Any) -> dict[str, Any]:
        options.setdefault("engine_id", GPTK_ENGINE)
        options.setdefault("exe", "Demo Game.exe")
        return bottle.create(self.ctx, bottle_id, **options)

    def record(self, bottle_id: str = "demo") -> dict[str, Any]:
        return bottle.load(self.state, bottle_id)

    def prefix(self, bottle_id: str = "demo", *parts: str) -> str:
        return os.path.join(layout.bottle_prefix(self.root, bottle_id), *parts)

    def system32(self, bottle_id: str = "demo", name: str = "") -> str:
        return os.path.join(layout.bottle_system32(self.root, bottle_id), name)

    def calls(self, start: int = 0) -> list[dict[str, Any]]:
        return [
            c for c in self.host.calls[start:] if os.path.basename(c["argv"][0]) in ("wine", "wineserver")
        ]

    def regvalue(self, key: str, name: str, bottle_id: str = "demo") -> tuple[str, str] | None:
        return self.host.reg(layout.bottle_prefix(self.root, bottle_id)).get((key.lower(), name.lower()))

    def run(self, bottle_id: str = "demo") -> None:
        """Mark the bottle's wineserver as up, as while its game runs."""
        self.host.running.add(os.path.realpath(layout.bottle_prefix(self.root, bottle_id)))
