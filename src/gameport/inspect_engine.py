"""Engine detection for gameport inspect (DESIGN 8.1, 8.6 `engine`), driven by data/engines.json and the
SteamDB rule hits; the engine version is the engine DLL's FileVersion (unity-28)."""

from __future__ import annotations

import re
from typing import Any

from gameport import rules
from gameport.inspect_walk import Walk, join, read_head

MAX_PACK_PROBES = 16


def _display(key: str) -> str:
    return key.split(".", 1)[-1].replace("_", " ")


def _file_hits(patterns: list[str], paths: list[str]) -> list[str]:
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    return [p for p in paths if any(rx.search(p) for rx in compiled)][: rules.MAX_EVIDENCE]


def _pack_hits(walk: Walk, checks: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    for check in checks:
        magic = check["magic"].encode("latin-1")
        candidates = [f.rel for f in walk.files if re.search(check["pattern"], f.rel, re.IGNORECASE)]
        for rel in candidates[:MAX_PACK_PROBES]:
            try:
                if read_head(join(walk.folder, rel), len(magic)) == magic:
                    found.append(rel)
            except OSError:
                continue
    return found[: rules.MAX_EVIDENCE]


def _version(spec: dict[str, Any] | None, examined: dict[str, dict[str, Any]]) -> str | None:
    if not spec:
        return None
    wanted = spec["file"].lower()
    for rel, info in sorted(examined.items(), key=lambda item: item[0].count("/")):
        if rel.rsplit("/", 1)[-1].lower() == wanted and info.get("version"):
            return info["version"].get(spec["field"]) or None
    return None


def detect(
    walk: Walk, hits: dict[str, list[str]], deduced: str | None, examined: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """[{name, rule, evidence, version, variant, never_disable, notes}] for every engine found."""
    paths = [f.rel for f in walk.files]
    embedded = {
        (engine_id, rel) for rel, info in examined.items() for engine_id in info.get("embedded") or []
    }
    found, claimed = [], set()
    for engine in rules.data_file("engines.json").get("engines", []):
        rule, evidence = None, []
        for key in engine.get("steamdb", []):
            if key in hits:
                rule, evidence = f"steamdb {key}", hits[key]
                break
        if rule is None and engine.get("files"):
            evidence = _file_hits(engine["files"], paths)
            rule = "file name" if evidence else None
        if rule is None and engine.get("pack_files"):
            evidence = _pack_hits(walk, engine["pack_files"])
            rule = "pack file magic" if evidence else None
        if rule is None:
            evidence = sorted(rel for engine_id, rel in embedded if engine_id == engine["id"])
            rule = "embedded in the executable" if evidence else None
        if rule is None and deduced in engine.get("steamdb", []):
            rule, evidence = f"deduced {deduced}", sorted(k for k in hits if k.startswith("Evidence."))
        if rule is None:
            continue
        claimed.update(engine.get("steamdb", []))
        variant = None
        for option in engine.get("variants", []):
            if any(k in hits for k in option.get("steamdb", [])) or _file_hits(
                option.get("files", []), paths
            ):
                variant = option["name"]
                break
        found.append(
            {
                "name": engine["name"],
                "rule": rule,
                "evidence": evidence,
                "version": _version(engine.get("version"), examined),
                "variant": variant,
                "never_disable": list(engine.get("never_disable", [])),
                "notes": list(engine.get("notes", [])),
            }
        )
    for key in sorted(k for k in hits if k.startswith("Engine.") and k not in claimed):
        found.append(
            {
                "name": _display(key),
                "rule": f"steamdb {key}",
                "evidence": hits[key],
                "version": None,
                "variant": None,
                "never_disable": [],
                "notes": [],
            }
        )
        claimed.add(key)
    if deduced and deduced not in claimed:
        evidence = sorted(k for k in hits if k.startswith("Evidence."))
        found.append(
            {
                "name": _display(deduced),
                "rule": f"deduced {deduced}",
                "evidence": evidence,
                "version": None,
                "variant": None,
                "never_disable": [],
                "notes": [],
            }
        )
    return found
