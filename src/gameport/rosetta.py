"""Rosetta 2 beyond the check (DESIGN.md 3.1, 5.5 steps 3 and 5): how a root command may run through sudo, the
Rosetta install as a journaled step once the user accepted Apple's licence (SPEC.md 5.4), and noticing a macOS
upgrade that removed Rosetta (plat-16). ./setup does the same install in POSIX sh.

gameport never asks for, reads or stores a password: sudo asks at the user's terminal, or SUDO_ASKPASS does.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from gameport.errors import GameportError
from gameport.log import utc_iso
from gameport.steps import Step
from gameport.system import SUDO, make_check, rosetta, sudo_cached, sys_path

SOFTWAREUPDATE = "/usr/sbin/softwareupdate"
INSTALL_ARGS = ["--install-rosetta", "--agree-to-license"]  # plat-17
LICENSE_VIA = ("prompt", "flag")  # SPEC.md 5.4
SUDO_FLAGS = {"cached": ["-n"], "askpass": ["-A"], "terminal": []}  # plat-33
INSTALL_TIMEOUT = 3600


def admin_route(host: Any, *, interactive: bool, environ: Mapping[str, str] | None = None) -> str:
    """How a root command may run: "cached" (sudo -n), "terminal" (sudo asks here; plat-52 keeps the answer
    per terminal) or "askpass" (sudo -A with SUDO_ASKPASS). Otherwise NEEDS_ADMIN_PASSWORD (10)."""
    check = sudo_cached(host)
    if check["cached"]:
        return "cached"
    if interactive:
        return "terminal"
    if (host.environ if environ is None else environ).get("SUDO_ASKPASS"):
        return "askpass"
    raise GameportError(
        "NEEDS_ADMIN_PASSWORD",
        "a step needs administrator rights, and this run has no terminal to ask for your password",
        evidence=check["evidence"],
    )


def sudo_argv(host: Any, route: str, argv: list[str]) -> list[str]:
    """argv run as root the way `route` allows; the command's path gets the test system root too."""
    if route not in SUDO_FLAGS:
        raise ValueError(f"unknown sudo route {route!r}")
    return [SUDO, *SUDO_FLAGS[route], sys_path(host, argv[0]), *argv[1:]]


def sudo_env(host: Any, route: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The system environment for sudo; on the askpass route it keeps SUDO_ASKPASS, which `sudo -A` reads
    to find the helper that asks for the password (plat-33)."""
    askpass = (host.environ if environ is None else environ).get("SUDO_ASKPASS")
    return host.system_env({"SUDO_ASKPASS": askpass} if route == "askpass" and askpass else None)


def install(
    host: Any, *, accepted_via: str | None, route: str, environ: Mapping[str, str] | None = None
) -> None:
    """Install Rosetta 2 with Apple's softwareupdate once the user accepted its licence at a prompt or with
    --agree-rosetta-license; without that, NEEDS_ROSETTA_LICENSE (12) and nothing runs."""
    if accepted_via not in LICENSE_VIA:
        raise GameportError("NEEDS_ROSETTA_LICENSE", "Rosetta 2 is missing, and its licence is not accepted")
    argv = sudo_argv(host, route, [SOFTWAREUPDATE, *INSTALL_ARGS])
    result = host.run(argv, sudo_env(host, route, environ), timeout=INSTALL_TIMEOUT)
    if not result.ok:
        message = f"Apple's Rosetta installer failed (softwareupdate rc {result.rc})"
        raise GameportError("ROSETTA_UNAVAILABLE", message, evidence=result.evidence())


def verify(host: Any) -> bool:
    """True when the plat-18 checks pass; ROSETTA_UNAVAILABLE (41) when Rosetta is still missing."""
    check = rosetta(host)
    if check["status"] != "ok":
        message = "Rosetta 2 is still missing after softwareupdate finished"
        raise GameportError("ROSETTA_UNAVAILABLE", message, evidence=check["evidence"])
    return True


def step(
    host: Any, *, accepted_via: str | None, route: str, environ: Mapping[str, str] | None = None
) -> Step:
    """The Rosetta install as a journaled step: skipped while Rosetta is there, verified by plat-18."""
    return Step(
        name="rosetta",
        plan="install Rosetta 2 with Apple's softwareupdate",
        probe=lambda: rosetta(host)["status"] == "ok",
        apply=lambda: install(host, accepted_via=accepted_via, route=route, environ=environ),
        verify=lambda: verify(host),
        error="ROSETTA_UNAVAILABLE",
    )


def host_record(macos_check: dict[str, Any], rosetta_check: dict[str, Any]) -> dict[str, Any]:
    """What state/host.json keeps: the macOS build last seen and whether Rosetta was there."""
    return {
        "schema": 1,
        "macos": macos_check.get("version"),
        "build": macos_check.get("build"),
        "beta": bool(macos_check.get("beta")),
        "rosetta": rosetta_check["status"] == "ok",
        "checked_at": utc_iso(),
    }


def upgrade(
    previous: Mapping[str, Any] | None, macos_check: dict[str, Any], rosetta_check: dict[str, Any]
) -> dict[str, Any]:
    """host.upgrade: after a macOS build change Rosetta is checked again, since upgrades remove it."""
    previous = previous or {}
    before, now = previous.get("build"), macos_check.get("build")
    source = "state/host.json"
    if not before or before == now:
        return make_check("host.upgrade", "ok", version=now, source=source)
    changed = f"macOS changed from {previous.get('macos')} ({before}) to {macos_check.get('version')} ({now})"
    if rosetta_check["status"] == "ok":
        return make_check("host.upgrade", "ok", version=now, source=source, changed=changed)
    message = f"{changed}, and Rosetta 2 is gone: macOS upgrades do not restore it"
    fields = {
        "version": now,
        "source": source,
        "evidence": rosetta_check.get("evidence", ()),
        "changed": changed,
    }
    return make_check("host.upgrade", "fail", name="NEEDS_ROSETTA_LICENSE", message=message, **fields)
