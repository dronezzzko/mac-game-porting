"""Mach-O header readers: thin and fat images, architectures, and files that only look like Mach-O."""

from __future__ import annotations

import os
import struct
import unittest

from tests.support.tmproots import make_dir
from tests.unit.test_runtime import MACHO_ARM64, MACHO_X86_64, write

from gameport import macho

X86_64, ARM64 = 0x01000007, 0x0100000C


def fat(*cpus: int, wide: bool = False) -> bytes:
    magic = macho.FAT_MAGIC_64 if wide else macho.FAT_MAGIC
    entry = ">iIQQI4x" if wide else ">iIIII"
    return struct.pack(">II", magic, len(cpus)) + b"".join(
        struct.pack(entry, cpu, 0, 4096, 4096, 12) for cpu in cpus
    )


class MachoTest(unittest.TestCase):
    def test_thin(self) -> None:
        header = macho.parse(MACHO_X86_64)
        self.assertEqual((header.kind, header.archs, header.filetype), ("thin", ["x86_64"], "dylib"))
        self.assertTrue(header.x86_64 and header.thin_x86_64)
        self.assertEqual(macho.parse(MACHO_ARM64).archs, ["arm64"])
        arm64e = b"\xcf\xfa\xed\xfe" + struct.pack("<iII", ARM64, 2, 2)
        self.assertEqual((macho.parse(arm64e).archs, macho.parse(arm64e).filetype), (["arm64e"], "execute"))
        big = b"\xfe\xed\xfa\xce" + struct.pack(">iII", 7, 3, 2)
        self.assertEqual(macho.parse(big).archs, ["i386"])

    def test_fat(self) -> None:
        header = macho.parse(fat(X86_64, ARM64))
        self.assertEqual((header.kind, header.archs), ("fat", ["x86_64", "arm64"]))
        self.assertTrue(header.x86_64)
        self.assertFalse(header.thin_x86_64)
        self.assertEqual(macho.parse(fat(ARM64, wide=True)).archs, ["arm64"])

    def test_not_macho(self) -> None:
        java_class = struct.pack(">IHH", 0xCAFEBABE, 0, 52) + bytes(16)
        for data in (
            b"",
            b"MZ\x90\x00" * 8,
            java_class,
            struct.pack(">II", macho.FAT_MAGIC, 0),
            b"\xcf\xfa\xed\xfe\0",
        ):
            with self.subTest(data=data[:8]):
                self.assertIsNone(macho.parse(data))
        self.assertIn("cpu-0x", macho.parse(b"\xcf\xfa\xed\xfe" + struct.pack("<iII", 99, 0, 6)).archs[0])

    def test_files(self) -> None:
        base = make_dir(self, "macho")
        path = write(os.path.join(base, "lib.dylib"), MACHO_X86_64)
        self.assertEqual(macho.read(path).archs, ["x86_64"])
        self.assertTrue(macho.is_macho(path))
        self.assertFalse(macho.is_macho(os.path.join(base, "missing")))
        self.assertFalse(macho.is_macho(write(os.path.join(base, "text"), b"plain text file")))
