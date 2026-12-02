"""Processes started by Host.spawn: a game, a windowed installer or a store client that keeps running.

Host.spawn validates, guards and logs; this module holds the handle the caller polls, waits on and stops.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from typing import Any, BinaryIO

MISSING_RC = 127
NOT_EXECUTABLE_RC = 126


class HostProcess:
    """A started process: pid, poll(), wait(timeout), terminate(), kill(); log files close when it ends."""

    def __init__(self, argv: list[str], popen: Any, files: list[BinaryIO]) -> None:
        self.argv = argv
        self._popen = popen
        self._files = files
        self.started = time.monotonic()

    @property
    def pid(self) -> int | None:
        return getattr(self._popen, "pid", None)

    @property
    def returncode(self) -> int | None:
        return self._popen.returncode

    def poll(self) -> int | None:
        rc = self._popen.poll()
        if rc is not None:
            self._close()
        return rc

    def wait(self, timeout: float | None = None) -> int | None:
        """The exit status, or None when the process is still running after `timeout` seconds."""
        try:
            rc = self._popen.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        self._close()
        return rc

    def terminate(self) -> None:
        self._signal(signal.SIGTERM)

    def kill(self) -> None:
        self._signal(signal.SIGKILL)

    def _signal(self, signum: int) -> None:
        if self._popen.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                self._popen.send_signal(signum)

    def _close(self) -> None:
        for handle in self._files:
            handle.close()
        self._files = []


class FinishedProcess:
    """Stands in for a process that never started (missing program, dry run): it has already exited."""

    def __init__(self, rc: int, reason: str = "") -> None:
        self.returncode = rc
        self.reason = reason
        self.pid = None

    def poll(self) -> int:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode

    def send_signal(self, signum: int) -> None:
        return None


def open_log(path: str | None) -> BinaryIO | None:
    if path is None:
        return None
    return open(path, "ab")  # noqa: SIM115 - closed by HostProcess when the process ends


def start(
    argv: list[str],
    env: dict[str, str],
    cwd: str | None,
    stdout_path: str | None,
    stderr_path: str | None,
) -> HostProcess:
    """Start argv in its own session (so a Ctrl-C in the terminal does not reach a running game)."""
    files = [f for f in (open_log(stdout_path), open_log(stderr_path)) if f is not None]
    out = files[0] if stdout_path is not None else subprocess.DEVNULL
    err = files[-1] if stderr_path is not None else subprocess.DEVNULL
    try:
        popen = subprocess.Popen(
            argv,
            env=env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            close_fds=True,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        for handle in files:
            handle.close()
        return HostProcess(argv, FinishedProcess(MISSING_RC, str(exc)), [])
    except PermissionError as exc:
        for handle in files:
            handle.close()
        return HostProcess(argv, FinishedProcess(NOT_EXECUTABLE_RC, str(exc)), [])
    return HostProcess(argv, popen, files)


def describe(argv: list[str]) -> str:
    return os.path.basename(argv[0]) if argv else "?"
