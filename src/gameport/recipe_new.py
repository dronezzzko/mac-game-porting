"""Building a new recipe (DESIGN.md section 10.1) from port's inspection report, the new bottle and the
settings port applied: the main program's fingerprint, the store and its ids, the game engine, the verdict
markers, the engine data's file fixes (data/engines.json "fixes", never applied here), and what a matching
curated recipe in <repo>/recipes/ adds. Nothing here writes; recipe.create_game saves the result."""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any

from gameport import layout, recipe_check, settings, signatures
from gameport.errors import DATA_DIR, REPO_DIR
from gameport.filetree import sha256_file

CURATED_DIR = os.path.join(REPO_DIR, "recipes")
ENGINES_FILE = os.path.join(DATA_DIR, "engines.json")
MOVED_SETTINGS = ("launch.args", "launch.workdir", "windows.version")
DLL_PREFIX = "dll_overrides."
MARKER_GROUPS = ("anticheat", "drm", "store", "launchers")
MARKER_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
GPTK_VERSION = re.compile(r"[0-9][0-9a-z.]{0,31}")
FINGERPRINT_KEYS = ("main_exe_size", "main_exe_sha256", "file_count")
MAX_COUNT = 200_000


def fingerprint(folder: str, exe_rel: str) -> dict[str, Any]:
    """main_exe with its size and sha256, and the number of files in the game folder (links not followed)."""
    exe = os.path.join(folder, *exe_rel.split("/"))
    count = 0
    for _, _, files in os.walk(folder):
        count += len(files)
        if count > MAX_COUNT:
            break
    return {
        "main_exe": exe_rel,
        "main_exe_size": os.path.getsize(exe),
        "main_exe_sha256": sha256_file(exe),
        "file_count": count,
    }


def same_game(fp: dict[str, Any], other: dict[str, Any]) -> bool:
    """The same main program name, and the same size, sha256 and file count wherever `other` records them."""
    name, wanted = (os.path.basename(str(item.get("main_exe"))).lower() for item in (fp, other))
    keys = [key for key in FINGERPRINT_KEYS if other.get(key) is not None]
    return name == wanted and bool(keys) and all(other[key] == fp.get(key) for key in keys)


def find_curated(fp: dict[str, Any], folder: str = CURATED_DIR) -> tuple[str, dict[str, Any]] | None:
    """The valid curated recipe whose fingerprint matches; invalid files are skipped."""
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        if not name.endswith(".json") or not os.path.isfile(path):
            continue
        with open(path, "rb") as handle:
            doc, found = recipe_check.parse(handle.read())
        if not found and same_game(fp, doc["source"]["fingerprint"]):
            return path, doc
    return None


def split_settings(values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Bottle settings -> the recipe's settings, its dll_overrides, and the keys a recipe keeps elsewhere."""
    plain: dict[str, Any] = {}
    dlls: dict[str, str] = {}
    moved: dict[str, Any] = {}
    for key, value in values.items():
        if key.startswith(DLL_PREFIX):
            dlls[key[len(DLL_PREFIX) :]] = value
        elif key in MOVED_SETTINGS:
            moved[key] = value
        elif settings.key_spec(key)[1].get("storage") is None:
            plain[key] = value
    return plain, dlls, moved


def canonical(values: dict[str, Any] | None) -> dict[str, Any]:
    """Port's settings in their canonical form (the engine choice is the bottle's pin, not a setting)."""
    result = {}
    for key, raw in (values or {}).items():
        name, spec = settings.key_spec(key)
        if spec.get("storage") != "engine":
            result[name] = settings.coerce(name, spec, raw)
    return result


def store(inspection: dict[str, Any]) -> tuple[str | None, dict[str, str]]:
    meta = inspection.get("metadata") or {}
    ids: dict[str, str] = {}
    for item in meta.get("gog") or []:
        if re.fullmatch(r"[0-9]{1,20}", str(item.get("game_id") or "")):
            ids.setdefault("gog", str(item["game_id"]))
    for appid in meta.get("steam_appids") or []:
        if re.fullmatch(r"[0-9]{1,12}", str(appid)):
            ids.setdefault("steam", str(appid))
    if "gog" in ids:
        return "gog", ids
    if "steam" in ids:
        return "steam", ids
    return ("epic" if meta.get("egstore") else None), ids


def markers(inspection: dict[str, Any]) -> list[str]:
    """Inspection's marker ids as "group:id" (store:gog-info, anticheat:eac-eos ...)."""
    found = set()
    for group, items in (inspection.get("markers") or {}).items():
        for item in (items or []) if group in MARKER_GROUPS else []:
            if MARKER_ID.fullmatch(str(item.get("id"))):
                found.add(f"{group}:{item['id']}")
    return sorted(found)[:32]


def engine_fixes(inspection: dict[str, Any], exe_rel: str) -> list[dict[str, Any]]:
    """The file fixes engine data allows for the game's engine, with {exe_stem} and {exe_dir} filled in."""
    with open(ENGINES_FILE, encoding="utf-8") as handle:
        engines = json.load(handle).get("engines", [])
    names = {str(item.get("name")) for item in inspection.get("engine") or []}
    stem = os.path.splitext(os.path.basename(exe_rel))[0]
    folder = os.path.dirname(exe_rel) or "."
    fixes = []
    for engine in engines:
        for fix in (engine.get("fixes") or []) if engine.get("name") in names else []:
            glob = fix["from_glob"].replace("{exe_stem}", stem).replace("{exe_dir}", folder)
            fixes.append(
                {
                    "id": fix["id"],
                    "op": fix["op"],
                    "from_glob": os.path.normpath(glob),
                    "applied": False,
                    "files": [],
                    "reason": fix["reason"],
                    "offer_on": list(fix.get("offer_on", [])),
                    "source": fix.get("source"),
                }
            )
    return fixes


def log_switch(engine_name: str | None) -> list[str]:
    """The engine log switch that data/signatures.json gives for the game's engine (Unity players: -logFile,
    unity-40); the D3DMetal proof reads the adapter from that log, game.log in the run folder."""
    for item in signatures.load().get("adapters", []):
        if engine_name and item.get("engine") == engine_name and item.get("log_args"):
            return list(item["log_args"])
    return []


def engine_part(root: str, record: dict[str, Any], requires: list[str]) -> dict[str, Any]:
    """The recipe's engine block; min_gptk is the version gptk import recorded, which is D3DMetal's
    CFBundleShortVersionString (gptk_verify.read_version), such as 4.0b3."""
    runtime, gptk = layout.split_engine_id(record["engine"])
    version = None
    if gptk:
        try:
            with open(layout.gptk_import_json(root, gptk), encoding="utf-8") as handle:
                version = json.load(handle).get("version")
        except (OSError, ValueError, AttributeError):
            version = None
    if isinstance(version, dict):
        version = version.get("CFBundleShortVersionString")
    if not (isinstance(version, str) and GPTK_VERSION.fullmatch(version)):
        version = None
    return {
        "use": "default",
        "min_runtime": runtime,
        "min_gptk": version,
        "requires": requires,
        "tested_with": None,
    }


def new_recipe(
    game_id: str,
    title: str,
    inspection: dict[str, Any],
    record: dict[str, Any],
    *,
    root: str,
    mode: str,
    fp: dict[str, Any],
    args: list[str],
    values: dict[str, Any],
) -> dict[str, Any]:
    """A gameport.recipe/1 document for a game port has just put into its bottle."""
    plain, dlls, moved = split_settings(values)
    backend = inspection.get("backend") or {}
    wanted = plain.get("backend", "auto")
    d3dmetal = wanted == "d3dmetal" or (wanted == "auto" and backend.get("recommended") == "d3dmetal")
    shop, ids = store(inspection)
    engines = inspection.get("engine") or []
    engine = {"name": str(engines[0]["name"])[:64], "version": engines[0].get("version")} if engines else None
    installer = inspection.get("installer") if inspection.get("kind") == "installer" else None
    tier = (inspection.get("verdict") or {}).get("tier") or "info"
    return {
        "schema": recipe_check.RECIPE_SCHEMA,
        "id": game_id,
        "title": " ".join(title.split())[:200],
        "source": {
            "kind": "installer" if installer else "folder",
            "store": shop,
            "store_ids": ids,
            "engine": engine,
            "fingerprint": fp,
        },
        "install": {"mode": mode, "installer": {"type": installer["type"]} if installer else None},
        "engine": engine_part(root, record, ["d3dmetal"] if d3dmetal else []),
        "bottle": {
            "windows_version": moved.get("windows.version", "inherit"),
            "sync": record.get("sync") or "none",
            "isolation": "strict",
            "deps": [],
        },
        "launch": {
            "exe": fp["main_exe"],
            "workdir": moved.get("launch.workdir", "."),
            "args": list(moved.get("launch.args", args)),
            "log_args": log_switch(engine["name"] if engine else None),
        },
        "settings": plain,
        "dll_overrides": dlls,
        "fixes": [],
        "verdict": {"tier": tier, "markers": markers(inspection)},
        "verification": {
            "d3dmetal_proven": None,
            "window_seen": None,
            "main_menu": "unconfirmed",
            "checked_on": None,
        },
        "status": "untested",
        "provisional": "gptk-absent" if backend.get("provisional") else None,
        "history": [],
    }


def merge_curated(
    doc: dict[str, Any], curated: dict[str, Any], *, keep_args: bool, keep_values: bool
) -> None:
    """What a matching curated recipe adds: its log switch, its fix definitions (not applied), and its
    arguments and settings unless port gave its own."""
    doc["launch"]["log_args"] = list(curated["launch"].get("log_args") or doc["launch"]["log_args"])
    if not keep_args:
        doc["launch"]["args"] = list(curated["launch"].get("args") or [])
    if not keep_values:
        doc["settings"], doc["dll_overrides"] = dict(curated["settings"]), dict(curated["dll_overrides"])
    known = {fix["id"] for fix in doc["fixes"]}
    for fix in curated["fixes"]:
        if fix["id"] not in known:
            doc["fixes"].append({**copy.deepcopy(fix), "applied": False, "files": []})
