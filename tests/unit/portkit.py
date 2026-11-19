"""Test kit for port, installers and Windows dependencies: a WineHost that also clones single files
(`cp -c SRC DST`, which the stock FakeHost leaves to scenarios), hooks that let a test act as the installer
or as a failing copy, a fake clock for the installer watchdog, a stand-in for recipe.create_game, and a
runner for `gameport port` through cli.main on real temporary folders. No Wine, cp or installer runs."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import types
import unittest
from typing import Any, Callable
from unittest import mock

from tests.support import pebuilder as b
from tests.support.tmproots import tree_snapshot
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, WineHost, World

from gameport import cli, installer, layout, port_cmd
from gameport import recipe as recipe_module
from gameport.host import CP
from gameport.state import State
from gameport.ui import UI

HANDLERS = (port_cmd.run, port_cmd.resume)

D3D11 = {"imports": ["d3d11.dll", "dxgi.dll"]}
D3D12 = {"imports": ["d3d12.dll", "dxgi.dll"]}
D3D9_32 = {"machine": "i386", "imports": ["d3d9.dll"]}
UNITY = {
    "Game.exe": {"imports": ["UnityPlayer.dll"]},
    "UnityPlayer.dll": {"dll": True, **D3D11},
    "Game_Data/globalgamemanagers.assets": b"x" * 100,
}
INNO = b.build_pe(machine="i386", overlay=b"\0" * 64 + b"Inno Setup Setup Data (6.2.2)" + b"\0" * 32)
NSIS = b.build_pe(machine="i386", overlay=b"\xef\xbe\xad\xdeNullsoftInst" + b"\0" * 16)
MSI = bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 504
WINETRICKS = "/opt/homebrew/bin/winetricks"
BREW_LIST = ["/opt/homebrew/bin/brew", "list", "--versions", "winetricks"]


class TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


class FakeClock:
    """installer.CLOCK for tests: sleeping moves time forward, nothing waits."""

    def __init__(self, start: float = 1_000_000.0) -> None:
        self.time, self.slept = start, 0.0

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.time += max(seconds, 0.001)
        self.slept += seconds


class PortHost(WineHost):
    """WineHost plus a single-file clone, a hook in front of every cp, every spawn and chosen commands."""

    def __init__(self, scenarios: list[dict[str, Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(scenarios, **kwargs)
        self.cp_hook: Callable[[list[str]], Any] | None = None
        self.spawn_hooks: list[Callable[[list[str], dict[str, str]], None]] = []
        self.run_hooks: dict[str, Callable[[list[str], dict[str, str]], None]] = {}

    def _matches(self, argv: list[str]) -> bool:
        return any(
            s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios
        )

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        hook = self.run_hooks.get(argv[0])
        if hook is not None:
            hook(argv, env)
        if argv[0] == CP and not self._matches(argv):
            record = {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
            if self.cp_hook is not None:
                answer = self.cp_hook(argv)
                if answer is not None:
                    self.calls.append(record)
                    return answer
            if "-R" not in argv:
                self.calls.append(record)
                shutil.copy2(argv[-2], argv[-1])
                return 0, b"", b"", False
        return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)

    def _popen(self, argv, env, cwd, stdout_path, stderr_path):  # type: ignore[override]
        process = super()._popen(argv, env, cwd, stdout_path, stderr_path)
        for hook in self.spawn_hooks:
            hook(argv, env)
        return process


def write_game(folder: str, files: dict[str, Any]) -> str:
    return b.write_tree(folder, files)


def stand_in(test: unittest.TestCase, modules: dict[str, types.ModuleType]) -> None:
    """Put stand-in modules into sys.modules for one test and put back whatever was there."""
    saved = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)

    def restore() -> None:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    test.addCleanup(restore)


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def recipe_doc(**changes: Any) -> dict[str, Any]:
    """A complete gameport.recipe/1 recipe, as `game recipe ID --export` writes one; changes replace keys."""
    fingerprint = {"main_exe": "Game.exe", "main_exe_size": None, "main_exe_sha256": None, "file_count": None}
    doc = {
        "schema": "gameport.recipe/1",
        "id": "shared-game",
        "title": "Shared Game",
        "source": {
            "kind": "folder",
            "store": None,
            "store_ids": {},
            "engine": None,
            "fingerprint": fingerprint,
        },
        "install": {"mode": "copy", "installer": None},
        "engine": {
            "use": "default",
            "min_runtime": None,
            "min_gptk": None,
            "requires": [],
            "tested_with": None,
        },
        "bottle": {"windows_version": "inherit", "sync": "none", "isolation": "strict", "deps": []},
        "launch": {"exe": "Game.exe", "workdir": ".", "args": [], "log_args": []},
        "settings": {},
        "dll_overrides": {},
        "fixes": [],
        "verdict": {"tier": "info", "markers": []},
        "verification": {
            "d3dmetal_proven": False,
            "window_seen": False,
            "main_menu": "unconfirmed",
            "checked_on": None,
        },  # fmt: skip
        "status": "unconfirmed",
        "provisional": None,
        "history": [],
    }
    doc.update(changes)
    return doc


class PortWorld:
    """A root with both engines (World), a factory of PortHosts for cli.main and a stand-in recipe module."""

    def __init__(self, test: unittest.TestCase, *, gptk: bool = True, real_recipe: bool = False) -> None:
        self.test = test
        self.w = World(test)
        self.root, self.home, self.base = self.w.root, self.w.home, self.w.r.base
        if not gptk:
            self.w.state.update_config(default_engine=NONE_ENGINE)
        self.env = {**self.w.environ, "GAMEPORT_ROOT": self.root}
        self.hosts: list[PortHost] = []
        self.scenarios: list[dict[str, Any]] = []
        self.spawns: list[dict[str, Any]] = []
        self.spawn_hooks: list[Callable[[list[str], dict[str, str]], None]] = []
        self.run_hooks: dict[str, Callable[[list[str], dict[str, str]], None]] = {}
        self.cp_hook: Callable[[list[str]], Any] | None = None
        self.free: int | None = None
        self.xattrs: dict[str, dict[str, str]] = {}
        self.recipes: list[dict[str, Any]] = []
        self.launches: list[tuple[str, dict[str, Any]]] = []
        self.curated: tuple[str, dict[str, Any]] | None = None
        fake = types.ModuleType("gameport.recipe")
        fake.create_game = self._create_game  # type: ignore[attr-defined]
        fake.fingerprint = lambda folder, exe: {"main_exe": exe}  # type: ignore[attr-defined]
        fake.find_curated = lambda fp: self.curated  # type: ignore[attr-defined]
        fake.import_file = recipe_module.import_file  # type: ignore[attr-defined]
        launch = types.ModuleType("gameport.launch")
        launch.launch_game = self._launch_game  # type: ignore[attr-defined]
        stand_in(
            test,
            {"gameport.launch": launch}
            if real_recipe
            else {"gameport.recipe": fake, "gameport.launch": launch},
        )
        clock = mock.patch.object(installer, "CLOCK", FakeClock())
        self.clock = clock.start()
        test.addCleanup(clock.stop)

    def _create_game(self, ctx: Any, game_id: str, **kwargs: Any) -> dict[str, str]:
        self.recipes.append({"game": game_id, **kwargs})
        recipe, local = (
            layout.game_recipe(ctx.state.root, game_id),
            layout.game_local(ctx.state.root, game_id),
        )
        ctx.host.write_json(recipe, {"schema": "gameport.recipe/1", "id": game_id, "title": kwargs["title"]})
        ctx.host.write_json(local, {"bottle": kwargs["bottle_id"], "source": kwargs["source_path"]})
        return {"recipe": recipe, "local": local}

    def _launch_game(self, ctx: Any, game_id: str, **kwargs: Any) -> dict[str, Any]:
        self.launches.append((game_id, kwargs))
        return {"launched": game_id}

    def game(self, files: dict[str, Any], name: str = "My Game") -> str:
        return write_game(os.path.join(self.base, "games", name), files)

    def wine(self, engine: str = GPTK_ENGINE) -> str:
        return layout.engine_wine(self.root, engine)

    def factory(self, **kwargs: Any) -> PortHost:
        host = PortHost(**kwargs)
        for scenario in self.scenarios:
            host.add(**scenario)
        for spawn in self.spawns:
            host.add_spawn(**spawn)
        host.spawn_hooks = list(self.spawn_hooks)
        host.run_hooks = dict(self.run_hooks)
        host.cp_hook = self.cp_hook
        host.xattrs = {path: dict(names) for path, names in self.xattrs.items()}
        if self.free is not None:
            host.free_bytes = lambda path: self.free  # type: ignore[method-assign]
        self.hosts.append(host)
        return host

    def run(self, *argv: str, stdin: str | None = None) -> tuple[int, dict[str, Any], str]:
        """cli.main with --json; a stdin text makes the run interactive (a terminal on both ends)."""
        out = TTY() if stdin is not None else io.StringIO()
        err = io.StringIO()
        code = cli.main(
            ["--json", *argv],
            environ=self.env,
            stdin=TTY(stdin) if stdin is not None else io.StringIO(),
            stdout=out,
            stderr=err,
            host_factory=self.factory,
            cwd=self.base,
        )
        text = out.getvalue()
        self.test.assertEqual(text.count("\n"), 1, text + err.getvalue())
        return code, json.loads(text), err.getvalue()

    def port(self, *argv: str, stdin: str | None = None) -> tuple[int, dict[str, Any], str]:
        return self.run("port", *argv, stdin=stdin)

    def context(self) -> Any:
        """A handler context on this root, for calling the change functions (game set, undo) directly."""
        host = self.factory(root=self.root, home=self.home, environ=self.env)
        ui = UI(stdout=io.StringIO(), stderr=io.StringIO())
        state = State(self.root, host, home=self.home)
        return types.SimpleNamespace(state=state, host=host, ui=ui, log=None, root=self.root, home=self.home)

    def record(self, game_id: str) -> dict[str, Any]:
        return read_json(os.path.join(layout.state_dir(self.root), "ports", f"{game_id}.json"))

    def bottle(self, game_id: str) -> dict[str, Any]:
        return read_json(layout.bottle_json(self.root, game_id))

    def drive_c(self, game_id: str, *parts: str) -> str:
        return os.path.join(layout.bottle_drive_c(self.root, game_id), *parts)

    def snapshot_root(self) -> dict[str, Any]:
        found = tree_snapshot(self.root)
        return {rel: item for rel, item in found.items() if not rel.startswith("logs")}

    def spawned(self) -> list[list[str]]:
        return [call["argv"] for host in self.hosts for call in host.calls if call.get("spawn")]

    def commands(self, program: str) -> list[list[str]]:
        return [call["argv"] for host in self.hosts for call in host.calls if call["argv"][0] == program]


def read_only(folder: str) -> None:
    """chmod -R a-w, as DESIGN 14.2's test_source_never_written asks."""
    for dirpath, dirnames, filenames in os.walk(folder):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            if not os.path.islink(full):
                os.chmod(full, os.lstat(full).st_mode & ~0o222)
    os.chmod(folder, os.lstat(folder).st_mode & ~0o222)


def times(folder: str) -> dict[str, tuple[int, int]]:
    found = {}
    for dirpath, dirnames, filenames in os.walk(folder):
        for name in [".", *dirnames, *filenames]:
            st = os.lstat(os.path.join(dirpath, name))
            found[os.path.relpath(os.path.join(dirpath, name), folder)] = (st.st_mtime_ns, st.st_mode)
    return found


def installs(world: PortWorld, game_id: str, files: dict[str, Any], *, folder: str | None = None) -> Callable:
    """A spawn hook that acts as the installer: it writes `files` into C:\\Games\\<id> (or `folder`)."""

    def hook(argv: list[str], env: dict[str, str]) -> None:
        if any("\\gameport\\installers\\" in arg for arg in argv[1:4]):
            target = folder or os.path.join(env["WINEPREFIX"], "drive_c", "Games", game_id)
            write_game(target, files)

    return hook
