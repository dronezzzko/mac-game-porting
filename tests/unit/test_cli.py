"""The command tree, `--` handling, the dispatch table and main()'s exit codes and JSON envelope."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import pathlib
import shlex
import signal
import subprocess
import sys
import types
import unittest
from unittest import mock

from tests.support.fakehost import host_factory
from tests.support.tmproots import make_roots, tree_snapshot

from gameport import cli, errors
from gameport.errors import GameportError

# Every command and flag of DESIGN 5.2, with concrete values.
COMMAND_LINES = [
    "setup --dry-run", "setup --check --no-gptk", "setup --stage1",
    "setup --repair --gptk /x/i.dmg --accept-gptk-license --no-homebrew --keep-toolchain "
    "--skip-selftest --offline /cache --root /r",
    "doctor", "doctor --deep --strict --game demo",
    "uninstall --dry-run --delete-games --keep-downloads --remove-brew-formulae "
    "--confirm uninstall --confirm demo",
    "runtime list", "runtime install winecx-gptk-4.8.3", "runtime verify",
    "runtime verify r1 --deep --repair", "runtime use r1 --game demo", "runtime rollback",
    "runtime rollback --game demo", "runtime remove r1 --confirm r1",
    "gptk find", "gptk license", "gptk license /x/i.dmg", "gptk import",
    "gptk import /x/i.dmg --accept-gptk-license --no-use", "gptk list", "gptk verify",
    "gptk verify g1 --repair", "gptk use none --game demo", "gptk use g1", "gptk rollback --game demo",
    "gptk remove g1 --confirm g1",
    "selftest", "selftest d3d11",
    "selftest all --engine e1 --negative-control --keep-bottle --require-d3dmetal",
    "inspect -- /games/My Game", "inspect --max-files 50 -- /games/x",
    "port --name Title --id demo --exe Bin/Game.exe --folder --in-place --engine e1 --backend dxvk "
    "--silent --accept-installer-eula --recipe r.json --plan-only --yes --no-launch "
    "--allow-foreign-source --verify-copy --timeout 600 -- /games/x",
    "port --installer --backend auto -- /x/setup.exe", "port --resume demo",
    "game list", "game show demo", "game settings demo", "game history demo",
    "game logs demo --path --last 3", "game launch demo",
    "game launch demo --diagnose --test --timeout 30 --from-launcher -- -screen-fullscreen 0",
    "game stop demo --force", "game set demo hud.enabled=on",
    "game set demo d3dmetal.frame_generation=on --experimental", "game unset demo hud.enabled",
    "game undo demo", "game undo demo --confirm demo", "game fix demo list",
    "game fix demo apply boot-videos-aside",
    "game fix demo revert boot-videos-aside", "game deps demo list", "game deps demo add vcrun2022",
    "game diagnose demo", "game diagnose demo --run latest", "game confirm demo --main-menu yes",
    "game confirm demo --main-menu no", "game confirm demo --keep", "game recipe demo",
    "game recipe demo --export",
    "game recipe demo --export r.json", "game launcher demo create",
    "game launcher demo verify --dir /Apps", "game launcher demo rebuild", "game launcher demo remove",
    "game snapshot demo", "game restore demo 20261118T193000Z-before", "game delete demo --confirm demo",
    "recipe validate recipes/demo.json",
    "store steam install", "store steam install --silent --accept-installer-eula", "store steam start",
    "store steam status", "store steam stop", "store steam remove --confirm store-steam",
    "help", "help exit-codes", "help exit-codes --markdown",
]  # fmt: skip

BAD_LINES = {
    "game set demo a=1 b=2": "exactly one KEY=VALUE",
    "game set demo hud.enabled": "expected KEY=VALUE",
    "--verbose doctor --quiet": "--verbose and --quiet",
    "port --accept-installer-eula -- /x": "--accept-installer-eula",
    "store steam install --accept-installer-eula": "--accept-installer-eula",
    "port --resume demo -- /x": "--resume",
    "game fix demo apply": "needs a name",
    "game deps demo list vcrun2022": "takes no name",
    "help --markdown": "--markdown",
    "doctor -- extra": "after --",
    "gptk import /a.dmg -- /b.dmg": "exactly one PATH",
    "setup --dry": "unrecognized",
    "setup --dry-run --check": "not allowed",
    "selftest d3d9": "invalid choice",
    "inspect --max-files 0 -- /x": "1 or more",
    "game confirm demo": "--main-menu",
    "nosuch": "invalid choice",
    "": "a command is required",
}


def parse(line: str):
    return cli.parse_argv(shlex.split(line))


def leaf_parsers(parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()):
    """(command words, parser) for every leaf of the command tree."""
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs:
        yield prefix, parser
        return
    for name, child in subs[0].choices.items():
        yield from leaf_parsers(child, (*prefix, name))


class ParserTest(unittest.TestCase):
    def test_every_design_command_parses_and_dispatches(self) -> None:
        table = cli.dispatch_table()
        for line in COMMAND_LINES:
            with self.subTest(line=line):
                ns = parse(line)
                target = cli.target_for(ns)
                self.assertRegex(target, r"^gameport\.[a-z_]+:[a-z_]+$")
                self.assertIn(ns._leaf, table)

    def test_every_leaf_has_a_dispatch_entry(self) -> None:
        def leaves(parser, prefix=()):
            subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
            if not subs:
                yield prefix
                return
            for name, child in subs[0].choices.items():
                yield from leaves(child, (*prefix, name))

        found = set(leaves(cli.build_parser()))
        self.assertEqual(found, set(cli.dispatch_table()))
        self.assertEqual(len(found), len(cli.LEAVES))

    def test_dispatch_targets(self) -> None:
        table = cli.dispatch_table()
        expected = {
            ("setup",): "gameport.setup_cmd:run",
            ("doctor",): "gameport.doctor:run",
            ("uninstall",): "gameport.uninstall:run",
            ("runtime", "list"): "gameport.runtime_cmd:list_",
            ("runtime", "install"): "gameport.runtime_cmd:install",
            ("gptk", "import"): "gameport.gptk_cmd:import_",
            ("gptk", "license"): "gameport.gptk_cmd:license",
            ("selftest",): "gameport.selftest:run",
            ("inspect",): "gameport.inspect_cmd:run",
            ("port",): "gameport.port_cmd:run",
            ("game", "list"): "gameport.game_cmd:list_",
            ("game", "set"): "gameport.game_cmd:set_",
            ("game", "launch"): "gameport.game_cmd:launch",
            ("recipe", "validate"): "gameport.recipe:validate_cmd",
            ("store", "steam", "status"): "gameport.store_steam:status",
            ("help",): "gameport.cli:help_cmd",
        }
        for key, target in expected.items():
            self.assertEqual(table[key], target)
        self.assertEqual(cli.target_for(parse("port --resume demo")), "gameport.port_cmd:resume")

    def test_double_dash_makes_everything_a_path(self) -> None:
        self.assertEqual(parse("inspect -- -weird").path, ["-weird"])
        self.assertEqual(parse("inspect -- --json").path, ["--json"])
        self.assertEqual(parse("inspect /a").path, ["/a"])
        self.assertEqual(parse("inspect -- '/a b' /c").path, ["/a b", "/c"])
        launch = parse("game launch demo --test -- -screen-width 1280 -- x")
        self.assertEqual(
            (launch.id, launch.test, launch.game_args), ("demo", True, ["-screen-width", "1280", "--", "x"])
        )
        self.assertEqual(parse("game launch demo").game_args, [])
        self.assertEqual(parse("gptk import -- -odd.dmg").path, "-odd.dmg")

    def test_global_flags_before_or_after_the_command(self) -> None:
        after = parse("inspect --json --non-interactive -- /x")
        before = parse("--json --non-interactive inspect -- /x")
        for ns in (after, before):
            self.assertTrue(ns.json and ns.non_interactive)
        self.assertEqual(parse("game list --root /r").root, "/r")
        self.assertFalse(parse("doctor").json)

    def test_setup_root_is_its_own_flag(self) -> None:
        ns = parse("setup --root /custom")
        self.assertEqual((ns.setup_root, ns.root), ("/custom", None))
        both = parse("--root /tests setup --root /custom")
        self.assertEqual((both.root, both.setup_root), ("/tests", "/custom"))

    def test_values_are_shaped_for_handlers(self) -> None:
        ns = parse("game set demo 'launch.args=-screen-fullscreen 0'")
        self.assertEqual((ns.key, ns.value), ("launch.args", "-screen-fullscreen 0"))
        self.assertEqual(parse("uninstall").confirm, [])
        self.assertEqual(parse("uninstall --confirm uninstall --confirm demo").confirm, ["uninstall", "demo"])
        self.assertEqual(parse("game recipe demo --export").export, "")
        self.assertIsNone(parse("game recipe demo").export)
        self.assertEqual(parse("selftest").api, "all")
        self.assertEqual(parse("game fix demo apply boot").target, "boot")
        self.assertEqual(parse("game logs demo --last 5").last, 5)

    def test_bad_lines_are_usage_errors(self) -> None:
        for line, fragment in BAD_LINES.items():
            with self.subTest(line=line):
                with self.assertRaises(GameportError) as caught:
                    parse(line)
                self.assertEqual((caught.exception.name, caught.exception.code), ("USAGE", 2))
                self.assertIn(fragment, caught.exception.message)

    def test_version_needs_no_command(self) -> None:
        self.assertTrue(parse("--version").version)

    def test_confirm_takes_a_menu_verdict_or_keep(self) -> None:
        keep = parse("game confirm demo --keep")
        self.assertEqual((keep.keep, keep.main_menu), (True, None))
        menu = parse("game confirm demo --main-menu no")
        self.assertEqual((menu.keep, menu.main_menu), (False, "no"))
        wrong = {
            "game confirm demo": "one of the arguments --main-menu --keep is required",
            "game confirm demo --main-menu yes --keep": "--keep: not allowed with argument --main-menu",
        }
        for line, fragment in wrong.items():
            with self.subTest(line=line):
                with self.assertRaises(GameportError) as caught:
                    parse(line)
                self.assertEqual((caught.exception.name, caught.exception.code), ("USAGE", 2))
                self.assertIn(fragment, caught.exception.message)

    def test_undo_takes_typed_confirmations(self) -> None:
        self.assertEqual(parse("game undo demo").confirm, [])
        self.assertEqual(parse("game undo demo --confirm demo --confirm x").confirm, ["demo", "x"])


class HelpTextTest(unittest.TestCase):
    """`--help` after any command says what each of its options and positionals does, in one line."""

    def test_every_option_and_positional_has_one_line_of_help(self) -> None:
        missing = []
        for words, leaf in leaf_parsers(cli.build_parser()):
            for action in leaf._actions:
                text = action.help
                if not isinstance(text, str) or not text.strip() or text == argparse.SUPPRESS or "\n" in text:
                    name = "/".join(action.option_strings) or action.dest
                    missing.append(f"{' '.join(words)}: {name}")
        self.assertEqual(missing, [])

    def test_setup_offline_names_both_archives_it_covers(self) -> None:
        """--offline DIR covers llvm-mingw's archive as well as the runtime's (helpers_build.offline_dirs)."""
        text = cli.OPTION_HELP["setup"]["--offline"]
        for words in ("Wine runtime", "llvm-mingw", "download cache", "sha256"):
            self.assertIn(words, text)

    def test_help_texts_belong_to_real_options(self) -> None:
        leaves = dict(leaf_parsers(cli.build_parser()))
        self.assertLessEqual(set(cli.OPTION_HELP), {name for name, *_ in cli.LEAVES})
        for name, texts in cli.OPTION_HELP.items():
            actions = leaves[tuple(name.split())]._actions
            known = {a.option_strings[0] if a.option_strings else a.dest for a in actions}
            with self.subTest(command=name):
                self.assertLessEqual(set(texts), known)

    def test_help_output_shows_every_text(self) -> None:
        for words, leaf in leaf_parsers(cli.build_parser()):
            with self.subTest(command=" ".join(words)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as caught:
                    cli.parse_argv([*words, "--help"])
                self.assertEqual(caught.exception.code, 0)
                shown = "".join(out.getvalue().split())
                for action in leaf._actions:
                    self.assertIn("".join(str(action.help).split()), shown)


class FakeModule:
    """Installs a handler module in sys.modules for one test."""

    def __init__(self, test: unittest.TestCase, name: str, **functions) -> None:
        module = types.ModuleType(name)
        for key, func in functions.items():
            setattr(module, key, func)
        previous = sys.modules.get(name)
        sys.modules[name] = module
        test.addCleanup(
            lambda: sys.modules.pop(name) if previous is None else sys.modules.update({name: previous})
        )


class MainTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = make_roots(self, spaced=True)
        self.env = {"HOME": self.r.home, "GAMEPORT_ROOT": self.r.root, "LANG": "en_US.UTF-8"}
        self.hosts: list = []

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            list(argv), environ=self.env, stdin=io.StringIO(stdin), stdout=out, stderr=err,
            host_factory=host_factory(created=self.hosts), cwd=self.r.base,
        )  # fmt: skip
        return code, out.getvalue(), err.getvalue()

    def init_root(self) -> None:
        with open(os.path.join(self.r.root, "layout.json"), "w") as handle:
            handle.write('{"layout": 1}\n')

    def envelope(self, stdout: str) -> dict:
        self.assertEqual(stdout.count("\n"), 1, "exactly one JSON object on stdout")
        env = json.loads(stdout)
        self.assertEqual(
            tuple(env), ("ok", "code", "name", "step", "message", "next_step", "choices", "log", "data")
        )
        return env

    def test_version(self) -> None:
        self.assertEqual(self.run_cli("--version"), (0, "gameport 0.1.0\n", ""))
        code, out, _ = self.run_cli("--json", "--version")
        self.assertEqual((code, self.envelope(out)["data"]), (0, {"version": "0.1.0"}))

    def test_help_exit_codes(self) -> None:
        code, out, _ = self.run_cli("help", "exit-codes")
        self.assertEqual(code, 0)
        self.assertEqual(out, errors.render_text())
        code, out, _ = self.run_cli("help", "exit-codes", "--markdown")
        self.assertEqual(out, errors.render_markdown())
        code, out, _ = self.run_cli("help", "exit-codes", "--json")
        self.assertEqual(len(self.envelope(out)["data"]["codes"]), len(errors.rows()))
        code, out, _ = self.run_cli("help")
        self.assertIn("<command>", out)
        self.assertFalse(os.listdir(self.r.root), "help touches no state")

    def test_usage_error_with_json_is_one_envelope(self) -> None:
        code, out, err = self.run_cli("--json", "game", "set", "demo", "a=1", "b=2")
        env = self.envelope(out)
        self.assertEqual((code, env["code"], env["name"], env["ok"]), (2, 2, "USAGE", False))
        self.assertEqual(env["next_step"]["command"], "gameport game set --help")
        self.assertEqual(err, "")
        code, out, err = self.run_cli("game", "set", "demo", "a=1", "b=2")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.rstrip().endswith("docs: README.md#exit-2"))

    def test_missing_handler_is_internal_with_a_clear_message(self) -> None:
        missing = "gameport.no_such_handler_module:run"
        with mock.patch.object(cli, "target_for", return_value=missing):
            code, out, _ = self.run_cli("--json", "inspect", "--", "/nonexistent")
        env = self.envelope(out)
        self.assertEqual((code, env["name"]), (1, "INTERNAL"))
        self.assertIn("not built yet", env["message"])
        self.assertEqual(env["data"]["handler"], missing)
        FakeModule(self, "gameport.doctor")
        code, out, _ = self.run_cli("--json", "doctor")
        self.assertIn("has no run()", self.envelope(out)["message"])

    def test_handler_result_becomes_the_envelope(self) -> None:
        seen = {}

        def run(ctx, args):
            seen.update(ctx=ctx, args=args)
            print("stray output")
            ctx.ui.info("progress")
            return {
                "message": "inspected",
                "verdict": "info",
                "next_step": {"text": "port it", "command": "gameport port"},
            }

        FakeModule(self, "gameport.inspect_cmd", run=run)
        self.init_root()
        code, out, err = self.run_cli("--json", "inspect", "--", "/games/x")
        env = self.envelope(out)
        self.assertEqual(
            (code, env["ok"], env["message"], env["data"]), (0, True, "inspected", {"verdict": "info"})
        )
        self.assertEqual(env["next_step"], {"text": "port it", "command": "gameport port", "url": None})
        self.assertIn("stray output", err)
        ctx = seen["ctx"]
        self.assertEqual(
            (ctx.root, ctx.home, ctx.json, ctx.interactive), (self.r.root, self.r.home, True, False)
        )
        self.assertIs(ctx.host, self.hosts[0])
        self.assertEqual(ctx.command, "inspect")
        self.assertEqual(seen["args"].path, ["/games/x"])
        self.assertTrue(env["log"].startswith(os.path.join(self.r.root, "logs", "cli")))
        with open(env["log"], encoding="utf-8") as handle:
            log = handle.read()
        self.assertIn("inspect; root", log)
        self.assertNotIn(self.r.home, log)

    def test_handler_errors_map_to_exit_codes(self) -> None:
        def needs_path(ctx, args):
            raise GameportError("NEEDS_PATH", "no path", choices=["/a"])

        FakeModule(
            self, "gameport.port_cmd", run=needs_path, resume=lambda ctx, args: {"resumed": args.resume}
        )
        code, out, _ = self.run_cli("--json", "port")
        env = self.envelope(out)
        self.assertEqual(
            (code, env["name"], env["choices"]), (21, "NEEDS_PATH", [{"value": "/a", "label": "/a"}])
        )
        code, out, _ = self.run_cli("--json", "port", "--resume", "demo")
        self.assertEqual((code, self.envelope(out)["data"]), (0, {"resumed": "demo"}))

    def test_unexpected_exceptions_are_internal_with_the_log(self) -> None:
        def broken(ctx, args):
            raise ValueError("kaput")

        FakeModule(self, "gameport.doctor", run=broken)
        self.init_root()
        code, out, _ = self.run_cli("--json", "doctor")
        env = self.envelope(out)
        self.assertEqual((code, env["name"]), (1, "INTERNAL"))
        self.assertIn("ValueError: kaput", env["message"])
        with open(env["log"], encoding="utf-8") as handle:
            self.assertIn("Traceback", handle.read())
        FakeModule(self, "gameport.uninstall", run=lambda ctx, args: ["not", "a", "dict"])
        self.assertEqual(self.run_cli("uninstall")[0], 1)

    def test_signals_in_handlers(self) -> None:
        def interrupted(ctx, args):
            raise KeyboardInterrupt

        def terminated(ctx, args):
            os.kill(os.getpid(), signal.SIGTERM)
            signal.pause()

        FakeModule(self, "gameport.doctor", run=interrupted)
        FakeModule(self, "gameport.selftest", run=terminated)
        self.assertEqual(self.run_cli("doctor")[0], 130)
        before = signal.getsignal(signal.SIGTERM)
        code, out, _ = self.run_cli("--json", "selftest")
        self.assertEqual((code, self.envelope(out)["name"]), (143, "TERMINATED"))
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_a_newer_layout_stops_everything_but_doctor(self) -> None:
        with open(os.path.join(self.r.root, "layout.json"), "w") as handle:
            handle.write('{"layout": 9}')
        FakeModule(self, "gameport.doctor", run=lambda ctx, args: {"checked": True})
        FakeModule(self, "gameport.game_cmd", list_=lambda ctx, args: {"games": []})
        self.assertEqual(self.run_cli("game", "list")[0], 90)
        self.assertEqual(self.run_cli("doctor")[0], 0)

    def test_dry_run_hosts_and_no_log_without_a_root(self) -> None:
        self.env["GAMEPORT_ROOT"] = os.path.join(self.r.base, "not-yet")
        FakeModule(self, "gameport.uninstall", run=lambda ctx, args: {"dry": ctx.host.dry_run})
        code, out, _ = self.run_cli("--json", "uninstall", "--dry-run")
        env = self.envelope(out)
        self.assertEqual((code, env["data"], env["log"]), (0, {"dry": True}, None))
        self.assertFalse(os.path.exists(os.path.join(self.r.base, "not-yet")))

    def test_an_unwritable_log_never_fails_the_command(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root ignores POSIX permissions")
        self.init_root()
        os.chmod(self.r.root, 0o500)
        self.addCleanup(os.chmod, self.r.root, 0o755)
        FakeModule(self, "gameport.game_cmd", list_=lambda ctx, args: {"games": []})
        code, out, _ = self.run_cli("--json", "game", "list")
        env = self.envelope(out)
        self.assertEqual((code, env["ok"], env["log"]), (0, True, None))

    def test_a_folder_that_is_not_a_gameport_root_is_refused_and_untouched(self) -> None:
        with open(os.path.join(self.r.root, "Game.exe"), "wb") as handle:
            handle.write(b"MZ")
        before = tree_snapshot(self.r.root)
        FakeModule(self, "gameport.game_cmd", list_=lambda ctx, args: {"games": []})
        FakeModule(self, "gameport.doctor", run=lambda ctx, args: {"checked": True})
        code, out, _ = self.run_cli("--json", "game", "list")
        env = self.envelope(out)
        self.assertEqual((code, env["name"], env["log"]), (45, "ROOT_UNSUITABLE", None))
        self.assertIn("Game.exe", " ".join(env["data"]["evidence"]))
        self.assertEqual(self.run_cli("doctor")[0], 0)
        self.assertEqual(tree_snapshot(self.r.root), before, "nothing was written into the folder")
        self.env["GAMEPORT_ROOT"] = self.r.home
        self.assertEqual(self.run_cli("game", "list")[0], 45)

    def test_logs_start_once_the_root_has_its_layout(self) -> None:
        def setup(ctx, args):
            ctx.log.info("before the layout")
            ctx.state.ensure_layout()
            ctx.log.info("after the layout")
            return {}

        FakeModule(self, "gameport.game_cmd", list_=lambda ctx, args: {"games": []})
        FakeModule(self, "gameport.setup_cmd", run=setup)
        code, out, _ = self.run_cli("--json", "game", "list")
        self.assertEqual((code, self.envelope(out)["log"]), (0, None))
        self.assertEqual(os.listdir(self.r.root), [])
        code, out, _ = self.run_cli("--json", "setup")
        log = self.envelope(out)["log"]
        self.assertTrue(log.startswith(os.path.join(self.r.root, "logs", "cli")))
        with open(log, encoding="utf-8") as handle:
            text = handle.read()
        for line in ("setup; root", "before the layout", "after the layout", "exit 0 OK"):
            self.assertIn(line, text)

    def test_values_json_cannot_encode_still_give_one_envelope(self) -> None:
        def missing(ctx, args):
            raise GameportError("NOT_FOUND", "no such game", data={"where": pathlib.PurePosixPath("/x")})

        FakeModule(self, "gameport.game_cmd", show=missing, list_=lambda ctx, args: {"ids": {"demo"}})
        code, out, _ = self.run_cli("--json", "game", "show", "demo")
        self.assertEqual((code, self.envelope(out)["data"]["where"]), (93, "/x"))
        code, out, _ = self.run_cli("--json", "game", "list")
        self.assertEqual((code, self.envelope(out)["data"]["ids"]), (0, "{'demo'}"))

    def test_human_success_output(self) -> None:
        FakeModule(self, "gameport.game_cmd", list_=lambda ctx, args: {"games": ["demo"], "count": 1})
        code, out, _ = self.run_cli("game", "list")
        self.assertEqual((code, out), (0, 'games: ["demo"]\ncount: 1\n'))


if __name__ == "__main__":
    unittest.main()


SHIM = os.path.join(errors.REPO_DIR, "bin", "gameport")


class ShimTest(unittest.TestCase):
    """bin/gameport: the Command Line Tools python3 lookup, exit 42, GAMEPORT_PYTHON and the test sysroot."""

    def setUp(self) -> None:
        self.r = make_roots(self)
        self.env = {"HOME": self.r.home, "PATH": "/usr/bin:/bin", "GAMEPORT_ROOT": self.r.root}

    def script(self, path: str, body: str) -> str:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(f"#!/bin/sh\n{body}\n")
        os.chmod(path, 0o755)
        return path

    def sysroot(self, xcode_select: str, python: bool = True) -> str:
        root = os.path.join(self.r.base, "sysroot")
        dev = "/Library/Developer/CommandLineTools"
        self.script(os.path.join(root, "usr", "bin", "xcode-select"), xcode_select.replace("DEV", dev))
        if python:
            self.script(os.path.join(root + dev, "usr", "bin", "python3"), f'exec "{sys.executable}" "$@"')
        return root

    def shim(
        self, *argv: str, env: dict | None = None, shell: str | None = None
    ) -> subprocess.CompletedProcess:
        command = [shell, SHIM] if shell else [SHIM]
        merged = {**self.env, **(env or {})}
        return subprocess.run([*command, *argv], env=merged, capture_output=True, text=True, timeout=60)

    def test_runs_the_cli_on_the_command_line_tools_python(self) -> None:
        result = self.shim("--version")
        self.assertEqual((result.returncode, result.stdout), (0, "gameport 0.1.0\n"))
        self.assertEqual(self.shim("--json", "--version", shell="/bin/sh").returncode, 0)
        if os.path.exists("/bin/dash"):
            self.assertEqual(self.shim("--version", shell="/bin/dash").stdout, "gameport 0.1.0\n")

    def test_missing_command_line_tools_exit_42(self) -> None:
        root = self.sysroot(
            "echo 'xcode-select: error: unable to get active developer directory' >&2; exit 2"
        )
        result = self.shim("--version", env={"GAMEPORT_TEST": "1", "GAMEPORT_TEST_SYSROOT": root})
        self.assertEqual(result.returncode, 42)
        self.assertIn("Command Line Tools are not installed", result.stderr)
        self.assertIn("run ./setup", result.stderr)

    def test_missing_or_old_python_exit_42(self) -> None:
        root = self.sysroot("echo DEV", python=False)
        result = self.shim("--version", env={"GAMEPORT_TEST": "1", "GAMEPORT_TEST_SYSROOT": root})
        self.assertEqual(result.returncode, 42)
        self.assertIn("was not found", result.stderr)
        old = self.script(os.path.join(self.r.base, "old", "python3"), "exit 1")
        result = self.shim("--version", env={"GAMEPORT_PYTHON": old})
        self.assertEqual(result.returncode, 42)
        self.assertIn("is not Python 3.9 or later", result.stderr)
        missing = self.shim("--version", env={"GAMEPORT_PYTHON": os.path.join(self.r.base, "nope")})
        self.assertEqual(missing.returncode, 42)

    def test_gameport_python_overrides(self) -> None:
        result = self.shim("--version", env={"GAMEPORT_PYTHON": sys.executable})
        self.assertEqual((result.returncode, result.stdout), (0, "gameport 0.1.0\n"))

    def test_sysroot_only_counts_with_gameport_test(self) -> None:
        broken = self.sysroot("exit 2")
        self.assertEqual(self.shim("--version", env={"GAMEPORT_TEST_SYSROOT": broken}).returncode, 0)
        self.assertEqual(
            self.shim("--version", env={"GAMEPORT_TEST": "0", "GAMEPORT_TEST_SYSROOT": broken}).returncode, 0
        )

    def test_sysroot_python_is_used(self) -> None:
        root = self.sysroot("echo DEV")
        result = self.shim("--version", env={"GAMEPORT_TEST": "1", "GAMEPORT_TEST_SYSROOT": root})
        self.assertEqual((result.returncode, result.stdout), (0, "gameport 0.1.0\n"))

    def test_a_symlinked_shim_finds_the_checkout(self) -> None:
        links = os.path.join(self.r.base, "my bin")
        os.makedirs(links)
        os.symlink(SHIM, os.path.join(links, "gameport"))
        os.symlink("gameport", os.path.join(links, "gp"))
        for name in ("gameport", "gp"):
            command = [os.path.join(links, name), "--version"]
            result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=60)
            self.assertEqual((result.returncode, result.stdout), (0, "gameport 0.1.0\n"), name)
