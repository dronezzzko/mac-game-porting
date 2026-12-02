"""The five Claude Code skills and .claude/settings.json (DESIGN.md §13 with O1-O4; SPEC.md R-SKILL-01 to 13).

tools/check_skills.py checks the general skill rules. These tests pin this repository's own choices:
- each references/exit-codes.md still matches `gameport help exit-codes --markdown`;
- shared references stay identical, and every gameport command in a skill folder parses with the real CLI;
- changes, licences, deletions and undos that put a snapshot back need the user first;
- the deny and ask rules catch the usual spellings of what they stop, and no skill pre-approves what they hit;
- the porting skill takes its path only from the user and runs the documented flow in order;
- a game that may still run is stopped before an undo, a rollback or another launch.
"""

from __future__ import annotations

import importlib
import json
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "tools"
SKILLS_DIR = REPO / ".claude" / "skills"
SKILLS = ("gameport", "gameport-setup", "gameport-troubleshoot", "gameport-tune", "gameport-update")
MODEL_INVOCABLE = ("gameport", "gameport-troubleshoot", "gameport-tune")
USER_ONLY = ("gameport-setup", "gameport-update")
SHARED = {
    "exit-codes.md": SKILLS,
    "hands-on.md": SKILLS,
    "change-loop.md": ("gameport", "gameport-troubleshoot"),
    "gptk-import.md": ("gameport", "gameport-setup", "gameport-update"),
}
DENY = ["Bash(*sudo *)", "Bash(*sudo)", "Bash(*xattr *)", "Bash(*spctl *)"]
ASK = [
    "Bash(*--accept-gptk-license*)",
    "Bash(*--agree-rosetta-license*)",
    "Bash(*--accept-installer-eula*)",
    "Bash(*--confirm*)",
    "Bash(*--delete-games*)",
    "Bash(*--remove-brew-formulae*)",
    "Bash(*game launcher * remove*)",
    "Bash(./setup*)",
    "Bash(*/setup)",
    "Bash(*/setup *)",
    "Bash(*sh setup*)",
]
DENIED_SPELLINGS = (
    "sudo -v",
    "sudo",
    "/usr/bin/sudo -v",
    "cd x && /usr/bin/sudo -n true",
    "xattr -d com.apple.quarantine X.app",
    "xattr -rd com.apple.quarantine X.app",
    "xattr -r -d com.apple.quarantine X.app",
    "xattr -rc X.app",
    "/usr/bin/xattr -c X.app",
    "spctl --master-disable",
)
ASKED_SPELLINGS = (
    "./setup",
    "./setup --agree-rosetta-license",
    "cd x && ./setup --check",
    "sh ./setup --dry-run",
    "/opt/repo/setup",
    "/opt/repo/setup --repair",
    "sh setup",
    "bash setup --repair",
    "cd x && /bin/sh setup",
)
CLI_SETUP_SPELLINGS = (
    "bin/gameport setup",
    "bin/gameport setup --check --json --non-interactive",
    "cd x && /bin/sh bin/gameport setup --dry-run",
)
RULE_SEPARATORS = re.compile(r"&&|\|\||\|&|;|\||&|\n")
LICENCE_AND_DESTRUCTIVE_FLAGS = (
    "--accept-gptk-license",
    "--agree-rosetta-license",
    "--accept-installer-eula",
    "--confirm",
    "--delete-games",
    "--remove-brew-formulae",
)
SKILL_CLI = "${CLAUDE_SKILL_DIR}/../../../bin/gameport"
TOOL_PREFIX = f"Bash({SKILL_CLI} "
ASKED_FIRST = (
    ("game", "set"),
    ("game", "unset"),
    ("game", "fix"),
    ("game", "deps"),
    ("game", "delete"),
    ("game", "restore"),
    ("gptk", "import"),
    ("runtime", "install"),
    ("store",),
    ("uninstall",),
)
USER_TYPED_FLAGS = ("--accept-installer-eula", "--agree-rosetta-license")
HANDS_ON = (10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26)
ASK_FOR_PATH = "Which game? Choose Other and paste or drag its folder or installer here."


def tool_module(name: str) -> ModuleType:
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    return importlib.import_module(name)


def read(skill: str, rel: str = "SKILL.md") -> str:
    return (SKILLS_DIR / skill / rel).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def frontmatter(skill: str) -> tuple[dict[str, object], str]:
    """(fields, body) through the checker's own strict YAML reader."""
    fields, _, body_index = tool_module("check_skills").parse_frontmatter(read(skill))
    return fields, "\n".join(read(skill).split("\n")[body_index:])


def tool_words(skill: str) -> list[list[str]]:
    """The words after the CLI path in each allowed-tools entry."""
    entries = frontmatter(skill)[0].get("allowed-tools") or []
    return [item.text[len(TOOL_PREFIX) : -len(" *)")].split() for item in entries]


def skill_files() -> list[Path]:
    return sorted(path for path in SKILLS_DIR.rglob("*.md") if path.is_file())


def rule_matches(rule: str, command: str) -> bool:
    """A `Bash(...)` permission rule as Claude Code matches it: against each subcommand split on `&&`, `||`,
    `;`, `|`, `|&`, `&` and newlines (claudecode-20); `*` matches any text, spaces included, and the rest is
    literal; a trailing ` *` that is the rule's only wildcard also matches the bare command
    (claudecode-19)."""
    pattern = rule[len("Bash(") : -len(")")]
    regex = re.compile(".*".join(re.escape(part) for part in pattern.split("*")), re.DOTALL)
    bare = pattern[: -len(" *")] if pattern.endswith(" *") and pattern.count("*") == 1 else None
    parts = [part.strip() for part in RULE_SEPARATORS.split(command) if part.strip()]
    return any(regex.fullmatch(part) or part == bare for part in parts)


def approved_commands(skill: str) -> list[str]:
    """What each allowed-tools entry of a skill pre-approves, in the spellings the skill runs: the CLI path
    unquoted as in the rule and double-quoted as in the body, bare and with options."""
    cli = f"/opt/repo/.claude/skills/{skill}/../../../bin/gameport"
    found = []
    for words in tool_words(skill):
        for path in (cli, f'"{cli}"'):
            found += [" ".join([path, *words]), " ".join([path, *words, "--json", "--non-interactive"])]
    return found


class CheckerTest(unittest.TestCase):
    def test_check_skills_finds_nothing(self) -> None:
        cmd = [sys.executable, "-I", "-B", str(TOOLS / "check_skills.py")]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stdout + proc.stderr)

    def setUp(self) -> None:
        settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.settings = settings
        self.deny = settings.get("permissions", {}).get("deny", [])
        self.ask = settings.get("permissions", {}).get("ask", [])

    def test_settings_json_holds_the_deny_rules_and_the_ask_backstop(self) -> None:
        self.assertEqual(self.settings, {"permissions": {"deny": DENY, "ask": ASK}})

    def test_every_licence_and_destructive_flag_is_behind_an_ask_rule(self) -> None:
        """A wildcard allowed-tools entry (port *) also matches these flags; ask beats allow."""
        for flag in LICENCE_AND_DESTRUCTIVE_FLAGS:
            with self.subTest(flag=flag):
                self.assertIn(f"Bash(*{flag}*)", self.ask)
                command = f"\"{SKILL_CLI}\" port --yes {flag} --json --non-interactive -- '~/Games/X'"
                self.assertTrue(any(rule_matches(rule, command) for rule in self.ask), command)

    def test_the_deny_rules_catch_the_usual_spellings(self) -> None:
        """Recursive and combined flags (xattr -rd, -r -d, -rc), an absolute path (/usr/bin/sudo) and a bare
        sudo all meet a deny rule, as the plain forms do."""
        for command in DENIED_SPELLINGS:
            with self.subTest(command=command):
                self.assertTrue(any(rule_matches(rule, command) for rule in self.deny), command)

    def test_the_ask_rules_catch_every_way_of_running_setup(self) -> None:
        """./setup runs sudo itself, so Claude never runs it: from the folder, after a cd, through sh or by
        its absolute path, it prompts the user."""
        for command in ASKED_SPELLINGS:
            with self.subTest(command=command):
                self.assertTrue(any(rule_matches(rule, command) for rule in self.ask), command)
                self.assertFalse(any(rule_matches(rule, command) for rule in self.deny), command)
        for command in CLI_SETUP_SPELLINGS:
            with self.subTest(command=command):
                self.assertFalse(rule_matches("Bash(*sh setup*)", command), "the CLI's setup is not ./setup")

    def test_no_skill_pre_approves_what_a_deny_or_ask_rule_covers(self) -> None:
        """Deny and ask beat allow (build-97), so an allowed-tools entry a rule covers would be dead or prompt
        on every call; the CLI's own `setup --dry-run` and `--check` are not ./setup."""
        for skill in SKILLS:
            for command in approved_commands(skill):
                with self.subTest(skill=skill, command=command):
                    covered = [rule for rule in self.deny + self.ask if rule_matches(rule, command)]
                    self.assertEqual(covered, [], f"/{skill} pre-approves `{command}`")
        setup = [command for command in approved_commands("gameport-setup") if "gameport setup --" in command]
        self.assertEqual(len(setup), 4, "setup --dry-run and setup --check, each bare and with options")

    def test_the_rule_matcher_follows_the_documented_syntax(self) -> None:
        """claudecode-19: `Bash(ls *)` matches `ls` and `ls -l`, not `lsof`; claudecode-20: per subcommand."""
        self.assertTrue(rule_matches("Bash(ls *)", "ls"))
        self.assertTrue(rule_matches("Bash(ls *)", "ls -l"))
        self.assertFalse(rule_matches("Bash(ls *)", "lsof"))
        self.assertTrue(rule_matches("Bash(git *)", "cd x && git status"))
        self.assertFalse(rule_matches("Bash(git *)", "echo git"))

    def test_only_setup_and_update_are_user_only(self) -> None:
        for skill in SKILLS:
            fields, _ = frontmatter(skill)
            invocation = fields.get("disable-model-invocation")
            if skill in USER_ONLY:
                self.assertEqual((invocation.text, invocation.quoted), ("true", False), skill)
            else:
                self.assertNotIn("disable-model-invocation", fields, skill)
        self.assertEqual(set(MODEL_INVOCABLE) | set(USER_ONLY), set(SKILLS))


class ReferenceTest(unittest.TestCase):
    def test_exit_code_tables_match_help_exit_codes_markdown(self) -> None:
        docs = tool_module("check_docs")
        output, problem = docs.cli_markdown(REPO)
        self.assertEqual(problem, "")
        want = docs.first_table([line.rstrip() for line in output.splitlines()], 0)[1]
        self.assertGreater(len(want), 60)
        for skill in SKILLS:
            lines = [line.rstrip() for line in read(skill, "references/exit-codes.md").splitlines()]
            self.assertEqual(
                docs.first_table(lines, 0)[1],
                want,
                f"{skill}/references/exit-codes.md: replace its table with the output of "
                "`bin/gameport help exit-codes --markdown` in all five skills",
            )

    def test_shared_references_are_identical_copies(self) -> None:
        for name, owners in SHARED.items():
            texts = {skill: read(skill, f"references/{name}") for skill in owners}
            self.assertEqual(len(set(texts.values())), 1, f"{name} differs between {sorted(texts)}")

    def test_hands_on_reference_covers_codes_10_to_26_in_order(self) -> None:
        rows = json.loads((REPO / "data" / "exit-codes.json").read_text(encoding="utf-8"))["codes"]
        headings = [f"## {row['code']} {row['name']}" for row in rows if row["code"] in HANDS_ON]
        self.assertEqual(len(headings), len(HANDS_ON))
        found = [
            line for line in read("gameport", "references/hands-on.md").splitlines() if line.startswith("## ")
        ]
        self.assertEqual(found, headings)

    def test_every_reference_is_linked_as_read_it_when(self) -> None:
        docs = tool_module("check_docs")
        for skill in SKILLS:
            _, body = frontmatter(skill)
            linked = {
                target
                for line in body.splitlines()
                if re.search(r"(?i)\bread\b.*\bwhen", line)
                for target in docs.link_targets(line)
            }
            for path in sorted((SKILLS_DIR / skill / "references").iterdir()):
                self.assertIn(
                    f"references/{path.name}", linked, f"{skill} never says when to read {path.name}"
                )

    def test_every_gameport_command_in_the_skill_folders_parses(self) -> None:
        docs = tool_module("check_docs")
        parser = docs.load_parser(REPO)
        for path in skill_files():
            if path.name == "exit-codes.md":
                continue
            rel = path.relative_to(REPO).as_posix()
            text = path.read_text(encoding="utf-8")
            self.assertEqual(docs.check_commands(rel, text, parser, inline=True), [], rel)
        for skill in SKILLS:
            argvs = [
                argv
                for _, line in tool_module("check_docs").command_lines(frontmatter(skill)[1], inline=True)
                if "gameport" in line
                for argv in docs.gameport_argvs(line)
            ]
            self.assertTrue(argvs, f"{skill} names no gameport command, so nothing of it was checked")

    def test_short_form_commands_parse_with_the_cli_path_added(self) -> None:
        """Spans such as `game set <id> 'KEY=VALUE'` leave the CLI path out, so check_commands skips them."""
        docs, skills = tool_module("check_docs"), tool_module("check_skills")
        parser = docs.load_parser(REPO)
        commands = {name.split()[0] for name, *_ in importlib.import_module("gameport.cli").LEAVES}
        checked = 0
        for path in skill_files():
            if path.name == "exit-codes.md":
                continue
            rel = path.relative_to(REPO).as_posix()
            for no, line in docs.command_lines(path.read_text(encoding="utf-8"), inline=True):
                first = line.split()[:1]
                if not first or first[0] not in commands:
                    continue
                words = shlex.split(line)
                if len(skills._walk(parser, words)[0]) == len(words):
                    continue
                checked += 1
                self.assertEqual(docs.parse_error(parser, words), "", f"{rel}:{no}: `{line}`")
        self.assertGreater(checked, 50)


class AllowedToolsTest(unittest.TestCase):
    def test_entries_are_real_gameport_leaves(self) -> None:
        skills = tool_module("check_skills")
        parser = tool_module("check_docs").load_parser(REPO)
        for skill in SKILLS:
            entries = frontmatter(skill)[0].get("allowed-tools") or []
            self.assertTrue(entries, skill)
            for item in entries:
                self.assertEqual(skills.tool_problem(item.text, parser), "", f"{skill}: {item.text}")

    def test_changes_licences_and_deletions_are_never_pre_approved(self) -> None:
        for skill in SKILLS:
            for words in tool_words(skill):
                self.assertFalse(
                    any(tuple(words[: len(asked)]) == asked for asked in ASKED_FIRST),
                    f"{skill} pre-approves {' '.join(words)}, which the user must be asked about first",
                )
                self.assertFalse(
                    [w for w in words if w.startswith("--") and w not in ("--dry-run", "--check")]
                )
                if words[0] == "setup":
                    self.assertIn(words[1:], (["--dry-run"], ["--check"]), skill)

    def test_porting_skill_pre_approves_its_whole_flow(self) -> None:
        approved = {" ".join(words) for words in tool_words("gameport")}
        flow = {"inspect", "port", "game launch", "game stop", "game diagnose", "game undo", "game confirm"}
        self.assertLessEqual(flow | {"game launcher", "game recipe", "recipe validate"}, approved)


class ConsentTest(unittest.TestCase):
    def test_user_typed_flags_never_appear_in_a_command_claude_runs(self) -> None:
        docs = tool_module("check_docs")
        for path in skill_files():
            for _, line in docs.command_lines(path.read_text(encoding="utf-8"), inline=True):
                if any(flag in line for flag in USER_TYPED_FLAGS):
                    ran_by_claude = SKILL_CLI in line or line.lstrip().startswith("gameport ")
                    self.assertFalse(ran_by_claude, f"{path.relative_to(REPO)}: {line.strip()}")

    def test_licence_flag_follows_the_explicit_acceptance(self) -> None:
        for skill in SHARED["gptk-import.md"]:
            text = flat(read(skill, "references/gptk-import.md"))
            accept = text.index('Only the answer "I accept" is acceptance.')
            self.assertLess(accept, text.index("gptk import --accept-gptk-license"))
            self.assertIn("none marked as recommended", text)
            self.assertIn("the `scope` lines from step 2, as the CLI gives them", text)
            self.assertIn("never summarise it from an earlier version", text)
            self.assertNotIn("§", text, "only the CLI's scope lines may name licence sections")
        for skill in SHARED["gptk-import.md"]:
            self.assertIn("references/gptk-import.md", frontmatter(skill)[1])

    def test_a_dependency_licence_flag_follows_the_explicit_acceptance(self) -> None:
        """`game deps ... add` ends with 25 for a verb under a licence: the skills show `data.license`, ask
        with no recommended option, and add --accept-installer-eula only after "I accept"."""
        for skill in SHARED["hands-on.md"]:
            text = flat(read(skill, "references/hands-on.md"))
            part = text[text.index("## 25 NEEDS_INSTALLER_EULA") : text.index("## 26 NEEDS_GUI_SESSION")]
            accept = part.index('Only the answer "I accept" is acceptance')
            self.assertLess(part.index("`data.license`"), accept)
            self.assertLess(accept, part.index("plus `--accept-installer-eula`"))
            self.assertIn("none marked as recommended", part)
            self.assertIn("A timeout, a dismissed question or an unclear answer is a no", part)
        for skill in SHARED["change-loop.md"]:
            loop = flat(read(skill, "references/change-loop.md"))
            self.assertIn('add `--accept-installer-eula` only after the user\'s "I accept"', loop)
            self.assertIn("ends with 25", flat(frontmatter(skill)[1]))

    def test_gptk_find_paths_are_never_pasted_into_a_command(self) -> None:
        text = flat(read("gameport", "references/gptk-import.md"))
        self.assertLess(
            text.index("Otherwise run `gameport gptk find`"), text.index("run steps 2 and 4 without a path")
        )
        self.assertIn("Never paste a `path` from `images` into a command", text)
        self.assertIn("Leave out `-- '<dmg>'` when the image came from `gptk find`", text)
        self.assertIn("pass the chosen `value` single-quoted after `--`", text)
        self.assertIn("without `-- '<dmg>'` when step 2 ran without one", text)

    def test_uninstall_plan_uses_the_options_of_the_real_run(self) -> None:
        text = flat(read("gameport-setup", "references/uninstall.md"))
        same = text.index("the same options the real run will use")
        self.assertLess(text.index("uninstall --dry-run"), same)
        self.assertLess(same, text.index("--confirm uninstall"))

    def test_confirm_follows_an_explicit_yes(self) -> None:
        for skill, rel, yes, command in (
            (
                "gameport-setup",
                "references/uninstall.md",
                'Only "Uninstall it" is a yes',
                "--confirm uninstall",
            ),
            (
                "gameport-update",
                "references/switching.md",
                'Only "Remove it" is a yes',
                "--confirm <gptk-id>",
            ),
        ):
            text = flat(read(skill, rel))
            self.assertLess(text.index(yes), text.index(command), rel)
            self.assertLess(text.index("explicitly"), text.index(yes), rel)
        setup = flat(frontmatter("gameport-setup")[1])
        self.assertIn("**Uninstall is a dry-run plan** unless the user explicitly asks", setup)

    def test_every_skill_states_the_consent_rule(self) -> None:
        for skill in SKILLS:
            body = flat(frontmatter(skill)[1])
            self.assertIn("AskUserQuestion", body, skill)
            if skill != "gameport-tune":
                self.assertRegex(
                    body, r"timeout(,| or) (a dismissed question or )?an unclear answer is a no", skill
                )
            self.assertIn("timeout: 600000", body, skill)
            self.assertIn("--json --non-interactive", body, skill)


class PortingSkillTest(unittest.TestCase):
    def setUp(self) -> None:
        self.body = frontmatter("gameport")[1]
        self.text = flat(self.body)

    def test_path_comes_only_from_the_user(self) -> None:
        self.assertIn("Path given by the user: $ARGUMENTS", self.body)
        self.assertIn(f'question "{ASK_FOR_PATH}"', self.text)
        self.assertIn("**Never search, list or guess locations**", self.text)
        self.assertIn("never suggest a folder", self.text)

    def test_path_is_one_single_quoted_argument_after_double_dash(self) -> None:
        example = re.search(r"`(-- '[^`]*'\\''[^`]*')`", self.body)
        self.assertIsNotNone(example)
        self.assertEqual(shlex.split(example.group(1)), ["--", "~/Games/Assassin's Creed"])
        docs = tool_module("check_docs")
        for _, line in docs.command_lines(self.body, inline=False):
            words = shlex.split(line)
            if words[1:2] in (["inspect"], ["port"]) and "--resume" not in words:
                self.assertEqual(words[-2:], ["--", "<path>"], line)

    def test_flow_runs_in_the_documented_order(self) -> None:
        steps = [
            "inspect --json --non-interactive --",
            "port --plan-only",
            "port --yes",
            "game launch <id> --test --diagnose",
            "game diagnose <id>",
            "game confirm <id> --main-menu yes",
            "game launcher <id> create",
            "game recipe <id> --export",
            "recipe validate",
            "Double-click <Title> in ~/Applications/Gameport",
        ]
        positions = [self.text.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions))

    def test_blocking_verdicts_stop_and_no_bypass_is_offered(self) -> None:
        self.assertIn("**Stop with a plain verdict** on 35", self.text)
        self.assertRegex(self.text, r"on 35 .*, 38 .* and 34 ")
        self.assertIn("Never suggest, describe or link anti-cheat or DRM bypasses", self.text)
        verdicts = flat(read("gameport", "references/verdicts.md"))
        self.assertIn("never present Linux data as a macOS verdict", verdicts)

    def test_one_change_at_a_time_with_keep_or_undo(self) -> None:
        self.assertIn(
            '"Same as before" or "Worse": `game stop <id>`, since the game may still run, then '
            "`game undo <id>`",
            self.text,
        )
        self.assertIn("These are not pre-approved", self.text)
        loop = flat(read("gameport", "references/change-loop.md"))
        self.assertIn("After 5 undone changes", loop)
        self.assertIn("Microsoft media DLLs", loop)

    def test_without_an_engine_the_user_runs_setup_before_the_plan(self) -> None:
        """inspect's next step is ./setup while no engine is installed, and every port, a plan included, stops
        with 93 until then; Claude hands ./setup to the user's Terminal."""
        setup = self.text.index("When `next_step.command` is `./setup`, no engine is installed yet")
        self.assertLess(self.text.index("inspect --json --non-interactive --"), setup)
        self.assertLess(setup, self.text.index("port --plan-only"))
        self.assertIn("give `cd '<gameport folder>' && ./setup` for the user's own Terminal", self.text)

    def test_installer_eula_stays_with_the_user(self) -> None:
        self.assertIn("Never pass `--accept-installer-eula`", self.text)
        self.assertIn("installer's own window", self.text)

    def test_every_single_quoted_value_is_escaped(self) -> None:
        self.assertIn("Every other single-quoted value gets the same `'\\''` treatment", self.text)
        example = re.search(r"`(--exe '[^`]*'\\''[^`]*')`", self.body)
        self.assertIsNotNone(example)
        self.assertEqual(shlex.split(example.group(1)), ["--exe", "Assassin's Creed.exe"])
        hands_on = flat(read("gameport", "references/hands-on.md"))
        self.assertIn("with each `'` in it written as `'\\''`", hands_on)

    def test_a_home_path_from_a_result_keeps_the_tilde_outside_the_quotes(self) -> None:
        example = re.search(r"`(~/'[^`']+')`", self.body)
        self.assertIsNotNone(example)
        proc = subprocess.run(
            ["/bin/sh", "-c", f"printf %s {example.group(1)}"],
            env={"HOME": "/home dir"},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual((proc.returncode, proc.stdout), (0, "/home dir/" + example.group(1)[3:-1]))


class OtherSkillsTest(unittest.TestCase):
    def test_troubleshoot_asks_before_every_change_and_offers_a_copy_first(self) -> None:
        body = flat(frontmatter("gameport-troubleshoot")[1])
        self.assertIn("needs the user's yes through AskUserQuestion first", body)
        self.assertIn('"Switch to a copy (Recommended)"', body)

    def test_tune_offers_documented_settings_and_warns_before_frame_generation(self) -> None:
        body = flat(frontmatter("gameport-tune")[1])
        self.assertIn(
            "Offer only the keys `game settings <id>` lists for this game with `available` true", body
        )
        self.assertIn("only the values whose own `available` is true", body)
        self.assertIn("say why in plain words from its `reasons` instead of offering it", body)
        self.assertIn("WindowServer warning", body)
        self.assertIn("`--experimental` only after the user's explicit yes", body)
        settings = flat(read("gameport-tune", "references/settings.md"))
        self.assertIn("is listed too, with `available` false and its `reasons`", settings)
        self.assertIn("Offer only keys and values whose `available` is true", settings)
        self.assertNotIn("appears only when", settings, "game settings lists every key (effects.describe)")
        self.assertIn("**experimental and unconfirmed**", settings)
        self.assertIn("WindowServer's watchdog then ended the whole macOS session", settings)
        self.assertIn("Never say it works, is safe, or will raise the frame rate.", settings)

    def test_setup_starts_with_doctor_and_hands_setup_to_the_terminal(self) -> None:
        body = flat(frontmatter("gameport-setup")[1])
        self.assertLess(body.index("doctor --json --non-interactive"), body.index("setup --dry-run"))
        self.assertIn("work only on the first failing check", body)
        self.assertIn("cd '<gameport folder>' && ./setup", body)

    def test_update_imports_side_by_side_and_switches_one_thing_at_a_time(self) -> None:
        body = flat(frontmatter("gameport-update")[1])
        self.assertIn("adding `--no-use` to the import", body)
        self.assertIn("--require-d3dmetal", body)
        self.assertIn("gptk rollback --game <game-id>", body)
        switching = flat(read("gameport-update", "references/switching.md"))
        self.assertIn("Refused with 92 while the game runs", switching)

    def test_update_imports_with_no_use_on_both_routes(self) -> None:
        body = flat(frontmatter("gameport-update")[1])
        self.assertIn("adding `--no-use` to the import (in the Terminal command too)", body)
        gptk = flat(read("gameport-update", "references/gptk-import.md"))
        no_use = gptk.index("The gameport-update skill adds `--no-use` before `--` in both commands")
        self.assertLess(gptk.index('After "I accept"'), no_use)
        self.assertLess(gptk.index('After "In Terminal"'), no_use)

    def test_update_proves_the_engine_a_per_game_switch_lands_on(self) -> None:
        body = flat(frontmatter("gameport-update")[1])
        self.assertIn("A per-game switch runs no self-test", body)
        runtime = body[body.index("### B. A newer Wine runtime") :]
        self.assertLess(
            runtime.index("runtime use <runtime-id> --game <game-id>"), runtime.index("A.3's self-test")
        )
        self.assertIn("runtime rollback --game <game-id>", runtime)
        switching = flat(read("gameport-update", "references/switching.md"))
        self.assertIn("It runs no self-test.", switching)
        self.assertLess(switching.index("prove the engine it names"), switching.index("--test --diagnose"))

    def test_update_treats_84_like_85(self) -> None:
        """`selftest all --require-d3dmetal` ends with 84 when the tests render without both D3DMetal proof
        signals (selftest.verdict): the engine is unproven, as on 85, and the game goes back."""
        body = flat(frontmatter("gameport-update")[1])
        self.assertIn("On 84 or 85 the engine is unproven: 84 means the tests rendered without both", body)
        self.assertIn("on 84 or 85 go back with `gptk rollback --game <game-id>`", body)
        self.assertIn("on 84 or 85, `runtime rollback --game <game-id>`", body)
        switching = flat(read("gameport-update", "references/switching.md"))
        self.assertIn("On 84 or 85 the engine stays unproven", switching)
        self.assertIn("on 84 or 85, roll the game back", switching)

    def test_update_names_the_games_left_on_a_fallback_from_the_results(self) -> None:
        """gptk import and setup's GPTK step return data.provisional_games ({id, title, command}); doctor
        warns about each such game too."""
        switching = flat(read("gameport-update", "references/switching.md"))
        self.assertIn("the import result's `data.provisional_games` lists the games", switching)
        self.assertIn("as `data.provisional_games` in `setup --json`", switching)
        self.assertIn("`doctor` names each one in a `games.<game-id>` warning", switching)
        for skill in SHARED["gptk-import.md"]:
            gptk = flat(read(skill, "references/gptk-import.md"))
            self.assertIn("The import's `data.provisional_games` lists them", gptk)
        setup = flat(frontmatter("gameport-setup")[1])
        self.assertIn("A `games.<id>` warning names a game ported before GPTK was imported", setup)


class LoopTest(unittest.TestCase):
    """The keep-or-undo loop as the CLI runs it: a launch returns while the game runs, an undo, a rollback or
    a second launch is refused with 92 until it stops, `game confirm` works while it runs, and an undo that
    puts a snapshot back stops with 20 until the user confirms it."""

    def test_a_game_that_may_still_run_is_stopped_first(self) -> None:
        stops = {
            ("gameport", "SKILL.md"): (
                "`game stop <id>`, since the game may still run, then `game undo <id>`",
            ),
            ("gameport-troubleshoot", "SKILL.md"): (
                '"Undo it" (`game stop <id>` in case the game runs, then `game undo <id>`',
                "`game stop <id>`, since the game may still run, then `game undo <id>` reverts it",
            ),
            ("gameport-tune", "SKILL.md"): (
                '"Undo it": `game stop <id>`, since the game may still run, then `game undo <id>`',
                '"Look again": `game stop <id>`, since a second launch is refused with 92 while the first '
                "runs",
            ),
            ("gameport-update", "SKILL.md"): (
                "close the game if it still runs (`game stop <game-id>`), then go back with "
                "`gptk rollback --game <game-id>`",
                "with `--game <game-id>` for one game, after `game stop <game-id>` in case it runs",
            ),
            ("gameport", "references/change-loop.md"): (
                "| Same as before, or Worse | `game stop <id>` if the game still runs, then "
                "`game undo <id>` |",
                "keep or undo it as above (closing the game first for an undo)",
            ),
            ("gameport-update", "references/switching.md"): (
                "close it with `gameport game stop <game-id>` before a rollback",
                "A game's rollback is refused with 92 while it runs: run "
                "`gameport game stop <game-id>` first.",
            ),
        }
        for (skill, rel), phrases in stops.items():
            text = flat(read(skill, rel) if rel != "SKILL.md" else frontmatter(skill)[1])
            for phrase in phrases:
                self.assertIn(phrase, text, f"{skill}/{rel}")

    def test_the_menu_verdict_is_recorded_only_when_the_user_gave_it(self) -> None:
        """--main-menu yes only after the user said the menu is on screen; --keep for anything else kept."""
        tune = flat(frontmatter("gameport-tune")[1])
        self.assertIn('"Keep it": `game confirm <id> --keep`', tune)
        self.assertNotIn("--main-menu", tune)
        troubleshoot = flat(frontmatter("gameport-troubleshoot")[1])
        self.assertIn('"Fixed": `game confirm <id> --keep`', troubleshoot)
        self.assertIn(
            "for any other problem, `game confirm <id> --keep`, never `--main-menu no`", troubleshoot
        )
        for skill in SHARED["change-loop.md"]:
            loop = flat(read(skill, "references/change-loop.md"))
            self.assertIn("| Fixed (a problem not about the menu) | `game confirm <id> --keep` |", loop)
            self.assertIn(
                "`game confirm <id> --main-menu no` when the problem is reaching the menu, otherwise "
                "`game confirm <id> --keep`",
                loop,
            )
            self.assertIn("a problem that is not about the menu never gets `--main-menu no`", loop)

    def test_an_undo_that_puts_a_snapshot_back_is_confirmed_first(self) -> None:
        for skill in SHARED["hands-on.md"]:
            text = flat(read(skill, "references/hands-on.md"))
            part = text[text.index("## 20 NEEDS_CONFIRMATION") : text.index("## 21 NEEDS_PATH")]
            yes = part.index('Only "Undo it" is a yes')
            self.assertLess(part.index("saved games"), yes)
            self.assertLess(yes, part.index("(`game undo <id> --confirm <id>`)"))
            self.assertIn("none marked as recommended", part)
            self.assertIn("A timeout, a dismissed question or an unclear answer is a no", part)
        for skill in MODEL_INVOCABLE:
            body = flat(frontmatter(skill)[1])
            self.assertIn(
                "When the undo ends with 20, it would put a snapshot back, saved games included", body
            )
            self.assertIn("hands-on.md says under 20", body)
        for skill in SHARED["change-loop.md"]:
            self.assertIn(
                "On 20 the undo puts a snapshot back", flat(read(skill, "references/change-loop.md"))
            )
        switching = flat(read("gameport-update", "references/switching.md"))
        yes = switching.index('Only "Roll it back" is a yes')
        self.assertLess(switching.index("saved games included"), yes)
        self.assertLess(yes, switching.index("`gameport game undo <game-id> --confirm <game-id>`"))
        self.assertIn('A timeout, a dismissed question or other text is "Not now"', switching)

    def test_hands_on_steps_say_what_the_cli_does(self) -> None:
        """26 also stops a game launch and a windowed installer, which `port --resume` continues; 24 covers
        links out of the game folder (data.links); Rosetta's prompt names Apple's licence list (build-145)."""
        text = flat(read("gameport", "references/hands-on.md"))
        session = text[text.index("## 26 NEEDS_GUI_SESSION") :]
        self.assertIn("a game window or an installer's window cannot open over SSH", session)
        self.assertIn("continues there with `gameport port --resume <id>`", session)
        opt_in = text[text.index("## 24 NEEDS_OPT_IN") : text.index("## 25 NEEDS_INSTALLER_EULA")]
        self.assertIn("`data.links`", opt_in)
        self.assertNotIn("file fix", opt_in, "a file fix on an in-place game is 37 (fixes._refuse_in_place)")
        rosetta = text[text.index("## 12 NEEDS_ROSETTA_LICENSE") : text.index("## 13 NEEDS_GPTK_IMAGE")]
        self.assertIn("https://www.apple.com/legal/sla/", rosetta)


if __name__ == "__main__":
    unittest.main()
