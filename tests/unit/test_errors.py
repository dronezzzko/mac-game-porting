"""GameportError, next steps, and how errors render (human text and the JSON envelope)."""

from __future__ import annotations

import io
import json
import unittest

from gameport import errors, ui
from gameport.errors import GameportError


class GameportErrorTest(unittest.TestCase):
    def test_code_comes_from_the_table(self) -> None:
        err = GameportError("PATH_NOT_FOUND", "nothing there")
        self.assertEqual((err.name, err.code, err.message), ("PATH_NOT_FOUND", 30, "nothing there"))
        self.assertEqual(errors.code_for("WRITE_REFUSED"), 39)
        self.assertEqual(err.docs_anchor(), "README.md#exit-30")
        self.assertEqual(errors.row_for_code(143)["name"], "TERMINATED")
        self.assertIsNone(errors.row_for_code(64))

    def test_unknown_name_is_a_bug(self) -> None:
        with self.assertRaises(ValueError):
            GameportError("NO_SUCH_CODE", "x")

    def test_default_next_step(self) -> None:
        step = GameportError("NEEDS_GPTK_IMAGE", "no image").next_step_dict()
        self.assertEqual(step["command"], "gameport gptk import <dmg>")
        self.assertTrue(step["url"].startswith("https://developer.apple.com/"))
        self.assertIn("evaluation environment", step["text"])

    def test_string_override_replaces_the_text_only(self) -> None:
        step = GameportError("NEEDS_ADMIN_PASSWORD", "x", next_step="Type your password.").next_step_dict()
        self.assertEqual(step, {"text": "Type your password.", "command": "./setup", "url": None})

    def test_dict_override_merges_and_checks_keys(self) -> None:
        err = GameportError("LAUNCH_FAILED", "x", next_step={"command": "gameport game diagnose demo"})
        self.assertEqual(err.next_step_dict()["command"], "gameport game diagnose demo")
        self.assertIn("diagnose", err.next_step_dict()["text"])
        with self.assertRaises(ValueError):
            GameportError("LAUNCH_FAILED", "x", next_step={"cmd": "nope"})

    def test_a_concrete_command_also_fills_the_texts_template(self) -> None:
        command = "gameport game confirm my-game --main-menu yes"
        step = GameportError("NEEDS_VISUAL_CHECK", "x", next_step={"command": command}).next_step_dict()
        self.assertEqual(step["command"], command)
        self.assertIn(f"`{command}`", step["text"])
        self.assertNotIn("<id>", step["text"])
        own = GameportError("NEEDS_VISUAL_CHECK", "x", next_step={"text": "Look.", "command": command})
        self.assertEqual(own.next_step_dict()["text"], "Look.")

    def test_evidence_and_choices_are_normalised(self) -> None:
        err = GameportError(
            "NEEDS_CHOICE", "pick", evidence="rc 1\nline two", choices=["/a", {"value": "/b", "label": "B"}]
        )
        self.assertEqual(err.evidence, ["rc 1", "line two"])
        self.assertEqual(err.choices, [{"value": "/a", "label": "/a"}, {"value": "/b", "label": "B"}])
        with self.assertRaises(ValueError):
            GameportError("NEEDS_CHOICE", "pick", choices=[{"label": "no value"}])

    def test_data_and_step(self) -> None:
        err = GameportError("WINE_FAILED", "boom", data={"bottle": "demo"}, step="wineboot")
        self.assertEqual((err.data, err.step), ({"bottle": "demo"}, "wineboot"))
        self.assertIn("WINE_FAILED (80)", str(err))


class RenderingTest(unittest.TestCase):
    def test_human_output_ends_with_the_docs_anchor(self) -> None:
        err = GameportError(
            "WINE_FAILED", "wineboot failed", evidence=["wineboot rc 1", "err: oops"], step="boot"
        )
        text = ui.format_error(err, log="/tmp/x.log")
        lines = text.splitlines()
        self.assertEqual(lines[0], "gameport: wineboot failed (step boot)")
        self.assertIn("  wineboot rc 1", lines)
        self.assertTrue(any(line.startswith("next step: ") for line in lines))
        self.assertIn("log: /tmp/x.log", lines)
        self.assertEqual(lines[-1], "docs: README.md#exit-80")

    def test_human_output_lists_choices(self) -> None:
        err = GameportError("NEEDS_CHOICE", "which one?", choices=["/a", "/b"])
        self.assertIn("  2. /b", ui.format_error(err).splitlines())

    def test_envelope_has_exactly_the_contract_keys(self) -> None:
        err = GameportError("NEEDS_PATH", "no path", evidence=["argv had none"])
        env = ui.error_envelope(err, log="/l")
        self.assertEqual(tuple(env), ui.ENVELOPE_KEYS)
        self.assertEqual((env["ok"], env["code"], env["name"], env["log"]), (False, 21, "NEEDS_PATH", "/l"))
        self.assertEqual(env["next_step"]["url"], "README.md#exit-21")
        self.assertEqual(env["data"]["evidence"], ["argv had none"])
        success = ui.envelope(code=0, name="OK", message="done", data={"x": 1})
        self.assertEqual(tuple(success), ui.ENVELOPE_KEYS)
        self.assertEqual(success["next_step"], {"text": None, "command": None, "url": None})

    def test_emit_json_prints_one_ascii_object(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        sink = ui.UI(json_mode=True, stdout=out, stderr=err)
        sink.emit_error(GameportError("PATH_NOT_FOUND", "nothing at /tmp/caf\u00e9"))
        text = out.getvalue()
        self.assertEqual(text.count("\n"), 1)
        self.assertTrue(text.isascii())
        self.assertEqual(json.loads(text)["message"], "nothing at /tmp/caf\u00e9")
        self.assertEqual(err.getvalue(), "")

    def test_display_command_uses_the_checkout_path(self) -> None:
        repo = errors.REPO_DIR
        self.assertEqual(
            ui.display_command("gameport doctor --deep", repo, repo), "bin/gameport doctor --deep"
        )
        elsewhere = ui.display_command("gameport doctor", repo, "/")
        self.assertTrue(elsewhere.endswith("bin/gameport doctor") or "bin/gameport' doctor" in elsewhere)
        self.assertEqual(ui.display_command("./setup", repo, "/"), "./setup")


if __name__ == "__main__":
    unittest.main()
