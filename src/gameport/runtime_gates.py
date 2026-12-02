"""What a Wine runtime needs before gameport installs or uses it (DESIGN 3.1, 3.4; RUNTIME_INCOMPATIBLE 56).

GPTK 4.0b3 looks up ntdll's `__wine_unix_call_dispatcher` at run time and needs winemac's `_macdrv_functions`
(rt-38, gptk-19, gptk-20); an import-table check cannot see either, so both exports are read directly. The
media check is the bundled GStreamer's MP4 demuxer plus an H.264 and an AAC decoder (unity rec 1, unity-39).
"""

from __future__ import annotations

import importlib
import os
import plistlib
import struct
from dataclasses import dataclass, field
from typing import Any

from gameport import macho
from gameport.errors import GameportError

NTDLL_DLL = "wine/lib/wine/x86_64-windows/ntdll.dll"
NTDLL_SO = "wine/lib/wine/x86_64-unix/ntdll.so"
WINEMAC_SO = "wine/lib/wine/x86_64-unix/winemac.so"
WINE_LOADER = "wine/lib/wine/x86_64-unix/wine"
KEY_FILES = (
    "wine/bin/wine", "wine/bin/wineserver", NTDLL_DLL, NTDLL_SO, WINEMAC_SO,
    "dxvk/x64/d3d11.dll", "dxvk/x64/d3d10core.dll",
)  # fmt: skip
DISPATCHER = "__wine_unix_call_dispatcher"
MACDRV = "_macdrv_functions"
ADDONS = (("wine/share/wine/mono", "wine-mono-"), ("wine/share/wine/gecko", "wine-gecko-"))
XCODE_SELECT = "/usr/bin/xcode-select"
PE_AMD64 = 0x8664
DISPATCHER_GATE = "ntdll_exports___wine_unix_call_dispatcher"
MACDRV_GATE = "winemac_exports__macdrv_functions"
PLIST_GATE = "plist_gptkCapable"
MEDIA_GATE = "gstreamer_media"


@dataclass
class Gate:
    name: str
    ok: bool
    detail: str
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


def clt_tool(host: Any, name: str) -> str:
    """A Command Line Tools program by its real path (`$(xcode-select -p)/usr/bin/<name>`), never the shim."""
    result = host.run([XCODE_SELECT, "-p"], host.system_env(), mutates=False)
    folder = result.stdout.strip()
    path = os.path.join(folder, "usr", "bin", name)
    if not result.ok or not folder.startswith("/") or not os.path.exists(path):
        raise GameportError(
            "CLT_UNAVAILABLE",
            f"the Command Line Tools' {name} is missing",
            evidence=result.evidence(2) if not result.ok else [f"not found: {path}"],
        )
    return path


def pe_export_names(data: bytes) -> set[str]:
    """Export names of a PE image, from the inspection module's reader; its PEError becomes ValueError."""
    module = importlib.import_module("gameport.pe")
    unreadable = getattr(module, "PEError", ValueError)
    try:
        return {str(name) for name in module.export_names(data)}
    except unreadable as exc:
        raise ValueError(str(exc)) from exc


def pe_machine(data: bytes) -> int | None:
    """The COFF machine field of a PE image, or None when data is not one."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if offset + 6 > len(data) or data[offset : offset + 4] != b"PE\0\0":
        return None
    return int(struct.unpack_from("<H", data, offset + 4)[0])


def nm_exports(host: Any, path: str) -> list[str]:
    """Defined external symbols (`nm -gU`), the last field of each line."""
    result = host.run([clt_tool(host, "nm"), "-gU", path], host.system_env(), mutates=False)
    if not result.ok:
        raise GameportError(
            "RUNTIME_INCOMPATIBLE", f"nm could not read {os.path.basename(path)}", evidence=result.evidence()
        )
    return [line.split()[-1] for line in result.stdout.splitlines() if line.split()]


def read_version_plist(path: str) -> dict[str, Any]:
    try:
        with open(path, "rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _key_files(top: str) -> Gate:
    missing = [rel for rel in KEY_FILES if not os.path.exists(os.path.join(top, rel))]
    return Gate("files", not missing, "key files present" if not missing else "key files missing", missing)


def _dispatcher(top: str) -> Gate:
    with open(os.path.join(top, NTDLL_DLL), "rb") as handle:
        data = handle.read()
    try:
        names = pe_export_names(data)
    except ValueError as exc:
        return Gate(DISPATCHER_GATE, False, "ntdll.dll is not a readable PE image", [str(exc)])
    ok = DISPATCHER in names
    detail = f"ntdll.dll {'exports' if ok else 'does not export'} {DISPATCHER}"
    return Gate(DISPATCHER_GATE, ok, detail, [] if ok else [f"{len(names)} exports, none named {DISPATCHER}"])


def _macdrv(host: Any, top: str) -> Gate:
    ok = MACDRV in nm_exports(host, os.path.join(top, WINEMAC_SO))
    return Gate(MACDRV_GATE, ok, f"winemac.so {'exports' if ok else 'does not export'} {MACDRV}")


def _arch(top: str) -> Gate:
    problems = []
    for rel in (WINE_LOADER, NTDLL_SO, WINEMAC_SO):
        header = macho.read(os.path.join(top, rel))
        if header is None or not header.x86_64:
            problems.append(f"{rel}: {'not Mach-O' if header is None else ', '.join(header.archs)}")
    with open(os.path.join(top, NTDLL_DLL), "rb") as handle:
        machine = pe_machine(handle.read(4096))
    if machine != PE_AMD64:
        problems.append(f"{NTDLL_DLL}: PE machine {machine if machine is None else hex(machine)}, not x86_64")
    return Gate("arch", not problems, "x86_64 Wine" if not problems else "wrong architecture", problems)


def _media(top: str, media: dict[str, Any]) -> Gate:
    folder = os.path.join(top, "wine", media.get("plugins_dir", "lib/gstreamer-1.0"))
    present = set(os.listdir(folder)) if os.path.isdir(folder) else set()
    problems = [f"missing {name}" for name in media.get("required", []) if name not in present]
    for role in ("h264_any", "aac_any"):
        if not present & set(media.get(role, [])):
            problems.append(
                f"no {role.split('_')[0].upper()} decoder (one of {', '.join(media.get(role, []))})"
            )
    detail = f"{len(present)} GStreamer plug-ins" + ("" if not problems else "; media plug-ins missing")
    return Gate(MEDIA_GATE, not problems, detail, problems)


def _addons(top: str) -> Gate:
    problems = []
    for rel, prefix in ADDONS:
        folder = os.path.join(top, rel)
        names = os.listdir(folder) if os.path.isdir(folder) else []
        if not any(name.startswith(prefix) for name in names):
            problems.append(f"no {prefix}* in {rel}")
    return Gate(
        "mono_gecko",
        not problems,
        "wine-mono and wine-gecko present" if not problems else "add-ons missing",
        problems,
    )


def _plist(version: dict[str, Any]) -> Gate:
    ok = version.get("gptkCapable") is True
    return Gate(PLIST_GATE, ok, f"gptkCapable is {version.get('gptkCapable')!r}")


def check(
    host: Any, top: str, row: dict[str, Any], media: dict[str, Any], version: dict[str, Any]
) -> list[Gate]:
    """Every gate for the normalised runtime tree at top (wine/, dxvk/, dxmt/). Gates the pin row sets to
    false are skipped; the key files, architecture and wine-mono/gecko checks always run."""
    wanted = row.get("gates", {})
    files = _key_files(top)
    if not files.ok:
        return [files]
    gates = [files, _arch(top), _addons(top)]
    if wanted.get(DISPATCHER_GATE, True):
        gates.append(_dispatcher(top))
    if wanted.get(MACDRV_GATE, True):
        gates.append(_macdrv(host, top))
    if wanted.get(PLIST_GATE, True):
        gates.append(_plist(version))
    if wanted.get(MEDIA_GATE, True):
        gates.append(_media(top, media))
    return gates


def export_gates(host: Any, top: str, *, key_files: bool = True) -> list[Gate]:
    """The two exports GPTK needs: re-checked on an engine after the overlay (DESIGN 6.4 step 4), and by
    tools/pin-runtime.py on the three files it extracts (key_files=False)."""
    files = _key_files(top) if key_files else Gate("files", True, "not checked")
    return [files] if not files.ok else [_dispatcher(top), _macdrv(host, top)]


def require(gates: list[Gate], runtime_id: str) -> None:
    failed = [gate for gate in gates if not gate.ok]
    if failed:
        evidence = [f"{gate.name}: {gate.detail}" for gate in failed]
        evidence += [f"  {line}" for gate in failed for line in gate.evidence[:5]]
        raise GameportError(
            "RUNTIME_INCOMPATIBLE",
            f"the runtime {runtime_id} cannot run GPTK 4: " + ", ".join(gate.name for gate in failed),
            evidence=evidence,
            data={"gates": [gate.as_dict() for gate in gates]},
        )
