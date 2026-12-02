"""GPTK discovery, licence, mount, verification, copy and quarantine order, on synthetic test-time images.

The fixture volume has Apple's 4.0b3 layout (gptk-12, gptk-13, spike-73 to spike-76) with synthetic bytes;
the disk image is a minimal UDIF file whose koly trailer points at a resource-fork plist holding LPic and
'RTF ' resources, as the real image does (spike-69, judge-13). Command texts: codesign rc 3 and rc 1 messages
captured on the target Mac; Gatekeeper's "source=no usable signature" from plat-26.
"""

from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
import plistlib
import signal
import struct
import unittest
from unittest import mock

from tests.support.pebuilder import build_pe
from tests.support.tmproots import make_dir, make_roots
from tests.unit import test_runtime
from tests.unit.gamekit import EXE, INSPECTION, TITLE
from tests.unit.test_runtime import (
    DITTO,
    LICENSE_TEXT,
    MACHO_ARM64,
    MACHO_X86_64,
    REQUIREMENT_FAILED,
    RUNTIME_ID,
    UNSIGNED,
    GPHost,
    make_ctx,
    write,
)

from gameport import (
    bottle,
    filetree,
    gptk,
    gptk_find,
    gptk_license,
    gptk_mount,
    gptk_store,
    gptk_verify,
    layout,
    recipe_check,
    recipe_new,
)
from gameport.errors import GameportError

CODESIGN = gptk_verify.CODESIGN
FRAMEWORK_REQ = "-R=" + gptk_verify.requirement("com.apple.D3DMetal")
DYLIB_REQ = "-R=" + gptk_verify.requirement("com.apple.libd3dshared")
DMG_NAME = "Evaluation_environment_for_Windows_games_4.0_beta_3.dmg"
RTF = b"{\\rtf1\\ansi SOFTWARE LICENSE AGREEMENT FOR GAME PORTING TOOLKIT}"
GID = "4.0b3-33039000000000-1"
SCOPE_2A_I = (
    '"install, internally use, and test the Apple Software for the sole purpose of developing, testing, or '
    'evaluating video games for use on Apple-branded products"'
)
IMPORTANT_NOTE = (
    '"You may only use this Apple Software in connection with non-copyrighted materials, materials in which '
    'you own the copyright, or materials you are authorized or legally permitted to use."'
)
LPIC_ENGLISH_AT_5002 = struct.pack(">HH", 2, 2) + struct.pack(">HHH", 3, 1, 0) + struct.pack(">HHH", 0, 2, 0)


def build_volume(
    base: str,
    *,
    version: str = "4.0b3",
    regular_bridge: str = "",
    framework_arch: bytes = MACHO_X86_64,
    license_rtf: bytes = RTF,
) -> str:
    """A folder shaped like the mounted evaluation-environment volume."""
    top = os.path.join(base, "volume")
    lib = os.path.join(top, "redist", "lib")
    for name, data in (
        ("License.rtf", license_rtf),
        ("Acknowledgements.rtf", b"{\\rtf1 notices}"),
        ("Read Me.rtf", b"{\\rtf1 read me}"),
    ):
        write(os.path.join(top, name), data)
    versions = os.path.join(lib, gptk_verify.FRAMEWORK, "Versions")
    write(os.path.join(versions, "A", "D3DMetal"), framework_arch + b"D3DM_MTL4\0D3DM_SUPPORT_DXR\0")
    write(os.path.join(versions, "A", "Resources", "libdxcompiler.dylib"), MACHO_X86_64)
    write(
        os.path.join(versions, "A", "Resources", "Info.plist"),
        plistlib.dumps(
            {
                "CFBundleIdentifier": "com.apple.D3DMetal",
                "CFBundleShortVersionString": version,
                "CFBundleVersion": version,
            }
        ),
    )
    write(
        os.path.join(versions, "A", "Resources", "version.plist"),
        plistlib.dumps(
            {"SourceVersion": "33039000000000", "BuildVersion": "1", "ProjectName": "D3DRendererMetal"}
        ),
    )
    os.symlink("A", os.path.join(versions, "Current"))
    os.symlink("Versions/Current/D3DMetal", os.path.join(lib, gptk_verify.FRAMEWORK, "D3DMetal"))
    os.symlink("Versions/Current/Resources", os.path.join(lib, gptk_verify.FRAMEWORK, "Resources"))
    write(os.path.join(lib, gptk_verify.DYLIB), MACHO_X86_64 + b"macdrv_functions")
    for name in gptk_verify.FORWARDERS:
        write(
            os.path.join(lib, gptk_verify.WINDOWS_DIR, f"{name}.dll"),
            build_pe(dll=True, exports=[f"{name}_entry"]),
        )
        bridge = os.path.join(lib, gptk_verify.UNIX_DIR, f"{name}.so")
        os.makedirs(os.path.dirname(bridge), exist_ok=True)
        if name == regular_bridge:
            write(bridge, MACHO_X86_64)
        else:
            os.symlink(gptk_verify.BRIDGE_TARGET, bridge)
    return top


def build_dmg(
    path: str, *, rtf: bytes | None = RTF, lpic: bytes = LPIC_ENGLISH_AT_5002, extra: dict | None = None
) -> str:
    """A minimal UDIF file: data fork, the XML plist, then the 512-byte koly trailer pointing at the plist."""
    fork: dict = {"LPic": [{"Attributes": "0x0000", "Data": lpic, "ID": "5000", "Name": ""}]}
    if rtf is not None:
        fork["RTF "] = [{"Attributes": "0x0000", "Data": rtf, "ID": "5002", "Name": "English SLA"}]
    fork.update(extra or {})
    xml = plistlib.dumps({"resource-fork": fork})
    data = b"\0" * 4096
    trailer = bytearray(512)
    trailer[0:4] = b"koly"
    struct.pack_into(">III", trailer, 4, 4, 512, 1)
    struct.pack_into(">QQ", trailer, 24, 0, len(data))
    struct.pack_into(">QQ", trailer, 216, len(data), len(xml))
    return write(path, data + xml + bytes(trailer))


def builds_for(lib: str, gid: str = GID) -> dict:
    return {
        "schema": 1,
        "builds": [
            {"id": gid, "license_sha256": hashlib.sha256(RTF).hexdigest(), "files": filetree.snapshot(lib)}
        ],
    }


class GptkCase(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = GPHost(root=self.r.root, home=self.r.home)
        self.ctx = make_ctx(self.host, self.r)
        self.volume = build_volume(self.r.outside)
        self.downloads = os.path.join(self.r.home, "Downloads")
        self.dmg = build_dmg(os.path.join(self.downloads, DMG_NAME))
        self.host.images[self.dmg] = self.volume
        self.builds = builds_for(os.path.join(self.volume, "redist", "lib"))
        for patcher in (
            mock.patch.object(gptk_mount, "is_mount", self.host.is_mounted),
            mock.patch.object(gptk_find, "VOLUMES", make_dir(self, "volumes")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_import(self, path: str | None = None, **kwargs) -> dict:
        kwargs.setdefault("accept_flag", True)
        kwargs.setdefault("use", False)
        return gptk.import_image(self.ctx, path or self.dmg, builds=self.builds, **kwargs)

    def expect(self, name: str, func, *args, **kwargs) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            func(*args, **kwargs)
        self.assertEqual(caught.exception.name, name, caught.exception.message)
        return caught.exception

    def assert_nothing_left(self) -> None:
        self.assertFalse(os.path.exists(layout.gptk_root(self.r.root)), "no gptk/ folder")
        self.assertFalse(os.path.exists(gptk.staging_dir(self.r.root)), "staging removed")
        self.assertEqual(self.host.mounted, set(), "image detached")

    def attaches(self) -> list[list[str]]:
        return [a for a in self.host.commands() if a[:3] == ["/usr/sbin/diskutil", "image", "attach"]]


class ImportTest(GptkCase):
    def test_import_from_a_dmg(self) -> None:
        result = self.run_import()
        self.assertEqual((result["gptk"], result["build_status"]), (GID, "known"))
        top = layout.gptk_dir(self.r.root, GID)
        self.assertEqual(sorted(os.listdir(top)), ["docs", "import.json", "redist"])
        self.assertEqual(sorted(os.listdir(os.path.join(top, "docs"))), sorted(gptk_verify.DOCS))
        record = gptk_store.read_import(self.r.root, GID)
        self.assertEqual(record["source"]["image_sha256"], filetree.sha256_file(self.dmg))
        self.assertEqual(record["license"]["via"], "flag")
        self.assertEqual(record["d3dm_names"], ["D3DM_MTL4", "D3DM_SUPPORT_DXR"])
        self.assertTrue(os.path.islink(os.path.join(top, "redist", "lib", gptk_verify.UNIX_DIR, "d3d12.so")))
        self.assertEqual(
            self.attaches()[0][3:8],
            [
                "--readOnly",
                "--mountOptions",
                "nobrowse",
                "--mountPoint",
                layout.mnt_dir(self.r.root, gptk.MOUNT_OP),
            ],
        )
        self.assertIsNone(self.host.calls[self.host.commands().index(self.attaches()[0])]["stdin"])
        self.assertIn(
            ["/usr/sbin/diskutil", "eject", layout.mnt_dir(self.r.root, gptk.MOUNT_OP)], self.host.commands()
        )
        self.assertEqual(self.host.mounted, set())
        self.assertFalse(os.path.exists(gptk.staging_dir(self.r.root)))
        self.assertEqual(
            gptk_license.acceptances(self.r.root)[-1]["license_sha256"], hashlib.sha256(RTF).hexdigest()
        )
        self.assertEqual(self.ctx.state.manifest().find(f"gptk:{GID}")["path"], f"gptk/{GID}")
        self.assertEqual(
            [item for item in gptk_store.check_build(self.ctx, GID) if item.status == "fail"], []
        )

    def test_volume_and_folder_inputs_need_no_attach(self) -> None:
        self.run_import(self.volume)
        self.assertEqual(self.attaches(), [])
        record = gptk_store.read_import(self.r.root, GID)
        self.assertEqual((record["source"]["kind"], record["source"]["image_sha256"]), ("folder", None))

    def test_license_not_accepted(self) -> None:
        err = self.expect("NEEDS_GPTK_LICENSE", self.run_import, accept_flag=False)
        self.assertEqual(err.code, 14)
        self.assertEqual(self.attaches(), [], "nothing mounted")
        self.assert_nothing_left()
        text = gptk_license.text_path(self.r.root, hashlib.sha256(RTF).hexdigest())
        self.assertTrue(os.path.isfile(text), "the text is ready for the user to read")
        self.assertEqual(err.data["license_sha256"], hashlib.sha256(RTF).hexdigest())
        self.assertEqual(gptk_license.acceptances(self.r.root), [])
        scope = " ".join(err.data["scope"])
        self.assertIn(SCOPE_2A_I, scope, "LIC-01: section 2A(i) through its last words")
        self.assertIn(IMPORTANT_NOTE, scope, "LIC-01: Apple's IMPORTANT NOTE, word for word")

    def test_prompt_accept_and_decline(self) -> None:
        self.ctx = make_ctx(self.host, self.r, interactive=True, stdin="no\n")
        self.expect("NEEDS_GPTK_LICENSE", self.run_import, accept_flag=False)
        self.assertEqual(self.attaches(), [])
        self.ctx = make_ctx(self.host, self.r, interactive=True, stdin="accept\n")
        self.run_import(accept_flag=False)
        self.assertEqual(gptk_license.acceptances(self.r.root)[-1]["via"], "prompt")
        prompt = self.ctx.ui.stderr.getvalue()
        shown = " ".join(prompt.split())
        self.assertIn(SCOPE_2A_I, shown)
        self.assertIn(IMPORTANT_NOTE, shown)
        self.assertIn("Type accept to confirm", prompt)

    def test_every_import_asks_again(self) -> None:
        self.run_import()
        attaches = len(self.attaches())
        self.expect("NEEDS_GPTK_LICENSE", self.run_import, accept_flag=False)
        result = self.run_import()
        self.assertEqual(len(self.attaches()), attaches, "the same image is not copied twice")
        self.assertEqual([s["status"] for s in result["steps"]], ["done", "skipped", "done"])
        self.assertEqual(len(gptk_license.acceptances(self.r.root)), 2)

    def test_a_reimport_replaces_a_damaged_copy(self) -> None:
        self.run_import()
        damaged = os.path.join(layout.gptk_redist_lib(self.r.root, GID), gptk_verify.WINDOWS_DIR, "dxgi.dll")
        size = os.path.getsize(damaged)
        os.chmod(os.path.dirname(damaged), 0o755)
        os.chmod(damaged, 0o644)
        write(damaged, b"x" * size)
        self.assertEqual(gptk_store.check_build(self.ctx, GID)[1].error, "COPY_VERIFY_FAILED")
        result = self.run_import()
        self.assertEqual([s["status"] for s in result["steps"]], ["done", "done", "done"])
        self.assertTrue(gptk_store.intact(self.r.root, GID))

    def test_image_bad_signature(self) -> None:
        self.host.add([CODESIGN, "--verify", "--strict", FRAMEWORK_REQ], rc=3, stderr=REQUIREMENT_FAILED)
        err = self.expect("SIGNATURE_INVALID", self.run_import)
        self.assertEqual(err.code, 52)
        self.assertIn(REQUIREMENT_FAILED, err.evidence)
        self.assert_nothing_left()

    def test_image_unsigned(self) -> None:
        dylib = os.path.join(layout.mnt_dir(self.r.root, gptk.MOUNT_OP), "redist", "lib", gptk_verify.DYLIB)
        self.host.add([CODESIGN, "--verify", "--strict", DYLIB_REQ], rc=1, stderr=f"{dylib}: {UNSIGNED}")
        self.assertEqual(self.expect("SIGNATURE_INVALID", self.run_import).code, 52)
        self.assert_nothing_left()

    def test_image_wrong_version(self) -> None:
        self.host.images[self.dmg] = build_volume(make_dir(self, "v3"), version="3.0")
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertEqual(err.code, 54)
        self.assertIn("3.0", err.message)
        self.assert_nothing_left()

    def test_unix_bridge_not_symlink(self) -> None:
        self.host.images[self.dmg] = build_volume(make_dir(self, "reg"), regular_bridge="d3d11")
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertEqual(err.code, 54)
        self.assertTrue(any("d3d11.so is a regular file" in line for line in err.evidence), err.evidence)
        self.assert_nothing_left()

    def test_links_must_stay_inside_redist_lib(self) -> None:
        volume = build_volume(make_dir(self, "esc"))
        os.symlink("../../../../..", os.path.join(volume, "redist", "lib", "wine", "x86_64-windows", "up"))
        self.host.images[self.dmg] = volume
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertIn("wine/x86_64-windows/up -> ../../../../..", err.evidence)
        self.assert_nothing_left()

    def test_wrong_architecture(self) -> None:
        self.host.images[self.dmg] = build_volume(make_dir(self, "arm"), framework_arch=MACHO_ARM64)
        self.assertEqual(self.expect("GPTK_IMAGE_INVALID", self.run_import).code, 54)

    def test_quarantine_cleared_only_after_verify(self) -> None:
        self.host.quarantine_copies = True
        copy = os.path.join(gptk.staging_dir(self.r.root), "redist", "lib")
        self.host.add(
            [CODESIGN, "--verify", "--strict", FRAMEWORK_REQ, os.path.join(copy, gptk_verify.FRAMEWORK)],
            rc=3,
            stderr=REQUIREMENT_FAILED,
        )
        err = self.expect("COPY_VERIFY_FAILED", self.run_import)
        self.assertEqual(err.code, 89)
        removals = [a for a in self.host.commands() if a[:2] == ["/usr/bin/xattr", "-d"]]
        self.assertEqual(removals, [], "quarantine is never removed before the copy verifies")
        staged = [p for p in self.host.xattrs if p.startswith(gptk.staging_dir(self.r.root))]
        self.assertTrue(staged and all(filetree.QUARANTINE in self.host.xattrs[p] for p in staged))
        self.assert_nothing_left()

    def test_quarantine_is_cleared_from_every_verified_copy(self) -> None:
        self.host.quarantine_copies = True
        self.run_import()
        commands = self.host.commands()
        first_removal = next(i for i, a in enumerate(commands) if a[:2] == ["/usr/bin/xattr", "-d"])
        last_check = max(i for i, a in enumerate(commands) if a[0] in (CODESIGN, gptk_verify.SPCTL))
        self.assertGreater(first_removal, last_check)
        left = [p for p, names in self.host.xattrs.items() if filetree.QUARANTINE in names]
        self.assertEqual(left, [])
        self.assertTrue(all(a[2] == "-s" for a in commands if a[:2] == ["/usr/bin/xattr", "-d"]))

    def test_enospc_mid_copy(self) -> None:
        self.host.add([DITTO], rc=1, stderr=f"ditto: {self.volume}/redist/lib/x: {os.strerror(errno.ENOSPC)}")
        err = self.expect("DISK_SPACE", self.run_import)
        self.assertEqual(err.code, 44)
        self.assert_nothing_left()

    def test_disk_precheck_before_copying(self) -> None:
        with mock.patch.object(self.host, "free_bytes", return_value=10):
            self.assertEqual(self.expect("DISK_SPACE", self.run_import).code, 44)
        self.assertEqual([a for a in self.host.commands() if a[0] == DITTO], [])
        self.assert_nothing_left()

    def test_unknown_build_imports_with_a_warning(self) -> None:
        result = gptk.import_image(
            self.ctx, self.dmg, accept_flag=True, use=False, builds={"schema": 1, "builds": []}
        )
        self.assertEqual(result["build_status"], "unrecognised")
        self.assertTrue(any("unrecognised" in w for w in result["warnings"]))

    def test_attach_falls_back_to_hdiutil(self) -> None:
        self.host.add(["/usr/sbin/diskutil", "image", "attach"], rc=1, times=1)
        self.run_import()
        hdiutil = [a for a in self.host.commands() if a[:2] == ["/usr/bin/hdiutil", "attach"]][0]
        self.assertEqual(hdiutil[2:6], ["-readonly", "-nobrowse", "-noautoopen", "-mountpoint"])
        self.assertEqual(self.host.mounted, set())

    def test_attach_failure(self) -> None:
        self.host.add(["/usr/sbin/diskutil", "image", "attach"], rc=1)
        self.host.add(["/usr/bin/hdiutil", "attach"], rc=1)
        self.assertEqual(self.expect("IMAGE_ATTACH_FAILED", self.run_import).code, 55)
        self.assert_nothing_left()

    def test_an_image_attached_elsewhere_is_named_with_how_to_eject_it(self) -> None:
        elsewhere = "/Volumes/Evaluation environment for Windows games"
        self.host.add(["/usr/sbin/diskutil", "image", "attach"], rc=1, stderr="Operation canceled\n")
        self.host.add(["/usr/bin/hdiutil", "attach"], rc=1, stderr="hdiutil: attach failed - Resource busy\n")
        info = (
            "framework       : 710.60.2\n================================================\n"
            f"image-path      : {self.dmg}\n/dev/disk4\tApple_partition_scheme\t\n"
            f"/dev/disk4s2\tApple_HFS\t{elsewhere}\n"
        )
        self.host.add(["/usr/bin/hdiutil", "info"], stdout=info)
        err = self.expect("IMAGE_ATTACH_FAILED", self.run_import)
        self.assertIn(f"already attached at {elsewhere}", err.message)
        step = err.next_step_dict()["text"]
        self.assertIn(f"hdiutil detach '{elsewhere}'", step)
        self.assertNotIn("corrupt", step)
        self.assert_nothing_left()

    def test_interrupt_detaches_the_image(self) -> None:
        self.host.interrupt_tool = DITTO
        err = self.expect("INTERRUPTED", self.run_import)
        self.assertEqual((err.code, err.step), (130, "copy"))
        self.assert_nothing_left()
        self.host.interrupt_tool = ""
        self.assertEqual(self.run_import()["gptk"], GID)

    def test_interrupt_during_attach_detaches_the_image(self) -> None:
        diskutil = self.host.handlers["/usr/sbin/diskutil"]

        def attach_then_interrupt(argv):
            result = diskutil(argv)
            if argv[1:3] == ["image", "attach"]:
                os.kill(os.getpid(), signal.SIGINT)
            return result

        self.host.handlers["/usr/sbin/diskutil"] = attach_then_interrupt
        err = self.expect("INTERRUPTED", self.run_import)
        self.assertEqual((err.code, err.step), (130, "copy"))
        self.assert_nothing_left()
        self.host.handlers["/usr/sbin/diskutil"] = diskutil
        self.assertEqual(self.run_import()["gptk"], GID)

    def test_dry_run_mounts_and_copies_nothing(self) -> None:
        result = self.run_import(mode="dry_run")
        self.assertEqual(result["pending"], ["licence", "copy", "engine"])
        self.assertEqual(self.attaches(), [])
        self.assertFalse(os.path.exists(layout.gptk_root(self.r.root)))

    def test_stale_mounts_are_detached_first(self) -> None:
        stale = layout.mnt_dir(self.r.root, gptk.MOUNT_OP)
        self.host._attach(self.dmg, stale)
        self.run_import()
        self.assertEqual(self.host.commands().count(["/usr/sbin/diskutil", "eject", stale]), 2)

    def test_a_detach_failure_is_a_warning(self) -> None:
        self.host.add(["/usr/sbin/diskutil", "eject"], rc=1)
        self.host.add(["/usr/bin/hdiutil", "detach"], rc=1)
        result = self.run_import()
        self.assertTrue(any("could not detach" in w for w in result["warnings"]))

    def test_nested_image_needs_the_same_licence(self) -> None:
        outer = make_dir(self, "outer")
        write(os.path.join(outer, "License.rtf"), RTF)
        nested = build_dmg(os.path.join(outer, "Evaluation environment for Windows games 4.0 beta 3.dmg"))
        full = build_dmg(os.path.join(self.downloads, "Game_Porting_Toolkit_4.0_beta_3.dmg"))
        self.host.images.update(
            {
                full: outer,
                os.path.join(
                    layout.mnt_dir(self.r.root, gptk.MOUNT_OP), os.path.basename(nested)
                ): self.volume,
            }
        )
        result = self.run_import(full)
        self.assertEqual(result["gptk"], GID)
        self.assertEqual(self.host.mounted, set())


class DiscoveryTest(GptkCase):
    def test_one_image_in_downloads(self) -> None:
        found = gptk_find.find_images(self.r.home, volumes=self.r.outside)
        self.assertEqual([(c.kind, c.version) for c in found], [("dmg", "4.0 beta 3")])
        self.assertEqual(gptk_find.choose(self.ctx, found).path, self.dmg)

    def test_downloads_tcc_denied(self) -> None:
        class Denied(gptk_find.FindFS):
            def listdir(self, path: str) -> list[str]:
                if path.endswith("Downloads"):
                    raise PermissionError(errno.EPERM, "Operation not permitted", path)
                return []

        err = self.expect("NEEDS_FILES_ACCESS", gptk_find.find_images, self.r.home, fs=Denied())
        self.assertEqual(err.code, 16)
        self.assertNotIn(self.r.home, err.message)

    def test_only_two_places_are_listed_never_recursively(self) -> None:
        seen = []

        class Recorder(gptk_find.FindFS):
            def listdir(self, path: str) -> list[str]:
                seen.append(path)
                return super().listdir(path)

        build_dmg(os.path.join(self.downloads, "sub", DMG_NAME))
        found = gptk_find.find_images(self.r.home, fs=Recorder(), volumes=self.r.outside)
        self.assertEqual(seen, [self.r.outside, self.downloads])
        self.assertEqual([c.path for c in found], [self.dmg])

    def test_several_images(self) -> None:
        build_dmg(os.path.join(self.downloads, "Evaluation_environment_for_Windows_games_4.0_beta_2.dmg"))
        found = gptk_find.find_images(self.r.home, volumes=self.r.outside)
        err = self.expect("NEEDS_CHOICE", gptk_find.choose, self.ctx, found)
        self.assertEqual(err.code, 22)
        self.assertEqual(len(err.choices), 2)
        self.assertIn("4.0 beta 2", err.choices[0]["label"])
        ctx = make_ctx(self.host, self.r, interactive=True, stdin="2\n")
        self.assertEqual(gptk_find.choose(ctx, found).path, self.dmg)

    def test_a_mounted_volume_wins_over_its_own_dmg(self) -> None:
        volumes = make_dir(self, "volumes")
        os.makedirs(os.path.join(volumes, "Evaluation environment for Windows games 4.0 beta 3"))
        found = gptk_find.find_images(self.r.home, volumes=volumes)
        self.assertEqual(gptk_find.choose(self.ctx, found).kind, "volume")

    def test_safari_partial_and_nothing(self) -> None:
        os.remove(self.dmg)
        os.makedirs(os.path.join(self.downloads, DMG_NAME + ".download"))
        found = gptk_find.find_images(self.r.home, volumes=self.r.outside)
        self.assertEqual(self.expect("GPTK_IMAGE_INVALID", gptk_find.choose, self.ctx, found).code, 54)
        partial = os.path.join(self.downloads, DMG_NAME + ".download")
        self.assertEqual(self.expect("GPTK_IMAGE_INVALID", gptk_find.classify, partial, self.r.home).code, 54)
        os.rmdir(partial)
        err = self.expect("NEEDS_GPTK_IMAGE", gptk_find.choose, self.ctx, gptk_find.find_images(self.r.home))
        self.assertEqual(err.code, 13)
        self.assertEqual(err.data["page"], "https://developer.apple.com/games/game-porting-toolkit/")
        self.assertEqual(err.data["button"], "Download the evaluation environment for Windows games")

    def test_classify_maps_privacy_refusals(self) -> None:
        for number, name in ((errno.EPERM, "NEEDS_FILES_ACCESS"), (errno.EACCES, "PATH_NO_PERMISSION")):

            class Refused(gptk_find.FindFS):
                def kind(self, path: str, number: int = number) -> str:
                    raise PermissionError(number, os.strerror(number), path)

            with self.subTest(errno=number):
                self.expect(name, gptk_find.classify, self.dmg, self.r.home, fs=Refused())

    def test_classify(self) -> None:
        self.assertEqual(gptk_find.classify(self.dmg, self.r.home).kind, "dmg")
        self.assertEqual(gptk_find.classify(self.volume, self.r.home).kind, "folder")
        self.assertEqual(
            self.expect("PATH_NOT_FOUND", gptk_find.classify, self.dmg + "x", self.r.home).code, 30
        )
        other = write(os.path.join(self.r.outside, "notes.txt"), b"x")
        self.assertEqual(self.expect("GPTK_IMAGE_INVALID", gptk_find.classify, other, self.r.home).code, 54)

    def test_version_of(self) -> None:
        self.assertEqual(gptk_find.version_of("Game_Porting_Toolkit_4.0_beta_3.dmg"), "4.0 beta 3")
        self.assertEqual(gptk_find.version_of(" 4.0"), "4.0")
        self.assertIsNone(gptk_find.version_of("no version"))


class LicenseTest(GptkCase):
    def candidate(self, path: str) -> gptk_find.Candidate:
        return gptk_find.classify(path, self.r.home)

    def test_text_from_the_image_trailer(self) -> None:
        lic = gptk_license.read(self.host, self.r.root, self.candidate(self.dmg), set())
        self.assertEqual((lic.kind, lic.source, lic.known), ("RTF", "image", False))
        self.assertTrue(lic.text_path.endswith(f"cache/gptk-license-{lic.sha256}.txt"))
        textutil = [a for a in self.host.commands() if a[0] == gptk_license.TEXTUTIL][0]
        self.assertEqual(textutil[1:4], ["-convert", "txt", "-stdout"])
        self.assertTrue(textutil[4].startswith(self.r.root))

    def test_a_second_read_leaves_the_licence_files_untouched(self) -> None:
        first = gptk_license.read(self.host, self.r.root, self.candidate(self.dmg), set())
        files = (first.text_path, os.path.splitext(first.text_path)[0] + ".rtf")
        for path in files:
            os.utime(path, ns=(1, 1))
        again = gptk_license.read(self.host, self.r.root, self.candidate(self.dmg), set())
        self.assertEqual(again.sha256, first.sha256)
        self.assertEqual([os.stat(path).st_mtime_ns for path in files], [1, 1])

    def test_text_from_license_rtf_on_a_volume(self) -> None:
        lic = gptk_license.read(
            self.host, self.r.root, self.candidate(self.volume), {hashlib.sha256(RTF).hexdigest()}
        )
        self.assertEqual((lic.kind, lic.source, lic.known), ("License.rtf", "volume", True))

    def test_images_without_a_licence(self) -> None:
        bare = build_dmg(os.path.join(self.r.outside, "bare.dmg"), rtf=None)
        self.assertEqual(
            self.expect(
                "GPTK_IMAGE_INVALID", gptk_license.read, self.host, self.r.root, self.candidate(bare), set()
            ).code,
            54,
        )
        junk = write(os.path.join(self.r.outside, "junk.dmg"), b"x" * 2048)
        self.assertEqual(
            self.expect(
                "GPTK_IMAGE_INVALID", gptk_license.read, self.host, self.r.root, self.candidate(junk), set()
            ).code,
            54,
        )

    def test_a_changed_licence_is_called_out(self) -> None:
        self.run_import()
        changed = build_dmg(os.path.join(self.r.outside, "new.dmg"), rtf=RTF + b" changed")
        lic = gptk_license.read(self.host, self.r.root, self.candidate(changed), set())
        notes = gptk_license.notes(lic, self.r.root)
        self.assertEqual(len(notes), 2)
        self.assertIn("differs from the licence you accepted", notes[1])


XATTR_REMOVE = ["/usr/bin/xattr", "-d"]
NO_BUILDS: dict = {"schema": 1, "builds": []}


class NativeCodeTest(GptkCase):
    """SEC-01: native code comes only from Apple's two signed components, and a build that is not on record
    brings only Apple's documented layout into the copy and the engines."""

    def plant(self, rel: str, data: bytes) -> str:
        return write(os.path.join(self.volume, "redist", "lib", rel), data)

    def removals(self) -> list[str]:
        return [a[-1] for a in self.host.commands() if a[:2] == XATTR_REMOVE]

    def test_a_mach_o_outside_the_signed_components_is_refused(self) -> None:
        self.host.quarantine_copies = True
        known = self.builds
        self.plant(f"{gptk_verify.UNIX_DIR}/ntdll.so", MACHO_X86_64 + b"not Apple's code")
        for builds in (known, NO_BUILDS):
            with self.subTest(known=bool(builds["builds"])):
                self.builds = builds
                err = self.expect("SIGNATURE_INVALID", self.run_import)
                self.assertEqual(err.code, 52)
                self.assertEqual(err.evidence, [f"{gptk_verify.UNIX_DIR}/ntdll.so"])
                self.assert_nothing_left()
        self.assertEqual(self.removals(), [], "quarantine stays on everything")
        self.assertEqual([a for a in self.host.commands() if a[0] == DITTO], [], "nothing was copied")

    def test_a_forwarder_that_is_native_code_is_refused(self) -> None:
        self.plant(f"{gptk_verify.WINDOWS_DIR}/d3d11.dll", MACHO_X86_64)
        err = self.expect("SIGNATURE_INVALID", self.run_import)
        self.assertEqual(err.evidence, [f"{gptk_verify.WINDOWS_DIR}/d3d11.dll"])
        self.assert_nothing_left()

    def test_an_unrecognised_build_brings_only_apples_layout(self) -> None:
        self.host.quarantine_copies = True
        self.builds = NO_BUILDS
        planted = {
            f"{gptk_verify.WINDOWS_DIR}/ntdll.dll": build_pe(dll=True, exports=["NtClose"]),
            f"{gptk_verify.UNIX_DIR}/winemac.so": b"not Apple's file",
            "README.txt": b"extra",
            "extra/notes.txt": b"extra",
        }
        for rel, data in planted.items():
            self.plant(rel, data)
        result = self.run_import()
        self.assertEqual(result["build_status"], "unrecognised")
        copy_lib = layout.gptk_redist_lib(self.r.root, GID)
        for rel in [*planted, "extra"]:
            self.assertFalse(os.path.lexists(os.path.join(copy_lib, rel)), rel)
        record = gptk_store.read_import(self.r.root, GID)
        self.assertEqual(set(record["files"]) & {*planted, "extra"}, set())
        left_out = [
            "README.txt",
            "extra",
            f"{gptk_verify.UNIX_DIR}/winemac.so",
            f"{gptk_verify.WINDOWS_DIR}/ntdll.dll",
        ]
        self.assertEqual(record["not_imported"], left_out)
        warning = next(w for w in result["warnings"] if "outside Apple's layout" in w)
        self.assertIn(f"{gptk_verify.WINDOWS_DIR}/ntdll.dll", warning)
        self.assertFalse([p for p in self.removals() for rel in planted if p.endswith(rel)])
        self.assertEqual([c for c in gptk_store.check_build(self.ctx, GID) if c.status == "fail"], [])

    def test_a_recorded_build_with_extra_files_imports_as_that_build(self) -> None:
        self.plant(f"{gptk_verify.WINDOWS_DIR}/ntdll.dll", build_pe(dll=True, exports=["NtClose"]))
        result = self.run_import()
        self.assertEqual(result["build_status"], "known")
        self.assertFalse(any("not a build gameport has on record" in w for w in result["warnings"]))
        self.assertTrue(any(f"{gptk_verify.WINDOWS_DIR}/ntdll.dll" in w for w in result["warnings"]))
        copy_lib = layout.gptk_redist_lib(self.r.root, GID)
        self.assertFalse(os.path.lexists(os.path.join(copy_lib, gptk_verify.WINDOWS_DIR, "ntdll.dll")))

    def test_the_unrecognised_warning_names_the_differences(self) -> None:
        self.plant(f"{gptk_verify.WINDOWS_DIR}/d3d11.dll", build_pe(dll=True, exports=["changed"]))
        result = self.run_import()
        self.assertEqual(result["build_status"], "unrecognised")
        warning = next(w for w in result["warnings"] if "not a build gameport has on record" in w)
        self.assertIn(f"changed {gptk_verify.WINDOWS_DIR}/d3d11.dll", warning)
        self.assertIn("unrecognised", warning)


class NoticesTest(GptkCase):
    """LIC-03: Apple's three notices travel with the copy; a known build must carry them as recorded."""

    def record_docs(self) -> dict:
        docs = {n: filetree.sha256_file(os.path.join(self.volume, n)) for n in gptk_verify.DOCS}
        self.builds["builds"][0]["docs"] = docs
        return docs

    def notices_check(self):
        return {c.name: c for c in gptk_store.check_build(self.ctx, GID)}["notices"]

    def test_a_known_build_without_a_notice_is_refused(self) -> None:
        os.remove(os.path.join(self.volume, "Read Me.rtf"))
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertEqual(err.code, 54)
        self.assertEqual(err.evidence, ["missing Read Me.rtf"])
        self.assert_nothing_left()

    def test_a_known_build_whose_notice_differs_from_the_record_is_refused(self) -> None:
        self.record_docs()
        write(os.path.join(self.volume, "Acknowledgements.rtf"), b"{\\rtf1 other notices}")
        err = self.expect("GPTK_IMAGE_INVALID", self.run_import)
        self.assertEqual(err.evidence, ["changed Acknowledgements.rtf: sha256 differs"])
        self.assert_nothing_left()

    def test_recorded_notices_that_match_are_copied(self) -> None:
        docs = self.record_docs()
        self.run_import()
        self.assertEqual(gptk_store.read_import(self.r.root, GID)["docs"], docs)
        self.assertEqual(self.notices_check().status, "ok")

    def test_an_unrecognised_build_without_a_notice_imports_with_a_warning(self) -> None:
        self.builds = NO_BUILDS
        os.remove(os.path.join(self.volume, "Acknowledgements.rtf"))
        result = self.run_import()
        self.assertTrue(any("lacks Apple's notices Acknowledgements.rtf" in w for w in result["warnings"]))
        check = self.notices_check()
        self.assertEqual((check.status, check.repair), ("warn", None))
        self.assertTrue(gptk_store.intact(self.r.root, GID))

    def test_a_lost_or_changed_notice_fails_the_check_and_a_reimport_restores_it(self) -> None:
        self.run_import()
        docs = layout.gptk_docs(self.r.root, GID)
        os.chmod(docs, 0o755)
        os.remove(os.path.join(docs, "Read Me.rtf"))
        check = self.notices_check()
        self.assertEqual((check.status, check.error), ("fail", "COPY_VERIFY_FAILED"))
        self.assertEqual(check.evidence, ["missing docs/Read Me.rtf"])
        self.assertFalse(gptk_store.intact(self.r.root, GID))
        result = self.run_import()
        self.assertEqual([s["status"] for s in result["steps"]], ["done", "done", "done"])
        self.assertEqual(sorted(os.listdir(docs)), sorted(gptk_verify.DOCS))
        self.assertEqual([c for c in gptk_store.check_build(self.ctx, GID) if c.status == "fail"], [])
        os.chmod(docs, 0o755)
        edited = os.path.join(docs, "Acknowledgements.rtf")
        os.chmod(edited, 0o644)
        write(edited, b"{\\rtf1 edited}")
        self.assertEqual(self.notices_check().evidence, ["changed docs/Acknowledgements.rtf: sha256 differs"])
        self.assertFalse(gptk_store.intact(self.r.root, GID))


class LicenseTextTest(GptkCase):
    """LIC-06: at a terminal the whole licence text comes before the scope and the prompt; the flag shows
    only where the text is."""

    def shown(self, stdin: str, *, accepted: bool) -> str:
        self.ctx = make_ctx(self.host, self.r, interactive=True, stdin=stdin, json_mode=False)
        if accepted:
            self.run_import(accept_flag=False)
        else:
            self.expect("NEEDS_GPTK_LICENSE", self.run_import, accept_flag=False)
        return self.ctx.ui.stderr.getvalue()

    def test_the_full_text_comes_before_the_scope_and_the_prompt(self) -> None:
        for stdin, accepted in (("no\n", False), ("accept\n", True)):
            with self.subTest(stdin=stdin):
                shown = self.shown(stdin, accepted=accepted)
                self.assertLess(shown.index(LICENSE_TEXT.strip()), shown.index(gptk_license.SCOPE[0]))
                self.assertLess(shown.index(gptk_license.SCOPE[-1]), shown.index("Type accept to confirm"))
        self.assertEqual(gptk_license.acceptances(self.r.root)[-1]["via"], "prompt")

    def test_an_unknown_text_is_shown_too(self) -> None:
        self.builds["builds"][0]["license_sha256"] = "0" * 64
        shown = self.shown("no\n", accepted=False)
        self.assertLess(shown.index(LICENSE_TEXT.strip()), shown.index("read it in full before accepting"))
        self.assertEqual(self.attaches(), [], "nothing mounted")

    def test_control_characters_in_the_text_never_reach_the_terminal(self) -> None:
        hostile = "SOFTWARE LICENSE\x1b[2J\x1b[H AGREEMENT\x07\tclause\r\nend\n"
        with mock.patch.object(test_runtime, "LICENSE_TEXT", hostile):
            shown = self.shown("no\n", accepted=False)
        self.assertNotIn("\x1b", shown)
        self.assertNotIn("\x07", shown)
        self.assertIn("SOFTWARE LICENSE[2J[H AGREEMENT\tclause", shown)

    def test_the_flag_shows_only_where_the_text_is(self) -> None:
        self.ctx = make_ctx(self.host, self.r, interactive=True, json_mode=False)
        self.run_import(accept_flag=True)
        shown = self.ctx.ui.stderr.getvalue()
        self.assertNotIn(LICENSE_TEXT.strip(), shown)
        self.assertIn("accepted with --accept-gptk-license; the full text is in", shown)


def plant_game(root: str, game_id: str, *, engine_id: str, provisional: bool) -> dict:
    """A bottle and a recipe as port writes them; provisional marks a game ported before GPTK was imported."""
    record = bottle.new_record(game_id, engine_id=engine_id, kind="game", sync="none", arch="x86_64", exe=EXE)
    record["state"] = bottle.READY
    write(layout.bottle_json(root, game_id), json.dumps(record).encode())
    report = copy.deepcopy(INSPECTION)
    report["backend"] = {"recommended": "dxvk", "provisional": provisional}
    fp = {"main_exe": EXE, "main_exe_size": 3, "main_exe_sha256": "a" * 64, "file_count": 1}
    doc = recipe_new.new_recipe(
        game_id, TITLE, report, record, root=root, mode="copy", fp=fp, args=[], values={}
    )
    assert recipe_check.problems(doc) == [], recipe_check.problems(doc)
    write(layout.game_recipe(root, game_id), json.dumps(doc).encode())
    return doc


class ProvisionalGamesTest(GptkCase):
    """CR-04: after an import, the games still on a provisional backend, with the change that moves each."""

    def test_the_import_lists_the_games_still_on_a_provisional_backend(self) -> None:
        plant_game(self.r.root, "old-game", engine_id=f"{RUNTIME_ID}+none", provisional=True)
        plant_game(self.r.root, "moved-game", engine_id=f"{RUNTIME_ID}+{GID}", provisional=True)
        plant_game(self.r.root, "plain-game", engine_id=f"{RUNTIME_ID}+none", provisional=False)
        result = self.run_import()
        self.assertEqual(
            result["provisional_games"],
            [{"id": "old-game", "title": TITLE, "command": "gameport game set old-game engine=default"}],
        )

    def test_without_such_games_the_list_is_empty(self) -> None:
        self.assertEqual(self.run_import()["provisional_games"], [])
