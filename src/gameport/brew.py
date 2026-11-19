"""Homebrew (DESIGN.md 3.1, 4.4, 4.5): adopt /opt/homebrew/bin/brew, install the homebrew/core formulae
gameport needs (winetricks, D16), pin the ones gameport installed so their versions stay fixed (plat-09), and
remove only those, only when no other installed formula uses them. Uninstall takes gameport's pin off again
even when the formula stays, because `brew upgrade` skips a pinned formula and `brew uninstall` refuses one
(build-125).

Every brew call gets HOMEBREW_NO_AUTO_UPDATE=1, HOMEBREW_NO_INSTALL_UPGRADE=1 and HOMEBREW_NO_ANALYTICS=1
(plat-08, plat-54, judge-18), and HOMEBREW_NO_AUTOREMOVE=1: without it `brew uninstall` also removes every
unused dependency on the Mac, not only those of the formula gameport removes (build-108); the formulae an
install pulled in are removed by their own manifest entries instead. A formula installed before gameport is
recorded as preexisting and is never pinned, unpinned or removed. The functions that change things are for
apply steps, not dry runs.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from typing import Any

from gameport.errors import GameportError
from gameport.system import make_check, stage0_installed

BREW = "/opt/homebrew/bin/brew"  # plat-12: the package installs to /opt/homebrew
PREFIX = "/opt/homebrew"
CORE_TAP = "homebrew/core"  # plat-09
FORMULAE = ("winetricks",)  # DESIGN.md 3.1, D16
BREW_ENV = {
    "HOMEBREW_NO_AUTO_UPDATE": "1",
    "HOMEBREW_NO_INSTALL_UPGRADE": "1",
    "HOMEBREW_NO_ANALYTICS": "1",
    "HOMEBREW_NO_AUTOREMOVE": "1",
}
QUERY_TIMEOUT = 300
CHANGE_TIMEOUT = 3600


def brew_env(host: Any) -> dict[str, str]:
    """The system environment plus BREW_ENV: no auto-update, no upgrade on install, no analytics, no
    autoremove."""
    return host.system_env(BREW_ENV)


def _brew(host: Any, *args: str, change: bool = False) -> Any:
    timeout = CHANGE_TIMEOUT if change else QUERY_TIMEOUT
    return host.run([BREW, *args], brew_env(host), timeout=timeout, mutates=change)


def present(host: Any) -> bool:
    return os.access(host.sysroot + BREW, os.X_OK)


def _failed(message: str, result: Any = None, step: str | None = None) -> GameportError:
    return GameportError(
        "HOMEBREW_FAILED", message, next_step=step, evidence=result.evidence() if result else None
    )


def _require_brew(host: Any) -> None:
    if not present(host):
        raise _failed("Homebrew is not installed at /opt/homebrew", step="Run ./setup to install Homebrew.")


def detect(host: Any, *, opted_out: bool = False) -> dict[str, Any]:
    """homebrew: brew at /opt/homebrew and its version. Missing is a skip after --no-homebrew, else a fail."""
    if not present(host):
        if opted_out:
            return make_check("homebrew", "skip", source=BREW, message="not used (--no-homebrew)")
        message = "Homebrew is not installed at /opt/homebrew"
        step = "Run ./setup to install it, or set gameport up with --no-homebrew (then without winetricks)."
        return make_check(
            "homebrew", "fail", source=BREW, name="HOMEBREW_FAILED", message=message, next_step=step
        )
    result = _brew(host, "--version")
    match = re.match(r"Homebrew (\S+)", result.stdout)
    if not result.ok or not match:
        message = f"{BREW} does not run (brew --version rc {result.rc})"
        evidence = result.evidence()
        return make_check(
            "homebrew", "fail", source=BREW, name="HOMEBREW_FAILED", message=message, evidence=evidence
        )
    return make_check("homebrew", "ok", version=match.group(1), source=BREW, prefix=PREFIX)


def homebrew_entry(
    check: dict[str, Any], environ: Mapping[str, str], *, previous: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """The manifest's homebrew entry. It is owned when ./setup installed Homebrew in this run (it says so in
    GAMEPORT_STAGE0_INSTALLED) or when `previous`, the earlier manifest entry, says gameport installed it, so
    a rerun keeps that. It has no "path", so the write guard never covers /opt/homebrew, and gameport never
    removes Homebrew itself (DESIGN.md 4.5)."""
    owned_before = bool(previous and previous.get("owned") and not previous.get("preexisting"))
    owned = owned_before or "homebrew" in stage0_installed(environ)
    return {
        "id": "homebrew",
        "kind": "homebrew",
        "owned": owned,
        "preexisting": not owned,
        "version": check.get("version"),
        "prefix": PREFIX,
    }


def installed_version(host: Any, formula: str) -> str | None:
    """The installed version (`brew list --versions` prints "winetricks 20260125"), or None."""
    result = _brew(host, "list", "--versions", formula)
    if not result.ok:
        return None
    for line in result.stdout.splitlines():
        words = line.split()
        if len(words) > 1 and words[0] == formula:
            return words[-1]
    return None


def pinned(host: Any) -> set[str]:
    result = _brew(host, "list", "--pinned")
    return {line.strip() for line in result.stdout.splitlines() if line.strip()} if result.ok else set()


def info(host: Any, formula: str) -> dict[str, Any]:
    """name, tap and stable version from `brew info --json=v2 FORMULA` (plat-09)."""
    result = _brew(host, "info", "--json=v2", formula)
    try:
        item = json.loads(result.stdout)["formulae"][0]
        found = {
            "name": item["name"],
            "tap": item.get("tap"),
            "stable": (item.get("versions") or {}).get("stable"),
        }
    except (ValueError, KeyError, IndexError, TypeError):
        raise _failed(f"brew info {formula} failed (rc {result.rc})", result) from None
    return found


def plan(formula: str) -> str:
    return f"brew install {formula} from homebrew/core (no auto-update, upgrade or analytics), then pin it"


def formula_entry(
    formula: str, *, owned: bool, version: str, is_pinned: bool, dependency_of: str | None = None
) -> dict[str, Any]:
    entry = {
        "id": f"brew:{formula}",
        "kind": "brew-formula",
        "owned": owned,
        "preexisting": not owned,
        "version": version,
        "tap": CORE_TAP,
        "pinned": is_pinned,
    }
    if dependency_of:
        entry["dependency_of"] = dependency_of
    return entry


def installed_formulae(host: Any) -> set[str]:
    """Every installed formula's name (`brew list --formula`), so an install can tell what it pulled in."""
    result = _brew(host, "list", "--formula")
    if not result.ok:
        raise _failed(f"brew list --formula failed (rc {result.rc})", result)
    return set(result.stdout.split())


def _pulled_in(host: Any, formula: str, before: set[str]) -> list[dict[str, Any]]:
    """Manifest entries for the formulae an install added besides `formula` itself: gameport installed them,
    so uninstall --remove-brew-formulae may remove them once nothing else uses them."""
    added = sorted(installed_formulae(host) - before - {formula})
    return [
        formula_entry(
            name,
            owned=True,
            version=installed_version(host, name) or "",
            is_pinned=False,
            dependency_of=formula,
        )
        for name in added
    ]


def ensure_formula(host: Any, formula: str, *, previous: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Install `formula` from homebrew/core unless it is installed, pin it when gameport owns it, and return
    its manifest entry. `previous` is the formula's earlier manifest entry: a formula gameport installed stays
    owned on reruns, while one found installed without that entry is adopted (preexisting, never pinned).
    When it installs, the entry's "pulled_in" lists entries for the formulae Homebrew added with it."""
    if formula not in FORMULAE:
        raise ValueError(f"gameport installs only {', '.join(FORMULAE)}, not {formula!r}")
    _require_brew(host)
    owned = bool(previous and previous.get("owned") and not previous.get("preexisting"))
    version = installed_version(host, formula)
    pulled_in: list[dict[str, Any]] = []
    if version is None:
        meta = info(host, formula)
        if meta["tap"] != CORE_TAP or meta["name"] != formula:
            message = (
                f"{formula} would come from {meta['tap']} as {meta['name']}; gameport uses homebrew/core only"
            )
            raise _failed(message)
        before = installed_formulae(host)
        result = _brew(host, "install", "--formula", formula, change=True)
        if not result.ok:
            raise _failed(f"brew install {formula} failed (rc {result.rc})", result)
        version = installed_version(host, formula)
        if version is None:
            raise _failed(f"brew install {formula} finished, but brew does not list {formula} as installed")
        owned = True
        pulled_in = _pulled_in(host, formula, before)
    is_pinned = formula in pinned(host)
    if owned and not is_pinned:
        is_pinned = _brew(host, "pin", formula, change=True).ok
    entry = formula_entry(formula, owned=owned, version=version, is_pinned=is_pinned)
    if pulled_in:
        entry["pulled_in"] = pulled_in
    return entry


def formula_done(host: Any, formula: str, entry: Mapping[str, Any] | None) -> bool:
    """A step probe: the formula is recorded, installed and, when gameport owns it, pinned."""
    if not entry or not present(host) or installed_version(host, formula) is None:
        return False
    return not entry.get("owned") or formula in pinned(host)


def uses(host: Any, formula: str) -> list[str]:
    """The installed formulae that depend on `formula` (`brew uses --installed`)."""
    result = _brew(host, "uses", "--installed", formula)
    if not result.ok:
        raise _failed(f"brew uses --installed {formula} failed (rc {result.rc})", result)
    return sorted(line.strip() for line in result.stdout.splitlines() if line.strip())


def unpin_owned(host: Any, entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """Take off the pin ensure_formula put on a formula gameport installed (its entry says "pinned"). None
    when there is no such pin: an adopted formula, one gameport never pinned (a pin there is the user's
    own), or one no longer pinned. Reports instead of raising: {"id", "unpinned", "reason", "command"}."""
    formula = str(entry["id"]).partition(":")[2]
    if not entry.get("owned") or entry.get("preexisting") or not entry.get("pinned"):
        return None
    if not present(host) or formula not in pinned(host):
        return None
    result = _brew(host, "unpin", formula, change=True)
    if result.ok:
        return {"id": entry["id"], "unpinned": True, "reason": "unpinned", "command": None}
    return {
        "id": entry["id"],
        "unpinned": False,
        "reason": f"brew unpin {formula} failed (rc {result.rc})",
        "command": f"{BREW} unpin {formula}",
        "evidence": result.evidence(),
    }


def remove_formula(host: Any, entry: Mapping[str, Any]) -> dict[str, Any]:
    """Uninstall a formula gameport installed, unless another installed formula uses it; never an adopted
    one and never Homebrew itself. gameport's pin goes first, so a formula that stays is unpinned too
    ("unpinned" in the report). The formulae an install pulled in have entries of their own (with
    "dependency_of"); uninstall removes them after the formula that needed them. Reports instead of raising,
    so uninstall can list what is left: {"id", "removed", "reason", "command"} ("command" is what to run)."""
    formula = str(entry["id"]).partition(":")[2]
    report: dict[str, Any] = {
        "id": entry["id"],
        "removed": False,
        "command": f"{BREW} uninstall --formula {formula}",
    }
    if not entry.get("owned") or entry.get("preexisting"):
        return {**report, "reason": "it was installed before gameport, so gameport keeps it", "command": None}
    if not present(host) or installed_version(host, formula) is None:
        return {**report, "removed": True, "reason": "already removed", "command": None}
    pin = unpin_owned(host, entry)
    if pin is not None:
        if not pin["unpinned"]:
            return {**report, "reason": pin["reason"], "command": pin["command"], "evidence": pin["evidence"]}
        report["unpinned"] = True
    try:
        dependents = uses(host, formula)
    except GameportError as exc:
        return {**report, "reason": exc.message, "evidence": exc.evidence}
    if dependents:
        return {**report, "reason": f"still used by {', '.join(dependents)}", "dependents": dependents}
    if pin is None and formula in pinned(host):
        _brew(host, "unpin", formula, change=True)
    result = _brew(host, "uninstall", "--formula", formula, change=True)
    if not result.ok:
        return {**report, "reason": f"brew uninstall failed (rc {result.rc})", "evidence": result.evidence()}
    return {**report, "removed": True, "reason": "removed", "command": None}


def drift(host: Any, entry: Mapping[str, Any]) -> dict[str, Any]:
    """The doctor check for a recorded formula: ok at the recorded version, a warning when it changed (drift),
    failed when it is gone."""
    formula = str(entry["id"]).partition(":")[2]
    recorded = entry.get("version")
    now = installed_version(host, formula) if present(host) else None
    if now is None:
        message = f"{formula} is no longer installed"
        step = "Run ./setup again to reinstall it."
        return make_check(
            formula, "fail", source=CORE_TAP, name="HOMEBREW_FAILED", message=message, next_step=step
        )
    if now != recorded:
        message = f"{formula} is {now}, while gameport recorded {recorded}"
        return make_check(
            formula, "warn", version=now, source=CORE_TAP, name="HOMEBREW_FAILED", message=message
        )
    return make_check(formula, "ok", version=now, source=CORE_TAP, pinned=formula in pinned(host))
