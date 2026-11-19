"""The Finder launcher (DESIGN.md section 10.2): ~/Applications/Gameport/<Title>.app, or a folder the user
names with --dir. Contents/MacOS/launcher is a byte-for-byte copy of the launcher binary built once from
launcher/launcher.c; it reads GameportTool and GameportGameId from Contents/Info.plist, runs `<tool> game
launch <id> --from-launcher` and waits (spike-173 to spike-177). The bundle is ad-hoc signed (`codesign
--force -s -`, then `codesign --verify --strict`, spike-174) and never changed afterwards, since a changed
ad-hoc bundle loses its privacy grants (plat-39, plat-45). gameport never overwrites a path it does not own
(CONFLICT, 94), and removes a launcher only when its plist and tree hash still match the manifest."""

from __future__ import annotations

import hashlib
import os
import plistlib
import re
from typing import Any

from gameport import bottle, checks, gameloc, launcher_icon, layout, paths, peers, recipe
from gameport import state as state_mod
from gameport.checks import Check
from gameport.errors import GameportError
from gameport.filetree import QUARANTINE, sha256_file
from gameport.log import redact

CODESIGN = "/usr/bin/codesign"
SIGN_TIMEOUT = 120.0
EXECUTABLE = "launcher"
ICON = "AppIcon"
CATEGORY = "public.app-category.games"
MIN_MACOS = "15.0"
USAGE = {
    "NSMicrophoneUsageDescription": "{title} runs a Windows game through Wine, which may use the microphone.",
    "NSCameraUsageDescription": "{title} runs a Windows game through Wine, which may use the camera.",
    "NSLocalNetworkUsageDescription": "{title} runs a Windows game through Wine, which may look for other "
    "players on your local network.",
}
TOOL_STEP = {
    "text": "Run ./setup in the gameport folder; it rewrites the path the launchers use.",
    "command": "./setup",
}


def manifest_id(game_id: str) -> str:
    return f"launcher:{game_id}"


def bundle_id(game_id: str) -> str:
    """local.gameport.<id>: a prefix no organisation can register (letters, digits, - and . only)."""
    return "local.gameport." + re.sub(r"[^A-Za-z0-9.-]", "-", game_id)


def bundle_name(title: str, game_id: str) -> str:
    name = " ".join(re.sub(r"[/:\x00-\x1f]", "-", title).split()).lstrip(".")[:100]
    return f"{name or game_id}.app"


def info_plist(state: Any, game_id: str, title: str, icon: bool) -> dict[str, Any]:
    info: dict[str, Any] = {
        "CFBundleIdentifier": bundle_id(game_id),
        "CFBundleName": title,
        "CFBundleExecutable": EXECUTABLE,
        "CFBundlePackageType": "APPL",
        "LSApplicationCategoryType": CATEGORY,
        "LSSupportsGameMode": True,
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSUIElement": True,
        **{key: text.format(title=title) for key, text in USAGE.items()},
        "GameportTool": layout.tool_pointer(state.root),
        "GameportGameId": game_id,
        "GameportRoot": state.root,
    }
    if icon:
        info["CFBundleIconFile"] = ICON
    return info


def tree_sha256(app: str) -> str:
    """One hash over every entry of the bundle (paths, file hashes, link targets); links are not followed."""
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(app):
        dirnames.sort()
        for name in sorted(dirnames + filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, app)
            if os.path.islink(path):
                digest.update(f"L {rel} {os.readlink(path)}\n".encode())
            elif os.path.isdir(path):
                digest.update(f"D {rel}\n".encode())
            else:
                digest.update(f"F {rel} {sha256_file(path)}\n".encode())
    return digest.hexdigest()


def read_info(app: str) -> dict[str, Any] | None:
    try:
        with open(os.path.join(app, "Contents", "Info.plist"), "rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    return data if isinstance(data, dict) else None


def owned(app: str, game_id: str, entry: dict[str, Any]) -> bool:
    """The bundle is the one gameport made: its GameportGameId and tree hash match the manifest entry."""
    info = read_info(app)
    return (
        bool(info) and info.get("GameportGameId") == game_id and tree_sha256(app) == entry.get("tree_sha256")
    )


def _failed(message: str, evidence: Any = None) -> GameportError:
    return GameportError("LAUNCHER_FAILED", message, evidence=evidence)


def _codesign(ctx: Any, argv: list[str], app: str, mutates: bool) -> Any:
    return ctx.host.run([CODESIGN, *argv, app], ctx.host.system_env(), timeout=SIGN_TIMEOUT, mutates=mutates)


def _folder(ctx: Any, game_id: str, directory: str | None) -> str:
    if not directory:
        return ctx.state.launcher_dir()
    folder = paths.normalise(directory, home=ctx.home, cwd=ctx.cwd, interactive=ctx.interactive).resolved
    if not os.path.isdir(folder):
        raise GameportError("PATH_NOT_FOUND", f"{redact(folder, ctx.home)} is not a folder")
    source = recipe.local(ctx.state.root, game_id).get("source")
    real = os.path.realpath(folder)
    if isinstance(source, str) and (real + os.sep).startswith(
        os.path.realpath(source).rstrip(os.sep) + os.sep
    ):
        raise GameportError(
            "PATH_FORBIDDEN",
            "gameport never writes into the game's own folder",
            next_step="Choose another folder for the launcher.",
        )
    return real


def _main_program(ctx: Any, game_id: str, doc: dict[str, Any]) -> str | None:
    try:
        record = bottle.load(ctx.state, bottle.bottle_for_game(ctx.state, game_id))
        local = recipe.local(ctx.state.root, game_id)
        return gameloc.locate(ctx.state.root, game_id, record, local, doc["launch"]["exe"]).exe_unix
    except GameportError:
        return None


def _launcher_of(app: str) -> str | None:
    """The game id in a gameport launcher's Info.plist, else None."""
    value = (read_info(app) or {}).get("GameportGameId")
    return value if isinstance(value, str) and value else None


def _existing(ctx: Any, game_id: str, app: str) -> str | None:
    """The path of this game's intact launcher at app; CONFLICT (94) for anything else in the way."""
    entry = ctx.state.manifest().find(manifest_id(game_id))
    old = ctx.state.expand_manifest_path(entry["path"]) if entry else None
    if os.path.lexists(app):
        if old and os.path.realpath(old) == os.path.realpath(app) and owned(app, game_id, entry):
            return app
        other = _launcher_of(app)
        what = (
            f"is the launcher of {other}"
            if other and other != game_id
            else "is not a launcher gameport made (or it was changed)"
        )
        raise GameportError(
            "CONFLICT",
            f"{redact(app, ctx.home)} exists and {what}; it is left as it is",
            next_step={"text": "Move it away, or make the launcher in another folder with --dir."},
        )
    if old and os.path.lexists(old):
        raise GameportError(
            "CONFLICT",
            f"this game already has a launcher at {redact(old, ctx.home)}",
            next_step={"command": f"gameport game launcher {game_id} rebuild"},
        )
    return None


def _write(ctx: Any, app: str, game_id: str, title: str, icon: bytes | None, binary: bytes) -> None:
    host = ctx.host
    try:
        host.makedirs(os.path.join(app, "Contents", "MacOS"))
        host.write_bytes(os.path.join(app, "Contents", "MacOS", EXECUTABLE), binary, mode=0o755)
        plist = plistlib.dumps(info_plist(ctx.state, game_id, title, icon is not None))
        host.write_bytes(os.path.join(app, "Contents", "Info.plist"), plist)
        if icon is not None:
            host.makedirs(os.path.join(app, "Contents", "Resources"))
            host.write_bytes(os.path.join(app, "Contents", "Resources", f"{ICON}.icns"), icon)
    except (OSError, TypeError, ValueError) as exc:
        raise _failed(f"the launcher bundle or its Info.plist could not be written: {exc}") from exc


def _build(ctx: Any, game_id: str, app: str, title: str, icon: bytes | None, binary: bytes) -> None:
    _write(ctx, app, game_id, title, icon, binary)
    signed = _codesign(ctx, ["--force", "-s", "-"], app, True)
    if not signed.ok:
        raise _failed("codesign could not sign the launcher", signed.evidence())
    checked = _codesign(ctx, ["--verify", "--strict"], app, False)
    if not checked.ok:
        raise _failed("the signed launcher does not verify", checked.evidence())


def create(ctx: Any, game_id: str, *, directory: str | None = None) -> str:
    """Make the game's launcher and record it in the manifest; returns its path (an intact one is kept)."""
    state = ctx.state
    doc = recipe.load(state.root, game_id)
    folder = _folder(ctx, game_id, directory)
    app = os.path.join(folder, bundle_name(doc["title"], game_id))
    other = _launcher_of(app) if os.path.lexists(app) else None
    if other and other != game_id:
        app = os.path.join(folder, bundle_name(f"{doc['title']} ({game_id})", game_id))
    if _existing(ctx, game_id, app):
        return app
    if directory:
        ctx.host.allow(app)
    try:
        with open(peers.launcher_binary(ctx), "rb") as handle:
            binary = handle.read()
    except OSError as exc:
        raise _failed(f"the launcher binary cannot be read: {exc.strerror}") from exc
    exe = _main_program(ctx, game_id, doc)
    icon = launcher_icon.build(ctx, game_id, exe) if exe else None
    if not directory:
        ctx.host.makedirs(folder)
    try:
        _build(ctx, game_id, app, doc["title"], icon, binary)
    except BaseException:
        ctx.host.remove(app)
        raise
    state.manifest().add_entry(
        {
            "id": manifest_id(game_id),
            "kind": "app-bundle",
            "owned": True,
            "path": app,
            "game": game_id,
            "bundle_id": bundle_id(game_id),
            "tree_sha256": tree_sha256(app),
        }
    )
    recipe.update_local(state, game_id, launcher=state.manifest_path(app))
    return app


def _tool_check(tool: Any, home: str) -> Check:
    """The plist's GameportTool, the root's bin/gameport, and the checkout's bin/gameport it execs: a moved or
    deleted checkout leaves the pointer in place, and only ./setup in the gameport folder writes it again."""
    if not (isinstance(tool, str) and os.access(tool, os.X_OK)):
        detail = "the launcher cannot find the gameport tool"
        return Check("tool", "fail", detail, "NOT_FOUND", repair="setup")
    target = state_mod.pointer_target(tool)
    if target is not None and not os.access(target, os.X_OK):
        why = "is missing: the gameport folder was moved or deleted"
        if os.path.lexists(target):
            why = "cannot run"
        detail = f"{redact(tool, home)} runs {redact(target, home)}, which {why}"
        return Check("tool", "fail", detail, "NOT_FOUND", repair="setup")
    return checks.ok("tool", redact(tool, home))


def verify(ctx: Any, game_id: str) -> list[Check]:
    """`game launcher ID verify`: present, plist, tool path, unchanged tree, signature, no quarantine."""
    state = ctx.state
    entry = state.manifest().find(manifest_id(game_id))
    if entry is None:
        return [Check("launcher", "fail", f"no launcher was made for {game_id}", "NOT_FOUND")]
    app = state.expand_manifest_path(entry["path"])
    if not os.path.isdir(app):
        return [Check("launcher", "fail", f"{redact(app, ctx.home)} is missing", "NOT_FOUND")]
    found = [checks.ok("launcher", redact(app, ctx.home))]
    info = read_info(app) or {}
    tool = info.get("GameportTool")
    if info.get("GameportGameId") != game_id or info.get("CFBundleExecutable") != EXECUTABLE:
        found.append(Check("plist", "fail", "the launcher's Info.plist is damaged", "STATE_INVALID"))
    else:
        found.append(checks.ok("plist", f"GameportGameId {game_id}"))
    found.append(_tool_check(tool, ctx.home))
    if tree_sha256(app) != entry.get("tree_sha256"):
        found.append(Check("tree", "fail", "the bundle changed after gameport made it", "LAUNCHER_FAILED"))
    else:
        found.append(checks.ok("tree", "unchanged since it was made"))
    result = _codesign(ctx, ["--verify", "--strict"], app, False)
    found.append(
        checks.ok("signature", "valid on disk")
        if result.ok
        else Check("signature", "fail", "the signature does not verify", "LAUNCHER_FAILED", result.evidence())
    )
    marked = QUARANTINE in ctx.host.list_xattrs(app)
    found.append(
        Check(
            "quarantine", "fail", "the bundle is quarantined (copied from elsewhere?)", "QUARANTINE_BLOCKED"
        )
        if marked
        else checks.ok("quarantine", "no quarantine")
    )
    return found


def remove_owned(ctx: Any, entry: dict[str, Any]) -> bool:
    """Remove a manifest launcher entry's bundle only when its plist and tree hash match; False leaves a
    bundle the user changed in place (it is then skipped and listed)."""
    state = ctx.state
    game_id = entry.get("game") or str(entry["id"]).split(":", 1)[-1]
    app = state.expand_manifest_path(entry["path"])
    if os.path.lexists(app):
        if not owned(app, game_id, entry):
            return False
        ctx.host.remove(app)
    state.manifest().remove_entry(entry["id"])
    if os.path.isfile(layout.game_local(state.root, game_id)):
        recipe.update_local(state, game_id, launcher=None)
    return True


def remove(ctx: Any, game_id: str) -> dict[str, Any]:
    """`game launcher ID remove`: CONFLICT (94) when the bundle was changed, so it is not gameport's to
    delete."""
    entry = ctx.state.manifest().find(manifest_id(game_id))
    if entry is None:
        raise GameportError("NOT_FOUND", f"no launcher was made for {game_id}")
    path = redact(ctx.state.expand_manifest_path(entry["path"]), ctx.home)
    if not remove_owned(ctx, entry):
        raise GameportError("CONFLICT", f"{path} was changed after gameport made it, so gameport leaves it")
    return {"game": game_id, "removed": path, "message": f"removed {path}"}


def rebuild(ctx: Any, game_id: str, *, directory: str | None = None) -> dict[str, Any]:
    """`game launcher ID rebuild`: a new bundle (after a title, icon or root change); macOS permissions given
    to the old one (microphone, local network, screen recording) are asked for again."""
    entry = ctx.state.manifest().find(manifest_id(game_id))
    if entry is not None:
        remove(ctx, game_id)
    app = create(ctx, game_id, directory=directory)
    warning = "macOS asks again for the permissions the old launcher had (microphone, local network)"
    return {
        "game": game_id,
        "launcher": redact(app, ctx.home),
        "warning": warning,
        "message": f"rebuilt {redact(app, ctx.home)}; {warning}",
    }
