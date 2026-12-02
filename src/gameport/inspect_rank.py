"""Main-executable ranking (DESIGN 8.2): scores come from data/main-exe.json, layout rules from
data/engines.json, folder names from data/markers.json; nothing here knows a game or an engine."""

from __future__ import annotations

import fnmatch
import re
from typing import Any, Callable

from gameport import rules
from gameport.inspect_walk import Walk

CANDIDATE_FIELDS = ("machine", "pe", "subsystem", "imports", "delay_imports", "exports", "clr", "version")


def api_names() -> set[str]:
    return set(rules.data_file("markers.json")["graphics"]["apis"])


def dll_stem(name: str) -> str:
    low = name.lower()
    return low[:-4] if low.endswith(".dll") else low


def own_apis(info: dict[str, Any]) -> set[str]:
    apis = api_names()
    return {
        dll_stem(d)
        for key in ("imports", "delay_imports")
        for d in info.get(key) or []
        if dll_stem(d) in apis
    }


def folder_of(rel: str) -> str:
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def beside(rel: str, name: str) -> str:
    folder = folder_of(rel)
    return f"{folder}/{name}" if folder else name


def imported_neighbours(info: dict[str, Any], examined: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The examined DLLs that info imports (normal or delay-loaded) from its own folder, one level deep."""
    by_lower = {rel.lower(): item for rel, item in examined.items()}
    found = []
    for key in ("imports", "delay_imports"):
        for dll in info.get(key) or []:
            item = by_lower.get(beside(info["relpath"], dll).lower())
            if item is not None and item not in found:
                found.append(item)
    return found


def _squash(text: str) -> str:
    return rules.normalise_title(text).replace(" ", "")


def resembles(name: str, folder_name: str) -> bool:
    a, b = _squash(name), _squash(folder_name)
    return len(a) >= 3 and len(b) >= 3 and (a in b or b in a)


def _layout(rel: str, files: set[str], dirs: set[str]) -> bool:
    stem = rel.rsplit(".", 1)[0]
    for engine in rules.data_file("engines.json").get("engines", []):
        for rule in engine.get("layout", []):
            kind = rule["kind"]
            if kind == "data_sibling" and (stem + rule["suffix"]).lower() in dirs:
                return True
            if kind == "path" and re.search(rule["pattern"], rel, re.IGNORECASE):
                return True
            if kind == "pack_sibling" and (stem + rule["extension"]).lower() in files:
                return True
    return False


def signal_tests(
    walk: Walk, meta: dict[str, Any], examined: dict[str, dict[str, Any]], folder_name: str
) -> dict[str, Callable[[dict[str, Any]], bool]]:
    files = {f.rel.lower() for f in walk.files}
    dirs = {d.lower() for d in walk.dirs}
    markers = rules.data_file("markers.json")
    redist = {name.lower() for name in markers.get("redist_folders", [])}
    patterns = rules.data_file("main-exe.json")["signals"]["demoted_name"]["patterns"]
    lowered = {
        key: {p.lower() for p in meta.get(key, [])}
        for key in ("gog_primary", "eos_protected", "shortcut_targets")
    }

    def stem(info: dict[str, Any]) -> str:
        return info["relpath"].rsplit("/", 1)[-1].rsplit(".", 1)[0]

    def graphics(info: dict[str, Any]) -> bool:
        return bool(own_apis(info)) or any(own_apis(dll) for dll in imported_neighbours(info, examined))

    def like_folder(info: dict[str, Any]) -> bool:
        product = (info.get("version") or {}).get("ProductName") or ""
        return resembles(stem(info), folder_name) or (bool(product) and resembles(product, folder_name))

    return {
        "gog_primary": lambda i: i["relpath"].lower() in lowered["gog_primary"],
        "eos_protected": lambda i: i["relpath"].lower() in lowered["eos_protected"],
        "engine_layout": lambda i: _layout(i["relpath"], files, dirs),
        "shortcut_target": lambda i: i["relpath"].lower() in lowered["shortcut_targets"],
        "gui": lambda i: i.get("subsystem") == "gui",
        "x86_64": lambda i: i.get("machine") == "x86_64",
        "graphics_import": graphics,
        "name_like_folder": like_folder,
        "top_level": lambda i: "/" not in i["relpath"],
        "demoted_name": lambda i: any(fnmatch.fnmatchcase(stem(i).lower(), p) for p in patterns),
        "console": lambda i: i.get("subsystem") == "console",
        "redist_folder": lambda i: any(part.lower() in redist for part in i["relpath"].split("/")[:-1]),
    }


def is_candidate(info: dict[str, Any]) -> bool:
    """A .exe whose PE headers were read (a machine is known) and that is not a DLL image."""
    readable = info.get("format") == "pe" and bool(info.get("machine"))
    return readable and not info.get("dll") and info["relpath"].lower().endswith(".exe")


def rank(
    walk: Walk, meta: dict[str, Any], examined: dict[str, dict[str, Any]], folder_name: str
) -> dict[str, Any]:
    """{candidates: [ranked, best first], main_exe, ambiguous, margin} over the examined .exe files."""
    data = rules.data_file("main-exe.json")
    margin = int(data.get("margin", 15))
    tests = signal_tests(walk, meta, examined, folder_name)
    ranked = []
    for info in (i for i in examined.values() if is_candidate(i)):
        score, reasons = 0, []
        for name, signal in data["signals"].items():
            if name not in tests:
                raise rules.data_error(rules.MAIN_EXE_FILE, f"unknown signal {name}")
            if tests[name](info):
                score += int(signal["score"])
                reasons.append(f"{int(signal['score']):+d} {signal['about']}")
        item = {"relpath": info["relpath"], **{k: info.get(k) for k in CANDIDATE_FIELDS}}
        item.update(score=score, reasons=reasons)
        ranked.append(item)
    ranked.sort(key=lambda c: (-c["score"], c["relpath"].count("/"), c["relpath"].lower()))
    ambiguous = len(ranked) > 1 and ranked[0]["score"] - ranked[1]["score"] < margin
    main = ranked[0]["relpath"] if ranked and not ambiguous else None
    return {"candidates": ranked, "main_exe": main, "ambiguous": ambiguous, "margin": margin}
