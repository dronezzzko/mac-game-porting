"""The UDIF trailer reader and the licence resources, on synthetic images (the format of judge-13)."""

from __future__ import annotations

import hashlib
import os
import plistlib
import struct
import unittest

from tests.support.tmproots import make_dir
from tests.unit.test_gptk import RTF, build_dmg
from tests.unit.test_runtime import write

from gameport import dmg

# The LPic 5000 resource of the user's 4.0b3 image, captured on the target Mac from its koly trailer:
# default 2, 17 entries; region 0 (English) has offset 2, so the English SLA is resource 5002 (spike-69,
# judge-13).
REAL_LPIC = bytes.fromhex(
    "0002001100030001000000000002000000080003000000010004000000040005000000"
    "0e00060001000500070000000700080000004700090000003400"
    "0a00010035000b00010020000c00000011000d0000005b000400"
    "000033000f0001000c00100000000b000e0000"
)


class TrailerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = make_dir(self, "dmg")

    def test_trailer_fields(self) -> None:
        path = build_dmg(os.path.join(self.base, "a.dmg"))
        trailer = dmg.read_trailer(path)
        self.assertEqual((trailer.version, trailer.header_size, trailer.xml_offset), (4, 512, 4096))
        self.assertEqual(trailer.image_size, os.path.getsize(path))
        self.assertEqual(trailer.xml_offset + trailer.xml_length + 512, trailer.image_size)

    def test_not_an_image(self) -> None:
        for data in (b"short", b"\0" * 4096):
            with self.subTest(size=len(data)), self.assertRaises(dmg.ImageError):
                dmg.read_trailer(write(os.path.join(self.base, "x.dmg"), data))

    def test_damaged_plist_and_offsets(self) -> None:
        path = build_dmg(os.path.join(self.base, "a.dmg"))
        with open(path, "r+b") as handle:
            handle.seek(4096)
            handle.write(b"garbage!")
        with self.assertRaises(dmg.ImageError):
            dmg.read_plist(path)
        trailer = bytearray(512)
        trailer[0:4] = b"koly"
        struct.pack_into(">QQ", trailer, 216, 10, 10**9)
        with self.assertRaises(dmg.ImageError):
            dmg.read_plist(write(os.path.join(self.base, "b.dmg"), b"\0" * 64 + bytes(trailer)))

    def test_no_xml_means_no_resources(self) -> None:
        trailer = bytearray(512)
        trailer[0:4] = b"koly"
        path = write(os.path.join(self.base, "c.dmg"), b"\0" * 64 + bytes(trailer))
        self.assertEqual(dmg.resource_fork(path), {})
        self.assertIsNone(dmg.read_license(path))


class LicenseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = make_dir(self, "dmg")

    def test_real_lpic_table_points_at_5002(self) -> None:
        default, entries = dmg.parse_lpic(REAL_LPIC)
        self.assertEqual((default, len(entries)), (2, 17))
        self.assertIn((0, 2, 0), entries)

    def test_the_english_rtf(self) -> None:
        path = build_dmg(os.path.join(self.base, "a.dmg"), lpic=REAL_LPIC)
        lic = dmg.read_license(path)
        self.assertEqual((lic.kind, lic.res_id, lic.name), ("RTF ", 5002, "English SLA"))
        self.assertEqual(lic.sha256, hashlib.sha256(RTF).hexdigest())
        self.assertIsNone(lic.plain_text())

    def test_lpic_choice_beats_order_and_text_fallback(self) -> None:
        german = {"Attributes": "0x0000", "Data": b"{\\rtf1 Deutsch}", "ID": "5001", "Name": "German SLA"}
        path = build_dmg(
            os.path.join(self.base, "a.dmg"),
            lpic=REAL_LPIC,
            rtf=None,
            extra={
                "RTF ": [german],
                "TEXT": [{"Data": "Licence\rline two".encode("mac_roman"), "ID": "5002", "Name": "English"}],
            },
        )
        lic = dmg.read_license(path)
        self.assertEqual((lic.kind, lic.res_id), ("TEXT", 5002))
        self.assertEqual(lic.plain_text(), "Licence\nline two")

    def test_named_and_first_fallbacks(self) -> None:
        named = {"Data": b"{\\rtf1 x}", "ID": "7", "Name": "English SLA"}
        other = {"Data": b"{\\rtf1 y}", "ID": "6", "Name": "Other"}
        lpic = struct.pack(">HH", 0, 0)
        path = build_dmg(
            os.path.join(self.base, "a.dmg"), lpic=lpic, rtf=None, extra={"RTF ": [other, named]}
        )
        self.assertEqual(dmg.read_license(path).res_id, 7)
        path = build_dmg(os.path.join(self.base, "b.dmg"), lpic=lpic, rtf=None, extra={"RTF ": [other]})
        self.assertEqual(dmg.read_license(path).res_id, 6)

    def test_truncated_lpic(self) -> None:
        with self.assertRaises(dmg.ImageError):
            dmg.parse_lpic(b"\0")
        self.assertEqual(dmg.parse_lpic(struct.pack(">HH", 0, 3) + b"\0" * 6), (0, [(0, 0, 0)]))

    def test_resource_fork_ignores_junk(self) -> None:
        xml = plistlib.dumps({"resource-fork": {"RTF ": "not a list", "LPic": [1, {"ID": "5000"}]}})
        trailer = bytearray(512)
        trailer[0:4] = b"koly"
        struct.pack_into(">QQ", trailer, 216, 64, len(xml))
        path = write(os.path.join(self.base, "j.dmg"), b"\0" * 64 + xml + bytes(trailer))
        self.assertEqual(dmg.resource_fork(path), {"LPic": [{"ID": "5000"}]})
        self.assertIsNone(dmg.read_license(path))
