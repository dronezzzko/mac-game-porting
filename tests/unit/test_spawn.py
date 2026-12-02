"""Host.spawn: processes that keep running (a game, a windowed installer, a store client)."""

from __future__ import annotations

import os
import signal
import unittest

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_roots

from gameport.errors import GameportError
from gameport.host import Host


class RealSpawnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = Host(root=self.r.root, home=self.r.home)
        self.logs = os.path.join(self.r.root, "logs")
        os.makedirs(self.logs)

    def log(self, name: str) -> str:
        return os.path.join(self.logs, name)

    def test_exit_status_and_log_files(self) -> None:
        script = "echo out; echo err >&2; exit 3"
        proc = self.host.spawn(
            ["/bin/sh", "-c", script], {}, stdout_path=self.log("out.txt"), stderr_path=self.log("err.txt")
        )
        self.assertIsNotNone(proc.pid)
        self.assertEqual(proc.wait(timeout=10), 3)
        with open(self.log("out.txt")) as out, open(self.log("err.txt")) as err:
            self.assertEqual((out.read(), err.read()), ("out\n", "err\n"))

    def test_environment_is_exactly_what_was_passed(self) -> None:
        proc = self.host.spawn(["/usr/bin/env"], {"ONLY": "this"}, stdout_path=self.log("env.txt"))
        self.assertEqual(proc.wait(timeout=10), 0)
        with open(self.log("env.txt")) as handle:
            self.assertEqual(handle.read(), "ONLY=this\n")

    def test_runs_in_its_own_session_and_can_be_stopped(self) -> None:
        proc = self.host.spawn(["/bin/sleep", "30"], {})
        self.assertIsNone(proc.poll())
        self.assertNotEqual(os.getsid(proc.pid), os.getsid(0))
        self.assertIsNone(proc.wait(timeout=0.2))
        proc.terminate()
        self.assertEqual(proc.wait(timeout=10), -signal.SIGTERM)

    def test_missing_program_has_already_exited_127(self) -> None:
        proc = self.host.spawn(["/nonexistent/program"], {}, stderr_path=self.log("err.txt"))
        self.assertIsNone(proc.pid)
        self.assertEqual((proc.poll(), proc.wait()), (127, 127))

    def test_log_outside_the_root_is_refused_before_starting(self) -> None:
        outside = os.path.join(self.r.outside, "game.log")
        with self.assertRaises(GameportError) as caught:
            self.host.spawn(["/bin/sh", "-c", "exit 0"], {}, stderr_path=outside)
        self.assertEqual(caught.exception.code, 39)
        self.assertFalse(os.path.exists(outside))

    def test_shell_strings_and_inherited_env_are_rejected(self) -> None:
        with self.assertRaises(TypeError):
            self.host.spawn("/bin/sh -c 'exit 0'", {})
        with self.assertRaises(TypeError):
            self.host.spawn(["/bin/sh"], None)

    def test_dry_run_starts_nothing(self) -> None:
        dry = Host(root=self.r.root, home=self.r.home, dry_run=True)
        marker = self.log("ran.txt")
        proc = dry.spawn(["/usr/bin/touch", marker], {}, stdout_path=self.log("out.txt"))
        self.assertEqual((proc.poll(), proc.pid), (0, None))
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(dry.planned[-1]["op"], "spawn")


class FakeSpawnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.host = FakeHost(root=self.r.root, home=self.r.home)
        self.err = os.path.join(self.r.root, "wine.log")

    def test_scripted_process_writes_logs_and_runs_for_n_polls(self) -> None:
        self.host.add_spawn(["/x/wine", "game.exe"], rc=0, stderr="err line\n", polls=2)
        proc = self.host.spawn(["/x/wine", "game.exe", "-arg"], {"A": "1"}, stderr_path=self.err)
        self.assertEqual([proc.poll(), proc.poll(), proc.poll()], [None, None, 0])
        with open(self.err) as handle:
            self.assertEqual(handle.read(), "err line\n")
        call = self.host.calls[-1]
        self.assertEqual((call["spawn"], call["env"], call["stderr_path"]), (True, {"A": "1"}, self.err))

    def test_hanging_process_stops_only_when_signalled(self) -> None:
        self.host.add_spawn(["/x/wine"], hangs=True)
        proc = self.host.spawn(["/x/wine", "steam.exe"], {})
        self.assertIsNone(proc.poll())
        self.assertIsNone(proc.wait(timeout=5))
        proc.terminate()
        self.assertEqual(proc.wait(timeout=5), -signal.SIGTERM)
        self.assertEqual(self.host.signals, [signal.SIGTERM])

    def test_unmatched_spawn_names_the_argv(self) -> None:
        with self.assertRaises(AssertionError) as caught:
            self.host.spawn(["/x/unknown"], {})
        self.assertIn("/x/unknown", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
