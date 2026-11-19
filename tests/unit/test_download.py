"""Pinned downloads: curl's exact flags, resumable .part files, size and sha256, mirrors, offline folders."""

from __future__ import annotations

import errno
import hashlib
import os
import unittest
from unittest import mock

from tests.support.tmproots import make_dir, make_roots
from tests.unit.test_runtime import CURL, GPHost

from gameport import download, filetree
from gameport.errors import GameportError

PAYLOAD = b"pinned bytes " * 4096
URL_A = "https://downloads.example.com/a/tool.tar.xz"
URL_B = "https://mirror.example.com/b/tool.tar.xz"


def item(data: bytes = PAYLOAD, urls: tuple[str, ...] = (URL_A,)) -> dict:
    return {"id": "tool", "urls": list(urls), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class DownloadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.host = GPHost(root=self.r.root, home=self.r.home)
        self.host.served = {URL_A: PAYLOAD, URL_B: PAYLOAD}
        self.item = item()
        self.part = download.part_path(self.r.root, self.item["sha256"])
        self.cached = download.cached_path(self.r.root, self.item["sha256"])

    def fetch(self, **kwargs) -> str:
        return download.fetch(self.host, self.r.root, self.item, **kwargs)

    def expect(self, name: str, **kwargs) -> GameportError:
        with self.assertRaises(GameportError) as caught:
            self.fetch(**kwargs)
        self.assertEqual(caught.exception.name, name, caught.exception.message)
        return caught.exception

    def curls(self) -> list[list[str]]:
        return [argv for argv in self.host.commands() if argv[0] == CURL]

    def test_exact_curl_command(self) -> None:
        path = self.fetch()
        self.assertEqual(path, self.cached)
        self.assertEqual(
            self.curls(),
            [
                [
                    CURL,
                    "-fL",
                    "--proto",
                    "=https",
                    "--tlsv1.2",
                    "--retry",
                    "5",
                    "--retry-delay",
                    "5",
                    "--connect-timeout",
                    "20",
                    "--speed-limit",
                    "1024",
                    "--speed-time",
                    "60",
                    "-C",
                    "-",
                    "-o",
                    self.part,
                    URL_A,
                ]
            ],
        )
        self.assertFalse(os.path.exists(self.part))
        self.assertEqual(filetree.sha256_file(path), self.item["sha256"])
        env = self.host.calls[0]["env"]
        self.assertEqual(env["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin")

    def test_a_verified_cache_needs_no_network(self) -> None:
        self.fetch()
        self.fetch()
        self.assertEqual(len(self.curls()), 1)

    def test_a_damaged_cache_is_fetched_again(self) -> None:
        self.fetch()
        with open(self.cached, "r+b") as handle:
            handle.write(b"X")
        self.fetch()
        self.assertEqual(len(self.curls()), 2)

    def test_checksum_mismatch(self) -> None:
        self.host.served = {URL_A: PAYLOAD[::-1]}
        err = self.expect("CHECKSUM_MISMATCH")
        self.assertEqual(err.code, 51)
        self.assertFalse(os.path.exists(self.part), "the partial file is deleted")
        self.assertFalse(os.path.exists(self.cached))
        self.assertTrue(any("sha256" in line for line in err.evidence))

    def test_short_file_after_success_is_a_mismatch(self) -> None:
        self.host.served = {URL_A: PAYLOAD[:-10]}
        self.assertEqual(self.expect("CHECKSUM_MISMATCH").code, 51)
        self.assertFalse(os.path.exists(self.part))

    def test_network_resume(self) -> None:
        self.host.curl_failures = [(28, len(PAYLOAD) // 3)]
        err = self.expect("NETWORK")
        self.assertEqual(err.code, 50)
        self.assertEqual(os.path.getsize(self.part), len(PAYLOAD) // 3, "the .part file is kept")
        self.assertTrue(any("curl rc 28" in line for line in err.evidence))
        path = self.fetch()
        self.assertEqual(filetree.sha256_file(path), self.item["sha256"])
        second = self.curls()[-1]
        self.assertEqual(second[second.index("-C") : second.index("-C") + 2], ["-C", "-"])
        self.assertFalse(os.path.exists(self.part))

    def test_mirrors_in_order(self) -> None:
        self.item = item(urls=(URL_A, URL_B))
        self.host.curl_failures = [(6, 0)]
        self.fetch()
        self.assertEqual([argv[-1] for argv in self.curls()], [URL_A, URL_B])

    def test_a_bad_mirror_then_a_good_one(self) -> None:
        self.item = item(urls=(URL_A, URL_B))
        self.host.served[URL_A] = PAYLOAD[::-1]
        self.assertEqual(filetree.sha256_file(self.fetch()), self.item["sha256"])

    def test_a_bad_mirror_then_a_network_failure(self) -> None:
        self.item = item(urls=(URL_A, URL_B))
        self.host.served[URL_A] = PAYLOAD[::-1]
        curl = self.host.handlers[CURL]

        def cut_off_b(argv):
            if argv[-1] == URL_B:
                self.host.curl_failures = [(28, len(PAYLOAD) // 2)]
            return curl(argv)

        self.host.handlers[CURL] = cut_off_b
        err = self.expect("CHECKSUM_MISMATCH")
        self.assertEqual(os.path.getsize(self.part), len(PAYLOAD) // 2)
        self.assertIn("partial file is kept", err.message)
        self.assertNotIn("was deleted", err.message)

    def test_plain_http_is_never_used(self) -> None:
        self.item = item(urls=("http://downloads.example.com/a/tool.tar.xz", URL_A))
        self.fetch()
        self.assertEqual([argv[-1] for argv in self.curls()], [URL_A])

    def test_an_oversized_part_starts_again(self) -> None:
        os.makedirs(os.path.dirname(self.part))
        with open(self.part, "wb") as handle:
            handle.write(PAYLOAD + b"extra")
        self.fetch()
        self.assertEqual(len(self.curls()), 1)

    def test_a_complete_part_is_verified_without_curl(self) -> None:
        os.makedirs(os.path.dirname(self.part))
        with open(self.part, "wb") as handle:
            handle.write(PAYLOAD)
        self.fetch()
        self.assertEqual(self.curls(), [])

    def test_free_space_before_and_during(self) -> None:
        with mock.patch.object(self.host, "free_bytes", return_value=100):
            err = self.expect("DISK_SPACE")
        self.assertEqual((err.code, self.curls()), (44, []))
        self.host.add([CURL], rc=23, stderr=f"curl: (23) {os.strerror(errno.ENOSPC)}")
        with mock.patch.object(self.host, "free_bytes", side_effect=[10**9, 10]):
            self.assertEqual(self.expect("DISK_SPACE").code, 44)

    def test_offline_folders_only(self) -> None:
        folder = make_dir(self, "offline")
        with open(os.path.join(folder, "tool.tar.xz"), "wb") as handle:
            handle.write(PAYLOAD)
        self.assertEqual(self.fetch(offline_dirs=[folder]), os.path.join(folder, "tool.tar.xz"))
        self.assertEqual(self.curls(), [])

    def test_offline_wrong_file_is_unpinned_and_kept(self) -> None:
        folder = make_dir(self, "offline")
        wrong = os.path.join(folder, "tool.tar.xz")
        with open(wrong, "wb") as handle:
            handle.write(b"something else")
        err = self.expect("UNPINNED_ARTIFACT", offline_dirs=[folder])
        self.assertEqual(err.code, 57)
        self.assertTrue(os.path.exists(wrong), "a file the user offered is never deleted")

    def test_offline_nothing_found(self) -> None:
        err = self.expect("NETWORK", offline_dirs=[make_dir(self, "empty")])
        self.assertIn("offline", err.message)
        self.assertEqual(self.curls(), [])

    def test_dry_run_downloads_nothing(self) -> None:
        dry = GPHost(root=self.r.root, home=self.r.home, dry_run=True)
        self.assertEqual(download.fetch(dry, self.r.root, self.item), self.cached)
        self.assertEqual(dry.calls, [])

    def test_helpers(self) -> None:
        self.assertEqual(download.human_bytes(479015992), "0.4 GB")
        self.assertEqual(download.human_bytes(3 * 1024**2), "3 MB")
        self.assertEqual(
            download._curl_lines("  1%\r 50%\r\ncurl: (28) timeout\n"), ["1%", "50%", "curl: (28) timeout"]
        )
        self.assertTrue(download.is_no_space(f"ditto: x: {os.strerror(errno.ENOSPC)}"))
