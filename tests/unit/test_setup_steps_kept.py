"""What ./setup installed reaches the records even when a run stops before stage 1 records it (SPEC 5.4
Records). ./setup also notes each install in ~/Library/Caches/gameport-stage0-installed; stage 1 reads that
note with GAMEPORT_STAGE0_INSTALLED, and its stage0 step deletes the note once the manifest and
state/licenses.json hold what it says.
"""

from __future__ import annotations

import os
import re

from tests.unit.test_setup_cmd import SetupCase

from gameport import gptk_license, setup_steps, system
from gameport.errors import REPO_DIR

BUILD = "26C5035r"


class KeptStage0FactsTest(SetupCase):
    def kept(self) -> str:
        return os.path.join(self.r.home, "Library", "Caches", "gameport-stage0-installed")

    def keep(self, *tokens: str) -> None:
        os.makedirs(os.path.dirname(self.kept()), exist_ok=True)
        with open(self.kept(), "a", encoding="utf-8") as handle:
            handle.write("".join(f"{token}\n" for token in tokens))

    def rosetta_acceptances(self) -> list[tuple[str, str]]:
        found = gptk_license.acceptances(self.r.root)
        return [(a["via"], a["macos_build"]) for a in found if a.get("license") == "rosetta"]

    def rosetta_entry(self) -> tuple[bool, object]:
        entry = self.state().manifest().find("system:rosetta")
        return entry["installed_by_gameport"], entry.get("license")

    def test_the_rerun_after_a_failed_download_records_rosetta(self) -> None:
        self.keep("rosetta:flag", "homebrew")
        self.env[system.STAGE0_ENV] = "homebrew"
        code, env = self.setup("--no-gptk")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.rosetta_entry(), (True, {"via": "flag"}))
        self.assertTrue(self.state().manifest().find("homebrew")["owned"])
        self.assertEqual(self.rosetta_acceptances(), [("flag", BUILD)])
        self.assertFalse(os.path.lexists(self.kept()), "the note goes once its facts are recorded")
        manifest = self.manifest_bytes()
        del self.env[system.STAGE0_ENV]
        code, env = self.setup("--no-gptk")
        self.assertEqual((code, self.statuses(env)["stage0"]), (0, "skipped"))
        self.assertEqual(self.manifest_bytes(), manifest)
        self.assertEqual(self.rosetta_acceptances(), [("flag", BUILD)], "recorded once")

    def test_a_stage1_run_that_stops_before_its_stage0_step_keeps_the_note(self) -> None:
        self.keep("rosetta:prompt")
        self.env[system.STAGE0_ENV] = "rosetta:prompt"
        foreign = os.path.join(self.r.root, "notes.txt")
        with open(foreign, "w", encoding="utf-8") as handle:
            handle.write("not gameport's\n")
        code, env = self.setup("--no-gptk")
        self.assertEqual((code, env["name"]), (45, "ROOT_UNSUITABLE"), env)
        self.assertTrue(os.path.isfile(self.kept()))
        os.remove(foreign)
        del self.env[system.STAGE0_ENV]
        code, env = self.setup("--no-gptk")
        self.assertEqual(code, 0, env)
        self.assertEqual(self.rosetta_entry(), (True, {"via": "prompt"}))
        self.assertEqual(self.rosetta_acceptances(), [("prompt", BUILD)])
        self.assertFalse(os.path.lexists(self.kept()))

    def test_a_note_is_pending_work_for_check_and_dry_run(self) -> None:
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        self.keep("clt")
        code, env = self.setup("--check", "--no-gptk")
        self.assertEqual((code, env["data"]["pending"]), (3, ["stage0"]), env)
        code, env = self.setup("--dry-run", "--no-gptk")
        self.assertEqual(code, 0, env)
        plan = next(s for s in env["data"]["steps"] if s["name"] == "stage0")
        self.assertIn("what an earlier ./setup run installed", plan["plan"])
        self.assertTrue(os.path.isfile(self.kept()), "--check and --dry-run change nothing")
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        self.assertTrue(self.state().manifest().find("system:clt")["installed_by_gameport"])
        self.assertFalse(os.path.lexists(self.kept()))

    def test_a_note_whose_facts_are_recorded_is_still_pending_and_then_deleted(self) -> None:
        self.env[system.STAGE0_ENV] = "clt"
        self.assertEqual(self.setup("--no-gptk")[0], 0)
        del self.env[system.STAGE0_ENV]
        self.assertTrue(self.state().manifest().find("system:clt")["installed_by_gameport"])
        manifest = self.manifest_bytes()
        self.keep("clt")
        code, env = self.setup("--check", "--no-gptk")
        self.assertEqual((code, env["data"]["pending"]), (3, ["stage0"]), env)
        code, env = self.setup("--no-gptk")
        self.assertEqual((code, self.statuses(env)["stage0"]), (0, "done"), env)
        self.assertFalse(os.path.lexists(self.kept()), "a later macOS build never reads its tokens again")
        self.assertEqual(self.manifest_bytes(), manifest, "nothing new to record")

    def test_setup_writes_the_note_stage1_reads(self) -> None:
        with open(os.path.join(REPO_DIR, "setup"), encoding="utf-8") as handle:
            text = handle.read()
        folder = re.search(r"^KEPT_DIR=(\S+)$", text, re.M)
        name = re.search(r"^KEPT_NAME=(\S+)$", text, re.M)
        self.assertIsNotNone(folder and name, "./setup names the note's folder and file")
        self.assertEqual("/".join(setup_steps.STAGE0_KEPT), f"{folder.group(1)}/{name.group(1)}")
        self.assertIn('>>"$HOME/$KEPT_DIR/$KEPT_NAME"', text)
