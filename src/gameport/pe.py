"""Pure, bounded readers for PE32 and PE32+ files (DESIGN 8.1 step 5; compat-39, compat-58).

PE takes the file's bytes or a binary file opened read-only. Every read is bounded. A malformed table is
recorded in `problems` and yields what could be read; only a file that is not a PE at all, or whose
headers cannot be read, raises PEError. The resource tree (version strings, icons, manifest) is read by
pe_resources.
"""

from __future__ import annotations

import functools
import struct
from typing import Any, Callable

from gameport import pe_resources
from gameport.pe_io import PEError, Reader, Source, u16, u32

__all__ = ["PE", "PEError", "Reader", "Section", "Source", "classify", "export_names"]

MACHINES = {0x014C: "i386", 0x8664: "x86_64", 0xAA64: "arm64", 0x01C4: "arm", 0x01C0: "arm", 0x0200: "ia64"}
SUBSYSTEMS = {
    1: "native",
    2: "gui",
    3: "console",
    5: "os2-console",
    7: "posix-console",
    9: "wince-gui",
    10: "efi",
    11: "efi",
    12: "efi",
    13: "efi",
    14: "xbox",
    16: "boot",
}
DIR_EXPORT, DIR_IMPORT, DIR_RESOURCE, DIR_SECURITY, DIR_DELAY_IMPORT, DIR_CLR = 0, 1, 2, 4, 13, 14
FILE_DLL = 0x2000
CLR_FLAGS = {
    0x1: "il-only",
    0x2: "32bit-required",
    0x4: "il-library",
    0x8: "strong-name-signed",
    0x10: "native-entrypoint",
    0x20000: "32bit-preferred",
}
MAX_SECTIONS = 1024
MAX_IMPORT_DLLS = 1024
MAX_FUNCTIONS = 20000
MAX_EXPORTS = 65536
INFO_EXPORTS = 64


def classify(source: Source | Reader) -> str:
    """pe, ne (16-bit Windows), le or lx (VxD, OS/2), dos (MZ only) or none (not an MZ executable)."""
    reader = source if isinstance(source, Reader) else Reader(source)
    head = reader.read(0, 64)
    if head[:2] != b"MZ":
        return "none"
    if len(head) < 64:
        return "dos"
    offset = u32(head, 0x3C)
    if offset < 4 or offset >= reader.size:
        return "dos"
    signature = reader.read(offset, 4)
    if signature == b"PE\0\0":
        return "pe"
    return {b"NE": "ne", b"LE": "le", b"LX": "lx"}.get(signature[:2], "dos")


class Section:
    __slots__ = ("name", "va", "vsize", "raw", "raw_size", "flags")

    def __init__(self, name: str, va: int, vsize: int, raw: int, raw_size: int, flags: int) -> None:
        self.name, self.va, self.vsize, self.raw, self.raw_size = name, va, vsize, raw, raw_size
        self.flags = flags

    def contains(self, rva: int) -> bool:
        return self.va <= rva < self.va + max(self.vsize, self.raw_size)


class PE:
    """One PE image. Headers are read at once; each table on first use."""

    def __init__(self, source: Source | Reader, *, size: int | None = None) -> None:
        self.r = source if isinstance(source, Reader) else Reader(source, size)
        self.problems: list[str] = []
        self._cache: dict[str, Any] = {}
        self._headers()

    def _headers(self) -> None:
        dos = self.r.exact(0, 64, "DOS header")
        if dos[:2] != b"MZ":
            raise PEError("not an MZ executable")
        self.pe_offset = u32(dos, 0x3C)
        if self.pe_offset < 4 or self.r.read(self.pe_offset, 4) != b"PE\0\0":
            raise PEError("no PE signature")
        coff = self.r.exact(self.pe_offset + 4, 20, "COFF header")
        fields = struct.unpack("<HHIIIHH", coff)
        self.machine_id, count, self.timestamp, symtab, nsyms, opt_size, self.characteristics = fields
        opt_at = self.pe_offset + 24
        magic = u16(self.r.exact(opt_at, 2, "optional header"), 0)
        if magic not in (0x10B, 0x20B):
            raise PEError(f"unknown optional header magic 0x{magic:x}")
        if opt_size < 72:
            raise PEError(f"optional header too small ({opt_size} bytes)")
        self.plus = magic == 0x20B
        dirs_at = 112 if self.plus else 96
        opt = self.r.exact(opt_at, min(opt_size, dirs_at + 128), "optional header")
        self.entry_rva = u32(opt, 16)
        self.image_base = int(struct.unpack_from("<Q", opt, 24)[0]) if self.plus else u32(opt, 28)
        self.file_alignment = u32(opt, 36)
        self.size_of_headers = u32(opt, 60)
        self.subsystem_id = u16(opt, 68)
        rva_count = u32(opt, dirs_at - 4) if len(opt) >= dirs_at else 0
        count_dirs = min(rva_count, 16, max(len(opt) - dirs_at, 0) // 8)
        self.dirs = [struct.unpack_from("<II", opt, dirs_at + 8 * i) for i in range(count_dirs)]
        self.dirs += [(0, 0)] * (16 - len(self.dirs))
        self.sections = self._sections(opt_at + opt_size, count, symtab, nsyms)

    def _sections(self, table: int, count: int, symtab: int, nsyms: int) -> list[Section]:
        if count > MAX_SECTIONS:
            self.problems.append(f"{count} sections; only the first {MAX_SECTIONS} are read")
            count = MAX_SECTIONS
        raw = self.r.read(table, 40 * count)
        if len(raw) < 40 * count:
            self.problems.append("the section table is truncated")
        strings = symtab + 18 * nsyms if symtab else 0
        result = []
        for i in range(len(raw) // 40):
            name_raw, vsize, va, raw_size, pointer = struct.unpack_from("<8sIIII", raw, 40 * i)
            name = name_raw.split(b"\0", 1)[0].decode("latin-1")
            if name.startswith("/") and name[1:].isdigit() and strings:
                try:
                    name = self.r.cstring(strings + int(name[1:]), 256)
                except PEError:
                    self.problems.append(f"section name {name} points outside the string table")
            aligned = pointer // 0x200 * 0x200 if self.file_alignment >= 0x200 else pointer
            result.append(Section(name, va, vsize, aligned, raw_size, u32(raw, 40 * i + 36)))
        return result

    @property
    def machine(self) -> str:
        return MACHINES.get(self.machine_id, f"0x{self.machine_id:04x}")

    @property
    def bits(self) -> int:
        return 64 if self.plus else 32

    @property
    def subsystem(self) -> str:
        return SUBSYSTEMS.get(self.subsystem_id, f"unknown-{self.subsystem_id}")

    @property
    def is_dll(self) -> bool:
        return bool(self.characteristics & FILE_DLL)

    def rva_to_offset(self, rva: int) -> int | None:
        for section in self.sections:
            if section.contains(rva):
                delta = rva - section.va
                return section.raw + delta if delta < section.raw_size else None
        if 0 <= rva < max(self.size_of_headers, 0x200) and rva < self.r.size:
            return rva
        return None

    def _at(self, rva: int, what: str) -> int:
        offset = self.rva_to_offset(rva)
        if offset is None:
            raise PEError(f"{what} at RVA 0x{rva:x} is outside the file")
        return offset

    def _table(self, key: str, build: Callable[[], Any], empty: Any) -> Any:
        if key not in self._cache:
            try:
                self._cache[key] = build()
            except PEError as exc:
                self.problems.append(f"{key}: {exc}")
                self._cache[key] = self._cache.pop(key + ".partial", empty)
        return self._cache[key]

    def _thunks(self, rva: int, *, va_based: bool = False) -> list[str | int]:
        size, top = (8, 1 << 63) if self.plus else (4, 1 << 31)
        offset = self._at(rva, "thunk table")
        found: list[str | int] = []
        while len(found) < MAX_FUNCTIONS:
            value = int.from_bytes(self.r.exact(offset + size * len(found), size, "thunk table"), "little")
            if value == 0:
                break
            if value & top:
                found.append(value & 0xFFFF)
                continue
            target = (value - self.image_base if va_based else value) & 0x7FFFFFFF
            found.append(self.r.cstring(self._at(target, "import name") + 2))
        return found

    def _import_list(self, key: str, index: int, entry: int) -> list[dict[str, Any]]:
        rva = self.dirs[index][0]
        result: list[dict[str, Any]] = []
        self._cache[key + ".partial"] = result
        if not rva:
            return result
        start, budget = self._at(rva, key), MAX_FUNCTIONS
        for i in range(MAX_IMPORT_DLLS):
            raw = self.r.exact(start + entry * i, entry, key)
            if entry == 20:
                lookup, _, _, name_rva, first = struct.unpack("<IIIII", raw)
                thunks, va_based = lookup or first, False
            else:
                attributes, name_rva, thunks = u32(raw, 0), u32(raw, 4), u32(raw, 16)
                va_based = not attributes & 1
                if va_based and name_rva:
                    name_rva, thunks = name_rva - self.image_base, thunks - self.image_base
            if not name_rva:
                break
            dll = self.r.cstring(self._at(name_rva, "DLL name"))
            functions: list[str | int] = []
            if thunks and budget > 0:
                try:
                    functions = self._thunks(thunks, va_based=va_based)[:budget]
                except PEError as exc:
                    self.problems.append(f"{key} of {dll}: {exc}")
            budget -= len(functions)
            result.append({"dll": dll, "functions": functions})
        return result

    def imports(self) -> list[dict[str, Any]]:
        """[{dll, functions}] from the import directory; a function is a name or an ordinal number."""
        build = functools.partial(self._import_list, "imports", DIR_IMPORT, 20)
        return list(self._table("imports", build, []))

    def delay_imports(self) -> list[dict[str, Any]]:
        """The same for the delay-load directory (data directory 13; compat-39)."""
        build = functools.partial(self._import_list, "delay_imports", DIR_DELAY_IMPORT, 32)
        return list(self._table("delay_imports", build, []))

    def _export_table(self) -> dict[str, int]:
        """{name: function RVA, or -1 when the slot is unreadable}."""
        table: dict[str, int] = {}
        self._cache["exports.partial"] = table
        rva = self.dirs[DIR_EXPORT][0]
        if not rva:
            return table
        head = self.r.exact(self._at(rva, "export directory"), 40, "export directory")
        functions, names, funcs_rva, names_rva, ords_rva = struct.unpack_from("<IIIII", head, 20)
        if names > MAX_EXPORTS:
            self.problems.append(f"{names} export names; only the first {MAX_EXPORTS} are read")
            names = MAX_EXPORTS
        if not names:
            return table
        name_rvas = self.r.exact(self._at(names_rva, "export names"), 4 * names, "export names")
        ordinals = self.r.exact(self._at(ords_rva, "export ordinals"), 2 * names, "export ordinals")
        for i in range(names):
            name = self.r.cstring(self._at(u32(name_rvas, 4 * i), "export name"))
            index, table[name] = u16(ordinals, 2 * i), -1
            slot = self.rva_to_offset(funcs_rva + 4 * index) if index < functions else None
            data = self.r.read(slot, 4) if slot is not None else b""
            if len(data) == 4:
                table[name] = u32(data, 0)
        return table

    def exports(self) -> list[str]:
        return list(self._table("exports", self._export_table, {}))

    def export_rva(self, name: str) -> int | None:
        rva = self._table("exports", self._export_table, {}).get(name, -1)
        return rva if rva > 0 else None

    def read_u32(self, rva: int) -> int | None:
        offset = self.rva_to_offset(rva)
        data = self.r.read(offset, 4) if offset is not None else b""
        return u32(data, 0) if len(data) == 4 else None

    def string_at_pointer(self, rva: int) -> str | None:
        """The string that a pointer-sized value at rva points to (a `char *` export)."""
        offset = self.rva_to_offset(rva)
        size = 8 if self.plus else 4
        data = self.r.read(offset, size) if offset is not None else b""
        if len(data) != size:
            return None
        target = self.rva_to_offset(int.from_bytes(data, "little") - self.image_base)
        try:
            return self.r.cstring(target, 260) if target is not None else None
        except PEError:
            return None

    def clr(self) -> dict[str, Any] | None:
        """The .NET runtime header (data directory 14; compat-39), or None for native code."""
        return self._table("clr", self._clr, None)

    def _clr(self) -> dict[str, Any] | None:
        rva = self.dirs[DIR_CLR][0]
        if not rva:
            return None
        head = self.r.exact(self._at(rva, "CLR header"), 20, "CLR header")
        _, major, minor, md_rva, _, flags = struct.unpack_from("<IHHIII", head)
        names = sorted(name for bit, name in CLR_FLAGS.items() if flags & bit)
        info: dict[str, Any] = {"runtime": f"{major}.{minor}", "flags": names}
        offset = self.rva_to_offset(md_rva) if md_rva else None
        root = self.r.read(offset, 16) if offset is not None else b""
        if len(root) == 16 and root[:4] == b"BSJB":
            text = self.r.read(offset + 16, min(u32(root, 12), 255))
            info["metadata_version"] = text.split(b"\0", 1)[0].decode("latin-1")
        return info

    def certificate(self) -> dict[str, int] | None:
        """The Authenticode table (data directory 4, a file offset), or None."""
        offset, size = self.dirs[DIR_SECURITY]
        if not offset or not size:
            return None
        if offset + size > self.r.size:
            self.problems.append("the certificate table runs past the end of the file")
        return {"offset": offset, "size": size}

    def image_end(self) -> int:
        """Where the headers and section data end; what follows is the overlay."""
        ends = [s.raw + s.raw_size for s in self.sections if s.raw_size]
        return min(max([self.size_of_headers, *ends]), self.r.size)

    def overlay(self) -> dict[str, int] | None:
        end = self.image_end()
        return {"offset": end, "size": self.r.size - end} if end < self.r.size else None

    def ep_bytes(self, count: int = 128) -> bytes:
        offset = self.rva_to_offset(self.entry_rva) if self.entry_rva else None
        return self.r.read(offset, count) if offset is not None else b""

    def resources(self) -> list[pe_resources.Entry]:
        return list(self._table("resources", lambda: pe_resources.walk(self), []))

    def version(self) -> dict[str, str]:
        """Version-resource strings (CompanyName, ProductName, FileVersion, ...) plus FixedFileVersion."""
        return dict(self._table("version", lambda: pe_resources.version_strings(self), {}))

    def manifest(self) -> str | None:
        return self._table("manifest", lambda: pe_resources.manifest(self), None)

    def icon(self) -> bytes | None:
        """The first group icon as .ico bytes (the icon Explorer shows for the file), or None."""
        return self._table("icon", lambda: pe_resources.icon(self), None)

    def info(self) -> dict[str, Any]:
        """A JSON-friendly summary (DESIGN 8.6 candidates); exports are capped at INFO_EXPORTS names."""
        exports = self.exports()
        return {
            "machine": self.machine,
            "pe": "PE32+" if self.plus else "PE32",
            "bits": self.bits,
            "subsystem": self.subsystem,
            "dll": self.is_dll,
            "characteristics": self.characteristics,
            "sections": [s.name for s in self.sections],
            "imports": [item["dll"] for item in self.imports()],
            "delay_imports": [item["dll"] for item in self.delay_imports()],
            "exports": exports[:INFO_EXPORTS],
            "exports_total": len(exports),
            "clr": self.clr(),
            "version": self.version() or None,
            "certificate": self.certificate(),
            "overlay": self.overlay(),
            "problems": list(self.problems),
        }


def export_names(data: Source) -> list[str]:
    """The names in a PE's export table, in table order. A PE without exports gives []; a file that is not
    a PE, or whose export table cannot be read completely, raises PEError, so a gate never passes on it."""
    return list(PE(data)._export_table())
