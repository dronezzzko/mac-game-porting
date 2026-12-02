"""What a bottle's settings do on its current engine (DESIGN.md section 9): the game's and the bottle's
environment variables, the registry values and the files to place, and why a setting is unavailable or
inactive. Reads the engine's files and the GPTK import record; never writes."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from gameport import layout, settings

ARCH_DIRS = {"x86_64": ("x64", "system32"), "i386": ("x32", "syswow64")}
AUTO_DEFAULTS = {"gptk": "d3dmetal", "none": "wined3d"}
EFFECT_KINDS = ("env", "bottle_env", "reg", "files")


@dataclass(frozen=True)
class EngineFacts:
    """What a setting may depend on: the engine's files, its GPTK build and that build's D3DM_* names."""

    root: str
    eid: str
    runtime: str
    gptk: str | None
    d3dm_names: frozenset[str] | None

    def path(self, rel: str) -> str:
        return os.path.join(layout.engine_dir(self.root, self.eid), rel)

    def has(self, rel: str) -> bool:
        return os.path.isfile(self.path(rel))


def engine_facts(root: str, eid: str) -> EngineFacts:
    """Reads gptk/<id>/import.json "d3dm_names": the D3DM_* names in the imported D3DMetal (DESIGN 6.3)."""
    runtime, gptk = layout.split_engine_id(eid)
    names = None
    if gptk is not None:
        try:
            with open(layout.gptk_import_json(root, gptk), encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = None
        raw = data.get("d3dm_names") if isinstance(data, dict) else None
        if isinstance(raw, list) and all(isinstance(name, str) for name in raw):
            names = frozenset(raw)
    return EngineFacts(root, eid, runtime, gptk, names)


@dataclass
class Effects:
    """What the bottle's settings ask for on its engine: env, registry values and placed files."""

    game_env: dict[str, str] = field(default_factory=dict)
    bottle_env: dict[str, str] = field(default_factory=dict)
    reg: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    files: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    dotnet_wxe: bool = True
    launch: dict[str, Any] = field(default_factory=dict)
    inactive: dict[str, list[str]] = field(default_factory=dict)


def resolve_backend(record: dict[str, Any], facts: EngineFacts) -> str:
    """What backend=auto means on this engine: port records inspection's pick per engine kind (DESIGN 8.3)."""
    kind = "gptk" if facts.gptk else "none"
    auto = record.get("auto_backend")
    chosen = auto.get(kind) if isinstance(auto, dict) else None
    return chosen if chosen in settings.RESOLVED_BACKENDS else AUTO_DEFAULTS[kind]


def _need(need: str, record: dict[str, Any], facts: EngineFacts) -> str | None:
    if need == "gptk" and facts.gptk is None:
        return f"needs an engine with Apple's GPTK libraries; this bottle uses {facts.eid}"
    if need == "no_gptk" and facts.gptk is not None:
        return f"runs on the {layout.engine_id(facts.runtime, None)} engine; this bottle uses {facts.eid}"
    if need == "exe" and not record.get("exe"):
        return "the game's main program is not recorded for this bottle"
    if need == "arch:x86_64" and (record.get("arch") or "x86_64") != "x86_64":
        return "needs a 64-bit game"
    if need.startswith("engine_file:") and not facts.has(need.partition(":")[2]):
        return f"the engine {facts.eid} has no {need.partition(':')[2]}"
    return None


def _needs(needs: list[str], record: dict[str, Any], facts: EngineFacts) -> list[str]:
    return [reason for reason in (_need(need, record, facts) for need in needs) if reason]


def _fill(text: str, context: dict[str, str]) -> str:
    for name, item in context.items():
        text = text.replace("{" + name + "}", item)
    return text


def _context(record: dict[str, Any], facts: EngineFacts, key: str = "", current: Any = "") -> dict[str, str]:
    dll_dir, system_dir = ARCH_DIRS.get(record.get("arch") or "x86_64", ARCH_DIRS["x86_64"])
    return {
        "exe": record.get("exe") or "",
        "engine_lib": layout.engine_lib(facts.root, facts.eid),
        "dll_dir": dll_dir,
        "system_dir": system_dir,
        "dll": key.split(".", 1)[1] if key.startswith("dll_overrides.") else "",
        "value": str(current),
    }


def _pick(table: dict[str, Any] | None, current: Any, spec: dict[str, Any]) -> Any:
    table = table or {}
    if isinstance(current, str) and current in table:
        return table[current]
    return table.get(settings.TEMPLATE_MARK) if current != spec["default"] else None


def _backend_info(spec: dict[str, Any], current: Any, record: dict[str, Any], facts: EngineFacts) -> dict:
    if spec.get("resolve") != "backend":
        return {"requires": spec.get("requires", []), "files": _pick(spec.get("files"), current, spec) or []}
    backend = resolve_backend(record, facts) if current == "auto" else current
    return settings.load_schema()["backends"][backend]


def blockers(
    key: str, spec: dict[str, Any], current: Any, record: dict[str, Any], facts: EngineFacts
) -> list:
    """Why key=current cannot take effect in this bottle on its engine; empty when it can."""
    info = _backend_info(spec, current, record, facts)
    reasons = _needs(list(info.get("requires", [])), record, facts)
    names = spec.get("d3dm") or []
    if names and facts.gptk is not None and facts.d3dm_names is None:
        reasons.append("the GPTK import did not record which D3DM_* variables its D3DMetal reads")
    elif names and facts.gptk is not None:
        reasons += [f"the imported D3DMetal build has no {n}" for n in names if n not in facts.d3dm_names]
    after = spec.get("after")
    if after and settings.value(record, after["key"], settings.key_spec(after["key"])[1]) != after["value"]:
        reasons.append(f"needs {after['key']}={after['value']} first")
    context = _context(record, facts, key, current)
    for item in info.get("files", []):
        rel = _fill(item["from"], context)
        if not facts.has(rel):
            reasons.append(f"the engine {facts.eid} has no {rel}")
    return reasons


def _apply_backend(eff: Effects, record: dict[str, Any], facts: EngineFacts, current: Any) -> None:
    backend = resolve_backend(record, facts) if current == "auto" else current
    eff.launch["backend"] = backend
    info = settings.load_schema()["backends"][backend]
    context = _context(record, facts)
    files = [(facts.path(_fill(i["from"], context)), _fill(i["to"], context)) for i in info.get("files", [])]
    if files:
        eff.files["backend"] = files
    key = _fill(settings.load_schema()["dll_override_key"], context)
    for dll, order in info.get("overrides", {}).items():
        eff.reg[(key, dll)] = ("REG_SZ", order)


def _apply(
    eff: Effects, key: str, wanted: dict[str, Any], context: dict[str, str], facts: EngineFacts
) -> None:
    eff.game_env.update({var: _fill(text, context) for var, text in (wanted["env"] or {}).items()})
    eff.bottle_env.update({var: _fill(text, context) for var, text in (wanted["bottle_env"] or {}).items()})
    for item in wanted["reg"] or []:
        place = (_fill(item["key"], context), _fill(item["name"], context))
        eff.reg[place] = (item["type"], _fill(item["data"], context))
    if wanted["files"]:
        eff.files[key] = [
            (facts.path(_fill(i["from"], context)), _fill(i["to"], context)) for i in wanted["files"]
        ]


def effects(record: dict[str, Any], facts: EngineFacts) -> Effects:
    """The effective settings: a key whose requirements fail on this engine is inactive and does nothing, and
    an inactive backend leaves the engine's own (D3DMetal on a GPTK engine, Wine's otherwise).
    dll_overrides.<dll> keys come after backend in the schema, so an explicit override beats the backend's."""
    eff = Effects()
    for key, spec in settings.present(record):
        current = settings.value(record, key, spec)
        if spec.get("dotnet"):
            eff.dotnet_wxe = current != "off"
            continue
        if spec["type"] in ("args", "relpath"):
            if current != spec["default"]:
                eff.launch[key.split(".", 1)[1]] = current
            continue
        resolved = spec.get("resolve") == "backend"
        wanted = {name: _pick(spec.get(name), current, spec) for name in EFFECT_KINDS}
        if not resolved and not any(wanted.values()):
            continue
        reasons = blockers(key, spec, current, record, facts)
        if reasons:
            eff.inactive[key] = reasons
            if resolved:
                eff.launch["backend"] = AUTO_DEFAULTS["gptk" if facts.gptk else "none"]
        elif resolved:
            _apply_backend(eff, record, facts, current)
        else:
            _apply(eff, key, wanted, _context(record, facts, key, current), facts)
    return eff


def _row(key: str, spec: dict[str, Any], current: Any) -> dict[str, Any]:
    row = {"key": key, "scope": spec["scope"], "type": spec["type"], "value": current,
           "default": spec["default"], "status": spec["status"], "summary": spec["summary"],
           "facts": spec["facts"], "allowed": settings.allowed_text(spec)}  # fmt: skip
    row.update({extra: spec[extra] for extra in ("note", "warning", "min", "max", "items") if extra in spec})
    return row


def describe(record: dict[str, Any], facts: EngineFacts) -> list[dict[str, Any]]:
    """`game settings`: every key with its value, default, allowed values, availability and status."""
    eff = effects(record, facts)
    rows = []
    for key, spec in settings.present(record):
        row = _row(key, spec, settings.value(record, key, spec))
        options = settings.choices(spec)
        if options:
            row["values"] = []
            for item in options:
                reasons = [] if item == spec["default"] else blockers(key, spec, item, record, facts)
                experimental = settings.experimental(spec, item)
                row["values"].append({"value": item, "available": not reasons, "reasons": reasons,
                                      "experimental": experimental})  # fmt: skip
            row["available"] = any(i["available"] for i in row["values"] if i["value"] != spec["default"])
        else:
            row["reasons"] = blockers(key, spec, settings.TEMPLATE_MARK, record, facts)
            row["available"] = not row["reasons"]
        row["inactive"] = eff.inactive.get(key, [])
        rows.append(row)
    for spec in settings.specs():
        if spec["key"].endswith(settings.TEMPLATE_MARK):
            row = _row(spec["key"][: -len(settings.TEMPLATE_MARK)] + "<dll>", spec, None)
            row.update(available=not _needs(list(spec.get("requires", [])), record, facts), inactive=[])
            rows.append(row)
    return rows
