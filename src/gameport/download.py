"""Pinned downloads: curl with the DESIGN 3.2 flags into resumable .part files, then size and sha256.

Files fetched with curl get no quarantine (spike-18, rt-49). A network failure keeps the .part file for the
next run, which resumes it with `-C -` (NETWORK, 50); a size or sha256 mismatch deletes it (CHECKSUM_MISMATCH,
51). Mirrors are tried in order. Offline, files come only from the download cache or the folders given.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Iterable
from typing import Any

from gameport import filetree, layout, pins
from gameport.errors import GameportError
from gameport.log import redact

CURL = "/usr/bin/curl"
CURL_FLAGS = (
    "-fL", "--proto", "=https", "--tlsv1.2", "--retry", "5", "--retry-delay", "5", "--connect-timeout", "20",
    "--speed-limit", "1024", "--speed-time", "60", "-C", "-",
)  # fmt: skip
NO_SPACE = os.strerror(errno.ENOSPC)
GIB = 1024**3


def curl_argv(url: str, part: str) -> list[str]:
    return [CURL, *CURL_FLAGS, "-o", part, url]


def cached_path(root: str, sha256: str) -> str:
    return os.path.join(layout.downloads_dir(root), sha256)


def part_path(root: str, sha256: str) -> str:
    return cached_path(root, sha256) + ".part"


def matches(path: str, size: int, sha256: str) -> tuple[bool, str]:
    """(True, "") when path has exactly size bytes and that sha256; otherwise (False, why)."""
    try:
        actual = os.path.getsize(path)
    except OSError as exc:
        return False, f"cannot read {os.path.basename(path)}: {exc.strerror}"
    if actual != size:
        return False, f"{actual} bytes instead of {size}"
    digest = filetree.sha256_file(path, remember=True)
    if digest != sha256:
        return False, f"sha256 {digest} instead of {sha256}"
    return True, ""


def human_bytes(count: int) -> str:
    return f"{count / GIB:.1f} GB" if count >= GIB / 10 else f"{max(count, 0) / 1024**2:.0f} MB"


def require_space(host: Any, folder: str, needed: int, what: str) -> None:
    """The free-space pre-check (DISK_SPACE, 44) on the volume that holds folder."""
    free = host.free_bytes(folder)
    if free < needed:
        raise GameportError(
            "DISK_SPACE",
            f"{what} needs {human_bytes(needed)} free, and the volume has {human_bytes(free)}",
            evidence=[f"volume of {redact(folder, host.home)}: {free} bytes free, {needed} needed"],
            data={"needed_bytes": needed, "free_bytes": free},
        )


def is_no_space(text: str) -> bool:
    return NO_SPACE in text


def disk_full(host: Any, folder: str, what: str, evidence: list[str]) -> GameportError:
    """DISK_SPACE (44) for a copy or extraction that hit ENOSPC part-way."""
    free = host.free_bytes(folder)
    return GameportError(
        "DISK_SPACE",
        f"the volume ran out of space while {what} ({human_bytes(free)} free now)",
        evidence=evidence,
        data={"free_bytes": free},
    )


def _curl_lines(text: str, count: int = 4) -> list[str]:
    """curl's progress meter uses carriage returns; keep the last few real lines."""
    lines = [line.strip() for chunk in text.split("\n") for line in chunk.split("\r")]
    return [line for line in lines if line][-count:]


def _offline(item: dict[str, Any], dirs: Iterable[str], label: str, home: str) -> str:
    names = [item["sha256"], *dict.fromkeys(os.path.basename(u) for u in pins.urls(item))]
    rejected = []
    for folder in dirs:
        for name in names:
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            ok, why = matches(path, item["size"], item["sha256"])
            if ok:
                return path
            rejected.append(f"{redact(path, home)}: {why}")
    if rejected:
        raise GameportError(
            "UNPINNED_ARTIFACT",
            f"no file offered offline for {label} matches its pin in data/pins.json",
            evidence=rejected,
        )
    shown = ", ".join(redact(d, home) for d in dirs) or "nowhere"
    raise GameportError(
        "NETWORK",
        f"offline: {label} is not in the download cache or in {shown}",
        next_step="Put the pinned file into that folder, or rerun without --offline to download it.",
        data={"looked_for": names},
    )


def fetch(
    host: Any,
    root: str,
    item: dict[str, Any],
    *,
    offline_dirs: Iterable[str] | None = None,
    progress: bool = False,
    label: str | None = None,
) -> str:
    """The path of a verified copy of a pinned file: the download cache, an offline folder, or a new download.

    item needs "urls" (or "url"), "size" and "sha256". offline_dirs (even empty) means no network: the cache
    and those folders only. Raises NETWORK (50), CHECKSUM_MISMATCH (51), DISK_SPACE (44) or
    UNPINNED_ARTIFACT (57).
    """
    label = label or item.get("id") or os.path.basename(pins.urls(item)[0])
    size, sha256 = int(item["size"]), str(item["sha256"])
    cached, part = cached_path(root, sha256), part_path(root, sha256)
    if os.path.isfile(cached):
        if matches(cached, size, sha256)[0]:
            return cached
        host.remove(cached)
    if offline_dirs is not None:
        return _offline(item, list(offline_dirs), label, host.home)
    folder = host.makedirs(layout.downloads_dir(root))
    if host.dry_run:
        return cached
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    if have > size:
        host.remove(part)
        have = 0
    require_space(host, folder, size - have, f"downloading {label}")
    failures: list[str] = []
    mismatched = False
    for url in pins.urls(item):
        if not (os.path.isfile(part) and os.path.getsize(part) == size):
            result = host.run(curl_argv(url, part), host.system_env(), writes=[part], stream_stderr=progress)
            if not result.ok:
                if is_no_space(result.stderr) or host.free_bytes(folder) < size - _size(part):
                    require_space(host, folder, size - _size(part), f"downloading {label}")
                failures.append(f"{url}: curl rc {result.rc}")
                failures += [f"  {line}" for line in _curl_lines(result.stderr)]
                continue
        ok, why = matches(part, size, sha256)
        if ok:
            host.rename(part, cached, overwrite=True)
            return cached
        host.remove(part)
        mismatched = True
        failures.append(f"{url}: {why}")
    if mismatched:
        kept = os.path.isfile(part)
        left = "a later mirror's partial file is kept" if kept else "the partial file was deleted"
        raise GameportError(
            "CHECKSUM_MISMATCH",
            f"the download of {label} does not match its pin; {left}",
            evidence=failures,
            data={"sha256": sha256, "size": size},
        )
    raise GameportError(
        "NETWORK",
        f"could not download {label}; the partial file is kept, so a rerun resumes it",
        evidence=failures,
        data={"part": redact(part, host.home), "have_bytes": _size(part), "size": size},
    )


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0
