"""Journaled, resumable steps: probe -> plan -> apply -> verify -> record (DESIGN 5.1)."""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Callable

from gameport.errors import GameportError
from gameport.log import utc_iso, utc_stamp

MODES = ("apply", "dry_run", "check")
SIGNAL_ERRORS = {signal.SIGINT: "INTERRUPTED", signal.SIGTERM: "TERMINATED"}
_OP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")


@dataclass
class Step:
    """One unit of work. probe() returns True when the work is already done and verified: the step is skipped.

    With probe=None only the journal knows a step is done: a resumed run skips it while nothing before it ran.
    verify() returning False raises `error`. cleanup() runs when this step fails or is interrupted mid-way.
    """

    name: str
    plan: str | Callable[[], str]
    apply: Callable[[], Any]
    probe: Callable[[], bool] | None = None
    verify: Callable[[], bool] | None = None
    record: Callable[[], Any] | None = None
    cleanup: Callable[[], Any] | None = None
    error: str = "INTERNAL"

    def describe(self) -> str:
        return self.plan() if callable(self.plan) else self.plan


class Cleanups:
    """Callbacks run last-in first-out when the operation ends, fails or is interrupted (detach ...)."""

    def __init__(self) -> None:
        self._items: list[tuple[int, str, Callable[[], Any]]] = []
        self._next = 0

    def push(self, func: Callable[[], Any], label: str = "") -> int:
        self._next += 1
        self._items.append((self._next, label, func))
        return self._next

    def discard(self, handle: int) -> None:
        self._items = [item for item in self._items if item[0] != handle]

    def run_all(self, log: Callable[[str], None] | None = None) -> list[str]:
        failures = []
        while self._items:
            _, label, func = self._items.pop()
            try:
                func()
            except Exception as exc:
                failures.append(f"{label or func!r}: {exc}")
                if log is not None:
                    log(f"cleanup {label or func!r} failed: {exc}")
        return failures


class Signalled(BaseException):
    """Raised inside signals_raise() when its signals arrive; a BaseException, so nothing swallows it."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


def _raise_signalled(signum: int, frame: Any) -> None:
    raise Signalled(signum)


@contextlib.contextmanager
def signals_raise(signums: Iterable[int] = tuple(SIGNAL_ERRORS)) -> Iterator[None]:
    """While active (main thread only) the signals raise Signalled; the old handlers return afterwards."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {signum: signal.signal(signum, _raise_signalled) for signum in signums}
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


class Journal:
    """<root>/state/journal/<op-id>.jsonl: op-begin, begin, done, failed, skipped, interrupted, op-end."""

    def __init__(self, host: Any, journal_dir: str, op_id: str, run_id: str) -> None:
        if not _OP_ID.fullmatch(op_id):
            raise ValueError(f"invalid operation id {op_id!r}")
        self.host = host
        self.path = os.path.join(journal_dir, f"{op_id}.jsonl")
        self.op_id = op_id
        self.run_id = run_id

    def events(self) -> list[dict[str, Any]]:
        """The events; a torn last line (a crash mid-write) is skipped, other damage is STATE_INVALID."""
        if not os.path.exists(self.path):
            return []
        try:
            with open(self.path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except OSError as exc:
            raise GameportError("STATE_INVALID", f"the journal {self.op_id} is unreadable: {exc}") from exc
        events = []
        for index, line in enumerate(lines):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except ValueError as exc:
                if index == len(lines) - 1:
                    break
                message = f"the journal {self.op_id} is damaged at line {index + 1}"
                raise GameportError("STATE_INVALID", message) from exc
        return events

    def done_steps(self) -> set[str]:
        """Steps done since the last operation that ended ok: those a resumed run may skip."""
        done: set[str] = set()
        for event in self.events():
            kind, step = event.get("event"), event.get("step")
            if kind == "op-end" and event.get("result") == "ok":
                done = set()
            elif kind in ("done", "skipped") and step:
                done.add(step)
            elif kind in ("begin", "failed", "interrupted") and step:
                done.discard(step)
        return done

    def write(self, event: str, step: str | None = None, **details: Any) -> None:
        record = {"at": utc_iso(), "op": self.op_id, "run": self.run_id, "event": event}
        if step is not None:
            record["step"] = step
        record.update(details)
        line = json.dumps(record, ensure_ascii=False) + "\n"
        intact = self._without_torn_tail()
        if intact is None:
            self.host.append_text(self.path, line)
        else:
            self.host.write_text(self.path, intact + line)

    def _without_torn_tail(self) -> str | None:
        """The journal without a torn last line (a crash mid-write), or None when there is nothing to drop."""
        try:
            with open(self.path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except FileNotFoundError:
            return None
        if not text or text.endswith("\n"):
            return None
        return text[: text.rfind("\n") + 1]

    def note(self, event: str, step: str | None = None, **details: Any) -> None:
        """write() on an error path: a journal that cannot be written must not hide the original error."""
        with contextlib.suppress(OSError, GameportError):
            self.write(event, step, **details)


def _report(steps: list[Step], done_before: set[str]) -> list[dict[str, Any]]:
    report = []
    for step in steps:
        done = step.probe() if step.probe is not None else step.name in done_before
        item = {"name": step.name, "status": "done" if done else "pending"}
        if not done:
            item["plan"] = step.describe()
        report.append(item)
    return report


def run_steps(
    ctx: Any, op_id: str, steps: list[Step], mode: str = "apply", *, cleanups: Cleanups | None = None
) -> dict:
    """Run steps under the journal. ctx needs .host and .state (or .root); .ui and .log are optional.

    "dry_run" prints each plan and returns; "check" raises PENDING (3) when a step would run. In "apply",
    a step whose probe says done is skipped, so a rerun is a no-op and an interrupted run resumes.
    SIGINT/SIGTERM run the cleanups, mark the journal and raise INTERRUPTED (130) or TERMINATED (143).
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    names = [step.name for step in steps]
    if len(set(names)) != len(names):
        raise ValueError(f"step names must be unique: {names}")
    state = getattr(ctx, "state", None)
    journal_dir = state.journal_dir() if state is not None else os.path.join(ctx.root, "state", "journal")
    journal = Journal(ctx.host, journal_dir, op_id, f"{utc_stamp()}-{os.getpid()}")
    ui = getattr(ctx, "ui", None)
    if mode == "apply":
        return _apply(ctx, journal, steps, cleanups or Cleanups())
    report = _report(steps, journal.done_steps())
    pending = [item for item in report if item["status"] == "pending"]
    summary = {"op_id": op_id, "mode": mode, "steps": report, "pending": [item["name"] for item in pending]}
    if mode == "check" and pending:
        evidence = [f"{item['name']}: {item['plan']}" for item in pending]
        raise GameportError(
            "PENDING", f"{len(pending)} of {len(report)} steps would run", evidence=evidence, data=summary
        )
    if ui is not None and mode == "dry_run":
        for item in report:
            ui.out(f"{item['name']}: " + (f"would {item['plan']}" if item["status"] == "pending" else "done"))
    return summary


def _apply(ctx: Any, journal: Journal, steps: list[Step], cleanups: Cleanups) -> dict:
    ui, log = getattr(ctx, "ui", None), getattr(ctx, "log", None)
    note = log.info if log is not None else None
    done_before = journal.done_steps()
    report: list[dict[str, Any]] = []
    current: Step | None = None
    ran_any = False
    journal.write("op-begin", steps=[step.name for step in steps])
    try:
        with signals_raise():
            for step in steps:
                skip = step.probe() if step.probe is not None else not ran_any and step.name in done_before
                if skip:
                    journal.write("skipped", step.name, reason="probe" if step.probe else "journal")
                    report.append({"name": step.name, "status": "skipped"})
                    continue
                current, ran_any = step, True
                if ui is not None:
                    ui.info(f"{step.name}: {step.describe()}")
                journal.write("begin", step.name)
                step.apply()
                if step.verify is not None and not step.verify():
                    raise GameportError(step.error, f"step {step.name} did not verify")
                if step.record is not None:
                    step.record()
                journal.write("done", step.name)
                report.append({"name": step.name, "status": "done"})
                current = None
            journal.write("op-end", result="ok")
    except Signalled as sig:
        name, at = SIGNAL_ERRORS.get(sig.signum, "INTERRUPTED"), current.name if current else None
        _cleanup_step(current, note)
        cleanups.run_all(note)
        journal.note("interrupted", at, signal=name)
        journal.note("op-end", result="interrupted")
        raise GameportError(name, f"{journal.op_id} was interrupted", step=at) from None
    except BaseException as exc:
        _cleanup_step(current, note)
        if current is not None and isinstance(exc, GameportError):
            journal.note("failed", current.name, code=exc.code, error=exc.name, message=exc.message)
            exc.step = exc.step or current.name
        elif current is not None:
            journal.note("failed", current.name, error=type(exc).__name__, message=str(exc))
        journal.note("op-end", result="failed")
        raise
    finally:
        cleanups.run_all(note)
    return {"op_id": journal.op_id, "mode": "apply", "steps": report}


def _cleanup_step(step: Step | None, note: Callable[[str], None] | None) -> None:
    if step is None or step.cleanup is None:
        return
    try:
        step.cleanup()
    except Exception as exc:
        if note is not None:
            note(f"cleanup of {step.name} failed: {exc}")
