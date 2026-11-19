"""The gameport command line: argparse tree, dispatch table, context and exit codes (DESIGN 5.1-5.3)."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import os
import signal
import sys
import types
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Callable

from gameport import __version__, errors, steps
from gameport.errors import REPO_DIR, GameportError
from gameport.host import Host, test_sysroot
from gameport.log import CommandLog
from gameport.state import RootInfo, State, check_root_path, resolve_root
from gameport.ui import UI, detect_interactive

PROG = "gameport"
PYTHON_NAMES = {"list": "list_", "set": "set_", "import": "import_"}
ROOT_CHECK_EXEMPT = {("doctor",)}
PORT_RESUME = "gameport.port_cmd:resume"
UNBUILT = "This checkout does not have that command yet; update it, or use the commands in `gameport --help`."
METAVARS = {"assignment": "KEY=VALUE", "target": "NAME", "snapshot": "SNAPSHOT"}
GROUPS = {
    ("runtime",): "Wine runtimes",
    ("gptk",): "Apple's Game Porting Toolkit libraries",
    ("game",): "ported games",
    ("recipe",): "game recipes",
    ("store",): "store clients (Steam first, best effort)",
    ("store", "steam"): "the Steam client",
}
BACKENDS = "auto|d3dmetal|dxvk|wined3d|dxmt"

# The DESIGN 5.2 tree. Options: "--flag" (on/off), "--opt META", "--opt META*" (repeatable), "--opt N#"
# (whole number), "--opt a|b" (lower-case choices), "--opt a|b!" (required), "--opt [META]" (the value is
# optional), "--opt META>dest". Positionals: "name", "name?", "name*", "name+", "name:a|b" (choices) and
# "name?:a|b=default". A tuple holds mutually exclusive options. The last field names the value that takes
# the words after `--`.
LEAVES: list[tuple[str, str, tuple[Any, ...], str | None]] = [
    ("setup", "set up this Mac (./setup runs this as --stage1)",
     (("--dry-run", "--check"), "--repair", ("--gptk PATH", "--no-gptk"), "--accept-gptk-license",
      "--no-homebrew", "--keep-toolchain", "--skip-selftest", "--offline DIR", "--root DIR>setup_root",
      "--stage1"), None),
    ("doctor", "check this Mac and the gameport state", ("--deep", "--strict", "--game ID"), None),
    ("uninstall", "remove what gameport installed (games are kept)",
     ("--dry-run", "--delete-games", "--keep-downloads", "--remove-brew-formulae", "--confirm WORD*"), None),
    ("runtime list", "list pinned and installed runtimes", (), None),
    ("runtime install", "download and verify a pinned runtime", ("id",), None),
    ("runtime verify", "re-check an installed runtime", ("id?", "--deep", "--repair"), None),
    ("runtime use", "make a runtime the default, or one game's", ("id", "--game ID"), None),
    ("runtime rollback", "go back to the previous runtime", ("--game ID",), None),
    ("runtime remove", "remove an installed runtime", ("id", "--confirm ID*"), None),
    ("gptk find", "look for your GPTK image in the usual places (never a disk search)", (), None),
    ("gptk license", "show the GPTK licence", ("path?",), "path"),
    ("gptk import", "import Apple's libraries from your GPTK image",
     ("path?", "--accept-gptk-license", "--no-use"), "path"),
    ("gptk list", "list imported GPTK builds", (), None),
    ("gptk verify", "re-check an imported GPTK build", ("id?", "--repair"), None),
    ("gptk use", "make a GPTK build (or none) the default, or one game's", ("id", "--game ID"), None),
    ("gptk rollback", "go back to the previous GPTK build", ("--game ID",), None),
    ("gptk remove", "remove an imported GPTK build", ("id", "--confirm ID*"), None),
    ("selftest", "prove that an engine renders D3D11 and D3D12 and plays media",
     ("api?:d3d11|d3d12|media|all=all", "--engine ID", "--negative-control", "--keep-bottle",
      "--require-d3dmetal"), None),
    ("inspect", "inspect a game folder or installer (read-only)", ("--max-files N#", "path*"), "path"),
    ("port", "port a Windows game into its own bottle",
     ("--name TITLE", "--id ID", "--exe RELPATH", ("--folder", "--installer"), "--in-place", "--engine ID",
      f"--backend {BACKENDS}", "--silent", "--accept-installer-eula", "--recipe FILE", "--plan-only",
      "--yes", "--no-launch", "--allow-foreign-source", "--verify-copy", "--timeout S#", "--resume ID",
      "path*"), "path"),
    ("game list", "list ported games", (), None),
    ("game show", "show a game", ("id",), None),
    ("game settings", "list a game's settings", ("id",), None),
    ("game history", "list a game's recorded changes", ("id",), None),
    ("game logs", "show launch logs", ("id", "--path", "--last N#"), None),
    ("game launch", "start a game (game arguments go after --)",
     ("id", "--diagnose", "--test", "--timeout S#", "--from-launcher"), "game_args"),
    ("game stop", "quit a running game", ("id", "--force"), None),
    ("game set", "change exactly one setting", ("id", "assignment+", "--experimental"), None),
    ("game unset", "return one setting to its default", ("id", "key"), None),
    ("game undo", "undo the last change", ("id",), None),
    ("game fix", "list, apply or revert a reversible file fix",
     ("id", "action:list|apply|revert", "target?"), None),
    ("game deps", "list or add a Windows dependency",
     ("id", "action:list|add", "target?", "--accept-installer-eula"), None),
    ("game diagnose", "explain the last launch and propose one change", ("id", "--run latest|UTC"), None),
    ("game confirm", "record what you saw on screen", ("id", "--main-menu yes|no!"), None),
    ("game screenshot", "save a picture of the running game's window", ("id",), None),
    ("game recipe", "show or export the game's recipe", ("id", "--export [FILE]"), None),
    ("game launcher", "manage the Finder launcher",
     ("id", "action:create|verify|rebuild|remove", "--dir DIR"), None),
    ("game snapshot", "snapshot the bottle", ("id",), None),
    ("game restore", "restore a bottle snapshot", ("id", "snapshot"), None),
    ("game delete", "delete a game and its bottle", ("id", "--confirm ID*"), None),
    ("recipe validate", "check a recipe file against the schema and privacy rules", ("file",), None),
    ("store steam install", "install Steam in its own bottle", ("--silent", "--accept-installer-eula"), None),
    ("store steam start", "start Steam", (), None),
    ("store steam status", "report Steam's state", (), None),
    ("store steam stop", "stop Steam", (), None),
    ("store steam remove", "remove the Steam bottle", ("--confirm store-steam*",), None),
    ("help", "help topics: exit-codes", ("topic?:exit-codes", "--markdown"), None),
]  # fmt: skip


def handler_name(verb: str) -> str:
    """The function a verb dispatches to: list_, set_ and import_ avoid a Python keyword or builtin."""
    return PYTHON_NAMES.get(verb, verb.replace("-", "_"))


def dispatch_table() -> dict[tuple[str, ...], str]:
    """(command, subcommand ...) -> "module:function"; `port --resume ID` goes to PORT_RESUME instead."""
    modules = {"runtime": "runtime_cmd", "gptk": "gptk_cmd", "game": "game_cmd", "store": "store_steam"}
    fixed = {
        ("setup",): "gameport.setup_cmd:run",
        ("doctor",): "gameport.doctor:run",
        ("uninstall",): "gameport.uninstall:run",
        ("selftest",): "gameport.selftest:run",
        ("inspect",): "gameport.inspect_cmd:run",
        ("port",): "gameport.port_cmd:run",
        ("recipe", "validate"): "gameport.recipe:validate_cmd",
        ("help",): "gameport.cli:help_cmd",
    }
    table = {}
    for name, _, _, _ in LEAVES:
        key = tuple(name.split())
        table[key] = fixed.get(key) or f"gameport.{modules[key[0]]}:{handler_name(key[-1])}"
    return table


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _usage(message, self.prog)


def _usage(message: str, prog: str = PROG) -> GameportError:
    words = prog.split()[1:]
    text = f"{' '.join(words)}: {message}" if words else message
    return GameportError("USAGE", text, next_step={"command": f"{prog} --help"})


def _positive_int(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 1 or more")
    return int(text)


def _common(parser: argparse.ArgumentParser, *, top: bool = False, root: bool = True) -> None:
    """Global flags: accepted before the command and again after it (`inspect --json -- PATH`)."""
    unset = None if top else argparse.SUPPRESS
    if root:
        parser.add_argument("--root", metavar="DIR", default=unset, help="use DIR as the state root")
    flag = {"action": "store_true", "default": False if top else argparse.SUPPRESS}
    parser.add_argument("--json", help="print exactly one JSON object on stdout", **flag)
    parser.add_argument(
        "--non-interactive", help="never prompt; each needed answer becomes an exit code", **flag
    )
    talk = parser.add_mutually_exclusive_group()
    talk.add_argument("--verbose", help="more detail on stderr", **flag)
    talk.add_argument("--quiet", help="less progress on stderr", **flag)


def _add_spec(parser: Any, spec: str) -> None:
    if not spec.startswith("--"):
        text, _, default = spec.partition("=")
        name, _, choices = text.partition(":")
        kwargs: dict[str, Any] = {"nargs": name[-1]} if name[-1] in "?*+" else {}
        name = name.rstrip("?*+")
        kwargs.update(
            {"choices": choices.split("|")} if choices else {"metavar": METAVARS.get(name, name.upper())}
        )
        parser.add_argument(name, **kwargs, **({"default": default} if default else {}))
        return
    name, _, meta = spec.partition(" ")
    meta, _, dest = meta.partition(">")
    kwargs = {"dest": dest} if dest else {}
    if not meta:
        parser.add_argument(name, action="store_true", **kwargs)
        return
    for mark, extra in (
        ("!", {"required": True}),
        ("*", {"action": "append"}),
        ("#", {"type": _positive_int}),
    ):
        if meta.endswith(mark):
            meta = meta[: -len(mark)]
            kwargs.update(extra)
    if meta.startswith("["):
        meta = meta.strip("[]")
        kwargs.update(nargs="?", const="")
    is_choice = "|" in meta and meta == meta.lower()
    kwargs.update({"choices": meta.split("|")} if is_choice else {"metavar": meta})
    parser.add_argument(name, **kwargs)


def build_parser() -> argparse.ArgumentParser:
    """The whole command tree. Parse with parse_argv(), which also handles `--` and the cross-flag rules."""
    parser = _Parser(
        prog=PROG, description="Windows games on this Mac through Wine and D3DMetal.", allow_abbrev=False
    )
    _common(parser, top=True)
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    subs = {(): parser.add_subparsers(dest="command", metavar="<command>", parser_class=_Parser)}
    for name, text, specs, rest in LEAVES:
        key = tuple(name.split())
        for depth in range(1, len(key)):
            prefix = key[:depth]
            if prefix not in subs:
                about = GROUPS[prefix]
                group = subs[prefix[:-1]].add_parser(
                    prefix[-1], help=about, description=about, allow_abbrev=False
                )
                dest = "_".join(prefix) + "_verb"
                subs[prefix] = group.add_subparsers(dest=dest, metavar="<subcommand>", parser_class=_Parser)
                subs[prefix].required = True
        leaf = subs[key[:-1]].add_parser(key[-1], help=text, description=text, allow_abbrev=False)
        _common(leaf, root=key != ("setup",))
        for spec in specs:
            if isinstance(spec, tuple):
                exclusive = leaf.add_mutually_exclusive_group()
                for item in spec:
                    _add_spec(exclusive, item)
            else:
                _add_spec(leaf, spec)
        leaf.set_defaults(_leaf=key, _rest=rest, **({rest: []} if rest == "game_args" else {}))
    return parser


def _apply_rest(ns: argparse.Namespace, tail: list[str]) -> None:
    rest = getattr(ns, "_rest", None)
    if not tail:
        return
    if rest is None:
        raise _usage(f"unexpected arguments after --: {' '.join(tail)}")
    current = getattr(ns, rest, None)
    if isinstance(current, list):
        setattr(ns, rest, [*current, *tail])
    elif current is None and len(tail) == 1:
        setattr(ns, rest, tail[0])
    else:
        raise _usage("takes exactly one PATH")


def _validate(ns: argparse.Namespace) -> None:
    leaf = ns._leaf
    prog = " ".join((PROG, *leaf))
    if ns.verbose and ns.quiet:
        raise _usage("--verbose and --quiet cannot be combined", prog)
    if hasattr(ns, "confirm") and ns.confirm is None:
        ns.confirm = []
    if getattr(ns, "accept_installer_eula", False) and hasattr(ns, "silent") and not ns.silent:
        raise _usage("--accept-installer-eula only goes with --silent", prog)
    if leaf == ("game", "deps") and ns.accept_installer_eula and ns.action != "add":
        raise _usage("--accept-installer-eula only goes with add", prog)
    if leaf == ("game", "set"):
        key, sep, value = ns.assignment[0].partition("=")
        if len(ns.assignment) != 1:
            raise _usage("takes exactly one KEY=VALUE: change one setting at a time", prog)
        if not sep or not key.strip():
            raise _usage(f"expected KEY=VALUE, got {ns.assignment[0]!r}", prog)
        ns.key, ns.value = key.strip(), value
    if leaf in (("game", "fix"), ("game", "deps")) and (ns.action != "list") != (ns.target is not None):
        raise _usage(f"{ns.action} " + ("takes no name" if ns.action == "list" else "needs a name"), prog)
    if leaf == ("port",) and ns.resume and ns.path:
        raise _usage("--resume ID takes no PATH", prog)
    if leaf == ("help",) and ns.markdown and ns.topic is None:
        raise _usage("--markdown needs a topic: help exit-codes --markdown", prog)


def parse_argv(argv: Sequence[str]) -> argparse.Namespace:
    """Parse as the CLI does: the words after the first `--` are paths (for game launch, game arguments)."""
    argv = list(argv)
    head, tail = (argv[: argv.index("--")], argv[argv.index("--") + 1 :]) if "--" in argv else (argv, [])
    ns = build_parser().parse_args(head)
    if ns.command is None:
        if not ns.version or tail:
            raise _usage("unexpected arguments after --" if ns.version else "a command is required")
        return ns
    _apply_rest(ns, tail)
    _validate(ns)
    return ns


def target_for(ns: argparse.Namespace) -> str:
    if ns._leaf == ("port",) and getattr(ns, "resume", None):
        return PORT_RESUME
    return dispatch_table()[ns._leaf]


def load_handler(target: str) -> Callable[[Any, argparse.Namespace], Any]:
    """Import "module:function" at dispatch time; a missing module or function is INTERNAL (1)."""
    module_name, _, func_name = target.partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name != module_name:
            raise
        message = f"this command is not built yet: {target} is missing"
        raise GameportError("INTERNAL", message, next_step=UNBUILT, data={"handler": target}) from None
    func = getattr(module, func_name, None)
    if not callable(func):
        message = f"this command is not built yet: {module_name} has no {func_name}()"
        raise GameportError("INTERNAL", message, next_step=UNBUILT, data={"handler": target})
    return func


class Context:
    """What every handler(ctx, args) -> dict gets: the host seam, the root's state, the UI and the log."""

    def __init__(
        self,
        *,
        args: argparse.Namespace,
        host: Host,
        state: State,
        root_info: RootInfo,
        ui: UI,
        log: CommandLog,
        environ: Mapping[str, str],
        home: str,
        cwd: str | None,
    ) -> None:
        self.args = args
        self.command = " ".join(args._leaf)
        self.host = host
        self.state = state
        self.root = state.root
        self.root_info = root_info
        self.ui = ui
        self.log = log
        self.environ = dict(environ)
        self.home = home
        self.cwd = cwd or os.getcwd()
        self.repo = REPO_DIR
        self.json = ui.json_mode
        self.interactive = ui.interactive
        self.verbose = ui.verbose
        self.quiet = ui.quiet


def _default_host(**kwargs: Any) -> Host:
    return Host(sysroot=test_sysroot(kwargs.get("environ") or {}), **kwargs)


def make_context(
    args: argparse.Namespace,
    *,
    environ: Mapping[str, str],
    ui: UI,
    host_factory: Callable[..., Host] | None = None,
    cwd: str | None = None,
) -> Context:
    """Resolve the root (nothing is written), then build the guarded host and the lazy command log."""
    home = environ.get("HOME") or os.path.expanduser("~")
    info = resolve_root(getattr(args, "root", None) or getattr(args, "setup_root", None), dict(environ), home)
    dry_run = any(bool(getattr(args, flag, False)) for flag in ("dry_run", "check", "plan_only"))
    holder: dict[str, State] = {}
    host = (host_factory or _default_host)(
        root=info.path,
        provider=lambda: holder["state"].extra_allowed(),
        dry_run=dry_run,
        home=home,
        environ=environ,
    )
    if info.source == "default-link":
        host.allow(info.default_path, tree=False)
    state = holder["state"] = State(info.path, host, home=home)
    command = " ".join(args._leaf)
    log = CommandLog(host, info.path, command, home=home, echo=ui.debug if ui.verbose else None)
    host.logger = log
    log.info(f"gameport {__version__}: {command}; root {info.path} ({info.source})")
    return Context(
        args=args, host=host, state=state, root_info=info, ui=ui, log=log, environ=environ, home=home, cwd=cwd
    )


def help_cmd(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """gameport help [exit-codes [--markdown]], rendered from data/exit-codes.json."""
    if args.topic is None:
        ctx.ui.out(build_parser().format_help().rstrip("\n"))
        return {"topics": ["exit-codes"]}
    text = errors.render_markdown() if args.markdown else errors.render_text()
    ctx.ui.out(text.rstrip("\n"))
    return {"codes": errors.rows(), **({"markdown": text} if args.markdown else {})}


@contextlib.contextmanager
def _stdout_to(stream: Any) -> Iterator[None]:
    """In JSON mode a stray print() from a handler goes to stderr, so stdout keeps exactly one object."""
    saved = sys.stdout
    if stream is not None:
        sys.stdout = stream
    try:
        yield
    finally:
        sys.stdout = saved


def _harden(stream: Any) -> None:
    with contextlib.suppress(AttributeError, ValueError):
        stream.reconfigure(errors="backslashreplace")


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    stdin: Any = None,
    stdout: Any = None,
    stderr: Any = None,
    host_factory: Callable[..., Host] | None = None,
    cwd: str | None = None,
) -> int:
    """Run one command; return its exit code from data/exit-codes.json."""
    argv = list(sys.argv[1:] if argv is None else argv)
    environ = dict(os.environ if environ is None else environ)
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    _harden(stdout)
    _harden(stderr)
    streams = {"stdin": stdin, "stdout": stdout, "stderr": stderr, "repo": REPO_DIR, "cwd": cwd}
    before = argv[: argv.index("--")] if "--" in argv else argv
    ui = UI(json_mode="--json" in before, **streams)
    try:
        args = parse_argv(argv)
    except GameportError as err:
        ui.emit_error(err)
        return err.code
    interactive = detect_interactive(args.non_interactive, stdin, stdout)
    ui = UI(json_mode=args.json, interactive=interactive, verbose=args.verbose, quiet=args.quiet, **streams)
    if args.version:
        ui.emit_success(message=f"{PROG} {__version__}", data={"version": __version__})
        return 0
    ctx: Context | None = None
    try:
        with _stdout_to(stderr if ui.json_mode else None), steps.signals_raise((signal.SIGTERM,)):
            if args._leaf == ("help",):
                result = help_cmd(types.SimpleNamespace(ui=ui), args)
            else:
                ctx = make_context(args, environ=environ, ui=ui, host_factory=host_factory, cwd=cwd)
                if args._leaf not in ROOT_CHECK_EXEMPT:
                    check_root_path(ctx.root, ctx.home, ctx.repo)
                    ctx.state.check_layout()
                result = load_handler(target_for(args))(ctx, args)
        if not isinstance(result, (dict, type(None))):
            raise TypeError(f"the handler returned {type(result).__name__}, not a dict")
        data = dict(result or {})
        message, next_step = data.pop("message", None), data.pop("next_step", None)
        if ctx is not None:
            ctx.log.info("exit 0 OK")
        ui.emit_success(message=message, data=data, log=ctx.log.path if ctx else None, next_step=next_step)
        return 0
    except KeyboardInterrupt:
        return _fail(ui, ctx, GameportError("INTERRUPTED", "interrupted (Ctrl-C)"))
    except steps.Signalled:
        return _fail(ui, ctx, GameportError("TERMINATED", "terminated (SIGTERM)"))
    except GameportError as err:
        return _fail(ui, ctx, err)
    except Exception as exc:
        if ctx is not None:
            ctx.log.exception(exc)
        return _fail(ui, ctx, GameportError("INTERNAL", f"unexpected {type(exc).__name__}: {exc}"))
    finally:
        if ctx is not None:
            ctx.log.close()


def _fail(ui: UI, ctx: Context | None, err: GameportError) -> int:
    if ctx is not None:
        ctx.log.error(f"exit {err.code} {err.name}: {err.message}")
        for line in err.evidence:
            ctx.log.error(f"  {line}")
    ui.emit_error(err, log=ctx.log.path if ctx else None)
    return err.code
