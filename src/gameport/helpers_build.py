"""Building the Windows test programs and the launcher binary on the user's Mac (DESIGN.md 3.1, 5.5, 14.5).

The pinned llvm-mingw (data/pins.json, sha256-checked by download.fetch) is extracted under the root, its
compiler is called by absolute path with -O2 -Wall -Wextra -Werror on the same sources and libraries as
tools/verify.sh, and the four programs land in helpers/<toolchain-sha>-<source-sha>/. The toolchain (about
785 MB extracted, devtools-48) is deleted afterwards unless kept. The launcher binary is built once with the
Command Line Tools' clang against `xcrun --sdk macosx --show-sdk-path` (spike-170, judge-15) into
cache/launcher/<source sha>/launcher; two builds differ, so it is copied, never rebuilt per game.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from gameport import download, filetree, layout, pins, runtime_gates
from gameport import state as state_mod
from gameport.errors import REPO_DIR, GameportError
from gameport.log import redact, utc_iso
from gameport.steps import Step, run_steps


@dataclass(frozen=True)
class Program:
    name: str
    sources: tuple[str, ...]
    libs: tuple[str, ...]


PROGRAMS = (
    Program("gp-d3d11-smoke", ("d3d11_smoke.c", "common.c"), ("-ld3d11", "-ldxgi")),
    Program("gp-d3d12-smoke", ("d3d12_smoke.c", "common.c"), ("-ld3d12", "-ldxgi")),
    Program("gp-mf-smoke", ("mf_smoke.c",), ("-lmfplat", "-lmfuuid", "-lole32")),
    Program("gp-winlist", ("winlist.c",), ()),
)
NAMES = tuple(program.name for program in PROGRAMS)
CFLAGS = ("-O2", "-Wall", "-Wextra", "-Werror")
LAUNCHER_FLAGS = ("-mmacosx-version-min=15.0", "-arch", "arm64")
TESTPROGS = os.path.join(REPO_DIR, "testprogs")
LAUNCHER_SOURCE = os.path.join(REPO_DIR, "launcher", "launcher.c")
TAR = "/usr/bin/tar"
XCRUN = "/usr/bin/xcrun"
BUILD_JSON = "build.json"
OP_ID = "helpers"
KEY_DIGITS = 16
# llvm-mingw 20261104 measured 772 MB once extracted (spike-136), 20261117 about 785 MB (devtools-48).
TOOLCHAIN_BYTES = 800 * 1024**2
EXTRACT_TIMEOUT = 1800.0
COMPILE_TIMEOUT = 600.0
MANIFEST_HELPERS = "helpers"
MANIFEST_LAUNCHER = "launcher-binary"


def _sha256(parts: list[bytes]) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big") + part)
    return digest.hexdigest()


def source_sha256(testprogs: str = TESTPROGS) -> str:
    """Every testprogs/ source plus the build recipe (flags, per-program sources and libraries)."""
    names = sorted({name for program in PROGRAMS for name in program.sources} | {"common.h"})
    parts = [json.dumps([CFLAGS, [(p.name, p.sources, p.libs) for p in PROGRAMS]]).encode()]
    for name in names:
        with open(os.path.join(testprogs, name), "rb") as handle:
            parts += [name.encode(), handle.read()]
    return _sha256(parts)


def launcher_source_sha256(source: str = LAUNCHER_SOURCE) -> str:
    with open(source, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def toolchain_row(pins_doc: dict[str, Any] | None = None) -> dict[str, Any]:
    return pins.artifact("llvm_mingw", pins_doc)


def build_key(row: dict[str, Any] | None = None) -> str:
    """<toolchain sha>-<source sha> (DESIGN 4.2), each shortened to 16 hex digits."""
    row = row or toolchain_row()
    return f"{row['sha256'][:KEY_DIGITS]}-{source_sha256()[:KEY_DIGITS]}"


def exe_path(folder: str, name: str) -> str:
    return os.path.join(folder, f"{name}.exe")


def is_build(folder: str) -> bool:
    return os.path.isfile(os.path.join(folder, BUILD_JSON)) and all(
        os.path.isfile(exe_path(folder, name)) for name in NAMES
    )


def helper_path(root: str, name: str, *, any_build: bool = False) -> str | None:
    """The built exe for one test program (gp-d3d11-smoke, gp-d3d12-smoke, gp-mf-smoke, gp-winlist) under
    helpers/<key>/, or None. any_build=True also accepts an older build (another toolchain or sources)."""
    if name not in NAMES:
        raise ValueError(f"unknown test program {name!r}; known: {', '.join(NAMES)}")
    current = layout.helpers_dir(root, build_key())
    if is_build(current):
        return exe_path(current, name)
    if not any_build:
        return None
    parent = os.path.dirname(current)
    names = sorted(os.listdir(parent)) if os.path.isdir(parent) else []
    folders = [os.path.join(parent, n) for n in names if not n.startswith(".")]
    builds = sorted((f for f in folders if is_build(f)), key=os.path.getmtime, reverse=True)
    return exe_path(builds[0], name) if builds else None


def launcher_path(root: str) -> str:
    return layout.launcher_cache(root, launcher_source_sha256())


def toolchain_dir(root: str, row: dict[str, Any]) -> str:
    """<root>/cache/llvm-mingw/<version>/ (beside cache/downloads), holding the archive's top folder."""
    return os.path.join(os.path.dirname(layout.downloads_dir(root)), "llvm-mingw", str(row["version"]))


def offline_dirs(ctx: Any) -> list[str] | None:
    """The folder of this run's `setup --offline DIR` (~ expanded, from the folder setup ran in). Every pinned
    archive of the run, the runtime's and llvm-mingw's, then comes from the download cache or there and never
    over the network (download.fetch), whichever step needs it. None for a run without --offline."""
    folder = getattr(getattr(ctx, "args", None), "offline", None)
    if not folder:
        return None
    return [os.path.abspath(os.path.join(ctx.cwd, state_mod.expand_home(folder, ctx.home)))]


def _failed(name: str, message: str, result: Any = None, **data: Any) -> GameportError:
    evidence = result.evidence(12) if result is not None else None
    next_step = {"command": "gameport selftest all --keep-bottle"} if name == "SELFTEST_FAILED" else None
    return GameportError(name, message, evidence=evidence, next_step=next_step, data=data or None)


class Build:
    """One helpers build: toolchain, the four programs, the toolchain's removal and the launcher binary."""

    def __init__(self, ctx: Any, *, keep_toolchain: bool = False, pins_doc: dict[str, Any] | None = None):
        self.ctx, self.host, self.root = ctx, ctx.host, ctx.state.root
        self.row = toolchain_row(pins_doc)
        self.key = build_key(self.row)
        self.final = layout.helpers_dir(self.root, self.key)
        self.stage = os.path.join(layout.tmp_dir(self.root), f"helpers-{self.key}")
        self.toolchain = toolchain_dir(self.root, self.row)
        self.compiler = os.path.join(self.toolchain, self.row["top_dir"], self.row["compiler"])
        self.keep = keep_toolchain
        self.launcher = launcher_path(self.root)
        self.offline_dirs = offline_dirs(ctx)

    def built(self) -> bool:
        return is_build(self.final)

    def toolchain_ready(self) -> bool:
        return os.path.isfile(self.compiler)

    def launcher_ready(self) -> bool:
        return os.path.isfile(self.launcher)

    def fetch_toolchain(self) -> None:
        progress = bool(getattr(self.ctx, "interactive", False)) and not getattr(self.ctx, "json", False)
        label = f"llvm-mingw {self.row['version']}"
        archive = download.fetch(
            self.host, self.root, self.row, offline_dirs=self.offline_dirs, progress=progress, label=label
        )
        tmp = self.host.makedirs(layout.tmp_dir(self.root))
        stage = os.path.join(tmp, f"llvm-mingw-{self.row['version']}")
        self.host.remove(stage)
        need = max(pins.extracted_bytes(self.row), TOOLCHAIN_BYTES)
        download.require_space(self.host, tmp, need, "extracting llvm-mingw")
        self.host.makedirs(stage)
        try:
            argv = [TAR, "-x", "-f", archive, "-C", stage]
            result = self.host.run(argv, self.host.system_env(), writes=[stage], timeout=EXTRACT_TIMEOUT)
            if not result.ok:
                if download.is_no_space(result.stderr):
                    raise download.disk_full(self.host, tmp, "extracting llvm-mingw", result.evidence())
                raise _failed(
                    "SELFTEST_FAILED", "tar could not extract the verified llvm-mingw archive", result
                )
            if not os.path.isfile(os.path.join(stage, self.row["top_dir"], self.row["compiler"])):
                raise _failed("SELFTEST_FAILED", f"the llvm-mingw archive has no {self.row['compiler']}")
            self.host.makedirs(os.path.dirname(self.toolchain))
            self.host.remove(self.toolchain)
            self.host.rename(stage, self.toolchain)
        except BaseException:
            self.host.remove(stage)
            raise

    def _compile(self, program: Program, out: str) -> dict[str, Any]:
        sources = [os.path.join(TESTPROGS, name) for name in program.sources]
        argv = [self.compiler, *CFLAGS, "-o", out, *sources, *program.libs]
        result = self.host.run(argv, self.host.system_env(), writes=[out], timeout=COMPILE_TIMEOUT)
        if not result.ok or not os.path.isfile(out):
            raise _failed("SELFTEST_FAILED", f"{program.name} did not build", result, program=program.name)
        return {
            "sha256": filetree.sha256_file(out),
            "size": os.path.getsize(out),
            "sources": list(program.sources),
            "libs": list(program.libs),
        }

    def build_programs(self) -> None:
        if not self.toolchain_ready():
            raise _failed("SELFTEST_FAILED", "llvm-mingw is not extracted, so nothing can be built")
        self.host.remove(self.stage)
        self.host.makedirs(self.stage)
        try:
            built = {p.name: self._compile(p, exe_path(self.stage, p.name)) for p in PROGRAMS}
            record = {
                "schema": 1,
                "key": self.key,
                "toolchain": {k: self.row[k] for k in ("version", "sha256")},
                "sources_sha256": source_sha256(),
                "flags": list(CFLAGS),
                "programs": built,
                "built": utc_iso(),
            }
            self.host.write_json(os.path.join(self.stage, BUILD_JSON), record)
            filetree.publish(self.host, self.stage, self.final)
        except BaseException:
            self.host.remove(self.stage)
            raise
        self.ctx.state.manifest().add_entry(
            {
                "id": MANIFEST_HELPERS,
                "kind": "dir",
                "owned": True,
                "path": os.path.dirname(self.final),
                "key": self.key,
            }
        )

    def prune(self) -> None:
        self.host.remove(self.toolchain)

    def toolchain_gone(self) -> bool:
        return self.keep or not os.path.lexists(self.toolchain)

    def build_launcher(self) -> str:
        clang = runtime_gates.clt_tool(self.host, "clang")
        sdk = self.host.run(
            [XCRUN, "--sdk", "macosx", "--show-sdk-path"], self.host.system_env(), mutates=False, timeout=120
        )
        sysroot = sdk.stdout.strip()
        if not sdk.ok or not sysroot.startswith("/"):
            raise _failed("LAUNCHER_FAILED", "xcrun found no macOS SDK for the launcher binary", sdk)
        self.host.makedirs(os.path.dirname(self.launcher))
        partial = self.launcher + ".partial"
        self.host.remove(partial)
        argv = [clang, *CFLAGS, *LAUNCHER_FLAGS, "-isysroot", sysroot, "-framework", "CoreFoundation"]
        argv += ["-o", partial, LAUNCHER_SOURCE]
        result = self.host.run(argv, self.host.system_env(), writes=[partial], timeout=COMPILE_TIMEOUT)
        if not result.ok or not os.path.isfile(partial):
            self.host.remove(partial)
            raise _failed("LAUNCHER_FAILED", "clang could not build the launcher binary", result)
        self.host.rename(partial, self.launcher, overwrite=True)
        self.ctx.state.manifest().add_entry(
            {
                "id": MANIFEST_LAUNCHER,
                "kind": "file",
                "owned": True,
                "path": self.launcher,
                "source_sha256": launcher_source_sha256(),
            }
        )
        return self.launcher

    def steps(self) -> list[Step]:
        shown = redact(self.final, self.host.home)
        toolchain = f"llvm-mingw {self.row['version']}"
        if self.offline_dirs is None:
            source = f"download {toolchain}"
        else:
            source = f"take {toolchain} from the download cache or the --offline folder"
        return [
            Step(
                name="helpers-toolchain",
                plan=f"{source} (sha256-checked) and extract it",
                apply=self.fetch_toolchain,
                probe=lambda: self.built() or self.toolchain_ready(),
                verify=lambda: self.built() or self.toolchain_ready(),
                error="SELFTEST_FAILED",
            ),
            Step(
                name="helpers-build",
                plan=f"build {', '.join(NAMES)} with -O2 -Wall -Wextra -Werror into {shown}",
                apply=self.build_programs,
                probe=self.built,
                verify=self.built,
                error="SELFTEST_FAILED",
            ),
            Step(
                name="helpers-prune",
                plan="delete the extracted llvm-mingw (about 785 MB); --keep-toolchain keeps it",
                apply=self.prune,
                probe=self.toolchain_gone,
                verify=self.toolchain_gone,
            ),
            Step(
                name="launcher-binary",
                plan="build the launcher binary once with the Command Line Tools' clang",
                apply=self.build_launcher,
                probe=self.launcher_ready,
                verify=self.launcher_ready,
                error="LAUNCHER_FAILED",
            ),
        ]

    def describe(self) -> dict[str, Any]:
        programs = {n: exe_path(self.final, n) for n in NAMES if os.path.isfile(exe_path(self.final, n))}
        return {
            "helpers": self.final,
            "key": self.key,
            "programs": programs,
            "launcher": self.launcher if self.launcher_ready() else None,
            "toolchain": {
                "version": self.row["version"],
                "kept": self.toolchain_ready(),
                "path": self.toolchain,
            },
        }


@contextlib.contextmanager
def build_lock(ctx: Any) -> Iterator[None]:
    """state/locks/helpers.lock, apart from the global lock that setup may already hold in this process."""
    path = os.path.join(layout.state_dir(ctx.state.root), "locks", "helpers.lock")
    lock = ctx.host.try_lock(path, holder=json.dumps({"pid": os.getpid(), "command": "helpers"}))
    if lock is None:
        raise GameportError("LOCKED", "another gameport command is building the test programs")
    try:
        yield
    finally:
        lock.release()


def ensure_built(ctx: Any, *, keep_toolchain: bool = False, mode: str = "apply") -> dict[str, Any]:
    """The four test programs and the launcher binary, built when missing (journaled steps; a rerun is a
    no-op). mode "dry_run" lists the plans and "check" raises PENDING (3) when something would run."""
    build = Build(ctx, keep_toolchain=keep_toolchain)
    with build_lock(ctx):
        summary = run_steps(ctx, OP_ID, build.steps(), mode)
    return {**summary, **build.describe()}


def launcher_binary(ctx: Any) -> str:
    """The launcher binary's path (cache/launcher/<sha>/launcher), built first when it is missing."""
    build = Build(ctx)
    if build.launcher_ready():
        return build.launcher
    with build_lock(ctx):
        return build.launcher if build.launcher_ready() else build.build_launcher()
