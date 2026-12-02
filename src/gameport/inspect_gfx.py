"""Graphics APIs, the backend recommendation (DESIGN 8.3) and DLL override risk (DESIGN 8.4).

The API set is the union of the graphics imports and delay imports of the main executable and of the DLLs it
imports from its own folder, one level deep (compat-39). Several D3D generations are reported as candidates
with their sources, not as a verdict. Graphics DLLs those files only name in their data (loaded by name at run
time, as a Unity player loads d3d11.dll, build-103) are sources too, "named"; the backend counts a named
Direct3D 11 or 12 only when nothing imports Direct3D 9 or older, or a modern Direct3D (D-40).
"""

from __future__ import annotations

import re
from typing import Any, Callable

from gameport import layout, rules
from gameport.inspect_rank import api_names, beside, dll_stem, folder_of, imported_neighbours
from gameport.inspect_walk import Walk

MODERN = {"d3d11", "d3d12"}
D3D10 = {"d3d10", "d3d10_1"}
LEGACY = {"d3d9", "d3d8", "ddraw", "opengl32"}
OLD_D3D = LEGACY - {"opengl32"}
NAMED = "named"


def sources(main: dict[str, Any], examined: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """[{api, file, how: import|delay import|named}] for the main exe and its same-folder DLL imports;
    "named" is a graphics DLL the file names in its data without importing it."""
    apis = api_names()
    found = []
    for info in [main, *imported_neighbours(main, examined)]:
        own = set()
        for how, key in (("import", "imports"), ("delay import", "delay_imports")):
            for dll in info.get(key) or []:
                if dll_stem(dll) in apis:
                    found.append({"api": dll_stem(dll), "file": info["relpath"], "how": how})
                    own.add(dll_stem(dll))
        for stem in info.get("named_dlls") or []:
            if stem in apis and stem not in own:
                found.append({"api": stem, "file": info["relpath"], "how": NAMED})
    return found


def _named_modern(found: list[dict[str, str]]) -> tuple[set[str], str]:
    """The modern Direct3D APIs counted from names alone, and the reason; none when an import already
    settles the generation (a Direct3D 9-or-older or a modern Direct3D import)."""
    imported = {s["api"] for s in found if s["how"] != NAMED}
    named = sorted({s["api"] for s in found if s["how"] == NAMED} & MODERN)
    if not named or imported & (MODERN | OLD_D3D):
        return set(), ""
    files = sorted({s["file"] for s in found if s["how"] == NAMED and s["api"] in named})
    dlls, them = " and ".join(f"{api}.dll" for api in named), "them" if len(named) > 1 else "it"
    return set(
        named
    ), f"; {', '.join(files)} names {dlls} without importing {them}, so it loads {them} at run time"


def graphics(
    main: dict[str, Any] | None,
    examined: dict[str, dict[str, Any]],
    walk: Walk,
    examine: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """DESIGN 8.6 graphics{apis, sources, candidates, agility_sdk, proxy_dlls, hints}."""
    data = rules.data_file("markers.json")["graphics"]
    paths = [f.rel for f in walk.files]
    hints = []
    for hint in data.get("hints", []):
        hits = [p for p in paths if any(re.search(rx, p, re.IGNORECASE) for rx in hint["any"])]
        if hits:
            hints.append(
                {
                    "id": hint["id"],
                    "files": hits[: rules.MAX_EVIDENCE],
                    "meaning": hint["label"],
                    "source": hint["source"],
                }
            )
    if main is None:
        return {
            "apis": [],
            "sources": [],
            "candidates": [],
            "agility_sdk": None,
            "proxy_dlls": [],
            "hints": hints,
        }
    found = sources(main, examined)
    apis = sorted({s["api"] for s in found})
    generations = sorted(a for a in apis if a != "dxgi")
    agility = main.get("agility_sdk")
    if agility is not None:
        local = beside(main["relpath"], "D3D12/D3D12Core.dll").lower()
        agility = dict(
            agility, dll=next((p for p in paths if p.lower() == local), None), source=data["agility_source"]
        )
    return {
        "apis": apis,
        "sources": found,
        "candidates": generations if len(generations) > 1 else [],
        "agility_sdk": agility,
        "proxy_dlls": proxy_dlls(main, walk, examined, examine),
        "hints": hints,
    }


def proxy_dlls(
    main: dict[str, Any],
    walk: Walk,
    examined: dict[str, dict[str, Any]],
    examine: Callable[[str], dict[str, Any]],
) -> list[dict[str, Any]]:
    """d3d8 ... dxgi DLLs beside the main exe whose CompanyName is not Microsoft's or that have no version
    resource: Wine loads them before its own, so with d3dmetal they get an `=b` override (compat-42)."""
    risk = rules.data_file("markers.json")["override_risk"]
    names = set(risk["dlls"])
    prefix = risk["microsoft_prefix"].lower()
    folder = folder_of(main["relpath"])
    found = []
    for entry in walk.files:
        if entry.folder != folder or entry.ext != "dll" or dll_stem(entry.name) not in names:
            continue
        info = examined.get(entry.rel) or examine(entry.rel)
        version = info.get("version") if info.get("format") == "pe" else None
        company = (version or {}).get("CompanyName")
        if version and company is None:
            continue
        if company and company.lower().startswith(prefix):
            continue
        reason = f"CompanyName is {company!r}, not Microsoft's" if company else "it has no version resource"
        found.append(
            {
                "relpath": entry.rel,
                "company": company,
                "product": (version or {}).get("ProductName"),
                "dxvk": company == risk["dxvk_company"],
                "reason": reason,
                "override": f"{dll_stem(entry.name)}=b",
            }
        )
    return found


def _row(apis: set[str], load_time: set[str], bits: int | None, gptk: bool) -> tuple[str, str, str, str]:
    """(recommended, engine kind "gptk" or "none", renderer, why): the DESIGN 8.3 table, top row first."""
    if bits == 32:
        if apis & (D3D10 | {"d3d11"}):
            return (
                "dxvk",
                "none",
                "DXVK x32",
                "a 32-bit game: D3DMetal has no 32-bit DLLs (gptk-42); DXVK x32 (perf-n09)",
            )
        return (
            "wined3d",
            "none",
            "wined3d",
            "a 32-bit game: D3DMetal has no 32-bit DLLs (gptk-42); Wine's renderer",
        )
    if load_time & D3D10:
        return (
            "dxvk",
            "none",
            "DXVK",
            "it imports d3d10, and Apple's d3d10.dll exports only 2 functions (gptk-43)",
        )
    if apis & MODERN and gptk:
        return "d3dmetal", "gptk", "D3DMetal", "64-bit Direct3D 11/12 runs on Apple's D3DMetal"
    if apis & MODERN:
        why = "no GPTK is imported, so the recipe is provisional: "
        if "d3d11" in apis:
            return (
                "dxvk",
                "none",
                "DXVK",
                why + "Direct3D 11 goes to DXVK's d3d11 and d3d10core, never dxgi (perf-n09)",
            )
        return "wined3d", "none", "vkd3d", why + "Direct3D 12 goes to Wine's built-in vkd3d"
    if apis & LEGACY:
        why = "Direct3D 9 or older, or OpenGL: Wine's renderer, through Apple's OpenGL 4.1 (stores-17)"
        return "wined3d", "none", "wined3d", why
    if gptk:
        return (
            "d3dmetal",
            "gptk",
            "D3DMetal",
            "no Direct3D or OpenGL import was found, so D3DMetal is a guess",
        )
    return "wined3d", "none", "wined3d", "no Direct3D or OpenGL import was found, so this is a guess"


def backend(
    main: dict[str, Any] | None, found: list[dict[str, str]], default_engine: str | None
) -> dict[str, Any]:
    """DESIGN 8.3 for `backend: auto`: {recommended, engine, renderer, why, provisional, guess}; the engine id
    comes from the configured default engine (layout.engine_id), or is None before setup made one."""
    result: dict[str, Any] = {
        "recommended": None,
        "engine": None,
        "renderer": None,
        "why": "",
        "provisional": False,
        "guess": False,
    }
    if main is None or main.get("machine") not in ("i386", "x86_64"):
        result["why"] = "decided once the main program is known" if main is None else "unsupported machine"
        return result
    runtime = gptk = None
    if default_engine:
        try:
            runtime, gptk = layout.split_engine_id(default_engine)
        except ValueError:
            runtime = None
    by_name, named_why = _named_modern(found)
    apis = {s["api"] for s in found if s["how"] != NAMED} | by_name
    load_time = {s["api"] for s in found if s["how"] == "import"}
    recommended, kind, renderer, why = _row(apis, load_time, main.get("bits"), bool(runtime and gptk))
    why += named_why
    engine = None
    if runtime:
        engine = layout.engine_id(runtime, gptk if kind == "gptk" else None)
    else:
        why += "; no default engine is chosen yet (run setup)"
    result.update(recommended=recommended, engine=engine, renderer=renderer, why=why)
    result.update(provisional="provisional" in why, guess="guess" in why)
    return result
