"""FakeHost: the Host seam with scripted processes and real file operations.

Scenario format (a list of JSON-like dicts, tried in order; the first whose argv_prefix matches wins):

    {"argv_prefix": ["/usr/sbin/diskutil", "info"],  # required: argv must start with these strings
     "rc": 0,                                         # exit status (default 0)
     "stdout": "...", "stderr": "...",                # what the command prints (default "")
     "times": 1,                                      # optional: use this scenario at most n times
     "delay": 5.0}                                    # optional: seconds it "takes"; beyond the run's
                                                      # timeout it is timed_out with rc -9 (no sleep)

Every call is recorded in `calls` as {"argv", "env", "cwd", "timeout", "stdin"}. A command no scenario matches
raises AssertionError naming the argv, with two exceptions that keep file behaviour real:
  - `/bin/cp [-c] -R SRC/ DST` copies SRC's contents into DST with shutil (links stay links);
  - `/usr/bin/xattr` -w / -d / -s act on the in-memory `xattrs` dict ({path: {name: value}}).
A scenario that matches either one wins over the built-in behaviour (for example to simulate ENOSPC).
All other file operations (writes, renames, links, removal, locks) are the real Host's, on real folders.

Host.spawn (processes that keep running) uses a second list, added with add_spawn():

    {"argv_prefix": [...], "rc": 0, "stdout": "...", "stderr": "...",  # written to the given log files
     "polls": 0,        # poll() reports "still running" this many times before the process exits
     "hangs": False,    # True: it runs until terminate() or kill() (wait() with a timeout returns None)
     "times": None}

Each spawn is recorded in `calls` with "spawn": True and its log paths; signals sent land in `signals`.
"""

from __future__ import annotations

import itertools
import shutil
import signal
import subprocess
from typing import Any

from gameport import procs
from gameport.host import CP, XATTR, Host

_PIDS = itertools.count(40000)


class FakePopen:
    """A scripted process for Host.spawn: exits with rc after `polls` polls, or hangs until signalled."""

    def __init__(self, rc: int, polls: int, hangs: bool, signals: list[int]) -> None:
        self.rc, self.polls_left, self.hangs, self.signals = rc, polls, hangs, signals
        self.returncode: int | None = None
        self.pid = next(_PIDS)

    def poll(self) -> int | None:
        if self.returncode is None and not self.hangs:
            if self.polls_left > 0:
                self.polls_left -= 1
            else:
                self.returncode = self.rc
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None and self.hangs:
            if timeout is None:
                raise AssertionError("FakeHost: wait() without a timeout on a process that never exits")
            raise subprocess.TimeoutExpired("fake", timeout)
        if self.returncode is None:
            self.polls_left, self.returncode = 0, self.rc
        return self.returncode

    def send_signal(self, signum: int) -> None:
        self.signals.append(signum)
        if self.returncode is None:
            self.returncode = -signum if signum in (signal.SIGTERM, signal.SIGKILL) else self.returncode


class FakeHost(Host):
    def __init__(self, scenarios: list[dict[str, Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.scenarios: list[dict[str, Any]] = []
        self.spawn_scenarios: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []
        self.signals: list[int] = []
        self.xattrs: dict[str, dict[str, str]] = {}
        for scenario in scenarios or []:
            self.add(**scenario)

    def add_spawn(
        self,
        argv_prefix: list[str],
        rc: int = 0,
        stdout: str = "",
        stderr: str = "",
        polls: int = 0,
        hangs: bool = False,
        times: int | None = None,
    ) -> FakeHost:
        if not isinstance(argv_prefix, list) or not argv_prefix:
            raise ValueError("argv_prefix must be a non-empty list")
        self.spawn_scenarios.append(
            {
                "argv_prefix": list(argv_prefix),
                "rc": rc,
                "stdout": stdout,
                "stderr": stderr,
                "polls": polls,
                "hangs": hangs,
                "times": times,
                "used": 0,
            }
        )
        return self

    def _popen(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: str | None,
        stdout_path: str | None,
        stderr_path: str | None,
    ) -> procs.HostProcess:
        self.calls.append(
            {
                "argv": list(argv),
                "env": dict(env),
                "cwd": cwd,
                "spawn": True,
                "stdout_path": stdout_path,
                "stderr_path": stderr_path,
            }
        )
        for scenario in self.spawn_scenarios:
            prefix = scenario["argv_prefix"]
            if scenario["times"] == 0 or argv[: len(prefix)] != prefix:
                continue
            scenario["used"] += 1
            if scenario["times"] is not None:
                scenario["times"] -= 1
            for path, text in ((stdout_path, scenario["stdout"]), (stderr_path, scenario["stderr"])):
                if path is not None and text:
                    with open(path, "a", encoding="utf-8") as handle:
                        handle.write(text)
            popen = FakePopen(scenario["rc"], scenario["polls"], scenario["hangs"], self.signals)
            return procs.HostProcess(argv, popen, [])
        raise AssertionError(f"FakeHost: no spawn scenario matches argv {argv!r}")

    def add(
        self,
        argv_prefix: list[str],
        rc: int = 0,
        stdout: str = "",
        stderr: str = "",
        times: int | None = None,
        delay: float = 0.0,
    ) -> FakeHost:
        if not isinstance(argv_prefix, list) or not argv_prefix:
            raise ValueError("argv_prefix must be a non-empty list")
        scenario = {"argv_prefix": list(argv_prefix), "rc": rc, "stdout": stdout, "stderr": stderr}
        self.scenarios.append({**scenario, "times": times, "delay": delay, "used": 0})
        return self

    def commands(self) -> list[list[str]]:
        return [call["argv"] for call in self.calls]

    def unused(self) -> list[list[str]]:
        scenarios = self.scenarios + self.spawn_scenarios
        return [s["argv_prefix"] for s in scenarios if s["used"] == 0]

    def _spawn(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: str | None,
        timeout: float | None,
        stdin: str | bytes | None,
        stream_stderr: bool,
    ) -> tuple[int, bytes, bytes, bool]:
        self.calls.append(
            {"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout, "stdin": stdin}
        )
        for scenario in self.scenarios:
            prefix = scenario["argv_prefix"]
            if scenario["times"] == 0 or argv[: len(prefix)] != prefix:
                continue
            scenario["used"] += 1
            if scenario["times"] is not None:
                scenario["times"] -= 1
            out, err = scenario["stdout"].encode(), scenario["stderr"].encode()
            if timeout is not None and scenario["delay"] > timeout:
                return -9, out, err, True
            return scenario["rc"], out, err, False
        tool = argv[0][len(self.sysroot) :] if self.sysroot else argv[0]
        if tool == CP:
            return self._fake_cp(argv)
        if tool == XATTR:
            return self._fake_xattr(argv)
        raise AssertionError(f"FakeHost: no scenario matches argv {argv!r}")

    @staticmethod
    def _fake_cp(argv: list[str]) -> tuple[int, bytes, bytes, bool]:
        src, dst = argv[-2], argv[-1]
        if "-R" not in argv or not src.endswith("/"):
            raise AssertionError(f"FakeHost: unexpected cp form {argv!r}")
        try:
            shutil.copytree(src, dst, symlinks=True)
        except (OSError, shutil.Error) as exc:
            return 1, b"", f"cp: {exc}".encode(), False
        return 0, b"", b"", False

    def _fake_xattr(self, argv: list[str]) -> tuple[int, bytes, bytes, bool]:
        args = [a for a in argv[1:] if a not in ("-r", "-s")]
        if args and args[0] == "-w":
            _, name, value, path = args
            self.xattrs.setdefault(path, {})[name] = value
            return 0, b"", b"", False
        if args and args[0] == "-d":
            _, name, path = args
            if name not in self.xattrs.get(path, {}):
                return 1, b"", f"xattr: {path}: No such xattr: {name}".encode(), False
            del self.xattrs[path][name]
            return 0, b"", b"", False
        if len(args) == 1 and not args[0].startswith("-"):
            names = sorted(self.xattrs.get(args[0], {}))
            return 0, "".join(f"{n}\n" for n in names).encode(), b"", False
        raise AssertionError(f"FakeHost: unexpected xattr form {argv!r}")


def make_fake_host(root: str, scenarios: list[dict[str, Any]] | None = None, **kwargs: Any) -> FakeHost:
    """A FakeHost allowed to change `root` (plus kwargs such as launcher_dir, home, environ, dry_run)."""
    return FakeHost(scenarios, root=root, **kwargs)


def host_factory(scenarios: list[dict[str, Any]] | None = None, created: list[FakeHost] | None = None) -> Any:
    """For cli.main(host_factory=...): builds FakeHosts with these scenarios and appends each to `created`."""

    def build(**kwargs: Any) -> FakeHost:
        host = FakeHost(scenarios, **kwargs)
        if created is not None:
            created.append(host)
        return host

    return build
