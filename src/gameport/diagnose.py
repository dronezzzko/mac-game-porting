"""`gameport game diagnose ID [--run latest|UTC]` (DESIGN.md section 11.3): read one launch's run folder, sort
the evidence into signals that look good (window seen, D3DMetal loaded and proven, no failure signature) and
the failure signatures that matched (data/signatures.json, in its fixed priority order), and propose at most
one change: the first step of a matched signature's ladder that is available and not tried yet. A change
counts as tried once the ledger records it undone or failed; a check, wait or user step once it was proposed
for an earlier run. Nothing is proposed while an earlier change waits for its verdict. After 5 undone changes,
or when the ladder runs out, the recipe becomes not-working and the evidence folder is named, with the routes
that are left listed as facts only. gameport.signatures does the matching."""

from __future__ import annotations

import json
import os
import re
import shlex
from typing import Any

from gameport import bottle, changes, effects, layout, ledger, recipe, runlogs, settings, signatures
from gameport.errors import GameportError
from gameport.log import redact, utc_iso

MAX_REJECTED = 5
DIAGNOSIS = "diagnose.json"
KEEP = 50
CHANGES = ("set", "unset", "fix", "deps")
SETTING_KINDS = ("setting", "engine")


def _record_path(root: str, game_id: str) -> str:
    return os.path.join(layout.game_dir(root, game_id), DIAGNOSIS)


def proposals(root: str, game_id: str) -> list[dict[str, Any]]:
    path = _record_path(root, game_id)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    items = data.get("proposals") if isinstance(data, dict) else None
    return [item for item in items or [] if isinstance(item, dict)]


class Case:
    """What one diagnosis looks at: the game, its bottle, recipe, ledger and the run's facts."""

    def __init__(self, ctx: Any, game_id: str, bottle_id: str, folder: str) -> None:
        self.ctx, self.game_id, self.bottle_id = ctx, game_id, bottle_id
        self.record = bottle.load(ctx.state, bottle_id)
        self.doc = recipe.try_load(ctx.state.root, game_id) or {}
        self.run = os.path.basename(folder)
        self.launch = runlogs.read(folder)
        self.data = signatures.load()
        self.facts = signatures.facts(self.launch, self.data)
        self.files = signatures.Run(folder, ctx.home)
        self.ledger = ledger.changes(ctx.state, bottle_id)
        self.earlier = [p for p in proposals(ctx.state.root, game_id) if p.get("run") != self.run]

    def variables(self, groups: dict[str, str]) -> dict[str, str | None]:
        runtime, gptk = layout.split_engine_id(self.record["engine"])
        stored = self.record.get("settings") or {}
        disabled = [k for k, v in sorted(stored.items()) if k.startswith("dll_overrides.") and v == ""]
        return {
            "id": self.game_id,
            "engine": self.record["engine"],
            "runtime": runtime,
            "gptk": gptk,
            "dll": (groups.get("dll") or "").lower().removesuffix(".dll") or None,
            "disabled_override": disabled[0] if disabled else None,
            "unity_windowed_args": self.data.get("unity_windowed_args"),
            **({"verb": groups["verb"]} if groups.get("verb") else {}),
        }


def _fill(text: str | None, values: dict[str, str | None]) -> str | None:
    """text with every {name} filled in; None when a name it needs has no value."""
    if text is None:
        return None
    for name, value in values.items():
        if "{" + name + "}" in text:
            if value is None:
                return None
            text = text.replace("{" + name + "}", value)
    return None if "{" in text else text


def _base(step: dict[str, Any], signature_id: str, text: str | None = None) -> dict[str, Any]:
    return {
        "signature": signature_id,
        "kind": step["kind"],
        "text": text or step.get("text"),
        "command": None,
        "reversible": step["kind"] in CHANGES,
        "experimental": False,
    }


def _undone(case: Case, kinds: tuple[str, ...], key: str, after: Any = None) -> bool:
    finished = (ledger.UNDONE, ledger.FAILED)
    return any(
        e["kind"] in kinds
        and e["key"] == key
        and e["result"] in finished
        and (after is None or e["after"] == after)
        for e in case.ledger
    )


def _setting(case: Case, step: dict[str, Any], sig: str, values: dict[str, str | None]) -> dict | None:
    key, raw = _fill(step["key"], values), _fill(step.get("value"), values)
    if key is None or (step["kind"] == "set" and raw is None):
        return None
    try:
        name, spec = settings.key_spec(key)
        value = spec["default"] if step["kind"] == "unset" else settings.coerce(name, spec, raw)
    except GameportError:
        return None
    if spec.get("storage") == "engine" and not os.path.isfile(layout.engine_wine(case.ctx.state.root, value)):
        return None
    current = settings.value(case.record, name, spec)
    if name == "launch.args" and current == spec["default"]:
        current = list((case.doc.get("launch") or {}).get("args") or []) or current
    facts = effects.engine_facts(case.ctx.state.root, case.record["engine"])
    if current == value or _undone(case, SETTING_KINDS, name, value):
        return None
    if value != spec["default"] and effects.blockers(name, spec, value, case.record, facts):
        return None
    item = _base(step, sig)
    shown = raw if isinstance(raw, str) else changes.display(value)
    if step["kind"] == "unset":
        item["command"] = f"gameport game unset {case.game_id} {name}"
    else:
        item["command"] = f"gameport game set {case.game_id} {shlex.quote(f'{name}={shown}')}"
    item.update(key=name, value=value, experimental=settings.experimental(spec, value))
    return item


def _fix(case: Case, step: dict[str, Any], sig: str) -> dict | None:
    offer = step.get("offer") or sig
    fixes = [f for f in case.doc.get("fixes") or [] if not f["applied"] and offer in f["offer_on"]]
    fixes = [f for f in fixes if not _undone(case, ("fix",), f["id"])]
    if not fixes:
        return None
    if (case.record.get("in_place") or {}).get("target"):
        text = "File fixes change only a copy, and this game runs in place: port it again as a copy first."
        return {**_base({"kind": "user"}, sig, text), "fix": fixes[0]["id"]}
    item = _base(step, sig, f"{step.get('text') or fixes[0]['reason']} ({fixes[0]['reason']})")
    item.update(fix=fixes[0]["id"], command=f"gameport game fix {case.game_id} apply {fixes[0]['id']}")
    return item


def _deps(case: Case, step: dict[str, Any], sig: str, groups: dict[str, str]) -> dict | None:
    verbs = signatures.signature(sig, case.data).get("verbs", {})
    dll = groups.get("dll") or ""
    verb = next((v for pattern, v in verbs.items() if re.search(pattern, dll)), None)
    if verb is None:
        text = f"The game needs {dll or 'a Windows library'}, which no allowlisted dependency provides."
        return _base({"kind": "user"}, sig, text)
    if any(e["kind"] == "deps" and e["key"] == verb for e in case.ledger):
        return None
    item = _base(step, sig)
    item.update(verb=verb, command=f"gameport game deps {case.game_id} add {verb}")
    return item


def _other(case: Case, step: dict[str, Any], sig: str, values: dict) -> dict | None:
    item = _base(step, sig)
    if step.get("command"):
        item["command"] = _fill(step["command"], values)
        if item["command"] is None:
            return None
    if step.get("code"):
        item["code"] = step["code"]
    return item


def candidate(case: Case, step: dict[str, Any], sig: str, index: int, groups: dict[str, str]) -> dict | None:
    """The proposal for one ladder step, or None when it is not available or was tried."""
    if "when" in step and not signatures.holds(step["when"], case.files, case.facts, [], {}):
        return None
    values = case.variables(groups)
    kind = step["kind"]
    if kind in ("set", "unset"):
        found = _setting(case, step, sig, values)
    elif kind == "fix":
        found = _fix(case, step, sig)
    elif kind == "deps":
        found = _deps(case, step, sig, groups)
    else:
        found = _other(case, step, sig, values)
    if found is None:
        return None
    tried = any(p.get("signature") == sig and p.get("step") == index for p in case.earlier)
    if tried and found["kind"] not in (*CHANGES, "stop"):
        return None
    return {**found, "step": index}


def propose(case: Case, failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The first available, untried step of the first matched signature that has one; without a matched
    signature, the fallback ladder (a diagnose launch first, then a fix offered for a black screen)."""
    ladders = [(m["id"], signatures.signature(m["id"], case.data)["ladder"], m["groups"]) for m in failures]
    if not failures:
        ladders = [("fallback", case.data.get("fallback", []), {})]
    for sig, ladder, groups in ladders:
        for index, step in enumerate(ladder):
            found = candidate(case, step, sig, index, groups)
            if found is not None:
                return found
    return None


def symptom(launch: dict[str, Any], facts: dict[str, Any]) -> str:
    end = launch.get("exit") or {}
    if facts["exited"]:
        return f"the game closed after {end.get('after_s') or 0:.0f} s (exit code {end.get('rc')})"
    if facts["no_window"]:
        return f"the game ran {launch.get('observed_s') or 0:.0f} s without showing a window"
    if facts["window_seen"]:
        text = f"the game showed a window after {facts['first_window_s'] or 0:.0f} s"
        if facts["requires_d3dmetal"] and not facts["proven"]:
            text += "; D3DMetal is not proven"
            if facts["d3dmetal_adapter"] is False:
                text += ": the engine log names another adapter"
        return text
    if launch.get("mode") in ("plain", "launcher"):
        return "the last launch was not watched: launch it with --test --diagnose"
    return "the game started; no window was seen"


def good_signals(facts: dict[str, Any], failures: list[dict[str, Any]]) -> list[str]:
    found = []
    if facts["window_seen"]:
        found.append(f"the game's window was up after {facts['first_window_s'] or 0:.0f} s")
    if facts["d3dmetal_mapped"]:
        found.append("D3DMetal was loaded in the game")
    if facts["proven"] and facts["proof_level"] == "two-signal":
        found.append("D3DMetal rendered: both proof signals")
    elif facts["proven"]:
        found.append("D3DMetal rendered: it is mapped in the game, and no engine log named another adapter")
    if not failures:
        found.append("no known failure signature matched")
    return found


def _remember(state: Any, game_id: str, run: str, proposal: dict[str, Any]) -> None:
    same = (run, proposal["signature"], proposal["step"])
    items = [
        p for p in proposals(state.root, game_id) if (p.get("run"), p.get("signature"), p.get("step")) != same
    ]
    keys = ("signature", "step", "kind", "command", "key", "fix", "verb")
    items.append({"run": run, "at": utc_iso(), **{k: proposal.get(k) for k in keys}})
    state.host.write_json(_record_path(state.root, game_id), {"proposals": items[-KEEP:]})


def _stop(case: Case, result: dict[str, Any], reason: str) -> dict[str, Any]:
    def change(doc: dict[str, Any]) -> None:
        doc["status"] = "not-working"
        last = doc["history"][-1] if doc["history"] else {}
        if last.get("result") != "not-working" or last.get("evidence") != reason[:300]:
            doc["history"].append(recipe.history_item("the one-change loop stopped", "not-working", reason))

    recipe.update(case.ctx.state, case.game_id, change)
    result["stop"] = {"reason": reason, "evidence": result["evidence"], "routes": case.data.get("routes", [])}
    result["message"] = f"the game does not run yet: {reason}; the evidence is in {result['evidence']}"
    return result


def diagnose(ctx: Any, game_id: str, run: str | None = None) -> dict[str, Any]:
    """{symptom, matched, good, proposed_change (at most one), stop, evidence, ...} for the latest (or a
    named) launch of the game."""
    state = ctx.state
    bottle_id = bottle.bottle_for_game(state, game_id)
    folder = runlogs.resolve(state.root, bottle_id, run)
    case = Case(ctx, game_id, bottle_id, folder)
    found = signatures.match(case.files, case.facts, case.data)
    failures = [m for m in found if not m["anti"]]
    shown = [{k: m[k] for k in ("id", "summary", "evidence", "basis", "facts")} for m in failures]
    result: dict[str, Any] = {
        "game": game_id,
        "bottle": bottle_id,
        "run": case.run,
        "evidence": redact(folder, ctx.home),
        "symptom": symptom(case.launch, case.facts),
        "good": good_signals(case.facts, failures),
        "matched": shown,
        "notes": [{"id": m["id"], "summary": m["summary"]} for m in found if m["anti"]],
        "rejected": ledger.rejected(state, bottle_id),
        "proposed_change": None,
        "stop": None,
    }
    waiting = ledger.pending(state, bottle_id)
    if waiting is not None:
        result["pending"] = {k: waiting.get(k) for k in ("seq", "kind", "key", "before", "after")}
        result["message"] = (
            f"{ledger.describe(waiting)} still waits for its verdict: keep it or undo it first"
        )
        result["next_step"] = {"command": f"gameport game undo {game_id}"}
        return result
    if result["rejected"] >= MAX_REJECTED:
        return _stop(case, result, f"{result['rejected']} changes were tried and undone")
    proposal = propose(case, failures)
    if proposal is None:
        return _stop(case, result, "no known change is left to try")
    _remember(state, game_id, case.run, proposal)
    result["proposed_change"] = proposal
    if proposal["kind"] == "stop":
        return {**_stop(case, result, proposal["text"]), "proposed_change": proposal}
    what = (
        f"{len(failures)} failure signature(s) matched" if failures else "no known failure signature matched"
    )
    result["message"] = f"{what}; proposed: {proposal['command'] or proposal['text']}"
    result["next_step"] = (
        {"command": proposal["command"]} if proposal["command"] else {"text": proposal["text"]}
    )
    return result
