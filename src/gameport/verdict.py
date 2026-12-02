"""Verdict tiers (DESIGN 8.5; compat rec 3 and rec 4), shown before any bottle exists.

Markers come from SteamDB's [AntiCheat] and [Launcher] rules, data/markers.json "files", the DIE-derived PE
signatures and AreWeAntiCheatYet. The verdict is the most severe tier found. enforce() stops a game that
cannot run here with VERDICT_BLOCKED (35), GAME_UNSUPPORTED (38) or NO_WINDOWS_GAME (34), in plain words;
no command or message ever offers a way around an anti-cheat or DRM.
"""

from __future__ import annotations

import re
from typing import Any

from gameport import rules
from gameport.errors import GameportError

TIERS = ("blocked", "online-broken", "per-title", "needs-store", "info")
GROUPS = {"anticheat": "anticheat", "drm": "drm", "store": "store", "launcher": "launchers"}
SUPPORTED_MACHINES = ("i386", "x86_64")
NOTHING_FOUND = "no anti-cheat, DRM or store-client marker was found"


def _matches(patterns: list[str], paths: list[str]) -> list[str]:
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    return [p for p in paths if any(rx.search(p) for rx in compiled)]


def _file_marker(item: dict[str, Any], paths: list[str]) -> list[str]:
    if "all" in item:
        groups = [_matches([pattern], paths) for pattern in item["all"]]
        return sorted({p for group in groups for p in group}) if all(groups) else []
    return _matches(item.get("any", []), paths)


def collect_markers(
    hits: dict[str, list[str]], paths: list[str], examined: dict[str, dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """DESIGN 8.6 markers{anticheat, drm, store, launchers}; each {id, label, tier, why, evidence, source}."""
    data = rules.data_file("markers.json")
    tiers = data["steamdb_tiers"]
    markers: dict[str, list[dict[str, Any]]] = {group: [] for group in GROUPS.values()}
    for key, evidence in sorted(hits.items()):
        section, _, name = key.partition(".")
        if section not in ("AntiCheat", "Launcher"):
            continue
        spec = tiers.get(key) or tiers[f"{section}.*"]
        markers["anticheat" if section == "AntiCheat" else "launchers"].append(
            {
                "id": key,
                "label": spec["label"] or name.replace("_", " "),
                "tier": spec["tier"],
                "why": spec["why"],
                "evidence": evidence[: rules.MAX_EVIDENCE],
                "source": f"SteamDB rules.ini [{section}] {name}; {spec['source']}",
            }
        )
    found = [(item, _file_marker(item, paths)) for item in data["files"]]
    present = {item["id"] for item, evidence in found if evidence}
    for item, evidence in found:
        if not evidence:
            continue
        downgrade = item.get("unless") in present
        markers[GROUPS[item["kind"]]].append(
            {
                "id": item["id"],
                "label": item["label"],
                "tier": item["tier_unless"] if downgrade else item["tier"],
                "why": item["why_unless"] if downgrade else item["why"],
                "evidence": evidence[: rules.MAX_EVIDENCE],
                "source": item["source"],
            }
        )
    signatures: dict[str, dict[str, Any]] = {}
    for rel, info in sorted(examined.items()):
        for hit in info.get("protectors") or []:
            entry = signatures.setdefault(
                hit["id"], {**hit, "label": hit["name"], "evidence": [], "hint": True}
            )
            if len(entry["evidence"]) < rules.MAX_EVIDENCE:
                entry["evidence"].append(rel)
    for entry in signatures.values():
        entry.pop("name", None)
        markers[GROUPS[entry.pop("kind")]].append(entry)
    return markers


def awacy_reasons(match: dict[str, Any] | None) -> list[dict[str, Any]]:
    """What an AreWeAntiCheatYet match means here; its statuses describe Linux, never macOS (compat-02)."""
    if not match:
        return []
    spec = rules.data_file("markers.json")["awacy"]
    name, status, by = match["match"], match["status"], match["by"]
    detail = ", ".join(match["anticheats"]) or "no anti-cheat named"
    evidence = [f"AreWeAntiCheatYet entry {name!r}, matched by {by}, status {status}"]
    if by in ("steam", "epic") and status == spec["blocked_status"]:
        text = (
            f"AreWeAntiCheatYet lists {name} as Denied on Linux ({detail}): its developer refused Linux "
            "support, so it will not run under Wine on this Mac either"
        )
        return [{"tier": "blocked", "text": text, "evidence": evidence, "source": spec["source"]}]
    if set(spec["blocked_anticheats"]) & set(match["anticheats"]):
        text = (
            f"{name} uses Riot Vanguard, a Windows kernel driver that loads at boot; Wine cannot satisfy it"
            + (" (matched by title)" if by == "name" else "")
        )
        return [{"tier": "blocked", "text": text, "evidence": evidence, "source": "compat-25"}]
    if by == "name" and status == spec["blocked_status"]:
        text = (
            f"AreWeAntiCheatYet lists a game named {name} as Denied on Linux ({detail}); if this is that "
            "game, it will not run here. Matched by title only, so please confirm"
        )
        return [{"tier": "per-title", "text": text, "evidence": evidence, "source": spec["source"]}]
    text = f"Linux status on AreWeAntiCheatYet: {status} ({detail}); this describes Linux, not macOS"
    return [{"tier": "info", "text": text, "evidence": evidence, "source": spec["source"]}]


def verdict(markers: dict[str, list[dict[str, Any]]], awacy_match: dict[str, Any] | None) -> dict[str, Any]:
    """DESIGN 8.6 verdict{tier, reasons}: the most severe tier; reasons are ordered by severity."""
    reasons = []
    for group in markers.values():
        for marker in group:
            text = f"{marker['label']}: {marker['why']}"
            if marker.get("hint"):
                text += " (a hint from the executable's structure)"
            reasons.append(
                {
                    "tier": marker["tier"],
                    "text": text,
                    "evidence": marker["evidence"],
                    "source": marker["source"],
                }
            )
    reasons += awacy_reasons(awacy_match)
    reasons.sort(key=lambda r: TIERS.index(r["tier"]))
    if not reasons:
        return {
            "tier": "info",
            "reasons": [{"tier": "info", "text": NOTHING_FOUND, "evidence": [], "source": None}],
        }
    return {"tier": reasons[0]["tier"], "reasons": reasons}


def unsupported(report: dict[str, Any]) -> list[str]:
    """Why the game's executables cannot run in Wine on this Mac (38): an ARM64 or other non-x86 main exe,
    or only 16-bit and DOS programs."""
    exes = report.get("executables") or {}
    main = next((c for c in report.get("candidates", []) if c["relpath"] == report.get("main_exe")), None)
    candidates = report.get("candidates", [])
    if main is not None and main.get("machine") not in SUPPORTED_MACHINES:
        return [
            f"{main['relpath']} is a {main.get('machine')} program; Wine here runs only x86 Windows programs"
        ]
    if candidates and all(c.get("machine") not in SUPPORTED_MACHINES for c in candidates):
        return [f"{c['relpath']} is a {c.get('machine')} program" for c in candidates[:5]]
    if not candidates and (exes.get("ne") or exes.get("dos") or exes.get("le")):
        old = [f"{rel} is a 16-bit Windows program" for rel in exes.get("ne", [])[:5]]
        old += [f"{rel} is a DOS program" for rel in exes.get("dos", [])[:5]]
        old += [f"{rel} is a VxD or OS/2 program" for rel in exes.get("le", [])[:5]]
        return old
    return []


def enforce(report: dict[str, Any]) -> None:
    """Raise VERDICT_BLOCKED (35), GAME_UNSUPPORTED (38) or NO_WINDOWS_GAME (34) for a game that cannot run
    here; the error carries the whole report as data["inspect"]. Installers are judged after they run."""
    blocked = [r["text"] for r in report["verdict"]["reasons"] if r["tier"] == "blocked"]
    data = {"inspect": report}
    if blocked:
        message = f"this game cannot run here: {blocked[0]}"
        raise GameportError("VERDICT_BLOCKED", message, evidence=blocked, data=data)
    if report.get("kind") == "installer":
        return
    candidates = report.get("candidates") or []
    main = report.get("main_exe")
    if main and all(c["relpath"] != main for c in candidates):
        message = f"{main} is not a readable Windows program"
        raise GameportError("NO_WINDOWS_GAME", message, evidence=[f"{main}: unreadable"], data=data)
    why = unsupported(report)
    if why:
        raise GameportError(
            "GAME_UNSUPPORTED", f"this game cannot run here: {why[0]}", evidence=why, data=data
        )
    if not candidates:
        limits = report.get("limits") or {}
        broken = list((report.get("executables") or {}).get("unreadable") or [])
        evidence = [f"found: {limits.get('found') or 'nothing'}"]
        evidence += [f"{rel}: unreadable" for rel in broken[:5]]
        evidence += [f"the scan was cut short: {cut}" for cut in limits.get("why") or []]
        readable = "readable " if broken else ""
        message = f"no {readable}Windows program (.exe) was found in the folder"
        raise GameportError("NO_WINDOWS_GAME", message, evidence=evidence, data=data)
