"""Synthetic PE32/PE32+ files for tests, written at test time (no binary is ever committed, DESIGN 2.3).

build_pe() makes a loadable-looking image: DOS header and stub, COFF and optional headers, a .text
section, and on request an import table (.idata), an export table (.edata), a resource tree (.rsrc), a CLR
header (.cormeta), extra sections, and overlay bytes after the last section. build_mz() makes DOS-only or
16-bit (NE) executables.
"""

from __future__ import annotations

import os
import struct
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Union

MACHINES = {"i386": 0x014C, "amd64": 0x8664, "arm64": 0xAA64}
SUBSYSTEMS = {"native": 1, "gui": 2, "console": 3, "efi": 10}
RT_ICON, RT_STRING, RT_RCDATA, RT_GROUP_ICON, RT_VERSION, RT_MANIFEST = 3, 6, 10, 14, 16, 24
CODE = 0x60000020
RDATA = 0x40000040
DATA = 0xC0000040
FILE_ALIGN = 0x200
SECTION_ALIGN = 0x1000
PE_OFFSET = 0x80
DOS_STUB = bytes.fromhex("0e1fba0e00b409cd21b8014ccd21") + b"This program cannot be run in DOS mode.\r\r\n$"
DEFAULT_IMPORT = "Entry"

ResourceKey = Union[int, str]
Builder = Callable[[int], "tuple[bytes, dict[int, tuple[int, int]]]"]


def _align(value: int, to: int) -> int:
    return (value + to - 1) // to * to


def _dos_header(pe_offset: int) -> bytearray:
    header = bytearray(PE_OFFSET)
    header[0:2] = b"MZ"
    for offset, value in ((0x02, 0x90), (0x04, 3), (0x08, 4), (0x0C, 0xFFFF), (0x10, 0xB8), (0x18, 0x40)):
        struct.pack_into("<H", header, offset, value)
    struct.pack_into("<I", header, 0x3C, pe_offset)
    header[0x40 : 0x40 + len(DOS_STUB)] = DOS_STUB
    return header


def _imports(imports: Mapping[str, list[str]], plus: bool) -> Builder:
    thunk, fmt = (8, "<Q") if plus else (4, "<I")
    dlls = list(imports.items())

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        descriptors = 20 * (len(dlls) + 1)
        lookup = sum((len(funcs) + 1) * thunk for _, funcs in dlls)
        cursor = descriptors + 2 * lookup
        hints: list[list[int]] = []
        blob = bytearray()
        for _, funcs in dlls:
            offsets = []
            for func in funcs:
                entry = b"\0\0" + func.encode("ascii") + b"\0"
                entry += b"\0" * (len(entry) % 2)
                offsets.append(cursor + len(blob))
                blob += entry
            hints.append(offsets)
        names = []
        for dll, _ in dlls:
            names.append(cursor + len(blob))
            blob += dll.encode("ascii") + b"\0"
        buf = bytearray(cursor) + blob
        ilt, iat = descriptors, descriptors + lookup
        for index, (_, funcs) in enumerate(dlls):
            struct.pack_into("<IIIII", buf, 20 * index, rva + ilt, 0, 0, rva + names[index], rva + iat)
            for slot, offset in enumerate(hints[index]):
                struct.pack_into(fmt, buf, ilt + slot * thunk, rva + offset)
                struct.pack_into(fmt, buf, iat + slot * thunk, rva + offset)
            ilt += (len(funcs) + 1) * thunk
            iat += (len(funcs) + 1) * thunk
        return bytes(buf), {1: (rva, descriptors), 12: (rva + descriptors + lookup, lookup)}

    return build


def _exports(dll_name: str, names: Iterable[str]) -> Builder:
    """Every export points at the start of .text, which is always the first section (RVA 0x1000)."""
    ordered = sorted(names)

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        count = len(ordered)
        functions, pointers, ordinals = 40, 40 + 4 * count, 40 + 8 * count
        strings = bytearray(dll_name.encode("ascii") + b"\0")
        start = ordinals + 2 * count
        offsets = []
        for name in ordered:
            offsets.append(start + len(strings))
            strings += name.encode("ascii") + b"\0"
        buf = bytearray(start) + strings
        struct.pack_into(
            "<IIHHIIIIIII", buf, 0, 0, 0, 0, 0, rva + start, 1, count, count,
            rva + functions, rva + pointers, rva + ordinals,
        )  # fmt: skip
        for index in range(count):
            struct.pack_into("<I", buf, functions + 4 * index, SECTION_ALIGN)
            struct.pack_into("<I", buf, pointers + 4 * index, rva + offsets[index])
            struct.pack_into("<H", buf, ordinals + 2 * index, index)
        return bytes(buf), {0: (rva, len(buf))}

    return build


def _ordered(keys: Iterable[ResourceKey]) -> list[ResourceKey]:
    keys = list(keys)
    return sorted(k for k in keys if isinstance(k, str)) + sorted(k for k in keys if isinstance(k, int))


def _resources(resources: Iterable[tuple[ResourceKey, ResourceKey, int, bytes]]) -> Builder:
    tree: dict[ResourceKey, dict[ResourceKey, dict[int, bytes]]] = {}
    for kind, name, lang, data in resources:
        tree.setdefault(kind, {}).setdefault(name, {})[lang] = data

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        kinds = _ordered(tree)
        offset = 16 + 8 * len(kinds)
        kind_dir, name_dir, leaf, text, blob = {}, {}, {}, {}, {}
        for kind in kinds:
            kind_dir[kind], offset = offset, offset + 16 + 8 * len(tree[kind])
        for kind in kinds:
            for name in _ordered(tree[kind]):
                name_dir[(kind, name)], offset = offset, offset + 16 + 8 * len(tree[kind][name])
        for kind in kinds:
            for name in _ordered(tree[kind]):
                for lang in sorted(tree[kind][name]):
                    leaf[(kind, name, lang)], offset = offset, offset + 16
        for key in [k for k in kinds if isinstance(k, str)] + [
            n for k in kinds for n in tree[k] if isinstance(n, str)
        ]:
            if key not in text:
                text[key], offset = offset, offset + 2 + 2 * len(key)
        offset = _align(offset, 8)
        for key in leaf:
            blob[key], offset = offset, _align(offset + len(tree[key[0]][key[1]][key[2]]), 8)
        buf = bytearray(offset)

        def directory(at: int, keys: list[Any], child: Callable[[Any], int]) -> None:
            named = sum(isinstance(k, str) for k in keys)
            struct.pack_into("<IIHHHH", buf, at, 0, 0, 0, 0, named, len(keys) - named)
            for index, key in enumerate(keys):
                label = (0x80000000 | text[key]) if isinstance(key, str) else key
                struct.pack_into("<II", buf, at + 16 + 8 * index, label, child(key))

        directory(0, kinds, lambda k: 0x80000000 | kind_dir[k])
        for kind in kinds:
            directory(kind_dir[kind], _ordered(tree[kind]), lambda n, k=kind: 0x80000000 | name_dir[(k, n)])
            for name in _ordered(tree[kind]):
                langs = sorted(tree[kind][name])
                directory(name_dir[(kind, name)], langs, lambda lang, k=kind, n=name: leaf[(k, n, lang)])
        for (kind, name, lang), at in leaf.items():
            data = tree[kind][name][lang]
            struct.pack_into("<IIII", buf, at, rva + blob[(kind, name, lang)], len(data), 0, 0)
            buf[blob[(kind, name, lang)] : blob[(kind, name, lang)] + len(data)] = data
        for key, at in text.items():
            struct.pack_into("<H", buf, at, len(key))
            buf[at + 2 : at + 2 + 2 * len(key)] = key.encode("utf-16-le")
        return bytes(buf), {2: (rva, len(buf))}

    return build


def _clr(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
    header = struct.pack("<IHH8sII48s", 72, 2, 5, b"", 1, 0, b"")
    return header, {14: (rva, len(header))}


def build_pe(
    *,
    machine: str = "amd64",
    subsystem: str = "gui",
    dll: bool = False,
    pe32plus: bool | None = None,
    imports: Mapping[str, list[str]] | Iterable[str] | None = None,
    exports: Iterable[str] | None = None,
    dll_name: str = "synthetic.dll",
    resources: Iterable[tuple[ResourceKey, ResourceKey, int, bytes]] | None = None,
    sections: Iterable[tuple[str, bytes, int]] = (),
    clr: bool = False,
    overlay: bytes = b"",
    timestamp: int = 0,
) -> bytes:
    """A PE image. imports: {dll: [function, ...]} or DLL names (each importing one function). resources:
    (type, name, language, data) with int or str type/name. sections: extra (name, data, characteristics)."""
    plus = machine != "i386" if pe32plus is None else pe32plus
    if imports is not None and not isinstance(imports, Mapping):
        imports = {name: [DEFAULT_IMPORT] for name in imports}
    layout: list[tuple[str, Builder | bytes, int]] = [(".text", b"\xc3" * 16, CODE)]
    if imports:
        layout.append((".idata", _imports(imports, plus), DATA))
    if exports:
        layout.append((".edata", _exports(dll_name, exports), RDATA))
    if resources:
        layout.append((".rsrc", _resources(resources), RDATA))
    if clr:
        layout.append((".cormeta", _clr, RDATA))
    layout += list(sections)
    opt_size = 240 if plus else 224
    headers = _align(PE_OFFSET + 24 + opt_size + 40 * len(layout), FILE_ALIGN)
    sizes = [len(item if isinstance(item, bytes) else item(0)[0]) for _, item, _ in layout]
    rvas, raws = [SECTION_ALIGN], [headers]
    for size in sizes[:-1]:
        rvas.append(rvas[-1] + _align(max(size, 1), SECTION_ALIGN))
        raws.append(raws[-1] + _align(size, FILE_ALIGN))
    directories: dict[int, tuple[int, int]] = {}
    bodies = []
    for (_, item, _), rva in zip(layout, rvas):
        body, dirs = (item, {}) if isinstance(item, bytes) else item(rva)
        bodies.append(body)
        directories.update(dirs)
    image_size = _align(rvas[-1] + max(sizes[-1], 1), SECTION_ALIGN)
    code_size = sum(_align(s, FILE_ALIGN) for (_, _, f), s in zip(layout, sizes) if f & 0x20)
    data_size = sum(_align(s, FILE_ALIGN) for (_, _, f), s in zip(layout, sizes) if not f & 0x20)
    base = (0x180000000 if dll else 0x140000000) if plus else (0x10000000 if dll else 0x400000)
    dll_flags = 0x8160 if plus else 0x8140
    if plus:
        optional = struct.pack(
            "<HBBIIIIIQIIHHHHHHIIIIHHQQQQII", 0x20B, 14, 0, code_size, data_size, 0, rvas[0], rvas[0], base,
            SECTION_ALIGN, FILE_ALIGN, 6, 0, 0, 0, 6, 0, 0, image_size, headers, 0, SUBSYSTEMS[subsystem],
            dll_flags, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16,
        )  # fmt: skip
    else:
        optional = struct.pack(
            "<HBBIIIIIIIIIHHHHHHIIIIHHIIIIII", 0x10B, 14, 0, code_size, data_size, 0, rvas[0], rvas[0],
            rvas[1] if len(rvas) > 1 else 0, base, SECTION_ALIGN, FILE_ALIGN, 6, 0, 0, 0, 6, 0, 0, image_size,
            headers, 0, SUBSYSTEMS[subsystem], dll_flags, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16,
        )  # fmt: skip
    optional += b"".join(struct.pack("<II", *directories.get(i, (0, 0))) for i in range(16))
    characteristics = (0x0022 if plus else 0x0102) | (0x2000 if dll else 0)
    coff = struct.pack("<HHIIIHH", MACHINES[machine], len(layout), timestamp, 0, 0, opt_size, characteristics)
    table = b"".join(
        struct.pack("<8sIIIIIIHHI", name.encode("ascii")[:8], max(size, 1), rva, _align(size, FILE_ALIGN),
                    raw, 0, 0, 0, 0, flags)
        for (name, _, flags), size, rva, raw in zip(layout, sizes, rvas, raws)
    )  # fmt: skip
    image = _dos_header(PE_OFFSET) + b"PE\0\0" + coff + optional + table
    image += b"\0" * (headers - len(image))
    for body in bodies:
        image += body + b"\0" * (_align(len(body), FILE_ALIGN) - len(body))
    return bytes(image) + overlay


def build_mz(kind: str = "dos") -> bytes:
    """A DOS program (no PE header), or with kind="ne" a 16-bit Windows (NE) executable."""
    if kind == "dos":
        header = _dos_header(0)
        return bytes(header) + b"\xb8\x00\x4c\xcd\x21"
    if kind == "ne":
        return bytes(_dos_header(PE_OFFSET)) + b"NE" + b"\0" * 62
    raise ValueError(f"kind must be dos or ne, not {kind!r}")


def write_pe(path: str, **options: Any) -> str:
    """Write build_pe(**options) to path (folders are created) and return the path."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(build_pe(**options))
    return path


def write_bytes(path: str, data: bytes) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path
