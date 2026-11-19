"""Known-failure signatures (DESIGN.md section 11.2): data/signatures.json matched against one launch's run
folder. A condition reads a run file or a fact derived from launch.json (see the data file's "about"); a
match carries the first line that matched as evidence and the regex's named groups (such as the missing DLL)
for the proposal. Pure: it reads the data file and the run folder only."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from gameport import runlogs
from gameport.errors import DATA_DIR
from gameport.log import redact

FILE = os.path.join(DATA_DIR, "signatures.json")
MAX_LINE = 240
KILLED_RCS = (-9, 137)
_data: dict[str, Any] | None = None


def load() -> dict[str, Any]:
    global _data
    if _data is None:
        with open(FILE, encoding="utf-8") as handle:
            _data = json.load(handle)
    return _data


def _proof_facts(proof: Any) -> dict[str, Any]:
    """d3dmetal_adapter: True when the engine log named D3DMetal's adapter, False when another one, else None
    (an older run stored the adapter's name under "adapter"); proof_level: the proof's level, where a run
    from before game_verdict had a proof only when both signals were seen."""
    if not isinstance(proof, dict):
        return {"d3dmetal_adapter": None, "proof_level": None}
    adapter = proof.get("adapter")
    level = proof["level"] if "level" in proof else ("two-signal" if proof.get("proven") else None)
    return {"d3dmetal_adapter": adapter if isinstance(adapter, bool) else None, "proof_level": level}


def facts(launch: dict[str, Any], data: dict[str, Any] | None = None) -> dict[str, Any]:
    """The facts conditions test, derived from a run's launch.json."""
    data = data or load()
    end = launch.get("exit") or {}
    window = launch.get("window") or {}
    proof = launch.get("proof")
    observed = launch.get("mode") in ("test", "diagnose", "launcher")
    after = end.get("after_s")
    seen = bool(window.get("seen"))
    alive = bool(launch.get("alive_at_end"))
    watched = float(launch.get("observed_s") or 0)
    return {
        "mode": launch.get("mode"),
        "diagnosed": bool(launch.get("diagnose")),
        "backend": launch.get("backend"),
        "gptk": bool(launch.get("gptk")),
        "requires_d3dmetal": bool(launch.get("requires_d3dmetal")),
        "exited": bool(end),
        "exit_rc": end.get("rc"),
        "exit_after_s": after,
        "early_exit": bool(end) and isinstance(after, (int, float)) and after < data["early_exit_seconds"],
        "killed": end.get("rc") in KILLED_RCS,
        "window_seen": seen,
        "first_window_s": window.get("first_s"),
        "no_window": observed and not seen and alive and watched >= data["no_window_seconds"],
        "d3dmetal_mapped": bool(proof.get("d3dmetal_images")) if isinstance(proof, dict) else None,
        "proven": bool(proof.get("proven")) if isinstance(proof, dict) else None,
        **_proof_facts(proof),
        "registry_new": bool(launch.get("registry_new")),
        "macos_build_changed": bool(launch.get("macos_build_changed")),
        "engine_quarantine": bool(launch.get("engine_quarantine")),
        "engine_name": launch.get("engine_name"),
        "markers": list(launch.get("markers") or []),
        "metal_validation": (launch.get("settings") or {}).get("debug.metal_validation", "off"),
    }


class Run:
    """The files of one run folder, read once each (game.log follows its link into the prefix)."""

    def __init__(self, folder: str, home: str | None = None) -> None:
        self.folder = folder
        self.home = home
        self._texts: dict[str, str | None] = {}

    def text(self, name: str) -> str | None:
        if name not in self._texts:
            self._texts[name] = runlogs.text(self.folder, name)
        return self._texts[name]

    def line(self, name: str, text: str, at: int) -> str:
        start = text.rfind("\n", 0, at) + 1
        stop = text.find("\n", at)
        found = text[start : stop if stop >= 0 else len(text)].strip()
        return f"{name}: {redact(found, self.home)[:MAX_LINE]}"


def _names(cond: dict[str, Any]) -> list[str]:
    value = cond["log"]
    return [value] if isinstance(value, str) else list(value)


def _log(cond: dict[str, Any], run: Run, evidence: list[str], groups: dict[str, str]) -> bool:
    if "regex" in cond:
        pattern = re.compile(cond["regex"])
        for name in _names(cond):
            text = run.text(name)
            found = pattern.search(text) if text else None
            if found:
                evidence.append(run.line(name, text or "", found.start()))
                groups.update({k: v for k, v in found.groupdict().items() if v is not None})
                return True
        return False
    pattern = re.compile(cond["absent"])
    texts = [(name, run.text(name)) for name in _names(cond)]
    present = [(name, text) for name, text in texts if text is not None]
    if not present or any(pattern.search(text) for _, text in present):
        return False
    evidence.append(f"{', '.join(name for name, _ in present)}: no line matches {cond['absent']}")
    return True


def _fact(cond: dict[str, Any], values: dict[str, Any]) -> bool:
    value = values.get(cond["fact"])
    if "is" in cond:
        return value == cond["is"]
    if "in" in cond:
        return value in cond["in"]
    if "above" in cond or "below" in cond:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        return value > cond["above"] if "above" in cond else value < cond["below"]
    items = value if isinstance(value, list) else []
    if "has" in cond:
        return cond["has"] in items
    return any(str(item).startswith(cond["has_prefix"]) for item in items)


def holds(cond: dict[str, Any], run: Run, values: dict[str, Any], evidence: list, groups: dict) -> bool:
    """One condition (or group of conditions) of a signature or of a ladder step's "when"."""
    if "all" in cond or "any" in cond:
        if not all(holds(item, run, values, evidence, groups) for item in cond.get("all", [])):
            return False
        options = cond.get("any")
        return options is None or any(holds(item, run, values, evidence, groups) for item in options)
    if "not" in cond:
        return not holds(cond["not"], run, values, [], {})
    if "log" in cond:
        return _log(cond, run, evidence, groups)
    return _fact(cond, values)


def match(run: Run, values: dict[str, Any], data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The signatures that match, in their priority order, each with its evidence and named groups."""
    data = data or load()
    found = []
    for signature in data["signatures"]:
        evidence: list[str] = []
        groups: dict[str, str] = {}
        if holds(signature["match"], run, values, evidence, groups):
            found.append(
                {
                    "id": signature["id"],
                    "summary": signature["summary"],
                    "anti": bool(signature.get("anti")),
                    "evidence": evidence[:6],
                    "groups": groups,
                    "basis": signature.get("basis"),
                    "facts": signature.get("facts", []),
                }
            )
    return found


def signature(signature_id: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    return next(s for s in (data or load())["signatures"] if s["id"] == signature_id)


def failures(folder: str, home: str | None = None) -> list[str]:
    """The failure signatures (not the anti-signatures) a run folder matches, by id."""
    launch = runlogs.read(folder)
    found = match(Run(folder, home), facts(launch))
    return [item["id"] for item in found if not item["anti"]]
