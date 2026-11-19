"""Test kit for the game commands: a ported game ("demo") in a real temporary root, built on bottlekit's World
(a WineHost that plays Wine's part), plus the system answers a launch needs, a fake clock, and a CLI runner.

Command outputs are the ones captured on the target Mac: Rosetta's checks (plat-18, the A4 receipt text),
sw_vers (spike-01), getconf (tool-20), codesign (spike-174 and the B2 scratch runs: "replacing existing
signature", "a sealed resource is missing or invalid"), and an empty `log show --style compact` (its header
line only, spike-117)."""

from __future__ import annotations

import io
import json
import os
import stat
import types
import unittest
from typing import Any
from unittest import mock

from tests.support import pebuilder as b
from tests.unit.bottlekit import GPTK_ENGINE, NONE_ENGINE, RUNTIME, WineHost, World

from gameport import bottle, cli, launch_watch, layout, peers, recipe, runlogs, system
from gameport.ui import UI

GAME = "demo"
TITLE = "Demo Game"
EXE = "Demo Game.exe"
FOLDER = "Demo Game"
EXE_WIN = "C:\\Games\\Demo Game\\Demo Game.exe"
ARCH = ["/usr/bin/arch", "-x86_64", "/usr/bin/true"]
PKG = ["/usr/sbin/pkgutil", "--pkg-info=com.apple.pkg.RosettaUpdateAuto"]
ROSETTA_RECEIPT = (
    "package-id: com.apple.pkg.RosettaUpdateAuto\nversion: 1.0.0.0.1793430928\nvolume: /\nlocation: /\n"
    "install-time: 1763100000\n"
)
BAD_CPU = "arch: posix_spawnp: /usr/bin/true: Bad CPU type in executable\n"
NO_RECEIPT = "No receipt for 'com.apple.pkg.RosettaUpdateAuto' found at '/'.\n"
LOG_HEADER = "Timestamp               Ty Process[PID:TID]\n"
D3DMETAL = "/x/engines/e/wine/lib/external/D3DMetal.framework/Versions/A/D3DMetal"
INSPECTION = {
    "kind": "folder",
    "folder": "/redacted",
    "main_exe": EXE,
    "engine": [{"name": "Unity", "version": "2018.4.36f1"}],
    "backend": {"recommended": "d3dmetal", "engine": GPTK_ENGINE, "provisional": False},
    "verdict": {"tier": "info", "reasons": []},
    "markers": {"anticheat": [], "drm": [], "store": [{"id": "gog-info"}], "launchers": []},
    "metadata": {"gog": [{"game_id": "1207658924", "tasks": []}], "steam_appids": []},
}
WINDOW = {
    "pid": 32,
    "visible": True,
    "rect": [0, 0, 1280, 720],
    "class": "UnityWndClass",
    "title": TITLE,
    "image": EXE_WIN,
}
PROVEN = {
    "pids": [70001],
    "d3dmetal_images": [D3DMETAL],
    "adapter": "AMD Compatibility Mode",
    "vendor_id": "0x1002",
    "device_id": "0x66af",
    "signals": 2,
    "proven": True,
    "signal_images": True,
    "reasons": [],
    "expected": {"adapter": "AMD Compatibility Mode", "vendor_id": "0x1002"},
}


class Clock:
    """time.monotonic and time.sleep for launch_watch: sleeping moves the clock, nothing waits."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.tick = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        self.now += self.tick
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Windows:
    """peers.windows: no window until `after` seconds of the fake clock, then the given ones."""

    def __init__(self, clock: Clock, windows: list[dict[str, Any]] | None = None, after: float = 0.0) -> None:
        self.clock, self.windows, self.after, self.calls = clock, windows, after, 0
        self.start = clock.now

    def __call__(self, ctx: Any, bottle_id: str) -> list[dict[str, Any]]:
        self.calls += 1
        if self.windows is None or self.clock.now - self.start < self.after:
            return []
        return [dict(w) for w in self.windows]


class GameWorld(World):
    """A root with both engines, the bottle "demo" holding the game copy C:\\Games\\Demo Game, its recipe and
    local.json, and a source folder outside the root."""

    def __init__(self, test: unittest.TestCase, *, in_place: bool = False, engine: str = GPTK_ENGINE) -> None:
        super().__init__(test)
        self.test = test
        self.cache = os.path.join(self.r.base, "user-cache")
        os.makedirs(os.path.join(self.cache, "d3dm", "GalaxyClient.exe"))
        self.source = os.path.join(self.r.base, "source", FOLDER)
        self.files = {
            EXE: b.build_pe(),
            f"{FOLDER}_Data/StreamingAssets/bootup/01_intro.mp4": b"video one",
            f"{FOLDER}_Data/StreamingAssets/bootup/02_logo.mp4": b"video two",
            f"{FOLDER}_Data/globalgamemanagers": b"assets",
        }
        b.write_tree(self.source, self.files)
        self._files_json()
        self.bottle(GAME, engine_id=engine, exe=EXE)
        if in_place:
            bottle.link_in_place(self.ctx, GAME, self.source)
        else:
            b.write_tree(os.path.join(layout.bottle_games_dir(self.root, GAME), FOLDER), self.files)
        self.ui = UI(json_mode=True, interactive=False, stdout=io.StringIO(), stderr=io.StringIO())
        self.ctx = types.SimpleNamespace(
            state=self.state,
            host=self.host,
            log=None,
            ui=self.ui,
            home=self.home,
            cwd=self.r.base,
            repo="/opt/gameport repo",
            interactive=False,
            root=self.root,
        )
        recipe.create_game(
            self.ctx,
            GAME,
            title=TITLE,
            bottle_id=GAME,
            source_path=self.source,
            mode="in-place" if in_place else "copy",
            exe_relpath=EXE,
            args=[],
            settings={},
            inspection=INSPECTION,
        )
        self.rosetta_file = os.path.join(self.r.base, "libRosettaRuntime")
        with open(self.rosetta_file, "wb") as handle:
            handle.write(b"rosetta")
        patcher = mock.patch.object(system, "ROSETTA_RUNTIME", self.rosetta_file)
        patcher.start()
        test.addCleanup(patcher.stop)
        self.clock = Clock()
        for name, value in (("_clock", self.clock.clock), ("_sleep", self.clock.sleep)):
            patcher = mock.patch.object(launch_watch, name, value)
            patcher.start()
            test.addCleanup(patcher.stop)
        self.hosts: list[WineHost] = []

    def _files_json(self) -> None:
        engine_root = layout.runtime_dir(self.root, RUNTIME)
        files = {}
        for rel in ("wine/bin/wine", "wine/bin/wineserver"):
            files[rel] = {"type": "file", "size": os.path.getsize(os.path.join(engine_root, rel))}
        with open(layout.runtime_files_json(self.root, RUNTIME), "w", encoding="utf-8") as handle:
            json.dump({"files": files}, handle)

    @property
    def game_dir(self) -> str:
        return os.path.join(layout.bottle_games_dir(self.root, GAME), FOLDER)

    def system(self, *, rosetta: bool = True, session: str = "Aqua") -> None:
        """Rosetta, sw_vers, getconf, ps, log show and the launchd session (Aqua in the desktop, build-65), as
        the target Mac answers them."""
        host = self.host
        host.add([system.LAUNCHCTL, "managername"], stdout=f"{session}\n")
        if rosetta:
            host.add(ARCH, 0).add(PKG, 0, stdout=ROSETTA_RECEIPT)
        else:
            host.add(ARCH, 1, stderr=BAD_CPU).add(PKG, 1, stderr=NO_RECEIPT)
        host.add(["/usr/bin/sw_vers", "--buildVersion"], stdout="26C5035r\n")
        host.add(["/usr/bin/sw_vers", "--productVersion"], stdout="27.3\n")
        host.add(["/usr/bin/getconf", "DARWIN_USER_CACHE_DIR"], stdout=self.cache + "/\n")
        host.add(["/bin/ps"], stdout=f"70001     1 1781952   01:15 {EXE_WIN} -logFile x\n")
        host.add(["/usr/bin/log", "show"], stdout=LOG_HEADER)

    def wine(self, engine: str = GPTK_ENGINE) -> str:
        return layout.engine_wine(self.root, engine)

    def spawn_game(self, **options: Any) -> None:
        self.host.add_spawn([self.wine(), EXE_WIN], **options)

    def peers(
        self, *, windows: Any = None, proof: dict[str, Any] | None = None, on_proof: Any = None
    ) -> dict[str, Any]:
        """Stand-ins for gameport.helpers.windows and gameport.proof.capture; returns the call log.
        on_proof() runs before each proof, as the game would meanwhile (a new shader-cache entry ...)."""
        seen: dict[str, Any] = {"proof": []}

        def fake_proof(ctx: Any, bottle_id: str, image: str, **options: Any) -> dict[str, Any]:
            seen["proof"].append({"bottle": bottle_id, "image": image, **options})
            if on_proof is not None:
                on_proof()
            return dict(proof if proof is not None else PROVEN)

        for name, value in (("windows", windows or Windows(self.clock)), ("proof", fake_proof)):
            patcher = mock.patch.object(peers, name, value)
            patcher.start()
            self.test.addCleanup(patcher.stop)
        return seen

    def spawned(self) -> list[dict[str, Any]]:
        return [call for call in self.host.calls if call.get("spawn")]

    def latest_run(self) -> str:
        return runlogs.resolve(self.root, GAME)

    def launch_json(self) -> dict[str, Any]:
        return runlogs.read(self.latest_run())

    def host_factory(self) -> Any:
        def build(**kwargs: Any) -> WineHost:
            host = WineHost(None, **kwargs)
            for name in ("scenarios", "spawn_scenarios", "calls", "signals", "xattrs", "running", "registry"):
                setattr(host, name, getattr(self.host, name))
            self.hosts.append(host)
            return host

        return build

    def cli(self, *argv: str, stdin: str = "", tty: bool = False) -> tuple[int, dict[str, Any] | str, str]:
        """cli.main on this root; with --json the envelope comes back parsed."""
        out, err = io.StringIO(), io.StringIO()
        streams = {"stdin": io.StringIO(stdin), "stdout": out, "stderr": err}
        env = {**self.environ, "HOME": self.home, "GAMEPORT_ROOT": self.root}
        with mock.patch.object(cli, "detect_interactive", return_value=tty):
            code = cli.main(
                list(argv), environ=env, host_factory=self.host_factory(), cwd=self.r.base, **streams
            )
        text = out.getvalue()
        return code, (json.loads(text) if "--json" in argv else text), err.getvalue()


def make_read_only(test: unittest.TestCase, folder: str) -> None:
    """chmod -R a-w (DESIGN 14.2 test_source_never_written); write bits come back at the end of the test."""
    modes = {}
    for dirpath, dirnames, filenames in os.walk(folder):
        for name in [*dirnames, *filenames]:
            path = os.path.join(dirpath, name)
            modes[path] = stat.S_IMODE(os.lstat(path).st_mode)
    modes[folder] = stat.S_IMODE(os.lstat(folder).st_mode)
    for path, mode in modes.items():
        os.chmod(path, mode & ~0o222)

    def back() -> None:
        for path, mode in modes.items():
            os.chmod(path, mode)

    test.addCleanup(back)


def fixture(name: str) -> dict[str, str]:
    """tests/fixtures/logs/signature-<name>.log: '== <run file> ==' sections, after '#' comment lines."""
    path = os.path.join(os.path.dirname(__file__), "..", "fixtures", "logs", f"signature-{name}.log")
    sections: dict[str, list[str]] = {}
    current = None
    with open(path, encoding="utf-8") as handle:
        for line in handle.read().splitlines():
            if line.startswith("== ") and line.endswith(" =="):
                current = line[3:-3]
                sections[current] = []
            elif current is not None:
                sections[current].append(line)
            elif line and not line.startswith("#"):
                raise AssertionError(f"{path}: text before the first section: {line!r}")
    return {key: "\n".join(lines).strip("\n") + "\n" for key, lines in sections.items()}


def write_run(world: GameWorld, files: dict[str, str]) -> str:
    """A run folder holding the fixture's files, made the way a launch makes it."""
    _, folder = runlogs.create(world.state, GAME)
    for name, text in files.items():
        if name == runlogs.LAUNCH_JSON:
            runlogs.write(world.state, folder, json.loads(text))
        else:
            with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                handle.write(text)
    return folder


__all__ = ["GPTK_ENGINE", "NONE_ENGINE", "RUNTIME", "GameWorld", "Clock", "Windows", "fixture", "write_run"]
