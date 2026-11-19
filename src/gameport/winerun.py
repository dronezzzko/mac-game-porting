"""Running Wine in a bottle (DESIGN.md sections 7.3 and 11.1): the exact environment of each call, the argv of
a Windows program, and the bottle's wineserver: the `-k0` busy probe (stores-27), `-w` to wait and `-k` to
stop. Every function takes the bottle record (bottle.load) so WINEMSYNC always follows its "sync" field."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from gameport import effects, layout, wineenv
from gameport.errors import GameportError
from gameport.host import MISSING_RC, NOT_EXECUTABLE_RC, RunResult

SERVER_TIMEOUT = 120.0
PROBE_TIMEOUT = 30.0


def wine(state: Any, record: dict[str, Any]) -> str:
    return layout.engine_wine(state.root, record["engine"])


def wineserver(state: Any, record: dict[str, Any]) -> str:
    return layout.engine_wineserver(state.root, record["engine"])


def env(
    state: Any,
    record: dict[str, Any],
    *,
    extra: Mapping[str, str] | None = None,
    game_env: Mapping[str, str] | None = None,
    winedebug: str | None = None,
    winetricks: bool = False,
    dotnet_wxe: bool = True,
) -> dict[str, str]:
    """The section 7.3 environment of one call in this bottle, with its bottle-wide settings."""
    facts = effects.engine_facts(state.root, record["engine"])
    return wineenv.build(
        state.host.environ,
        root=state.root,
        bottle_id=record["id"],
        engine_id=record["engine"],
        msync=record.get("sync") == "msync",
        bottle_env=effects.effects(record, facts).bottle_env,
        extra=extra,
        game_env=game_env,
        winedebug=winedebug,
        winetricks=winetricks,
        dotnet_wxe=dotnet_wxe,
        home=state.home,
    )


def program_command(
    state: Any,
    record: dict[str, Any],
    program: str,
    args: Sequence[str] = (),
    *,
    game: bool = False,
    winedebug: str | None = None,
    extra: Mapping[str, str] | None = None,
) -> tuple[list[str], dict[str, str]]:
    """argv and env to run a Windows program (a C:\\ path, or a path inside the bottle). game=True adds the
    launch settings, which only the game's own process gets (stores-21)."""
    argv = [wine(state, record), program, *args]
    if not game:
        return argv, env(state, record, extra=extra, winedebug=winedebug)
    eff = effects.effects(record, effects.engine_facts(state.root, record["engine"]))
    game_env = eff.game_env
    return argv, env(
        state, record, extra=extra, game_env=game_env, winedebug=winedebug, dotnet_wxe=eff.dotnet_wxe
    )


def run_program(
    state: Any,
    record: dict[str, Any],
    program: str,
    args: Sequence[str] = (),
    *,
    cwd: str | None = None,
    game: bool = False,
    winedebug: str | None = None,
    extra: Mapping[str, str] | None = None,
    timeout: float | None = None,
    check: bool | str = False,
) -> RunResult:
    """Run a Windows program in the bottle and wait for it (host.run). The caller holds the bottle's lock."""
    argv, environment = program_command(
        state, record, program, args, game=game, winedebug=winedebug, extra=extra
    )
    return state.host.run(argv, environment, cwd=cwd, timeout=timeout, check=check)


def launch_options(state: Any, record: dict[str, Any]) -> dict[str, Any]:
    """The launch.args and launch.workdir overrides and the resolved backend, for the launch module."""
    return dict(effects.effects(record, effects.engine_facts(state.root, record["engine"])).launch)


def engine_missing(record: dict[str, Any], result: RunResult) -> None:
    """NOT_FOUND (93) when a Wine binary of the bottle's engine is missing (rc 127) or not runnable (126)."""
    if result.rc in (MISSING_RC, NOT_EXECUTABLE_RC):
        raise GameportError(
            "NOT_FOUND",
            f"the engine {record['engine']} of the bottle {record['id']} is missing or damaged",
            evidence=result.evidence(),
            next_step={"command": "gameport runtime list"},
        )


def _server(
    state: Any, record: dict[str, Any], flag: str, timeout: float, *, mutates: bool = True
) -> RunResult:
    result = state.host.run(
        [wineserver(state, record), flag], env(state, record), timeout=timeout, mutates=mutates
    )
    if result.timed_out:
        raise GameportError(
            "TIMEOUT",
            f"wineserver {flag} for the bottle {record['id']} did not return within {int(timeout)} s",
            evidence=result.evidence(),
        )
    if not (state.host.dry_run and result.rc == MISSING_RC):
        engine_missing(record, result)
    return result


def wait_idle(state: Any, record: dict[str, Any], timeout: float = SERVER_TIMEOUT) -> None:
    """`wineserver -w`: wait until the bottle's server has exited, which also saves its registry."""
    _server(state, record, "-w", timeout)


def stop_server(state: Any, record: dict[str, Any], timeout: float = SERVER_TIMEOUT) -> RunResult:
    """`wineserver -k`: end every Wine process of the bottle (rc 1 when none was running)."""
    return _server(state, record, "-k", timeout)


def is_busy(state: Any, record: dict[str, Any]) -> bool:
    """`wineserver -k0` exits 0 only when a live wineserver holds this prefix's lock; it starts none."""
    return _server(state, record, "-k0", PROBE_TIMEOUT, mutates=False).rc == 0


def ensure_idle(state: Any, record: dict[str, Any]) -> None:
    """BOTTLE_BUSY (92) while the bottle's wineserver runs: every change waits for the game to quit."""
    if is_busy(state, record):
        kind = record.get("kind")
        stop = "gameport store steam stop" if kind == "store" else f"gameport game stop {record['id']}"
        raise GameportError(
            "BOTTLE_BUSY",
            f"the bottle {record['id']} is running: its wineserver is up",
            next_step={"command": stop},
            data={"bottle": record["id"]},
        )
