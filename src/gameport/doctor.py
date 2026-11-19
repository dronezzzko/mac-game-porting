"""`gameport doctor` (DESIGN 5.6, R-HEALTH-01 to R-HEALTH-03): every check in dependency order, each with an
id, a status (ok, warn, fail or skip), a version, a source and a next step, and nothing changed on the Mac.

doctor exits with the code of the first failing check; with --strict the first warning that names an exit code
fails too. A warning that names no exit code (the repository path, a game on a provisional backend, CrossOver)
is information only, and so is the privacy check. --deep re-runs the recorded file-by-file checks (sha256 of
every runtime file, CrossOver's code signature); --game ID keeps the per-item checks to that game's engine,
bottle, launcher and recipe.
"""

from __future__ import annotations

import argparse
from typing import Any, Callable

from gameport import bottle, doctor_host, doctor_items, doctor_parts
from gameport.errors import GameportError
from gameport.system import make_check

MARKS = {"ok": "ok", "warn": "warn", "fail": "FAIL", "skip": "skip"}
GROUPS: tuple[tuple[str, Callable[[Any], list[dict[str, Any]]]], ...] = (
    ("host", doctor_host.host),
    ("root", doctor_host.root),
    ("tools", doctor_host.tools),
    ("homebrew", doctor_host.homebrew),
    ("runtime", doctor_parts.runtimes),
    ("gptk", doctor_parts.gptk_builds),
    ("engine", doctor_parts.engines),
    ("helpers", doctor_parts.helpers),
    ("bottles", doctor_items.bottles),
    ("launchers", doctor_items.launchers),
    ("games", doctor_items.games),
    ("crossover", doctor_items.crossover),
    ("privacy", doctor_host.privacy),
)


class Scope:
    """What the checks share: the context, the options and the results so far, by check id."""

    def __init__(self, ctx: Any, *, deep: bool = False, game: str | None = None) -> None:
        self.ctx, self.deep, self.game = ctx, deep, game
        self.results: dict[str, dict[str, Any]] = {}
        self.bottle: str | None = None
        self.engine: str | None = None
        if game:
            self.bottle = bottle.bottle_for_game(ctx.state, game)
            self.engine = bottle.load(ctx.state, self.bottle)["engine"]


def group_failure(group: str, err: GameportError) -> dict[str, Any]:
    return make_check(
        group, "fail", source="doctor", name=err.name, message=err.message, evidence=err.evidence
    )


def collect(ctx: Any, *, deep: bool = False, game: str | None = None) -> list[dict[str, Any]]:
    """Every check, in dependency order. A group that cannot run at all is one failing check of its own."""
    scope = Scope(ctx, deep=deep, game=game)
    found: list[dict[str, Any]] = []
    for group, func in GROUPS:
        try:
            items = func(scope)
        except GameportError as err:
            items = [group_failure(group, err)]
        for item in items:
            scope.results[item["id"]] = item
        found.extend(items)
    return found


def first_failure(checks: list[dict[str, Any]], *, strict: bool = False) -> dict[str, Any] | None:
    """The check doctor exits with: the first failure, or with strict the first failure or named warning."""
    for item in checks:
        if item["status"] == "fail" or (strict and item["status"] == "warn" and item.get("name")):
            return item
    return None


def counts(checks: list[dict[str, Any]]) -> dict[str, int]:
    return {status: sum(1 for item in checks if item["status"] == status) for status in MARKS}


def lines(checks: list[dict[str, Any]]) -> list[str]:
    """One line per check, plus the message and next step of each one that is not ok."""
    width = max((len(item["id"]) for item in checks), default=0)
    out = []
    for item in checks:
        version = f"  {item['version']}" if item.get("version") else ""
        out.append(f"{MARKS[item['status']]:<5} {item['id']:<{width}}{version}")
        if item["status"] != "ok" and item.get("message"):
            out.append(f"      {item['message']}")
            step = item.get("next_step") or {}
            if item["status"] in ("fail", "warn") and (step.get("command") or step.get("text")):
                out.append(f"      next: {step.get('command') or step.get('text')}")
    return out


def failure_error(check: dict[str, Any], data: dict[str, Any]) -> GameportError:
    return GameportError(
        check.get("name") or "INTERNAL",
        f"{check['id']}: {check.get('message') or 'the check failed'}",
        next_step=check.get("next_step"),
        evidence=check.get("evidence"),
        data={**data, "check": check},
    )


def run(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    checks = collect(ctx, deep=args.deep, game=args.game)
    for line in lines(checks):
        ctx.ui.out(line)
    total = counts(checks)
    failing = first_failure(checks, strict=args.strict)
    data = {
        "checks": checks,
        "summary": total,
        "first_failure": failing["id"] if failing else None,
        "strict": args.strict,
        "deep": args.deep,
        "game": args.game,
    }
    if failing is not None:
        raise failure_error(failing, data)
    warned = f", {total['warn']} warning(s)" if total["warn"] else ""
    return {**data, "message": f"doctor: {total['ok']} checks ok{warned}; nothing failed."}
