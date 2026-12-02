"""Checks on Apple's GPTK files, on the mounted volume and again on every copy (DESIGN 6.3, 6.4).

Layout per gptk-12/gptk-13 (7 forwarders, 7 bridges that are symlinks to ../../external/libd3dshared.dylib),
version per gptk-25 (Info.plist and version.plist), signatures per gptk-22/gptk-23 (Apple's code
requirement with the bundle identifier), architecture per gptk-26. Native code is only Apple's two signed
components. The six unsigned PE DLLs are pinned only by the per-file sha256 in data/gptk-builds.json
(gptk-24), so a build that is not on record brings only Apple's layout, never other files.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
from collections.abc import Iterable
from typing import Any

from gameport import filetree, macho
from gameport.errors import DATA_DIR, GameportError

BUILDS_FILE = os.path.join(DATA_DIR, "gptk-builds.json")
CODESIGN = "/usr/bin/codesign"
SPCTL = "/usr/sbin/spctl"
FRAMEWORK = "external/D3DMetal.framework"
DYLIB = "external/libd3dshared.dylib"
SIGNED = ((FRAMEWORK, "com.apple.D3DMetal"), (DYLIB, "com.apple.libd3dshared"))
INFO_PLIST = "external/D3DMetal.framework/Resources/Info.plist"
VERSION_PLIST = "external/D3DMetal.framework/Resources/version.plist"
D3DMETAL_BINARY = "external/D3DMetal.framework/D3DMetal"
WINDOWS_DIR = "wine/x86_64-windows"
UNIX_DIR = "wine/x86_64-unix"
LAYOUT_DIRS = ("external", "wine", WINDOWS_DIR, UNIX_DIR)
FORWARDERS = ("d3d10", "d3d11", "d3d12", "d3d12core", "dxgi", "nvapi64", "nvngx-on-metalfx")
LAYOUT_NAMES = frozenset(
    [f"{WINDOWS_DIR}/{name}.dll" for name in FORWARDERS] + [f"{UNIX_DIR}/{name}.so" for name in FORWARDERS]
)
BRIDGE_TARGET = "../../external/libd3dshared.dylib"
DOCS = ("License.rtf", "Acknowledgements.rtf", "Read Me.rtf")
SUPPORTED_MAJOR = "4"
SIGNATURE_RCS = (1, 3)
GATEKEEPER_DENIED_RC = 3
D3DM_NAME = re.compile(rb"D3DM_[A-Z0-9_]+")
_ID_CHARS = re.compile(r"[^a-z0-9._+-]+")
_builds: dict[str, dict[str, Any]] = {}


def invalid(message: str, evidence: Any = None) -> GameportError:
    return GameportError("GPTK_IMAGE_INVALID", message, evidence=evidence)


def requirement(identifier: str) -> str:
    return f'identifier "{identifier}" and anchor apple'


def check_layout(lib: str) -> None:
    """redist/lib must hold Apple's layout exactly; otherwise GPTK_IMAGE_INVALID (54)."""
    problems = []
    if not os.path.isdir(os.path.join(lib, FRAMEWORK)) or os.path.islink(os.path.join(lib, FRAMEWORK)):
        problems.append(f"missing {FRAMEWORK}")
    if not os.path.isfile(os.path.join(lib, DYLIB)) or os.path.islink(os.path.join(lib, DYLIB)):
        problems.append(f"missing {DYLIB}")
    for name in FORWARDERS:
        dll = os.path.join(lib, WINDOWS_DIR, f"{name}.dll")
        if os.path.islink(dll) or not os.path.isfile(dll):
            problems.append(f"missing {WINDOWS_DIR}/{name}.dll")
        bridge = os.path.join(lib, UNIX_DIR, f"{name}.so")
        if not os.path.lexists(bridge):
            problems.append(f"missing {UNIX_DIR}/{name}.so")
        elif not os.path.islink(bridge):
            problems.append(f"{UNIX_DIR}/{name}.so is a regular file, not a symlink to {BRIDGE_TARGET}")
        elif os.readlink(bridge) != BRIDGE_TARGET:
            problems.append(f"{UNIX_DIR}/{name}.so links to {os.readlink(bridge)}, not {BRIDGE_TARGET}")
    if problems:
        raise invalid(
            "this is not Apple's GPTK 4 evaluation environment: the redist/lib layout differs", problems
        )


def _plist(path: str) -> dict[str, Any]:
    try:
        with open(path, "rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError) as exc:
        raise invalid(f"{os.path.basename(path)} is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise invalid(f"{os.path.basename(path)} is not a dictionary")
    return data


def read_version(lib: str) -> dict[str, str]:
    """CFBundleShortVersionString (major 4 only), CFBundleVersion, SourceVersion and BuildVersion."""
    info = _plist(os.path.join(lib, INFO_PLIST))
    short = str(info.get("CFBundleShortVersionString", ""))
    if short.split(".", 1)[0] != SUPPORTED_MAJOR or "." not in short:
        raise invalid(
            f"D3DMetal reports version {short or 'none'}; gameport supports GPTK {SUPPORTED_MAJOR}.x only",
            [f"CFBundleShortVersionString: {short!r}"],
        )
    build = _plist(os.path.join(lib, VERSION_PLIST))
    source, number = str(build.get("SourceVersion", "")), str(build.get("BuildVersion", ""))
    if not source or not number:
        raise invalid("version.plist has no SourceVersion or BuildVersion")
    return {
        "CFBundleShortVersionString": short,
        "CFBundleVersion": str(info.get("CFBundleVersion", "")),
        "SourceVersion": source,
        "BuildVersion": number,
        "ProjectName": str(build.get("ProjectName", "")),
    }


def gptk_id(version: dict[str, str]) -> str:
    """<short version>-<SourceVersion>-<BuildVersion>, for example 4.0b3-33039000000000-1 (DESIGN 4.2)."""
    raw = f"{version['CFBundleShortVersionString']}-{version['SourceVersion']}-{version['BuildVersion']}"
    return _ID_CHARS.sub("-", raw.lower()).strip("-")


def check_signatures(host: Any, lib: str) -> dict[str, str]:
    """codesign --verify --strict against Apple's requirement and identifier; rc 1 or 3 is 52 (rel-11)."""
    checked = {}
    for rel, identifier in SIGNED:
        req = requirement(identifier)
        result = host.run(
            [CODESIGN, "--verify", "--strict", f"-R={req}", os.path.join(lib, rel)],
            host.system_env(),
            mutates=False,
        )
        if result.rc in SIGNATURE_RCS:
            raise GameportError(
                "SIGNATURE_INVALID",
                f"{rel} does not carry Apple's signature for {identifier}; nothing was imported",
                evidence=result.evidence(),
            )
        if not result.ok:
            raise GameportError("INTERNAL", f"codesign could not check {rel}", evidence=result.evidence())
        checked[rel] = req
    return checked


def check_gatekeeper(host: Any, lib: str) -> dict[str, str]:
    """spctl's primary-signature assessment must accept both Mach-O components (plat-26; rc 3 is a denial)."""
    verdicts = {}
    for rel, _ in SIGNED:
        result = gatekeeper(host, os.path.join(lib, rel))
        if result.rc == GATEKEEPER_DENIED_RC:
            raise GameportError("SIGNATURE_INVALID", f"Gatekeeper rejects {rel}", evidence=result.evidence())
        if not result.ok:
            raise GameportError("INTERNAL", f"spctl could not assess {rel}", evidence=result.evidence())
        verdicts[rel] = "accepted"
    return verdicts


def gatekeeper(host: Any, path: str) -> Any:
    argv = [SPCTL, "-a", "-t", "open", "--context", "context:primary-signature", path]
    return host.run(argv, host.system_env(), mutates=False)


def signed_part(rel: str) -> bool:
    """Inside one of the two components whose Apple signature check_signatures verifies."""
    return rel in (FRAMEWORK, DYLIB) or rel.startswith(FRAMEWORK + "/")


def in_layout(rel: str) -> bool:
    """Part of Apple's documented redist/lib (gptk-12, gptk-13): its folders, the two signed components, the
    forwarder DLLs and their bridges. Every parent of such an entry is one too."""
    return rel in LAYOUT_DIRS or rel in LAYOUT_NAMES or signed_part(rel)


def layout_part(tree: filetree.Tree) -> tuple[filetree.Tree, list[str]]:
    """The entries of tree inside Apple's layout, and the top-most entries outside it (what lies under one
    of those is outside too)."""
    kept = {rel: item for rel, item in tree.items() if in_layout(rel)}
    outside = set(tree) - set(kept)
    return kept, sorted(rel for rel in outside if rel.rpartition("/")[0] not in outside)


def check_native(found: dict[str, list[str]]) -> None:
    """Native code (check_archs' Mach-O files) only inside the two signed components; otherwise
    SIGNATURE_INVALID (52), because nothing verifies such code."""
    unsigned = sorted(rel for rel in found if not signed_part(rel))
    if unsigned:
        raise GameportError(
            "SIGNATURE_INVALID",
            "the image holds native code outside Apple's two signed components; nothing was imported",
            evidence=unsigned[:10],
        )


def notice_differences(
    top: str, names: Iterable[str], recorded: dict[str, Any], shown: str = ""
) -> list[str]:
    """Each named notice must be a file in top, with the sha256 recorded for it when there is one:
    "missing X" and "changed X: sha256 differs", X prefixed with shown."""
    found = []
    for name in names:
        path = os.path.join(top, name)
        if os.path.islink(path) or not os.path.isfile(path):
            found.append(f"missing {shown}{name}")
        elif name in recorded and filetree.sha256_file(path) != recorded[name]:
            found.append(f"changed {shown}{name}: sha256 differs")
    return found


def check_archs(lib: str) -> dict[str, list[str]]:
    """Every Mach-O under lib must hold x86_64 (gptk-26); returns {relative path: architectures}."""
    found, wrong = {}, []
    for dirpath, _, filenames in os.walk(lib):
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            header = macho.read(path)
            if header is None:
                continue
            rel = os.path.relpath(path, lib).replace(os.sep, "/")
            found[rel] = header.archs
            if not header.x86_64:
                wrong.append(f"{rel}: {', '.join(header.archs)}")
    if wrong:
        raise invalid("D3DMetal needs x86_64 code, and these files have none", wrong)
    return found


def d3dm_names(lib: str) -> list[str]:
    """The D3DM_* names in the D3DMetal binary: settings offer only names that are present (DESIGN 6.3)."""
    path = os.path.join(lib, D3DMETAL_BINARY)
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return []
    return sorted({match.decode("ascii") for match in D3DM_NAME.findall(data)})


def load_builds(path: str | None = None) -> dict[str, Any]:
    path = os.path.abspath(path or BUILDS_FILE)
    if path not in _builds:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise GameportError("STATE_INVALID", f"data/gptk-builds.json is unreadable: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("builds"), list):
            raise GameportError("STATE_INVALID", "data/gptk-builds.json has no build list")
        _builds[path] = data
    return _builds[path]


def find_build(builds: dict[str, Any], gid: str) -> dict[str, Any] | None:
    return next((b for b in builds["builds"] if isinstance(b, dict) and b.get("id") == gid), None)


def known_licenses(builds: dict[str, Any]) -> set[str]:
    return {
        str(b.get("license_sha256"))
        for b in builds["builds"]
        if isinstance(b, dict) and b.get("license_sha256")
    }


def build_status(builds: dict[str, Any], gid: str, tree: filetree.Tree) -> tuple[str, list[str]]:
    """("known", []) when every file matches the recorded build, else ("unrecognised", differences)."""
    record = find_build(builds, gid)
    if record is None:
        return "unrecognised", [f"no recorded build {gid} in data/gptk-builds.json"]
    diffs = filetree.differences(record.get("files", {}), tree)
    return ("known", []) if not diffs else ("unrecognised", diffs)


def check_bridges(lib: str, extra: tuple[str, ...] = ()) -> list[str]:
    """Bridges that are no longer symlinks to libd3dshared (a copy fails to load D3DMetal, rt-21)."""
    problems = []
    for name in (*FORWARDERS, *extra):
        path = os.path.join(lib, UNIX_DIR, f"{name}.so")
        if not os.path.islink(path) or os.readlink(path) != BRIDGE_TARGET:
            problems.append(f"{UNIX_DIR}/{name}.so is not a symlink to {BRIDGE_TARGET}")
    return problems
