"""Recipe validation (DESIGN.md section 10.1): the gameport.recipe/1 schema in data/recipe-schema.json, the
settings keys, and the privacy rules. A recipe may name files, sizes and hashes, but never their contents; it
may hold no unix or home-folder path (a one-part /word has the shape of a Windows switch, and a ~ between
spaces is punctuation), no drive path outside C:\\Games\\<Folder> or the Windows users crossover and Public
(%USERPROFILE%-relative paths are fine), no e-mail address, no URL with a query string, no credential-like
key, no token-like or other high-entropy string outside a *sha256 field, and it is at most 64 KB. Pure: it
reads only the schema file."""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from typing import Any

from gameport import settings
from gameport.errors import DATA_DIR, GameportError

SCHEMA_FILE = os.path.join(DATA_DIR, "recipe-schema.json")
RECIPE_SCHEMA = "gameport.recipe/1"
MAX_SHOWN = 12
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
QUERY_URL = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s?#]*\?")
UNIX_PATH = re.compile(r"(?:^|[\s\"'=(,;])(?P<word>/[^\s\"']*|~(?=/|$)|\$HOME\b|\$\{HOME\})")
WINDOWS_SWITCH = re.compile(r"/[A-Za-z0-9?][^\s/\"']*")
HOME_PARTS = re.compile(r"(?i)/(?:Users|home|private|Volumes|var[/\\]folders)[/\\]")
HOME_REF = re.compile(r"~|\$HOME\b|\$\{HOME\}")
DRIVE = re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/]")
ALLOWED_DRIVE = re.compile(r"(?i)c:[\\/](?:games[\\/][^\\/\s\"']+|users[\\/](?P<user>[^\\/\s\"']+))")
TOKEN_PREFIX = re.compile(
    r"-----BEGIN|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b"
    r"|\bxox[abp]-[A-Za-z0-9-]{10,}"
)
WORD_SPLIT = re.compile(r"[\s\\/,;:=\"'()\[\]{}<>|]+")
TOKEN_WORD = re.compile(r"[A-Za-z0-9+=_-]+")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_schema: dict[str, Any] | None = None


def load_schema() -> dict[str, Any]:
    global _schema
    if _schema is None:
        with open(SCHEMA_FILE, encoding="utf-8") as handle:
            _schema = json.load(handle)
    return _schema


def _is(kind: str, value: Any) -> bool:
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    table = {"string": str, "boolean": bool, "array": list, "object": dict}
    return isinstance(value, table[kind]) if kind in table else value is None and kind == "null"


def _scalar(spec: dict[str, Any], value: Any, where: str, out: list[str]) -> None:
    if "enum" in spec and value not in spec["enum"]:
        out.append(f"{where}: {value!r} is not one of {', '.join(map(str, spec['enum']))}")
    if isinstance(value, str):
        if "pattern" in spec and not re.search(spec["pattern"], value):
            out.append(f"{where}: {value[:60]!r} has the wrong form")
        if len(value) > spec.get("max_length", 10**9):
            out.append(f"{where}: longer than {spec['max_length']} characters")
    if _is("integer", value) and value < spec.get("minimum", value):
        out.append(f"{where}: below {spec['minimum']}")


def _object(spec: dict[str, Any], value: dict[str, Any], where: str, out: list[str]) -> None:
    if "properties" in spec:
        props = spec["properties"]
        out.extend(f"{where}.{key}: missing" for key in spec.get("required", []) if key not in value)
        out.extend(f"{where}.{key}: unknown key" for key in value if key not in props)
        for key, item in value.items():
            if key in props:
                _check(props[key], item, f"{where}.{key}", out)
        return
    for key, item in value.items():
        if "keys" in spec and not re.search(spec["keys"], str(key)):
            out.append(f"{where}: unknown key {key!r}")
        elif "values" in spec:
            _check(spec["values"], item, f"{where}.{key}", out)


def _check(spec: dict[str, Any], value: Any, where: str, out: list[str]) -> None:
    kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
    if value is None:
        if not spec.get("nullable") and "null" not in kinds:
            out.append(f"{where}: must not be null")
        return
    if not any(_is(kind, value) for kind in kinds):
        out.append(f"{where}: must be {' or '.join(kinds)}")
        return
    _scalar(spec, value, where, out)
    if isinstance(value, list):
        if len(value) > spec.get("max_items", 10**9):
            out.append(f"{where}: more than {spec['max_items']} items")
        for index, item in enumerate(value):
            if "items" in spec:
                _check(spec["items"], item, f"{where}[{index}]", out)
    elif isinstance(value, dict):
        _object(spec, value, where, out)


def entropy(text: str) -> float:
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values()) if text else 0.0


def _token_like(text: str, rules: dict[str, Any]) -> bool:
    if TOKEN_PREFIX.search(text) or re.search(rf"[0-9a-fA-F]{{{rules['hex_run']},}}", text):
        return True
    for word in WORD_SPLIT.split(text):
        if len(word) < rules["token_min_length"] or not TOKEN_WORD.fullmatch(word):
            continue
        mixed = re.search(r"[0-9]", word) and re.search(r"[A-Za-z]", word)
        if mixed and entropy(word) >= rules["token_entropy"]:
            return True
    return False


def _unix_path(text: str) -> bool:
    """A unix path, ~ or $HOME at the start of a word. A one-part /word is a Windows switch, which a GOG play
    task's arguments may hold (compat-34), unless it holds ~ or $HOME; a home folder counts with either
    slash."""
    words = (found.group("word") for found in UNIX_PATH.finditer(text))
    switches_only = all(WINDOWS_SWITCH.fullmatch(word) and not HOME_REF.search(word) for word in words)
    return not switches_only or bool(HOME_PARTS.search(text))


def _drive_problem(text: str, rules: dict[str, Any]) -> str | None:
    for match in DRIVE.finditer(text):
        allowed = ALLOWED_DRIVE.match(text, match.start())
        user = allowed.group("user") if allowed else None
        if allowed is None:
            return "a drive path outside C:\\Games\\<Folder> (use a %USERPROFILE%-relative path)"
        if user is not None and user.lower() not in rules["windows_users"]:
            return f"a Windows user folder other than {' or '.join(rules['windows_users'])}"
    return None


def string_problem(text: str, rules: dict[str, Any], *, hashed: bool = False) -> str | None:
    """Why one string may not be in a recipe, or None."""
    if CONTROL.search(text):
        return "holds line breaks or control characters (file contents are never stored)"
    if len(text) > rules["max_string"]:
        return f"is longer than {rules['max_string']} characters (file contents are never stored)"
    if _unix_path(text):
        return "holds a unix path, ~ or $HOME (recipes use paths relative to the game folder)"
    drive = _drive_problem(text, rules)
    if drive:
        return f"holds {drive}"
    if EMAIL.search(text):
        return "holds an e-mail address"
    if QUERY_URL.search(text):
        return "holds a URL with a query string"
    if not hashed and _token_like(text, rules):
        return "holds a token-like or high-entropy string"
    return None


def privacy_problems(value: Any, where: str = "recipe", rules: dict[str, Any] | None = None) -> list[str]:
    rules = rules or load_schema()["privacy"]
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if re.search(rules["credential_keys"], str(key)):
                found.append(f"{where}.{key}: a credential-like key name")
            why = string_problem(str(key), rules)
            found.extend([f"{where}: the key {str(key)[:40]!r} {why}"] if why else [])
            if isinstance(item, str):
                why = string_problem(item, rules, hashed=str(key).endswith(rules["hash_key_suffix"]))
                found.extend([f"{where}.{key}: {why}"] if why else [])
            else:
                found.extend(privacy_problems(item, f"{where}.{key}", rules))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(privacy_problems(item, f"{where}[{index}]", rules))
    elif isinstance(value, str):
        why = string_problem(value, rules)
        found.extend([f"{where}: {why}"] if why else [])
    return found


def _relative(value: Any, where: str) -> list[str]:
    if not isinstance(value, str) or not value:
        return []
    parts = value.replace("\\", "/").split("/")
    if value.startswith(("/", "\\")) or ".." in parts:
        return [f"{where}: must stay inside the game folder (no leading / and no ..)"]
    return []


def _settings_problems(doc: dict[str, Any]) -> list[str]:
    found = []
    for key, raw in (doc.get("settings") or {}).items():
        try:
            name, spec = settings.key_spec(key)
            if spec.get("storage") == "engine":
                found.append(f"recipe.settings.{key}: the engine belongs in engine.use")
                continue
            settings.coerce(name, spec, raw)
        except GameportError as err:
            found.append(f"recipe.settings.{key}: {err.message}")
    return found


def _path_problems(doc: dict[str, Any]) -> list[str]:
    launch, source = doc.get("launch") or {}, doc.get("source") or {}
    found = _relative(launch.get("exe"), "recipe.launch.exe")
    found += _relative(launch.get("workdir"), "recipe.launch.workdir")
    found += _relative(
        (source.get("fingerprint") or {}).get("main_exe"), "recipe.source.fingerprint.main_exe"
    )
    for index, fix in enumerate(doc.get("fixes") or []):
        if isinstance(fix, dict):
            found += _relative(fix.get("from_glob"), f"recipe.fixes[{index}].from_glob")
            for number, item in enumerate(fix.get("files") or []):
                if isinstance(item, dict):
                    found += _relative(item.get("path"), f"recipe.fixes[{index}].files[{number}].path")
    return found


def problems(doc: Any) -> list[str]:
    """Every reason the document is not a valid, shareable gameport.recipe/1 recipe; empty when it is."""
    found: list[str] = []
    _check(load_schema()["root"], doc, "recipe", found)
    if not isinstance(doc, dict):
        return found
    found += _settings_problems(doc)
    found += _path_problems(doc)
    found += privacy_problems(doc)
    return list(dict.fromkeys(found))


def parse(data: bytes) -> tuple[Any, list[str]]:
    """The JSON document of a recipe file and its problems: size first, then JSON, then the rules."""
    limit = load_schema()["max_bytes"]
    if len(data) > limit:
        return None, [f"the file is {len(data)} bytes; a recipe is at most {limit} bytes"]
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return None, [f"not JSON: {exc}"]
    return doc, problems(doc)


def require(doc: Any, *, what: str = "the recipe") -> None:
    """RECIPE_INVALID (97) naming the failing keys, or nothing."""
    found = problems(doc)
    if found:
        raise invalid(found, what)


def invalid(found: list[str], what: str) -> GameportError:
    return GameportError(
        "RECIPE_INVALID",
        f"{what} fails {len(found)} rule(s): {found[0]}",
        evidence=found[:MAX_SHOWN],
        data={"problems": found},
    )
