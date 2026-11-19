"""An existing CrossOver.app, detected and never used by default (DESIGN 1.3 F3, D-20).

gameport never downloads, installs, changes or runs CrossOver here: detection reads the app's own
Info.plist and that of the D3DMetal it bundles in lib64/apple_gptk (gptk-21, perf-05), verifies its code
signature with `codesign --verify --strict` (spike-174) and notes Gatekeeper's quarantine attribute.
require_openable() is the gate a later CrossOver backend must pass: a quarantined app needs the user's own
first open from Finder (NEEDS_GATEKEEPER_APPROVAL 15, plat-27) and a broken signature is SIGNATURE_INVALID
(52).
"""

from __future__ import annotations

import os
import plistlib
from typing import Any

from gameport import filetree, gptk_verify
from gameport.errors import GameportError
from gameport.log import redact

APP_NAME = "CrossOver.app"
SYSTEM_APPLICATIONS = "/Applications"
HOME_APPLICATIONS = "Applications"
CODESIGN = gptk_verify.CODESIGN
SIGNATURE_TIMEOUT = 300
APP_INFO = ("Contents", "Info.plist")
GPTK_LIB = ("Contents", "SharedSupport", "CrossOver", "lib64", "apple_gptk")
OWN_BOTTLES = "~/Library/Application Support/CrossOver/Bottles"


def candidates(host: Any, home: str) -> list[str]:
    """Where CrossOver.app may be: ~/Applications (where gptk-21 found it), then /Applications."""
    return [
        os.path.join(home, HOME_APPLICATIONS, APP_NAME),
        host.sysroot + os.path.join(SYSTEM_APPLICATIONS, APP_NAME),
    ]


def _plist(path: str) -> dict[str, Any]:
    try:
        with open(path, "rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _text(value: Any) -> str | None:
    return str(value) if isinstance(value, (str, int, float)) and str(value) else None


def signature(host: Any, app: str) -> dict[str, Any]:
    """`codesign --verify --strict` on the bundle: rc 0 is valid; anything else is invalid with the output."""
    result = host.run(
        [CODESIGN, "--verify", "--strict", app], host.system_env(), timeout=SIGNATURE_TIMEOUT, mutates=False
    )
    if result.ok:
        return {"status": "valid"}
    return {"status": "invalid", "evidence": result.evidence(4)}


def detect(ctx: Any, *, verify: bool = True) -> dict[str, Any] | None:
    """The first CrossOver.app found, or None. Nothing is opened, run or changed; verify=False skips codesign,
    which reads the whole bundle."""
    host, home = ctx.host, ctx.home
    app = next((path for path in candidates(host, home) if os.path.isdir(path)), None)
    if app is None:
        return None
    info = _plist(os.path.join(app, *APP_INFO))
    d3dmetal = _plist(os.path.join(app, *GPTK_LIB, gptk_verify.INFO_PLIST))
    return {
        "path": app,
        "shown": redact(app, home),
        "version": _text(info.get("CFBundleShortVersionString")),
        "build": _text(info.get("CFBundleVersion")),
        "bundle_id": _text(info.get("CFBundleIdentifier")),
        "d3dmetal_version": _text(d3dmetal.get("CFBundleShortVersionString")),
        "quarantined": filetree.QUARANTINE in host.list_xattrs(app),
        "signature": signature(host, app) if verify else {"status": "not checked"},
        "used_by_default": False,
        "own_bottles": OWN_BOTTLES,
    }


def require_openable(info: dict[str, Any] | None) -> dict[str, Any]:
    """The detected app when macOS will let gameport use it: NOT_FOUND (93) without one,
    NEEDS_GATEKEEPER_APPROVAL (15) while it carries quarantine, SIGNATURE_INVALID (52) when its signature does
    not verify."""
    if info is None:
        raise GameportError(
            "NOT_FOUND",
            "CrossOver is not installed; gameport never downloads it",
            next_step="Install CrossOver from CodeWeavers yourself if you want to use it.",
        )
    if info.get("quarantined"):
        raise GameportError(
            "NEEDS_GATEKEEPER_APPROVAL",
            f"macOS has not let {info['shown']} open yet: it still carries Gatekeeper's quarantine",
            evidence=[f"{info['shown']}: {filetree.QUARANTINE}"],
            data={"app": info["shown"]},
        )
    if info.get("signature", {}).get("status") == "invalid":
        raise GameportError(
            "SIGNATURE_INVALID",
            f"the code signature of {info['shown']} does not verify",
            evidence=info["signature"].get("evidence"),
            data={"app": info["shown"]},
        )
    return info
