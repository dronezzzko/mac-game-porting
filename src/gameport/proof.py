"""Proof that D3DMetal rendered (DESIGN.md 11.4, DECISIONS.md D-31): two signals, with no D3DM_* identity
variable set (wineenv never writes one, perf-33).

1. The adapter the program reported is the identity on record for the engine's GPTK version in
   data/gptk-adapter-identity.json; for 4.0b3 "AMD Compatibility Mode", vendor 0x1002, device 0x66af
   (spike-112, perf-29). For a version not on record it relaxes to "differs from the negative control".
2. `/usr/bin/vmmap -w` of a process whose command line holds the image name maps
   D3DMetal.framework/Versions/A/D3DMetal from this bottle's engine (spike-113, perf-31). Every matching PID
   is checked, because `pgrep -f` can return the loader's PID first (spike-166).

capture() takes both; the self-test needs both. A game reports its adapter only in an engine log, and many
games write none, so game_verdict() proves a game launch by signal 2 alone and keeps signal 1 as evidence:
the adapter its engine log names must not be another one (the Mac's own GPU from DXVK or vkd3d, for example).

A mapped libd3dshared, "builtin" in +loaddll output and D3DM log lines are not proof (perf-30, spike-117).
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any

from gameport import bottle, gptk_store, layout, runlogs
from gameport.errors import DATA_DIR, GameportError
from gameport.log import redact

IDENTITY_FILE = os.path.join(DATA_DIR, "gptk-adapter-identity.json")
PGREP = "/usr/bin/pgrep"
VMMAP = "/usr/bin/vmmap"
PROBE_TIMEOUT = 60.0
IDENTITY_KEYS = ("adapter", "vendor_id", "device_id")
ERE_SPECIAL = set(".[\\()*+?{|^$")
_KEY = re.compile(r"^[a-z0-9_]+$")
_cache: dict[str, dict[str, Any]] = {}


def load_identities(path: str | None = None) -> dict[str, Any]:
    """data/gptk-adapter-identity.json ("image", "builds" by "gptk" version, "never_set", "negative_control"),
    validated; a broken file is STATE_INVALID (90)."""
    path = os.path.abspath(path or IDENTITY_FILE)
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            message = f"data/gptk-adapter-identity.json is unreadable: {exc}"
            raise GameportError("STATE_INVALID", message) from exc
        rows = data.get("builds") if isinstance(data, dict) else None
        valid = isinstance(rows, list) and isinstance(data.get("image"), str)
        if not valid or not all(isinstance(r, dict) and r.get("gptk") and r.get("adapter") for r in rows):
            raise GameportError("STATE_INVALID", "data/gptk-adapter-identity.json is damaged")
        _cache[path] = data
    return _cache[path]


def image_marker() -> str:
    return str(load_identities()["image"])


def never_set() -> list[str]:
    """The D3DM_* variables that change the reported identity; none may reach the program (perf-33)."""
    return [str(name) for name in load_identities().get("never_set", [])]


def mac_vendor() -> str | None:
    """The vendor id every path without D3DMetal reports: Apple's own GPU (D-31, spike-52)."""
    negative = load_identities().get("negative_control")
    return _hex(str(negative.get("vendor_id") or "")) if isinstance(negative, dict) else None


def shader_cache_names(state: Any) -> list[str] | None:
    """D3DMetal's shader-cache entries before a run (DESIGN 4.3, D-36), or None when the folder cannot be
    located: then nothing is recorded afterwards, so no entry that predates the run is ever claimed."""
    try:
        runlogs.cache_root(state)
    except GameportError:
        return None
    return runlogs.cache_listing(state)


def gptk_version(root: str, eid: str) -> str | None:
    """The GPTK version (CFBundleShortVersionString) an engine carries, or None for a +none engine."""
    _, gid = layout.split_engine_id(eid)
    if gid is None:
        return None
    try:
        record = gptk_store.read_import(root, gid) or {}
    except GameportError:
        record = {}
    version = record.get("version")
    if isinstance(version, dict) and isinstance(version.get("CFBundleShortVersionString"), str):
        return version["CFBundleShortVersionString"]
    return gid.split("-", 1)[0] or None


def expected_identity(root: str, eid: str) -> dict[str, Any] | None:
    """The adapter D3DMetal reports for this engine's GPTK version, when that version is on record."""
    version = gptk_version(root, eid)
    if version is None:
        return None
    for row in load_identities()["builds"]:
        if str(row["gptk"]).lower() == version.lower():
            return {"gptk": row["gptk"], **{k: row.get(k) for k in IDENTITY_KEYS}}
    return None


def parse_report(text: str) -> dict[str, str]:
    """The test programs' key=value lines (DESIGN 14.5); the last value of a key wins."""
    found: dict[str, str] = {}
    for line in (text or "").splitlines():
        key, sep, value = line.strip("\r\n").partition("=")
        if sep and _KEY.match(key):
            found[key] = value.strip()
    return found


def _hex(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower()
    try:
        return f"0x{int(text, 16):04x}"
    except ValueError:
        return text


def adapter_from_report(text: str) -> dict[str, str | None]:
    """adapter, vendor_id, device_id (lower-case 0x hex) and feature_level from a test program's output."""
    report = parse_report(text)
    return {
        "adapter": report.get("adapter") or None,
        "vendor_id": _hex(report.get("vendor_id")),
        "device_id": _hex(report.get("device_id")),
        "feature_level": report.get("feature_level") or None,
    }


def same_identity(observed: dict[str, Any], identity: dict[str, Any] | None) -> bool:
    """The observed adapter name equals the identity's, and so does every vendor or device id both name, at
    least one of them: an engine log may give the name and device id only, as Unity's does (spike-120)."""
    if not identity or not observed.get("adapter") or observed.get("adapter") != identity.get("adapter"):
        return False
    pairs = [(_hex(observed.get(key)), _hex(identity.get(key))) for key in ("vendor_id", "device_id")]
    known = [(seen, want) for seen, want in pairs if seen is not None and want is not None]
    return bool(known) and all(seen == want for seen, want in known)


def _differs(observed: dict[str, Any], negative: dict[str, Any]) -> bool:
    """Another adapter name than the +none engine's, or the same name with another vendor or device id."""
    if observed.get("adapter") != negative.get("adapter"):
        return True
    pairs = [(_hex(observed.get(key)), _hex(negative.get(key))) for key in ("vendor_id", "device_id")]
    return any(seen is not None and want is not None and seen != want for seen, want in pairs)


def pgrep_pattern(image_name: str) -> str:
    """The image name as a POSIX extended regular expression that matches it literally. It never starts with
    '-', which pgrep would read as its options and stop with its usage (build-115): a leading '-' becomes the
    bracket expression [-]."""
    pattern = "".join("\\" + c if c in ERE_SPECIAL else c for c in image_name)
    return "[-]" + pattern[1:] if pattern.startswith("-") else pattern


def find_pids(host: Any, image_name: str) -> list[int]:
    """Every process whose command line holds the image name (`pgrep -f`, spike-166)."""
    result = host.run(
        [PGREP, "-f", pgrep_pattern(image_name)], host.system_env(), timeout=PROBE_TIMEOUT, mutates=False
    )
    if result.rc != 0:
        return []
    return sorted({int(word) for word in result.stdout.split() if word.isdigit()})


def mapped_images(text: str, marker: str | None = None) -> list[str]:
    """Full paths of the D3DMetal framework images in `vmmap -w` output (paths may hold spaces)."""
    marker = marker or image_marker()
    found: list[str] = []
    for line in text.splitlines():
        at = line.find(marker)
        end = at + len(marker)
        if at < 0 or (end < len(line) and not line[end].isspace()):
            continue
        start = line.rfind(" /", 0, at + 1)
        if start >= 0 and line[start + 1 : end] not in found:
            found.append(line[start + 1 : end])
    return found


def _norm(path: str) -> str:
    return unicodedata.normalize("NFC", path)


def _under(path: str, base: str) -> bool:
    path, base = _norm(path), _norm(base).rstrip("/")
    return path == base or path.startswith(base + "/")


def _vmmap(host: Any, pid: int) -> tuple[bool, list[str]]:
    result = host.run([VMMAP, "-w", str(pid)], host.system_env(), timeout=PROBE_TIMEOUT, mutates=False)
    return (result.ok, mapped_images(result.stdout) if result.ok else [])


def _adapter_signal(
    observed: dict[str, Any], identity: dict[str, Any] | None, negative: dict[str, Any] | None, eid: str
) -> tuple[bool, str]:
    shown = f"{observed.get('adapter')!r} (vendor {observed.get('vendor_id')})"
    if not observed.get("adapter"):
        return False, "the program reported no adapter"
    if identity is not None:
        if same_identity(observed, identity):
            return True, ""
        want = f"{identity['adapter']!r} (vendor {identity['vendor_id']})"
        return False, f"the adapter was {shown}, not D3DMetal's {want}"
    _, gid = layout.split_engine_id(eid)
    if gid is None:
        return False, f"the engine {eid} carries no GPTK, so D3DMetal cannot render on it"
    if negative and negative.get("adapter"):
        if _differs(observed, negative):
            return True, ""
        return False, f"the adapter {shown} is the same as on the +none engine"
    return False, f"GPTK {gid} is not in data/gptk-adapter-identity.json; run selftest --negative-control"


def _images_reason(pids: list[int], images: list[str], image_name: str, eid: str | None) -> str:
    """Why signal 2 is missing, or '' when D3DMetal is mapped."""
    if not pids:
        return f"no process named {image_name} was running"
    if images:
        return ""
    where = ", ".join(str(p) for p in pids)
    return f"vmmap showed no {image_marker()}" + (f" from {eid}" if eid else "") + f" in pid {where}"


def _engine_gptk(eid: str | None) -> str | None:
    """The GPTK id of an engine id; '' when no engine id is known, None for a +none engine."""
    if not eid:
        return ""
    try:
        return layout.split_engine_id(eid)[1]
    except ValueError:
        return ""


def adapter_evidence(
    observed: dict[str, Any], identity: dict[str, Any] | None, eid: str | None, overrides: list[str]
) -> tuple[bool | None, str]:
    """Signal 1 as evidence for a game: True when the adapter its engine log names is D3DMetal's identity on
    record, False when it names another adapter (on a GPTK version not on record: the Mac's own GPU, which
    every path without D3DMetal reports), None when there is nothing to judge: no adapter, a D3DM_* identity
    variable in the environment, or the name alone matching without an id to compare. Then the reason."""
    name = observed.get("adapter")
    if overrides:
        return None, f"{', '.join(overrides)} set: the adapter in the engine log proves nothing"
    if not name:
        return None, "the game wrote no adapter to an engine log, so only D3DMetal in vmmap counts"
    shown = f"{name!r}" + (f" (vendor {observed['vendor_id']})" if observed.get("vendor_id") else "")
    gid = _engine_gptk(eid)
    if gid is None:
        return False, f"the engine {eid} carries no GPTK, so the adapter {shown} is not D3DMetal's"
    if identity is not None:
        if same_identity(observed, identity):
            return True, ""
        if _differs(observed, identity):
            return False, f"the engine log names the adapter {shown}, not D3DMetal's {identity['adapter']!r}"
        return None, f"the engine log names {shown} with no vendor or device id to compare"
    apple = mac_vendor()
    if apple is not None and _hex(observed.get("vendor_id")) == apple:
        return False, f"the engine log names the adapter {shown}: the Mac's own GPU, not D3DMetal"
    version = f"GPTK {gid}" if gid else "this engine's GPTK version"
    return None, f"{version} has no adapter identity on record to compare {shown} with"


def game_verdict(result: dict[str, Any]) -> dict[str, Any]:
    """The proof of a game launch from capture()'s result. `proven` when D3DMetal from the bottle's engine is
    mapped in a process running the game (`images`) and the adapter its engine log names, if it names one,
    is not another adapter (`adapter` True, False or None, see adapter_evidence). `level` is "two-signal"
    when that adapter is D3DMetal's identity too, "images" when D3DMetal in vmmap is the proof, and None when
    D3DMetal is not proven. `adapter_name`, `vendor_id` and `device_id` are what the engine log named."""
    observed = {key: result.get(key) for key in IDENTITY_KEYS}
    eid = result.get("engine")
    pids, found = list(result.get("pids") or []), list(result.get("d3dmetal_images") or [])
    overrides = list(result.get("overrides") or [])
    adapter, why = adapter_evidence(observed, result.get("expected"), eid, overrides)
    images = bool(found)
    proven = images and adapter is not False
    missing = _images_reason(pids, found, str(result.get("image") or "the game"), eid)
    reasons = [text for text in (missing, why) if text]
    return {
        **{key: result.get(key) for key in ("bottle", "engine", "image", "checked_pids", "expected")},
        "pids": pids,
        "d3dmetal_images": found,
        "other_d3dmetal_images": list(result.get("other_d3dmetal_images") or []),
        "adapter_name": observed["adapter"],
        "vendor_id": observed["vendor_id"],
        "device_id": observed["device_id"],
        "images": images,
        "adapter": adapter,
        "signals": int(images) + int(adapter is True),
        "level": ("two-signal" if adapter else "images") if proven else None,
        "proven": proven,
        "reasons": reasons,
    }


def capture(
    ctx: Any,
    bottle_id: str,
    image_name: str,
    *,
    observed: dict[str, Any] | None = None,
    report: str | None = None,
    negative: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Both signals for one running program in a bottle. `observed` (or the program's `report` text) gives
    the adapter it reported; `negative` the identity the +none engine reported, for a GPTK version that is
    not on record; `env` the program's environment, which must hold none of never_set(). Call it while the
    program presents frames."""
    state, host = ctx.state, ctx.host
    eid = bottle.load(state, bottle_id)["engine"]
    if observed is None:
        observed = adapter_from_report(report or "")
    base = os.path.realpath(layout.engine_lib(state.root, eid))
    pids, checked, images, other = find_pids(host, image_name), [], [], []
    for pid in pids:
        ok, paths = _vmmap(host, pid)
        if ok:
            checked.append(pid)
        for path in paths:
            target = images if _under(path, base) else other
            if redact(path, state.home) not in target:
                target.append(redact(path, state.home))
    identity = expected_identity(state.root, eid)
    adapter_ok, adapter_why = _adapter_signal(observed, identity, negative, eid)
    overrides = sorted(set(env or {}) & set(never_set()))
    if overrides:
        adapter_ok, adapter_why = False, f"{', '.join(overrides)} set: the reported adapter proves nothing"
    missing = _images_reason(pids, images, image_name, eid)
    reasons = [text for text in (adapter_why, missing) if text]
    signals = int(adapter_ok) + int(bool(images))
    return {
        "bottle": bottle_id,
        "engine": eid,
        "image": image_name,
        "pids": pids,
        "checked_pids": checked,
        "d3dmetal_images": images,
        "other_d3dmetal_images": other,
        **{key: observed.get(key) for key in IDENTITY_KEYS},
        "expected": identity,
        "overrides": overrides,
        "signal_adapter": adapter_ok,
        "signal_images": bool(images),
        "signals": signals,
        "proven": signals == 2,
        "reasons": reasons,
    }


def negative_control(result: dict[str, Any], identity: dict[str, Any] | None) -> dict[str, Any]:
    """A +none run must not look like D3DMetal: the Mac's own GPU (Apple's vendor id, D-31), not D3DMetal's
    adapter, and no D3DMetal image in a running process (DESIGN 11.4). `identity` is the D3DMetal identity
    of the engine under test, when on record."""
    reasons = []
    observed = {key: result.get(key) for key in IDENTITY_KEYS}
    apple = mac_vendor()
    if not observed["adapter"]:
        reasons.append("the program reported no adapter")
    elif same_identity(observed, identity):
        reasons.append(f"the +none engine reported D3DMetal's adapter {observed['adapter']!r}")
    elif apple is not None and _hex(observed["vendor_id"]) != apple:
        seen = observed["vendor_id"] or "none"
        reasons.append(f"the +none engine reported vendor {seen}, not the Mac's own GPU (vendor {apple})")
    mapped = result.get("d3dmetal_images", []) + result.get("other_d3dmetal_images", [])
    if mapped:
        reasons.append(f"D3DMetal was mapped on the +none engine: {mapped[0]}")
    if not result.get("checked_pids"):
        reasons.append("no running process could be checked with vmmap")
    return {"ok": not reasons, "reasons": reasons, **observed}
