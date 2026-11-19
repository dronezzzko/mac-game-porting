"""Steps: idempotent reruns, dry runs, --check, resume from the journal, and SIGINT/SIGTERM."""

from __future__ import annotations

import io
import json
import os
import signal
import time
import types
import unittest

from tests.support.tmproots import make_roots

from gameport import state as st
from gameport.errors import GameportError
from gameport.host import Host
from gameport.steps import Cleanups, Step, run_steps
from gameport.ui import UI


class World:
    """Steps whose effect is a marker file under the root, so probes see real state."""

    def __init__(self, root: str, host: Host) -> None:
        self.root, self.host = root, host
        self.applied: list[str] = []
        self.cleaned: list[str] = []
        self.fail_at: str | None = None
        self.signal_at: tuple[str, int] | None = None

    def marker(self, name: str) -> str:
        return os.path.join(self.root, "work", name)

    def step(self, name: str, *, probe: bool = True) -> Step:
        def apply() -> None:
            if self.signal_at and self.signal_at[0] == name:
                os.kill(os.getpid(), self.signal_at[1])
                time.sleep(2)
            if self.fail_at == name:
                raise GameportError("WINE_FAILED", f"{name} broke")
            self.applied.append(name)
            self.host.write_text(self.marker(name), name)

        return Step(
            name=name,
            plan=f"create {name}",
            apply=apply,
            probe=(lambda: os.path.exists(self.marker(name))) if probe else None,
            verify=lambda: os.path.exists(self.marker(name)),
            cleanup=lambda: self.cleaned.append(name),
            error="WINE_FAILED",
        )


class StepsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = Host(root=self.r.root, home=self.r.home)
        self.out = io.StringIO()
        self.ctx = types.SimpleNamespace(
            host=self.host,
            state=st.State(self.r.root, self.host, home=self.r.home),
            ui=UI(stdout=self.out, stderr=io.StringIO()),
            log=None,
        )
        self.world = World(self.r.root, self.host)

    def steps(self, probe: bool = True) -> list[Step]:
        return [self.world.step(name, probe=probe) for name in ("one", "two", "three")]

    def events(self, op: str = "op") -> list[tuple[str, str | None]]:
        path = os.path.join(self.r.root, "state", "journal", f"{op}.jsonl")
        with open(path, encoding="utf-8") as handle:
            return [(e["event"], e.get("step")) for e in map(json.loads, handle)]

    def test_idempotent_rerun(self) -> None:
        first = run_steps(self.ctx, "op", self.steps())
        self.assertEqual([s["status"] for s in first["steps"]], ["done", "done", "done"])
        second = run_steps(self.ctx, "op", self.steps())
        self.assertEqual([s["status"] for s in second["steps"]], ["skipped", "skipped", "skipped"])
        self.assertEqual(self.world.applied, ["one", "two", "three"])
        self.assertEqual(self.events()[-1], ("op-end", None))
        self.assertIn(("skipped", "two"), self.events())

    def test_dry_run_prints_plans_and_changes_nothing(self) -> None:
        self.host.write_text(self.world.marker("one"), "one")
        summary = run_steps(self.ctx, "op", self.steps(), "dry_run")
        self.assertEqual(summary["pending"], ["two", "three"])
        self.assertEqual(
            self.out.getvalue().splitlines(),
            ["one: done", "two: would create two", "three: would create three"],
        )
        self.assertEqual(self.world.applied, [])
        self.assertFalse(os.path.exists(os.path.join(self.r.root, "state", "journal")))

    def test_check_exits_pending_when_work_is_left(self) -> None:
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", self.steps(), "check")
        self.assertEqual((caught.exception.name, caught.exception.code), ("PENDING", 3))
        self.assertEqual(caught.exception.data["pending"], ["one", "two", "three"])
        run_steps(self.ctx, "op", self.steps())
        self.assertEqual(run_steps(self.ctx, "op", self.steps(), "check")["pending"], [])
        self.assertEqual(self.world.applied, ["one", "two", "three"])

    def test_resume_restarts_at_the_first_step_not_done(self) -> None:
        self.world.fail_at = "two"
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", self.steps(probe=False))
        self.assertEqual((caught.exception.code, caught.exception.step), (80, "two"))
        self.assertEqual(self.world.cleaned, ["two"])
        self.assertIn(("failed", "two"), self.events())
        self.world.fail_at = None
        result = run_steps(self.ctx, "op", self.steps(probe=False))
        self.assertEqual([s["status"] for s in result["steps"]], ["skipped", "done", "done"])
        self.assertEqual(self.world.applied, ["one", "two", "three"])
        again = run_steps(self.ctx, "op", self.steps(probe=False))
        self.assertEqual([s["status"] for s in again["steps"]], ["done", "done", "done"])

    def test_a_step_that_does_not_verify_fails_with_its_code(self) -> None:
        broken = Step(
            name="x", plan="nothing", apply=lambda: None, verify=lambda: False, error="SELFTEST_FAILED"
        )
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", [broken])
        self.assertEqual((caught.exception.code, caught.exception.step), (85, "x"))

    def test_cleanups_run_after_the_operation(self) -> None:
        stack = Cleanups()
        order: list[str] = []
        stack.push(lambda: order.append("detach image"), "detach")
        handle = stack.push(lambda: order.append("never"), "dropped")
        stack.discard(handle)
        run_steps(self.ctx, "op", self.steps(), cleanups=stack)
        self.assertEqual(order, ["detach image"])

    def test_interrupt_resume(self) -> None:
        original = signal.getsignal(signal.SIGINT)
        stack = Cleanups()
        stack.push(lambda: self.world.cleaned.append("detach"), "detach")
        self.world.signal_at = ("two", signal.SIGINT)
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", self.steps(), cleanups=stack)
        err = caught.exception
        self.assertEqual((err.name, err.code, err.step), ("INTERRUPTED", 130, "two"))
        self.assertEqual(self.world.cleaned, ["two", "detach"])
        self.assertEqual(self.events()[-2:], [("interrupted", "two"), ("op-end", None)])
        self.assertIs(signal.getsignal(signal.SIGINT), original)
        self.world.signal_at = None
        result = run_steps(self.ctx, "op", self.steps())
        self.assertEqual([s["status"] for s in result["steps"]], ["skipped", "done", "done"])
        self.assertEqual(self.world.applied, ["one", "two", "three"])

    def test_sigterm_is_terminated(self) -> None:
        self.world.signal_at = ("one", signal.SIGTERM)
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", self.steps())
        self.assertEqual((caught.exception.name, caught.exception.code), ("TERMINATED", 143))

    def test_journal_damage(self) -> None:
        run_steps(self.ctx, "op", self.steps())
        path = os.path.join(self.r.root, "state", "journal", "op.jsonl")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write('{"event": "begin", "st')
        self.assertEqual(run_steps(self.ctx, "op", self.steps(), "check")["pending"], [])
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('garbage\n{"event": "op-end", "result": "ok"}\n')
        with self.assertRaises(GameportError) as caught:
            run_steps(self.ctx, "op", self.steps())
        self.assertEqual(caught.exception.code, 90)

    def test_writes_after_a_torn_tail_keep_the_journal_readable(self) -> None:
        run_steps(self.ctx, "op", self.steps())
        path = os.path.join(self.r.root, "state", "journal", "op.jsonl")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write('{"event": "begin", "st')
        self.world.applied.clear()
        run_steps(self.ctx, "op", self.steps())
        run_steps(self.ctx, "op", self.steps())
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertTrue(lines)
        for line in lines:
            json.loads(line)
        self.assertEqual(run_steps(self.ctx, "op", self.steps(), "check")["pending"], [])

    def test_bad_arguments(self) -> None:
        for kwargs in ({"mode": "fast"}, {"op_id": "../x"}):
            with self.assertRaises(ValueError):
                run_steps(self.ctx, kwargs.get("op_id", "op"), self.steps(), kwargs.get("mode", "apply"))
        with self.assertRaises(ValueError):
            run_steps(self.ctx, "op", [self.world.step("a"), self.world.step("a")])


if __name__ == "__main__":
    unittest.main()
