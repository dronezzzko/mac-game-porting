"""The user-facing docs against the repository they describe (DESIGN.md §13.3, §14.2; SPEC.md R-DOCS).

tools/check_docs.py checks links, fenced blocks and the exit-code table on every run of the docs group. These
tests pin what the docs promise:
- README.md's exit-code table is exactly `gameport help exit-codes --markdown`, with an anchor per code;
- README.md names the five skills with the invocation rule each SKILL.md sets, and every ./setup option;
- every gameport command line in these files parses with the real CLI, inline spans included;
- every version, URL and variable in them, THIRD_PARTY.md included, is in docs/research/FACTS.md;
- THIRD_PARTY.md names every vendored data file, with the sha256 of each verbatim copy;
- docs/ACCEPTANCE.md covers the Tier C items and is marked pending.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import re
import sys
import unittest
from pathlib import Path
from types import ModuleType

from gameport import gptk_license, rules

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "tools"
DOCS = ("README.md", "CLAUDE.md", "THIRD_PARTY.md", "docs/ACCEPTANCE.md")
SKILLS = ("gameport", "gameport-setup", "gameport-troubleshoot", "gameport-tune", "gameport-update")
VERBATIM = {"steamdb-rules.ini": rules.STEAMDB_SHA256, "awacy-games.json": rules.AWACY_SHA256}
NOT_SETUP_OPTIONS = ("--help", "--stage1", "--json", "--verbose", "--quiet")
REMOVING_VERBS = ("remove", "delete", "rebuild")
GPTK_SCOPE = (
    "install, internally use, and test the Apple Software for the sole purpose of developing, testing, or "
    "evaluating video games"
)
GPTK_NOTE = (
    "You may only use this Apple Software in connection with non-copyrighted materials, materials in which "
    "you own the copyright, or materials you are authorized or legally permitted to use"
)
APPLE_SKILLS = (
    "/plugin marketplace add apple/game-porting-toolkit",
    "/plugin install game-porting-skills@game-porting-toolkit",
)


def tool_module(name: str) -> ModuleType:
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    return importlib.import_module(name)


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def section(text: str, title: str) -> str:
    """The lines under the heading `title`, up to the next heading of the same or a higher level."""
    found: list[str] = []
    level = 0
    fenced = False
    for line in text.splitlines():
        fenced ^= line.lstrip().startswith(("```", "~~~"))
        heading = None if fenced else re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if level and heading and len(heading.group(1)) <= level:
            break
        if level:
            found.append(line)
        elif heading and heading.group(2) == title:
            level = len(heading.group(1))
    if not level:
        raise AssertionError(f"no heading {title!r}")
    return "\n".join(found)


def exit_codes() -> list[tuple[int, str]]:
    table = json.loads(read("data/exit-codes.json"))
    return tool_module("scan_repo").load_codes(table)


def subcommand(parser: argparse.ArgumentParser, name: str) -> argparse.ArgumentParser:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices[name]
    raise AssertionError(f"the CLI has no {name!r} command")


def leaf_parser(parser: argparse.ArgumentParser, words: list[str]) -> argparse.ArgumentParser:
    """The parser of the deepest subcommand that `words` name, e.g. `game launcher` -> its own parser."""
    for word in words:
        try:
            parser = subcommand(parser, word)
        except (AssertionError, KeyError):
            break
    return parser


def wildcard_reach(parser: argparse.ArgumentParser, words: list[str]) -> list[str]:
    """What an allowed-tools entry `<words> *` also pre-approves through its `*`: the licence flags of that
    subcommand, and the verbs among its positional choices that remove or replace something."""
    leaf = leaf_parser(parser, words)
    licence = tool_module("check_skills").LICENCE_FLAGS
    reach = sorted(flag for flag in leaf._option_string_actions if flag in licence)
    for action in leaf._actions:
        if isinstance(action, argparse._SubParsersAction) or action.option_strings or not action.choices:
            continue
        reach += sorted(verb for verb in action.choices if verb in REMOVING_VERBS)
    return reach


def generated_table() -> list[str]:
    docs = tool_module("check_docs")
    output, problem = docs.cli_markdown(REPO)
    if problem:
        raise AssertionError(f"gameport help exit-codes --markdown failed: {problem}")
    return docs.first_table([line.rstrip() for line in output.splitlines()], 0)[1]


class ReadmeExitCodesTest(unittest.TestCase):
    def test_readme_exit_code_table_equals_help_exit_codes_markdown(self) -> None:
        docs = tool_module("check_docs")
        text = read("README.md")
        prose = docs.split_markdown(text)[1]
        named = [no for no, line in prose if docs.HEADING.match(line) and docs.EXIT_SECTION.search(line)]
        self.assertTrue(named, "README.md has no exit-code heading")
        self.assertEqual(text.splitlines()[named[0] - 1], "## Exit codes", "the first exit-code heading")
        table = docs.first_table([line.rstrip() for line in text.splitlines()], named[0])[1]
        want = generated_table()
        self.assertEqual(len(want), len(exit_codes()) + 2)
        self.assertEqual(table, want)

    def test_readme_has_an_anchor_for_every_exit_code(self) -> None:
        text = read("README.md")
        anchors = tool_module("check_docs").anchors(text)
        codes = {code for code, _ in exit_codes()}
        numbered = {a for a in anchors if re.fullmatch(r"exit-\d+", a)}
        self.assertEqual(numbered, {f"exit-{code}" for code in codes})
        linked = {int(n) for n in re.findall(r"\]\(#exit-(\d+)\)", text)}
        self.assertTrue(linked, "README.md links no exit code")
        self.assertLessEqual(linked, codes)

    def test_readme_lists_every_hands_on_code_as_a_step_for_the_user(self) -> None:
        steps = section(read("README.md"), "What you will be asked to do")
        for code, name in exit_codes():
            if 10 <= code <= 26:
                self.assertIn(f"(#exit-{code})", steps, name)


class ReadmeContentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read("README.md")

    def test_readme_names_the_five_skills_with_their_invocation_rules(self) -> None:
        parse = tool_module("check_skills").parse_frontmatter
        table = section(self.text, "Claude Code skills")
        for skill in SKILLS:
            fields = parse(read(f".claude/skills/{skill}/SKILL.md"))[0]
            flag = fields.get("disable-model-invocation")
            user_only = getattr(flag, "text", None) == "true" and not getattr(flag, "quoted", True)
            rows = [line for line in table.splitlines() if re.match(rf"^\| `/{re.escape(skill)}[ `]", line)]
            self.assertEqual(len(rows), 1, f"one README row for /{skill}")
            rule = "You only (`disable-model-invocation: true`)" if user_only else "You, or Claude"
            self.assertIn(f"| {rule}", rows[0], skill)
        self.assertIn("`/gameport <path>`", table)
        self.assertIn("main skill", flat(table))

    def test_readme_says_what_the_pre_approved_wildcards_reach(self) -> None:
        """An allowed-tools entry ends in `*`, so it pre-approves any options and verbs after its subcommand;
        the README names every licence flag and removing verb that such an entry reaches."""
        skills = tool_module("check_skills")
        parser = tool_module("check_docs").load_parser(REPO)
        text = flat(section(self.text, "Claude Code skills"))
        self.assertNotIn("None of them deletes anything", text)
        self.assertIn("--accept-installer-eula", wildcard_reach(parser, ["port"]))
        self.assertIn("remove", wildcard_reach(parser, ["game", "launcher"]))
        for skill in SKILLS:
            fields = skills.parse_frontmatter(read(f".claude/skills/{skill}/SKILL.md"))[0]
            for entry in fields.get("allowed-tools") or []:
                words = entry.text[len(skills.TOOL_PREFIX) : -len(" *)")].split()
                reach = wildcard_reach(parser, words)
                if reach:
                    self.assertIn(f"`{' '.join(words)} *`", text, f"/{skill}")
                for item in reach:
                    pattern = rf"`{re.escape(item)}`" if item.startswith("-") else rf"\b{re.escape(item)}`"
                    self.assertRegex(text, pattern, f"/{skill}: `{' '.join(words)} *` reaches {item}")

    def test_readme_says_how_to_start_claude_code(self) -> None:
        skills = flat(section(self.text, "Claude Code skills"))
        self.assertIn("Start `claude` at the root of this folder", skills)
        self.assertIn("allowed-tools", skills)
        self.assertIn("Claude Code 2.1.311 or later", flat(section(self.text, "Quick start")))

    def test_readme_quick_start_keeps_its_five_steps_in_order(self) -> None:
        quick = flat(section(self.text, "Quick start"))
        steps = (
            "**Copy or clone this folder**",
            '**Download Apple\'s "Evaluation environment for Windows games"**',
            "**Run `./setup`**",
            "**Start Claude Code at the root of this folder**",
            "**Double-click the launcher**",
        )
        places = [quick.find(step) for step in steps]
        self.assertNotIn(-1, places, steps)
        self.assertEqual(places, sorted(places))
        self.assertIn("https://developer.apple.com/games/game-porting-toolkit/", quick)
        self.assertIn("~/Applications/Gameport", quick)

    def test_readme_documents_every_setup_option(self) -> None:
        options = section(self.text, "Setup options")
        usage = read("setup").split("usage() {", 1)[1].split("\n}", 1)[0]
        stage0 = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", usage))
        self.assertTrue({"--dry-run", "--uninstall"} <= stage0, stage0)
        setup = subcommand(tool_module("check_docs").load_parser(REPO), "setup")
        stage1 = {
            flag for action in setup._actions for flag in action.option_strings if flag.startswith("--")
        }
        self.assertIn("--gptk", stage1)
        for flag in sorted((stage0 | stage1) - set(NOT_SETUP_OPTIONS)):
            self.assertIn(f"`{flag}", options, flag)
        self.assertIn("Stage-1 options go after `--`", options)

    def test_readme_and_spec_give_setup_check_its_three_exits(self) -> None:
        """`setup --check` is 3 while a step would run, NEEDS_GPTK_IMAGE (13) when only the GPTK import is
        left and no image is there, and 0 when nothing is (setup_cmd.finish; SPEC R-BOOT-05)."""
        raw = section(self.text, "Setup options")
        options = flat(raw)
        row = next(line for line in raw.splitlines() if line.startswith("| `--check`"))
        self.assertIn("exit 3 if any step would run, 13 if only the GPTK import is left", row)
        self.assertIn("`--check` exits 3 while a step would run, and 13 (not 3)", options)
        boot = next(line for line in read("docs/SPEC.md").splitlines() if line.startswith("| R-BOOT-05 |"))
        self.assertIn("NEEDS_GPTK_IMAGE (13) when the only pending work is a GPTK import", boot)

    def test_spec_names_every_way_a_licence_is_accepted(self) -> None:
        """SPEC 5.4: an installer's EULA in its own window, `accept` at the CLI's prompt or the flag with
        --silent (DESIGN 7.5); a Windows dependency's licence at the `game deps` prompt or with the flag."""
        rule = flat(section(read("docs/SPEC.md"), "5.4 Licence acceptance (O2; §6.2, §5.5, §7.5)"))
        self.assertIn(
            "or for `--silent`, `accept` typed at the CLI's prompt or `--accept-installer-eula`", rule
        )
        self.assertIn("a Windows dependency's licence, `accept` typed at the `game deps … add` prompt", rule)
        steps = flat(section(self.text, "What you will be asked to do"))
        self.assertIn("type `accept` at the prompt of `bin/gameport game deps <id> add <verb>`", steps)
        self.assertIn("the licence of a Windows dependency it installs", steps)

    def test_readme_states_the_known_limits_and_the_alternatives(self) -> None:
        limits = flat(section(self.text, "Known limits"))
        topics = ("x86_64", "Rosetta 2", "macOS 28", "64-bit", "Anti-cheat", "Steam is best effort")
        for topic in (*topics, "GPTK is a beta", "Frame generation is experimental", "CrossOver"):
            self.assertIn(topic, limits)
        cannot = flat(section(self.text, "Games that cannot run here"))
        self.assertIn("Windows virtual machine", cannot)
        self.assertIn("cloud gaming service", cannot)

    def test_readme_quotes_the_gptk_licence_scope_verbatim(self) -> None:
        legal = flat(section(self.text, "Legal notes"))
        self.assertIn(f'"{GPTK_SCOPE}"', legal)
        self.assertIn(GPTK_SCOPE, flat(read("docs/research/FACTS.md")), "the quote must match gptk-30")
        self.assertIn("not legal advice", legal)
        scope = legal[legal.index("**The licence's scope**") : legal.index("not legal advice")]
        facts = read("docs/research/FACTS.md").splitlines()
        rows = flat(" ".join(line for line in facts if re.match(r"\| gptk-3[0-2] \|", line)))
        quotes = re.findall(r'"([^"]+)"', scope)
        self.assertGreaterEqual(len(quotes), 6, quotes)
        for quote in quotes:
            self.assertIn(quote, rows, "every licence quote is verbatim in gptk-30 to gptk-32")
        self.assertIn("No Apple files are in this repository", legal)
        self.assertIn("`HOMEBREW_NO_ANALYTICS=1`", legal)
        self.assertIn("CoreAnalytics", legal)

    def test_the_gptk_prompt_quotes_the_scope_as_the_readme_and_gptk_30_do(self) -> None:
        """LIC-01: the scope lines of the GPTK prompt quote section 2A(i) through its last words and Apple's
        IMPORTANT NOTE whole; every piece of them that the README and FACTS gptk-30 quote is in those
        quotes."""
        shown = flat(" ".join(gptk_license.SCOPE))
        clause, note = GPTK_SCOPE + " for use on Apple-branded products", GPTK_NOTE
        self.assertIn(f'"{clause}"', shown)
        self.assertIn(f'"{note}."', shown)
        legal = flat(section(self.text, "Legal notes"))
        readme = legal[legal.index("**The licence's scope**") : legal.index("2A(iii)")]
        facts = read("docs/research/FACTS.md").splitlines()
        row = flat(next(line for line in facts if line.startswith("| gptk-30 |")))
        gptk_30 = row[: row.index("**§3:**")]
        for source, text in (("README.md", readme), ("gptk-30", gptk_30)):
            quotes = [q.rstrip(",.") for q in re.findall(r'"([^"]+)"', text) if q != "IMPORTANT NOTE"]
            self.assertGreaterEqual(len(quotes), 4, (source, quotes))
            for quote in quotes:
                self.assertTrue(quote in clause or quote in note, f"{source} quotes {quote!r}")

    def test_readme_gives_apples_source_level_skill_commands(self) -> None:
        apple = section(self.text, "Apple's source-level porting skills")
        facts = read("docs/research/FACTS.md")
        for command in APPLE_SKILLS:
            self.assertIn(command, apple)
            self.assertIn(command, facts, "gptk-33")

    def test_uninstall_keeps_bottles(self) -> None:
        uninstall = flat(section(self.text, "Uninstall"))
        self.assertIn("**Bottles are kept**", uninstall)
        for flag in ("--dry-run", "--delete-games", "--keep-downloads", "--remove-brew-formulae"):
            self.assertIn(flag, uninstall)


class CommandLineTest(unittest.TestCase):
    def test_every_gameport_command_in_the_docs_parses(self) -> None:
        docs = tool_module("check_docs")
        parser = docs.load_parser(REPO)
        generated = set(generated_table())
        problems, checked = [], {}
        for rel in DOCS:
            lines = read(rel).splitlines()
            text = "\n".join("" if line.rstrip() in generated else line for line in lines)
            checked[rel] = 0
            for no, line in docs.command_lines(text, inline=True):
                if "gameport" not in line:
                    continue
                try:
                    argvs = docs.gameport_argvs(line)
                except ValueError as exc:
                    if re.match(r"^\s*\S*gameport\s", line):
                        problems.append(f"{rel}:{no}: cannot split {line!r}: {exc}")
                    continue
                for argv in (argv for argv in argvs if argv):
                    checked[rel] += 1
                    problem = docs.parse_error(parser, argv)
                    if problem:
                        problems.append(f"{rel}:{no}: gameport {' '.join(argv)}: {problem}")
        self.assertEqual(problems, [])
        self.assertGreaterEqual(checked["README.md"], 30, checked)
        self.assertGreaterEqual(checked["docs/ACCEPTANCE.md"], 3, checked)

    def test_docs_never_pipe_a_download_into_a_shell(self) -> None:
        for rel in DOCS:
            self.assertIsNone(re.search(r"curl[^\n|]*\|\s*(?:ba|z|da)?sh\b", read(rel)), rel)


class FactsTest(unittest.TestCase):
    def test_every_value_in_the_docs_traces_to_the_fact_log(self) -> None:
        check = tool_module("check_facts")
        facts = check.Facts(read(check.FACTS))
        names = check.exit_code_names(REPO)
        missing = [
            f"{rel}:{line}: {kind} {item}"
            for rel in DOCS
            for line, kind, item, keyword in check.items(rel, read(rel))
            if not (kind == "variable" and item in names) and not facts.has(kind, item, keyword)
        ]
        self.assertEqual(missing, [])


class ThirdPartyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read("THIRD_PARTY.md")

    def entry(self, name: str) -> str:
        return section(self.text, f"`data/rules/{name}`")

    def test_third_party_names_every_vendored_data_file(self) -> None:
        names = sorted(p.name for p in (REPO / "data" / "rules").iterdir() if p.is_file())
        self.assertTrue(set(VERBATIM) <= set(names), names)
        for name in names:
            entry = flat(self.entry(name))
            self.assertRegex(entry, r"commit `[0-9a-f]{40}`", name)
            self.assertIn("**Licence:** MIT. Copyright line:", entry, name)

    def test_third_party_records_the_sha256_of_every_vendored_file(self) -> None:
        """R-DOCS-05: commit, sha256 and copyright line for every vendored file, derived ones included."""
        for path in sorted(p for p in (REPO / "data" / "rules").iterdir() if p.is_file()):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            why = f"THIRD_PARTY.md must give data/rules/{path.name}'s current sha256 {digest}"
            self.assertIn(f"**sha256:** `{digest}`", flat(self.entry(path.name)), why)

    def test_third_party_lists_every_pinned_runtime(self) -> None:
        runtime = flat(section(self.text, "The Wine runtime"))
        for row in json.loads(read("data/pins.json"))["runtimes"]:
            self.assertIn(row["sha256"], runtime, row["id"])
            for url in (*row["urls"], *row["lgpl_sources"]):
                self.assertIn(url, runtime, row["id"])

    def test_verbatim_copies_match_the_sha256_recorded_for_them(self) -> None:
        for name, pinned in VERBATIM.items():
            digest = hashlib.sha256((REPO / "data" / "rules" / name).read_bytes()).hexdigest()
            self.assertEqual(digest, pinned, name)
            self.assertIn(f"**sha256:** `{digest}`", self.entry(name))

    def test_third_party_lists_the_runtime_sources_and_the_user_supplied_gptk(self) -> None:
        runtime = flat(section(self.text, "The Wine runtime"))
        pins = json.loads(read("data/pins.json"))
        row = next(r for r in pins["runtimes"] if r["default"])
        self.assertIn(row["sha256"], runtime)
        self.assertIn("LGPL", runtime)
        for url in (*row["urls"], *row["lgpl_sources"]):
            self.assertIn(url, runtime)
        legal = flat(section(read("README.md"), "Legal notes"))
        for url in row["lgpl_sources"]:
            self.assertIn(url, legal)
        apple = flat(section(self.text, "Apple's Game Porting Toolkit"))
        self.assertIn("never downloaded, committed, modified or redistributed", apple)


class ClaudeMdTest(unittest.TestCase):
    def test_claude_md_is_short_and_names_the_verification_commands(self) -> None:
        text = read("CLAUDE.md")
        self.assertLessEqual(len(text.splitlines()), 80, "about 60 lines (claudecode-33)")
        for command in ("make verify", "make verify-hw", "bin/gameport doctor", "tools/fetch-dev-tools.sh"):
            self.assertIn(f"`{command}`", text)

    def test_claude_md_states_the_safety_rules_and_the_gotchas(self) -> None:
        text = flat(read("CLAUDE.md"))
        rules = (
            "AskUserQuestion",
            "src/gameport/host.py",
            "`data/exit-codes.json` is the single source",
            "No sudo",
            "Python 3.9.6 standard library only",
            "POSIX sh",
            "never committed, modified",
            "-isysroot",
            "`WINEMSYNC`",
            "`GST_REGISTRY_1_0`",
            "llvm-mingw by absolute path",
        )
        for rule in rules:
            self.assertIn(rule, text)


class AcceptanceTest(unittest.TestCase):
    PLAY = ("Video", "Audio", "Main menu", "Mouse", "Keyboard", "Play", "Save", "Reload")
    RECORDED = ("videos", "sound", "main menu", "mouse", "keyboard", "minutes of play", "reloaded the save")

    def test_acceptance_covers_tier_c_and_is_pending(self) -> None:
        text = read("docs/ACCEPTANCE.md")
        self.assertIn("**Status: pending.**", text)
        self.assertIn("about ten minutes", flat(text))
        play = section(text, "Part 1: play the example game (about 6 minutes)")
        for step in self.PLAY:
            self.assertIn(f"**{step}:**", play)
        self.assertIn("bin/gameport game confirm <id> --main-menu yes", play)
        second = flat(section(text, "Part 2: port a second game by path (about 4 minutes, plus the copy)"))
        self.assertIn("`/gameport `", second)
        self.assertIn("drag the game's folder or installer", second)
        rows = [
            line.lower() for line in section(text, "What to record").splitlines() if line.startswith("| Part")
        ]
        for item in self.RECORDED:
            self.assertTrue(any(item in row for row in rows if row.startswith("| part 1")), item)
        self.assertGreaterEqual(sum(row.startswith("| part 2") for row in rows), 3)
        self.assertIn("Tier C results", section(text, "How to report"))


if __name__ == "__main__":
    unittest.main()
