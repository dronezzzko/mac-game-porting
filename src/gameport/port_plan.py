"""The pieces of the plan `gameport port` shows before it changes anything (DESIGN 5.2, 5.4, 6.6, 7.4, 7.5,
8.3, 8.5): the path the user gave, read-only inspection and the verdict (before any bottle exists), the game's
id and folder, the engine and backend, and the space it needs. port_build puts them together; each raises the
error a real run would hit before its first change, so `--plan-only` and `--yes` agree."""

from __future__ import annotations

import os
import re
import shlex
import unicodedata
from typing import Any

from gameport import (
    defaults,
    download,
    filetree,
    gptk_find,
    inspect,
    inspect_cmd,
    inspect_gfx,
    layout,
    port_state,
    ui,
)
from gameport import engine as engines
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.selftest_run import BOTTLE_PREFIX, CACHE_OWNER
from gameport.state import valid_id
from gameport.store_steam_client import BOTTLE as STEAM_BOTTLE

RESERVED_IDS = (STEAM_BOTTLE,)
RESERVED_PREFIXES = (CACHE_OWNER, BOTTLE_PREFIX)
COPY_MARGIN = 2 * 1024**3
OTHER_VOLUME_FACTOR = 1.1
DEFAULT_TIMEOUT = 3600
RENDERERS = {
    "d3dmetal": "D3DMetal",
    "dxvk": "DXVK",
    "vkd3d": "vkd3d (Wine's Direct3D 12)",
    "wined3d": "wined3d (Wine's OpenGL renderer)",
}
SILENT_TYPES = ("inno", "nsis", "msi")
WINDOWS_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
PERSONAL_FOLDERS = ("Desktop", "Documents", "Downloads")


class Plan:
    """The record port_state keeps, plus what only this run needs: the inspection, the source tree, lines."""

    def __init__(self, record: dict[str, Any], report: dict[str, Any], tree: filetree.Tree | None) -> None:
        self.record = record
        self.report = report
        self.tree = tree
        self.warnings: list[str] = []
        self.space: dict[str, Any] = {}
        self.backend: dict[str, Any] = {}
        self.curated: str | None = None


def resolve(ctx: Any, args: Any) -> Any:
    try:
        return ui.resolve_game_path(
            ctx, args.path, allow_foreign=bool(args.allow_foreign_source), probe_contents=False
        )
    except GameportError as err:
        raise inspect_cmd._old_program(err) from None


def _options(ctx: Any) -> dict[str, Any]:
    return {"root": ctx.root, "home": ctx.home, "default_engine": defaults.current(ctx.state)}


def _kind_choice(ctx: Any, question: str, choices: list[dict[str, str]]) -> str:
    step = {
        "text": "Rerun with --installer when it installs the game, or --folder when it is the game itself."
    }
    return str(ctx.ui.choose(question, choices, next_step=step)["value"])


def inspect_source(ctx: Any, args: Any, resolved: Any) -> tuple[str, dict[str, Any]]:
    """("folder" | "exe" | "installer", the gameport.inspect/1 report) for what the user gave."""
    options = _options(ctx)
    if resolved.kind == "folder":
        if args.installer:
            raise GameportError("USAGE", "--installer needs the installer file, not a folder")
        report = inspect.inspect_folder(resolved.folder, preselected=args.exe, **options)
        report["input"] = resolved.input_json()
        return "folder", report
    path = os.path.join(resolved.folder, resolved.file)
    if args.installer or (resolved.kind == "msi" and not args.folder):
        found = inspect.detect_installer(path)
        report = inspect._installer_report(path, found, root=ctx.root)
        report["input"] = resolved.input_json()
        return "installer", report
    if args.folder:
        if resolved.folder_refused:
            raise GameportError(
                "PATH_FORBIDDEN", f"{redact(resolved.folder, ctx.home)}: {resolved.folder_refused}"
            )
        report = inspect.inspect_folder(resolved.folder, preselected=args.exe or resolved.exe, **options)
        report.update(kind="exe", input=resolved.input_json())
        return "exe", report
    report = inspect.inspect_resolved(resolved, choose=lambda q, c: _kind_choice(ctx, q, c), **options)
    if report["kind"] == "installer":
        return "installer", report
    if args.exe and args.exe != resolved.exe:
        report = inspect.inspect_folder(resolved.folder, preselected=args.exe, **options)
        report.update(kind="exe", input=resolved.input_json())
    return "exe", report


def pick_main(ctx: Any, report: dict[str, Any], *, command: str) -> dict[str, Any]:
    """An ambiguous main program: a terminal picks one, otherwise NEEDS_CHOICE (22) with every candidate."""
    choices = [
        {
            "value": c["relpath"],
            "label": f"{c['relpath']} (score {c['score']}: {'; '.join(c['reasons'][:3])})",
        }
        for c in report["candidates"][:10]
    ]
    first = shlex.quote(choices[0]["value"])
    step = {
        "text": "Pick the program that starts the game with --exe.",
        "command": command.replace("{exe}", first),
    }
    try:
        chosen = ctx.ui.choose(
            "Which program starts the game?",
            choices,
            message="several programs could be the game; pass the one that starts it with --exe",
            next_step=step,
        )["value"]
    except GameportError as err:
        err.data.setdefault("inspect", report)
        raise
    rebuilt = inspect.inspect_folder(report["folder"], preselected=chosen, **_options(ctx))
    rebuilt.update(kind=report["kind"], input=report["input"])
    return rebuilt


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:64].strip("-")


def windows_name(name: str, fallback: str) -> str:
    """A folder name Windows accepts (no <>:\"/\\|?*, no trailing dot or space), else the fallback."""
    cleaned = WINDOWS_BAD.sub("_", unicodedata.normalize("NFC", name)).rstrip(" .")
    return cleaned if cleaned and cleaned not in (".", "..") else fallback


def title_of(args: Any, kind: str, report: dict[str, Any], source_folder: str, file: str | None) -> str:
    if args.name and args.name.strip():
        return args.name.strip()
    gog = [g["name"] for g in (report.get("metadata") or {}).get("gog", []) if isinstance(g.get("name"), str)]
    if gog:
        return gog[0]
    if kind == "installer":
        product = ((report.get("installer_program") or {}).get("version") or {}).get("ProductName")
        stem = (
            re.sub(r"^(?i:setup)[_ -]*", "", os.path.splitext(file or "")[0])
            or os.path.splitext(file or "")[0]
        )
        return product.strip() if isinstance(product, str) and product.strip() else stem
    return os.path.basename(source_folder.rstrip("/")) or "game"


def reserved_id(game_id: str) -> bool:
    """The Steam bottle's id, and the self-test bottles' and shader-cache owner's `_selftest` prefix."""
    return game_id in RESERVED_IDS or game_id.startswith(RESERVED_PREFIXES)


def game_id_of(args: Any, title: str) -> str:
    """--id as given (USAGE when it is invalid or reserved), else the title's slug; a slug that is reserved
    gets a suffix, store-steam-2, so a game never takes the Steam bottle or a self-test's name."""
    if args.id:
        if not valid_id(args.id):
            raise GameportError(
                "USAGE",
                f"{args.id!r} is not a valid game id: use lower-case letters, digits, '.', '_', '+' or '-'",
            )
        if reserved_id(args.id):
            raise GameportError(
                "USAGE",
                f"{args.id!r} is reserved for gameport's own bottles (the Steam route and the self-tests); "
                "choose another --id",
                next_step={"text": f"Port it with another id, for example --id {args.id.lstrip('_')}-2."},
            )
        return str(args.id)
    found = slug(title) or "game"
    return f"{found}-2" if reserved_id(found) else found


def _main(report: dict[str, Any]) -> dict[str, Any] | None:
    main = next((c for c in report.get("candidates", []) if c["relpath"] == report.get("main_exe")), None)
    return None if main is None else {"machine": main.get("machine"), "bits": report.get("bitness")}


def none_backend(report: dict[str, Any], runtime: str | None) -> str:
    """What backend=auto means for this game on a <runtime>+none engine (DESIGN 8.3): dxvk, vkd3d, wined3d."""
    main = _main(report)
    if main is None:
        return "wined3d"
    probe = inspect_gfx.backend(
        main, report["graphics"]["sources"], layout.engine_id(runtime or "runtime", None)
    )
    if probe["recommended"] == "dxvk":
        return "dxvk"
    return "vkd3d" if probe["renderer"] == "vkd3d" else "wined3d"


def _no_default_engine(root: str) -> GameportError:
    """A port runs on the default engine unless --engine names one; setup chooses the default in its last
    step, so engines can be installed with none chosen yet (setup stopped at a hands-on step before it)."""
    installed = engines.engine_ids(root)
    if not installed:
        step = {"text": "Run ./setup; it installs the engine a port needs.", "command": "./setup"}
        return GameportError("NOT_FOUND", "no engine is installed yet", next_step=step)
    return GameportError(
        "NOT_FOUND",
        "no default engine is chosen yet: ./setup chooses one in its last step, once the GPTK step and the "
        "self-tests are done",
        next_step={
            "text": "Finish ./setup, or name one of the installed engines with --engine: "
            + ", ".join(installed)
            + ".",
            "command": "./setup",
        },
    )


def _no_gptk() -> GameportError:
    found = gptk_find.no_image()
    return GameportError(
        "NEEDS_GPTK_IMAGE",
        "--backend d3dmetal needs Apple's GPTK libraries, and none is imported",
        next_step={"command": "gameport gptk import <dmg>"},
        data=found.data,
    )


def engine_choice(ctx: Any, args: Any, kind: str, report: dict[str, Any]) -> dict[str, Any]:
    """The engine, backend setting, auto map and arch for the bottle; the installed game decides an
    installer's auto map and arch after it runs (port_cmd settles them)."""
    default = defaults.current(ctx.state)
    runtime, gptk = layout.split_engine_id(default) if default else (None, None)
    setting = args.backend or "auto"
    if setting == "dxmt":
        raise GameportError(
            "USAGE",
            "dxmt is experimental and is never part of a port: port with --backend auto, then try "
            "`gameport game set <id> backend=dxmt --experimental`",
        )
    picked = report.get("backend") or {}
    if setting == "d3dmetal":
        if gptk is None or runtime is None:
            raise _no_gptk()
        engine = layout.engine_id(runtime, gptk)
    elif setting in ("dxvk", "wined3d"):
        engine = layout.engine_id(runtime, None) if runtime else None
    else:
        engine = default if kind == "installer" else picked.get("engine") or default
    if args.engine:
        try:
            layout.split_engine_id(args.engine)
        except ValueError:
            raise GameportError(
                "USAGE", f"{args.engine!r} is not an engine id such as <runtime>+<gptk>"
            ) from None
        engine = args.engine
    if not engine:
        raise _no_default_engine(ctx.root)
    if not os.path.isfile(layout.engine_wine(ctx.root, engine)):
        raise GameportError(
            "NOT_FOUND",
            f"the engine {engine} is not installed",
            next_step={"command": "gameport runtime list"},
        )
    engine_gptk = layout.split_engine_id(engine)[1]
    if setting == "d3dmetal" and engine_gptk is None:
        raise GameportError("USAGE", f"--backend d3dmetal needs an engine with GPTK, not {engine}")
    if setting in ("dxvk", "wined3d") and engine_gptk is not None:
        raise GameportError(
            "USAGE", f"--backend {setting} runs only on a <runtime>+none engine, not {engine}"
        )
    auto = None if kind == "installer" else {"gptk": "d3dmetal", "none": none_backend(report, runtime)}
    kind_key = "gptk" if engine_gptk else "none"
    resolved = setting if setting != "auto" else (auto or {}).get(kind_key)
    provisional = "gptk-absent" if gptk is None and setting == "auto" and picked.get("provisional") else None
    return {
        "engine": engine,
        "arch": "i386" if report.get("bitness") == 32 else "x86_64",
        "setting": setting,
        "auto_backend": auto,
        "resolved": resolved,
        "renderer": RENDERERS.get(resolved or ""),
        "why": picked.get("why") if setting == "auto" else f"--backend {setting} was asked for",
        "gptk": "absent" if gptk is None else "imported",
        "provisional": provisional,
    }


def source_tree(ctx: Any, folder: str, *, allow_foreign: bool) -> tuple[filetree.Tree, list[str]]:
    """Every entry of the source (no hashes; links never followed) and its links that lead outside it, which
    are refused (NEEDS_OPT_IN, 24) unless --allow-foreign-source; they are then left out of a copy."""
    tree = filetree.snapshot(folder, hashes=False)
    outside = filetree.escaping_links(tree)
    if outside and not allow_foreign:
        raise GameportError(
            "NEEDS_OPT_IN",
            f"{len(outside)} link(s) in the game folder lead outside it",
            evidence=[redact(line, ctx.home) for line in outside[:10]],
            next_step="Rerun with --allow-foreign-source to leave those links out of the copy.",
            data={"links": outside[:50]},
        )
    return tree, outside


def counts(tree: filetree.Tree, skip: list[str] | tuple[str, ...] = ()) -> dict[str, int]:
    """files (regular files and links) and bytes, as the copy check compares them (DESIGN 7.4)."""
    left_out = {line.split(" -> ", 1)[0] for line in skip}
    items = [(rel, r) for rel, r in tree.items() if r.get("type") != "dir" and rel not in left_out]
    return {
        "files": len(items),
        "bytes": sum(int(r.get("size", 0)) for _, r in items if r.get("type") == "file"),
    }


def space(ctx: Any, mode: str, source: str, total: int, *, pending: bool = True) -> dict[str, Any]:
    """The DESIGN 7.4 pre-check: 2 GB of margin on the root's own volume, else the size plus 10 %; an
    installer also needs at least its own size again for what it installs. DISK_SPACE (44) when short.
    Nothing is needed in place, or once an earlier run has copied or installed the game."""
    probe = layout.bottles_dir(ctx.root)
    while not os.path.exists(probe):
        probe = os.path.dirname(probe)
    same = os.stat(source).st_dev == os.stat(probe).st_dev
    staged = COPY_MARGIN if same else int(total * OTHER_VOLUME_FACTOR)
    needs = {"in-place": 0, "copy": staged, "installer": staged + total + (0 if same else COPY_MARGIN)}
    needed = needs[mode] if pending else 0
    result = {"same_volume": same, "needed_bytes": needed, "free_bytes": ctx.host.free_bytes(probe)}
    if needed:
        what = (
            "installing the game into its bottle"
            if mode == "installer"
            else "copying the game into its bottle"
        )
        download.require_space(ctx.host, probe, needed, what)
    return result


def quarantine_note(ctx: Any, folder: str) -> str | None:
    """A plan note when game files carry quarantine (DESIGN 7.4); the listing is informational only."""
    try:
        found = filetree.quarantined(ctx.host, folder)
    except GameportError:
        return "the game folder's quarantine attributes could not be listed; they are kept as they are"
    if not found:
        return None
    return (
        f"{len(found)} item(s) in the game folder carry macOS quarantine; it is kept as it is, never stripped"
    )


def installer_part(args: Any, report: dict[str, Any], game_id: str) -> dict[str, Any]:
    """The installer's type, files and run mode; silent needs a known type (DESIGN 7.5 table)."""
    info = report["installer"]
    run = "silent" if args.silent else "window"
    if args.silent and info["type"] not in SILENT_TYPES:
        raise GameportError(
            "USAGE",
            "this installer's type is unknown, so it runs only in its own window: drop --silent",
            evidence=[f"{info['file']}: no Inno Setup, NSIS or Windows Installer marker"],
        )
    return {
        "type": info["type"],
        "label": info.get("label") or "unknown type",
        "file": info["file"],
        "parts": list(info.get("parts") or []),
        "run": run,
        "eula": {"via": "flag", "at": utc_iso()} if args.silent and args.accept_installer_eula else None,
        "state": None,
        "destination": port_state.windows_path(port_state.GAME_DRIVE, f"Games/{game_id}"),
    }
