"""Host facts for doctor and setup (DESIGN.md 3.1, 5.5, 5.6): macOS and beta status, CPU, account, memory,
desktop session, free space, the Command Line Tools, Rosetta 2, administrator rights, sudo and the read-only
privacy preflight.

Every probe is read-only (mutates=False, so it runs in dry runs too) and returns a check as doctor lists it:
{"id", "status" (ok, warn, fail or skip), "version", "source", "next_step", ...}. A check that is not ok also
has "message" and "evidence", and "name" (an exit-code name) unless it only informs; require() raises a
failing check as its GameportError. System paths go through the host's test system root (DESIGN.md 2.2).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from typing import Any

from gameport.errors import GameportError, next_step_for
from gameport.log import redact

ARCH = "/usr/bin/arch"
DSEDITGROUP = "/usr/sbin/dseditgroup"
GAME_TEST_TOOL = "/usr/bin/game-test-tool"
ID = "/usr/bin/id"
LAUNCHCTL = "/bin/launchctl"
OSASCRIPT = "/usr/bin/osascript"
PKGUTIL = "/usr/sbin/pkgutil"
SUDO = "/usr/bin/sudo"
SW_VERS = "/usr/bin/sw_vers"
SYSCTL = "/usr/sbin/sysctl"
TRUE = "/usr/bin/true"
UNAME = "/usr/bin/uname"
XCODE_SELECT = "/usr/bin/xcode-select"

MIN_MACOS = (15, 0)  # gptk-28
GAMES_ONLY_MAJOR = 28  # plat-19
MIN_PYTHON = (3, 9)  # DESIGN.md 2.2
RECOMMENDED_MEMORY = 16 * 1024**3  # gptk-28: "16 GB of RAM is recommended"
CLT_RECEIPT = "com.apple.pkg.CLTools_Executables"  # spike-05
ROSETTA_RECEIPT = "com.apple.pkg.RosettaUpdateAuto"  # plat-18
ROSETTA_RUNTIME = "/Library/Apple/usr/libexec/oah/libRosettaRuntime"  # plat-18
DESKTOP_SESSION = "Aqua"  # rel-15
NOT_ADMIN_RC = 67  # plat-34
STAGE0_ENV = "GAMEPORT_STAGE0_INSTALLED"
STAGE0_ITEMS = ("clt", "rosetta", "homebrew")
PROBE_TIMEOUT = 60
# AVAuthorizationStatus, as the SDK's AVCaptureDevice.h numbers it.
MIC_STATUS = {"0": "not determined", "1": "restricted", "2": "denied", "3": "authorized"}
# plat-38: preflights that never prompt. The CoreGraphics functions need bindFunction, and AVFoundation an
# explicit bundle load; "soun" is the audio media type.
PRIVACY_JXA = """ObjC.import("CoreGraphics");
ObjC.bindFunction("CGPreflightScreenCaptureAccess", ["bool", []]);
ObjC.bindFunction("CGPreflightListenEventAccess", ["bool", []]);
var out = {screen: $.CGPreflightScreenCaptureAccess(), listen: $.CGPreflightListenEventAccess()};
if ($.NSBundle.bundleWithPath("/System/Library/Frameworks/AVFoundation.framework").load) {
  out.mic = String($.NSClassFromString("AVCaptureDevice").authorizationStatusForMediaType("soun"));
}
JSON.stringify(out);"""


def make_check(check_id: str, status: str, **fields: Any) -> dict[str, Any]:
    """One doctor check from version, source, name, message, next_step, evidence and extra fields. Unless
    ok it carries name (an exit-code name, or None), message, evidence and that code's next step (whose text a
    next_step string replaces)."""
    name, text, evidence = fields.pop("name", None), fields.pop("next_step", None), fields.pop("evidence", ())
    item = {"id": check_id, "status": status, "version": fields.pop("version", None)}
    item.update(source=fields.pop("source", None), next_step=None)
    if status != "ok":
        item["next_step"] = next_step_for(name, text) if name else None
        item.update(name=name, message=fields.pop("message", None), evidence=[str(line) for line in evidence])
    item.update(fields)
    return item


def _ok(check_id: str, source: str, version: str | None = None, **data: Any) -> dict[str, Any]:
    return make_check(check_id, "ok", version=version, source=source, **data)


def _bad(check_id: str, source: str, name: str | None, message: str, **fields: Any) -> dict[str, Any]:
    status = fields.pop("status", "fail")
    return make_check(check_id, status, source=source, name=name, message=message, **fields)


def require(check: dict[str, Any], *, warn: bool = False) -> dict[str, Any]:
    """Raise a failing check (with warn=True, a named warning too) as its GameportError; else return it."""
    if check.get("name") and (check["status"] == "fail" or (warn and check["status"] == "warn")):
        raise GameportError(
            check["name"],
            check["message"],
            next_step=check["next_step"],
            evidence=check["evidence"],
            data={"check": check["id"]},
        )
    return check


def sys_path(host: Any, path: str) -> str:
    """A system path as this host sees it: below GAMEPORT_TEST_SYSROOT when that test seam is on."""
    return host.sysroot + path


def probe(host: Any, argv: list[str], timeout: float = PROBE_TIMEOUT) -> Any:
    """A read-only system command with the system environment (it runs in dry runs too)."""
    return host.run(argv, host.system_env(), timeout=timeout, mutates=False)


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """'27.3' -> (27, 3); '15' -> (15, 0); text without a leading number -> None."""
    match = re.match(r"\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?", text or "")
    if not match:
        return None
    parts = tuple(int(group) for group in match.groups() if group is not None)
    return parts + (0,) * (2 - len(parts))


def receipt_version(text: str) -> str | None:
    """The version line of `pkgutil --pkg-info=ID` output."""
    match = re.search(r"^version: (\S+)$", text, re.MULTILINE)
    return match.group(1) if match else None


def macos(host: Any) -> dict[str, Any]:
    """host.macos: version and build (sw_vers); a beta, which alone has game-test-tool (plat-20), with its
    game test mode status; a warning from macOS 28 (Rosetta for games only, plat-19); older than 15 fails."""
    version, build = probe(host, [SW_VERS, "--productVersion"]), probe(host, [SW_VERS, "--buildVersion"])
    text = version.stdout.strip() if version.ok else ""
    fields: dict[str, Any] = {
        "version": text or None,
        "build": (build.stdout.strip() if build.ok else "") or None,
    }
    fields["beta"] = os.path.exists(sys_path(host, GAME_TEST_TOOL))
    if fields["beta"]:
        lines = probe(host, [GAME_TEST_TOOL, "status"]).stdout.splitlines()
        fields["game_test_mode"] = [" ".join(line.split()) for line in lines if line.strip()]
    parsed = parse_version(text)
    if parsed is None:
        return _bad("host.macos", "sw_vers", "HOST_UNSUPPORTED", "could not read the macOS version", **fields)
    if parsed < MIN_MACOS:
        message = f"macOS {text} is older than 15.0; gameport needs macOS 15 or later"
        return _bad("host.macos", "sw_vers", "HOST_UNSUPPORTED", message, **fields)
    if parsed[0] >= GAMES_ONLY_MAJOR:
        message = f"from macOS {GAMES_ONLY_MAJOR}, Apple keeps Rosetta only for certain older games"
        return _bad("host.macos", "sw_vers", "HOST_UNSUPPORTED", message, status="warn", **fields)
    return _ok("host.macos", "sw_vers", **fields)


def arch(host: Any) -> dict[str, Any]:
    """host.arch: `uname -m` must be arm64 (Apple silicon, gptk-28)."""
    result = probe(host, [UNAME, "-m"])
    machine = result.stdout.strip() if result.ok else ""
    if machine == "arm64":
        return _ok("host.arch", "uname -m", machine)
    message = f"this Mac reports the CPU type '{machine or 'unknown'}'; gameport needs Apple silicon (arm64)"
    return _bad("host.arch", "uname -m", "HOST_UNSUPPORTED", message, version=machine or None)


def account(host: Any) -> dict[str, Any]:
    """host.user: gameport refuses to run as root, as Homebrew does (plat-10)."""
    result = probe(host, [ID, "-u"])
    uid = result.stdout.strip()
    if not result.ok or not uid.isdigit():
        return _bad("host.user", "id -u", None, "could not read the user id", status="skip")
    if uid == "0":
        message = "gameport must not run as root or under sudo; it asks for a password when a step needs one"
        return _bad("host.user", "id -u", "HOST_UNSUPPORTED", message)
    return _ok("host.user", "id -u", uid=int(uid))


def memory(host: Any) -> dict[str, Any]:
    """host.memory: a warning below the 16 GB Apple recommends for the evaluation environment (gptk-28)."""
    result = probe(host, [SYSCTL, "-n", "hw.memsize"])
    text = result.stdout.strip()
    if not result.ok or not text.isdigit():
        return _bad("host.memory", "sysctl hw.memsize", None, "could not read the memory size", status="skip")
    size = int(text)
    shown = f"{size / 1024**3:.0f} GB"
    if size >= RECOMMENDED_MEMORY:
        return _ok("host.memory", "sysctl hw.memsize", shown, bytes=size)
    message = f"this Mac has {shown} of memory; Apple recommends 16 GB for the Game Porting Toolkit"
    fields = {"version": shown, "bytes": size, "status": "warn"}
    fields["next_step"] = "Close other apps while you play; games may stutter or fail to start."
    return _bad("host.memory", "sysctl hw.memsize", "HOST_UNSUPPORTED", message, **fields)


def session(host: Any) -> dict[str, Any]:
    """host.session: Apple's CLT dialog, launchers and games need the desktop (Aqua) session (rel-15)."""
    result = probe(host, [LAUNCHCTL, "managername"])
    manager = result.stdout.strip() if result.ok else ""
    if manager == DESKTOP_SESSION:
        return _ok("host.session", "launchctl managername", manager)
    message = f"this is not the Mac's desktop session (launchd manager: {manager or 'unknown'})"
    fields = {"version": manager or None, "status": "warn"}
    return _bad("host.session", "launchctl managername", "NEEDS_GUI_SESSION", message, **fields)


def _gb(size: int) -> str:
    return f"{size / 1e9:.1f} GB"


def disk(host: Any, path: str, need: int, *, check_id: str = "host.disk") -> dict[str, Any]:
    """Free space on the volume of path (or of its nearest existing parent) against `need` bytes."""
    free, shown = host.free_bytes(path), redact(path, host.home)
    fields = {"version": _gb(free), "path": shown, "free_bytes": free, "need_bytes": need}
    if free >= need:
        return _ok(check_id, "statvfs", **fields)
    message = f"only {_gb(free)} are free on the volume holding {shown}; {_gb(need)} are needed"
    step = f"Free at least {_gb(need - free)} on the volume holding {shown}, then rerun."
    return _bad(check_id, "statvfs", "DISK_SPACE", message, next_step=step, **fields)


def clt(host: Any) -> dict[str, Any]:
    """clt: `xcode-select -p` names the developer folder; the version is the CLT receipt's (spike-05)."""
    result = probe(host, [XCODE_SELECT, "-p"])
    folder = result.stdout.strip() if result.ok else ""
    if not folder.startswith("/"):
        message = "the Command Line Tools are not installed (xcode-select -p failed)"
        step = "Run ./setup: it opens Apple's dialog for the Command Line Tools."
        return _bad(
            "clt", "xcode-select -p", "CLT_UNAVAILABLE", message, next_step=step, evidence=result.evidence()
        )
    receipt = probe(host, [PKGUTIL, "--pkg-info=" + CLT_RECEIPT])
    version = receipt_version(receipt.stdout) if receipt.ok else None
    return _ok("clt", "xcode-select -p", version, developer_dir=folder)


def _tool(host: Any, clt_check: dict[str, Any], name: str) -> tuple[str, Any]:
    """A CLT tool's path and its `--version` run (None when the file is not executable)."""
    path = clt_check["developer_dir"].rstrip("/") + "/usr/bin/" + name
    return path, _version_run(host, path)


def _version_run(host: Any, path: str) -> Any:
    return probe(host, [path, "--version"]) if os.access(sys_path(host, path), os.X_OK) else None


def python(host: Any, clt_check: dict[str, Any], environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """python: what bin/gameport runs (GAMEPORT_PYTHON, else the CLT's python3) must be Python 3.9+."""
    override = (host.environ if environ is None else environ).get("GAMEPORT_PYTHON")
    if override:
        path, source, result = override, "GAMEPORT_PYTHON", _version_run(host, override)
    elif clt_check["status"] == "ok":
        (path, result), source = _tool(host, clt_check, "python3"), "Command Line Tools"
    else:
        return _bad("python", "Command Line Tools", None, "needs the Command Line Tools", status="skip")
    match = re.search(r"Python (\d+\.\d+(?:\.\d+)?)", (result.stdout + result.stderr) if result else "")
    version = match.group(1) if match else None
    parsed = parse_version(version)
    if result is None or not result.ok or parsed is None or parsed < MIN_PYTHON:
        found = "missing" if result is None else f"Python {version or 'of an unknown version'}"
        message = f"gameport needs Python 3.9 or later, and {path} is {found}"
        return _bad("python", source, "CLT_UNAVAILABLE", message, version=version)
    return _ok("python", source, version, path=path)


def clang(host: Any, clt_check: dict[str, Any]) -> dict[str, Any]:
    """clang: the CLT's clang builds the launcher (DESIGN.md 3.1)."""
    if clt_check["status"] != "ok":
        return _bad("clang", "Command Line Tools", None, "needs the Command Line Tools", status="skip")
    path, result = _tool(host, clt_check, "clang")
    if result is None or not result.ok:
        evidence = result.evidence() if result else []
        message = f"clang is missing or does not run at {path}"
        return _bad("clang", "Command Line Tools", "CLT_UNAVAILABLE", message, evidence=evidence)
    match = re.search(r"clang version (\d+(?:\.\d+)*)", result.stdout)
    return _ok("clang", "Command Line Tools", match.group(1) if match else None)


def rosetta(host: Any) -> dict[str, Any]:
    """rosetta: the three plat-18 checks, run every time because a macOS upgrade removes Rosetta (plat-16)."""
    test = probe(host, [ARCH, "-x86_64", sys_path(host, TRUE)])
    receipt = probe(host, [PKGUTIL, "--pkg-info=" + ROSETTA_RECEIPT])
    runtime = sys_path(host, ROSETTA_RUNTIME)
    parts = {
        "x86_64 program runs": test.ok,
        "receipt": receipt.ok,
        "runtime file": os.path.isfile(runtime) and not os.path.islink(runtime),
    }
    fields = {"version": receipt_version(receipt.stdout) if receipt.ok else None, "checks": parts}
    missing = [part for part, ok in parts.items() if not ok]
    if not missing:
        return _ok("rosetta", "arch, pkgutil", **fields)
    evidence = [f"failed: {', '.join(missing)}", *([] if test.ok else test.excerpt(2))]
    message = "Rosetta 2 is not installed (a macOS upgrade removes it)"
    return _bad("rosetta", "arch, pkgutil", "NEEDS_ROSETTA_LICENSE", message, evidence=evidence, **fields)


def admin(host: Any, user: str | None = None) -> dict[str, Any]:
    """admin: membership of group admin, read without sudo; dseditgroup rc 67 is not a member (plat-34)."""
    if user is None:
        who = probe(host, [ID, "-un"])
        user = who.stdout.strip() if who.ok else ""
        if not user:
            return _bad("admin", "id -un", None, "could not read the account name", status="skip")
    result = probe(host, [DSEDITGROUP, "-o", "checkmember", "-m", user, "admin"])
    if result.ok:
        return _ok("admin", "dseditgroup")
    if result.rc == NOT_ADMIN_RC:
        message = "your account is not an administrator of this Mac"
        return _bad("admin", "dseditgroup", "NOT_ADMIN_ACCOUNT", message, evidence=result.evidence())
    message = f"could not check administrator membership (dseditgroup rc {result.rc})"
    return _bad("admin", "dseditgroup", None, message, status="warn", evidence=result.evidence())


def sudo_cached(host: Any) -> dict[str, Any]:
    """sudo: whether `sudo -n true` runs without a password (plat-33). It never prompts."""
    result = probe(host, [SUDO, "-n", sys_path(host, TRUE)], timeout=30)
    if result.ok:
        return _ok("sudo", "sudo -n true", cached=True)
    message = "sudo has no cached password: " + (result.stderr.strip() or f"rc {result.rc}")
    fields = {"status": "warn", "evidence": result.evidence(), "cached": False}
    return _bad("sudo", "sudo -n true", "NEEDS_ADMIN_PASSWORD", message, **fields)


def privacy(host: Any) -> dict[str, Any]:
    """privacy: Screen Recording, Input Monitoring and microphone state of the app gameport runs in, from a
    JXA preflight that never prompts (plat-38). Information only: it never fails."""
    result = probe(host, [OSASCRIPT, "-l", "JavaScript", "-e", PRIVACY_JXA])
    lines = result.stdout.strip().splitlines() if result.ok else []
    try:
        data = json.loads(lines[-1]) if lines else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("screen"), bool):
        message = "the read-only privacy preflight did not run"
        return _bad("privacy", "osascript", None, message, status="skip", evidence=result.evidence())
    listen = data.get("listen") if isinstance(data.get("listen"), bool) else None
    mic = str(data.get("mic", ""))
    fields = {
        "screen_recording": data["screen"],
        "input_monitoring": listen,
        "microphone": MIC_STATUS.get(mic, mic or None),
    }
    return _ok("privacy", "osascript", **fields)


def require_screen_recording(check: dict[str, Any]) -> dict[str, Any]:
    """Before a screenshot: NEEDS_SCREEN_RECORDING (17) unless the privacy preflight says it is granted."""
    if check.get("screen_recording") is True:
        return check
    raise GameportError(
        "NEEDS_SCREEN_RECORDING",
        "the app gameport runs in may not record the screen, so no screenshot can be taken",
        evidence=[f"Screen Recording preflight: {check.get('screen_recording')}"],
    )


def stage0_installed(environ: Mapping[str, str]) -> dict[str, str]:
    """What ./setup installed in this run, from GAMEPORT_STAGE0_INSTALLED ("clt rosetta:prompt homebrew"):
    {"clt": "", "rosetta": "prompt", "homebrew": ""}; Rosetta's value says how its licence was accepted."""
    items: dict[str, str] = {}
    for token in (environ.get(STAGE0_ENV) or "").split():
        name, _, detail = token.partition(":")
        if name in STAGE0_ITEMS:
            items[name] = detail
    return items


def host_checks(
    host: Any, *, environ: Mapping[str, str] | None = None, disk_path: str | None = None, disk_need: int = 0
) -> list[dict[str, Any]]:
    """The host checks in dependency order, as doctor lists them; privacy() never fails, so it is apart."""
    checks = [macos(host), arch(host), account(host), memory(host), session(host)]
    if disk_path is not None:
        checks.append(disk(host, disk_path, disk_need))
    tools = clt(host)
    return [*checks, tools, python(host, tools, environ), clang(host, tools), rosetta(host)]
