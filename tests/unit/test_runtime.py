"""Runtime install, gates and verification on synthetic archives built at test time (no network, no Wine).

GPHost here is the FakeHost used by every test of the runtime, engine and GPTK modules: it emulates the
base-OS tools of this area on real temporary folders. Outputs it returns were captured on the target Mac or
are quoted in docs/research/FACTS.md (nm: captured from runtime-v4.8.3's winemac.so; df: test_state's capture;
codesign and Gatekeeper texts: gptk-23, plat-26).
"""

from __future__ import annotations

import errno
import io
import json
import os
import plistlib
import shutil
import signal
import stat
import struct
import tarfile
import types
import unittest
from unittest import mock

from tests.support.fakehost import FakeHost
from tests.support.pebuilder import build_pe
from tests.support.tmproots import make_dir, make_roots

from gameport import download, engine, filetree, layout, pins, runtime, runtime_check, runtime_gates, steps
from gameport import state as state_mod
from gameport.errors import REPO_DIR, GameportError
from gameport.state import State
from gameport.ui import UI

DF_OUTPUT = (
    "Filesystem   512-blocks      Used  Available Capacity  Mounted on\n"
    "/dev/disk3s5 1942597960 418000120 1468366456    23%    /System/Volumes/Data\n"
)
NM_WINEMAC = (
    "00000000000587a0 S ___wine_unix_call_funcs\n"
    "00000000000587b0 S ___wine_unix_call_wow64_funcs\n"
    "0000000000060500 D _macdrv_functions\n"
)
NM_NO_MACDRV = "00000000000587a0 S ___wine_unix_call_funcs\n"
LICENSE_TEXT = "SOFTWARE LICENSE AGREEMENT FOR GAME PORTING TOOLKIT\n... EA18380 8/17/2023\n"
UNSIGNED = "code object is not signed at all"
REQUIREMENT_FAILED = "test-requirement: code failed to satisfy specified code requirement(s)"
DISPATCHER = "__wine_unix_call_dispatcher"
MACHO_X86_64 = b"\xcf\xfa\xed\xfe" + struct.pack("<iII", 0x01000007, 3, 6) + bytes(64)
MACHO_ARM64 = b"\xcf\xfa\xed\xfe" + struct.pack("<iII", 0x0100000C, 0, 6) + bytes(64)
RUNTIME_ID = "testcx-1.0"
CURL, TAR, DITTO, CHMOD = download.CURL, runtime.TAR, engine.DITTO, engine.CHMOD
WINE_VERSION = "wine-11.19"


def fake_exports(data: bytes) -> set[str]:
    """Stands in for gameport.pe.export_names: synthetic PE files carry their export names as ASCII."""
    return {n for n in (DISPATCHER, "__wine_unix_call", "NtClose") if n.encode() in data}


def diskutil_info() -> str:
    info = {
        "FilesystemType": "apfs",
        "FilesystemName": "APFS",
        "MountPoint": "/System/Volumes/Data",
        "Internal": True,
        "WritableVolume": True,
        "DeviceNode": "/dev/disk3s5",
    }
    return plistlib.dumps(info).decode()


class GPHost(FakeHost):
    """A FakeHost that also emulates tar, ditto, chmod, curl, codesign, Gatekeeper, textutil, nm, df,
    diskutil and hdiutil on real folders. A scenario whose argv prefix matches always wins."""

    def __init__(self, scenarios: list | None = None, *, dev_dir: str = "", **kwargs) -> None:
        super().__init__(scenarios, **kwargs)
        self.dev_dir = dev_dir
        self.images: dict[str, str] = {}
        self.mounted: set[str] = set()
        self.served: dict[str, bytes] = {}
        self.curl_failures: list[tuple[int, int]] = []
        self.quarantine_copies = False
        self.interrupt_tool = ""
        self.handlers = {
            TAR: self._tar,
            DITTO: self._ditto,
            CHMOD: self._chmod,
            CURL: self._curl,
            runtime_gates.XCODE_SELECT: self._xcode_select,
            "/usr/bin/codesign": self._ok,
            "/usr/sbin/spctl": self._gatekeeper,
            "/usr/bin/textutil": self._textutil,
            state_mod.DF: lambda argv: (0, DF_OUTPUT.encode(), b"", False),
            "/usr/sbin/diskutil": self._diskutil,
            "/usr/bin/hdiutil": self._hdiutil,
        }

    def is_mounted(self, path: str) -> bool:
        return os.path.abspath(path) in self.mounted

    def _scenario_for(self, argv: list[str]) -> bool:
        return any(
            s["times"] != 0 and argv[: len(s["argv_prefix"])] == s["argv_prefix"] for s in self.scenarios
        )

    def _spawn(self, argv, env, cwd, timeout, stdin, stream_stderr):  # type: ignore[override]
        tool = argv[0]
        handler = self.handlers.get(tool)
        if handler is None and tool.endswith("/usr/bin/nm"):
            handler = self._nm
        elif handler is None and tool.endswith("/wine/bin/wine") and argv[1:] == ["--version"]:
            handler = lambda argv: (0, f"{WINE_VERSION}\n".encode(), b"", False)  # noqa: E731
        elif handler is None and tool == "/usr/bin/xattr" and argv[1:3] == ["-r", "-s"] and len(argv) == 4:
            handler = self._xattr_listing
        elif handler is None and tool == "/usr/bin/xattr" and argv[1:4] == ["-d", "-r", "-s"]:
            handler = self._xattr_remove_tree
        if handler is None or self._scenario_for(argv):
            return super()._spawn(argv, env, cwd, timeout, stdin, stream_stderr)
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        result = handler(argv)
        if self.interrupt_tool and tool == self.interrupt_tool:
            os.kill(os.getpid(), signal.SIGINT)
        return result

    @staticmethod
    def _ok(argv):
        return 0, b"", b"", False

    def _tar(self, argv):
        archive, dest = argv[argv.index("-f") + 1], argv[argv.index("-C") + 1]
        with tarfile.open(archive) as handle:
            handle.extractall(dest)
        return 0, b"", b"", False

    def _mark(self, path: str) -> None:
        if self.quarantine_copies:
            self.xattrs.setdefault(path, {})[filetree.QUARANTINE] = "0083;6afddf3c;;"

    def _ditto(self, argv):
        src, dst = argv[1], argv[2]
        if not src.endswith("/"):
            shutil.copyfile(src, dst)
            self._mark(dst)
            return 0, b"", b"", False
        for dirpath, dirnames, filenames in os.walk(src):
            rel = os.path.relpath(dirpath, src)
            target = os.path.normpath(os.path.join(dst, rel))
            os.makedirs(target, exist_ok=True)
            self._mark(target)
            for name in dirnames + filenames:
                source, dest = os.path.join(dirpath, name), os.path.join(target, name)
                if os.path.islink(source) or not os.path.isdir(source):
                    if os.path.lexists(dest) and not os.path.isdir(dest):
                        os.chmod(target, os.stat(target).st_mode | stat.S_IWUSR)
                        os.unlink(dest)
                    if os.path.islink(source):
                        os.symlink(os.readlink(source), dest)
                    else:
                        shutil.copyfile(source, dest)
                    self._mark(dest)
            dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        return 0, b"", b"", False

    @staticmethod
    def _chmod(argv):
        top = argv[-1]
        for dirpath, dirnames, filenames in os.walk(top):
            for name in [*dirnames, *filenames]:
                path = os.path.join(dirpath, name)
                if not os.path.islink(path):
                    os.chmod(path, os.lstat(path).st_mode | stat.S_IWUSR)
        os.chmod(top, os.lstat(top).st_mode | stat.S_IWUSR)
        return 0, b"", b"", False

    def _curl(self, argv):
        assert argv[-5:-2] == ["-C", "-", "-o"], argv
        part, url = argv[-2], argv[-1]
        data = self.served[url]
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if self.curl_failures:
            rc, upto = self.curl_failures.pop(0)
            with open(part, "ab") as handle:
                handle.write(data[have:upto])
            return rc, b"", f"curl: ({rc}) the transfer stopped".encode(), False
        with open(part, "ab") as handle:
            handle.write(data[have:])
        return 0, b"", b"", False

    def _xcode_select(self, argv):
        return (
            (0, f"{self.dev_dir}\n".encode(), b"", False)
            if self.dev_dir
            else (2, b"", b"no developer tools", False)
        )

    def _nm(self, argv):
        with open(argv[-1], "rb") as handle:
            text = NM_WINEMAC if b"_macdrv_functions" in handle.read() else NM_NO_MACDRV
        return 0, text.encode(), b"", False

    @staticmethod
    def _gatekeeper(argv):
        return 0, b"", f"{argv[-1]}: accepted\nsource=Apple System\n".encode(), False

    @staticmethod
    def _textutil(argv):
        return 0, LICENSE_TEXT.encode(), b"", False

    def _xattr_listing(self, argv):
        top = argv[-1]
        lines = [
            f"{path}: {name}"
            for path, names in sorted(self.xattrs.items())
            for name in sorted(names)
            if (path == top or path.startswith(top.rstrip("/") + "/")) and os.path.lexists(path)
        ]
        return 0, "".join(line + "\n" for line in lines).encode(), b"", False

    def _xattr_remove_tree(self, argv):
        name, top = argv[-2], argv[-1]
        for path, names in self.xattrs.items():
            if path == top or path.startswith(top.rstrip("/") + "/"):
                names.pop(name, None)
        return 0, b"", b"", False

    def _attach(self, image: str, point: str):
        volume = self.images.get(image)
        if volume is None:
            return 1, b"", b"", False
        os.makedirs(point, exist_ok=True)
        for name in os.listdir(volume):
            source, dest = os.path.join(volume, name), os.path.join(point, name)
            if os.path.isdir(source) and not os.path.islink(source):
                shutil.copytree(source, dest, symlinks=True)
            else:
                shutil.copy2(source, dest)
        self.mounted.add(os.path.abspath(point))
        return 0, b"", b"", False

    def _detach(self, point: str):
        point = os.path.abspath(point)
        if point in self.mounted:
            self.mounted.discard(point)
            shutil.rmtree(point)
        return 0, b"", b"", False

    def _diskutil(self, argv):
        if argv[1:3] == ["image", "attach"]:
            return self._attach(argv[-1], argv[argv.index("--mountPoint") + 1])
        if argv[1] == "eject":
            return self._detach(argv[-1])
        if argv[1:3] == ["info", "-plist"]:
            return 0, diskutil_info().encode(), b"", False
        raise AssertionError(f"GPHost: unexpected diskutil form {argv!r}")

    def _hdiutil(self, argv):
        if argv[1] == "attach":
            return self._attach(argv[-1], argv[argv.index("-mountpoint") + 1])
        if argv[1] == "detach":
            return self._detach(argv[-1])
        raise AssertionError(f"GPHost: unexpected hdiutil form {argv!r}")


def write(path: str, data: bytes) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def runtime_files(
    *, dispatcher: bool = True, macdrv: bool = True, media: bool = True, arch: bytes = MACHO_X86_64
):
    exports = [DISPATCHER, "__wine_unix_call", "NtClose"] if dispatcher else ["__wine_unix_call", "NtClose"]
    files = {
        "Wine/bin/wineserver": arch,
        "Wine/lib/wine/x86_64-unix/wine": arch,
        "Wine/lib/wine/x86_64-unix/ntdll.so": arch,
        "Wine/lib/wine/x86_64-unix/winemac.so": arch + (b"_macdrv_functions" if macdrv else b""),
        "Wine/lib/wine/x86_64-windows/ntdll.dll": build_pe(dll=True, exports=exports, dll_name="ntdll.dll"),
        "Wine/lib/wine/x86_64-windows/d3d11.dll": build_pe(dll=True, exports=["D3D11CreateDevice"]),
        "Wine/lib/external/README": b"the GPTK payload goes here\n",
        "Wine/share/wine/mono/wine-mono-11.3.0/README": b"mono\n",
        "Wine/share/wine/gecko/wine-gecko-2.47.4-x86_64/README": b"gecko\n",
        "DXVK/x64/d3d11.dll": build_pe(dll=True, exports=["D3D11CreateDevice"]),
        "DXVK/x64/d3d10core.dll": build_pe(dll=True, exports=["D3D10CoreCreateDevice"]),
        "DXMT/x64/d3d11.dll": build_pe(dll=True, exports=["D3D11CreateDevice"]),
    }
    if media:
        files["Wine/lib/gstreamer-1.0/libgstisomp4.dylib"] = arch
        files["Wine/lib/gstreamer-1.0/libgstlibav.dylib"] = arch
    return files


def build_archive(base: str, *, runtime_id: str = RUNTIME_ID, gptk_capable: bool = True, **options) -> tuple:
    """A Libraries.tar.gz shaped like runtime-v4.8.3's (spike-30) and its pin row."""
    tree = os.path.join(base, "tree")
    for rel, data in runtime_files(**options).items():
        write(os.path.join(tree, "Libraries", rel), data)
    os.symlink("../lib/wine/x86_64-unix/wine", os.path.join(tree, "Libraries", "Wine", "bin", "wine"))
    plist = {
        "gptkCapable": gptk_capable,
        "dxvkVersion": "1.10.3",
        "version": {"major": 4, "minor": 8, "patch": 3},
    }
    write(os.path.join(tree, "Libraries", "WhiskyWineVersion.plist"), plistlib.dumps(plist))
    archive = os.path.join(base, "Libraries.tar.gz")
    with tarfile.open(archive, "w:gz") as handle:
        handle.add(os.path.join(tree, "Libraries"), arcname="Libraries")
    shutil.rmtree(tree)
    real = pins.default_runtime()
    row = {
        **{k: real[k] for k in ("layout", "version_plist", "gates", "lgpl_sources", "immutable_release")},
        "id": runtime_id,
        "default": True,
        "wine_version": WINE_VERSION,
        "release": "tester/testcx@1.0",
        "urls": [
            "https://downloads.example.com/one/Libraries.tar.gz",
            "https://mirror.example.com/two/Libraries.tar.gz",
        ],
        "size": os.path.getsize(archive),
        "sha256": filetree.sha256_file(archive),
        "extracted_bytes": 4 * os.path.getsize(archive),
        "verified": [],
    }
    return archive, row


def pins_doc(*rows: dict) -> dict:
    real = pins.load()
    doc = {
        "schema": 1,
        "homebrew": real["homebrew"],
        "llvm_mingw": real["llvm_mingw"],
        "media": real["media"],
        "runtimes": list(rows),
    }
    assert pins.validate(doc) == [], pins.validate(doc)
    return doc


def make_ctx(host: FakeHost, r, *, interactive: bool = False, stdin: str = "", json_mode: bool = True):
    state = State(r.root, host, home=r.home)
    state.ensure_layout()
    ui = UI(
        json_mode=json_mode,
        interactive=interactive,
        stdin=io.StringIO(stdin),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    return types.SimpleNamespace(
        host=host,
        state=state,
        ui=ui,
        root=r.root,
        home=r.home,
        cwd=r.home,
        interactive=interactive,
        json=json_mode,
        command="test",
        repo=REPO_DIR,
        environ={},
        log=None,
    )


class RuntimeCase(unittest.TestCase):
    """A root, a fake developer folder with nm, and a synthetic pinned runtime archive served by curl."""

    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.dev = make_dir(self, "clt")
        write(os.path.join(self.dev, "usr", "bin", "nm"), b"")
        self.host = GPHost(root=self.r.root, home=self.r.home, dev_dir=self.dev)
        self.ctx = make_ctx(self.host, self.r)
        patcher = mock.patch.object(runtime_gates, "pe_export_names", fake_exports)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_runtime(self, runtime_id: str = RUNTIME_ID, **options) -> dict:
        archive, row = build_archive(make_dir(self, "arch"), runtime_id=runtime_id, **options)
        with open(archive, "rb") as handle:
            data = handle.read()
        for url in row["urls"]:
            self.host.served[url] = data
        self.doc = pins_doc(row)
        return row

    def install(self, runtime_id: str = RUNTIME_ID, **kwargs) -> dict:
        return runtime.install(self.ctx, runtime_id, pins_doc=self.doc, **kwargs)

    def expect(self, name: str, func, *args, **kwargs) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            func(*args, **kwargs)
        self.assertEqual(caught.exception.name, name, caught.exception.message)
        return caught.exception

    def tool_calls(self, tool: str) -> list[list[str]]:
        return [argv for argv in self.host.commands() if argv[0] == tool]


class InstallTest(RuntimeCase):
    def test_install_normalises_checks_and_publishes_read_only(self) -> None:
        row = self.add_runtime()
        result = self.install()
        top = layout.runtime_dir(self.r.root, RUNTIME_ID)
        self.assertEqual(sorted(os.listdir(top)), ["dxmt", "dxvk", "engine.json", "files.json", "wine"])
        self.assertTrue(os.path.islink(os.path.join(top, "wine", "bin", "wine")))
        record = runtime.read_files(self.r.root, RUNTIME_ID)
        self.assertEqual(record["archive"]["sha256"], row["sha256"])
        self.assertEqual(record["version_plist"]["gptkCapable"], True)
        self.assertIn("wine/lib/wine/x86_64-windows/ntdll.dll", record["files"])
        self.assertFalse(checks_writable(top))
        self.assertEqual([s["status"] for s in result["steps"]], ["done", "done", "done"])
        tar = self.tool_calls(TAR)[0]
        self.assertEqual(tar[:3], [TAR, "-x", "-f"])
        self.assertEqual(tar[3], download.cached_path(self.r.root, row["sha256"]))
        self.assertTrue(os.path.islink(layout.engine_dir(self.r.root, f"{RUNTIME_ID}+none")))
        self.assertEqual(engine.selftest_status(self.r.root, f"{RUNTIME_ID}+none"), "unproven")
        entry = self.ctx.state.manifest().find(f"runtime:{RUNTIME_ID}")
        self.assertEqual((entry["path"], entry["owned"]), (f"runtimes/{RUNTIME_ID}", True))
        self.assertFalse(os.path.exists(runtime.staging_dir(self.r.root, RUNTIME_ID)))
        curl = self.tool_calls(CURL)[0]
        self.assertEqual(curl[: len(download.CURL_FLAGS) + 1], [CURL, *download.CURL_FLAGS])

    def test_rerun_is_a_no_op(self) -> None:
        self.add_runtime()
        self.install()
        calls = len(self.host.calls)
        result = self.install()
        self.assertEqual([s["status"] for s in result["steps"]], ["skipped", "skipped", "skipped"])
        self.assertEqual(self.host.commands()[calls:], [])

    def test_check_and_dry_run_change_nothing(self) -> None:
        self.add_runtime()
        with self.assertRaises(GameportError) as caught:
            self.install(mode="check")
        self.assertEqual((caught.exception.name, caught.exception.code), ("PENDING", 3))
        plan = self.install(mode="dry_run")
        self.assertEqual(plan["pending"], ["download", "install", "none-engine"])
        self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))
        self.assertEqual(self.tool_calls(CURL), [])

    def test_unpinned_id(self) -> None:
        self.add_runtime()
        err = self.expect("UNPINNED_ARTIFACT", self.install, "some-other-runtime")
        self.assertEqual(err.code, 57)
        self.assertEqual([c["value"] for c in err.choices], [RUNTIME_ID])

    def test_gates(self) -> None:
        for options, gate in (
            ({"dispatcher": False}, "ntdll_exports"),
            ({"macdrv": False}, "winemac_exports"),
            ({"media": False}, "gstreamer_media"),
            ({"gptk_capable": False}, "plist_gptkCapable"),
            ({"arch": MACHO_ARM64}, "arch"),
        ):
            with self.subTest(gate=gate):
                self.add_runtime(**options)
                err = self.expect("RUNTIME_INCOMPATIBLE", self.install)
                self.assertEqual(err.code, 56)
                self.assertIn(gate, err.message)
                self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))
                self.assertFalse(os.path.exists(runtime.staging_dir(self.r.root, RUNTIME_ID)))

    def test_missing_command_line_tools(self) -> None:
        self.add_runtime()
        self.host.dev_dir = ""
        self.assertEqual(self.expect("CLT_UNAVAILABLE", self.install).code, 42)

    def test_links_must_stay_inside(self) -> None:
        tree = {
            "wine/lib/escape": {"type": "link", "target": "../../../../etc"},
            "wine/bin/wine": {"type": "link", "target": "../lib/wine/x86_64-unix/wine"},
            "wine/lib/abs": {"type": "link", "target": "/usr/lib"},
        }
        self.assertEqual(
            filetree.escaping_links(tree),
            ["wine/lib/escape -> ../../../../etc", "wine/lib/abs -> /usr/lib"],
        )

    def test_quarantine_on_extracted_files_is_cleared_after_the_checks(self) -> None:
        self.add_runtime()
        real_tar = self.host._tar

        def quarantined_tar(argv):
            staged = os.path.join(runtime.staging_dir(self.r.root, RUNTIME_ID), "runtime", "wine", "bin")
            self.host.xattrs[os.path.join(staged, "wineserver")] = {filetree.QUARANTINE: "0083;0;Safari;"}
            return real_tar(argv)

        self.host.handlers[TAR] = quarantined_tar
        self.install()
        removals = [a for a in self.host.commands() if a[:2] == ["/usr/bin/xattr", "-d"]]
        self.assertEqual(removals[0][2:5], ["-r", "-s", filetree.QUARANTINE])

    def test_disk_precheck(self) -> None:
        row = self.add_runtime()
        download.fetch(self.host, self.r.root, row)
        with mock.patch.object(self.host, "free_bytes", return_value=1024):
            err = self.expect("DISK_SPACE", self.install)
        self.assertEqual(err.code, 44)
        self.assertEqual(self.tool_calls(TAR), [])
        self.assertFalse(os.path.exists(runtime.staging_dir(self.r.root, RUNTIME_ID)))
        self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))

    def test_enospc_during_extraction(self) -> None:
        self.add_runtime()
        self.host.add([TAR], rc=1, stderr=f"tar: Libraries/Wine/x: Write failed: {os.strerror(errno.ENOSPC)}")
        err = self.expect("DISK_SPACE", self.install)
        self.assertEqual((err.code, err.step), (44, "install"))
        self.assertFalse(os.path.exists(runtime.staging_dir(self.r.root, RUNTIME_ID)))
        self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))

    def test_interrupt_resume(self) -> None:
        self.add_runtime()
        self.host.interrupt_tool = TAR
        err = self.expect("INTERRUPTED", self.install)
        self.assertEqual((err.code, err.step), (130, "install"))
        self.assertFalse(os.path.exists(layout.runtime_dir(self.r.root, RUNTIME_ID)))
        stale = write(os.path.join(runtime.staging_dir(self.r.root, RUNTIME_ID), "archive", "junk"), b"x")
        self.host.interrupt_tool = ""
        result = self.install()
        self.assertEqual([s["status"] for s in result["steps"]], ["skipped", "done", "done"])
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(runtime.is_installed(self.r.root, self.doc["runtimes"][0]))
        events = steps.Journal(
            self.host, self.ctx.state.journal_dir(), f"runtime-install-{RUNTIME_ID}", "x"
        ).events()
        self.assertIn("interrupted", [e["event"] for e in events])

    def test_offline_install_never_touches_the_network(self) -> None:
        row = self.add_runtime()
        folder = make_dir(self, "offline")
        with open(os.path.join(folder, "Libraries.tar.gz"), "wb") as handle:
            handle.write(self.host.served[row["urls"][0]])
        self.install(offline_dirs=[folder])
        self.assertEqual(self.tool_calls(CURL), [])
        self.assertEqual(self.tool_calls(TAR)[0][3], os.path.join(folder, "Libraries.tar.gz"))


def checks_writable(top: str) -> list[str]:
    from gameport import checks

    return checks.writable_entries(top, layout.RUNTIME_PARTS)


class VerifyTest(RuntimeCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_runtime()
        self.install()
        self.top = layout.runtime_dir(self.r.root, RUNTIME_ID)

    def verify(self, **kwargs) -> dict:
        return runtime_check.verify(self.ctx, RUNTIME_ID, pins_doc=self.doc, **kwargs)

    def damage(self, rel: str, data: bytes = b"changed") -> str:
        path = os.path.join(self.top, rel)
        os.chmod(os.path.dirname(path), 0o755)
        os.chmod(path, 0o644)
        with open(path, "ab") as handle:
            handle.write(data)
        return path

    def test_clean_runtime_verifies(self) -> None:
        result = self.verify(deep=True, fix=False)
        self.assertEqual({c["id"]: c["status"] for c in result["checks"]}["wine-version"], "ok")
        self.assertTrue(all(c["status"] == "ok" for c in result["checks"]), result["checks"])

    def test_damage_is_copy_verify_failed_and_repair_reinstalls(self) -> None:
        self.damage("wine/bin/wineserver")
        err = self.expect("COPY_VERIFY_FAILED", self.verify, deep=False, fix=False)
        self.assertEqual(err.code, 89)
        self.assertIn("--repair", err.next_step_dict()["command"])
        result = self.verify(deep=False, fix=True)
        self.assertEqual(result["repaired"], ["re-extracted the pinned archive"])
        self.assertEqual(len(self.tool_calls(CURL)), 1, "the cached archive is reused")

    def test_quarantined_and_changed_is_blocked(self) -> None:
        path = self.damage("wine/bin/wineserver")
        self.host.xattrs[path] = {filetree.QUARANTINE: "0083;0;Safari;"}
        self.host.add(["/usr/sbin/spctl"], rc=3, stderr=f"{path}: rejected\nsource=no usable signature\n")
        err = self.expect("QUARANTINE_BLOCKED", self.verify, deep=True, fix=False)
        self.assertEqual(err.code, 53)
        self.assertTrue(any("rejected" in line for line in err.evidence), err.evidence)

    def test_quarantine_on_verified_files_is_a_warning_repair_clears(self) -> None:
        path = os.path.join(self.top, "wine", "bin", "wineserver")
        self.host.xattrs[path] = {filetree.QUARANTINE: "0083;0;Safari;"}
        statuses = {c["id"]: c["status"] for c in self.verify(deep=True, fix=False)["checks"]}
        self.assertEqual(statuses["quarantine"], "warn")
        result = self.verify(deep=False, fix=True)
        self.assertIn("removed quarantine from the verified runtime files", result["repaired"])
        self.assertNotIn(filetree.QUARANTINE, self.host.xattrs.get(path, {}))

    def test_wrong_wine_version(self) -> None:
        self.host.add([os.path.join(self.top, "wine", "bin", "wine"), "--version"], stdout="wine-9.0\n")
        self.assertEqual(self.expect("RUNTIME_INCOMPATIBLE", self.verify, deep=False, fix=False).code, 56)

    def test_a_pin_change_makes_it_unpinned(self) -> None:
        other = dict(self.doc["runtimes"][0], sha256="0" * 64)
        err = self.expect(
            "UNPINNED_ARTIFACT",
            runtime_check.verify,
            self.ctx,
            RUNTIME_ID,
            deep=False,
            fix=False,
            pins_doc=pins_doc(other),
        )
        self.assertEqual(err.code, 57)

    def test_not_installed(self) -> None:
        self.assertEqual(
            self.expect("NOT_FOUND", runtime_check.require_installed, self.r.root, "nope").code, 93
        )


class GateUnitTest(unittest.TestCase):
    def test_pe_export_names_uses_the_inspection_reader(self) -> None:
        seen = []
        module = types.ModuleType("gameport.pe")
        module.export_names = lambda data: seen.append(data) or [DISPATCHER, "NtClose"]  # type: ignore[attr-defined]
        with mock.patch.dict("sys.modules", {"gameport.pe": module}):
            self.assertEqual(runtime_gates.pe_export_names(b"MZdata"), {DISPATCHER, "NtClose"})
        self.assertEqual(seen, [b"MZdata"])

    def test_pe_machine(self) -> None:
        self.assertEqual(runtime_gates.pe_machine(build_pe(machine="amd64")), 0x8664)
        self.assertEqual(runtime_gates.pe_machine(build_pe(machine="i386")), 0x014C)
        self.assertIsNone(runtime_gates.pe_machine(b"not a pe file" * 10))

    def test_version_plist_and_layout_errors(self) -> None:
        base = make_dir(self, "rt")
        self.assertEqual(runtime_gates.read_version_plist(os.path.join(base, "missing.plist")), {})
        write(os.path.join(base, "bad.plist"), b"not a plist")
        self.assertEqual(runtime_gates.read_version_plist(os.path.join(base, "bad.plist")), {})
        self.assertEqual(json.loads(json.dumps(runtime_gates.Gate("x", True, "y").as_dict()))["ok"], True)
