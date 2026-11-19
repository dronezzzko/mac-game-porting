"""Anchored validation patterns use fullmatch: a value with a trailing newline is never valid.

re.match with "^...$" lets "name\\n" through, because "$" also matches before a final newline. Recipes and
settings come from files a user may share, so every validator must refuse such values.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from gameport import pins, settings, snapshots, state, wineenv
from gameport.errors import GameportError
from gameport.steps import Journal

SHA = "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818"


class TrailingNewlineTest(unittest.TestCase):
    def test_environment_names(self) -> None:
        with self.assertRaises(ValueError):
            wineenv._check("game", "MY_VAR\n", "1")
        wineenv._check("game", "MY_VAR", "1")

    def test_pins_sha256_and_runtime_ids(self) -> None:
        good = {
            "id": "winecx-gptk-4.8.3",
            "default": True,
            "urls": ["https://example.com/a"],
            "size": 1,
            "sha256": SHA,
        }
        self.assertFalse([p for p in pins._runtime_problems(0, good) if "sha256" in p or ".id " in p])
        bad_sha = dict(good, sha256=SHA + "\n")
        self.assertTrue([p for p in pins._runtime_problems(0, bad_sha) if "sha256" in p])
        bad_id = dict(good, id="winecx-gptk-4.8.3\n")
        self.assertTrue([p for p in pins._runtime_problems(0, bad_id) if ".id " in p])

    def test_operation_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                Journal(None, tmp, "op\n", "run")
            Journal(None, tmp, "op", "run")

    def test_dll_override_names(self) -> None:
        name, _ = settings.key_spec("dll_overrides.d3d11")
        self.assertEqual(name, "dll_overrides.d3d11")
        with self.assertRaises(GameportError):
            settings.key_spec("dll_overrides.d3d\n11")
        self.assertIsNone(settings._DLL.fullmatch("d3d11\n"))

    def test_snapshot_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "bottles", "b1", "snapshots"))
            self.assertTrue(snapshots._REASON.fullmatch("pre-deps"))
            self.assertIsNone(snapshots._REASON.fullmatch("pre-deps\n"))

    def test_ids(self) -> None:
        self.assertTrue(state.valid_id("demo"))
        self.assertFalse(state.valid_id("demo\n"))


if __name__ == "__main__":
    unittest.main()
