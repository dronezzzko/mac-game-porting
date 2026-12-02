"""verdict.py: tiers, AreWeAntiCheatYet reasons, and the 35 / 38 / 34 stops (DESIGN 8.5)."""

from __future__ import annotations

import re
import unittest
from typing import Any

from gameport import rules, verdict
from gameport.errors import GameportError


def awacy(status: str, by: str, anticheats: list[str] | None = None) -> dict[str, Any]:
    return {
        "match": "Some Game",
        "by": by,
        "status": status,
        "anticheats": anticheats or [],
        "meaning": "Linux",
    }


def report(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "folder",
        "candidates": [{"relpath": "Game.exe", "machine": "x86_64"}],
        "main_exe": "Game.exe",
        "verdict": {"tier": "info", "reasons": []},
        "executables": {"pe": 1, "ne": [], "dos": [], "le": []},
        "limits": {"found": ".exe x1"},
    }
    base.update(fields)
    return base


class AwacyReasonTest(unittest.TestCase):
    def test_denied_by_store_id_blocks(self) -> None:
        for by in ("steam", "epic"):
            with self.subTest(by=by):
                (reason,) = verdict.awacy_reasons(awacy("Denied", by, ["Easy Anti-Cheat"]))
                self.assertEqual(reason["tier"], "blocked")
                self.assertIn("Denied on Linux", reason["text"])

    def test_denied_by_title_only_is_a_warning_to_confirm(self) -> None:
        (reason,) = verdict.awacy_reasons(awacy("Denied", "name"))
        self.assertEqual(reason["tier"], "per-title")
        self.assertIn("confirm", reason["text"])

    def test_vanguard_blocks_by_title_too(self) -> None:
        (reason,) = verdict.awacy_reasons(awacy("Broken", "name", ["Vanguard"]))
        self.assertEqual((reason["tier"], reason["source"]), ("blocked", "compat-25"))

    def test_other_statuses_are_labelled_linux(self) -> None:
        (reason,) = verdict.awacy_reasons(awacy("Supported", "steam", ["Easy Anti-Cheat"]))
        self.assertEqual(reason["tier"], "info")
        self.assertIn("Linux, not macOS", reason["text"])
        self.assertEqual(verdict.awacy_reasons(None), [])


class VerdictTest(unittest.TestCase):
    def marker(self, tier: str, label: str) -> dict[str, Any]:
        return {"id": label, "label": label, "tier": tier, "why": "why", "evidence": [], "source": "s"}

    def test_most_severe_tier_wins_and_reasons_are_ordered(self) -> None:
        markers = {
            "anticheat": [self.marker("per-title", "a")],
            "drm": [self.marker("info", "b")],
            "store": [self.marker("needs-store", "c")],
            "launchers": [],
        }
        result = verdict.verdict(markers, awacy("Denied", "steam"))
        self.assertEqual(result["tier"], "blocked")
        self.assertEqual(
            [r["tier"] for r in result["reasons"]], ["blocked", "per-title", "needs-store", "info"]
        )

    def test_nothing_found(self) -> None:
        result = verdict.verdict({"anticheat": [], "drm": [], "store": [], "launchers": []}, None)
        self.assertEqual((result["tier"], result["reasons"][0]["text"]), ("info", verdict.NOTHING_FOUND))

    def test_no_text_offers_a_way_around_protection(self) -> None:
        markers = rules.data_file("markers.json")
        texts = [m["why"] for m in markers["files"]] + [t["why"] for t in markers["steamdb_tiers"].values()]
        texts += [p["why"] for p in rules.protectors()]
        for text in texts:
            with self.subTest(text=text):
                self.assertIsNone(re.search(r"(?i)\b(bypass|crack|patch|disable|emulat)", text))


class EnforceTest(unittest.TestCase):
    def code(self, data: dict[str, Any]) -> int | None:
        try:
            verdict.enforce(data)
        except GameportError as err:
            self.assertIn("inspect", err.data)
            return err.code
        return None

    def test_blocked_is_35_with_the_report(self) -> None:
        reasons = [{"tier": "blocked", "text": "it uses a kernel anti-cheat"}]
        data = report(verdict={"tier": "blocked", "reasons": reasons})
        with self.assertRaises(GameportError) as caught:
            verdict.enforce(data)
        self.assertEqual((caught.exception.code, caught.exception.name), (35, "VERDICT_BLOCKED"))
        self.assertIn("kernel anti-cheat", caught.exception.message)
        self.assertIs(caught.exception.data["inspect"], data)
        self.assertEqual(
            self.code(report(kind="installer", verdict={"tier": "blocked", "reasons": reasons})), 35
        )

    def test_unsupported_programs_are_38(self) -> None:
        arm = [{"relpath": "Game.exe", "machine": "arm64"}]
        self.assertEqual(self.code(report(candidates=arm)), 38)
        self.assertEqual(self.code(report(candidates=arm, main_exe=None)), 38)
        old = {"pe": 0, "ne": ["OLD.EXE"], "dos": ["SETUP.EXE"], "le": []}
        self.assertEqual(self.code(report(candidates=[], main_exe=None, executables=old)), 38)
        mixed = [{"relpath": "a.exe", "machine": "arm64"}, {"relpath": "b.exe", "machine": "x86_64"}]
        self.assertIsNone(self.code(report(candidates=mixed, main_exe="b.exe")))

    def test_no_program_is_34_and_installers_are_judged_later(self) -> None:
        self.assertEqual(self.code(report(candidates=[], main_exe=None)), 34)
        self.assertIsNone(self.code(report(kind="installer", candidates=[], main_exe=None)))
        self.assertIsNone(self.code(report()))


if __name__ == "__main__":
    unittest.main()
