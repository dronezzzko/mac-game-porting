"""Bounded random access for the PE readers (pe.py, pe_resources.py): bytes or a read-only file, cached in
64 KiB pages, with a byte budget so that a hostile file cannot make a reader read without end."""

from __future__ import annotations

import os
import struct
from typing import Any, BinaryIO, Union

MAX_NAME = 512
PAGE = 65536
READ_BUDGET = 64 * 1024 * 1024
SEARCH_CHUNK = 4 * 1024 * 1024

Source = Union[bytes, bytearray, memoryview, BinaryIO]


class PEError(Exception):
    """The file is not a PE image, or its headers (or a table a caller insisted on) cannot be read."""


class Reader:
    """Random access to bytes or a read-only binary file, cached in 64 KiB pages, with a byte budget."""

    def __init__(self, source: Source, size: int | None = None, budget: int = READ_BUDGET) -> None:
        if isinstance(source, (bytes, bytearray, memoryview)):
            self._data: bytes | None = bytes(source)
            self._handle: Any = None
            self.size = len(self._data)
        else:
            self._data, self._handle = None, source
            self.size = size if size is not None else os.fstat(source.fileno()).st_size
        self.budget = budget
        self.used = 0
        self._pages: dict[int, bytes] = {}

    def _load(self, offset: int, size: int, counted: bool = True) -> bytes:
        if counted:
            self.used += size
            if self.used > self.budget:
                raise PEError(f"read budget of {self.budget} bytes exceeded")
        try:
            self._handle.seek(offset)
            return bytes(self._handle.read(size))
        except (OSError, ValueError) as exc:
            raise PEError(f"read failed at offset {offset}: {exc}") from exc

    def read(self, offset: int, size: int, counted: bool = True) -> bytes:
        """Up to size bytes at offset (fewer at the end of the file)."""
        if offset < 0 or size < 0:
            raise PEError(f"invalid read at offset {offset} ({size} bytes)")
        end = min(self.size, offset + size)
        if offset >= end:
            return b""
        if self._data is not None:
            return self._data[offset:end]
        if end - offset > 4 * PAGE or not counted:
            return self._load(offset, end - offset, counted)
        parts = []
        for page in range(offset // PAGE, (end - 1) // PAGE + 1):
            if page not in self._pages:
                if len(self._pages) >= 256:
                    self._pages.clear()
                self._pages[page] = self._load(page * PAGE, PAGE)
            parts.append(self._pages[page])
        start = offset % PAGE
        return b"".join(parts)[start : start + end - offset]

    def exact(self, offset: int, size: int, what: str) -> bytes:
        data = self.read(offset, size)
        if len(data) != size:
            raise PEError(f"{what} is truncated (offset {offset})")
        return data

    def cstring(self, offset: int, limit: int = MAX_NAME) -> str:
        data = self.read(offset, limit)
        end = data.find(b"\0")
        if end < 0:
            raise PEError(f"unterminated name at offset {offset}")
        return data[:end].decode("latin-1")

    def find(self, needle: bytes, start: int, end: int, limit: int) -> int:
        """The offset of the first needle that starts in [start, end), reading at most limit bytes (on
        top of the table budget); -1 if absent."""
        end = min(end, self.size, start + limit)
        pos = max(start, 0)
        while pos < end:
            chunk = self.read(pos, min(SEARCH_CHUNK, end - pos) + len(needle) - 1, counted=False)
            hit = chunk.find(needle)
            if hit >= 0 and pos + hit < end:
                return pos + hit
            pos += SEARCH_CHUNK
        return -1


def u16(data: bytes, at: int) -> int:
    return int(struct.unpack_from("<H", data, at)[0])


def u32(data: bytes, at: int) -> int:
    return int(struct.unpack_from("<I", data, at)[0])
