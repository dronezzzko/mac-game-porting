"""Root resolution and suitability, layout.json, config.json, the manifest and locks (DESIGN 4.1-4.4)."""

from __future__ import annotations

import contextlib
import copy
import itertools
import json
import os
import plistlib
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Callable

from gameport import __version__, layout
from gameport.errors import REPO_DIR, GameportError
from gameport.log import redact, utc_iso

ROOT_ENV = "GAMEPORT_ROOT"
DEFAULT_ROOT_PARTS = ("Library", "Application Support", "gameport")
DEFAULT_LAUNCHER_DIR = "~/Applications/Gameport"
LAYOUT_VERSION = 1
MANIFEST_SCHEMA = "gameport.manifest/1"
REFUSED_ROOT_CHARS = ("\n", '"', "\\")
SYNCED_HOME_DIRS = (("Library", "Mobile Documents"), ("Desktop",), ("Documents",))
ROOT_ENTRIES = frozenset(
    ("layout.json", "config.json", "manifest.json", "bin", "state", "cache", "helpers", "runtimes", "gptk",
     "engines", "bottles", "games", "logs", "mnt", "tmp", "crossover-bottles", ".DS_Store")
)  # fmt: skip
FINDER_FILE = ".DS_Store"
UNINSTALL_README = "README.txt"
UNINSTALL_README_START = "gameport was uninstalled on "
LEFT_FILES = {
    "state": re.compile(r"locks/[^/]+\.lock|journal/[^/]+\.jsonl"),
    "cache": re.compile(r"downloads/[0-9a-f]{64}(\.part)?"),
}
SHOWN_STRAYS = 5
LOCAL_FILESYSTEMS = ("apfs", "hfs")
DF = "/bin/df"
DISKUTIL = "/usr/sbin/diskutil"
GETCONF = "/usr/bin/getconf"
CACHE_DIR_VAR = "$DARWIN_USER_CACHE_DIR"
CONFIG_DEFAULTS: dict[str, Any] = {
    "schema": 1,
    "launcher_dir": DEFAULT_LAUNCHER_DIR,
    "default_engine": None,
    "no_gptk": False,
    "no_homebrew": False,
}
_ID = re.compile(r"[a-z0-9_][a-z0-9._+-]{0,127}")


def expand_home(path: str, home: str) -> str:
    if path == "~":
        return home
    if path.startswith("~/"):
        return os.path.join(home, path[2:])
    return path


def _within(path: str, base: str) -> bool:
    base = base.rstrip("/") or "/"
    return path == base or path.startswith(base + "/") or base == "/"


def default_root(home: str) -> str:
    return os.path.join(home, *DEFAULT_ROOT_PARTS)


def valid_id(value: str) -> bool:
    """The whole value is an id: fullmatch, so a trailing newline is never part of a valid one."""
    return bool(_ID.fullmatch(value or ""))


@dataclass
class RootInfo:
    path: str
    source: str
    default_path: str


def resolve_root(cli_root: str | None, environ: dict[str, str], home: str) -> RootInfo:
    """--root, then GAMEPORT_ROOT, then the default path (followed when setup --root made it a link)."""
    default = default_root(home)
    if cli_root:
        return RootInfo(os.path.abspath(expand_home(cli_root, home)), "flag", default)
    value = environ.get(ROOT_ENV)
    if value:
        return RootInfo(os.path.abspath(expand_home(value, home)), "env", default)
    if os.path.islink(default):
        return RootInfo(os.path.realpath(default), "default-link", default)
    return RootInfo(default, "default", default)


def _unsuitable(message: str, evidence: Any = None) -> GameportError:
    return GameportError("ROOT_UNSUITABLE", message, evidence=evidence)


def is_uninstall_readme(path: str) -> bool:
    """The README.txt that uninstall writes into a root that keeps bottles (DESIGN 4.5), told by its start."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read(len(UNINSTALL_README_START)) == UNINSTALL_README_START
    except (OSError, ValueError):
        return False


def _record(folder: str, name: str, *files: str) -> bool:
    if not valid_id(name) or os.path.islink(folder) or not os.path.isdir(folder):
        return False
    return any(os.path.isfile(path) and not os.path.islink(path) for path in files)


def game_record(root: str, name: str) -> bool:
    """games/<name> is gameport's record of a game: a valid id naming a folder that holds its recipe.json or
    local.json."""
    files = (layout.game_recipe(root, name), layout.game_local(root, name))
    return _record(layout.game_dir(root, name), name, *files)


def bottle_record(root: str, name: str) -> bool:
    """bottles/<name> is a gameport bottle: a valid id naming a folder that holds its bottle.json."""
    return _record(layout.bottle_dir(root, name), name, layout.bottle_json(root, name))


RECORDS: dict[str, Callable[[str, str], bool]] = {"bottles": bottle_record, "games": game_record}


def _raise(error: OSError) -> None:
    raise error


def _files(folder: str) -> Iterator[str]:
    """Every entry below folder that is not a folder (links included, never followed), less Finder's files."""
    for dirpath, dirnames, filenames in os.walk(folder, onerror=_raise):
        dirnames.sort()
        links = [name for name in dirnames if os.path.islink(os.path.join(dirpath, name))]
        for name in sorted(filenames + links):
            if name != FINDER_FILE:
                yield os.path.join(dirpath, name)


def stray_entries(path: str) -> Iterator[str]:
    """What an existing folder without layout.json holds that gameport itself never leaves in a root, as paths
    relative to it. gameport leaves empty folders of the DESIGN 4.2 layout, Finder's .DS_Store, an interrupted
    first setup's lock and journal files under state/, and what an uninstall that kept bottles leaves (4.5):
    its README.txt, bottles/<id> and games/<id> records, cache/downloads and crossover-bottles."""
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        readme = name == UNINSTALL_README and is_uninstall_readme(full)
        if readme or name in (FINDER_FILE, "crossover-bottles"):
            continue
        if name not in ROOT_ENTRIES or os.path.islink(full) or not os.path.isdir(full):
            yield name
        elif name in RECORDS:
            for child in sorted(os.listdir(full)):
                if child != FINDER_FILE and not RECORDS[name](path, child):
                    yield os.path.join(name, child)
        else:
            left = LEFT_FILES.get(name)
            for found in _files(full):
                inside = os.path.relpath(found, full)
                if left is None or not left.fullmatch(inside):
                    yield os.path.join(name, inside)


def check_root_path(path: str, home: str, repo: str = REPO_DIR) -> None:
    """The DESIGN 4.1 rules that need no volume probe; raises ROOT_UNSUITABLE (45).

    The write guard trusts the whole root, so the root may not hold the home folder, and an existing folder
    without layout.json must hold nothing but what gameport itself leaves in a root (stray_entries): not a
    game folder, not ~/Library, and not a folder of the user's whose names happen to match gameport's.
    """
    shown = redact(path, home)
    if any(ch in path for ch in REFUSED_ROOT_CHARS):
        raise _unsuitable(f"the root path {shown!r} contains a newline, a double quote or a backslash")
    candidates = {os.path.abspath(path), os.path.realpath(path)}
    for parts in SYNCED_HOME_DIRS:
        synced = os.path.join(home, *parts)
        for base in {synced, os.path.realpath(synced)}:
            if any(_within(c, base) for c in candidates):
                raise _unsuitable(f"{shown} is inside {redact(synced, home)}, which iCloud may sync or evict")
    for base in {repo, os.path.realpath(repo)}:
        if any(_within(c, base) for c in candidates):
            raise _unsuitable(f"{shown} is inside the gameport folder itself")
    if any(_within(h, c) for h in {os.path.abspath(home), os.path.realpath(home)} for c in candidates):
        raise _unsuitable(f"{shown} is your home folder or holds it: gameport needs a folder of its own")
    if os.path.exists(path) and not os.path.isdir(path):
        raise _unsuitable(f"{shown} exists and is not a folder")
    if os.path.isdir(path) and not os.path.isfile(os.path.join(path, "layout.json")):
        try:
            stray = list(itertools.islice(stray_entries(path), SHOWN_STRAYS))
        except OSError as exc:
            raise _unsuitable(f"{shown} cannot be read: {exc.strerror}") from exc
        if stray:
            raise _unsuitable(
                f"{shown} already holds files that are not gameport's: move them out of it (they are listed "
                "below), or choose a new or empty folder",
                evidence=[redact(os.path.join(path, name), home) for name in stray],
            )


def probe_volume(host: Any, path: str) -> dict[str, Any]:
    """Find the volume with `df -P`, then require a local APFS or HFS+ volume per `diskutil info -plist`."""
    shown = redact(path, host.home)
    probe = os.path.abspath(path)
    while not os.path.exists(probe):
        probe = os.path.dirname(probe)
    env = host.system_env()
    df = host.run([DF, "-P", probe], env, mutates=False)
    lines = [line for line in df.stdout.splitlines() if line.strip()]
    fields = lines[-1].split(None, 5) if df.ok and len(lines) >= 2 else []
    if len(fields) < 6:
        raise _unsuitable(f"could not identify the volume that holds {shown}", evidence=df.evidence())
    device, mount_point = fields[0], fields[5]
    info = host.run([DISKUTIL, "info", "-plist", mount_point], env, mutates=False)
    try:
        plist = plistlib.loads(info.stdout_bytes or info.stdout.encode("utf-8"))
    except Exception:
        plist = {}
    if not info.ok or not isinstance(plist, dict) or plist.get("Error"):
        reason = plist.get("ErrorMessage") if isinstance(plist, dict) else None
        raise _unsuitable(
            f"{shown} is not on a local disk ({device} at {mount_point})",
            evidence=[f"diskutil info rc {info.rc}: {reason or ' '.join(info.excerpt(2))}"],
        )
    filesystem = str(plist.get("FilesystemType", "")).lower()
    name = plist.get("FilesystemName") or filesystem or "unknown"
    if filesystem not in LOCAL_FILESYSTEMS:
        raise _unsuitable(
            f"{shown} is on a {name} volume ({mount_point}); gameport needs a local APFS or HFS+ volume",
            evidence=[f"FilesystemType: {filesystem or 'missing'}"],
        )
    if plist.get("WritableVolume") is False:
        raise _unsuitable(f"{shown} is on a read-only volume ({mount_point})")
    return {"device": device, "mount_point": mount_point, "filesystem": filesystem, "filesystem_name": name}


def check_root_suitable(host: Any, path: str, home: str, repo: str = REPO_DIR) -> dict[str, Any]:
    check_root_path(path, home, repo)
    return probe_volume(host, path)


def link_default_root(host: Any, custom_root: str, home: str) -> str:
    """setup --root DIR: create DIR and put a link to it at the default root path (DESIGN 0.4, 4.1)."""
    default = default_root(home)
    target = os.path.abspath(expand_home(custom_root, home))
    if os.path.realpath(target) == os.path.realpath(default):
        return default
    host.allow(target)
    host.allow(default, tree=False)
    if os.path.islink(default):
        if os.path.realpath(default) == os.path.realpath(target):
            return default
        raise GameportError(
            "CONFLICT",
            f"{redact(default, home)} already points at another root "
            f"({redact(os.path.realpath(default), home)})",
        )
    if os.path.lexists(default):
        raise GameportError("CONFLICT", f"a gameport root already exists at {redact(default, home)}")
    host.makedirs(target)
    host.symlink(target, default)
    return default


def unlink_default_root(host: Any, home: str, expected_target: str | None = None) -> bool:
    default = default_root(home)
    if not os.path.islink(default):
        return False
    if expected_target and os.path.realpath(default) != os.path.realpath(expected_target):
        return False
    host.allow(default, tree=False)
    return host.remove(default)


def pointer_script(repo: str) -> str:
    """The generated <root>/bin/gameport: two lines of POSIX sh that exec the checkout's bin/gameport."""
    target = os.path.join(repo, "bin", "gameport")
    quoted = "'" + target.replace("'", "'\\''") + "'"
    return f'#!/bin/sh\nexec {quoted} "$@"\n'


def pointer_target(path: str) -> str | None:
    """The checkout's bin/gameport that the pointer script at path execs, read as pointer_script writes it, or
    None when the file is not such a script or cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if len(lines) != 2 or lines[0] != "#!/bin/sh":
        return None
    try:
        words = shlex.split(lines[1])
    except ValueError:
        return None
    return words[1] if len(words) == 3 and words[0] == "exec" and words[2] == "$@" else None


def _read_ref(git_dir: str, common_dir: str, ref: str) -> str | None:
    for base in (git_dir, common_dir):
        candidate = os.path.join(base, ref)
        if os.path.isfile(candidate):
            with open(candidate, encoding="utf-8") as handle:
                return handle.read().strip() or None
    packed = os.path.join(common_dir, "packed-refs")
    if os.path.isfile(packed):
        with open(packed, encoding="utf-8") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
    return None


def git_commit(repo: str) -> str | None:
    """The checkout's HEAD commit, read from .git without running git (the CLT git is a shim)."""
    git_dir = os.path.join(repo, ".git")
    try:
        if os.path.isfile(git_dir):
            with open(git_dir, encoding="utf-8") as handle:
                text = handle.read().strip()
            if not text.startswith("gitdir:"):
                return None
            git_dir = os.path.normpath(os.path.join(repo, text[len("gitdir:") :].strip()))
        common_dir = git_dir
        common_file = os.path.join(git_dir, "commondir")
        if os.path.isfile(common_file):
            with open(common_file, encoding="utf-8") as handle:
                common_dir = os.path.normpath(os.path.join(git_dir, handle.read().strip()))
        with open(os.path.join(git_dir, "HEAD"), encoding="utf-8") as handle:
            head = handle.read().strip()
        if head.startswith("ref:"):
            return _read_ref(git_dir, common_dir, head[len("ref:") :].strip())
        return head or None
    except OSError:
        return None


class Manifest:
    """The install manifest (schema gameport.manifest/1); entries are added only after their step verified."""

    def __init__(self, state: State, data: dict[str, Any]) -> None:
        self.state = state
        self.data = data

    @property
    def entries(self) -> list[dict[str, Any]]:
        return self.data["entries"]

    def find(self, entry_id: str) -> dict[str, Any] | None:
        for entry in self.entries:
            if entry.get("id") == entry_id:
                return entry
        return None

    def add_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Add or replace (by id) an entry, then save; an absolute "path" becomes root-relative or ~/..."""
        if not isinstance(entry.get("id"), str) or not isinstance(entry.get("kind"), str):
            raise ValueError("a manifest entry needs string 'id' and 'kind'")
        if not isinstance(entry.get("owned"), bool):
            raise ValueError("a manifest entry needs a boolean 'owned'")
        item = copy.deepcopy(entry)
        if isinstance(item.get("path"), str) and os.path.isabs(item["path"]):
            item["path"] = self.state.manifest_path(item["path"])
        for index, existing in enumerate(self.entries):
            if existing.get("id") == item["id"]:
                self.entries[index] = item
                break
        else:
            self.entries.append(item)
        self.save()
        return item

    def remove_entry(self, entry_id: str) -> bool:
        before = len(self.entries)
        self.data["entries"] = [e for e in self.entries if e.get("id") != entry_id]
        if len(self.entries) == before:
            return False
        self.save()
        return True

    def owned_paths(self) -> list[str]:
        paths = []
        for entry in self.entries:
            if entry.get("owned") is True and isinstance(entry.get("path"), str):
                paths.append(self.state.expand_manifest_path(entry["path"]))
        return paths

    def save(self) -> None:
        self.data["schema"] = MANIFEST_SCHEMA
        self.data["tool"] = {"version": __version__, "repo_commit": git_commit(self.state.repo)}
        self.state.host.write_json(self.state.path("manifest.json"), self.data)


class State:
    """Everything under one root, bound to the host that may change it."""

    def __init__(self, root: str, host: Any, *, home: str, repo: str = REPO_DIR) -> None:
        self.root = os.path.abspath(root)
        self.host = host
        self.home = home
        self.repo = repo
        self._manifest: Manifest | None = None
        self._config: dict[str, Any] | None = None
        self._cache_dir: str | None = None

    def path(self, *parts: str) -> str:
        return os.path.join(self.root, *parts)

    def exists(self) -> bool:
        return os.path.isdir(self.root)

    def journal_dir(self) -> str:
        return self.path("state", "journal")

    def _read_json(self, path: str, what: str) -> Any:
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError) as exc:
            raise GameportError(
                "STATE_INVALID", f"{what} is unreadable: {exc}", evidence=[redact(path, self.home)]
            ) from exc

    def layout_version(self) -> int | None:
        path = self.path("layout.json")
        if not os.path.exists(path):
            return None
        data = self._read_json(path, "layout.json")
        version = data.get("layout") if isinstance(data, dict) else None
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise GameportError("STATE_INVALID", "layout.json is damaged", evidence=[json.dumps(data)[:200]])
        return version

    def check_layout(self) -> None:
        version = self.layout_version()
        if version is not None and version > LAYOUT_VERSION:
            raise GameportError(
                "STATE_INVALID",
                f"this root uses layout {version}, written by a newer gameport "
                f"(this one knows {LAYOUT_VERSION})",
                next_step="Update this gameport checkout, then rerun.",
            )

    def ensure_layout(self) -> bool:
        if self.layout_version() is not None:
            return False
        self.host.write_json(self.path("layout.json"), {"layout": LAYOUT_VERSION})
        return True

    def write_tool_pointer(self) -> str:
        return self.host.write_text(self.path("bin", "gameport"), pointer_script(self.repo), mode=0o755)

    def config(self) -> dict[str, Any]:
        if self._config is None:
            merged = copy.deepcopy(CONFIG_DEFAULTS)
            path = self.path("config.json")
            if os.path.exists(path):
                data = self._read_json(path, "config.json")
                if not isinstance(data, dict):
                    raise GameportError("STATE_INVALID", "config.json is not a JSON object")
                merged.update(data)
            self._config = merged
        return copy.deepcopy(self._config)

    def update_config(self, **changes: Any) -> dict[str, Any]:
        merged = self.config()
        merged.update(changes)
        self.host.write_json(self.path("config.json"), merged)
        self._config = copy.deepcopy(merged)
        return merged

    def launcher_dir(self) -> str:
        return os.path.abspath(expand_home(str(self.config()["launcher_dir"]), self.home))

    def manifest(self, reload: bool = False) -> Manifest:
        if self._manifest is None or reload:
            path = self.path("manifest.json")
            if os.path.exists(path):
                data = self._read_json(path, "manifest.json")
                if not isinstance(data, dict) or data.get("schema") != MANIFEST_SCHEMA:
                    raise GameportError("STATE_INVALID", f"manifest.json is not {MANIFEST_SCHEMA}")
                if not isinstance(data.get("entries"), list):
                    raise GameportError("STATE_INVALID", "manifest.json has no entry list")
            else:
                data = {
                    "schema": MANIFEST_SCHEMA,
                    "tool": {"version": __version__, "repo_commit": None},
                    "entries": [],
                }
            self._manifest = Manifest(self, data)
        return self._manifest

    def manifest_path(self, path: str) -> str:
        """A path as the manifest writes it: relative to the root, else ~/... under home, else absolute."""
        absolute = os.path.abspath(path)
        for base in (self.root, os.path.realpath(self.root)):
            if absolute != base and _within(absolute, base):
                return os.path.relpath(absolute, base)
        for base in (self.home, os.path.realpath(self.home)):
            if _within(absolute, base) and base != "/":
                rest = os.path.relpath(absolute, base)
                return "~" if rest == "." else "~/" + rest
        return absolute

    def expand_manifest_path(self, value: str) -> str:
        if value.startswith(CACHE_DIR_VAR):
            return os.path.join(self.darwin_user_cache_dir(), value[len(CACHE_DIR_VAR) :].lstrip("/"))
        if value == "~" or value.startswith("~/"):
            return expand_home(value, self.home)
        if os.path.isabs(value):
            return value
        return self.path(value)

    def darwin_user_cache_dir(self) -> str:
        if self._cache_dir is None:
            result = self.host.run([GETCONF, "DARWIN_USER_CACHE_DIR"], self.host.system_env(), mutates=False)
            value = result.stdout.strip()
            if not result.ok or not value.startswith("/"):
                raise GameportError(
                    "INTERNAL", "getconf DARWIN_USER_CACHE_DIR failed", evidence=result.evidence()
                )
            self._cache_dir = value.rstrip("/")
        return self._cache_dir

    def extra_allowed(self) -> list[str]:
        """The launcher folder and the manifest's owned paths, which the host's write guard reads lazily."""
        return [self.launcher_dir(), *self.manifest().owned_paths()]

    @contextlib.contextmanager
    def _lock(self, path: str, *, shared: bool, command: str, busy: str) -> Iterator[Any]:
        holder = json.dumps({"pid": os.getpid(), "command": command, "since": utc_iso()})
        lock = self.host.try_lock(path, shared=shared, holder=holder)
        if lock is None:
            raise GameportError(
                "LOCKED", busy, evidence=self._holder_evidence(path), data={"lock": redact(path, self.home)}
            )
        try:
            yield lock
        finally:
            lock.release()

    def _holder_evidence(self, path: str) -> list[str]:
        try:
            with open(path, encoding="utf-8") as handle:
                info = json.loads(handle.read() or "{}")
            return [f"held by pid {info['pid']} ({info['command']}) since {info['since']}"]
        except (OSError, ValueError, KeyError, TypeError):
            return [f"lock file: {redact(path, self.home)}"]

    def global_lock(self, command: str = "gameport") -> Any:
        """Exclusive lock for setup, runtime, gptk and uninstall operations; held elsewhere -> LOCKED (91)."""
        path = self.path("state", "locks", "global.lock")
        return self._lock(path, shared=False, command=command, busy="another gameport operation is running")

    def bottle_lock(self, bottle_id: str, *, shared: bool = False, command: str = "gameport") -> Any:
        """Exclusive to change a bottle, shared to launch it; a conflict -> LOCKED (91)."""
        if not valid_id(bottle_id):
            raise GameportError("USAGE", f"{bottle_id!r} is not a valid id")
        path = self.path("state", "locks", f"bottle-{bottle_id}.lock")
        busy = f"the bottle {bottle_id} is in use by another gameport command"
        return self._lock(path, shared=shared, command=command, busy=busy)
