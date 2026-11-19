"""data/exit-codes.json against the DESIGN 5.3 table, errors.py, stage 0's constants and README.md's
anchors."""

from __future__ import annotations

import json
import os
import re
import unittest

from gameport import errors

DESIGN = os.path.join(errors.REPO_DIR, "docs", "research", "DESIGN.md")
README = os.path.join(errors.REPO_DIR, "README.md")

# Transcribed from DESIGN.md 5.3 (names already read as gameport, reconciliation O1).
EXPECTED = {
    0: "OK", 1: "INTERNAL", 2: "USAGE", 3: "PENDING",
    10: "NEEDS_ADMIN_PASSWORD", 11: "NEEDS_CLT_DIALOG", 12: "NEEDS_ROSETTA_LICENSE", 13: "NEEDS_GPTK_IMAGE",
    14: "NEEDS_GPTK_LICENSE", 15: "NEEDS_GATEKEEPER_APPROVAL", 16: "NEEDS_FILES_ACCESS",
    17: "NEEDS_SCREEN_RECORDING",
    18: "NEEDS_STORE_SIGN_IN", 19: "NEEDS_INSTALLER_WINDOW", 20: "NEEDS_CONFIRMATION", 21: "NEEDS_PATH",
    22: "NEEDS_CHOICE", 23: "NEEDS_VISUAL_CHECK", 24: "NEEDS_OPT_IN", 25: "NEEDS_INSTALLER_EULA",
    26: "NEEDS_GUI_SESSION",
    30: "PATH_NOT_FOUND", 31: "PATH_UNSUPPORTED", 32: "PATH_NO_PERMISSION", 33: "PATH_FORBIDDEN",
    34: "NO_WINDOWS_GAME", 35: "VERDICT_BLOCKED", 36: "SOURCE_CHANGED", 37: "INPLACE_CONFLICT",
    38: "GAME_UNSUPPORTED", 39: "WRITE_REFUSED",
    40: "HOST_UNSUPPORTED", 41: "ROSETTA_UNAVAILABLE", 42: "CLT_UNAVAILABLE", 43: "HOMEBREW_FAILED",
    44: "DISK_SPACE", 45: "ROOT_UNSUITABLE", 46: "NOT_ADMIN_ACCOUNT",
    50: "NETWORK", 51: "CHECKSUM_MISMATCH", 52: "SIGNATURE_INVALID", 53: "QUARANTINE_BLOCKED",
    54: "GPTK_IMAGE_INVALID", 55: "IMAGE_ATTACH_FAILED", 56: "RUNTIME_INCOMPATIBLE", 57: "UNPINNED_ARTIFACT",
    80: "WINE_FAILED", 81: "INSTALLER_FAILED", 82: "DEPENDENCY_FAILED", 83: "LAUNCH_FAILED",
    84: "RENDER_UNPROVEN", 85: "SELFTEST_FAILED", 86: "TIMEOUT", 87: "LAUNCHER_FAILED",
    88: "FILE_CHANGE_FAILED", 89: "COPY_VERIFY_FAILED",
    90: "STATE_INVALID", 91: "LOCKED", 92: "BOTTLE_BUSY", 93: "NOT_FOUND", 94: "CONFLICT",
    95: "UNINSTALL_INCOMPLETE", 96: "NOTHING_TO_UNDO", 97: "RECIPE_INVALID",
    100: "STORE_RUNTIME_UNSUPPORTED", 101: "STORE_INSTALL_FAILED", 102: "STORE_BOOTSTRAP_FAILED",
    130: "INTERRUPTED", 143: "TERMINATED",
}  # fmt: skip
STAGE0 = [2, 3, 10, 11, 12, 26, 40, 41, 42, 43, 44, 46, 50, 51, 52, 130]
RANGES = [
    (0, 3),
    (10, 26),
    (30, 39),
    (40, 46),
    (50, 57),
    (80, 89),
    (90, 97),
    (100, 102),
    (130, 130),
    (143, 143),
]


class ExitCodeTableTest(unittest.TestCase):
    def setUp(self) -> None:
        with open(errors.EXIT_CODES_FILE, encoding="utf-8") as handle:
            self.table = json.load(handle)
        self.rows = self.table["codes"]

    def test_codes_and_names_are_unique(self) -> None:
        codes = [row["code"] for row in self.rows]
        names = [row["name"] for row in self.rows]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(names), len(set(names)))

    def test_every_design_row_is_present_with_its_name(self) -> None:
        self.assertEqual({row["code"]: row["name"] for row in self.rows}, EXPECTED)

    def test_sysexits_and_shell_ranges_are_unused(self) -> None:
        codes = {row["code"] for row in self.rows}
        self.assertFalse(codes & set(range(64, 79)), "64-78 belong to sysexits(3)")
        self.assertFalse(codes & set(range(126, 129)), "126-128 belong to the shell")
        reserved = {(r["from"], r["to"]) for r in self.table["reserved"]}
        self.assertEqual(reserved, {(64, 78), (126, 128)})

    def test_codes_sit_in_the_design_ranges(self) -> None:
        for row in self.rows:
            self.assertTrue(any(lo <= row["code"] <= hi for lo, hi in RANGES), row)
            self.assertTrue(0 <= row["code"] <= 255)

    def test_every_row_has_class_when_and_next_step(self) -> None:
        for row in self.rows:
            for key in ("class", "when", "next_step"):
                self.assertIsInstance(row.get(key), str, f"{row['name']} {key}")
                self.assertTrue(row[key].strip(), f"{row['name']} has an empty {key}")
            self.assertRegex(row["name"], r"^[A-Z][A-Z0-9_]*$")
            for optional in ("command", "url"):
                if optional in row:
                    self.assertTrue(row[optional].strip())

    def test_hands_on_codes_are_classed_hands_on_or_input(self) -> None:
        for row in self.rows:
            if 10 <= row["code"] <= 26:
                self.assertTrue(row["class"].startswith(("hands-on", "input")), row)

    def test_stage0_subset(self) -> None:
        self.assertEqual(self.table["stage0_codes"], STAGE0)
        codes = {row["code"] for row in self.rows}
        self.assertTrue(set(STAGE0) <= codes)

    def test_facts_are_lists_of_ids(self) -> None:
        for row in self.rows:
            for fact in row.get("facts", []):
                self.assertRegex(fact, r"^[a-z]+(-[a-z0-9]+| rec \d+)$")

    def test_urls_are_https(self) -> None:
        for row in self.rows:
            if "url" in row:
                self.assertTrue(row["url"].startswith("https://"), row["url"])

    @unittest.skipUnless(os.path.exists(DESIGN), "docs/research/DESIGN.md is not in this checkout")
    def test_matches_the_design_table(self) -> None:
        with open(DESIGN, encoding="utf-8") as handle:
            text = handle.read()
        section = text[text.index("### 5.3 Exit codes") : text.index("### 5.4 Path input")]
        found = {}
        for line in section.splitlines():
            match = re.match(r"^\| (\d+)(?: / (\d+))? \| ([A-Z_]+)(?: / ([A-Z_]+))? \|", line)
            if match:
                found[int(match.group(1))] = match.group(3)
                if match.group(2):
                    found[int(match.group(2))] = match.group(4)
        self.assertEqual(found, EXPECTED)


class RenderTest(unittest.TestCase):
    def test_markdown_has_one_anchored_row_per_code(self) -> None:
        text = errors.render_markdown()
        lines = text.splitlines()
        self.assertEqual(lines[0], "| Code | Name | Class | Raised when | Next step |")
        self.assertEqual(len(lines), 2 + len(EXPECTED))
        for code, name in EXPECTED.items():
            self.assertIn(f'| <a id="exit-{code}"></a>{code} | `{name}` |', text)
        self.assertTrue(text.endswith("\n"))

    def test_text_lists_every_name(self) -> None:
        text = errors.render_text()
        for name in EXPECTED.values():
            self.assertIn(name, text)
        self.assertNotIn("`", text)

    def test_rows_are_sorted(self) -> None:
        codes = [row["code"] for row in errors.rows()]
        self.assertEqual(codes, sorted(codes))


def readme_anchors(text: str) -> set[int]:
    """The codes of README.md's `<a id="exit-N"></a>` anchors, which every error's docs link lands on."""
    return {int(code) for code in re.findall(r'<a id="exit-(\d+)"></a>', text)}


class ConsistencyTest(unittest.TestCase):
    """DESIGN 14.2: data/exit-codes.json, errors.py, stage 0's constants and README.md's anchors agree."""

    def test_exit_codes_consistent(self) -> None:
        table = errors.load_table()
        rows = table["codes"]
        for row in rows:
            with self.subTest(name=row["name"]):
                self.assertEqual(errors.code_for(row["name"]), row["code"])
                self.assertEqual(errors.row_for_code(row["code"])["name"], row["name"])
        with open(os.path.join(errors.REPO_DIR, "setup"), encoding="utf-8") as handle:
            setup_text = handle.read()
        pattern = re.compile(r"^EX_([A-Z0-9_]+)=(\d+)$", re.MULTILINE)
        constants = {m.group(1): int(m.group(2)) for m in pattern.finditer(setup_text)}
        self.assertTrue(constants, "setup defines no EX_ constants")
        by_name = {row["name"]: row["code"] for row in rows}
        self.assertEqual({name: by_name.get(name) for name in constants}, constants)
        self.assertEqual(sorted(constants.values()), sorted(table["stage0_codes"]))
        with open(README, encoding="utf-8") as handle:
            anchors = readme_anchors(handle.read())
        self.assertEqual(anchors, {row["code"] for row in rows}, "README.md's #exit-N anchors")

    def test_readme_anchors_are_read_from_the_exit_code_table(self) -> None:
        rows = '| <a id="exit-0"></a>0 | `OK` |\n| <a id="exit-84"></a>84 | `RENDER_UNPROVEN` |\n'
        text = rows + "see [the table](#exit-3)\n"
        self.assertEqual(readme_anchors(text), {0, 84})


if __name__ == "__main__":
    unittest.main()
