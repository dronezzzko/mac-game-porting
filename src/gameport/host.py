"""THE seam: the only code that spawns processes or changes files, with the write guard (DESIGN 2.4)."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import stat
import subprocess
import tempfile
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Callable

from gameport import procs
from gameport.errors import GameportError
from gameport.log import redact

SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
INHERITED_ENV_KEYS = ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR")
CP = "/bin/cp"
XATTR = "/usr/bin/xattr"
KILLED_RC = -9
MISSING_RC = 127
NOT_EXECUTABLE_RC = 126


def test_sysroot(environ: Mapping[str, str]) -> str:
    """GAMEPORT_TEST_SYSROOT counts only when GAMEPORT_TEST=1 (the DESIGN 2.2 test seam)."""
    return environ.get("GAMEPORT_TEST_SYSROOT", "") if environ.get("GAMEPORT_TEST") == "1" else ""


@dataclass
class RunResult:
    argv: list[str]
    rc: int
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False
    dry_run: bool = False
    stdout_bytes: bytes = field(default=b"", repr=False)

    @property
    def ok(self) -> bool:
        return self.rc == 0 and not self.timed_out

    def excerpt(self, lines: int = 8) -> list[str]:
        return (self.stderr.strip() or self.stdout.strip()).splitlines()[-lines:]

    def evidence(self, lines: int = 8) -> list[str]:
        """rc and a short output excerpt, for GameportError(evidence=...)."""
        name = os.path.basename(self.argv[0]) if self.argv else "?"
        return [f"{name} rc {self.rc}" + (" (timed out)" if self.timed_out else ""), *self.excerpt(lines)]


class HostLock:
    """A held flock; release() (or leaving the with-block) unlocks it."""

    def __init__(self, fd: int | None, path: str, shared: bool) -> None:
        self.fd, self.path, self.shared = fd, path, shared

    def release(self) -> None:
        if self.fd is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None

    def __enter__(self) -> HostLock:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def _entry_path(path: str) -> str:
    """The directory entry itself: the real parent folder plus the last name, never following a final link."""
    path = os.path.abspath(path)
    if path == "/":
        return path
    parent, name = os.path.split(path.rstrip("/"))
    return os.path.join(os.path.realpath(parent), name)


def _inside(path: str, base: str, tree: bool) -> bool:
    return path == base or (tree and path.startswith(base.rstrip("/") + "/"))


class Host:
    """Runs argv lists with an explicit environment and makes every guarded file-system change.

    The guard allows the root, the launcher folder, anything added with allow(), and whatever `provider()`
    returns (the CLI passes the launcher folder from config.json plus the manifest's owned paths).
    In dry-run mode every change is recorded in `planned` instead of being made.
    """

    def __init__(
        self,
        *,
        root: str | None = None,
        launcher_dir: str | None = None,
        allowed: Iterable[str] = (),
        provider: Callable[[], Iterable[str]] | None = None,
        dry_run: bool = False,
        logger: Any = None,
        home: str | None = None,
        environ: Mapping[str, str] | None = None,
        sysroot: str = "",
    ) -> None:
        self.environ = dict(os.environ if environ is None else environ)
        self.home = home or self.environ.get("HOME") or os.path.expanduser("~")
        self.dry_run = dry_run
        self.logger = logger
        self.sysroot = sysroot.rstrip("/")
        self.provider = provider
        self.planned: list[dict[str, Any]] = []
        self._allowed: list[tuple[str, bool]] = []
        for path in (root, launcher_dir, *allowed):
            if path:
                self.allow(path)

    def allow(self, path: str, tree: bool = True) -> None:
        """Let this host change a folder tree, or with tree=False one exact entry (such as a link)."""
        self._allowed.append((os.path.abspath(os.fspath(path)), tree))

    def allowed_paths(self) -> list[str]:
        return [p for p, _ in self._allowed] + [
            os.path.abspath(p) for p in (self.provider() if self.provider else ())
        ]

    def _is_allowed(self, path: str) -> bool:
        bases = [(os.path.realpath(p), tree) for p, tree in self._allowed]
        bases += [(_entry_path(p), False) for p, tree in self._allowed if not tree]
        if any(_inside(path, base, tree) for base, tree in bases):
            return True
        return self.provider is not None and any(
            _inside(path, os.path.realpath(p), True) for p in self.provider()
        )

    def _refuse(self, path: str, resolved: str) -> GameportError:
        shown, real = redact(path, self.home), redact(resolved, self.home)
        message = (
            f"refused to change {shown}: it is outside the gameport root, the launcher folder "
            "and the paths the manifest owns"
        )
        return GameportError(
            "WRITE_REFUSED",
            message,
            evidence=[f"path: {shown}", f"resolves to: {real}"],
            data={"path": shown},
        )

    def guard(self, path: str) -> str:
        """For changes that follow links: the entry and its resolved target must both be allowed. The raw
        path is resolved as the kernel does too (a `..` after a link), since run() passes it on unchanged."""
        raw = os.fspath(path)
        path = os.path.abspath(raw)
        for candidate in (_entry_path(path), os.path.realpath(path), os.path.realpath(raw)):
            if not self._is_allowed(candidate):
                raise self._refuse(path, candidate)
        return os.path.realpath(path)

    def guard_entry(self, path: str) -> str:
        """For changes to the entry itself (remove, rename, link, xattr -s): links are never followed."""
        path = os.path.abspath(os.fspath(path))
        entry = _entry_path(path)
        if not self._is_allowed(entry):
            raise self._refuse(path, entry)
        return entry

    def _begin(self, op: str, path: str, *, entry: bool = False, **details: Any) -> bool:
        """Guard one change; False in dry-run mode, where the change is only recorded."""
        (self.guard_entry if entry else self.guard)(path)
        if self.dry_run:
            self._plan(op, path=path, **details)
            return False
        return True

    def _log(self, message: str, level: str = "info") -> None:
        if self.logger is not None:
            self.logger.write(redact(message, self.home), level)

    def _plan(self, op: str, **details: Any) -> None:
        self.planned.append({"op": op, **{k: v for k, v in details.items() if v is not None}})
        self._log(f"dry-run: {op} " + json.dumps(details, ensure_ascii=False, default=str))

    def system_env(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        """The host's HOME, USER, LOGNAME, LANG, LC_* and TMPDIR, plus PATH=/usr/bin:/bin:/usr/sbin:/sbin."""
        env = {k: v for k, v in self.environ.items() if k in INHERITED_ENV_KEYS or k.startswith("LC_")}
        env["PATH"] = SYSTEM_PATH
        env.update(extra or {})
        return env

    def run(
        self,
        argv: Sequence[Any],
        env: Mapping[str, str],
        cwd: str | None = None,
        timeout: float | None = None,
        stdin: str | bytes | None = None,
        check: bool | str = False,
        *,
        mutates: bool = True,
        writes: Iterable[str] = (),
        stream_stderr: bool = False,
    ) -> RunResult:
        """Run an argv list (never a shell string) with exactly `env`; nothing is inherited.

        check=True, or an exit-code name, raises GameportError when rc != 0. mutates=False marks a read-only
        probe, which still runs in dry-run mode (other commands are only recorded there). `writes` names the
        paths the command will create or change (an extraction folder, a download file): each must pass the
        write guard before the command starts. A timeout kills the process (rc -9, timed_out); a missing
        program gives rc 127.
        """
        argv = self._prepare(argv, env)
        targets = [self.guard(path) for path in writes]
        if self.dry_run and mutates:
            self._plan("run", argv=argv, cwd=cwd, writes=targets or None)
            return RunResult(argv, 0, dry_run=True)
        shown = " ".join(json.dumps(a, ensure_ascii=False) for a in argv)
        self._log(f"run {shown}" + (f" cwd={json.dumps(cwd, ensure_ascii=False)}" if cwd else ""))
        start = time.monotonic()
        rc, out, err, timed_out = self._spawn(argv, dict(env), cwd, timeout, stdin, stream_stderr)
        result = RunResult(argv, rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
        result.duration, result.timed_out, result.stdout_bytes = time.monotonic() - start, timed_out, out
        self._log(f"rc={rc} duration={result.duration:.2f}s" + (" timed-out" if timed_out else ""))
        if check and not result.ok:
            name = check if isinstance(check, str) else "INTERNAL"
            raise GameportError(
                name, f"{os.path.basename(argv[0])} failed (rc {rc})", evidence=result.evidence()
            )
        return result

    def _prepare(self, argv: Sequence[Any], env: Mapping[str, str]) -> list[str]:
        if isinstance(argv, (str, bytes)) or not argv:
            raise TypeError("argv must be a non-empty list of strings; shell strings are never run")
        argv = [os.fspath(a) for a in argv]
        if not all(isinstance(a, str) for a in argv):
            raise TypeError(f"argv items must be strings: {argv!r}")
        if env is None or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
            raise TypeError("env must be an explicit dict of strings; nothing is inherited")
        if self.sysroot and argv[0].startswith("/"):
            argv[0] = self.sysroot + argv[0]
        return argv

    def spawn(
        self,
        argv: Sequence[Any],
        env: Mapping[str, str],
        cwd: str | None = None,
        *,
        stdout_path: str | None = None,
        stderr_path: str | None = None,
        writes: Iterable[str] = (),
    ) -> procs.HostProcess:
        """Start argv without waiting for it (a game, a windowed installer, a store client).

        argv and env follow run(). stdout_path and stderr_path are log files, appended to and guarded like
        every write; `writes` names other paths the program will change. The process gets its own session,
        so a Ctrl-C in the terminal does not reach it. In dry-run mode nothing starts; the handle reports 0.
        """
        argv = self._prepare(argv, env)
        logs = [self.guard(path) for path in (stdout_path, stderr_path) if path is not None]
        targets = [self.guard(path) for path in writes]
        if self.dry_run:
            self._plan("spawn", argv=argv, cwd=cwd, writes=(logs + targets) or None)
            return procs.HostProcess(argv, procs.FinishedProcess(0, "dry run"), [])
        shown = " ".join(json.dumps(a, ensure_ascii=False) for a in argv)
        self._log(f"spawn {shown}" + (f" cwd={json.dumps(cwd, ensure_ascii=False)}" if cwd else ""))
        process = self._popen(argv, dict(env), cwd, stdout_path, stderr_path)
        self._log(f"spawned pid={process.pid}" if process.pid else f"spawn failed rc={process.returncode}")
        return process

    def _popen(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: str | None,
        stdout_path: str | None,
        stderr_path: str | None,
    ) -> procs.HostProcess:
        """The one non-blocking subprocess call; FakeHost replaces it."""
        return procs.start(argv, env, cwd, stdout_path, stderr_path)

    def _spawn(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: str | None,
        timeout: float | None,
        stdin: str | bytes | None,
        stream_stderr: bool,
    ) -> tuple[int, bytes, bytes, bool]:
        """The one subprocess call; FakeHost replaces it. Returns (rc, stdout, stderr, timed_out)."""
        data = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
        options: dict[str, Any] = {"stdin": subprocess.DEVNULL} if data is None else {"input": data}
        options.update(env=env, cwd=cwd, timeout=timeout, stdout=subprocess.PIPE, close_fds=True, check=False)
        options["stderr"] = None if stream_stderr else subprocess.PIPE
        try:
            proc = subprocess.run(argv, **options)
        except subprocess.TimeoutExpired as exc:
            return KILLED_RC, exc.stdout or b"", exc.stderr or b"", True
        except FileNotFoundError as exc:
            return MISSING_RC, b"", str(exc).encode(), False
        except PermissionError as exc:
            return NOT_EXECUTABLE_RC, b"", str(exc).encode(), False
        return proc.returncode, proc.stdout or b"", proc.stderr or b"", False

    def makedirs(self, path: str, mode: int = 0o755) -> str:
        path = os.path.abspath(os.fspath(path))
        if os.path.isdir(path):
            self.guard(path)
        elif self._begin("makedirs", path):
            os.makedirs(path, mode, exist_ok=True)
            self._log(f"mkdir {path}")
        return path

    def write_bytes(self, path: str, data: bytes, mode: int = 0o644) -> str:
        """Atomic: temp file in the same folder, fsync, os.replace. A link at path is replaced, not used."""
        path = os.path.abspath(os.fspath(path))
        parent = os.path.dirname(path)
        self.guard(parent)
        if not self._begin("write", path, entry=True, bytes=len(data)):
            return path
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, mode)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        with contextlib.suppress(OSError):
            folder = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
        self._log(f"write {path} ({len(data)} bytes)")
        return path

    def write_text(self, path: str, text: str, mode: int = 0o644) -> str:
        return self.write_bytes(path, text.encode("utf-8"), mode)

    def write_json(self, path: str, obj: Any, mode: int = 0o644) -> str:
        return self.write_text(path, json.dumps(obj, indent=2, ensure_ascii=False) + "\n", mode)

    def open_append(self, path: str) -> Any:
        """A text handle for appending (logs, journals); the folder is created if needed. Not for dry runs."""
        path = os.path.abspath(os.fspath(path))
        self.guard(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return open(path, "a", encoding="utf-8")

    def append_text(self, path: str, text: str) -> None:
        path = os.path.abspath(os.fspath(path))
        if self._begin("append", path, bytes=len(text)):
            with self.open_append(path) as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())

    def copy_tree_clone(self, src: str, dst: str) -> RunResult:
        """Copy src's contents into the new folder dst: `cp -c -R` (APFS clone) on one volume, else `cp -R`.

        The caller checks the result and removes a partial dst on failure."""
        src, dst = os.path.abspath(os.fspath(src)), os.path.abspath(os.fspath(dst))
        self.guard(dst)
        if os.path.lexists(dst):
            raise GameportError("CONFLICT", f"{redact(dst, self.home)} already exists")
        parent = self.makedirs(os.path.dirname(dst))
        flags = ["-c", "-R"] if self._same_volume(src, parent) else ["-R"]
        return self.run([CP, *flags, src.rstrip("/") + "/", dst], self.system_env(), writes=[dst])

    @staticmethod
    def _same_volume(src: str, folder: str) -> bool:
        return os.path.isdir(folder) and os.stat(src).st_dev == os.stat(folder).st_dev

    def rename(self, src: str, dst: str, overwrite: bool = False) -> str:
        src, dst = os.path.abspath(os.fspath(src)), os.path.abspath(os.fspath(dst))
        self.guard_entry(src)
        if not overwrite and os.path.lexists(dst):
            raise GameportError("CONFLICT", f"{redact(dst, self.home)} already exists")
        if self._begin("rename", dst, entry=True, src=src):
            os.rename(src, dst)
            self._log(f"rename {src} -> {dst}")
        return dst

    def symlink(self, target: str, link: str, replace: bool = False) -> str:
        """Create link -> target (atomically replacing an existing link when replace=True)."""
        link = os.path.abspath(os.fspath(link))
        self.guard_entry(link)
        exists = os.path.lexists(link)
        if exists and not (replace and os.path.islink(link)):
            raise GameportError("CONFLICT", f"{redact(link, self.home)} already exists")
        tmp = None
        if exists:
            name = f".{os.path.basename(link)}.{os.getpid()}.tmp"
            tmp = self.guard_entry(os.path.join(os.path.dirname(link), name))
        if self._begin("symlink", link, entry=True, target=target):
            if tmp is None:
                os.symlink(target, link)
            else:
                os.symlink(target, tmp)
                os.replace(tmp, link)
            self._log(f"symlink {link} -> {target}")
        return link

    def chmod_tree_readonly(self, path: str) -> None:
        """Remove every write bit under path; links are skipped, never followed."""
        path = os.path.abspath(os.fspath(path))
        if not self._begin("chmod-readonly", path):
            return
        tops = [path] if os.path.isdir(path) and not os.path.islink(path) else []
        items = [path] + [os.path.join(d, n) for top in tops for d, ds, fs in os.walk(top) for n in ds + fs]
        for item in items:
            st = os.lstat(item)
            if not stat.S_ISLNK(st.st_mode):
                os.chmod(item, stat.S_IMODE(st.st_mode) & ~0o222)
        self._log(f"chmod a-w {path}")

    def chmod_tree_user_writable(self, path: str) -> None:
        """Give the owner write permission on everything under path (folders also read and search, which
        writing into them needs); links are skipped, never followed. The mirror of chmod_tree_readonly, for a
        copy gameport made of a read-only source."""
        path = os.path.abspath(os.fspath(path))
        if not self._begin("chmod-user-writable", path):
            return
        tops = [path] if os.path.isdir(path) and not os.path.islink(path) else []
        items = [path] + [os.path.join(d, n) for top in tops for d, ds, fs in os.walk(top) for n in ds + fs]
        for item in items:
            st = os.lstat(item)
            if stat.S_ISLNK(st.st_mode):
                continue
            wanted = stat.S_IWUSR | (stat.S_IRUSR | stat.S_IXUSR if stat.S_ISDIR(st.st_mode) else 0)
            if stat.S_IMODE(st.st_mode) & wanted != wanted:
                os.chmod(item, stat.S_IMODE(st.st_mode) | wanted)
        self._log(f"chmod u+w {path}")

    def remove(self, path: str) -> bool:
        """Delete path; False if absent. Links are removed themselves, never followed; mounts are refused."""
        path = os.path.abspath(os.fspath(path))
        self.guard_entry(path)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            return False
        if stat.S_ISDIR(st.st_mode):
            self._refuse_mounts(path, st.st_dev)
        if not self._begin("remove", path, entry=True):
            return True
        if stat.S_ISDIR(st.st_mode):
            self._rmtree(path, st.st_dev)
        else:
            os.unlink(path)
        self._log(f"remove {path}")
        return True

    def _is_mount(self, path: str) -> bool:
        return os.path.ismount(path)

    def _refuse_mounts(self, top: str, device: int) -> None:
        mounts = [top] if self._is_mount(top) else []
        for dirpath, dirnames, _ in os.walk(top):
            for child in (os.path.join(dirpath, name) for name in dirnames):
                st = os.lstat(child)
                if stat.S_ISDIR(st.st_mode) and (st.st_dev != device or self._is_mount(child)):
                    mounts.append(child)
        if mounts:
            shown = [redact(m, self.home) for m in mounts]
            message = (
                f"refused to delete {redact(top, self.home)}: it holds a mounted volume; detach it first"
            )
            raise GameportError("CONFLICT", message, evidence=[f"mount point: {m}" for m in shown])

    def _rmtree(self, top: str, device: int) -> None:
        st = os.lstat(top)
        if st.st_dev != device:
            raise GameportError(
                "CONFLICT", f"refused to delete into another volume at {redact(top, self.home)}"
            )
        if stat.S_IMODE(st.st_mode) & 0o700 != 0o700:
            os.chmod(top, stat.S_IMODE(st.st_mode) | 0o700)
        with os.scandir(top) as entries:
            children = list(entries)
        for entry in children:
            if entry.is_dir(follow_symlinks=False):
                self._rmtree(entry.path, device)
            else:
                os.unlink(entry.path)
        os.rmdir(top)

    def set_xattr(self, path: str, name: str, value: str, recursive: bool = False) -> RunResult:
        path = os.path.abspath(os.fspath(path))
        self.guard_entry(path)
        argv = [XATTR, "-w", *(["-r"] if recursive else []), "-s", name, value, path]
        return self.run(argv, self.system_env(), check="INTERNAL")

    def remove_xattr(self, path: str, name: str, recursive: bool = False) -> RunResult:
        """Remove an attribute; one that is already absent counts as success."""
        path = os.path.abspath(os.fspath(path))
        self.guard_entry(path)
        result = self.run([XATTR, "-d", *(["-r"] if recursive else []), "-s", name, path], self.system_env())
        if not result.ok and "No such xattr" not in result.stderr:
            message = f"could not remove {name} from {redact(path, self.home)}"
            raise GameportError("INTERNAL", message, evidence=result.evidence())
        return result

    def list_xattrs(self, path: str) -> list[str]:
        result = self.run([XATTR, "-s", os.path.abspath(path)], self.system_env(), mutates=False)
        return [line.strip() for line in result.stdout.splitlines() if line.strip()] if result.ok else []

    def try_lock(self, path: str, *, shared: bool = False, holder: str = "") -> HostLock | None:
        """Non-blocking flock; None when someone else holds it. A dry run locks only folders that exist."""
        path = os.path.abspath(os.fspath(path))
        self.guard(path)
        parent = os.path.dirname(path)
        if self.dry_run and not os.path.isdir(parent):
            return HostLock(None, path, shared)
        os.makedirs(parent, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
        try:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        if holder and not shared and not self.dry_run:
            os.ftruncate(fd, 0)
            os.pwrite(fd, holder.encode("utf-8"), 0)
        return HostLock(fd, path, shared)

    @staticmethod
    def free_bytes(path: str) -> int:
        """Free space for this user on the volume of path (or of its nearest existing parent), via statvfs."""
        probe = os.path.abspath(path)
        while not os.path.exists(probe):
            probe = os.path.dirname(probe)
        info = os.statvfs(probe)
        return info.f_bavail * info.f_frsize
