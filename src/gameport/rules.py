"""Vendored detection data (DESIGN 3.1 "Detection data", 8.1 steps 3 and 5, 8.5).

- SteamDB's file-name rules, data/rules/steamdb-rules.ini, a byte-for-byte copy of rules.ini at 243cf74192
  (MIT; compat-10). Python 3.9 compiles all 401 after three mechanical rewrites (compat-48); like SteamDB's
  matcher, rules are grouped by file extension and matched case-insensitively on paths relative to the game
  folder, and Evidence hits only feed the second, deducing pass (data/engines.json "deduce").
- AreWeAntiCheatYet's games.json, data/rules/awacy-games.json, a copy at 6c26305efc (MIT; compat-01). It is
  looked up by Steam id, Epic namespace or exact title only, and its statuses describe Linux (compat-02).
- data/rules/protectors.json: Detect It Easy's PE heuristics at 987f00d813 ported to data (MIT; compat-56).
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Callable

from gameport.errors import DATA_DIR, GameportError
from gameport.pe import PE, PEError

STEAMDB_FILE = os.path.join(DATA_DIR, "rules", "steamdb-rules.ini")
AWACY_FILE = os.path.join(DATA_DIR, "rules", "awacy-games.json")
PROTECTORS_FILE = os.path.join(DATA_DIR, "rules", "protectors.json")
MAIN_EXE_FILE = os.path.join(DATA_DIR, "main-exe.json")
STEAMDB_SHA256 = "719633617b1cbb394c837203889414bba6c6b310d6e6229c0e70efa5c2b2507d"
AWACY_SHA256 = "0efecbb16b75f1c447039292d13099d07616b2e14ac3c9a3a987cffd2dbdf70f"
REWRITES = (("++", "+"), ("}+", "}"), ("(?>", "(?:"))
SIMPLE_EXTENSION = re.compile(r"\\\.(?:(?P<one>\w+)|\(\?:(?P<many>[\w|]+)\))\$$")
MAX_EVIDENCE = 5
IMAGE_SEARCH_LIMIT = 128 * 1024 * 1024
TRADEMARKS = re.compile("[\u2122\u00ae\u00a9]")
EXECUTABLE_EXTENSIONS = ("EXE", "X86", "X86_32", "X86_64")
COMMON_PREFIX = "(?:^|/)"


@dataclass(frozen=True)
class Rule:
    section: str
    name: str
    pattern: str
    line: int

    @property
    def key(self) -> str:
        return f"{self.section}.{self.name}"


def data_error(path: str, problem: object) -> GameportError:
    rel = os.path.relpath(path, os.path.dirname(DATA_DIR))
    return GameportError(
        "INTERNAL", f"{rel} is unreadable: {problem}", next_step="Restore the file from git."
    )


def load_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise data_error(path, exc) from exc


@functools.cache
def data_file(name: str) -> dict[str, Any]:
    """data/<name> (markers.json, engines.json, main-exe.json), read once; a JSON object or INTERNAL."""
    path = os.path.join(DATA_DIR, name)
    value = load_json(path)
    if not isinstance(value, dict):
        raise data_error(path, "not a JSON object")
    return value


def file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_steamdb(text: str) -> list[Rule]:
    """[Section] headers and `Name = regex ; comment` lines; `Name[]` repeats a name (compat-48)."""
    rules: list[Rule] = []
    section = ""
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        name, sep, value = line.partition("=")
        if not sep or not section:
            raise ValueError(f"line {number} is neither a section nor a rule")
        pattern = value.split(" ;", 1)[0].strip()
        for old, new in REWRITES:
            pattern = pattern.replace(old, new)
        name = name.strip()
        rules.append(Rule(section, name[:-2] if name.endswith("[]") else name, pattern, number))
    return rules


class SteamDB:
    """SteamDB's matcher: one combined regex per section, extension and "(?:^|/)" prefix, longest rule
    first; each regex reports at most one rule per path (compat-48)."""

    def __init__(self, rules: list[Rule]) -> None:
        self.rules = rules
        groups: dict[tuple[str, str, bool], list[int]] = {}
        for index, rule in enumerate(rules):
            found = SIMPLE_EXTENSION.search(rule.pattern.lower())
            if found is None:
                extensions = [""]
            else:
                extensions = [found.group("one")] if found.group("one") else found.group("many").split("|")
            prefixed = rule.pattern.startswith(COMMON_PREFIX)
            for extension in extensions:
                groups.setdefault((rule.section, extension, prefixed), []).append(index)
        self.by_extension: dict[str, list[re.Pattern[str]]] = {}
        for (_, extension, _), indexes in groups.items():
            indexes.sort(key=lambda i: -len(rules[i].pattern))
            combined = "|".join(f"(?P<r{i}>{rules[i].pattern})" for i in indexes)
            self.by_extension.setdefault(extension, []).append(re.compile(combined, re.IGNORECASE))

    def match(self, paths: Iterable[str]) -> dict[str, list[str]]:
        """{"Section.Name": [paths, at most MAX_EVIDENCE]} for relative paths; folders end with /."""
        hits: dict[str, list[str]] = {}
        generic = self.by_extension.get("", [])
        for path in paths:
            low = path.lower()
            base = low.rsplit("/", 1)[-1]
            extension = base.rsplit(".", 1)[1] if "." in base else ""
            regexes = generic + self.by_extension.get(extension, []) if extension else generic
            for regex in regexes:
                found = regex.search(low)
                if found is None:
                    continue
                group = next(name for name, value in found.groupdict().items() if value is not None)
                seen = hits.setdefault(self.rules[int(group[1:])].key, [])
                if len(seen) < MAX_EVIDENCE:
                    seen.append(path)
        return hits


@functools.cache
def steamdb() -> SteamDB:
    try:
        with open(STEAMDB_FILE, encoding="utf-8") as handle:
            return SteamDB(parse_steamdb(handle.read()))
    except (OSError, ValueError, re.error) as exc:
        raise data_error(STEAMDB_FILE, exc) from exc


def godot_pairs(files: Iterable[str]) -> bool:
    """SteamDB's IsEngineGodot: a .pck named like an executable beside it, or only data.pck files."""
    packs, stems = [], set()
    for path in (f.upper() for f in files):
        folder, _, base = path.rpartition("/")
        stem, dot, extension = base.rpartition(".")
        if dot and extension == "PCK":
            packs.append(path)
        elif not dot:
            stems.add(path + ".PCK")
        elif extension in EXECUTABLE_EXTENSIONS:
            stems.add((folder + "/" if folder else "") + stem + ".PCK")
    if any(pack in stems for pack in packs):
        return True
    return bool(packs) and all(pack.rsplit("/", 1)[-1] == "DATA.PCK" for pack in packs)


DEDUCE_CHECKS: dict[str, Callable[[list[str]], bool]] = {"godot_pairs": godot_pairs}


def deduce(keys: set[str], files: list[str], rules: list[dict[str, Any]]) -> str | None:
    """The second pass over Evidence hits (SteamDB's TryDeduceEngine, as data): the first rule that holds."""
    for rule in rules:
        if not all(k in keys for k in rule.get("all", ())) or any(k in keys for k in rule.get("none", ())):
            continue
        groups = rule.get("any")
        if groups and not any(all(k in keys for k in group) for group in groups):
            continue
        at_least = rule.get("at_least")
        if at_least and sum(k in keys for k in at_least["of"]) < at_least["count"]:
            continue
        check = rule.get("check")
        if check and not DEDUCE_CHECKS[check](files):
            continue
        return str(rule["engine"])
    return None


def normalise_title(text: str) -> str:
    """Case, width, trademark signs and punctuation removed, so "Title: Sub™" equals "title sub"."""
    text = unicodedata.normalize("NFKC", TRADEMARKS.sub("", text)).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


class Awacy:
    """AWACY entries by Steam id, Epic namespace and normalised title (compat-01)."""

    def __init__(self, games: list[dict[str, Any]]) -> None:
        self.tables: dict[str, dict[str, dict[str, Any]]] = {"steam": {}, "epic": {}, "name": {}}
        for game in games:
            ids = game.get("storeIds") if isinstance(game.get("storeIds"), dict) else {}
            if isinstance(ids.get("steam"), (str, int)):
                self.tables["steam"].setdefault(str(ids["steam"]), game)
            epic = ids.get("epic")
            if isinstance(epic, dict) and isinstance(epic.get("namespace"), str):
                self.tables["epic"].setdefault(epic["namespace"].lower(), game)
            if isinstance(game.get("name"), str):
                self.tables["name"].setdefault(normalise_title(game["name"]), game)

    def lookup(
        self, *, steam: Iterable[str] = (), epic: Iterable[str] = (), titles: Iterable[str] = ()
    ) -> dict[str, Any] | None:
        """The first match by Steam id, then Epic namespace, then title; statuses are Linux statuses."""
        keys = (
            ("steam", [str(s).strip() for s in steam]),
            ("epic", [e.lower() for e in epic]),
            ("name", [normalise_title(t) for t in titles]),
        )
        for by, candidates in keys:
            for key in candidates:
                game = self.tables[by].get(key)
                if game is not None and key:
                    return {
                        "match": game.get("name"),
                        "by": by,
                        "status": game.get("status"),
                        "anticheats": [str(a) for a in game.get("anticheats") or []],
                        "meaning": "Linux",
                    }
        return None


@functools.cache
def awacy() -> Awacy:
    games = load_json(AWACY_FILE)
    if not isinstance(games, list):
        raise data_error(AWACY_FILE, "not a JSON array")
    return Awacy([g for g in games if isinstance(g, dict)])


def byte_pattern(text: str) -> list[int | None]:
    """DIE-style hex with ?? for any byte; spaces are ignored."""
    compact = text.replace(" ", "")
    if len(compact) % 2:
        raise ValueError(f"odd-length byte pattern {text!r}")
    return [
        None if compact[i : i + 2] == "??" else int(compact[i : i + 2], 16) for i in range(0, len(compact), 2)
    ]


def pattern_at(data: bytes, pattern: list[int | None]) -> bool:
    return len(data) >= len(pattern) and all(p is None or data[i] == p for i, p in enumerate(pattern))


class _Facts:
    """What the protector conditions look at, read once per PE."""

    def __init__(self, pe: PE) -> None:
        self.pe = pe
        self.names = [s.name for s in pe.sections]
        self.imports = pe.imports()
        self.dlls = [item["dll"].lower() for item in self.imports]
        self.functions = {f for item in self.imports for f in item["functions"] if isinstance(f, str)}
        self.exports = pe.exports()
        self.ep = pe.ep_bytes()

    def section_of(self, rva: int) -> int | None:
        return next((i for i, s in enumerate(self.pe.sections) if rva and s.contains(rva)), None)

    def numbered_last(self) -> bool:
        skip = {self.section_of(self.pe.dirs[2][0]), self.section_of(self.pe.dirs[5][0])}
        for index in range(len(self.names) - 1, -1, -1):
            if index in skip:
                continue
            name = self.names[index]
            if index > 0 and name == ".vmp0":
                return True
            digit = name[-1:]
            if digit in ("1", "2", "3") and index > int(digit):
                return all(name[:-1] + str(n) in self.names for n in range(int(digit)))
            return False
        return False

    def in_image(self, hexed: str) -> bool:
        if not self.pe.sections:
            return False
        needle = bytes.fromhex(hexed)
        start = self.pe.sections[0].raw
        return self.pe.r.find(needle, start, self.pe.image_end(), IMAGE_SEARCH_LIMIT) >= 0

    def overlay_starts(self, hexed: str) -> bool:
        overlay = self.pe.overlay()
        pattern = byte_pattern(hexed)
        return bool(overlay) and pattern_at(self.pe.r.read(overlay["offset"], len(pattern)), pattern)


def _sets(rule_value: str, protector: dict[str, Any]) -> list[str]:
    return list(protector.get("section_sets", {}).get(rule_value, []))


CONDITIONS: dict[str, Callable[[_Facts, Any, dict[str, Any]], bool]] = {
    "native": lambda f, v, p: (f.pe.clr() is None) == bool(v),
    "bits": lambda f, v, p: f.pe.bits == v,
    "min_sections": lambda f, v, p: len(f.names) >= v,
    "min_imports": lambda f, v, p: len(f.dlls) >= v,
    "signed": lambda f, v, p: (f.pe.certificate() is not None) == bool(v),
    "sections_all": lambda f, v, p: all(name in f.names for name in v),
    "section_any": lambda f, v, p: any(re.fullmatch(rx, n) for rx in v for n in f.names),
    "section_set": lambda f, v, p: any(re.fullmatch(rx, n) for rx in _sets(v, p) for n in f.names),
    "last_sections": lambda f, v, p: f.names[-len(v) :] == list(v),
    "numbered_last_section": lambda f, v, p: f.numbered_last() == bool(v),
    "import": lambda f, v, p: any(dll.lower() in f.dlls for dll in v),
    "import_regex": lambda f, v, p: any(re.search(v, dll, re.IGNORECASE) for dll in f.dlls),
    "import_function": lambda f, v, p: any(name in f.functions for name in v),
    "single_ordinal_import": lambda f, v, p: any(
        len(i["functions"]) == 1 and isinstance(i["functions"][0], int) for i in f.imports
    ),
    "export_regex": lambda f, v, p: any(re.fullmatch(v, name) for name in f.exports),
    "import_and_ep_in_last_section": lambda f, v, p: (
        bool(f.names) and f.section_of(f.pe.dirs[1][0]) == f.section_of(f.pe.entry_rva) == len(f.names) - 1
    ),
    "ep": lambda f, v, p: any(pattern_at(f.ep, byte_pattern(text)) for text in v),
    "overlay_prefix": lambda f, v, p: f.overlay_starts(v),
    "bytes_in_image": lambda f, v, p: f.in_image(v),
}
RULE_LABELS = {"version", "options"}


@functools.cache
def protectors() -> tuple[dict[str, Any], ...]:
    data = load_json(PROTECTORS_FILE)
    items = data.get("protectors") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise data_error(PROTECTORS_FILE, "no protectors list")
    for item in items:
        for rule in item.get("rules", []):
            unknown = set(rule) - set(CONDITIONS) - RULE_LABELS
            if unknown:
                raise data_error(PROTECTORS_FILE, f"{item.get('id')}: unknown conditions {sorted(unknown)}")
    return tuple(items)


def protector_hits(pe: PE) -> list[dict[str, Any]]:
    """Every protector (DIE-derived) whose rule holds for this PE, with the first matching rule's labels."""
    facts = _Facts(pe)
    found = []
    for item in protectors():
        for rule in item.get("rules", []):
            try:
                ok = all(CONDITIONS[key](facts, rule[key], item) for key in CONDITIONS if key in rule)
            except PEError:
                ok = False
            if ok:
                hit = {k: item[k] for k in ("id", "name", "kind", "tier", "why", "source") if k in item}
                hit.update({k: rule[k] for k in RULE_LABELS if k in rule})
                found.append(hit)
                break
    return found
