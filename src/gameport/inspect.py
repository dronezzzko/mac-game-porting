"""gameport inspect's pipeline (DESIGN 8.1): read-only and generic; all knowledge is in data/ files.

inspect_folder() walks a game folder and returns the `gameport.inspect/1` report (DESIGN 8.6);
inspect_resolved() starts from a paths.Resolved (a folder, a game .exe or an installer). detect_installer()
(DESIGN 7.5) is re-exported here for the installer module. Nothing here writes, runs a program from the
folder, or follows a symbolic link.
"""

from __future__ import annotations

import collections
import os
import posixpath
import re
import time
from typing import Any, Callable

from gameport import inspect_engine, inspect_gfx, inspect_meta, inspect_pe, inspect_rank, inspect_walk, rules
from gameport import verdict as verdicts
from gameport.errors import GameportError
from gameport.host import Host
from gameport.inspect_installer import detect_installer
from gameport.log import redact

__all__ = ["SCHEMA", "detect_installer", "inspect_folder", "inspect_resolved"]

SCHEMA = "gameport.inspect/1"
WALK_SECONDS = 30.0
PE_SECONDS = 30.0
Chooser = Callable[[str, list[dict[str, str]]], str]


def _named(walk: inspect_walk.Walk, hits: dict[str, list[str]]) -> set[str]:
    """DLLs the rule lists name, which the PE pass always reads (DESIGN 8.1 step 5)."""
    markers = rules.data_file("markers.json")
    engines = rules.data_file("engines.json").get("engines", [])
    patterns = [p for item in markers["files"] for p in item.get("any", []) + item.get("all", [])]
    patterns += [p for engine in engines for p in engine.get("files", [])]
    patterns += [rf"(?:^|/){re.escape(e['version']['file'])}$" for e in engines if e.get("version")]
    patterns += [rf"(?:^|/){re.escape(name)}\.dll$" for name in markers["override_risk"]["dlls"]]
    named = {p for evidence in hits.values() for p in evidence if p.lower().endswith(".dll")}
    return named | {rel for rel in inspect_pe.named_paths(walk, patterns) if rel.lower().endswith(".dll")}


def _redists(paths: list[str]) -> list[dict[str, Any]]:
    found = []
    for item in rules.data_file("markers.json").get("redists", []):
        hits = [p for p in paths if any(re.search(rx, p, re.IGNORECASE) for rx in item["any"])]
        if hits:
            found.append(
                {
                    "id": item["id"],
                    "label": item["label"],
                    "paths": hits[: rules.MAX_EVIDENCE],
                    "action": item["action"],
                    "source": item["source"],
                }
            )
    return found


def _executables(examined: dict[str, dict[str, Any]]) -> dict[str, Any]:
    exes = {rel: info for rel, info in examined.items() if rel.lower().endswith(".exe")}
    summary: dict[str, Any] = {"pe": sum(1 for i in exes.values() if i.get("format") == "pe")}
    for kind in ("ne", "dos", "le", "lx"):
        summary[kind] = sorted(rel for rel, i in exes.items() if i.get("format") == kind)[:20]
    summary["le"] = summary.pop("le") + summary.pop("lx")
    summary["unreadable"] = sorted(rel for rel, i in exes.items() if i.get("error"))[:20]
    return summary


def _plan_preview(folder: str, root: str | None, copy_bytes: int) -> dict[str, Any]:
    preview: dict[str, Any] = {"copy_bytes": copy_bytes, "same_volume": None, "free_bytes": None}
    if not root:
        return preview
    probe = os.path.abspath(root)
    while not os.path.exists(probe):
        probe = os.path.dirname(probe)
    try:
        preview["same_volume"] = os.stat(folder).st_dev == os.stat(probe).st_dev
        preview["free_bytes"] = Host.free_bytes(probe)
    except OSError:
        pass
    return preview


def _preselect(folder: str, rel: str, entries: dict[str, inspect_walk.FileEntry]) -> str:
    """The .exe the caller named, as spelled on disk; it is read even when a --max-files limit stopped the
    walk before it, but only if it is a regular file inside the folder (no "..", no link out of it)."""
    normal = posixpath.normpath(rel)
    if normal in entries:
        return normal
    spelled = {key.lower(): key for key in entries}.get(normal.lower())
    if spelled:
        return spelled
    path = inspect_walk.join(folder, normal)
    top = os.path.realpath(folder).rstrip("/") + "/"
    inside = not normal.startswith(("/", "../")) and normal not in (".", "..")
    real = os.path.realpath(path)
    if not inside or os.path.islink(path) or not real.startswith(top) or not os.path.isfile(real):
        raise GameportError(
            "PATH_NOT_FOUND", f"{rel} is not a file inside the game folder", evidence=[f"given: {rel}"]
        )
    entries[normal] = inspect_walk.FileEntry(normal, os.lstat(path).st_size, normal.count("/"))
    return normal


def _found(walk: inspect_walk.Walk) -> str:
    counts = collections.Counter(f.ext or "(no extension)" for f in walk.files)
    return (
        ", ".join(f".{ext} x{n}" if ext[0] != "(" else f"{ext} x{n}" for ext, n in counts.most_common(5))
        or "nothing"
    )


def inspect_folder(
    folder: str,
    *,
    preselected: str | None = None,
    max_files: int | None = None,
    root: str | None = None,
    home: str | None = None,
    default_engine: str | None = None,
    clock: Callable[[], float] = time.monotonic,
    fs: Any = None,
) -> dict[str, Any]:
    """The DESIGN 8.6 report for a game folder; preselected is the relative path of a given game .exe, which
    must be a file inside the folder (else PATH_NOT_FOUND, 30)."""
    walk = inspect_walk.walk(folder, max_files=max_files, seconds=WALK_SECONDS, clock=clock, fs=fs, home=home)
    paths = walk.paths()
    hits = rules.steamdb().match(paths)
    deduce_rules = rules.data_file("engines.json").get("deduce", [])
    deduced = rules.deduce(set(hits), [f.rel for f in walk.files], deduce_rules) if hits else None
    meta = inspect_meta.read_metadata(walk)
    examined, cut = inspect_pe.pe_pass(walk, _named(walk, hits), seconds=PE_SECONDS, clock=clock)
    entries = {f.rel: f for f in walk.files}
    if preselected:
        preselected = _preselect(folder, preselected, entries)
    if preselected and preselected not in examined:
        examined[preselected] = inspect_pe.examine(folder, entries[preselected])
    ranking = inspect_rank.rank(walk, meta, examined, os.path.basename(folder.rstrip("/")))
    if preselected:
        ranking.update(main_exe=preselected, ambiguous=False)
    main = examined.get(ranking["main_exe"]) if ranking["main_exe"] else None

    def examine(rel: str) -> dict[str, Any]:
        return inspect_pe.examine(folder, entries[rel])

    if main:
        for info in [main, *inspect_rank.imported_neighbours(main, examined)]:
            if info["relpath"] in entries:
                info["named_dlls"] = inspect_pe.named_dlls(
                    folder, entries[info["relpath"]], inspect_rank.api_names()
                )
    sources = inspect_gfx.sources(main, examined) if main else []
    markers = verdicts.collect_markers(hits, paths, examined)
    product = ((main or {}).get("version") or {}).get("ProductName")
    titles = [*meta["titles"], product, os.path.basename(folder.rstrip("/"))]
    epic = [e["CatalogNamespace"] for e in meta["egstore"] if isinstance(e.get("CatalogNamespace"), str)]
    awacy = rules.awacy().lookup(steam=meta["steam_appids"], epic=epic, titles=[t for t in titles if t])
    truncated = [*walk.truncated, *(["the PE pass stopped at its time budget"] if cut else [])]
    return {
        "schema": SCHEMA,
        "kind": "folder",
        "folder": folder,
        "installer": None,
        "candidates": ranking["candidates"],
        "main_exe": ranking["main_exe"],
        "ambiguous": ranking["ambiguous"],
        "graphics": inspect_gfx.graphics(main, examined, walk, examine),
        "engine": inspect_engine.detect(walk, hits, deduced, examined),
        "redists": _redists(paths),
        "markers": markers,
        "metadata": {
            k: meta[k] for k in ("gog", "eos_protected", "egstore", "steam_appids", "shortcuts", "problems")
        },
        "awacy": awacy or {"match": None, "by": None, "status": None, "anticheats": [], "meaning": "Linux"},
        "verdict": verdicts.verdict(markers, awacy),
        "backend": inspect_gfx.backend(main, sources, default_engine),
        "bitness": main.get("bits") if main else None,
        "executables": _executables(examined),
        "plan_preview": _plan_preview(folder, root, walk.total_bytes),
        "limits": {
            "files_scanned": walk.entries,
            "truncated": bool(truncated),
            "why": truncated,
            "max_files": max_files or inspect_walk.MAX_ENTRIES,
            "max_depth": inspect_walk.MAX_DEPTH,
            "pe_files_read": len(examined),
            "links_not_followed": walk.links,
            "unreadable": walk.unreadable,
            "found": _found(walk),
        },
    }


def _installer_report(path: str, installer: dict[str, Any], *, root: str | None) -> dict[str, Any]:
    folder, name = os.path.split(path)
    entry = inspect_walk.FileEntry(name, os.path.getsize(path), 0)
    info = inspect_pe.examine(folder, entry, protectors=False) if name.lower().endswith(".exe") else {}
    title = (info.get("version") or {}).get("ProductName")
    awacy = rules.awacy().lookup(titles=[title] if title else [])
    note = {
        "tier": "info",
        "text": "an installer: the game's own files are inspected after it installs",
        "evidence": [name],
        "source": "DESIGN 7.5",
    }
    judged = verdicts.verdict({}, awacy)
    reasons = [r for r in judged["reasons"] if r["text"] != verdicts.NOTHING_FOUND] + [note]
    reasons.sort(key=lambda r: verdicts.TIERS.index(r["tier"]))
    parts_size = sum(os.path.getsize(p) for p in installer["parts"])
    return {
        "schema": SCHEMA,
        "kind": "installer",
        "folder": folder,
        "installer": {**installer, "file": name, "parts": [os.path.basename(p) for p in installer["parts"]]},
        "candidates": [],
        "installer_program": {
            k: info.get(k) for k in ("machine", "pe", "subsystem", "version", "certificate")
        },
        "main_exe": None,
        "ambiguous": False,
        "graphics": {
            "apis": [],
            "sources": [],
            "candidates": [],
            "agility_sdk": None,
            "proxy_dlls": [],
            "hints": [],
        },
        "engine": [],
        "redists": [],
        "markers": {"anticheat": [], "drm": [], "store": [], "launchers": []},
        "metadata": {},
        "awacy": awacy or {"match": None, "by": None, "status": None, "anticheats": [], "meaning": "Linux"},
        "verdict": {"tier": reasons[0]["tier"], "reasons": reasons},
        "backend": inspect_gfx.backend(None, [], None),
        "bitness": None,
        "executables": {},
        "plan_preview": _plan_preview(folder, root, entry.size + parts_size),
        "limits": {"files_scanned": 1 + len(installer["parts"]), "truncated": False, "why": []},
    }


KIND_CHOICES = [
    {"value": "installer", "label": "an installer: gameport runs it in a new bottle (port --installer)"},
    {"value": "game", "label": "the game itself: use the folder it is in (port --folder)"},
]


def inspect_resolved(
    resolved: Any,
    *,
    choose: Chooser | None = None,
    root: str | None = None,
    home: str | None = None,
    **options: Any,
) -> dict[str, Any]:
    """The report for a paths.Resolved. A lone .exe is an installer when DESIGN 7.5 detection says so;
    when only its name or description suggests one, `choose` decides (it raises NEEDS_CHOICE without a
    terminal), and without a chooser it is treated as the game."""
    if resolved.kind == "folder":
        report = inspect_folder(resolved.folder, root=root, home=home, **options)
    else:
        path = os.path.join(resolved.folder, resolved.file)
        installer = detect_installer(path)
        is_installer = installer["type"] != "unknown" or resolved.kind == "msi"
        if not is_installer and installer["looks_like_installer"] and choose is not None:
            is_installer = (
                choose(f"Is {resolved.file} the game or its installer?", KIND_CHOICES) == "installer"
            )
        if is_installer:
            report = _installer_report(path, installer, root=root)
        else:
            if resolved.folder_refused:
                shown = redact(resolved.folder, home)
                raise GameportError("PATH_FORBIDDEN", f"{shown}: {resolved.folder_refused}")
            report = inspect_folder(
                resolved.folder, preselected=resolved.exe, root=root, home=home, **options
            )
            report["kind"] = "exe"
    report["input"] = resolved.input_json()
    return report
