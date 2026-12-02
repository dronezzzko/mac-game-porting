"""Port's baseline (DESIGN.md sections 8.3 and 10.1): the game's main program, inspection's backend per
engine kind and a recipe's settings, applied to a new bottle and recorded as ledger baseline lines. A baseline
is not a change: it needs no verdict and `game undo` never reverts it."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from gameport import bottle, changes, ledger, settings, winerun
from gameport.errors import GameportError


def apply_baseline(
    ctx: Any,
    bottle_id: str,
    values: Mapping[str, Any] | None = None,
    *,
    auto_backend: Mapping[str, str] | None = None,
    exe: str | None = None,
    experimental: bool = False,
    reason: str = "port",
) -> dict[str, Any]:
    """What port (or a recipe) sets up: the main program, inspection's backend per engine kind and the
    recipe's settings, applied and recorded as baseline lines, which are never undone and need no verdict."""
    state = ctx.state
    with bottle.locked(state, bottle_id, command="game baseline"):
        record = bottle.load(state, bottle_id)
        bottle.require_ready(record)
        ledger.require_no_pending(state, bottle_id)
        winerun.ensure_idle(state, record)
        target = copy.deepcopy(record)
        if exe is not None:
            bottle.check_exe(exe)
            target["exe"] = exe
        if auto_backend is not None:
            target["auto_backend"] = settings.check_auto_backend(auto_backend)
        for key, raw in (values or {}).items():
            name, spec = settings.key_spec(key)
            value = settings.coerce(name, spec, raw)
            if spec.get("storage") == "engine" or (settings.experimental(spec, value) and not experimental):
                raise GameportError(
                    "USAGE", f"{name}={changes.display(value)} cannot be part of a baseline here"
                )
            target = settings.with_value(target, name, spec, value)
        detail = changes.reconcile(ctx, record, target)
        bottle.save(state, target)
        for field_name in ("exe", "auto_backend", "settings", "sync"):
            if record.get(field_name) != target.get(field_name):
                ledger.append_baseline(state, bottle_id, key=field_name, before=record.get(field_name),
                                       after=target.get(field_name), reason=reason)  # fmt: skip
    return {"bottle": bottle_id, "applied": detail, "settings": target.get("settings", {}),
            "auto_backend": target.get("auto_backend"), "exe": target.get("exe")}  # fmt: skip
