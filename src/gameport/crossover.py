"""An existing CrossOver.app, detected for doctor and never run (DESIGN 1.3 F3, D-20).

gameport never downloads, installs, changes or runs CrossOver: detection reads the app's own Info.plist and
that of the D3DMetal it bundles in lib64/apple_gptk (gptk-21, perf-05), verifies its code signature with
`codesign --verify --strict` (spike-174) and notes Gatekeeper's quarantine attribute. Games do not run through
CrossOver in this version (SPEC R-RT-17 is open).
"""

from __future__ import annotations

import os
import plistlib
from typing import Any

from gameport import filetree, gptk_verify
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
