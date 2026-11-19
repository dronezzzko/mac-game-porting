"""Registry values through Wine's own reg.exe, run as `wine reg add|delete|query` in a bottle (spike-142,
spike-156). Every add and delete passes /f: without it reg.exe asks on stdin before it overwrites or deletes.
reg.exe prints its messages on stdout and exits 1 on failure, also when a value to delete is absent."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from gameport.errors import GameportError

REG_SZ, REG_DWORD = "REG_SZ", "REG_DWORD"
TYPES = (REG_SZ, REG_DWORD)
ROOTS = ("HKCU\\", "HKLM\\")
TIMEOUT = 120.0
ABSENT_RC = 1


def _validate(key: str, name: str, kind: str = REG_SZ, data: str = "") -> None:
    texts = (key, name, kind, data)
    if not all(isinstance(text, str) and "\0" not in text for text in texts):
        raise ValueError("registry keys, names and data must be strings without NUL")
    if not key.startswith(ROOTS) or key.endswith("\\") or not name:
        raise ValueError(f"not a registry value gameport writes: {key!r} {name!r}")
    if kind not in TYPES or (kind == REG_DWORD and not data.isdigit()):
        raise ValueError(f"unsupported registry data {kind} {data!r}")


def add_argv(wine: str, key: str, name: str, kind: str, data: str) -> list[str]:
    _validate(key, name, kind, data)
    return [wine, "reg", "add", key, "/v", name, "/t", kind, "/d", data, "/f"]


def delete_argv(wine: str, key: str, name: str) -> list[str]:
    _validate(key, name)
    return [wine, "reg", "delete", key, "/v", name, "/f"]


def query_argv(wine: str, key: str, name: str) -> list[str]:
    _validate(key, name)
    return [wine, "reg", "query", key, "/v", name]


def _evidence(result: Any) -> list[str]:
    lines = [f"wine reg rc {result.rc}" + (" (timed out)" if result.timed_out else "")]
    return lines + result.stdout.strip().splitlines()[-4:] + result.stderr.strip().splitlines()[-4:]


def _failed(what: str, result: Any) -> GameportError:
    name = "TIMEOUT" if result.timed_out else "WINE_FAILED"
    return GameportError(name, f"wine reg could not {what}", evidence=_evidence(result))


def write(host: Any, wine: str, env: Mapping[str, str], key: str, name: str, kind: str, data: str) -> None:
    result = host.run(add_argv(wine, key, name, kind, data), env, timeout=TIMEOUT)
    if not result.ok:
        raise _failed(f"set {key}\\{name}", result)


def delete(host: Any, wine: str, env: Mapping[str, str], key: str, name: str) -> bool:
    """Remove one value; False when it was already absent, which a `reg query` with rc 1 confirms."""
    result = host.run(delete_argv(wine, key, name), env, timeout=TIMEOUT)
    if result.ok:
        return True
    if not result.timed_out:
        probe = host.run(query_argv(wine, key, name), env, timeout=TIMEOUT, mutates=False)
        if probe.rc == ABSENT_RC and not probe.timed_out:
            return False
    raise _failed(f"remove {key}\\{name}", result)


def apply(
    host: Any,
    wine: str,
    env: Mapping[str, str],
    writes: Mapping[tuple[str, str], tuple[str, str]],
    deletes: Iterable[tuple[str, str]],
) -> dict[str, int]:
    """Delete, then write, every value in a stable order; the caller waits for the wineserver afterwards."""
    deleted = sum(1 for key, name in sorted(deletes) if delete(host, wine, env, key, name))
    for (key, name), (kind, data) in sorted(writes.items()):
        write(host, wine, env, key, name, kind, data)
    return {"written": len(writes), "deleted": deleted}
