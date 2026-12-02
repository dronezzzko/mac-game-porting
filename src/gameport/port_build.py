"""Building the port plan from the user's path and options (DESIGN 5.2, 13.2 step 2) and saying it in plain
lines: source, copy or in-place or installer, size, bottle, engine, backend, verdict and every warning.
Nothing is written here; every refusal comes before the first change."""

from __future__ import annotations

import importlib
import os
import shlex
from typing import Any

from gameport import bottle as bottle_mod
from gameport import download, layout, port_plan, port_state, settings, verdict
from gameport.errors import REPO_DIR, GameportError
from gameport.log import redact, utc_iso
from gameport.port_plan import Plan

RECIPE_SCHEMA = "gameport.recipe/1"
VALUE_FLAGS = (
    ("--name", "name"), ("--id", "id"), ("--engine", "engine"), ("--backend", "backend"),
    ("--recipe", "recipe"), ("--timeout", "timeout"),
)  # fmt: skip
SWITCHES = (
    ("--folder", "folder"), ("--installer", "installer"), ("--in-place", "in_place"), ("--silent", "silent"),
    ("--allow-foreign-source", "allow_foreign_source"), ("--verify-copy", "verify_copy"),
    ("--no-launch", "no_launch"),
)  # fmt: skip


def rerun_command(args: Any, raw: str, *, exe: str | None = None, yes: bool = False) -> str:
    """The port command with the options the user gave, for a next step. It never carries a licence flag:
    the user types --accept-installer-eula themselves. `exe` is inserted as given (already quoted)."""
    words = ["gameport", "port"]
    for flag, name in VALUE_FLAGS:
        value = getattr(args, name, None)
        if value:
            words += [flag, shlex.quote(str(value))]
    words += [flag for flag, name in SWITCHES if getattr(args, name, False)]
    if exe or args.exe:
        words += ["--exe", exe or shlex.quote(args.exe)]
    if yes:
        words.append("--yes")
    return " ".join([*words, "--", shlex.quote(raw)])


def _windows_args(text: Any) -> list[str]:
    """A GOG play task's argument string, split the way Windows splits a command line (quotes group)."""
    if not isinstance(text, str):
        return []
    found: list[str] = []
    current: list[str] = []
    quoted = started = False
    for char in text:
        if char == '"':
            quoted, started = not quoted, True
        elif char in " \t" and not quoted:
            if started:
                found.append("".join(current))
            current, started = [], False
        else:
            current.append(char)
            started = True
    if started:
        found.append("".join(current))
    return found


def launch_args(report: dict[str, Any]) -> list[str]:
    """The arguments of GOG's primary play task for the main program (compat-34), else none."""
    for gog in (report.get("metadata") or {}).get("gog", []):
        for task in gog.get("tasks", []):
            if task.get("primary") and task.get("relpath") == report.get("main_exe"):
                return _windows_args(task.get("arguments"))
    return []


def recipe_parts(data: Any, shown: str) -> tuple[dict[str, Any], list[str] | None]:
    """A recipe's settings, DLL overrides and launch arguments as the port's baseline. Each value is checked
    against the settings schema before anything changes; a document that is not a recipe is 97."""
    if not isinstance(data, dict) or data.get("schema") != RECIPE_SCHEMA:
        raise GameportError("RECIPE_INVALID", f"{shown} is not a {RECIPE_SCHEMA} recipe")
    raw_settings = data.get("settings") or {}
    overrides = data.get("dll_overrides") or {}
    if not isinstance(raw_settings, dict) or not isinstance(overrides, dict):
        raise GameportError("RECIPE_INVALID", f"{shown}: settings and dll_overrides must be JSON objects")
    values: dict[str, Any] = {}
    pairs = [*raw_settings.items(), *((f"dll_overrides.{dll}", order) for dll, order in overrides.items())]
    for key, value in pairs:
        try:
            name, spec = settings.key_spec(key)
            coerced = settings.coerce(name, spec, value)
        except GameportError as err:
            raise GameportError("RECIPE_INVALID", f"{shown}: {err.message}") from None
        if spec.get("storage") == "engine" or settings.experimental(spec, coerced):
            raise GameportError("RECIPE_INVALID", f"{shown}: {name} cannot be set by a recipe at port time")
        if coerced != spec["default"]:
            values[name] = coerced
    launch = data.get("launch") or {}
    args = launch.get("args") if isinstance(launch, dict) else None
    if args is not None and not (isinstance(args, list) and all(isinstance(a, str) for a in args)):
        raise GameportError("RECIPE_INVALID", f"{shown}: launch.args must be a list of strings")
    return values, args


def recipe_file(ctx: Any, raw: str) -> tuple[dict[str, Any], list[str] | None]:
    """--recipe FILE (a typed, quoted or dragged path): the recipe module reads it and applies every recipe
    rule (DESIGN 10.1: size, schema, settings, paths, privacy; RECIPE_INVALID, 97), then recipe_parts()."""
    recipes = importlib.import_module("gameport.recipe")
    path, data = recipes.import_file(ctx, raw)
    return recipe_parts(data, redact(path, ctx.home))


def curated(folder: str, exe: str) -> tuple[str, dict[str, Any]] | None:
    """(path, document) of the curated recipe in <repo>/recipes/ that matches the game (DESIGN 10.1)."""
    recipes = importlib.import_module("gameport.recipe")
    found = recipes.find_curated(recipes.fingerprint(folder, exe))
    return (str(found[0]), found[1]) if found else None


def _baseline_source(ctx: Any, args: Any, kind: str, folder: str, exe: str | None) -> tuple:
    """(values, launch args or None, the curated recipe used or None): --recipe FILE wins; otherwise a
    matching curated recipe sets the baseline, as recipe.create_game merges it into the game's recipe."""
    if args.recipe:
        return (*recipe_file(ctx, args.recipe), None)
    found = curated(folder, exe) if kind != "installer" and exe else None
    if found is None:
        return {}, None, None
    shown = os.path.relpath(found[0], REPO_DIR)
    return (*recipe_parts(found[1], shown), shown)


def _conflict(ctx: Any, record: dict[str, Any]) -> dict[str, Any]:
    """The record to use: an earlier port of the same source resumes, with the engine its bottle runs on now
    (a later switch moves it); another game with this id is 94."""
    game_id = record["id"]
    earlier = port_state.load(ctx.state, game_id)
    if not port_state.live(ctx.state, game_id):
        return record
    if earlier is not None and port_state.same_port(earlier, record):
        current = bottle_mod.try_load(ctx.state, earlier.get("bottle") or game_id)
        if current is not None and current.get("engine"):
            earlier = {**earlier, "engine": current["engine"]}
        return earlier
    raise GameportError(
        "CONFLICT",
        f"a game with the id {game_id} already exists",
        next_step={
            "text": "Port this one under another id with --id, or use the existing game.",
            "command": f"gameport game show {game_id}",
        },
        data={"id": game_id},
    )


def _installer_bytes(record: dict[str, Any]) -> int:
    folder, info = record["source"]["folder"], record["installer"]
    return sum(os.path.getsize(os.path.join(folder, name)) for name in [info["file"], *info["parts"]])


def _folder(mode: str, source_folder: str, game_id: str) -> str:
    if mode == "installer":
        return f"Games/{game_id}"
    if mode == "in-place":
        return ""
    return "Games/" + port_plan.windows_name(os.path.basename(source_folder.rstrip("/")), game_id)


def _record(args: Any, resolved: Any, kind: str, report: dict[str, Any], choice: dict[str, Any]) -> dict:
    title = port_plan.title_of(args, kind, report, resolved.folder, resolved.file)
    game_id = port_plan.game_id_of(args, title)
    mode = "installer" if kind == "installer" else "in-place" if args.in_place else "copy"
    return {
        "schema": port_state.SCHEMA,
        "id": game_id,
        "title": title,
        "bottle": game_id,
        "kind": kind,
        "mode": mode,
        "source": {"path": resolved.resolved, "folder": resolved.folder, "file": resolved.file},
        "drive": port_state.IN_PLACE_DRIVE if mode == "in-place" else port_state.GAME_DRIVE,
        "folder": _folder(mode, resolved.folder, game_id),
        "exe": report.get("main_exe") if kind != "installer" else None,
        "exe_wanted": args.exe if kind == "installer" else None,
        "engine": choice["engine"],
        "engine_given": bool(args.engine),
        "arch": choice["arch"],
        "backend": choice["setting"],
        "auto_backend": choice["auto_backend"],
        "provisional": choice["provisional"],
        "settings": {},
        "args": launch_args(report),
        "installer": port_plan.installer_part(args, report, game_id) if kind == "installer" else None,
        "copy": None,
        "verify_copy": bool(args.verify_copy),
        "allow_foreign": bool(args.allow_foreign_source),
        "timeout": int(args.timeout or port_plan.DEFAULT_TIMEOUT),
        "created_at": utc_iso(),
    }


def build(ctx: Any, args: Any) -> Plan:
    resolved = port_plan.resolve(ctx, args)
    kind, report = port_plan.inspect_source(ctx, args, resolved)
    verdict.enforce(report)
    if kind != "installer" and report.get("ambiguous"):
        report = port_plan.pick_main(ctx, report, command=rerun_command(args, resolved.resolved, exe="{exe}"))
        verdict.enforce(report)
    if kind == "installer" and args.in_place:
        raise GameportError("USAGE", "--in-place is for a game folder; an installer installs into the bottle")
    if kind != "installer" and args.silent:
        raise GameportError("USAGE", "--silent is for installers; this is the game itself")
    if args.in_place and resolved.foreign:
        message = "a game inside another Wine prefix or Steam library is always copied: drop --in-place"
        raise GameportError("USAGE", message, evidence=[f"inside {redact(resolved.foreign, ctx.home)}"])
    choice = port_plan.engine_choice(ctx, args, kind, report)
    record = _record(args, resolved, kind, report, choice)
    values, recipe_args, shared = _baseline_source(ctx, args, kind, resolved.folder, record["exe"])
    record["settings"] = values
    if recipe_args is not None:
        record["args"] = recipe_args
    used = _conflict(ctx, record)
    plan = Plan(used, report, None)
    plan.backend = choice
    plan.curated = shared
    if used is not record and os.path.isfile(layout.game_recipe(ctx.state.root, used["id"])):
        plan.warnings.append(
            f"{used['title']} is already ported as {used['id']}: nothing is left to do, so the port changes "
            "nothing (--id <new-id> ports a second copy)"
        )
    elif used is not record:
        plan.warnings.append(f"an earlier port of this game as {used['id']} continues; its options are kept")
    if used["mode"] == "installer":
        total = _installer_bytes(used)
    else:
        allow = bool(args.allow_foreign_source)
        plan.tree, outside = port_plan.source_tree(ctx, resolved.folder, allow_foreign=allow)
        total = port_plan.counts(plan.tree, outside)["bytes"]
        how = (
            "in place, the game can follow this link out of its folder"
            if used["mode"] == "in-place"
            else "left out of the copy (it leads outside the game folder)"
        )
        plan.warnings += [f"{how}: {redact(x, ctx.home)}" for x in outside[:5]]
        note = port_plan.quarantine_note(ctx, resolved.folder)
        if note:
            plan.warnings.append(note)
    done = (used.get("copy") or {}).get("done") or (used.get("installer") or {}).get("state") == "done"
    plan.space = port_plan.space(ctx, used["mode"], resolved.folder, total, pending=not done)
    plan.space["source_bytes"] = total
    plan.warnings += _warnings(ctx, used, report)
    return plan


def _warnings(ctx: Any, record: dict[str, Any], report: dict[str, Any]) -> list[str]:
    found = []
    folder = record["source"]["folder"].rstrip("/")
    name = os.path.basename(folder)
    at_home = os.path.dirname(folder) == ctx.home.rstrip("/")
    if record["mode"] != "installer" and at_home and name in port_plan.PERSONAL_FOLDERS:
        found.append(f"this takes all of ~/{name}, not only the game: move the game into a folder of its own")
    if record["mode"] == "in-place":
        found.append("The game itself may write here; gameport will not")
    info = record.get("installer") or {}
    if info.get("run") == "silent" and not info.get("eula"):
        found.append(
            "--silent needs your acceptance of the installer's licence: --accept-installer-eula, "
            "or `accept` typed when the port runs in Terminal"
        )
    if report.get("bitness") == 32 and layout.split_engine_id(record["engine"])[1]:
        found.append("a 32-bit game on a GPTK engine: D3DMetal has no 32-bit DLLs (gptk-42)")
    for reason in report.get("verdict", {}).get("reasons", []):
        if reason["tier"] in ("online-broken", "per-title", "needs-store"):
            found.append(f"{reason['tier']}: {reason['text']}")
    for item in report.get("redists") or []:
        if item["action"] in ("never-run", "skip"):
            found.append(f"{item['label']} in the game folder is never run (DESIGN 7.5)")
    return found


def _backend_line(record: dict[str, Any], choice: dict[str, Any]) -> str:
    renderer = choice.get("renderer")
    if record["mode"] == "installer" and record["backend"] == "auto":
        return f"Backend: auto, decided from the installed game on {record['engine']}"
    if choice["gptk"] == "absent" and record["backend"] == "auto" and renderer:
        return f"Backend: D3DMetal is not available: GPTK is not imported. This game will use {renderer}."
    why = choice.get("why") or "as asked"
    return f"Backend: {record['backend']} -> {renderer or record['backend']} ({why})"


def lines(plan: Plan) -> list[str]:
    record, report = plan.record, plan.report
    src = record["source"]
    found = [f"Port {record['title']!r} as {record['id']}"]
    if record["mode"] == "installer":
        info = record["installer"]
        parts = f" with {len(info['parts'])} data part(s)" if info["parts"] else ""
        found.append(f"Source: the installer {src['file']} ({info['label']}{parts}) in {src['folder']}")
        silent = "silently (this skips its licence pages, so it needs your acceptance)"
        how = silent if info["run"] == "silent" else "in its own window"
        where = info["destination"] if info["type"] in ("inno", "nsis") else "the folder it chooses itself"
        found.append(f"Install: {how}, into {where} (the main program is decided afterwards)")
    else:
        counts = port_plan.counts(plan.tree or {})
        size = download.human_bytes(counts["bytes"])
        found.append(f"Source: {src['folder']} ({counts['files']} files, {size})")
        if record["mode"] == "copy":
            how = "an APFS clone" if plan.space.get("same_volume") else "a full copy from another volume"
            found.append(f"Copy: {how} into {port_state.windows_path(record['drive'], record['folder'])}")
        else:
            found.append(f"In place: drive G: maps to {src['folder']}")
        bits = "32" if report.get("bitness") == 32 else "64"
        found.append(f"Main program: {record['exe']} ({bits}-bit)")
    if plan.curated:
        found.append(f"Recipe: a recipe exists for this game ({plan.curated}); its settings are used")
    found.append(f"Bottle: {record['bottle']} on the engine {record['engine']}")
    found.append(_backend_line(record, plan.backend))
    judged = report.get("verdict") or {}
    reasons = judged.get("reasons") or [{"text": ""}]
    found.append(f"Verdict: {judged.get('tier')} - {reasons[0]['text']}")
    if plan.space.get("needed_bytes"):
        need, free = (download.human_bytes(plan.space[k]) for k in ("needed_bytes", "free_bytes"))
        found.append(f"Space: needs {need}, {free} free")
    found += [f"Warning: {line}" for line in plan.warnings]
    return found


def as_data(plan: Plan) -> dict[str, Any]:
    record = plan.record
    return {
        "id": record["id"],
        "title": record["title"],
        "source": {**record["source"], "kind": record["kind"]},
        "mode": record["mode"],
        "destination": port_state.windows_path(record["drive"], record["folder"]),
        "installer": record["installer"],
        "bottle": record["bottle"],
        "engine": record["engine"],
        "backend": {
            k: plan.backend.get(k) for k in ("setting", "resolved", "renderer", "why", "auto_backend")
        },
        "gptk": plan.backend.get("gptk"),
        "provisional": record["provisional"],
        "main_exe": record["exe"],
        "curated": plan.curated,
        "verdict": plan.report.get("verdict"),
        "space": plan.space,
        "warnings": plan.warnings,
        "lines": lines(plan),
        "input": plan.report.get("input"),
    }
