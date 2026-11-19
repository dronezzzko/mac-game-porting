"""doctor's checks of what gameport installed (DESIGN 5.6): each runtime, GPTK build and engine with its media
plug-ins, the default engine, the Windows test programs and the launcher binary. doctor_items.py checks the
bottles, launchers, games and CrossOver.

A component's own checks (checks.Check) become one doctor check: the worst status, led by its first problem,
named by that problem's exit code. Warnings the component leaves unnamed get the code whose next step fixes
them (QUARANTINE_BLOCKED's `gameport setup --repair` restores quarantine and read-only state).
"""

from __future__ import annotations

import os
import shlex
from typing import Any, Callable

from gameport import (
    defaults,
    engine,
    gptk_find,
    gptk_license,
    gptk_store,
    layout,
    pins,
    runtime,
    runtime_check,
    runtime_gates,
)
from gameport import setup_peers as peers
from gameport.checks import Check
from gameport.doctor_host import SETUP_STEP
from gameport.errors import GameportError
from gameport.log import redact
from gameport.system import make_check

WARN_NAMES = {
    "quarantine": "QUARANTINE_BLOCKED",
    "read-only": "QUARANTINE_BLOCKED",
    "wine-version": "WINE_FAILED",
    "build": "GPTK_IMAGE_INVALID",
    "licence": "NEEDS_GPTK_LICENSE",
    "selftest": "SELFTEST_FAILED",
}
DEFAULT_NAMES = {
    "runtime": "RUNTIME_INCOMPATIBLE",
    "gptk": "GPTK_IMAGE_INVALID",
    "engine": "COPY_VERIFY_FAILED",
    "launchers": "LAUNCHER_FAILED",
    "bottles": "WINE_FAILED",
}
REIMPORT = {
    "text": "Import the image again; the damaged copy is replaced.",
    "command": "gameport gptk import <dmg>",
}


def summarise(
    check_id: str,
    group: str,
    items: list[Check],
    *,
    version: str | None = None,
    source: str | None = None,
    steps: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One doctor check from a component's checks: the worst status, led by its first problem."""
    statuses = {item.status for item in items}
    status = "fail" if "fail" in statuses else "warn" if "warn" in statuses else "ok"
    detail = [item.as_dict() for item in items]
    if status == "ok":
        return make_check(check_id, "ok", version=version, source=source, checks=detail)
    lead = next(item for item in items if item.status == status)
    name = lead.error or WARN_NAMES.get(lead.name) or DEFAULT_NAMES[group]
    return make_check(
        check_id,
        status,
        version=version,
        source=source,
        name=name,
        message=f"{lead.name}: {lead.detail}",
        evidence=lead.evidence,
        next_step=(steps or {}).get(name),
        checks=detail,
    )


def guarded(check_id: str, source: str, func: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """func's check, or a failing one named by the error that stopped it."""
    try:
        return func()
    except GameportError as err:
        return make_check(
            check_id, "fail", source=source, name=err.name, message=err.message, evidence=err.evidence
        )


def _runtime(scope: Any, rid: str) -> dict[str, Any]:
    record = runtime.read_files(scope.ctx.state.root, rid) or {}
    row = next((r for r in pins.runtime_rows() if r["id"] == rid), None)
    repair = {
        "text": "Repair it from its pinned archive.",
        "command": f"gameport runtime verify {rid} --repair",
    }
    return summarise(
        f"runtime.{rid}",
        "runtime",
        runtime_check.check(scope.ctx, rid, deep=scope.deep),
        version=record.get("wine_version"),
        source=row["release"] if row else "not pinned in data/pins.json",
        steps={"COPY_VERIFY_FAILED": repair, "RUNTIME_INCOMPATIBLE": repair},
    )


def runtimes(scope: Any) -> list[dict[str, Any]]:
    ids = runtime.installed_ids(scope.ctx.state.root)
    if scope.engine:
        ids = [layout.split_engine_id(scope.engine)[0]]
    if not ids:
        return [
            make_check(
                "runtime",
                "fail",
                source="data/pins.json",
                name="NOT_FOUND",
                message="no Wine runtime is installed",
                next_step=SETUP_STEP,
            )
        ]
    return [guarded(f"runtime.{rid}", "runtimes/", lambda rid=rid: _runtime(scope, rid)) for rid in ids]


def _gptk(scope: Any, gid: str) -> dict[str, Any]:
    record = gptk_store.read_import(scope.ctx.state.root, gid) or {}
    return summarise(
        f"gptk.{gid}",
        "gptk",
        gptk_store.check_build(scope.ctx, gid),
        version=(record.get("version") or {}).get("CFBundleShortVersionString"),
        source=(record.get("source") or {}).get("image") or "your GPTK image",
        steps={"COPY_VERIFY_FAILED": REIMPORT, "GPTK_IMAGE_INVALID": REIMPORT},
    )


def _import_command(path: str) -> str:
    return f"gameport gptk import {shlex.quote(path)}"


def _absent(scope: Any) -> dict[str, Any]:
    """No build imported (DESIGN 6.6): NEEDS_GPTK_IMAGE (13) when no image is found; when one is waiting in
    ~/Downloads or on a volume, NEEDS_GPTK_LICENSE (14) until its licence is accepted, then PENDING (3) with
    the exact import command; a warning after the --no-gptk opt-out."""
    opted_out = bool(scope.ctx.state.config().get("no_gptk"))
    message = "no GPTK build is imported, so games use DXVK and vkd3d instead of D3DMetal"
    if opted_out:
        message += " (you chose --no-gptk)"
    status = "warn" if opted_out else "fail"
    images = [c for c in gptk_find.find_images(scope.ctx.home) if c.kind != "partial"]
    if not images:
        missing = gptk_find.no_image()
        return make_check(
            "gptk", status, source="your GPTK image", name=missing.name, message=message, **missing.data
        )
    image = images[0].path
    accepted = {a.get("license_sha256") for a in gptk_license.acceptances(scope.ctx.state.root)}
    license_sha = gptk_license.image_license_sha256(image) if images[0].kind == "dmg" else None
    if license_sha is None or license_sha not in accepted:
        step = {
            "text": "Read Apple's licence (gameport gptk license prints where its text is), then run the "
            "import in Terminal and type accept, or add --accept-gptk-license yourself.",
            "command": _import_command(image),
        }
        name = "NEEDS_GPTK_LICENSE"
    else:
        step = {
            "text": "Import the image you already accepted the licence for.",
            "command": _import_command(image),
        }
        name = "PENDING"
    found = redact(image, scope.ctx.home)
    return make_check(
        "gptk",
        status,
        source=found,
        name=name,
        message=f"{message}; your image {found} is not imported yet",
        next_step=step,
    )


def gptk_builds(scope: Any) -> list[dict[str, Any]]:
    ids = gptk_store.imported_ids(scope.ctx.state.root)
    if scope.engine:
        wanted = layout.split_engine_id(scope.engine)[1]
        ids = [wanted] if wanted else []
    elif not ids:
        return [_absent(scope)]
    return [guarded(f"gptk.{gid}", "gptk/", lambda gid=gid: _gptk(scope, gid)) for gid in ids]


def _engine(scope: Any, eid: str) -> dict[str, Any]:
    runtime_id, gptk_id = layout.split_engine_id(eid)
    steps = {
        "RUNTIME_INCOMPATIBLE": {"command": f"gameport runtime verify {runtime_id} --repair"},
        "SELFTEST_FAILED": {"command": f"gameport selftest all --engine {eid}"},
    }
    if gptk_id:
        steps["COPY_VERIFY_FAILED"] = {"command": f"gameport gptk verify {gptk_id} --repair"}
        steps["SIGNATURE_INVALID"] = {"command": f"gameport gptk verify {gptk_id}"}
    status = engine.selftest_status(scope.ctx.state.root, eid)
    return summarise(
        f"engine.{eid}",
        "engine",
        engine.check_engine(scope.ctx, eid),
        version=f"self-test {status}",
        source="engines/",
        steps=steps,
    )


def _media(scope: Any, eid: str) -> dict[str, Any]:
    """gstreamer.<engine>: the MP4 demuxer and an H.264 and an AAC decoder (unity rec 1)."""
    root = scope.ctx.state.root
    gate = runtime_gates._media(layout.engine_dir(root, eid), pins.media())
    registry = os.path.isfile(layout.gst_registry(root, eid))
    if gate.ok:
        return make_check(
            f"gstreamer.{eid}", "ok", version=gate.detail, source="lib/gstreamer-1.0", registry=registry
        )
    return make_check(
        f"gstreamer.{eid}",
        "fail",
        version=gate.detail,
        source="lib/gstreamer-1.0",
        name="RUNTIME_INCOMPATIBLE",
        message="the media plug-ins that game videos need are missing",
        evidence=gate.evidence,
        registry=registry,
    )


def _default(scope: Any) -> dict[str, Any]:
    current = defaults.current(scope.ctx.state)
    if current is None:
        root = scope.ctx.state.root
        proven = [eid for eid in engine.engine_ids(root) if engine.selftest_status(root, eid) == engine.PASS]
        message = "no engine has passed its self-test, so new games have no default engine"
        step = {
            "text": "Run ./setup again; it self-tests the engines and picks the default.",
            "command": "./setup",
        }
        if proven:
            message = (
                f"no default engine is chosen yet ({', '.join(proven)} passed the self-test); ./setup "
                "chooses it in its last step, once the GPTK step and the self-tests are done"
            )
            step = {"text": "Finish ./setup; its last step makes the best proven engine the default.",
                    "command": "./setup"}  # fmt: skip
        return make_check(
            "engine.default",
            "warn",
            source="config.json",
            name="SELFTEST_FAILED",
            message=message,
            next_step=step,
        )
    if engine.read_engine(scope.ctx.state.root, current) is None:
        message = f"the default engine {current} is missing"
        return make_check(
            "engine.default",
            "fail",
            source="config.json",
            name="NOT_FOUND",
            message=message,
            next_step=SETUP_STEP,
        )
    return make_check("engine.default", "ok", version=current, source="config.json")


def engines(scope: Any) -> list[dict[str, Any]]:
    ids = [scope.engine] if scope.engine else engine.engine_ids(scope.ctx.state.root)
    if not ids:
        return [
            make_check(
                "engine",
                "fail",
                source="engines/",
                name="NOT_FOUND",
                message="no engine is set up",
                next_step=SETUP_STEP,
            )
        ]
    found = []
    for eid in ids:
        found.append(guarded(f"engine.{eid}", "engines/", lambda eid=eid: _engine(scope, eid)))
        found.append(guarded(f"gstreamer.{eid}", "lib/gstreamer-1.0", lambda eid=eid: _media(scope, eid)))
    return (
        found if scope.engine else [*found, guarded("engine.default", "config.json", lambda: _default(scope))]
    )


def _test_programs(root: str) -> dict[str, Any]:
    missing = peers.missing_helpers(root)
    if not missing:
        return make_check("helpers", "ok", version=f"{len(peers.HELPERS)} programs", source="helpers/")
    step = {
        "text": "Run ./setup; it builds the test programs with the pinned llvm-mingw.",
        "command": "./setup",
    }
    message = "the Windows test programs are not built: " + ", ".join(missing)
    return make_check(
        "helpers", "fail", source="helpers/", name="SELFTEST_FAILED", message=message, next_step=step
    )


def _launcher_binary(root: str) -> dict[str, Any]:
    if peers.launcher_binary_ready(root):
        return make_check("launcher-binary", "ok", source="launcher/launcher.c")
    message = "the launcher binary is not built, so new Finder launchers cannot be made"
    step = {
        "text": "Run ./setup; it builds the launcher binary with the Command Line Tools.",
        "command": "./setup",
    }
    return make_check(
        "launcher-binary",
        "fail",
        source="launcher/launcher.c",
        name="LAUNCHER_FAILED",
        message=message,
        next_step=step,
    )


def helpers(scope: Any) -> list[dict[str, Any]]:
    root = scope.ctx.state.root
    return [
        guarded("helpers", "helpers/", lambda: _test_programs(root)),
        guarded("launcher-binary", "launcher/launcher.c", lambda: _launcher_binary(root)),
    ]
