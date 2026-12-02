"""Per-game settings (DESIGN.md section 9): the schema in data/settings-schema.json and value parsing.
What a bottle's settings do on its engine is in effects.py; changes.py applies them."""

from __future__ import annotations

import copy
import difflib
import json
import os
import re
import shlex
from typing import Any

from gameport.errors import DATA_DIR, GameportError
from gameport.state import valid_id

SCHEMA_FILE = os.path.join(DATA_DIR, "settings-schema.json")
SCHEMA_ID = "gameport.settings-schema/1"
SCOPES = ("launch", "exe", "bottle", "game")
TYPES = ("switch", "choice", "integer", "decimal", "list", "order", "args", "relpath", "engine")
MAPPINGS = ("env", "bottle_env", "reg", "files", "storage", "dotnet", "resolve")
NEEDS = ("gptk", "no_gptk", "exe", "arch:x86_64")
REG_TYPES = ("REG_SZ", "REG_DWORD")
SWITCH = ("on", "off")
ORDERS = ("n", "b", "n,b", "b,n", "")
RESOLVED_BACKENDS = ("d3dmetal", "dxvk", "wined3d", "vkd3d", "dxmt")
TEMPLATE_MARK = "*"
MAX_ARGS = 64
_DLL = re.compile(r"^[a-z0-9_][a-z0-9_.+-]{0,63}$")
_DECIMAL = re.compile(r"^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$")
_VAR = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_schema: dict[str, Any] | None = None


def load_schema() -> dict[str, Any]:
    global _schema
    if _schema is None:
        with open(SCHEMA_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
        problems = schema_problems(data)
        if problems:
            raise ValueError(f"{SCHEMA_FILE}: " + "; ".join(problems))
        _schema = data
    return _schema


def _map_problems(key: str, spec: dict[str, Any], values: list[str]) -> list[str]:
    found = []
    for name in ("env", "bottle_env", "reg", "files"):
        for value, effect in (spec.get(name) or {}).items():
            if value != TEMPLATE_MARK and value not in values:
                found.append(f"{key}: {name} names the value {value!r}, which it does not accept")
            if name.endswith("env") and not all(_VAR.fullmatch(var) for var in effect):
                found.append(f"{key}: {name} holds a bad variable name")
            if name == "reg" and any(
                item.get("type") not in REG_TYPES or not item.get("name") for item in effect
            ):
                found.append(f"{key}: a reg entry needs a name and a type in {REG_TYPES}")
    return found


def schema_problems(data: Any) -> list[str]:
    """Why a settings schema is unusable; empty when every key has a type, a default, a mapping and facts."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA_ID:
        return [f"not a {SCHEMA_ID} document"]
    found, seen = [], set()
    for spec in data.get("keys", []):
        key = spec.get("key")
        if not isinstance(key, str) or key in seen:
            found.append(f"missing or repeated key {key!r}")
            continue
        seen.add(key)
        if spec.get("scope") not in SCOPES or spec.get("type") not in TYPES:
            found.append(f"{key}: unknown scope or type")
        if spec.get("status") not in data.get("statuses", {}) or not spec.get("facts"):
            found.append(f"{key}: needs a known status and its fact IDs")
        if not any(spec.get(name) for name in MAPPINGS) and spec.get("type") not in ("args", "relpath"):
            found.append(f"{key}: maps to nothing")
        unknown = [n for n in spec.get("requires", []) if n not in NEEDS and not n.startswith("engine_file:")]
        if unknown:
            found.append(f"{key}: unknown requirement {unknown}")
        values = choices(spec)
        if values and spec.get("default") not in values:
            found.append(f"{key}: the default {spec.get('default')!r} is not one of its values")
        found.extend(_map_problems(key, spec, values or [spec.get("default", "")]))
    backends = data.get("backends", {})
    if sorted(backends) != sorted(RESOLVED_BACKENDS):
        found.append(f"backends must be exactly {RESOLVED_BACKENDS}")
    if "{exe}" not in str(data.get("dll_override_key", "")):
        found.append("dll_override_key must name the {exe} AppDefaults key")
    return found


def choices(spec: dict[str, Any]) -> list[str]:
    if spec.get("type") == "switch":
        return list(SWITCH)
    return list(spec.get("values", [])) if spec.get("type") == "choice" else []


def specs() -> list[dict[str, Any]]:
    return list(load_schema()["keys"])


def _usage(message: str, text: str, **data: Any) -> GameportError:
    return GameportError(
        "USAGE", message, next_step={"text": text, "command": "gameport game settings <id>"}, data=data
    )


def key_spec(key: str) -> tuple[str, dict[str, Any]]:
    """The canonical key and its schema entry; dll_overrides.<dll> keys are lower-cased without ".dll"."""
    raw = (key or "").strip()
    table = {spec["key"]: spec for spec in specs()}
    if raw in table and not raw.endswith(TEMPLATE_MARK):
        return raw, table[raw]
    for name, spec in table.items():
        prefix = name[: -len(TEMPLATE_MARK)]
        if name.endswith(TEMPLATE_MARK) and raw.lower().startswith(prefix):
            item = raw[len(prefix) :].lower()
            item = item[:-4] if item.endswith(".dll") else item
            if _DLL.fullmatch(item):
                return prefix + item, spec
    close = difflib.get_close_matches(raw, list(table), n=3)
    hint = f" Did you mean {', '.join(close)}?" if close else ""
    raise _usage(
        f"there is no setting {raw!r}.{hint}", "`gameport game settings <id>` lists every setting.", key=raw
    )


def allowed_text(spec: dict[str, Any]) -> str:
    kind = spec["type"]
    if choices(spec):
        return ", ".join(choices(spec))
    if kind in ("integer", "decimal"):
        return f"a {'whole ' if kind == 'integer' else ''}number from {spec['min']} to {spec['max']}"
    if kind == "list":
        return "a comma-separated list of " + ", ".join(spec["items"])
    if kind == "order":
        return "n, b, n,b, b,n, or nothing (KEY=) to turn the DLL off"
    if kind == "args":
        return "the arguments as one shell-style string"
    if kind == "relpath":
        return "a folder relative to the game's folder"
    return "default, or an engine id from `gameport runtime list`"


def _invalid(key: str, spec: dict[str, Any], raw: str) -> GameportError:
    allowed = allowed_text(spec)
    return _usage(
        f"{raw!r} is not a value of {key}: use {allowed}, or {spec['default']} for the default",
        f"Pick one value: {allowed}.",
        key=key,
        allowed=allowed,
    )


def _args(key: str, spec: dict[str, Any], raw: str) -> list[str]:
    try:
        parts = shlex.split(raw, posix=True)
    except ValueError as exc:
        raise _invalid(key, spec, raw) from exc
    if len(parts) > MAX_ARGS or any("\0" in part for part in parts):
        raise _invalid(key, spec, raw)
    return parts


def parse(key: str, spec: dict[str, Any], raw: str) -> Any:
    """The canonical value of raw for key; spec["default"] itself means the default (unset)."""
    kind = spec["type"]
    text = raw.strip()
    if text == spec["default"]:
        return spec["default"]
    lower = text.lower()
    if kind in ("switch", "choice") and lower in choices(spec):
        return lower
    if kind == "integer" and re.fullmatch(r"[0-9]{1,9}", text) and spec["min"] <= int(text) <= spec["max"]:
        return str(int(text))
    if kind == "decimal" and _DECIMAL.match(text) and spec["min"] <= float(text) <= spec["max"]:
        return f"{float(text):g}"
    if kind == "list":
        parts = [part.strip().lower() for part in text.split(",")]
        if all(part in spec["items"] for part in parts) and len(set(parts)) == len(parts):
            return ",".join(parts)
    if kind == "order" and lower.replace(" ", "") in ORDERS:
        return lower.replace(" ", "")
    if kind == "args":
        return _args(key, spec, raw)
    if kind == "relpath" and text and "\0" not in text and "\\" not in text and not text.startswith("/"):
        norm = os.path.normpath(text)
        if norm != ".." and not norm.startswith("../"):
            return norm
    if kind == "engine" and valid_id(text) and "+" in text:
        return text
    raise _invalid(key, spec, raw)


def coerce(key: str, spec: dict[str, Any], raw: Any) -> Any:
    """parse() for values from a recipe or from code as well: JSON booleans for switches, numbers, and a list
    of strings for launch.args."""
    kind = spec["type"]
    if isinstance(raw, bool) and kind == "switch":
        return "on" if raw else "off"
    if isinstance(raw, list) and kind == "args":
        if len(raw) <= MAX_ARGS and all(isinstance(item, str) and "\0" not in item for item in raw):
            return list(raw)
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool) and kind in ("integer", "decimal"):
        return parse(key, spec, str(raw))
    elif isinstance(raw, str):
        return parse(key, spec, raw)
    raise _invalid(key, spec, repr(raw))


def check_auto_backend(auto: Any) -> dict[str, str]:
    """Inspection's backend per engine kind ({"gptk": ..., "none": ...}), as port records it (DESIGN 8.3);
    dxmt is experimental and never picked by auto."""
    allowed = {"gptk": ("d3dmetal",), "none": ("dxvk", "wined3d", "vkd3d")}
    if not isinstance(auto, dict) or not auto or any(allowed.get(k) is None for k in auto):
        raise ValueError(f"auto_backend must map gptk and/or none to a backend, not {auto!r}")
    bad = [f"{kind}={name}" for kind, name in auto.items() if name not in allowed[kind]]
    if bad:
        raise ValueError(f"auto_backend cannot use {', '.join(bad)}")
    return dict(auto)


def value(record: dict[str, Any], key: str, spec: dict[str, Any]) -> Any:
    storage = spec.get("storage")
    if storage == "engine":
        return record.get("engine")
    if storage == "sync":
        return record.get("sync") or spec["default"]
    stored = (record.get("settings") or {}).get(key)
    return spec["default"] if stored is None else stored


def with_value(record: dict[str, Any], key: str, spec: dict[str, Any], new: Any) -> dict[str, Any]:
    """A copy of the bottle record with key set to new (the default removes the stored value)."""
    result = copy.deepcopy(record)
    storage = spec.get("storage")
    if storage in ("engine", "sync"):
        result[storage] = new
        return result
    table = result.setdefault("settings", {})
    if new == spec["default"]:
        table.pop(key, None)
    else:
        table[key] = new
    return result


def experimental(spec: dict[str, Any], current: Any) -> bool:
    return isinstance(current, str) and current in spec.get("experimental", [])


def present(record: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Every fixed key, plus the template keys (dll_overrides.<dll>) the record holds, in schema order."""
    stored = sorted((record.get("settings") or {}).keys())
    found = []
    for spec in specs():
        if not spec["key"].endswith(TEMPLATE_MARK):
            found.append((spec["key"], spec))
            continue
        prefix = spec["key"][: -len(TEMPLATE_MARK)]
        found.extend((key, spec) for key in stored if key.startswith(prefix))
    return found
