"""The default engine for new games: `runtime use`, `gptk use` and their rollbacks (DESIGN 6.5).

The default lives in config.json ("default_engine"); every switch appends {scope, kind, from, to, at, seq} to
state/history.jsonl, the rollback source. Only an engine whose self-test passed may become the default
(DESIGN 6.4): an unproven one is self-tested first, and a failure is SELFTEST_FAILED (85). Existing games keep
their own engine pins; moving one game (`--game`) belongs to the bottle module.
"""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import engine, layout, pins
from gameport.errors import GameportError
from gameport.log import utc_iso

SCOPE = "default"
KINDS = ("runtime", "gptk")
PROVE_HANDLER = "gameport.selftest:prove_engine"
GAME_SWITCH_HANDLER = "gameport.bottle:switch_engine"
GAME_ROLLBACK_HANDLER = "gameport.game_cmd:rollback_engine"


def current(state: Any) -> str | None:
    value = state.config().get("default_engine")
    return value if isinstance(value, str) and value else None


def history(root: str) -> list[dict[str, Any]]:
    path = layout.history_jsonl(root)
    if not os.path.isfile(path):
        return []
    entries = []
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as exc:
            if index == len(lines) - 1:
                break
            raise GameportError(
                "STATE_INVALID", f"state/history.jsonl is damaged at line {index + 1}"
            ) from exc
        if isinstance(item, dict):
            entries.append(item)
    return entries


def _open_switches(entries: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Switches of this kind not yet rolled back: each rollback entry undoes the newest open switch."""
    stack: list[dict[str, Any]] = []
    for item in entries:
        if item.get("scope") != SCOPE or item.get("kind") != kind:
            continue
        if item.get("rollback_of") is not None:
            if stack:
                stack.pop()
        else:
            stack.append(item)
    return stack


def parts(eid: str | None) -> tuple[str | None, str | None]:
    if not eid:
        return None, None
    return layout.split_engine_id(eid)


def target(state: Any, kind: str, value: str | None, pins_doc: dict[str, Any] | None = None) -> str:
    """The engine id a switch of one part would make the default; the other part stays as it is now."""
    runtime_id, gptk_id = parts(current(state))
    if kind == "runtime":
        if value is None:
            raise ValueError("a runtime switch needs a runtime id")
        return layout.engine_id(value, gptk_id)
    return layout.engine_id(runtime_id or pins.default_runtime(pins_doc)["id"], value)


def _handler(target_name: str) -> Any:
    from gameport import cli

    return cli.load_handler(target_name)


def ensure_proven(ctx: Any, eid: str) -> dict[str, Any]:
    """The engine's record once a self-test has passed; runs `selftest all --engine <eid>` when needed."""
    record = engine.read_engine(ctx.state.root, eid)
    if record is None:
        raise GameportError("NOT_FOUND", f"there is no engine {eid}")
    if record.get("selftest", {}).get("status") == engine.PASS:
        return record
    report = _handler(PROVE_HANDLER)(ctx, eid)
    outcome = "pass" if isinstance(report, dict) and report.get("result") == "pass" else "fail"
    record = engine.mark_selftest(ctx.state, eid, outcome, details=report if isinstance(report, dict) else {})
    if outcome != "pass":
        raise GameportError(
            "SELFTEST_FAILED",
            f"the engine {eid} failed its self-test; it stays unproven and is not made the default",
            next_step={"command": f"gameport selftest all --engine {eid} --keep-bottle"},
            data={"engine": eid},
        )
    return record


def switch(ctx: Any, kind: str, eid: str, *, rollback_of: int | None = None) -> dict[str, Any]:
    """Make eid the default for new games: proven first, then config.json, then a history line."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    before = current(ctx.state)
    if before == eid and rollback_of is None:
        return {"default_engine": eid, "changed": False}
    ensure_proven(ctx, eid)
    ctx.state.update_config(default_engine=eid)
    entries = history(ctx.state.root)
    item = {"scope": SCOPE, "kind": kind, "from": before, "to": eid, "at": utc_iso(), "seq": len(entries) + 1}
    if rollback_of is not None:
        item["rollback_of"] = rollback_of
    ctx.host.append_text(layout.history_jsonl(ctx.state.root), json.dumps(item) + "\n")
    return {"default_engine": eid, "previous": before, "changed": True, "history": item}


def rollback(ctx: Any, kind: str) -> dict[str, Any]:
    """Re-apply the state before the newest open switch of this kind; NOTHING_TO_UNDO (96) without one."""
    open_switches = _open_switches(history(ctx.state.root), kind)
    if not open_switches or not open_switches[-1].get("from"):
        raise GameportError("NOTHING_TO_UNDO", f"there is no earlier default {kind} to go back to")
    last = open_switches[-1]
    old_runtime, old_gptk = parts(last["from"])
    eid = target(ctx.state, kind, old_runtime if kind == "runtime" else old_gptk)
    runtime_id, gptk_id = layout.split_engine_id(eid)
    engine.ensure_engine(ctx, runtime_id, gptk_id)
    result = switch(ctx, kind, eid, rollback_of=int(last.get("seq", 0)))
    result["undid"] = {"from": last.get("from"), "to": last.get("to"), "at": last.get("at")}
    return result


def switch_game(ctx: Any, game_id: str, eid: str) -> dict[str, Any]:
    """Move one game to eid: the bottle module snapshots the prefix, re-pins and records it (DESIGN 6.5)."""
    return dict(_handler(GAME_SWITCH_HANDLER)(ctx, game_id, eid))


def rollback_game(ctx: Any, game_id: str, kind: str) -> dict[str, Any]:
    return dict(_handler(GAME_ROLLBACK_HANDLER)(ctx, game_id, kind))
