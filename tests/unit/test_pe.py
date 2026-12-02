"""pe.py, pe_io.py and pe_resources.py on synthetic PE files built at test time, including hostile ones."""

from __future__ import annotations

import os
import random
import struct
import unittest

from tests.support import pebuilder as b
from tests.support.tmproots import make_dir

from gameport import pe
from gameport.pe_io import Reader

RICH = {
    "imports": {"KERNEL32.dll": ["CreateFileW", 7], "d3d11.dll": ["D3D11CreateDevice"]},
    "delay_imports": {"d3d12.dll": ["D3D12CreateDevice"], "vulkan-1.dll": [3]},
    "exports": ["Plain"],
    "export_values": {"D3D12SDKVersion": struct.pack("<I", 614)},
    "export_strings": {"D3D12SDKPath": ".\\D3D12\\"},
    "resources": b.version_resources({"CompanyName": "Studio", "ProductName": "Game", "FileVersion": "1.2.3"})
    + b.icon_resources([b"\x89PNG small", b"BMP image data"])
    + [(b.RT_MANIFEST, 1, 0x409, b"<assembly><description>A game</description></assembly>")],
    "sections": [(".longsectionname", b"x" * 10, 0x40000040), (".bind", b"y", 0x40000040)],
    "overlay": b"OVERLAY",
    "certificate": b"C" * 24,
}


class HeaderTest(unittest.TestCase):
    def test_pe32plus_gui_exe(self) -> None:
        image = pe.PE(b.build_pe(code=b"\x48\x83\xec\x28\xc3"))
        self.assertEqual(
            (image.machine, image.bits, image.subsystem, image.is_dll), ("x86_64", 64, "gui", False)
        )
        self.assertEqual(image.info()["pe"], "PE32+")
        self.assertEqual(image.ep_bytes(5), b"\x48\x83\xec\x28\xc3")
        self.assertEqual(image.problems, [])

    def test_pe32_i386_console_dll(self) -> None:
        image = pe.PE(b.build_pe(machine="i386", subsystem="console", dll=True))
        self.assertEqual(
            (image.machine, image.bits, image.subsystem, image.is_dll), ("i386", 32, "console", True)
        )
        self.assertEqual(image.info()["pe"], "PE32")

    def test_arm64_machine(self) -> None:
        self.assertEqual(pe.PE(b.build_pe(machine="arm64")).machine, "arm64")

    def test_classify(self) -> None:
        self.assertEqual(pe.classify(b.build_pe()), "pe")
        self.assertEqual(pe.classify(b.build_mz("ne")), "ne")
        self.assertEqual(pe.classify(b.build_mz("dos")), "dos")
        self.assertEqual(pe.classify(b"MZ"), "dos")
        self.assertEqual(pe.classify(b"\x7fELF" + b"\0" * 60), "none")
        self.assertEqual(pe.classify(b""), "none")
        lx = bytearray(b.build_mz("ne"))
        lx[0x80:0x82] = b"LX"
        self.assertEqual(pe.classify(bytes(lx)), "lx")

    def test_not_a_pe_raises_pe_error(self) -> None:
        for data in (b"", b"MZ" + b"\0" * 62, b.build_mz("ne"), b"hello world" * 10):
            with self.subTest(data=data[:8]), self.assertRaises(pe.PEError):
                pe.PE(data)


class TableTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = b.build_pe(**RICH)
        self.image = pe.PE(self.data)

    def test_sections_with_coff_long_names(self) -> None:
        names = [s.name for s in self.image.sections]
        self.assertIn(".longsectionname", names)
        self.assertIn(".bind", names)

    def test_imports_with_names_and_ordinals(self) -> None:
        self.assertEqual(
            self.image.imports(),
            [
                {"dll": "KERNEL32.dll", "functions": ["CreateFileW", 7]},
                {"dll": "d3d11.dll", "functions": ["D3D11CreateDevice"]},
            ],
        )

    def test_delay_imports_rva_and_va_based(self) -> None:
        expected = [
            {"dll": "d3d12.dll", "functions": ["D3D12CreateDevice"]},
            {"dll": "vulkan-1.dll", "functions": [3]},
        ]
        self.assertEqual(self.image.delay_imports(), expected)
        old = pe.PE(b.build_pe(machine="i386", delay_imports=RICH["delay_imports"], delay_va=True))
        self.assertEqual(old.delay_imports(), expected)

    def test_export_names_is_the_runtime_gate_api(self) -> None:
        self.assertEqual(pe.export_names(self.data), ["D3D12SDKPath", "D3D12SDKVersion", "Plain"])
        gate = b.build_pe(dll=True, exports=["__wine_unix_call_dispatcher", "NtClose"], dll_name="ntdll.dll")
        self.assertIn("__wine_unix_call_dispatcher", pe.export_names(gate))
        self.assertEqual(pe.export_names(b.build_pe()), [])
        with self.assertRaises(pe.PEError):
            pe.export_names(b"not a pe")

    def test_export_names_refuses_a_broken_table(self) -> None:
        data = bytearray(b.build_pe(dll=True, exports=["A", "B"]))
        image = pe.PE(bytes(data))
        offset = image.rva_to_offset(image.dirs[pe.DIR_EXPORT][0])
        struct.pack_into("<I", data, offset + 32, 0x7FFFFF00)
        with self.assertRaises(pe.PEError):
            pe.export_names(bytes(data))
        lenient = pe.PE(bytes(data))
        self.assertEqual(lenient.exports(), [])
        self.assertTrue(any("export" in p for p in lenient.problems))

    def test_agility_sdk_export_values(self) -> None:
        self.assertEqual(self.image.read_u32(self.image.export_rva("D3D12SDKVersion")), 614)
        self.assertEqual(self.image.string_at_pointer(self.image.export_rva("D3D12SDKPath")), ".\\D3D12\\")
        self.assertIsNone(self.image.export_rva("Missing"))

    def test_version_strings(self) -> None:
        version = self.image.version()
        self.assertEqual(version["CompanyName"], "Studio")
        self.assertEqual(version["ProductName"], "Game")
        self.assertEqual(version["FileVersion"], "1.2.3")
        fixed_only = b.build_pe(resources=b.version_resources(file_version=(2018, 4, 36, 1)))
        self.assertEqual(pe.PE(fixed_only).version(), {"FixedFileVersion": "2018.4.36.1"})

    def test_group_icon_as_ico_file(self) -> None:
        ico = self.image.icon()
        reserved, kind, count = struct.unpack_from("<HHH", ico)
        self.assertEqual((reserved, kind, count), (0, 1, 2))
        images = []
        for index in range(count):
            size, offset = struct.unpack_from("<II", ico, 6 + 16 * index + 8)
            images.append(ico[offset : offset + size])
        self.assertEqual(images, [b"\x89PNG small", b"BMP image data"])
        self.assertIsNone(pe.PE(b.build_pe()).icon())

    def test_group_icon_with_a_missing_image_is_skipped(self) -> None:
        resources = [e for e in b.icon_resources([b"a", b"b"]) if not (e[0] == b.RT_ICON and e[1] == 2)]
        self.assertIsNone(pe.PE(b.build_pe(resources=resources)).icon())

    def test_manifest(self) -> None:
        self.assertIn("<description>A game</description>", self.image.manifest())

    def test_clr_header(self) -> None:
        clr = pe.PE(b.build_pe(clr=True, clr_version="v4.0.30319")).clr()
        self.assertEqual(clr, {"runtime": "2.5", "flags": ["il-only"], "metadata_version": "v4.0.30319"})
        self.assertIsNone(self.image.clr())

    def test_overlay_and_certificate(self) -> None:
        overlay, cert = self.image.overlay(), self.image.certificate()
        self.assertEqual(cert["size"], 24)
        self.assertEqual(self.data[cert["offset"] : cert["offset"] + 24], b"C" * 24)
        self.assertEqual(overlay["offset"] + overlay["size"], len(self.data))
        self.assertIn(b"OVERLAY", self.data[overlay["offset"] :])
        self.assertIsNone(pe.PE(b.build_pe()).overlay())

    def test_info_is_json_friendly_and_caps_exports(self) -> None:
        many = pe.PE(b.build_pe(dll=True, exports=[f"F{i:03}" for i in range(100)])).info()
        self.assertEqual((len(many["exports"]), many["exports_total"]), (pe.INFO_EXPORTS, 100))
        info = self.image.info()
        self.assertEqual(info["delay_imports"], ["d3d12.dll", "vulkan-1.dll"])
        self.assertEqual(info["version"]["CompanyName"], "Studio")


class SourceTest(unittest.TestCase):
    def test_open_file_gives_the_same_result(self) -> None:
        path = b.write_bytes(os.path.join(make_dir(self), "game.exe"), b.build_pe(**RICH))
        with open(path, "rb") as handle:
            from_file = pe.PE(handle).info()
        with open(path, "rb") as handle:
            self.assertEqual(from_file, pe.PE(handle.read()).info())

    def test_read_budget_is_enforced(self) -> None:
        path = b.write_bytes(os.path.join(make_dir(self), "big.exe"), b.build_pe(overlay=b"\0" * 300000))
        with open(path, "rb") as handle:
            reader = Reader(handle, budget=100000)
            with self.assertRaises(pe.PEError):
                reader.read(0, 300000)

    def test_find_across_chunks(self) -> None:
        data = b"\0" * 10 + b"needle" + b"\0" * 10
        reader = Reader(data)
        self.assertEqual(reader.find(b"needle", 0, len(data), 1000), 10)
        self.assertEqual(reader.find(b"needle", 11, len(data), 1000), -1)
        self.assertEqual(reader.find(b"needle", 0, 12, 1000), 10)
        self.assertEqual(reader.find(b"needle", 0, len(data), 5), -1)


class HostileFileTest(unittest.TestCase):
    """No input may raise anything but PEError, and table problems never raise at all."""

    def check(self, data: bytes) -> None:
        try:
            image = pe.PE(data)
        except pe.PEError:
            return
        image.info()
        image.resources()
        image.manifest()
        image.icon()
        image.export_rva("D3D12SDKVersion")

    def test_every_truncation(self) -> None:
        data = b.build_pe(**RICH)
        for length in range(0, len(data), 7):
            with self.subTest(length=length):
                self.check(data[:length])

    def test_random_byte_corruption(self) -> None:
        data = b.build_pe(**RICH)
        rng = random.Random(1234)
        for trial in range(300):
            corrupt = bytearray(data)
            for _ in range(rng.randint(1, 8)):
                corrupt[rng.randrange(0x80, min(len(corrupt), 0x1800))] = rng.randrange(256)
            with self.subTest(trial=trial):
                self.check(bytes(corrupt))

    def test_hostile_header_fields(self) -> None:
        base = bytearray(b.build_pe(**RICH))
        cases = {
            "e_lfanew past the end": (0x3C, "<I", 0xFFFFFFF0),
            "65535 sections": (0x80 + 6, "<H", 0xFFFF),
            "tiny optional header": (0x80 + 20, "<H", 8),
            "huge optional header": (0x80 + 20, "<H", 0xFFFF),
        }
        for label, (offset, fmt, value) in cases.items():
            data = bytearray(base)
            struct.pack_into(fmt, data, offset, value)
            with self.subTest(label):
                self.check(bytes(data))

    def test_self_referencing_resource_directory(self) -> None:
        data = bytearray(b.build_pe(resources=b.version_resources({"CompanyName": "x"})))
        image = pe.PE(bytes(data))
        root = image.rva_to_offset(image.dirs[pe.DIR_RESOURCE][0])
        struct.pack_into("<I", data, root + 16 + 4, 0x80000000)
        looped = pe.PE(bytes(data))
        self.assertEqual(looped.resources(), [])
        self.assertTrue(any("loops" in p for p in looped.problems))

    def test_unterminated_names_and_thunks(self) -> None:
        data = bytearray(b.build_pe(imports={"A.dll": ["f"]}))
        image = pe.PE(bytes(data))
        start = image.rva_to_offset(image.dirs[pe.DIR_IMPORT][0])
        name_rva = struct.unpack_from("<I", data, start + 12)[0]
        struct.pack_into("<I", data, start + 12, name_rva + 0x7000000)
        broken = pe.PE(bytes(data))
        self.assertEqual(broken.imports(), [])
        self.assertTrue(broken.problems)

    def test_garbage_after_valid_headers(self) -> None:
        rng = random.Random(99)
        head = b.build_pe()[:0x400]
        for trial in range(50):
            tail = bytes(rng.randrange(256) for _ in range(rng.randint(0, 4096)))
            with self.subTest(trial=trial):
                self.check(head + tail)


if __name__ == "__main__":
    unittest.main()
