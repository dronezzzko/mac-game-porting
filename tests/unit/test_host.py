"""The host seam: the write guard, deletes that never follow links, atomic writes and the exact-env runner."""

from __future__ import annotations

import json
import os
import stat
import unittest
from unittest import mock

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_roots, tree_snapshot

from gameport import host as hostmod
from gameport.errors import GameportError
from gameport.host import CP, XATTR, Host, test_sysroot


class Lines:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, message: str, level: str = "info") -> None:
        self.lines.append(message)


class WriteGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = Host(root=self.r.root, launcher_dir=self.r.launcher_dir, home=self.r.home)
        with open(os.path.join(self.r.outside, "keep.txt"), "w") as handle:
            handle.write("original")
        self.before = tree_snapshot(self.r.outside)

    def assert_refused(self, func, *args, **kwargs) -> None:
        with self.assertRaises(GameportError) as caught:
            func(*args, **kwargs)
        self.assertEqual((caught.exception.name, caught.exception.code), ("WRITE_REFUSED", 39))
        self.assertEqual(tree_snapshot(self.r.outside), self.before, "nothing may change outside")

    def test_write_guard(self) -> None:
        target = os.path.join(self.r.outside, "new.json")
        self.assert_refused(self.host.write_json, target, {"a": 1})
        self.assert_refused(self.host.write_bytes, os.path.join(self.r.outside, "keep.txt"), b"changed")
        self.assert_refused(self.host.write_text, target, "x")
        self.assert_refused(self.host.append_text, target, "x")
        self.assert_refused(self.host.makedirs, os.path.join(self.r.outside, "dir"))
        self.assert_refused(self.host.remove, os.path.join(self.r.outside, "keep.txt"))
        self.assert_refused(self.host.chmod_tree_readonly, self.r.outside)
        self.assert_refused(self.host.symlink, "/etc", os.path.join(self.r.outside, "link"))
        self.assert_refused(self.host.try_lock, os.path.join(self.r.outside, "x.lock"))
        inside = self.host.write_text(os.path.join(self.r.root, "a.txt"), "a")
        self.assert_refused(self.host.rename, inside, os.path.join(self.r.outside, "a.txt"))
        self.assert_refused(
            self.host.rename, os.path.join(self.r.outside, "keep.txt"), os.path.join(self.r.root, "k")
        )
        self.assert_refused(self.host.copy_tree_clone, self.r.root, os.path.join(self.r.outside, "copy"))
        self.assertFalse(os.path.exists(target))

    def test_guard_follows_links_and_dot_dot(self) -> None:
        escape = os.path.join(self.r.root, "escape")
        os.symlink(self.r.outside, escape)
        self.assert_refused(self.host.write_text, os.path.join(escape, "x.txt"), "x")
        self.assert_refused(self.host.makedirs, os.path.join(escape, "sub"))
        self.assert_refused(self.host.write_text, os.path.join(self.r.root, "..", "outside", "x.txt"), "x")
        self.assert_refused(self.host.write_text, self.r.root + "2/x.txt", "x")
        after_link = os.path.join(escape, "..", "x")
        self.assert_refused(self.host.run, ["/usr/bin/true"], {}, writes=[after_link])

    def test_links_are_made_only_at_allowed_entries(self) -> None:
        exact = os.path.join(self.r.outside, "exact-link")
        self.host.allow(exact, tree=False)
        made: list[str] = []
        real = os.symlink
        with mock.patch.object(hostmod.os, "symlink", side_effect=lambda t, p: made.append(p) or real(t, p)):
            self.host.symlink(self.r.root, exact)
        self.assertEqual(made, [exact])
        with self.assertRaises(GameportError) as caught:
            self.host.symlink(self.r.launcher_dir, exact, replace=True)
        self.assertEqual(caught.exception.name, "WRITE_REFUSED")
        self.assertEqual(os.readlink(exact), self.r.root)

    def test_xattr_outside_is_refused_before_any_command(self) -> None:
        fake = FakeHost(root=self.r.root, home=self.r.home)
        self.assert_refused(fake.set_xattr, os.path.join(self.r.outside, "keep.txt"), "a.b", "c")
        self.assert_refused(fake.remove_xattr, os.path.join(self.r.outside, "keep.txt"), "a.b")
        self.assertEqual(fake.calls, [])

    def test_allowed_places(self) -> None:
        self.host.write_text(os.path.join(self.r.root, "deep", "a.txt"), "a")
        self.host.write_text(os.path.join(self.r.launcher_dir, "Game.app", "x"), "x")
        owned = os.path.join(self.r.outside, "owned-cache")
        provided = Host(root=self.r.root, provider=lambda: [owned], home=self.r.home)
        provided.makedirs(os.path.join(owned, "sub"))
        self.assertTrue(os.path.isdir(os.path.join(owned, "sub")))
        exact = os.path.join(self.r.outside, "exact-link")
        self.host.allow(exact, tree=False)
        self.host.symlink(self.r.root, exact)
        self.assertTrue(os.path.islink(exact))
        with self.assertRaises(GameportError):
            self.host.write_text(os.path.join(self.r.outside, "beside.txt"), "x")

    def test_dry_run_records_and_changes_nothing(self) -> None:
        dry = FakeHost(root=self.r.root, home=self.r.home, dry_run=True)
        before = tree_snapshot(self.r.root)
        dry.write_json(os.path.join(self.r.root, "m.json"), {"a": 1})
        dry.makedirs(os.path.join(self.r.root, "new"))
        dry.append_text(os.path.join(self.r.root, "j.jsonl"), "{}\n")
        dry.run(["/usr/bin/true"], {})
        self.assertEqual(tree_snapshot(self.r.root), before)
        self.assertEqual([p["op"] for p in dry.planned], ["write", "makedirs", "append", "run"])
        self.assertEqual(dry.calls, [])
        with self.assertRaises(GameportError):
            dry.write_text(os.path.join(self.r.outside, "x"), "x")


class RemoveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.host = Host(root=self.r.root, home=self.r.home)

    def test_delete_does_not_follow_links(self) -> None:
        source = os.path.join(self.r.outside, "Game Source")
        os.makedirs(os.path.join(source, "Data"))
        with open(os.path.join(source, "Game.exe"), "wb") as handle:
            handle.write(b"MZ-original")
        home_docs = os.path.join(self.r.outside, "home", "Documents")
        os.makedirs(home_docs)
        with open(os.path.join(home_docs, "save.dat"), "w") as handle:
            handle.write("precious")
        bottle = os.path.join(self.r.root, "bottles", "demo")
        prefix = os.path.join(bottle, "prefix")
        os.makedirs(os.path.join(prefix, "dosdevices"))
        os.makedirs(os.path.join(prefix, "drive_c", "users", "crossover"))
        os.symlink(source, os.path.join(prefix, "dosdevices", "g:"))
        os.symlink("../drive_c", os.path.join(prefix, "dosdevices", "c:"))
        os.symlink(home_docs, os.path.join(prefix, "drive_c", "users", "crossover", "Documents"))
        os.symlink(os.path.join(source, "Game.exe"), os.path.join(prefix, "drive_c", "game-link.exe"))
        self.host.chmod_tree_readonly(os.path.join(prefix, "drive_c"))
        before = tree_snapshot(self.r.outside)
        self.assertTrue(self.host.remove(bottle))
        self.assertFalse(os.path.lexists(bottle))
        self.assertEqual(tree_snapshot(self.r.outside), before)
        with open(os.path.join(home_docs, "save.dat")) as handle:
            self.assertEqual(handle.read(), "precious")

    def test_removing_a_link_removes_only_the_link(self) -> None:
        link = os.path.join(self.r.root, "to-outside")
        os.symlink(self.r.outside, link)
        self.host.remove(link)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.isdir(self.r.outside))

    def test_missing_path_is_false(self) -> None:
        self.assertFalse(self.host.remove(os.path.join(self.r.root, "nope")))

    def test_mount_points_are_refused(self) -> None:
        mnt = os.path.join(self.r.root, "mnt", "op-1")
        os.makedirs(os.path.join(mnt, "volume"))

        class MountHost(Host):
            def _is_mount(self, path: str) -> bool:
                return path.endswith("volume")

        host = MountHost(root=self.r.root, home=self.r.home)
        with self.assertRaises(GameportError) as caught:
            host.remove(os.path.join(self.r.root, "mnt"))
        self.assertEqual(caught.exception.name, "CONFLICT")
        self.assertTrue(os.path.isdir(os.path.join(mnt, "volume")))


class AtomicWriteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.host = Host(root=self.r.root, home=self.r.home)
        self.path = os.path.join(self.r.root, "state", "x.json")

    def test_write_replace_and_no_temp_files(self) -> None:
        self.host.write_json(self.path, {"v": 1})
        self.host.write_json(self.path, {"v": 2})
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"v": 2})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["x.json"])
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o644)

    def test_a_failed_write_keeps_the_old_file(self) -> None:
        self.host.write_json(self.path, {"v": 1})
        full = OSError(28, "No space left on device")
        with mock.patch.object(hostmod.os, "fsync", side_effect=full), self.assertRaises(OSError):
            self.host.write_json(self.path, {"v": 2})
        with self.assertRaises(TypeError):
            self.host.write_json(self.path, {"v": object()})
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"v": 1})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["x.json"])

    def test_a_link_inside_the_root_is_replaced_not_followed(self) -> None:
        target = os.path.join(self.r.outside, "victim.txt")
        with open(target, "w") as handle:
            handle.write("untouched")
        link = os.path.join(self.r.root, "link.txt")
        os.symlink(target, link)
        self.host.write_text(link, "new")
        self.assertFalse(os.path.islink(link))
        with open(target) as handle:
            self.assertEqual(handle.read(), "untouched")


class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.log = Lines()
        self.host = Host(root=self.r.root, home=self.r.home, logger=self.log)

    def test_runner_passes_the_env_exactly(self) -> None:
        polluted = {
            "WINEPREFIX": os.path.expanduser("~/.wine"),
            "DYLD_INSERT_LIBRARIES": "x",
            "GST_PLUGIN_PATH": "/x",
        }
        with mock.patch.dict(os.environ, polluted):
            result = self.host.run(["/usr/bin/env"], {"A": "1", "B": "two words"}, mutates=False)
            empty = self.host.run(["/usr/bin/env"], {}, mutates=False)
        self.assertEqual(result.rc, 0)
        self.assertEqual(sorted(result.stdout.splitlines()), ["A=1", "B=two words"])
        self.assertEqual(empty.stdout, "")

    def test_fake_host_records_the_exact_env(self) -> None:
        fake = FakeHost([{"argv_prefix": ["/usr/bin/true"]}], root=self.r.root, home=self.r.home)
        fake.run(["/usr/bin/true"], {"ONLY": "this"})
        self.assertEqual(fake.calls[0]["env"], {"ONLY": "this"})

    def test_argv_and_env_must_be_explicit(self) -> None:
        with self.assertRaises(TypeError):
            self.host.run("/usr/bin/true", {})
        with self.assertRaises(TypeError):
            self.host.run(["/usr/bin/true"], None)
        with self.assertRaises(TypeError):
            self.host.run(["/usr/bin/true"], {"N": 1})

    def test_check_raises_with_evidence(self) -> None:
        fake = FakeHost([{"argv_prefix": ["/usr/bin/xcode-select"], "rc": 2, "stderr": "no developer tools"}])
        with self.assertRaises(GameportError) as caught:
            fake.run(["/usr/bin/xcode-select", "-p"], {}, check="CLT_UNAVAILABLE")
        self.assertEqual(caught.exception.code, 42)
        self.assertEqual(caught.exception.evidence, ["xcode-select rc 2", "no developer tools"])
        with self.assertRaises(GameportError) as caught:
            fake.run(["/usr/bin/xcode-select", "-p"], {}, check=True)
        self.assertEqual(caught.exception.name, "INTERNAL")

    def test_timeout_missing_program_and_stdin(self) -> None:
        slow = self.host.run(["/bin/sleep", "5"], {}, timeout=0.2, mutates=False)
        self.assertTrue(slow.timed_out)
        self.assertEqual(slow.rc, -9)
        self.assertLess(slow.duration, 3)
        self.assertFalse(slow.ok)
        missing = self.host.run([os.path.join(self.r.root, "no-such-tool")], {}, mutates=False)
        self.assertEqual(missing.rc, 127)
        echoed = self.host.run(["/bin/cat"], {}, stdin="caf\u00e9", mutates=False)
        self.assertEqual(echoed.stdout, "caf\u00e9")

    def test_log_has_argv_rc_and_duration_with_home_redacted(self) -> None:
        inside_home = os.path.join(self.r.home, "x")
        self.host.run(["/bin/echo", inside_home], {}, mutates=False)
        self.assertIn('run "/bin/echo" "~/x"', self.log.lines[0])
        self.assertRegex(self.log.lines[1], r"^rc=0 duration=\d+\.\d\ds$")
        self.assertFalse(any(self.r.home in line for line in self.log.lines))

    def test_sysroot_only_under_gameport_test(self) -> None:
        self.assertEqual(test_sysroot({"GAMEPORT_TEST_SYSROOT": "/s"}), "")
        self.assertEqual(test_sysroot({"GAMEPORT_TEST": "1", "GAMEPORT_TEST_SYSROOT": "/s"}), "/s")
        fake = FakeHost([{"argv_prefix": ["/s/usr/bin/arch"]}], sysroot="/s")
        fake.run(["/usr/bin/arch", "-x86_64", "/usr/bin/true"], {})
        self.assertEqual(fake.calls[0]["argv"][0], "/s/usr/bin/arch")

    def test_declared_writes_are_guarded_before_the_command_runs(self) -> None:
        fake = FakeHost([{"argv_prefix": ["/usr/bin/tar"]}], root=self.r.root, home=self.r.home)
        staging = os.path.join(self.r.root, "tmp", "op-1")
        fake.run(["/usr/bin/tar", "-x", "-f", "a.tar.gz", "-C", staging], {}, writes=[staging])
        with self.assertRaises(GameportError) as caught:
            fake.run(["/usr/bin/tar", "-x", "-C", self.r.outside], {}, writes=[self.r.outside])
        self.assertEqual(caught.exception.code, 39)
        self.assertEqual(len(fake.calls), 1, "the refused command never started")
        dry = FakeHost(root=self.r.root, home=self.r.home, dry_run=True)
        dry.run(["/usr/bin/tar", "-x", "-C", staging], {}, writes=[staging])
        self.assertEqual(dry.planned[0]["writes"], [staging])

    def test_dry_run_still_runs_probes(self) -> None:
        fake = FakeHost([{"argv_prefix": ["/usr/bin/sw_vers"], "stdout": "27.3\n"}], dry_run=True)
        self.assertEqual(fake.run(["/usr/bin/sw_vers"], {}, mutates=False).stdout, "27.3\n")
        self.assertTrue(fake.run(["/usr/bin/touch", "/x"], {}).dry_run)
        self.assertEqual(fake.commands(), [["/usr/bin/sw_vers"]])


class FakeHostTest(unittest.TestCase):
    def test_scenarios_match_in_order_with_times(self) -> None:
        fake = FakeHost([
            {"argv_prefix": ["/bin/x", "a"], "rc": 1, "times": 1},
            {"argv_prefix": ["/bin/x"], "stdout": "fallback"},
        ])  # fmt: skip
        self.assertEqual(fake.run(["/bin/x", "a"], {}).rc, 1)
        second = fake.run(["/bin/x", "a"], {})
        self.assertEqual((second.rc, second.stdout), (0, "fallback"))
        self.assertEqual(fake.unused(), [])

    def test_delay_beyond_the_timeout_times_out(self) -> None:
        fake = FakeHost([{"argv_prefix": ["/bin/x"], "delay": 10}])
        self.assertTrue(fake.run(["/bin/x"], {}, timeout=1).timed_out)
        self.assertFalse(fake.run(["/bin/x"], {}).timed_out)

    def test_unmatched_command_names_the_argv(self) -> None:
        with self.assertRaisesRegex(AssertionError, "/opt/homebrew/bin/brew"):
            FakeHost().run(["/opt/homebrew/bin/brew", "install", "winetricks"], {})


class FileOperationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.fake = FakeHost(root=self.r.root, home=self.r.home)
        self.src = os.path.join(self.r.outside, "src")
        os.makedirs(os.path.join(self.src, "sub"))
        with open(os.path.join(self.src, "sub", "f.txt"), "w") as handle:
            handle.write("data")
        os.symlink("/etc/hosts", os.path.join(self.src, "hosts-link"))

    def test_copy_tree_clone_on_one_volume_clones(self) -> None:
        dst = os.path.join(self.r.root, "bottles", "b", "Game.partial")
        result = self.fake.copy_tree_clone(self.src, dst)
        self.assertTrue(result.ok)
        self.assertEqual(self.fake.calls[0]["argv"], [CP, "-c", "-R", self.src + "/", dst])
        self.assertEqual(tree_snapshot(dst), tree_snapshot(self.src))
        with self.assertRaises(GameportError) as caught:
            self.fake.copy_tree_clone(self.src, dst)
        self.assertEqual(caught.exception.name, "CONFLICT")

    def test_copy_tree_clone_across_volumes_copies(self) -> None:
        with mock.patch.object(FakeHost, "_same_volume", return_value=False):
            self.fake.copy_tree_clone(self.src, os.path.join(self.r.root, "copy"))
        self.assertEqual(self.fake.calls[0]["argv"][:2], [CP, "-R"])

    def test_copy_failure_is_returned(self) -> None:
        self.fake.add([CP], rc=1, stderr="cp: No space left on device")
        result = self.fake.copy_tree_clone(self.src, os.path.join(self.r.root, "copy"))
        self.assertEqual((result.rc, result.excerpt()), (1, ["cp: No space left on device"]))

    def test_rename_and_symlink_conflicts(self) -> None:
        a = self.fake.write_text(os.path.join(self.r.root, "a"), "a")
        b = self.fake.write_text(os.path.join(self.r.root, "b"), "b")
        with self.assertRaises(GameportError):
            self.fake.rename(a, b)
        self.fake.rename(a, b, overwrite=True)
        with open(b) as handle:
            self.assertEqual(handle.read(), "a")
        link = self.fake.symlink("one", os.path.join(self.r.root, "l"))
        with self.assertRaises(GameportError):
            self.fake.symlink("two", link)
        self.fake.symlink("two", link, replace=True)
        self.assertEqual(os.readlink(link), "two")

    def test_chmod_tree_readonly_skips_links(self) -> None:
        tree = os.path.join(self.r.root, "runtime")
        os.makedirs(os.path.join(tree, "lib"))
        with open(os.path.join(tree, "lib", "x.so"), "w") as handle:
            handle.write("x")
        outside_file = os.path.join(self.r.outside, "keep-writable")
        with open(outside_file, "w") as handle:
            handle.write("w")
        os.symlink(outside_file, os.path.join(tree, "lib", "link"))
        self.fake.chmod_tree_readonly(tree)
        for path in (tree, os.path.join(tree, "lib"), os.path.join(tree, "lib", "x.so")):
            self.assertEqual(stat.S_IMODE(os.lstat(path).st_mode) & 0o222, 0, path)
        self.assertTrue(os.stat(outside_file).st_mode & 0o200)
        self.fake.remove(tree)
        self.assertFalse(os.path.exists(tree))

    def test_chmod_tree_user_writable_skips_links_and_is_guarded(self) -> None:
        tree = os.path.join(self.r.root, "copy")
        os.makedirs(os.path.join(tree, "Data"))
        with open(os.path.join(tree, "Data", "save.dat"), "w") as handle:
            handle.write("x")
        outside_file = os.path.join(self.r.outside, "stays-read-only")
        with open(outside_file, "w") as handle:
            handle.write("r")
        os.chmod(outside_file, 0o444)
        self.addCleanup(os.chmod, outside_file, 0o644)
        os.symlink(outside_file, os.path.join(tree, "Data", "link"))
        self.fake.chmod_tree_readonly(tree)
        os.chmod(os.path.join(tree, "Data", "save.dat"), 0o400)
        self.fake.chmod_tree_user_writable(tree)
        self.assertEqual(stat.S_IMODE(os.lstat(tree).st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(os.lstat(os.path.join(tree, "Data")).st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(os.lstat(os.path.join(tree, "Data", "save.dat")).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(outside_file).st_mode), 0o444, "a link is never followed")
        with self.assertRaises(GameportError) as caught:
            self.fake.chmod_tree_user_writable(self.r.outside)
        self.assertEqual(caught.exception.name, "WRITE_REFUSED")
        self.assertEqual(stat.S_IMODE(os.stat(outside_file).st_mode), 0o444)

    def test_xattr_commands_act_on_links_themselves(self) -> None:
        path = self.fake.write_text(os.path.join(self.r.root, "f"), "x")
        self.fake.set_xattr(path, "com.apple.quarantine", "0081;x")
        self.assertEqual(self.fake.list_xattrs(path), ["com.apple.quarantine"])
        self.fake.remove_xattr(path, "com.apple.quarantine", recursive=True)
        self.fake.remove_xattr(path, "com.apple.quarantine")
        argvs = self.fake.commands()
        self.assertEqual(argvs[0], [XATTR, "-w", "-s", "com.apple.quarantine", "0081;x", path])
        self.assertEqual(argvs[2], [XATTR, "-d", "-r", "-s", "com.apple.quarantine", path])
        self.assertEqual(self.fake.list_xattrs(path), [])

    def test_locks_and_free_space(self) -> None:
        lock_path = os.path.join(self.r.root, "state", "locks", "global.lock")
        first = self.fake.try_lock(lock_path, holder='{"pid": 1}')
        self.assertIsNotNone(first)
        self.assertIsNone(self.fake.try_lock(lock_path))
        first.release()
        again = self.fake.try_lock(lock_path)
        self.assertIsNotNone(again)
        again.release()
        shared = [self.fake.try_lock(lock_path, shared=True) for _ in range(2)]
        self.assertTrue(all(shared))
        self.assertIsNone(self.fake.try_lock(lock_path))
        for lock in shared:
            lock.release()
        self.assertGreater(Host.free_bytes(os.path.join(self.r.root, "missing", "child")), 0)


if __name__ == "__main__":
    unittest.main()
