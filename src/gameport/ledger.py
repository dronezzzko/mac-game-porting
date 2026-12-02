"""A bottle's change ledger, bottles/<id>/ledger.jsonl (DESIGN.md section 11.3): every change with its before
and after values and its undo steps, written before the change is applied, then its verdict. Changes never
stack: a new one is refused (CONFLICT, 94) while an earlier one has no verdict, and undo takes the newest
change that is pending or kept (NOTHING_TO_UNDO, 96, when there is none). Baseline lines record what port set
up; they are never undone."""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import layout
from gameport.errors import GameportError
from gameport.log import utc_iso

PENDING, KEPT, UNDONE, FAILED = "pending", "kept", "undone", "failed"
VERDICTS = (KEPT, UNDONE, FAILED)
CHANGE, VERDICT, BASELINE = "change", "verdict", "baseline"


def path(state: Any, bottle_id: str) -> str:
    return layout.bottle_ledger(state.root, bottle_id)


def lines(state: Any, bottle_id: str) -> list[dict[str, Any]]:
    """Every line; a torn last line (a crash mid-write) is skipped, other damage is STATE_INVALID (90)."""
    file = path(state, bottle_id)
    if not os.path.exists(file):
        return []
    try:
        with open(file, encoding="utf-8") as handle:
            raw = handle.read().splitlines()
    except OSError as exc:
        raise GameportError("STATE_INVALID", f"the ledger of {bottle_id} is unreadable: {exc}") from exc
    found = []
    for index, line in enumerate(raw):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as exc:
            if index == len(raw) - 1:
                break
            raise GameportError(
                "STATE_INVALID", f"the ledger of {bottle_id} is damaged at line {index + 1}"
            ) from exc
        if isinstance(item, dict):
            found.append(item)
    return found


def changes(state: Any, bottle_id: str) -> list[dict[str, Any]]:
    """The changes, oldest first, each with its current "result" and its "verdicts"."""
    table: dict[int, dict[str, Any]] = {}
    for item in lines(state, bottle_id):
        if item.get("type") == CHANGE and isinstance(item.get("seq"), int):
            table[item["seq"]] = {**item, "result": PENDING, "verdicts": []}
        elif item.get("type") == VERDICT and item.get("change") in table and item.get("result") in VERDICTS:
            entry = table[item["change"]]
            entry["result"] = item["result"]
            verdict = {k: item.get(k) for k in ("at", "result", "evidence")}
            if isinstance(item.get("recipe_before"), dict):
                verdict["recipe_before"] = item["recipe_before"]
            entry["verdicts"].append(verdict)
    return [table[seq] for seq in sorted(table)]


def baselines(state: Any, bottle_id: str) -> list[dict[str, Any]]:
    return [item for item in lines(state, bottle_id) if item.get("type") == BASELINE]


def pending(state: Any, bottle_id: str) -> dict[str, Any] | None:
    found = [entry for entry in changes(state, bottle_id) if entry["result"] == PENDING]
    return found[-1] if found else None


def describe(entry: dict[str, Any]) -> str:
    after = entry.get("after")
    return f"change {entry['seq']} ({entry.get('key')}={'' if after is None else after})"


def require_no_pending(state: Any, bottle_id: str) -> None:
    entry = pending(state, bottle_id)
    if entry is None:
        return
    raise GameportError(
        "CONFLICT",
        f"{describe(entry)} has no verdict yet: keep it or undo it before the next change",
        next_step={
            "text": f"Keep it with `gameport game confirm {bottle_id} --main-menu yes` (or `no`), or "
            "`--keep` when it is not about the main menu; or revert it with "
            f"`gameport game undo {bottle_id}`.",
            "command": f"gameport game undo {bottle_id}",
        },
        evidence=[f"{describe(entry)} made at {entry.get('at')}"],
        data={"pending": {k: entry.get(k) for k in ("seq", "kind", "key", "before", "after", "at")}},
    )


def undoable(state: Any, bottle_id: str) -> dict[str, Any]:
    """The newest change that is pending or kept: what `game undo` reverts."""
    found = [entry for entry in changes(state, bottle_id) if entry["result"] in (PENDING, KEPT)]
    if not found:
        raise GameportError(
            "NOTHING_TO_UNDO",
            f"the bottle {bottle_id} has no change left to undo",
            next_step={"command": f"gameport game history {bottle_id}"},
        )
    return found[-1]


def rejected(state: Any, bottle_id: str) -> int:
    """How many changes were undone: after 5, the troubleshooting loop stops (DESIGN 11.3)."""
    return sum(1 for entry in changes(state, bottle_id) if entry["result"] == UNDONE)


def _next_seq(state: Any, bottle_id: str) -> int:
    numbers = [item["seq"] for item in lines(state, bottle_id) if isinstance(item.get("seq"), int)]
    return max(numbers, default=0) + 1


def _complete_part(file: str) -> bytes | None:
    """The ledger up to its last newline when a crash cut its last line short; None when it ends cleanly."""
    try:
        with open(file, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        return None
    if not data or data.endswith(b"\n"):
        return None
    return data[: data.rfind(b"\n") + 1]


def _append(state: Any, bottle_id: str, item: dict[str, Any]) -> dict[str, Any]:
    """One line at the end; a torn last line is dropped first, so it cannot swallow this one."""
    file = path(state, bottle_id)
    line = json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n"
    complete = _complete_part(file)
    if complete is None:
        state.host.append_text(file, line)
    else:
        state.host.write_bytes(file, complete + line.encode("utf-8"))
    return item


def append_change(
    state: Any,
    bottle_id: str,
    *,
    kind: str,
    key: str,
    before: Any,
    after: Any,
    undo: list[dict[str, Any]],
    reason: str | None = None,
) -> dict[str, Any]:
    """Record a change as pending, before it is applied; undo is the list of steps that reverts it."""
    if not undo or not all(isinstance(step, dict) and isinstance(step.get("op"), str) for step in undo):
        raise ValueError("a change needs undo steps, each a dict with an 'op'")
    item = {"type": CHANGE, "seq": _next_seq(state, bottle_id), "at": utc_iso(), "kind": kind, "key": key,
            "before": before, "after": after, "undo": undo, "reason": reason, "result": PENDING}  # fmt: skip
    return _append(state, bottle_id, item)


def append_verdict(
    state: Any,
    bottle_id: str,
    seq: int,
    result: str,
    evidence: str | None = None,
    recipe_before: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A change's verdict; a keep also records the recipe values it is about to rewrite (recipe_before), so
    an undo of that change can put them back."""
    if result not in VERDICTS:
        raise ValueError(f"a verdict is one of {VERDICTS}")
    item = {"type": VERDICT, "change": seq, "at": utc_iso(), "result": result, "evidence": evidence}
    if recipe_before is not None:
        item["recipe_before"] = recipe_before
    return _append(state, bottle_id, item)


def append_baseline(
    state: Any, bottle_id: str, *, key: str, before: Any, after: Any, reason: str
) -> dict[str, Any]:
    item = {"type": BASELINE, "seq": _next_seq(state, bottle_id), "at": utc_iso(), "key": key,
            "before": before, "after": after, "reason": reason}  # fmt: skip
    return _append(state, bottle_id, item)
