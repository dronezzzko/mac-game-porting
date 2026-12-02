"""Temporary folders for tests: plain ones, and ones whose path holds a space and non-ASCII characters.

Every folder is removed when the test ends (write permission is restored first), and every path is returned
resolved (macOS temp folders live under /private/var/folders).
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import unittest
from dataclasses import dataclass

SPACED_LABEL = "gp root \u00e9 \u6f22\u5b57"


def remove_tree(path: str) -> None:
    if not os.path.lexists(path):
        return
    for dirpath, dirnames, _ in os.walk(path):
        for name in dirnames:
            child = os.path.join(dirpath, name)
            if not os.path.islink(child):
                os.chmod(child, stat.S_IMODE(os.lstat(child).st_mode) | 0o700)
    os.chmod(path, stat.S_IMODE(os.lstat(path).st_mode) | 0o700)
    shutil.rmtree(path, ignore_errors=True)


def make_dir(test: unittest.TestCase, label: str = "gp") -> str:
    """A new empty folder, deleted after the test; `label` starts its name."""
    path = os.path.realpath(tempfile.mkdtemp(prefix=f"{label}-"))
    test.addCleanup(remove_tree, path)
    return path


def spaced_unicode_dir(test: unittest.TestCase) -> str:
    """A new folder whose path contains a space, an accented letter and CJK characters."""
    return make_dir(test, SPACED_LABEL)


@dataclass
class Roots:
    base: str
    home: str
    root: str
    launcher_dir: str
    outside: str


def make_roots(test: unittest.TestCase, *, spaced: bool = False, create_root: bool = True) -> Roots:
    """A fake home (with Library/Application Support and Applications), a root inside the temp base, the
    default launcher folder path, and an `outside` folder that no host is allowed to change."""
    base = spaced_unicode_dir(test) if spaced else make_dir(test)
    home = os.path.join(base, "home")
    os.makedirs(os.path.join(home, "Library", "Application Support"))
    os.makedirs(os.path.join(home, "Applications"))
    root = os.path.join(base, "root")
    if create_root:
        os.makedirs(root)
    outside = os.path.join(base, "outside")
    os.makedirs(outside)
    return Roots(base, home, root, os.path.join(home, "Applications", "Gameport"), outside)


def tree_snapshot(path: str) -> dict[str, tuple[str, int, str]]:
    """{relative path: (kind, size, link target or "")} for every entry under path, links not followed."""
    result: dict[str, tuple[str, int, str]] = {}
    for dirpath, dirnames, filenames in os.walk(path):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, path)
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode):
                result[rel] = ("link", 0, os.readlink(full))
            elif stat.S_ISDIR(st.st_mode):
                result[rel] = ("dir", 0, "")
            else:
                with open(full, "rb") as handle:
                    result[rel] = ("file", st.st_size, handle.read().hex()[:64])
    return result
