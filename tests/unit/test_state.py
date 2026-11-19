"""Root resolution and suitability, layout/config/manifest state, and locks."""

from __future__ import annotations

import json
import os
import plistlib
import stat
import subprocess
import unittest

from tests.support.fakehost import FakeHost
from tests.support.tmproots import make_dir, make_roots, spaced_unicode_dir

from gameport import state as st
from gameport.errors import REPO_DIR, GameportError
from gameport.host import Host

DF_OUTPUT = (
    "Filesystem   512-blocks      Used  Available Capacity  Mounted on\n"
    "/dev/disk3s5 1942597960 418000120 1468366456    23%    /System/Volumes/Data\n"
)  # captured on the target Mac with /bin/df -P
UNINSTALL_README = "gameport was uninstalled on 2026-11-19T10:00:00Z. These were kept here:\n"
SHA = "a" * 64


def put(folder: str, *paths: str) -> str:
    """Make folder and each path in it: a folder when the path ends with "/", else a small file."""
    os.makedirs(folder, exist_ok=True)
    for rel in paths:
        full = os.path.join(folder, rel)
        os.makedirs(full if rel.endswith("/") else os.path.dirname(full), exist_ok=True)
        if not rel.endswith("/"):
            with open(full, "w", encoding="utf-8") as handle:
                handle.write(UNINSTALL_README if rel == "README.txt" else "mine\n")
    return folder


def diskutil_plist(**overrides: object) -> str:
    """The keys gameport reads from `diskutil info -plist` (values captured for this Mac's Data volume)."""
    info = {"FilesystemType": "apfs", "FilesystemName": "APFS", "MountPoint": "/System/Volumes/Data",
            "Internal": True, "WritableVolume": True, "DeviceNode": "/dev/disk3s5"}  # fmt: skip
    info.update(overrides)
    return plistlib.dumps({k: v for k, v in info.items() if v is not None}).decode()


def volume_host(**plist: object) -> FakeHost:
    return FakeHost([
        {"argv_prefix": [st.DF, "-P"], "stdout": DF_OUTPUT},
        {"argv_prefix": [st.DISKUTIL, "info", "-plist", "/System/Volumes/Data"],
         "stdout": diskutil_plist(**plist)},
    ])  # fmt: skip


class RootSuitabilityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, create_root=False)

    def assert_unsuitable(self, func, *args) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            func(*args)
        self.assertEqual((caught.exception.name, caught.exception.code), ("ROOT_UNSUITABLE", 45))
        return caught.exception

    def test_refused_characters(self) -> None:
        for bad in ("new\nline", 'quo"te', "back\\slash"):
            self.assert_unsuitable(st.check_root_path, os.path.join(self.r.base, bad), self.r.home, REPO_DIR)

    def test_refused_synced_folders(self) -> None:
        for parts in (
            ("Documents", "gp"),
            ("Desktop", "gp"),
            ("Library", "Mobile Documents", "com~apple~CloudDocs"),
        ):
            path = os.path.join(self.r.home, *parts)
            self.assert_unsuitable(st.check_root_path, path, self.r.home, REPO_DIR)
        os.makedirs(os.path.join(self.r.home, "Documents"))
        os.symlink(os.path.join(self.r.home, "Documents"), os.path.join(self.r.base, "docs-link"))
        self.assert_unsuitable(
            st.check_root_path, os.path.join(self.r.base, "docs-link", "gp"), self.r.home, REPO_DIR
        )

    def test_refused_inside_the_repo_and_files(self) -> None:
        self.assert_unsuitable(st.check_root_path, os.path.join(REPO_DIR, "state"), self.r.home, REPO_DIR)
        a_file = os.path.join(self.r.base, "file")
        open(a_file, "w").close()
        self.assert_unsuitable(st.check_root_path, a_file, self.r.home, REPO_DIR)

    def test_refused_home_and_folders_holding_other_files(self) -> None:
        for path in (self.r.home, self.r.base, "/"):
            err = self.assert_unsuitable(st.check_root_path, path, self.r.home, REPO_DIR)
            self.assertIn("home folder", err.message)
        game = os.path.join(self.r.base, "My Game")
        os.makedirs(os.path.join(game, "Data"))
        open(os.path.join(game, "Game.exe"), "w").close()
        err = self.assert_unsuitable(st.check_root_path, game, self.r.home, REPO_DIR)
        self.assertEqual(err.evidence, [os.path.join(game, "Data"), os.path.join(game, "Game.exe")])
        library = os.path.join(self.r.home, "Library")
        self.assert_unsuitable(st.check_root_path, library, self.r.home, REPO_DIR)
        partial = put(
            os.path.join(self.r.base, "partial"), "state/", "logs/", "bottles/", ".DS_Store", "README.txt"
        )
        st.check_root_path(partial, self.r.home, REPO_DIR)
        open(os.path.join(game, "layout.json"), "w").close()
        st.check_root_path(game, self.r.home, REPO_DIR)

    def test_your_files_in_folders_named_like_gameport_ones_are_refused(self) -> None:
        """SEC-02: the names alone never make a folder gameport's, so setup cannot adopt it and uninstall
        cannot later delete what is in it."""
        gaming = put(
            os.path.join(self.r.base, "Gaming"),
            "bin/backup.sh",
            "cache/notes.txt",
            "logs/2025.txt",
            "games/My Game/Game.exe",
            "games/My Game/Saves/slot1.sav",
        )
        err = self.assert_unsuitable(st.check_root_path, gaming, self.r.home, REPO_DIR)
        self.assertIn("not gameport's", err.message)
        self.assertIn("move them out of it", err.message)
        shown = ["bin/backup.sh", "cache/notes.txt", "games/My Game", "logs/2025.txt"]
        self.assertEqual(err.evidence, [os.path.join(gaming, rel) for rel in shown])
        for rel, stray in (
            ("state/notes.txt", "state/notes.txt"),
            ("state/locks/notes.txt", "state/locks/notes.txt"),
            ("tmp/draft.txt", "tmp/draft.txt"),
            ("cache/downloads/movie.mp4", "cache/downloads/movie.mp4"),
            ("games/demo/Game.exe", "games/demo"),
            ("bottles/old/notes.txt", "bottles/old"),
            ("config.json", "config.json"),
            ("README.md", "README.md"),
        ):
            folder = put(os.path.join(self.r.base, "one " + rel.replace("/", " ")), rel)
            err = self.assert_unsuitable(st.check_root_path, folder, self.r.home, REPO_DIR)
            self.assertEqual(err.evidence, [os.path.join(folder, stray)], rel)
        theirs = put(os.path.join(self.r.base, "their readme"))
        with open(os.path.join(theirs, "README.txt"), "w", encoding="utf-8") as handle:
            handle.write("My notes about this folder\n")
        err = self.assert_unsuitable(st.check_root_path, theirs, self.r.home, REPO_DIR)
        self.assertEqual(err.evidence, [os.path.join(theirs, "README.txt")])

    def test_what_gameport_leaves_in_a_root_is_accepted(self) -> None:
        for label, paths in (
            ("empty", ()),
            (
                "empty layout folders and Finder's files",
                ("bin/", "logs/cli/", "tmp/", ".DS_Store", "bin/.DS_Store"),
            ),
            ("an interrupted first setup", ("state/locks/global.lock", "state/journal/setup.jsonl")),
            (
                "an uninstall that kept a bottle",
                (
                    "README.txt",
                    "bottles/demo/bottle.json",
                    "bottles/demo/prefix/drive_c/users/crossover/save.dat",
                    "games/demo/local.json",
                    "games/demo/recipe.json",
                    "games/other/recipe.json",
                    f"cache/downloads/{SHA}",
                    f"cache/downloads/{SHA}.part",
                    "crossover-bottles/Steam/cxbottle.conf",
                ),
            ),
        ):
            folder = put(os.path.join(self.r.base, label), *paths)
            st.check_root_path(folder, self.r.home, REPO_DIR)

    def test_an_unreadable_folder_is_refused(self) -> None:
        folder = put(os.path.join(self.r.base, "locked"), "logs/private/")
        os.chmod(os.path.join(folder, "logs", "private"), 0)
        err = self.assert_unsuitable(st.check_root_path, folder, self.r.home, REPO_DIR)
        self.assertIn("cannot be read", err.message)

    def test_accepts_spaces_and_non_ascii(self) -> None:
        root = os.path.join(spaced_unicode_dir(self), "My gameport root")
        st.check_root_path(root, self.r.home, REPO_DIR)
        info = st.check_root_suitable(volume_host(), root, self.r.home, REPO_DIR)
        self.assertEqual((info["filesystem"], info["mount_point"]), ("apfs", "/System/Volumes/Data"))

    def test_refused_volumes(self) -> None:
        root = os.path.join(self.r.base, "root")
        for plist in (
            {"FilesystemType": "msdos", "FilesystemName": "MS-DOS (FAT32)"},
            {"FilesystemType": "exfat"},
        ):
            err = self.assert_unsuitable(st.probe_volume, volume_host(**plist), root)
            self.assertIn("local APFS or HFS+", err.message)
        self.assert_unsuitable(st.probe_volume, volume_host(WritableVolume=False), root)
        network = FakeHost([
            {"argv_prefix": [st.DF], "stdout": "Filesystem 512-blocks Used Available Capacity Mounted on\n"
                                               "//me@nas/games 100 50 50 50% /Volumes/games\n"},
            {"argv_prefix": [st.DISKUTIL], "rc": 1, "stdout": plistlib.dumps(
                {"Error": True, "ErrorMessage": "Could not find disk: /Volumes/games"}).decode()},
        ])  # fmt: skip
        err = self.assert_unsuitable(st.probe_volume, network, root)
        self.assertIn("Could not find disk", err.evidence[0])
        broken_df = FakeHost([{"argv_prefix": [st.DF], "rc": 1, "stderr": "df: error"}])
        self.assert_unsuitable(st.probe_volume, broken_df, root)

    def test_hfs_plus_is_accepted(self) -> None:
        host = volume_host(FilesystemType="hfs", FilesystemName="Mac OS Extended (Journaled)")
        self.assertEqual(st.probe_volume(host, self.r.base)["filesystem"], "hfs")


class RootResolutionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, create_root=False)
        self.default = os.path.join(self.r.home, "Library", "Application Support", "gameport")

    def test_flag_then_env_then_default(self) -> None:
        env = {"GAMEPORT_ROOT": os.path.join(self.r.base, "from-env")}
        flag = st.resolve_root(os.path.join(self.r.base, "from-flag"), env, self.r.home)
        self.assertEqual((flag.source, flag.path), ("flag", os.path.join(self.r.base, "from-flag")))
        self.assertEqual(st.resolve_root(None, env, self.r.home).source, "env")
        default = st.resolve_root(None, {}, self.r.home)
        self.assertEqual(
            (default.source, default.path, default.default_path), ("default", self.default, self.default)
        )
        self.assertEqual(st.resolve_root("~/x", {}, self.r.home).path, os.path.join(self.r.home, "x"))

    def test_default_link_points_at_a_custom_root(self) -> None:
        custom = os.path.join(self.r.base, "custom root")
        host = Host(root=custom, home=self.r.home)
        self.assertEqual(st.link_default_root(host, custom, self.r.home), self.default)
        self.assertTrue(os.path.islink(self.default) and os.path.isdir(custom))
        resolved = st.resolve_root(None, {}, self.r.home)
        self.assertEqual((resolved.source, resolved.path), ("default-link", os.path.realpath(custom)))
        self.assertEqual(st.link_default_root(host, custom, self.r.home), self.default)
        with self.assertRaises(GameportError) as caught:
            st.link_default_root(host, os.path.join(self.r.base, "other"), self.r.home)
        self.assertEqual(caught.exception.name, "CONFLICT")
        self.assertFalse(st.unlink_default_root(host, self.r.home, os.path.join(self.r.base, "other")))
        self.assertTrue(st.unlink_default_root(host, self.r.home, custom))
        self.assertFalse(os.path.lexists(self.default))
        self.assertTrue(os.path.isdir(custom))

    def test_an_existing_default_root_is_never_replaced(self) -> None:
        os.makedirs(self.default)
        host = Host(home=self.r.home)
        with self.assertRaises(GameportError) as caught:
            st.link_default_root(host, os.path.join(self.r.base, "new"), self.r.home)
        self.assertEqual(caught.exception.name, "CONFLICT")
        self.assertTrue(os.path.isdir(self.default) and not os.path.islink(self.default))


class StateFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = FakeHost(root=self.r.root, home=self.r.home)
        self.state = st.State(self.r.root, self.host, home=self.r.home)

    def test_layout(self) -> None:
        self.assertIsNone(self.state.layout_version())
        self.state.check_layout()
        self.assertTrue(self.state.ensure_layout())
        self.assertFalse(self.state.ensure_layout())
        with open(self.state.path("layout.json")) as handle:
            self.assertEqual(json.load(handle), {"layout": 1})
        for content in ('{"layout": 2}', "{not json", '{"layout": "1"}'):
            with open(self.state.path("layout.json"), "w") as handle:
                handle.write(content)
            with self.assertRaises(GameportError) as caught:
                self.state.check_layout()
            self.assertEqual(caught.exception.code, 90, content)

    def test_config(self) -> None:
        config = self.state.config()
        self.assertEqual(config["launcher_dir"], "~/Applications/Gameport")
        self.assertEqual(self.state.launcher_dir(), self.r.launcher_dir)
        self.state.update_config(no_gptk=True)
        fresh = st.State(self.r.root, self.host, home=self.r.home)
        self.assertTrue(fresh.config()["no_gptk"])
        with open(self.state.path("config.json"), "w") as handle:
            handle.write("[1, 2]")
        with self.assertRaises(GameportError) as caught:
            st.State(self.r.root, self.host, home=self.r.home).config()
        self.assertEqual(caught.exception.code, 90)

    def test_manifest_entries_and_owned_paths(self) -> None:
        manifest = self.state.manifest()
        self.assertEqual(manifest.entries, [])
        with self.assertRaises(ValueError):
            manifest.add_entry({"id": "x", "kind": "dir"})
        manifest.add_entry(
            {"id": "runtime:a", "kind": "dir", "owned": True, "path": self.state.path("runtimes", "a")}
        )
        launcher = os.path.join(self.r.launcher_dir, "Example Game.app")
        manifest.add_entry({"id": "launcher:example", "kind": "app-bundle", "owned": True, "path": launcher})
        manifest.add_entry({"id": "external:d3dm-cache:example", "kind": "external-cache", "owned": True,
                            "path": "$DARWIN_USER_CACHE_DIR/d3dm/Example.exe"})  # fmt: skip
        manifest.add_entry({"id": "homebrew", "kind": "homebrew", "owned": False, "preexisting": True})
        manifest.add_entry({"id": "runtime:a", "kind": "dir", "owned": True, "path": "runtimes/a", "v": 2})
        with open(self.state.path("manifest.json"), encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["schema"], "gameport.manifest/1")
        self.assertEqual(saved["tool"]["version"], "0.1.0")
        paths = {e["id"]: e.get("path") for e in saved["entries"]}
        self.assertEqual(paths["runtime:a"], "runtimes/a")
        self.assertEqual(paths["launcher:example"], "~/Applications/Gameport/Example Game.app")
        self.assertEqual(len(saved["entries"]), 4)
        self.assertNotIn(self.r.home, json.dumps(saved, ensure_ascii=False))
        self.host.add(["/usr/bin/getconf", "DARWIN_USER_CACHE_DIR"], stdout="/private/var/folders/xy/T/C/\n")
        reloaded = st.State(self.r.root, self.host, home=self.r.home).manifest()
        self.assertEqual(reloaded.find("runtime:a")["v"], 2)
        self.assertEqual(
            reloaded.owned_paths(),
            [self.state.path("runtimes", "a"), launcher, "/private/var/folders/xy/T/C/d3dm/Example.exe"],
        )
        self.assertTrue(reloaded.remove_entry("homebrew"))
        self.assertFalse(reloaded.remove_entry("homebrew"))

    def test_damaged_manifest_is_state_invalid(self) -> None:
        for content in ("{", '{"schema": "other/1", "entries": []}', '{"schema": "gameport.manifest/1"}'):
            with open(self.state.path("manifest.json"), "w") as handle:
                handle.write(content)
            with self.assertRaises(GameportError) as caught:
                self.state.manifest(reload=True)
            self.assertEqual(caught.exception.code, 90)

    def test_the_guard_allows_owned_paths_from_the_manifest(self) -> None:
        cache = os.path.join(self.r.outside, "d3dm", "Example.exe")
        self.state.manifest().add_entry(
            {"id": "external:cache", "kind": "external-cache", "owned": True, "path": cache}
        )
        guarded = Host(root=self.r.root, provider=self.state.extra_allowed, home=self.r.home)
        guarded.makedirs(cache)
        guarded.write_text(os.path.join(self.r.launcher_dir, "x"), "x")
        self.assertTrue(guarded.remove(cache))
        with self.assertRaises(GameportError):
            guarded.write_text(os.path.join(self.r.outside, "other.txt"), "x")

    def test_tool_pointer_runs_the_checkout_shim(self) -> None:
        repo = os.path.join(make_dir(self, "repo with 'quote'"), "check out")
        os.makedirs(os.path.join(repo, "bin"))
        with open(os.path.join(repo, "bin", "gameport"), "w") as handle:
            handle.write('#!/bin/sh\nprintf "%s|" "$@"\n')
        os.chmod(os.path.join(repo, "bin", "gameport"), 0o755)
        pointer = st.State(self.r.root, self.host, home=self.r.home, repo=repo).write_tool_pointer()
        self.assertEqual(stat.S_IMODE(os.stat(pointer).st_mode), 0o755)
        with open(pointer) as handle:
            self.assertEqual(len(handle.read().splitlines()), 2)
        result = subprocess.run(
            [pointer, "game", "launch", "a b"], capture_output=True, text=True, env={}, check=True
        )
        self.assertEqual(result.stdout, "game|launch|a b|")


class GitCommitTest(unittest.TestCase):
    def test_reads_head_without_git(self) -> None:
        repo = make_dir(self)
        git = os.path.join(repo, ".git")
        os.makedirs(os.path.join(git, "refs", "heads"))
        with open(os.path.join(git, "HEAD"), "w") as handle:
            handle.write("ref: refs/heads/main\n")
        self.assertIsNone(st.git_commit(repo))
        with open(os.path.join(git, "packed-refs"), "w") as handle:
            handle.write("# pack-refs with: peeled\n" + "a" * 40 + " refs/heads/main\n")
        self.assertEqual(st.git_commit(repo), "a" * 40)
        with open(os.path.join(git, "refs", "heads", "main"), "w") as handle:
            handle.write("b" * 40 + "\n")
        self.assertEqual(st.git_commit(repo), "b" * 40)
        worktree = make_dir(self)
        os.makedirs(os.path.join(git, "worktrees", "w"))
        with open(os.path.join(git, "worktrees", "w", "HEAD"), "w") as handle:
            handle.write("ref: refs/heads/main\n")
        with open(os.path.join(git, "worktrees", "w", "commondir"), "w") as handle:
            handle.write("../..\n")
        with open(os.path.join(worktree, ".git"), "w") as handle:
            handle.write(f"gitdir: {os.path.join(git, 'worktrees', 'w')}\n")
        self.assertEqual(st.git_commit(worktree), "b" * 40)
        self.assertIsNone(st.git_commit(make_dir(self)))

    def test_valid_ids(self) -> None:
        for good in ("example-game", "_selftest", "store-steam", "winecx-gptk-4.8.3+4.0b3-33039000000000-1"):
            self.assertTrue(st.valid_id(good), good)
        for bad in ("", "../x", "a/b", "Upper", "-lead", "a b", "demo\n", "demo\r\n", "x" * 129):
            self.assertFalse(st.valid_id(bad), repr(bad))


class LockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self)
        self.one = st.State(self.r.root, Host(root=self.r.root, home=self.r.home), home=self.r.home)
        self.two = st.State(self.r.root, Host(root=self.r.root, home=self.r.home), home=self.r.home)

    def test_lock_held(self) -> None:
        with self.one.global_lock("gameport setup"):
            with self.assertRaises(GameportError) as caught, self.two.global_lock("gameport uninstall"):
                self.fail("the second holder must not get the lock")
            err = caught.exception
            self.assertEqual((err.name, err.code), ("LOCKED", 91))
            self.assertIn(f"held by pid {os.getpid()} (gameport setup)", err.evidence[0])
        with self.two.global_lock("gameport uninstall") as lock:
            self.assertIsNotNone(lock.fd)

    def test_bottle_locks(self) -> None:
        with self.one.bottle_lock("demo", shared=True), self.two.bottle_lock("demo", shared=True):
            with self.assertRaises(GameportError) as caught, self.two.bottle_lock("demo"):
                self.fail("exclusive while shared is held")
            self.assertEqual(caught.exception.code, 91)
            with self.two.bottle_lock("other") as lock:
                self.assertFalse(lock.shared)
        with self.assertRaises(GameportError) as caught:
            self.one.bottle_lock("../escape")
        self.assertEqual(caught.exception.name, "USAGE")


if __name__ == "__main__":
    unittest.main()
