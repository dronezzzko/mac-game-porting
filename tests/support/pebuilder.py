"""Synthetic PE32/PE32+ files and Windows shortcuts for tests, written at test time (no binary is ever
committed, DESIGN 2.3).

build_pe() makes a loadable-looking image: DOS header and stub, COFF and optional headers, a .text
section (its start is the entry point), and on request an import table (.idata), a delay-load table
(.didat), an export table (.edata), a resource tree (.rsrc), a CLR header (.cormeta), extra sections
(names over 8 characters go to a COFF string table, as MinGW writes them), overlay bytes after the last
section, and a certificate table at the very end. build_mz() makes DOS-only or 16-bit (NE) executables.
write_tree() writes a whole fixture folder. The resource payload and shortcut builders live in winfiles and
are re-exported here.
"""

from __future__ import annotations

import os
import struct
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Union

from tests.support.winfiles import build_lnk, icon_resources, version_resource, version_resources

__all__ = [
    "RT_GROUP_ICON", "RT_ICON", "RT_MANIFEST", "RT_RCDATA", "RT_STRING", "RT_VERSION", "build_lnk",
    "build_mz", "build_pe", "icon_resources", "version_resource", "version_resources", "write_bytes",
    "write_pe", "write_tree",
]  # fmt: skip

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
ImportSpec = Union[Mapping[str, "list[str | int]"], Iterable[str], None]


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


def _as_mapping(spec: ImportSpec) -> dict[str, list[str | int]]:
    if spec is None:
        return {}
    if isinstance(spec, Mapping):
        return {dll: list(funcs) for dll, funcs in spec.items()}
    return {name: [DEFAULT_IMPORT] for name in spec}


def _names_blob(dlls: list[tuple[str, list[str | int]]], cursor: int) -> tuple[bytearray, list, list]:
    """Hint/name entries and DLL names placed from offset `cursor`: (blob, per-DLL entry offsets, names)."""
    blob, hints, names = bytearray(), [], []
    for _, funcs in dlls:
        offsets = []
        for func in funcs:
            if isinstance(func, int):
                offsets.append(None)
                continue
            entry = b"\0\0" + func.encode("ascii") + b"\0"
            entry += b"\0" * (len(entry) % 2)
            offsets.append(cursor + len(blob))
            blob += entry
        hints.append(offsets)
    for dll, _ in dlls:
        names.append(cursor + len(blob))
        blob += dll.encode("ascii") + b"\0"
    return blob, hints, names


def _thunk(func: str | int, offset: int | None, rva: int, plus: bool) -> int:
    if isinstance(func, int):
        return func | (1 << 63 if plus else 1 << 31)
    return rva + (offset or 0)


def _imports(imports: Mapping[str, list[str | int]], plus: bool) -> Builder:
    thunk, fmt = (8, "<Q") if plus else (4, "<I")
    dlls = list(imports.items())

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        descriptors = 20 * (len(dlls) + 1)
        lookup = sum((len(funcs) + 1) * thunk for _, funcs in dlls)
        cursor = descriptors + 2 * lookup
        blob, hints, names = _names_blob(dlls, cursor)
        buf = bytearray(cursor) + blob
        ilt, iat = descriptors, descriptors + lookup
        for index, (_, funcs) in enumerate(dlls):
            struct.pack_into("<IIIII", buf, 20 * index, rva + ilt, 0, 0, rva + names[index], rva + iat)
            for slot, (func, offset) in enumerate(zip(funcs, hints[index])):
                struct.pack_into(fmt, buf, ilt + slot * thunk, _thunk(func, offset, rva, plus))
                struct.pack_into(fmt, buf, iat + slot * thunk, _thunk(func, offset, rva, plus))
            ilt += (len(funcs) + 1) * thunk
            iat += (len(funcs) + 1) * thunk
        return bytes(buf), {1: (rva, descriptors), 12: (rva + descriptors + lookup, lookup)}

    return build


def _delay_imports(imports: Mapping[str, list[str | int]], plus: bool, va_base: int = 0) -> Builder:
    """RVA-based delay-load descriptors (Attributes = 1), as current linkers write them; with va_base, the
    old VA-based form (Attributes = 0, every address an image-base VA)."""
    thunk, fmt = (8, "<Q") if plus else (4, "<I")
    dlls = list(imports.items())

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        descriptors = 32 * (len(dlls) + 1)
        lookup = sum((len(funcs) + 1) * thunk for _, funcs in dlls)
        handles = 8 * len(dlls)
        cursor = descriptors + 2 * lookup + handles
        blob, hints, names = _names_blob(dlls, cursor)
        buf = bytearray(cursor) + blob
        names_at, iat = descriptors, descriptors + lookup
        for index, (_, funcs) in enumerate(dlls):
            handle = descriptors + 2 * lookup + 8 * index
            at = va_base + rva
            fields = (0 if va_base else 1, at + names[index], at + handle, at + iat, at + names_at, 0, 0, 0)
            struct.pack_into("<IIIIIIII", buf, 32 * index, *fields)
            for slot, (func, offset) in enumerate(zip(funcs, hints[index])):
                struct.pack_into(fmt, buf, names_at + slot * thunk, _thunk(func, offset, at, plus))
            names_at += (len(funcs) + 1) * thunk
            iat += (len(funcs) + 1) * thunk
        return bytes(buf), {13: (rva, descriptors)}

    return build


def _exports(
    dll_name: str, names: Iterable[str], values: Mapping[str, bytes], strings: Mapping[str, str], base: int,
    plus: bool,
) -> Builder:  # fmt: skip
    """Exports point at the start of .text (RVA 0x1000), except names in `values` (raw data) and `strings`
    (a pointer to a NUL-terminated string), whose data follows the export directory."""
    ordered = sorted(set(names) | set(values) | set(strings))

    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        count = len(ordered)
        functions, pointers, ordinals = 40, 40 + 4 * count, 40 + 8 * count
        text = bytearray(dll_name.encode("ascii") + b"\0")
        start = ordinals + 2 * count
        offsets = []
        for name in ordered:
            offsets.append(start + len(text))
            text += name.encode("ascii") + b"\0"
        buf = bytearray(start) + text
        directory_size = len(buf)
        buf += b"\0" * (_align(len(buf), 8) - len(buf))
        targets = {}
        for name in ordered:
            if name in values:
                targets[name] = rva + len(buf)
                buf += values[name] + b"\0" * (_align(len(values[name]), 8) - len(values[name]))
            elif name in strings:
                pointer_at = len(buf)
                buf += b"\0" * 8
                string_at = len(buf)
                buf += strings[name].encode("latin-1") + b"\0"
                buf += b"\0" * (_align(len(buf), 8) - len(buf))
                struct.pack_into("<Q" if plus else "<I", buf, pointer_at, base + rva + string_at)
                targets[name] = rva + pointer_at
        struct.pack_into(
            "<IIHHIIIIIII", buf, 0, 0, 0, 0, 0, rva + start, 1, count, count,
            rva + functions, rva + pointers, rva + ordinals,
        )  # fmt: skip
        for index, name in enumerate(ordered):
            struct.pack_into("<I", buf, functions + 4 * index, targets.get(name, SECTION_ALIGN))
            struct.pack_into("<I", buf, pointers + 4 * index, rva + offsets[index])
            struct.pack_into("<H", buf, ordinals + 2 * index, index)
        return bytes(buf), {0: (rva, directory_size)}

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


def _clr(version: str | None) -> Builder:
    def build(rva: int) -> tuple[bytes, dict[int, tuple[int, int]]]:
        metadata = b""
        if version is not None:
            text = version.encode("latin-1") + b"\0"
            text += b"\0" * (_align(len(text), 4) - len(text))
            metadata = struct.pack("<IHHII", 0x424A5342, 1, 1, 0, len(text)) + text
        md_rva = rva + 72 if metadata else 0
        header = struct.pack("<IHHIII52s", 72, 2, 5, md_rva, len(metadata), 1, b"")
        return header + metadata, {14: (rva, 72)}

    return build


def _section_names(names: list[str]) -> tuple[list[bytes], bytes]:
    """8-byte section names, with longer ones as "/<offset>" into a COFF string table (compat-58)."""
    table, encoded = bytearray(4), []
    for name in names:
        raw = name.encode("ascii")
        if len(raw) <= 8:
            encoded.append(raw)
            continue
        encoded.append(f"/{len(table)}".encode("ascii"))
        table += raw + b"\0"
    if len(table) == 4:
        return encoded, b""
    struct.pack_into("<I", table, 0, len(table))
    return encoded, bytes(table)


def build_pe(
    *,
    machine: str = "amd64",
    subsystem: str = "gui",
    dll: bool = False,
    pe32plus: bool | None = None,
    imports: ImportSpec = None,
    delay_imports: ImportSpec = None,
    delay_va: bool = False,
    exports: Iterable[str] | None = None,
    export_values: Mapping[str, bytes] | None = None,
    export_strings: Mapping[str, str] | None = None,
    dll_name: str = "synthetic.dll",
    resources: Iterable[tuple[ResourceKey, ResourceKey, int, bytes]] | None = None,
    sections: Iterable[tuple[str, bytes, int]] = (),
    clr: bool = False,
    clr_version: str | None = None,
    overlay: bytes = b"",
    certificate: bytes = b"",
    code: bytes | None = None,
    timestamp: int = 0,
) -> bytes:
    """A PE image. imports and delay_imports: {dll: [function name or ordinal, ...]} or DLL names (each
    importing one function). resources: (type, name, language, data) with int or str type/name. sections:
    extra (name, data, characteristics). code: the .text bytes, which start at the entry point."""
    plus = machine != "i386" if pe32plus is None else pe32plus
    base = (0x180000000 if dll else 0x140000000) if plus else (0x10000000 if dll else 0x400000)
    layout: list[tuple[str, Builder | bytes, int]] = [(".text", code or b"\xc3" * 16, CODE)]
    if imports:
        layout.append((".idata", _imports(_as_mapping(imports), plus), DATA))
    if delay_imports:
        layout.append(
            (".didat", _delay_imports(_as_mapping(delay_imports), plus, base if delay_va else 0), DATA)
        )
    if exports or export_values or export_strings:
        build = _exports(dll_name, exports or (), export_values or {}, export_strings or {}, base, plus)
        layout.append((".edata", build, RDATA))
    if resources:
        layout.append((".rsrc", _resources(resources), RDATA))
    if clr:
        layout.append((".cormeta", _clr(clr_version), RDATA))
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
    names, strings = _section_names([name for name, _, _ in layout])
    end_of_sections = raws[-1] + _align(sizes[-1], FILE_ALIGN)
    cert_at = _align(end_of_sections + len(strings) + len(overlay), 8)
    if certificate:
        directories[4] = (cert_at, len(certificate))
    image_size = _align(rvas[-1] + max(sizes[-1], 1), SECTION_ALIGN)
    code_size = sum(_align(s, FILE_ALIGN) for (_, _, f), s in zip(layout, sizes) if f & 0x20)
    data_size = sum(_align(s, FILE_ALIGN) for (_, _, f), s in zip(layout, sizes) if not f & 0x20)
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
    symtab = end_of_sections if strings else 0
    coff = struct.pack(
        "<HHIIIHH", MACHINES[machine], len(layout), timestamp, symtab, 0, opt_size, characteristics
    )
    table = b"".join(
        struct.pack("<8sIIIIIIHHI", name, max(size, 1), rva, _align(size, FILE_ALIGN), raw, 0, 0, 0, 0, flags)
        for name, (_, _, flags), size, rva, raw in zip(names, layout, sizes, rvas, raws)
    )
    image = _dos_header(PE_OFFSET) + b"PE\0\0" + coff + optional + table
    image += b"\0" * (headers - len(image))
    for body in bodies:
        image += body + b"\0" * (_align(len(body), FILE_ALIGN) - len(body))
    image += strings + overlay
    if certificate:
        image += b"\0" * (cert_at - len(image)) + certificate
    return bytes(image)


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


def write_tree(folder: str, files: Mapping[str, bytes | Mapping[str, Any] | None]) -> str:
    """Create folder with files: {relative path: bytes, build_pe() options, or None for a folder}."""
    os.makedirs(folder, exist_ok=True)
    for rel, content in files.items():
        path = os.path.join(folder, *rel.split("/"))
        if content is None:
            os.makedirs(path, exist_ok=True)
        elif isinstance(content, Mapping):
            write_pe(path, **content)
        else:
            write_bytes(path, content)
    return folder
