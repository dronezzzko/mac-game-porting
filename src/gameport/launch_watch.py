"""Watching a launched game (DESIGN.md section 11.1): the bottle's windows from gp-winlist, its processes from
ps, and the two-signal D3DMetal proof (gameport.proof: the adapter the game reports, from its engine log where
signature data says how to read it, and D3DMetal in vmmap of every process running the program), captured at
t+30 s and t+90 s in diagnose runs; D3DMetal's system-log category at the end (`/usr/bin/log show`, perf-n16).
Process scoping follows the bottle, never the environment (DESIGN.md 11.1)."""

from __future__ import annotations

import os
import re
import time
from typing import Any

from gameport import launch_prep, peers, runlogs, signatures

POLL_SECONDS = 5.0
CAPTURE_AT = (30.0, 90.0)
SYSLOG_TIMEOUT = 120.0
PS = "/bin/ps"
LOG = "/usr/bin/log"
_clock = time.monotonic
_sleep = time.sleep


def now() -> float:
    return _clock()


def sleep(seconds: float) -> None:
    _sleep(seconds)


class Session:
    """One launch: its plan, process, run folder and what was seen."""

    def __init__(self, ctx: Any, game_id: str, title: str, record: dict[str, Any], plan: launch_prep.Plan):
        self.ctx, self.game_id, self.title, self.record, self.plan = ctx, game_id, title, record, plan
        self.facts: dict[str, Any] = dict(plan.facts)
        self.process: Any = None
        self.started = now()
        self.window: dict[str, Any] | None = None
        self.proof: dict[str, Any] | None = None
        self.proof_after_window = False

    def elapsed(self) -> float:
        return now() - self.started

    def save(self, **values: Any) -> None:
        self.facts.update(values)
        runlogs.write(self.ctx.state, self.plan.run, self.facts)


def visible(windows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def area(item: dict[str, Any]) -> bool:
        rect = item.get("rect") or [0, 0, 0, 0]
        return len(rect) == 4 and rect[2] > rect[0] and rect[3] > rect[1]

    return [w for w in windows if w.get("visible") and area(w)]


def _image(window: dict[str, Any]) -> str:
    return str(window.get("image", "")).replace("\\", "/").rsplit("/", 1)[-1].lower()


def game_window(windows: list[dict[str, Any]], exe_name: str) -> dict[str, Any] | None:
    """The game's own visible window, else any visible window in its bottle (a game may start a child)."""
    shown = visible(windows)
    own = [w for w in shown if _image(w) == exe_name.lower()]
    found = (own or shown or [None])[0]
    return None if found is None else {**found, "own": bool(own)}


def _window_lines(windows: list[dict[str, Any]], label: str) -> str:
    lines = [f"# {label}"]
    for w in windows:
        rect = ",".join(str(n) for n in (w.get("rect") or []))
        lines.append(
            f"window pid={w.get('pid')} visible={int(bool(w.get('visible')))} rect={rect} "
            f'class="{w.get("class", "")}" title="{w.get("title", "")}" image="{w.get("image", "")}"'
        )
    return "\n".join(lines) + "\n"


def _processes(session: Session) -> str:
    """ps lines of the spawned process, its descendants and the processes running the game's program."""
    host = session.ctx.host
    result = host.run([PS, "-A", "-o", "pid=,ppid=,rss=,etime=,command="], host.system_env(), mutates=False)
    rows = [line.split(None, 4) for line in result.stdout.splitlines() if len(line.split(None, 4)) == 5]
    keep = {str(session.process.pid)} if session.process is not None and session.process.pid else set()
    needle = session.plan.location.exe_win.lower()
    keep |= {row[0] for row in rows if needle in row[4].lower()}
    grown = True
    while grown:
        more = {row[0] for row in rows if row[1] in keep} - keep
        keep |= more
        grown = bool(more)
    return "".join(" ".join(row) + "\n" for row in rows if row[0] in keep)


def _observed_adapter(session: Session) -> dict[str, Any] | None:
    """The adapter the game's engine log reports, per signature data (Unity: name and device id)."""
    name = session.facts.get("engine_name")
    for item in signatures.load().get("adapters", []):
        if item["engine"] != name:
            continue
        text = runlogs.text(session.plan.run, item["log"]) or ""
        hits = list(re.finditer(item["regex"], text))
        if hits:
            groups = hits[-1].groupdict()
            return {
                "adapter": groups.get("adapter"),
                "vendor_id": groups.get("vendor_id"),
                "device_id": groups.get("device_id"),
            }
    return None


def _proof(session: Session) -> dict[str, Any]:
    observed = _observed_adapter(session)
    options = {"env": session.plan.env, **({"observed": observed} if observed else {})}
    result = peers.proof(session.ctx, session.record["id"], session.plan.location.exe_name, **options)
    expected = result.get("expected") or {}
    if (
        not result.get("proven")
        and result.get("signal_images")
        and observed
        and not observed.get("vendor_id")
        and observed.get("adapter") == expected.get("adapter")
        and str(observed.get("device_id") or "").lower() == str(expected.get("device_id") or "").lower()
    ):
        result.update(signal_adapter=True, signals=2, proven=True)
        result["reasons"] = ["the engine log names D3DMetal's adapter and device id (it names no vendor)"]
    return result


def capture(session: Session, label: str) -> None:
    """windows.txt, ps.txt and the D3DMetal proof (proof.json) at one moment of a test or diagnose run."""
    host, run = session.ctx.host, session.plan.run
    windows = peers.windows(session.ctx, session.record["id"])
    host.append_text(os.path.join(run, "windows.txt"), _window_lines(windows, label))
    host.append_text(os.path.join(run, "ps.txt"), f"# {label}\n{_processes(session)}")
    session.proof = _proof(session)
    session.proof_after_window = session.window is not None
    images = "".join(f"{path}\n" for path in session.proof.get("d3dmetal_images") or [])
    host.append_text(os.path.join(run, "vmmap.txt"), f"# {label}: D3DMetal images\n{images}")
    host.write_json(os.path.join(run, "proof.json"), session.proof)


def syslog(session: Session) -> None:
    """D3DMetal's system-log category since the start (`/usr/bin/log`, never zsh's builtin, perf-n16)."""
    start = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - session.elapsed()))
    argv = [LOG, "show", "--style", "compact", "--start", start, "--predicate", 'category == "D3DMetal"']
    result = session.ctx.host.run(argv, session.ctx.host.system_env(), timeout=SYSLOG_TIMEOUT, mutates=False)
    session.ctx.host.write_text(os.path.join(session.plan.run, "d3dmetal-syslog.txt"), result.stdout)


def alive(session: Session, windows: list[dict[str, Any]]) -> bool:
    """The game still runs: its process, or a visible window in its bottle (it may have restarted itself)."""
    return session.process.poll() is None or bool(visible(windows))


def watch(session: Session, *, deadline: float, diagnose: bool) -> None:
    """Poll the bottle's windows until the game's window is up and every capture is taken, it exits, or the
    deadline passes."""
    pending = list(CAPTURE_AT) if diagnose else []
    while True:
        windows = peers.windows(session.ctx, session.record["id"])
        found = game_window(windows, session.plan.location.exe_name)
        if found and session.window is None:
            session.window = {**found, "first_s": round(session.elapsed(), 1)}
        if pending and session.elapsed() >= pending[0]:
            capture(session, f"t+{int(pending.pop(0))} s")
        if not alive(session, windows):
            session.facts["exit"] = {"rc": session.process.poll(), "after_s": round(session.elapsed(), 1)}
            return
        if (session.window and not pending) or session.elapsed() >= deadline:
            return
        sleep(POLL_SECONDS)
