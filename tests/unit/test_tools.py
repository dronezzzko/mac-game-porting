"""Tests for tools/scan_repo.py, check_skills.py, check_docs.py and check_facts.py on fixture trees, and the
DESIGN.md §2.2 rule that the repository's Python imports only the standard library.

Each tool runs as a subprocess with --root pointing at a small fake repository built in a temporary folder.
Secret, personal-path and e-mail fixtures are assembled at run time so this file never contains them.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "tools"
REPO = TOOLS.parent
LOCAL_MODULES = frozenset({"gameport", "gameport_main", "tests", *(path.stem for path in TOOLS.glob("*.py"))})
SKILL_TOOL = "Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport "
TABLE = "| Code | Name |\n|---|---|\n| 0 | OK |\n| 7 | FAKE_FAILURE |"
FAKE_CLI = '''"""A small stand-in for gameport.cli."""

from __future__ import annotations

import argparse

TABLE = TABLE_TEXT


class FakeError(Exception):
    pass


def doctor(args: object) -> int:
    return 0


def show(args: object) -> int:
    raise FakeError("FAKE_FAILURE")


def help_cmd(args: object) -> int:
    print(TABLE)
    return 0


DISPATCH = {
    ("doctor",): doctor,
    ("game", "show"): show,
    ("game", "delete"): "gameport.cli:show",
    ("help",): "gameport.cli:help_cmd",
    ("uninstall",): doctor,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gameport")
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("doctor").add_argument("--deep", action="store_true")
    game = sub.add_parser("game").add_subparsers(dest="verb")
    game.add_parser("show").add_argument("id")
    game.add_parser("delete").add_argument("id")
    helper = sub.add_parser("help")
    helper.add_argument("topic", choices=["exit-codes"])
    helper.add_argument("--markdown", action="store_true")
    sub.add_parser("uninstall").add_argument("--dry-run", action="store_true")
    return parser
'''.replace("TABLE_TEXT", repr(TABLE))
FAKE_PARSE_ARGV = '''

def parse_argv(argv: list[str]) -> argparse.Namespace:
    """As gameport.cli.parse_argv does: the words after `--` never reach argparse, and one id is refused."""
    head = argv[: argv.index("--")] if "--" in argv else argv
    args = build_parser().parse_args(head)
    if getattr(args, "id", None) == "two":
        raise FakeError("takes exactly one")
    return args
'''
FAKE_MAIN = """from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gameport import cli

args = cli.build_parser().parse_args()
if args.command == "help" and args.markdown:
    print(cli.TABLE)
"""
ANCHORS = '<a id="exit-0"></a><a id="exit-7"></a>'
README = f"# Fake\n\nSee [the guide](docs/guide.md#usage).\n\n## Exit codes\n\n{ANCHORS}\n\n{TABLE}\n"
GUIDE = """# Guide

## Usage

Back to the [readme](../README.md#exit-codes). Not checked offline: [site](https://example.com/missing).

```sh
bin/gameport --json doctor --deep
```

```json
{"ok": true}
```
"""
FACTS = (
    "# Facts\n\n| f | https://example.com/tool.tar.gz https://example.com/missing WINEPREFIX ruff 0.17.5 |\n"
)


def skill_text(
    name: str, extra: str = "", tools: tuple[str, ...] = ("doctor", "game show"), body: str = ""
) -> str:
    entries = "".join(f"  - {SKILL_TOOL}{t} *)\n" for t in tools)
    invocation = "disable-model-invocation: true\n" if name in ("gameport-setup", "gameport-update") else ""
    head = f'name: {name}\ndescription: Checks fake games. Use when testing.\nargument-hint: "[path]"\n'
    command = '"${CLAUDE_SKILL_DIR}/../../../bin/gameport" --json doctor'
    text = body or f"Read [the notes](references/notes.md) when needed.\n\n```sh\n{command}\n```\n"
    return f"---\n{head}{invocation}{extra}allowed-tools:\n{entries}---\n{text}"


SKILLS = ("gameport", "gameport-setup", "gameport-troubleshoot", "gameport-tune", "gameport-update")


class ToolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gameport-tools-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        files = {
            "src/gameport/__init__.py": "from __future__ import annotations\n",
            "src/gameport/cli.py": FAKE_CLI,
            "src/gameport_main.py": FAKE_MAIN,
            "data/exit-codes.json": json.dumps(
                {"codes": [{"code": 0, "name": "OK"}, {"code": 7, "name": "FAKE_FAILURE"}]}
            ),
            "tests/test_fake.py": "def test_codes(rc=0):\n    assert rc == 0\n    assert 'FAKE_FAILURE'\n",
            "README.md": README,
            "docs/guide.md": GUIDE,
            "docs/research/FACTS.md": FACTS,
        }
        for name in SKILLS:
            files[f".claude/skills/{name}/SKILL.md"] = skill_text(name)
            files[f".claude/skills/{name}/references/notes.md"] = "# Notes\n"
        for rel, text in files.items():
            self.write(rel, text)
        self.env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        self.env.update(HOME=str(self.tmp / "home"), USER="nobodyhere")

    def write(self, rel: str, content: str | bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def run_tool(self, tool: str, *args: str, env: dict[str, str] | None = None) -> tuple[int, str]:
        cmd = [sys.executable, "-I", "-B", str(TOOLS / tool), "--root", str(self.root), *args]
        proc = subprocess.run(
            cmd, capture_output=True, text=True, env=env or self.env, timeout=120, check=False
        )
        return proc.returncode, proc.stdout

    def assert_finds(self, tool: str, *needles: str, env: dict[str, str] | None = None) -> str:
        rc, out = self.run_tool(tool, env=env)
        self.assertEqual(rc, 1, out)
        for needle in needles:
            self.assertIn(needle, out)
        return out

    def assert_clean(self, tool: str) -> None:
        rc, out = self.run_tool(tool)
        self.assertEqual((rc, out), (0, ""))


class ScanRepoTest(ToolTest):
    def test_valid_tree_is_clean(self) -> None:
        self.assert_clean("scan_repo.py")

    def test_markers(self) -> None:
        self.write(
            "src/gameport/extra.py", "from __future__ import annotations\n\nVALUE = 1  # TODO: later\n"
        )
        self.write("docs/research/FACTS.md", FACTS + "A stub row.\n")
        out = self.assert_finds(
            "scan_repo.py", "src/gameport/extra.py:3: [marker]", "docs/research/FACTS.md:4: [marker]"
        )
        self.assertEqual(out.count("[marker]"), 2)

    def test_marker_exemptions(self) -> None:
        self.write("tests/test_more.py", "# TODO and a stub are fine in tests\n")
        self.write("docs/research/DESIGN.md", "The launcher stub.\n")
        self.write("docs/notes.md", "CW HACK 22435 adds a hook. WINEDEBUG=fixme-all.\n")
        self.write("tools/scan_repo.py", 'WORDS = ("TODO",)  # scan-allow: pattern list\n')
        self.assert_clean("scan_repo.py")
        self.write("tools/scan_repo.py", 'WORDS = ("TODO",)\n')
        self.assert_finds("scan_repo.py", "tools/scan_repo.py:1: [marker]")

    def test_unimplemented_functions(self) -> None:
        body = "def later():\n    pass\n\n\ndef dots():\n    ...\n\n\n"
        body += "def raises():\n    raise NotImplementedError\n"
        self.write("src/gameport/extra.py", body)
        out = self.assert_finds("scan_repo.py", "extra.py:1: [unimplemented]", "extra.py:5:", "extra.py:9:")
        self.assertEqual(out.count("[unimplemented]"), 3)

    def test_unimplemented_exemptions(self) -> None:
        self.write("tests/test_more.py", "def helper():\n    pass\n")
        overload = (
            "from typing import overload\n\n\n@overload\ndef f(x: int) -> int: ...\ndef f(x):\n    return x\n"
        )
        self.write("src/gameport/typed.py", overload)
        self.assert_clean("scan_repo.py")

    def test_dispatch_problems(self) -> None:
        cli = FAKE_CLI.replace(
            '("game", "delete"): "gameport.cli:show"', '("game", "delete"): "gameport.cli:gone"'
        )
        cli = cli.replace('("uninstall",): doctor,', '("nosuch",): doctor,')
        self.write("src/gameport/cli.py", cli)
        self.assert_finds(
            "scan_repo.py",
            "target of 'game delete' does not resolve",
            "dispatch key 'nosuch' is not a subcommand",
            "subcommand 'uninstall' has no dispatch entry",
        )

    def test_dispatch_missing_cli(self) -> None:
        (self.root / "src/gameport/cli.py").unlink()
        self.assert_finds("scan_repo.py", "src/gameport/cli.py: [dispatch] missing")

    def test_exit_codes_raised_and_tested(self) -> None:
        codes = [
            {"code": 0, "name": "OK"},
            {"code": 7, "name": "FAKE_FAILURE"},
            {"code": 9, "name": "NEVER_USED"},
        ]
        codes.append({"code": 8, "name": "NUMBERED"})
        self.write("data/exit-codes.json", json.dumps({"codes": codes}, indent=1))
        self.write("src/gameport/more.py", "def go():\n    raise SystemExit(8)\n")
        self.write("tests/test_numbered.py", "def test_it(rc=8):\n    assert rc == 8\n")
        out = self.assert_finds(
            "scan_repo.py", "9 NEVER_USED is never raised", "9 NEVER_USED is not referenced"
        )
        self.assertNotIn("NUMBERED", out)
        self.assertNotIn("FAKE_FAILURE", out)

    def test_exit_code_raise_forms(self) -> None:
        codes = [
            {"code": 0, "name": "OK"},
            {"code": 7, "name": "FAKE_FAILURE"},
            {"code": 86, "name": "TIMEOUT"},
        ]
        codes += [{"code": 11, "name": "NEEDS_CLT"}, {"code": 54, "name": "IMAGE_INVALID"}]
        self.write("data/exit-codes.json", json.dumps({"codes": codes}))
        self.write("tests/test_more.py", "TIMEOUT NEEDS_CLT IMAGE_INVALID\n")
        self.write("src/gameport/more.py", "def wait(timeout):\n    return timeout\n")
        out = self.assert_finds("scan_repo.py", "86 TIMEOUT is never raised")
        self.write("src/gameport/more.py", "class ImageInvalidError(Exception):\n    code = 54\n\n\n")
        self.write("src/gameport/use.py", "def check():\n    raise ImageInvalidError()\n")
        self.write("setup", '#!/bin/sh\nEX_NEEDS_CLT=11\nexit "$EX_NEEDS_CLT"\n')
        out = self.assert_finds("scan_repo.py", "86 TIMEOUT is never raised")
        self.assertNotIn("IMAGE_INVALID", out)
        self.assertNotIn("NEEDS_CLT", out)

    def test_binaries(self) -> None:
        self.write("data/blob.bin", b"abc\x00def")
        self.write("lib/helper.dll", "text, but the name is a Windows library\n")
        self.write("data/thin", b"\xcf\xfa\xed\xfe" + b"\x01" * 60)
        self.write("data/image", b"\x01" * 600 + b"koly" + b"\x01" * 508)
        out = self.assert_finds(
            "scan_repo.py", "data/blob.bin: [binary] contains NUL", "lib/helper.dll: [binary]"
        )
        self.assertIn("data/thin: [binary] Mach-O content", out)
        self.assertIn("data/image: [binary] UDIF content", out)
        self.write("data/blob.bin", "plain text\n")
        self.assertNotIn("blob.bin", self.run_tool("scan_repo.py")[1])

    def test_secrets(self) -> None:
        token = "gh" + "p_" + "A1b2" * 9
        lines = [f"token {token}", "-----BEGIN " + "OPENSSH PRIVATE KEY-----", "pass" + "word = 'hunter22'"]
        lines.append("AK" + "IA" + "ABCDEFGHIJKLMNOP")
        self.write("docs/notes.md", "\n".join(lines) + "\n")
        self.write(".env", "X=1\n")
        out = self.assert_finds(
            "scan_repo.py", "notes.md:1: [secret] GitHub token", "notes.md:2: [secret] private key"
        )
        self.assertIn("notes.md:3: [secret] password", out)
        self.assertIn("notes.md:4: [secret] AWS", out)
        self.assertIn(".env: [secret]", out)

    def test_secret_mentions_are_not_secrets(self) -> None:
        self.write(
            "docs/notes.md",
            "Tokens start with ghp_ and AKIA. Use pass" + "word=$PW, never `pass" + "word=`.\n",
        )
        self.assert_clean("scan_repo.py")

    def test_personal_paths(self) -> None:
        users, home = "/" + "Users/", "/" + "home/"
        temp = "/private/var/" + "folders/ab/" + "c1" * 15 + "/T/x"
        lines = [users + "alice/Games/x", home + "bob/x/", temp, "mail " + "alice" + "@" + "corp.invalid"]
        self.write("docs/notes.md", "\n".join(lines) + "\n")
        out = self.assert_finds("scan_repo.py", "notes.md:1: [personal] home folder path")
        for needle in (
            "notes.md:2: [personal] home folder",
            "notes.md:3: [personal] per-user",
            "notes.md:4: [personal] e-mail",
        ):
            self.assertIn(needle, out)

    def test_allowed_paths_and_addresses(self) -> None:
        shared, fake_cache = "/" + "Users/Shared/Games/", "/private/var/" + "folders/xy/T/C/"
        text = f"{shared} {fake_cache} ~/Games/x someone@example.com git noreply@github.com\n"
        self.write("docs/notes.md", text)
        self.assert_clean("scan_repo.py")

    def test_local_home_and_user(self) -> None:
        self.write("docs/notes.md", f"Saved under {self.env['HOME']}/x by nobodyhere.\n")
        self.assert_finds("scan_repo.py", "the local home folder", "the local user name")
        on_ci = dict(self.env, GITHUB_ACTIONS="true")
        out = self.assert_finds("scan_repo.py", "the local home folder", env=on_ci)
        self.assertNotIn("the local user name", out)

    def test_list_rules_and_shell_files(self) -> None:
        rc, out = self.run_tool("scan_repo.py", "--list-rules")
        self.assertEqual(rc, 0)
        for rule in ("marker", "unimplemented", "dispatch", "exit-codes", "binary", "secret", "personal"):
            self.assertIn(rule, out)
        self.write("setup", "#!/bin/sh\nexit 0\n")
        self.write("tools/x.sh", "echo hi\n")
        self.write("tools/env-sh", "#!/usr/bin/env sh\n")
        rc, out = self.run_tool("scan_repo.py", "--list-shell")
        self.assertEqual((rc, out.split()), (0, ["setup", "tools/env-sh", "tools/x.sh"]))

    def test_git_listing_skips_ignored_files(self) -> None:
        if not os.access("/usr/bin/git", os.X_OK):
            self.skipTest("/usr/bin/git is not installed")
        subprocess.run(["/usr/bin/git", "init", "-q", str(self.root)], check=True)
        self.write(".gitignore", "/build/\n")
        self.write("build/out.dll", b"MZ\x00")
        self.assert_clean("scan_repo.py")
        self.write("lib/untracked.dll", b"MZ\x00")
        self.assert_finds("scan_repo.py", "lib/untracked.dll: [binary]")

    def test_walk_without_git_honours_gitignore(self) -> None:
        self.write(".gitignore", "/build/\n*.log\n")
        self.write("build/out.dll", b"MZ\x00")
        self.write("cache/.gitignore", "*\n")
        self.write("cache/blob.bin", b"\x00")
        self.write("docs/run.log", b"\x00")
        self.assert_clean("scan_repo.py")


class CheckSkillsTest(ToolTest):
    def skill(self, name: str, text: str) -> None:
        self.write(f".claude/skills/{name}/SKILL.md", text)

    def test_valid_skills_pass(self) -> None:
        self.assert_clean("check_skills.py")

    def test_missing_skill(self) -> None:
        shutil.rmtree(self.root / ".claude/skills/gameport-tune")
        self.assert_finds("check_skills.py", ".claude/skills/gameport-tune/SKILL.md: [skill] missing")

    def test_frontmatter_syntax(self) -> None:
        cases = {
            "gameport": ("argument-hint: [path]\n", "flow collection"),
            "gameport-tune": ("model: a: b\n", "inside an unquoted value"),
            "gameport-troubleshoot": ("\tmodel: x\n", "tab indentation"),
        }
        for name, (extra, needle) in cases.items():
            text = (
                skill_text(name).replace('argument-hint: "[path]"\n', "")
                if name == "gameport"
                else skill_text(name)
            )
            self.skill(name, text.replace("allowed-tools:", extra + "allowed-tools:"))
            self.assert_finds("check_skills.py", needle)
            self.skill(name, skill_text(name))
        self.skill("gameport", skill_text("gameport").replace("---\nRead", "Read"))
        self.assert_finds("check_skills.py", "no closing '---' line")
        self.skill("gameport", skill_text("gameport", extra="name: again\n"))
        self.assert_finds("check_skills.py", "duplicate key 'name'")

    def test_fields(self) -> None:
        self.skill("gameport", skill_text("gameport", extra="alowed-tools: x\nwhen_to_use: games\n"))
        self.skill("gameport-tune", skill_text("gameport-tune").replace("name: gameport-tune", "name: other"))
        self.skill(
            "gameport-troubleshoot", skill_text("gameport-troubleshoot").replace("Use when", "Used for <x>")
        )
        self.skill("gameport-update", skill_text("gameport-update").replace('"[path]"', "path"))
        out = self.assert_finds("check_skills.py", "unknown field 'alowed-tools'", "no when_to_use field")
        for needle in (
            "differs from its folder",
            "contains '<' or '>'",
            "needs a 'Use when",
            "must be a quoted",
        ):
            self.assertIn(needle, out)
        self.skill("Bad_Name", skill_text("Bad_Name"))
        self.assert_finds("check_skills.py", "name 'Bad_Name' breaks the rules")

    def test_description_length(self) -> None:
        self.skill("gameport", skill_text("gameport").replace("Use when testing.", "Use when " + "x" * 1100))
        self.assert_finds("check_skills.py", "the limit is 1024")

    def test_allowed_tools(self) -> None:
        bad = (
            "nosuch",
            "game delete",
            "uninstall --dry-run",
            "doctor --accept-gptk-license",
            "game",
            "doctor --nope",
        )
        text = skill_text("gameport", tools=bad).replace("  - Bash(${", "  - Bash(*)\n  - Bash(${", 1)
        self.skill("gameport", text)
        out = self.assert_finds(
            "check_skills.py", "Bash(*): must be", "'nosuch' is not a gameport subcommand"
        )
        for needle in (
            "game delete *): pre-approves a destructive",
            "uninstall --dry-run *): pre-approves a destructive",
        ):
            self.assertIn(needle, out)
        for needle in ("licence flag", "'game' has subcommands", "'--nope' is not an option"):
            self.assertIn(needle, out)

    def test_invocation_control(self) -> None:
        self.skill(
            "gameport-setup", skill_text("gameport-setup").replace("disable-model-invocation: true\n", "")
        )
        self.skill("gameport", skill_text("gameport", extra="disable-model-invocation: true\n"))
        self.skill("gameport-tune", skill_text("gameport-tune", extra="disable-model-invocation: false\n"))
        self.skill("gameport-troubleshoot", skill_text("gameport-troubleshoot", extra="context: fork\n"))
        out = self.assert_finds(
            "check_skills.py", "gameport-setup is user-only", "gameport stays model-invocable"
        )
        self.assertNotIn("gameport-tune stays", out)
        self.assertIn("context: fork is not allowed", out)

    def test_body_rules(self) -> None:
        body = "Run !`date` first.\n\n```!\ndate\n```\n\n"
        body += "See [gone](references/gone.md) and scripts/missing.sh.\n"
        body += "Then `gameport doctor --bogus` runs.\n"
        self.skill("gameport", skill_text("gameport", body=body))
        self.skill("gameport-tune", skill_text("gameport-tune", body="line\n" * 500))
        out = self.assert_finds(
            "check_skills.py", "SKILL.md:9: [body] '!' command injection", "SKILL.md:11: [body]"
        )
        for needle in (
            "links to references/gone.md",
            "refers to scripts/missing.sh",
            "--bogus' does not parse",
        ):
            self.assertIn(needle, out)
        self.assertIn("the body has 500 lines", out)


class CheckDocsTest(ToolTest):
    def test_valid_docs_pass(self) -> None:
        self.assert_clean("check_docs.py")

    def test_links_and_anchors(self) -> None:
        self.write(".gitignore", "/build/\n")
        self.write("build/out.md", "# Out\n")
        text = "# Notes\n\n[a](missing.md) [b](guide.md#nowhere) [c](../build/out.md)"
        text += " [d](guide.md#usage) [e](#notes)\n"
        self.write("docs/notes.md", text)
        out = self.assert_finds(
            "check_docs.py", "missing.md: no such file", "guide.md#nowhere: docs/guide.md has no"
        )
        self.assertIn("../build/out.md: the file is not part of the repository", out)
        self.assertEqual(out.count("[link]"), 3)

    def test_shell_json_and_command_blocks(self) -> None:
        text = (
            '# Notes\n\n```sh\nif then fi\n```\n\n```json\n{"a": }\n```\n\n```sh\ngameport game show\n```\n'
        )
        self.write("docs/notes.md", text)
        out = self.assert_finds(
            "check_docs.py", "docs/notes.md:4: [shell]", "docs/notes.md:8: [json] invalid JSON"
        )
        self.assertIn("docs/notes.md:12: [command] 'gameport game show' does not parse", out)
        self.write("docs/research/old.md", "```sh\ngameport frobnicate\n```\n")
        self.write("docs/notes.md", "# Notes\n")
        self.assert_clean("check_docs.py")

    def test_command_lines_parse_as_the_cli_parses_them(self) -> None:
        self.write("src/gameport/cli.py", FAKE_CLI + FAKE_PARSE_ARGV)
        text = "# Run\n\n```sh\ngameport game show one -- -x\ngameport game show two\n```\n"
        self.write("docs/run.md", text)
        out = self.assert_finds(
            "check_docs.py", "docs/run.md:5: [command] 'gameport game show two' does not parse"
        )
        self.assertIn("takes exactly one", out)
        self.assertNotIn("docs/run.md:4", out)

    def test_readme_exit_codes(self) -> None:
        self.write("README.md", "# Fake\n\nNo table yet.\n")
        self.assert_finds("check_docs.py", "README.md has no exit-code section yet")
        self.write("README.md", README.replace('<a id="exit-7"></a>', "").replace("| 7 |", "| 8 |"))
        out = self.assert_finds(
            "check_docs.py", "no #exit-7 anchor for FAKE_FAILURE", "exit-code heading differs"
        )
        self.assertIn("+| 7 | FAKE_FAILURE |", out)
        self.write("README.md", README.replace(TABLE, TABLE + "\n| 9 | EXTRA_ROW |"))
        self.assert_finds("check_docs.py", "-| 9 | EXTRA_ROW |")


class CheckFactsTest(ToolTest):
    def test_valid_tree_passes(self) -> None:
        self.assert_clean("check_facts.py")

    def test_urls_variables_and_versions(self) -> None:
        source = 'URL = "https://example.com/tool.tar.gz"\nOTHER = "https://example.com/other.tar.gz"\n'
        source += 'ENV = {"WINEPREFIX": "x", "WINEMSYNC": "1"}\nWINE_TIMEOUT = 5\n'
        self.write("src/gameport/pins.py", source)
        self.write("README.md", README + "\nPinned: ruff 0.17.5 and shfmt v9.9.9.\n")
        self.write("data/exit-codes.json", json.dumps({"codes": [{"code": 80, "name": "WINE_FAILED"}]}))
        out = self.assert_finds("check_facts.py", "pins.py:2: [facts] URL https://example.com/other.tar.gz")
        self.assertIn("pins.py:3: [facts] variable WINEMSYNC", out)
        self.assertIn("README.md:14: [facts] version 9.9.9 (shfmt)", out)
        for absent in ("tool.tar.gz", "WINEPREFIX", "WINE_TIMEOUT", "WINE_FAILED", "0.17.5"):
            self.assertNotIn(absent, out)

    def test_research_folder_is_out_of_scope(self) -> None:
        self.write("docs/research/notes.md", "https://example.com/unlisted WINEDEBUG\n")
        self.assert_clean("check_facts.py")

    def test_third_party_md_is_in_scope(self) -> None:
        self.write("THIRD_PARTY.md", "# Third-party\n\n| ruff 0.17.5 | https://example.com/tool.tar.gz |\n")
        self.assert_clean("check_facts.py")
        self.write("THIRD_PARTY.md", "# Third-party\n\n| shfmt v9.9.9 | https://example.com/unlisted |\n")
        out = self.assert_finds(
            "check_facts.py", "THIRD_PARTY.md:3: [facts] URL https://example.com/unlisted"
        )
        self.assertIn("THIRD_PARTY.md:3: [facts] version 9.9.9 (shfmt)", out)

    def test_only_the_two_verbatim_vendored_files_are_out_of_scope(self) -> None:
        self.write("data/rules/awacy-games.json", '{"url": "https://example.com/vendored"}\n')
        self.write("data/rules/steamdb-rules.ini", "Url = https://example.com/vendored-ini\n")
        self.assert_clean("check_facts.py")
        self.write("data/rules/protectors.json", '{"source": "https://example.com/ported"}\n')
        self.assert_finds("check_facts.py", "protectors.json:1: [facts] URL https://example.com/ported")

    def test_missing_fact_log(self) -> None:
        (self.root / "docs/research/FACTS.md").unlink()
        self.assert_finds("check_facts.py", "docs/research/FACTS.md: [facts] cannot read the fact log")


def is_stdlib(name: str) -> bool:
    """Python 3.9 has no sys.stdlib_module_names, so there the module's file must sit in the stdlib folder and
    outside site-packages, which -I keeps on sys.path (the CLT python ships pip, setuptools and six there)."""
    names = getattr(sys, "stdlib_module_names", None)
    if names is not None:
        return name in names
    if name in sys.builtin_module_names:
        return True
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.origin:
        return False
    if spec.origin in ("built-in", "frozen"):
        return True
    stdlib = os.path.realpath(sysconfig.get_paths()["stdlib"])
    origin = os.path.realpath(spec.origin)
    return origin.startswith(stdlib + os.sep) and "site-packages" not in origin.split(os.sep)


def imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


class StdlibOnlyTest(unittest.TestCase):
    def test_the_detector_tells_stdlib_from_installed_packages(self) -> None:
        for name in ("json", "argparse", "_struct", "__future__", "unicodedata"):
            self.assertTrue(is_stdlib(name), name)
        for name in ("pip", "setuptools", "six", "gameport_no_such_module"):
            self.assertFalse(is_stdlib(name), name)

    def test_every_import_is_stdlib_or_local(self) -> None:
        files = sorted(path for top in ("src", "tools", "tests") for path in (REPO / top).rglob("*.py"))
        self.assertTrue(files)
        for path in files:
            for name in sorted(imported_modules(path) - LOCAL_MODULES):
                with self.subTest(file=str(path.relative_to(REPO)), module=name):
                    self.assertTrue(is_stdlib(name), f"{name} is not in the standard library")


if __name__ == "__main__":
    unittest.main()
