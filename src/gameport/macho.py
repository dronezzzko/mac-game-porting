"""Mach-O header readers: thin or fat (universal), and the architectures inside (DESIGN 6.3 step 5).

D3DMetal 4.0b3 and libd3dshared are thin x86_64 (gptk-26, rt-41), and the runtime's Wine is x86_64 under
Rosetta (spike-32), so the import and the runtime gates read the header here instead of running `lipo`.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

HEADER_BYTES = 4096
CPU_ARCH_ABI64 = 0x01000000
CPU_SUBTYPE_MASK = 0x00FFFFFF
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF
MAX_FAT_ARCHS = 30
THIN_MAGICS = {
    b"\xcf\xfa\xed\xfe": ("<", True),
    b"\xce\xfa\xed\xfe": ("<", False),
    b"\xfe\xed\xfa\xcf": (">", True),
    b"\xfe\xed\xfa\xce": (">", False),
}
CPU_NAMES = {
    7: "i386",
    7 | CPU_ARCH_ABI64: "x86_64",
    12: "arm",
    12 | CPU_ARCH_ABI64: "arm64",
    18: "ppc",
    18 | CPU_ARCH_ABI64: "ppc64",
}
ARM64E_SUBTYPE = 2
FILE_TYPES = {1: "object", 2: "execute", 6: "dylib", 7: "dylinker", 8: "bundle", 10: "dsym"}


@dataclass
class MachO:
    kind: str
    archs: list[str]
    filetype: str | None = None

    @property
    def x86_64(self) -> bool:
        return "x86_64" in self.archs

    @property
    def thin_x86_64(self) -> bool:
        return self.kind == "thin" and self.archs == ["x86_64"]


def _arch(cputype: int, cpusubtype: int) -> str:
    name = CPU_NAMES.get(cputype, f"cpu-0x{cputype:x}")
    if name == "arm64" and cpusubtype & CPU_SUBTYPE_MASK == ARM64E_SUBTYPE:
        return "arm64e"
    return name


def _thin(data: bytes) -> MachO | None:
    order, _wide = THIN_MAGICS[data[:4]]
    if len(data) < 16:
        return None
    cputype, cpusubtype, filetype = struct.unpack_from(order + "iII", data, 4)
    kind = FILE_TYPES.get(filetype, f"type-{filetype}")
    return MachO("thin", [_arch(cputype & 0xFFFFFFFF, cpusubtype)], kind)


def _fat(data: bytes, magic: int) -> MachO | None:
    count = struct.unpack_from(">I", data, 4)[0]
    size = 32 if magic == FAT_MAGIC_64 else 20
    if count == 0 or count > MAX_FAT_ARCHS or len(data) < 8 + count * size:
        return None
    archs = []
    for index in range(count):
        cputype, cpusubtype = struct.unpack_from(">iI", data, 8 + index * size)
        archs.append(_arch(cputype & 0xFFFFFFFF, cpusubtype))
    return MachO("fat", archs)


def parse(data: bytes) -> MachO | None:
    """The header of a Mach-O image, or None when data does not start like one.

    0xCAFEBABE also starts Java class files; a fat header is accepted only with 1 to 30 slices, which a class
    file's version field never gives.
    """
    head = bytes(data[:HEADER_BYTES])
    if len(head) < 8:
        return None
    if head[:4] in THIN_MAGICS:
        return _thin(head)
    magic = struct.unpack_from(">I", head, 0)[0]
    if magic in (FAT_MAGIC, FAT_MAGIC_64):
        return _fat(head, magic)
    return None


def read(path: str) -> MachO | None:
    """parse() on the first bytes of a file; a link is followed, as the loader does."""
    with open(path, "rb") as handle:
        return parse(handle.read(HEADER_BYTES))


def is_macho(path: str) -> bool:
    try:
        return read(path) is not None
    except OSError:
        return False
