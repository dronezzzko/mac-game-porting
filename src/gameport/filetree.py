"""Per-entry records of a folder tree (sha256 for files, the target for links), never following a link.

Used for a runtime's files.json, a GPTK copy's import.json and an engine's overlay check (DESIGN 3.1, 6.3,
6.4).
"""

from __future__ import annotations

import hashlib
import os
import stat
from typing import Any, Callable

from gameport.errors import GameportError

QUARANTINE = "com.apple.quarantine"
XATTR = "/usr/bin/xattr"
CHUNK = 1 << 20
MAX_LINKS = 32
_verified: dict[tuple[str, int, int], str] = {}

Tree = dict[str, dict[str, Any]]


def sha256_file(path: str, *, remember: bool = False) -> str:
    """The sha256 of a file, read in 1 MiB chunks. remember=True reuses an earlier result for the same
    (path, size, mtime) in this process: for a download checked twice in one run, never for verification."""
    st = os.stat(path)
    key = (os.path.realpath(path), st.st_size, st.st_mtime_ns)
    if remember and key in _verified:
        return _verified[key]
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    _verified[key] = digest.hexdigest()
    return _verified[key]


def entry(path: str, *, hashes: bool = True) -> dict[str, Any] | None:
    """One record: {"type": "file", "size", "sha256"}, {"type": "link", "target"} or {"type": "dir"}."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode):
        return {"type": "link", "target": os.readlink(path)}
    if stat.S_ISDIR(st.st_mode):
        return {"type": "dir"}
    if not stat.S_ISREG(st.st_mode):
        return {"type": "other"}
    record: dict[str, Any] = {"type": "file", "size": st.st_size}
    if hashes:
        record["sha256"] = sha256_file(path)
    return record


def snapshot(top: str, *, hashes: bool = True, exclude: Callable[[str], bool] | None = None) -> Tree:
    """Every entry under top, keyed by its path relative to top ("/" separators); links are never followed."""
    tree: Tree = {}
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames.sort()
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, top).replace(os.sep, "/")
            if exclude is not None and exclude(rel):
                continue
            record = entry(full, hashes=hashes)
            if record is not None:
                tree[rel] = record
    return tree


def total_bytes(tree: Tree) -> int:
    return sum(int(r.get("size", 0)) for r in tree.values() if r.get("type") == "file")


def differences(expected: Tree, actual: Tree, *, extra: bool = True, hashes: bool = True) -> list[str]:
    """Human-readable differences: "missing X", "changed X", "type X", and with extra=True "extra X"."""
    found = []
    for rel in sorted(expected):
        want, got = expected[rel], actual.get(rel)
        if got is None:
            found.append(f"missing {rel}")
        elif want.get("type") != got.get("type"):
            found.append(f"type {rel}: {got.get('type')} instead of {want.get('type')}")
        elif want.get("type") == "link" and want.get("target") != got.get("target"):
            found.append(f"changed {rel}: link to {got.get('target')} instead of {want.get('target')}")
        elif want.get("type") == "file" and want.get("size") != got.get("size"):
            found.append(f"changed {rel}: {got.get('size')} bytes instead of {want.get('size')}")
        elif (
            hashes and want.get("type") == "file" and "sha256" in want and want["sha256"] != got.get("sha256")
        ):
            found.append(f"changed {rel}: sha256 differs")
    if extra:
        found += [f"extra {rel}" for rel in sorted(set(actual) - set(expected))]
    return found


class _Unresolved(Exception):
    """A link that is absolute, climbs above the top, dangles, or follows more than MAX_LINKS links."""


def escaping_links(tree: Tree) -> list[str]:
    """Links that cannot be shown to stay inside the recorded tree, as "path -> target".

    Each link is resolved against the tree as the kernel resolves it, not by its text alone: links met on the
    way are followed and ".." leaves the folder the path has really reached, so a chain such as `self -> .`
    with `out -> self/..` is caught. A link is reported when it or a link it passes through is absolute, when
    it climbs above the top, when it names an entry its recorded folder lacks (a dangling link; names match
    exactly as recorded), or when it follows more than MAX_LINKS links, where macOS stops with ELOOP
    (build-135). The verdict does not depend on where the tree sits, so it holds for a copy as well. A folder
    the tree does not record at all (a hand-made tree) is taken as written."""
    bad = []
    for rel, item in tree.items():
        if item.get("type") != "link":
            continue
        try:
            _follow(tree, rel.split("/")[:-1], str(item["target"]), [1])
        except _Unresolved:
            bad.append(f"{rel} -> {item['target']}")
    return bad


def _follow(tree: Tree, folder: list[str], target: str, followed: list[int]) -> list[str]:
    """Where target leads from folder (path parts below the top), following the tree's own links;
    followed counts the links of the whole lookup."""
    if os.path.isabs(target):
        raise _Unresolved
    parts = list(folder)
    for name in target.split("/"):
        here = tree.get("/".join(parts)) if parts else {"type": "dir"}
        if here is not None and here.get("type") != "dir":
            raise _Unresolved
        if name in ("", "."):
            continue
        if name == "..":
            if not parts:
                raise _Unresolved
            parts.pop()
            continue
        item = tree.get("/".join([*parts, name]))
        if item is not None and item.get("type") == "link":
            followed[0] += 1
            if followed[0] > MAX_LINKS:
                raise _Unresolved
            parts = _follow(tree, parts, str(item["target"]), followed)
        elif item is None and here is not None:
            raise _Unresolved
        else:
            parts.append(name)
    return parts


def changed_paths(diffs: list[str]) -> list[str]:
    """The relative paths named by differences(), in order."""
    return [line.split(" ", 1)[1].split(":", 1)[0] for line in diffs]


def quarantined(host: Any, top: str) -> list[str]:
    """Paths under top (top included) that carry com.apple.quarantine, from one `xattr -r -s` listing."""
    result = host.run([XATTR, "-r", "-s", top], host.system_env(), mutates=False)
    if not result.ok:
        raise GameportError("INTERNAL", "could not list extended attributes", evidence=result.evidence())
    found = []
    for line in result.stdout.splitlines():
        path, sep, name = line.rpartition(": ")
        if not sep:
            path, name = top, line
        if name.strip() == QUARANTINE:
            found.append(path)
    return sorted(set(found))


def clear_quarantine(host: Any, top: str) -> None:
    """`xattr -d -s com.apple.quarantine` on every entry under top, links themselves included (tool-16)."""
    for dirpath, dirnames, filenames in os.walk(top):
        for name in [*dirnames, *filenames]:
            host.remove_xattr(os.path.join(dirpath, name), QUARANTINE)
    host.remove_xattr(top, QUARANTINE)


def publish(host: Any, stage: str, final: str) -> None:
    """Rename a verified staging folder into place; an older copy is moved aside first, then removed."""
    host.makedirs(os.path.dirname(final))
    if not os.path.lexists(final):
        host.rename(stage, final)
        return
    old = stage + "-replaced"
    host.remove(old)
    host.rename(final, old)
    host.rename(stage, final)
    host.remove(old)
