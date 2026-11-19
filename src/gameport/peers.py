"""The functions of other gameport modules that the game commands call, looked up when they are first used:
the window list and the launcher binary (gameport.helpers), the D3DMetal proof capture (gameport.proof) and
the Windows dependencies (gameport.deps). A module that this checkout does not have yet gives INTERNAL (1)
"not built yet" through cli.load_handler, as for any command."""

from __future__ import annotations

from typing import Any

WINDOWS = "gameport.helpers:windows"
LAUNCHER_BINARY = "gameport.helpers:launcher_binary"
PROOF = "gameport.proof:capture"
LIST_DEPS = "gameport.deps:list_deps"
ADD_DEP = "gameport.deps:add_dep"


def _target(name: str) -> Any:
    from gameport import cli

    return cli.load_handler(name)


def windows(ctx: Any, bottle_id: str) -> list[dict[str, Any]]:
    """[{pid, visible, rect, class, title, image}] of the bottle's top-level windows (gp-winlist)."""
    return list(_target(WINDOWS)(ctx, bottle_id) or [])


def proof(ctx: Any, bottle_id: str, image_name: str, **options: Any) -> dict[str, Any]:
    """{pids, d3dmetal_images, adapter, vendor_id, signals, proven} for every process naming image_name;
    options (observed=, env=) go to proof.capture as they are."""
    return dict(_target(PROOF)(ctx, bottle_id, image_name, **options) or {})


def launcher_binary(ctx: Any) -> str:
    """The launcher binary built once from launcher/launcher.c, under the root's launcher cache."""
    return str(_target(LAUNCHER_BINARY)(ctx))


def list_deps(ctx: Any, game_id: str) -> dict[str, Any]:
    return dict(_target(LIST_DEPS)(ctx, game_id) or {})


def add_dep(ctx: Any, game_id: str, verb: str, **options: Any) -> dict[str, Any]:
    """options (accept_license=) go to deps.add_dep as they are."""
    return dict(_target(ADD_DEP)(ctx, game_id, verb, **options) or {})
