"""`gameport inspect [--max-files N] -- PATH` (DESIGN 5.2, 8): a read-only look at a game folder or
installer. JSON mode returns the gameport.inspect/1 report as the envelope's data; a person gets a
five-line summary. A game that cannot run here exits 35, 38 or 34 before anything else happens, and an
ambiguous main program asks at a terminal or exits 22 with the candidates as choices.
"""

from __future__ import annotations

import os
import shlex
from typing import Any

from gameport import engine as engines
from gameport import inspect, pe, rules, ui, verdict
from gameport.errors import GameportError
from gameport.inspect_walk import open_read_only
from gameport.log import redact

UNSUPPORTED_FORMATS = {
    "ne": "a 16-bit Windows program",
    "dos": "a DOS program",
    "le": "a VxD or OS/2 program",
    "lx": "an OS/2 program",
}
SETUP_FIRST = {"text": "Run ./setup first; it installs the engine a port needs.", "command": "./setup"}


def _old_program(err: GameportError) -> GameportError:
    """paths reports a lone .exe without a PE header as 34 and any other file as 31; a 16-bit or DOS program
    is 38 instead, whatever its name (GAME.COM)."""
    path = (err.data.get("input") or {}).get("resolved")
    if err.name not in ("NO_WINDOWS_GAME", "PATH_UNSUPPORTED") or not path or not os.path.isfile(path):
        return err
    try:
        with open_read_only(path) as handle:
            kind = pe.classify(pe.Reader(handle))
    except (OSError, pe.PEError):
        return err
    if kind not in UNSUPPORTED_FORMATS:
        return err
    name = os.path.basename(path)
    return GameportError(
        "GAME_UNSUPPORTED",
        f"this game cannot run here: {name} is {UNSUPPORTED_FORMATS[kind]}",
        evidence=[f"{name}: {kind.upper()} executable"],
        data=dict(err.data),
    )


def _choose(ctx: Any, question: str, choices: list[dict[str, str]]) -> str:
    return str(ctx.ui.choose(question, choices)["value"])


def _pick_main(ctx: Any, report: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    """An ambiguous ranking: a terminal picks one (the report is rebuilt around it); otherwise 22."""
    choices = [
        {
            "value": c["relpath"],
            "label": f"{c['relpath']} (score {c['score']}: {'; '.join(c['reasons'][:3])})",
        }
        for c in report["candidates"][:10]
    ]
    margin = rules.data_file("main-exe.json").get("margin", 15)
    message = f"several programs could be the game (the best leads by less than {margin} points)"
    try:
        chosen = ctx.ui.choose("Which program starts the game?", choices, message=message)["value"]
    except GameportError as err:
        err.data.setdefault("inspect", report)
        raise
    rebuilt = inspect.inspect_folder(report["folder"], preselected=chosen, **options)
    rebuilt.update(kind=report["kind"], input=report["input"])
    return rebuilt


def summary(report: dict[str, Any], home: str | None) -> list[str]:
    """Five lines: what was inspected, the main program, engine and graphics, the verdict, the backend."""
    limits = report.get("limits") or {}
    where = redact(report.get("folder") or "", home)
    truncated = ", truncated" if limits.get("truncated") else ""
    lines = [
        f"Inspected {where} as {'an' if report['kind'] == 'installer' else 'a'} {report['kind']} "
        f"({limits.get('files_scanned', 0)} entries{truncated})."
    ]
    if report["kind"] == "installer":
        installer = report["installer"]
        parts = f" with {len(installer['parts'])} data part(s)" if installer["parts"] else ""
        lines.append(f"Installer: {installer['file']} ({installer['label'] or 'unknown type'}{parts}).")
    else:
        main = next((c for c in report["candidates"] if c["relpath"] == report["main_exe"]), None)
        detail = f" ({main['machine']}, {main['pe']}, {main['subsystem']})" if main else ""
        lines.append(f"Main program: {report['main_exe'] or 'not decided'}{detail}.")
    engines = (
        ", ".join(
            " ".join(x for x in (e["name"], e.get("variant"), e.get("version")) if x)
            for e in report["engine"]
        )
        or "not recognised"
    )
    apis = ", ".join(report["graphics"]["apis"]) or "none found"
    lines.append(f"Engine: {engines}; graphics: {apis}.")
    first = report["verdict"]["reasons"][0]["text"] if report["verdict"]["reasons"] else ""
    lines.append(f"Verdict: {report['verdict']['tier']} - {first}.")
    backend = report["backend"]
    if backend["recommended"]:
        engine = f" on {backend['engine']}" if backend["engine"] else ""
        renderer = backend.get("renderer") or ""
        shown = f", rendering with {renderer}" if renderer.lower() != backend["recommended"].lower() else ""
        lines.append(f"Backend: {backend['recommended']}{engine}{shown} ({backend['why']}).")
    else:
        lines.append(f"Backend: {backend['why']}.")
    return lines


def run(ctx: Any, args: Any) -> dict[str, Any]:
    """The `inspect` handler: resolve the path (DESIGN 5.4), inspect, enforce the verdict, summarise."""
    try:
        resolved = ui.resolve_game_path(ctx, args.path, probe_contents=False)
    except GameportError as err:
        raise _old_program(err) from None
    options = {"max_files": args.max_files, "default_engine": ctx.state.config().get("default_engine")}
    common = {"root": ctx.root, "home": ctx.home}
    report = inspect.inspect_resolved(resolved, choose=lambda q, c: _choose(ctx, q, c), **common, **options)
    verdict.enforce(report)
    if report.get("ambiguous"):
        report = _pick_main(ctx, report, {**common, **options})
        verdict.enforce(report)
    for line in summary(report, ctx.home):
        ctx.ui.out(line)
    if report["verdict"]["tier"] == "blocked":
        return report
    if not engines.engine_ids(ctx.root):
        report["next_step"] = dict(SETUP_FIRST)
    else:
        path = report["input"]["resolved"]
        report["next_step"] = {
            "text": "Port it into its own bottle.",
            "command": f"gameport port -- {shlex.quote(path)}",
        }
    return report
