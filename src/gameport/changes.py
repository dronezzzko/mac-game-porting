"""Changes to a bottle, one at a time (DESIGN.md sections 9 and 11.3): `game set`, `unset`, `undo` and the
keep verdict, engine switches and rollbacks, snapshots and restores, and port's baseline. Each change goes
into the ledger with its undo steps before it is applied; the registry values and placed files are then
reconciled with what the bottle's settings mean on its engine. A change needs the bottle stopped (92) and no
change pending (94). An undo that restores a snapshot takes the saved games back with the whole prefix, so it
needs a typed confirmation (20). Port's baseline is in baseline.py."""

from __future__ import annotations

import contextlib
import os
import shlex
from collections.abc import Iterator, Mapping
from typing import Any, Callable

from gameport import bottle, effects, layout, ledger, placements, registry, settings, snapshots, winerun
from gameport.errors import GameportError
from gameport.log import redact

UndoHandler = Callable[[Any, str, dict, dict], None]
ENGINE_PARTS = ("runtime", "gptk")


def display(value: Any) -> str:
    if isinstance(value, list):
        return shlex.join(value) or "(no arguments)"
    return "(empty)" if value == "" else str(value)


def reconcile(ctx: Any, old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Bring the registry values and placed files from what `old` asked for to what `new` asks for. Safe to
    repeat: deleting an absent value and removing what is not placed are no-ops."""
    state = ctx.state
    old_eff = effects.effects(old, effects.engine_facts(state.root, old["engine"]))
    new_eff = effects.effects(new, effects.engine_facts(state.root, new["engine"]))
    if old.get("sync") != new.get("sync"):
        winerun.stop_server(state, old)
    files = placements.sync(state.host, state.root, new["id"], new_eff.files)
    deletes = [place for place in old_eff.reg if place not in new_eff.reg]
    writes = {place: item for place, item in new_eff.reg.items() if old_eff.reg.get(place) != item}
    counts = {"written": 0, "deleted": 0}
    if deletes or writes:
        counts = registry.apply(
            state.host, winerun.wine(state, new), winerun.env(state, new), writes, deletes
        )
        winerun.wait_idle(state, new)
    return {**files, **counts}


def _apply_change(ctx: Any, bottle_id: str, change: dict[str, Any], old: dict, new: dict) -> dict[str, Any]:
    """Apply a recorded change. On an error it is rolled back and marked failed; if even that fails, or on
    Ctrl-C, it stays pending, and `game undo` reconciles from its after-state."""
    try:
        detail = reconcile(ctx, old, new)
        bottle.save(ctx.state, new)
        return detail
    except Exception as exc:
        with contextlib.suppress(Exception):
            reconcile(ctx, new, old)
            ledger.append_verdict(
                ctx.state, bottle_id, change["seq"], ledger.FAILED, f"{type(exc).__name__}: {exc}"
            )
        raise


def _result(bottle_id: str, change: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "bottle": bottle_id,
        "change": change["seq"],
        "kind": change["kind"],
        "key": change["key"],
        "before": change["before"],
        "after": change["after"],
        "result": ledger.PENDING,
        "changed": True,
        **extra,
        "message": f"{change['key']} is now {display(change['after'])} (was {display(change['before'])}); "
        "launch the game to try it",
        "next_step": {
            "text": f"Launch the game, then keep the change with `gameport game confirm {bottle_id} "
            "--main-menu yes` (or `no`), or `--keep` when it is not about the main menu; or revert it with "
            f"`gameport game undo {bottle_id}`.",
            "command": f"gameport game launch {bottle_id}",
        },
    }


def _unchanged(bottle_id: str, key: str, value: Any) -> dict[str, Any]:
    return {"bottle": bottle_id, "key": key, "value": value, "changed": False,
            "message": f"{key} is already {display(value)}; nothing changed"}  # fmt: skip


def _engine_choice(state: Any, value: str) -> str:
    if value != "default":
        return value
    chosen = state.config().get("default_engine")
    if not isinstance(chosen, str) or not chosen:
        raise GameportError(
            "NOT_FOUND", "no default engine is set yet", next_step={"command": "gameport runtime list"}
        )
    return chosen


def _needs_experimental(key: str, spec: dict[str, Any], value: Any) -> GameportError:
    text = spec.get("warning") or spec.get("note") or "Read the setting's note first."
    data = {"key": key, **{name: spec.get(name) for name in ("status", "note", "warning")}}
    message = f"{key}={display(value)} is experimental and unconfirmed: it needs --experimental"
    return GameportError("USAGE", message, next_step={"text": text}, data=data)


def _record(
    state: Any, bottle_id: str, kind: str, key: str, before: Any, after: Any, undo: list, reason: Any
):
    return ledger.append_change(
        state, bottle_id, kind=kind, key=key, before=before, after=after, undo=undo, reason=reason
    )


def set_value(
    ctx: Any, bottle_id: str, key: str, raw: Any, *, experimental: bool = False, reason: str | None = None
) -> dict[str, Any]:
    """`game set ID KEY=VALUE`: one setting, recorded as a pending change with its undo step."""
    name, spec = settings.key_spec(key)
    value = settings.coerce(name, spec, raw)
    if spec.get("storage") == "engine":
        return switch_engine(ctx, bottle_id, _engine_choice(ctx.state, value), reason=reason)
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game set"):
        record = bottle.load(state, bottle_id)
        bottle.require_ready(record)
        before = settings.value(record, name, spec)
        if before == value:
            return _unchanged(bottle_id, name, value)
        if value != spec["default"]:
            reasons = effects.blockers(
                name, spec, value, record, effects.engine_facts(state.root, record["engine"])
            )
            if reasons:
                message = f"{name}={display(value)} is not available in this bottle: {reasons[0]}"
                raise GameportError(
                    "USAGE", message, evidence=reasons, data={"key": name, "reasons": reasons}
                )
            if settings.experimental(spec, value) and not experimental:
                raise _needs_experimental(name, spec, value)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, record)
        target = settings.with_value(record, name, spec, value)
        undo = [{"op": "setting", "key": name, "value": before}]
        change = _record(state, bottle_id, "setting", name, before, value, undo, reason)
        detail = _apply_change(ctx, bottle_id, change, record, target)
    return _result(bottle_id, change, scope=spec["scope"], status=spec["status"], applied=detail)


def unset(ctx: Any, bottle_id: str, key: str, *, reason: str | None = None) -> dict[str, Any]:
    """`game unset ID KEY`: the setting back to its default, as one recorded change."""
    name, spec = settings.key_spec(key)
    return set_value(ctx, bottle_id, name, spec["default"], reason=reason)


def _protected(state: Any, bottle_id: str) -> tuple[str, ...]:
    """The snapshot the next `game undo` would restore, which pruning must keep."""
    try:
        entry = ledger.undoable(state, bottle_id)
    except GameportError:
        return ()
    names = [step.get("snapshot") or step.get("name") for step in entry.get("undo", [])]
    return tuple(name for name in names if isinstance(name, str))


def switch_engine(ctx: Any, bottle_id: str, eid: str, *, reason: str | None = None) -> dict[str, Any]:
    """Move a bottle to another engine (DESIGN 6.5): refused while it runs (92), snapshot of prefix/ first,
    then the new pin; undo restores the snapshot when the runtime differs."""
    state = ctx.state
    bottle.require_engine(state, eid)
    with bottle.locked(state, bottle_id, command="engine switch"):
        record = bottle.load(state, bottle_id)
        bottle.require_ready(record)
        before = record["engine"]
        if before == eid:
            return _unchanged(bottle_id, "engine", eid)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, record)
        snap = snapshots.create(state, bottle_id, "pre-switch", record, protect=_protected(state, bottle_id))
        restore = layout.split_engine_id(before)[0] != layout.split_engine_id(eid)[0]
        undo = [{"op": "engine", "engine": before, "snapshot": snap, "restore": restore}]
        change = _record(state, bottle_id, "engine", "engine", before, eid, undo, reason)
        state.host.makedirs(os.path.dirname(layout.gst_registry(state.root, eid)))
        target = dict(record, engine=eid)
        detail = _apply_change(ctx, bottle_id, change, record, target)
    return _result(bottle_id, change, snapshot=snap, applied=detail)


def rollback_engine(ctx: Any, bottle_id: str, part: str) -> dict[str, Any]:
    """Back to the bottle's previous runtime or GPTK build: undo of that switch when it is the newest change
    (with undo_last's typed confirmation when it restores the snapshot), otherwise a new switch;
    NOTHING_TO_UNDO (96) when no earlier switch changed that part."""
    if part not in ENGINE_PARTS:
        raise ValueError(f"part must be one of {ENGINE_PARTS}")
    state = ctx.state
    index = ENGINE_PARTS.index(part)
    with bottle.locked(state, bottle_id, command="engine rollback"):
        record = bottle.load(state, bottle_id)
        for entry in reversed(ledger.changes(state, bottle_id)):
            if entry["kind"] != "engine" or entry["result"] not in (ledger.PENDING, ledger.KEPT):
                continue
            old, new = layout.split_engine_id(entry["before"]), layout.split_engine_id(entry["after"])
            if old[index] == new[index]:
                continue
            if ledger.undoable(state, bottle_id)["seq"] == entry["seq"]:
                return undo_last(ctx, bottle_id)
            current = list(layout.split_engine_id(record["engine"]))
            current[index] = old[index]
            eid = layout.engine_id(current[0], current[1])
            return switch_engine(ctx, bottle_id, eid, reason=f"rollback of change {entry['seq']}")
    raise GameportError(
        "NOTHING_TO_UNDO",
        f"the bottle {bottle_id} has no earlier {part} to go back to",
        next_step={"command": f"gameport game history {bottle_id}"},
    )


def _restore_snapshot(ctx: Any, bottle_id: str, record: dict[str, Any], name: str, keep: str) -> dict:
    state = ctx.state
    side = snapshots.restore(state, bottle_id, name, record, keep_current_as=keep)
    restored = dict(record)
    restored.update({key: side[key] for key in snapshots.RECORD_KEYS if key in side})
    bottle.save(state, restored)
    return restored


def _restores(step: dict[str, Any]) -> bool:
    """An undo step that puts the whole prefix back from a snapshot, saved games included."""
    if step.get("op") == "engine":
        return bool(step.get("restore") and step.get("snapshot"))
    return step.get("op") == "snapshot"


def _confirm_restore(
    ctx: Any, bottle_id: str, entry: dict[str, Any], confirm: list[str] | None
) -> str | None:
    """The name of the pre-undo snapshot that keeps the prefix an undo of `entry` replaces, once the bottle's
    id was typed at a terminal or is in `confirm` (NEEDS_CONFIRMATION, 20, otherwise); None when no undo step
    restores a snapshot, so nothing needs confirming."""
    state = ctx.state
    names = [step.get("snapshot") or step.get("name") for step in entry["undo"] if _restores(step)]
    if not names:
        return None
    if len(names) > 1:
        raise GameportError(
            "STATE_INVALID", f"the ledger of {bottle_id} has a change with {len(names)} snapshots to restore"
        )
    keep = snapshots.new_name(state.root, bottle_id, "pre-undo")
    question = (
        f"Undo {ledger.describe(entry)}? The bottle {bottle_id} goes back to the snapshot {names[0]}, taken "
        f"before that change at {entry.get('at')}: saved games and other progress since then roll back. The "
        f"bottle as it is now is kept as the snapshot {keep} (`gameport game restore {bottle_id} {keep}` "
        "brings it back)."
    )
    step = {
        "text": f"Run it in Terminal and type {bottle_id}, or type `--confirm {bottle_id}` yourself.",
        "command": f"gameport game undo {bottle_id} --confirm {bottle_id}",
    }
    shown = [redact(snapshots.folder(state.root, bottle_id, name), state.home) for name in (names[0], keep)]
    evidence = [f"restores {shown[0]}", f"keeps the bottle as it is now in {shown[1]}"]
    if not ctx.ui.confirm_word(bottle_id, question, confirmed=confirm, next_step=step, evidence=evidence):
        raise GameportError(
            "NEEDS_CONFIRMATION", f"{bottle_id} was not typed: nothing was undone", next_step=step
        )
    return keep


def _undo_step(
    ctx: Any, bottle_id: str, entry: dict, step: dict, handlers: Mapping[str, UndoHandler], keep: str | None
) -> None:
    """One undo step; `keep` names the pre-undo snapshot for a step that restores one (_confirm_restore)."""
    state = ctx.state
    record = bottle.load(state, bottle_id)
    op = step.get("op")
    if op == "setting":
        name, spec = settings.key_spec(step["key"])
        after = settings.with_value(record, name, spec, entry["after"])
        target = settings.with_value(record, name, spec, step["value"])
        reconcile(ctx, after, target)
        bottle.save(state, target)
    elif op == "engine" and _restores(step):
        restored = _restore_snapshot(ctx, bottle_id, record, step["snapshot"], keep)
        if restored.get("engine") != step["engine"]:
            bottle.save(state, dict(restored, engine=step["engine"]))
    elif op == "engine":
        reconcile(ctx, dict(record, engine=entry["after"]), dict(record, engine=step["engine"]))
        bottle.save(state, dict(record, engine=step["engine"]))
    elif op == "snapshot":
        _restore_snapshot(ctx, bottle_id, record, step["name"], keep)
    elif op in handlers:
        handlers[op](ctx, bottle_id, entry, step)
    else:
        raise GameportError(
            "STATE_INVALID", f"the ledger of {bottle_id} has an undo step gameport cannot run: {op}"
        )


def undo_last(
    ctx: Any,
    bottle_id: str,
    handlers: Mapping[str, UndoHandler] | None = None,
    *,
    confirm: list[str] | None = None,
) -> dict[str, Any]:
    """`game undo ID`: revert the newest pending or kept change (96 without one) and record it as undone.
    `handlers` runs undo steps of other modules' changes, such as {"fix": ...}. An undo that restores a
    snapshot takes the whole prefix back, saved games included: it needs the id typed at a terminal or in
    `confirm` (the --confirm values), and the prefix it replaces is kept as the pre-undo snapshot kept_as,
    which pruning never removes."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game undo"):
        record = bottle.load(state, bottle_id)
        entry = ledger.undoable(state, bottle_id)
        winerun.ensure_idle(state, record)
        keep = _confirm_restore(ctx, bottle_id, entry, confirm)
        for step in reversed(entry["undo"]):
            _undo_step(ctx, bottle_id, entry, step, handlers or {}, keep)
        evidence = None if keep is None else f"the bottle before the undo is kept as the snapshot {keep}"
        ledger.append_verdict(state, bottle_id, entry["seq"], ledger.UNDONE, evidence)
    summary = {k: entry.get(k) for k in ("seq", "kind", "key", "before", "after", "at", "verdicts")}
    message = f"undid {ledger.describe(entry)}: {entry['key']} is {display(entry['before'])} again"
    if keep is not None:
        message += (
            "; the whole bottle, saved games included, is back as it was before that change, and what it "
            f"held until now is kept as the snapshot {keep}"
        )
    return {
        "bottle": bottle_id,
        "undone": summary,
        "kept_as": keep,
        "message": message,
        "next_step": {"command": f"gameport game launch {bottle_id}"},
    }


def keep_pending(
    ctx: Any, bottle_id: str, evidence: str | None = None, recipe_before: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The keep verdict (`game confirm`): the pending change stays; None when nothing was pending. The
    verdict records recipe_before, the recipe values the keep rewrites, which an undo of it puts back."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game confirm"):
        bottle.load(state, bottle_id)
        entry = ledger.pending(state, bottle_id)
        if entry is None:
            return {"bottle": bottle_id, "kept": None, "message": "no change was waiting for a verdict"}
        ledger.append_verdict(state, bottle_id, entry["seq"], ledger.KEPT, evidence, recipe_before)
    kept = {k: entry.get(k) for k in ("seq", "kind", "key", "before", "after", "at")}
    return {"bottle": bottle_id, "kept": kept, "message": f"kept {ledger.describe(entry)}"}


@contextlib.contextmanager
def recorded(
    ctx: Any,
    bottle_id: str,
    *,
    kind: str,
    key: str,
    before: Any,
    after: Any,
    undo: list,
    reason: str | None = None,
) -> Iterator[dict[str, Any]]:
    """For changes other modules make (a file fix, a dependency): lock, refuse while the bottle runs (92) or
    while a change is pending (94), write the ledger entry, then run the caller's block. If the block fails,
    the change stays pending, so `game undo` runs its undo steps."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command=f"game {kind}"):
        record = bottle.load(state, bottle_id)
        bottle.require_ready(record)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, record)
        yield _record(state, bottle_id, kind, key, before, after, undo, reason)


def snapshot(ctx: Any, bottle_id: str, reason: str = "manual") -> dict[str, Any]:
    """`game snapshot ID`: an APFS clone of prefix/, which is not a change (no verdict needed)."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game snapshot"):
        record = bottle.load(state, bottle_id)
        winerun.ensure_idle(state, record)
        name = snapshots.create(state, bottle_id, reason, record, protect=_protected(state, bottle_id))
    return {"bottle": bottle_id, "snapshot": name, "snapshots": snapshots.names(state.root, bottle_id),
            "message": f"snapshot {name} taken"}  # fmt: skip


def restore(ctx: Any, bottle_id: str, name: str, *, reason: str | None = None) -> dict[str, Any]:
    """`game restore ID SNAPSHOT`: a recorded change; the prefix it replaces is kept as a pre-restore
    snapshot, which `game undo` brings back."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game restore"):
        record = bottle.load(state, bottle_id)
        if name not in snapshots.names(state.root, bottle_id):
            raise GameportError("NOT_FOUND", f"the bottle {bottle_id} has no snapshot {name}",
                                choices=snapshots.names(state.root, bottle_id))  # fmt: skip
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, record)
        keep = snapshots.new_name(state.root, bottle_id, "pre-restore")
        undo = [{"op": "snapshot", "name": keep}]
        change = _record(state, bottle_id, "restore", "snapshot", None, name, undo, reason)
        try:
            side = snapshots.restore(state, bottle_id, name, record, keep_current_as=keep)
        except Exception as exc:
            ledger.append_verdict(
                state, bottle_id, change["seq"], ledger.FAILED, f"{type(exc).__name__}: {exc}"
            )
            raise
        restored = dict(record)
        restored.update({key: side[key] for key in snapshots.RECORD_KEYS if key in side})
        bottle.save(state, restored)
    return _result(bottle_id, change, kept_as=keep)


def describe(ctx: Any, bottle_id: str) -> dict[str, Any]:
    """`game settings ID`: every setting with its value, default, allowed values, availability and status."""
    record = bottle.load(ctx.state, bottle_id)
    facts = effects.engine_facts(ctx.state.root, record["engine"])
    pending = ledger.pending(ctx.state, bottle_id)
    return {"bottle": bottle_id, "engine": record["engine"], "settings": effects.describe(record, facts),
            "backend": effects.effects(record, facts).launch.get("backend"),
            "pending": None if pending is None else ledger.describe(pending)}  # fmt: skip


def history(ctx: Any, bottle_id: str) -> dict[str, Any]:
    """`game history ID`: every change with its verdict, and port's baseline."""
    bottle.load(ctx.state, bottle_id)
    entries = ledger.changes(ctx.state, bottle_id)
    pending = ledger.pending(ctx.state, bottle_id)
    return {"bottle": bottle_id, "changes": entries, "baseline": ledger.baselines(ctx.state, bottle_id),
            "pending": None if pending is None else pending["seq"],
            "undone": ledger.rejected(ctx.state, bottle_id),
            "snapshots": snapshots.names(ctx.state.root, bottle_id)}  # fmt: skip
