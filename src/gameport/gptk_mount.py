"""Attach the user's image read-only at a private mount point under <root>/mnt, and always detach it.

`diskutil image attach --readOnly --mountOptions nobrowse --mountPoint` is the form hdiutil itself recommends
(spike-72, judge-10); `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint` is the fallback (spike-71).
Detaching uses `diskutil eject <mount point>`, else `hdiutil detach` (there is no `diskutil image detach`,
judge-10). A failed detach is only a warning: the next run detaches stale mounts first.
"""

from __future__ import annotations

import os
import shlex
from typing import Any

from gameport import layout
from gameport.errors import GameportError
from gameport.log import redact

DISKUTIL = "/usr/sbin/diskutil"
HDIUTIL = "/usr/bin/hdiutil"
ATTACH_TIMEOUT = 120
DETACH_TIMEOUT = 60
BUSY = "Resource busy"


def is_mount(path: str) -> bool:
    return os.path.ismount(path)


def _has_content(path: str) -> bool:
    try:
        return bool(os.listdir(path))
    except OSError:
        return False


def attached_at(host: Any, image: str) -> list[str]:
    """Where image is already attached, from `hdiutil info`: each block's `image-path` line, then
    tab-separated device lines whose third field is a mount point (build-106)."""
    result = host.run([HDIUTIL, "info"], host.system_env(), timeout=DETACH_TIMEOUT, mutates=False)
    found: list[str] = []
    current = None
    for line in result.stdout.splitlines() if result.ok else []:
        if line.startswith("===="):
            current = None
        elif line.startswith("image-path"):
            current = line.split(":", 1)[1].strip()
        elif current and os.path.realpath(current) == os.path.realpath(image) and line.startswith("/dev/"):
            fields = line.split("\t")
            if len(fields) >= 3 and fields[2].strip():
                found.append(fields[2].strip())
    return found


def attach(host: Any, image: str, mount_point: str) -> str:
    """Attach image at mount_point (stdin /dev/null, 120 s each); IMAGE_ATTACH_FAILED (55) if both fail."""
    host.makedirs(os.path.dirname(mount_point))
    env = host.system_env()
    evidence = []
    argv = [
        DISKUTIL,
        "image",
        "attach",
        "--readOnly",
        "--mountOptions",
        "nobrowse",
        "--mountPoint",
        mount_point,
        image,
    ]
    result = host.run(argv, env, timeout=ATTACH_TIMEOUT, writes=[mount_point])
    if result.ok and _has_content(mount_point):
        return "diskutil"
    evidence += result.evidence(4)
    detach(host, mount_point)
    host.makedirs(mount_point)
    argv = [HDIUTIL, "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mount_point, image]
    result = host.run(argv, env, timeout=ATTACH_TIMEOUT, writes=[mount_point])
    if result.ok and _has_content(mount_point):
        return "hdiutil"
    evidence += result.evidence(4)
    detach(host, mount_point)
    elsewhere = attached_at(host, image) if any(BUSY in line for line in evidence) else []
    if elsewhere:
        where = elsewhere[0]
        raise GameportError(
            "IMAGE_ATTACH_FAILED",
            f"{redact(image, host.home)} is already attached at {redact(where, host.home)}, so it cannot be "
            "attached read-only for the import",
            evidence=evidence,
            next_step=f"Eject it with Finder's eject button, or run `hdiutil detach {shlex.quote(where)}`, "
            "then run the import again.",
        )
    raise GameportError(
        "IMAGE_ATTACH_FAILED",
        f"{redact(image, host.home)} could not be attached read-only",
        evidence=evidence,
    )


def detach(host: Any, mount_point: str) -> list[str]:
    """Detach and remove the mount point; returns warnings instead of raising."""
    warnings = []
    if is_mount(mount_point):
        env = host.system_env()
        result = host.run([DISKUTIL, "eject", mount_point], env, timeout=DETACH_TIMEOUT, writes=[mount_point])
        if not result.ok or is_mount(mount_point):
            result = host.run(
                [HDIUTIL, "detach", mount_point], env, timeout=DETACH_TIMEOUT, writes=[mount_point]
            )
        if is_mount(mount_point):
            shown = redact(mount_point, host.home)
            warnings.append(
                f"could not detach {shown}; the next gptk import detaches it: {' '.join(result.excerpt(2))}"
            )
            return warnings
    if os.path.lexists(mount_point):
        try:
            host.remove(mount_point)
        except GameportError as err:
            warnings.append(err.message)
    return warnings


def detach_stale(host: Any, root: str) -> list[str]:
    """Detach and remove whatever an interrupted import left under <root>/mnt."""
    folder = os.path.dirname(layout.mnt_dir(root, "x"))
    if not os.path.isdir(folder):
        return []
    warnings = []
    for name in sorted(os.listdir(folder)):
        warnings += detach(host, os.path.join(folder, name))
    return warnings
