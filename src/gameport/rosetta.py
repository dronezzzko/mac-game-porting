"""Rosetta 2 beyond the check (DESIGN.md 3.1, 5.5): how its licence may be accepted (SPEC.md 5.4), what
state/host.json keeps, and noticing a macOS upgrade that removed Rosetta (plat-16). ./setup installs Rosetta
in POSIX sh, so sudo runs only there and never in gameport's Python code.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from gameport.log import utc_iso
from gameport.system import make_check

LICENSE_VIA = ("prompt", "flag")  # SPEC.md 5.4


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
