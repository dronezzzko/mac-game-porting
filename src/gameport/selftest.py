"""`gameport selftest [d3d11|d3d12|media|all] [--engine ID] [--negative-control] [--keep-bottle]
[--require-d3dmetal]` (DESIGN.md 5.2, 11.4, 14.5; DECISIONS.md D-31; SPEC R-RT-11).

An engine is proven only when the D3D11 and D3D12 programs render and read back 336699ff, the media program
finds its decoders and, on an engine with GPTK, each D3D run carries both D3DMetal proof signals. A failing
engine stays unproven (SELFTEST_FAILED 85); with --require-d3dmetal a rendering without both signals is
RENDER_UNPROVEN (84). The negative control runs the same D3D programs on the runtime's +none engine first: it
must not look like D3DMetal, which shows the proof can tell the two apart. It also runs, without being asked,
on a GPTK version that data/gptk-adapter-identity.json does not list, since signal 1 then relaxes to
"differs from the negative control" (DESIGN 11.4, D-31).

prove_engine() is what defaults.ensure_proven calls before an engine becomes a default; warm_up() runs only
gp-mf-smoke, which pays Rosetta's first-run translation of the GStreamer plugins (spike-131, spike-134).
"""

from __future__ import annotations

import argparse
import contextlib
import os
from typing import Any

from gameport import bottle, defaults, engine, helpers, layout, proof, selftest_run, system
from gameport.errors import GameportError
from gameport.log import redact

APIS = ("media", "d3d11", "d3d12")
D3D_APIS = selftest_run.D3D_APIS


def _note(ctx: Any, text: str) -> None:
    log, ui = getattr(ctx, "log", None), getattr(ctx, "ui", None)
    if log is not None:
        log.info(text)
    if ui is not None:
        ui.info(text)


def resolve_engine(ctx: Any, requested: str | None) -> str:
    """--engine, else the default engine; an unknown one is NOT_FOUND (93) with the engines as choices."""
    root = ctx.state.root
    eid = requested or defaults.current(ctx.state)
    if eid is None:
        raise GameportError(
            "NOT_FOUND",
            "there is no default engine to test; name one with --engine",
            choices=engine.engine_ids(root),
            next_step={"command": "gameport runtime list"},
        )
    try:
        layout.split_engine_id(eid)
    except ValueError:
        raise GameportError("USAGE", f"{eid!r} is not an engine id (<runtime>+<gptk id or none>)") from None
    if engine.read_engine(root, eid) is None:
        raise GameportError(
            "NOT_FOUND",
            f"there is no engine {eid}",
            choices=engine.engine_ids(root),
            next_step={"command": "gameport runtime list"},
        )
    return eid


def _line(eid: str, result: dict[str, Any]) -> str:
    report, capture = result["report"], result.get("proof") or {}
    text = f"selftest {eid} {result['api']}: {'pass' if result['passed'] else 'fail'}"
    if not result["passed"]:
        text += f" ({result['reason']})"
    if "adapter" in report:
        text += f"; adapter {report['adapter']!r} {report.get('vendor_id', '')}"
    if "feature_level" in report:
        text += f", feature level {report['feature_level']}"
    if capture:
        text += f"; D3DMetal proof {capture['signals']} of 2"
    return text


def test_engine(
    ctx: Any,
    eid: str,
    apis: list[str],
    *,
    negatives: dict[str, dict[str, Any]] | None = None,
    keep: bool = False,
) -> dict[str, Any]:
    """Run the programs for apis in the engine's self-test bottle; nothing is recorded or raised here."""
    gptk = not selftest_run.is_none(eid)
    folder = selftest_run.log_dir(ctx, eid)
    bid = selftest_run.bottle_id(eid)
    results: dict[str, dict[str, Any]] = {}
    with bottle.locked(ctx.state, bid, command="selftest"):
        record = selftest_run.prepare(ctx, eid, apis)
        try:
            for api in apis:
                if api == "media":
                    result = selftest_run.run_media(ctx, record, folder)
                else:
                    negative = (negatives or {}).get(api)
                    result = selftest_run.run_d3d(ctx, record, api, folder, negative=negative)
                result["proof_required"] = gptk and api in D3D_APIS
                results[api] = result
                _note(ctx, _line(eid, result))
        except BaseException:
            with contextlib.suppress(GameportError):
                selftest_run.finish(ctx, record, keep=keep)
            raise
        kept = selftest_run.finish(ctx, record, keep=keep)
    return {
        "engine": eid,
        "apis": results,
        "bottle": bid,
        "bottle_kept": kept,
        "logs": redact(folder, ctx.state.home),
    }


def unrecorded(ctx: Any, eid: str, apis: list[str]) -> bool:
    """A D3D test on a GPTK engine whose version has no identity on record: signal 1 needs the +none run."""
    gid = layout.split_engine_id(eid)[1]
    d3d = any(api in D3D_APIS for api in apis)
    return gid is not None and d3d and proof.expected_identity(ctx.state.root, eid) is None


def observed(negative: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """The adapter each D3D program reported on the +none engine, for the relaxed signal 1."""
    found = (negative or {}).get("apis", {})
    return {api: {k: item.get(k) for k in proof.IDENTITY_KEYS} for api, item in found.items()}


def checked(
    ctx: Any, eid: str, apis: list[str], *, asked: bool, keep: bool = False
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """The negative control (when asked for, or needed for an unrecorded GPTK version), then the engine's
    own tests with the +none identities that the relaxed signal 1 compares against."""
    negative = None
    if asked or unrecorded(ctx, eid, apis):
        if not asked:
            _note(
                ctx, f"{eid}: its GPTK version has no adapter identity on record; the negative control runs"
            )
        negative = negative_control(ctx, eid, apis, keep=keep)
    return negative, test_engine(ctx, eid, apis, negatives=observed(negative), keep=keep)


def negative_control(ctx: Any, eid: str, apis: list[str], *, keep: bool = False) -> dict[str, Any]:
    """The same D3D programs on the runtime's +none engine: no D3DMetal identity, no D3DMetal image."""
    runtime_id, gid = layout.split_engine_id(eid)
    d3d = [api for api in apis if api in D3D_APIS]
    if gid is None:
        return {"skipped": f"{eid} is itself a +none engine", "apis": {}}
    if not d3d:
        return {"skipped": "no D3D self-test was asked for", "apis": {}}
    none_eid = engine.ensure_none(ctx, runtime_id)
    report = test_engine(ctx, none_eid, d3d, keep=keep)
    identity = proof.expected_identity(ctx.state.root, eid)
    found = {}
    for api in d3d:
        result = report["apis"][api]
        check = proof.negative_control(result.get("proof") or {}, identity)
        found[api] = {**check, "rendered": result["passed"]}
        _note(ctx, f"negative control {none_eid} {api}: {'ok' if check['ok'] else 'FAILED'}")
    return {
        "engine": none_eid,
        "ok": all(item["ok"] for item in found.values()),
        "apis": found,
        "logs": report["logs"],
    }


def verdict(report: dict[str, Any], negative: dict[str, Any] | None, *, require: bool) -> dict[str, Any]:
    """The exit-code name (None for a pass), the message and evidence, and whether the engine passed."""
    apis, eid = report["apis"], report["engine"]
    failed = [api for api, r in apis.items() if not r["passed"]]
    unproven = [api for api in apis if api in D3D_APIS and not (apis[api]["proof"] or {}).get("proven")]
    needed = [api for api in unproven if apis[api]["proof_required"]]
    negative_bad = bool(negative) and negative.get("ok") is False
    evidence = [f"{api}: {apis[api]['reason']}" for api in failed]
    for api in unproven:
        reasons = (apis[api]["proof"] or {}).get("reasons") or ["the program did not reach its frame loop"]
        evidence.append(f"{api}: D3DMetal not proven: {'; '.join(reasons)}")
    if negative_bad:
        for api, item in negative["apis"].items():
            evidence += [f"negative control {api}: {why}" for why in item["reasons"]]
    engine_pass = not failed and not needed and not negative_bad
    name, message = (
        None,
        f"the self-test passed on {eid}: "
        + ", ".join(
            f"{api} pass" + (" (D3DMetal proven)" if api in D3D_APIS and api not in unproven else "")
            for api in apis
        ),
    )
    if failed:
        name, message = "SELFTEST_FAILED", f"the self-test failed on {eid}: {', '.join(failed)}"
    elif require and unproven:
        name = "RENDER_UNPROVEN"
        message = f"{', '.join(unproven)} rendered on {eid}, but D3DMetal did not show both proof signals"
    elif not engine_pass:
        name = "SELFTEST_FAILED"
        what = "the negative control could not tell D3DMetal apart" if negative_bad else "D3DMetal unproven"
        message = f"the self-test failed on {eid}: {what}"
    return {"name": name, "message": message, "evidence": evidence, "engine_pass": engine_pass}


def brief(report: dict[str, Any]) -> dict[str, Any]:
    """The per-API outcome kept in engine.json and the JSON envelope (no raw vmmap paths)."""
    found = {}
    for api, result in report["apis"].items():
        capture = result.get("proof") or {}
        item = {"passed": result["passed"], "reason": result["reason"], **result["report"]}
        if capture:
            item.update(
                signals=capture["signals"], proven=capture["proven"], proof_reasons=capture["reasons"]
            )
        found[api] = item
    return found


def _record(ctx: Any, eid: str, apis: list[str], outcome: dict[str, Any], details: dict[str, Any]) -> None:
    """A full run records pass or fail; a partial run records only a failure (never a pass)."""
    if set(apis) == set(APIS):
        engine.mark_selftest(ctx.state, eid, "pass" if outcome["engine_pass"] else "fail", details)
    elif not outcome["engine_pass"]:
        engine.mark_selftest(ctx.state, eid, "fail", details)


def run(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    """The selftest command."""
    eid = resolve_engine(ctx, args.engine)
    apis = list(APIS) if args.api == "all" else [args.api]
    system.require(system.session(ctx.host), warn=True)
    helpers.ensure_built(ctx)
    negative, report = checked(ctx, eid, apis, asked=args.negative_control, keep=args.keep_bottle)
    outcome = verdict(report, negative, require=args.require_d3dmetal)
    data = {
        "engine": eid,
        "result": "pass" if outcome["name"] is None else "fail",
        "apis": brief(report),
        "negative_control": negative,
        "bottle": report["bottle"] if report["bottle_kept"] else None,
        "logs": report["logs"],
    }
    _record(
        ctx,
        eid,
        apis,
        outcome,
        {"apis": data["apis"], "negative_control": bool(negative and negative.get("ok"))},
    )
    if outcome["name"] is not None:
        again = f"gameport selftest {args.api} --engine {eid} --keep-bottle"
        raise GameportError(
            outcome["name"],
            outcome["message"],
            evidence=outcome["evidence"],
            data=data,
            next_step={
                "text": f"Run `{again}`, then read the program logs in {data['logs']}.",
                "command": again,
            },
        )
    return {"message": outcome["message"], **data}


def prove_engine(ctx: Any, engine_id: str) -> dict[str, Any]:
    """All three self-tests with the D3DMetal proof on a GPTK engine (and the negative control when its
    version is not on record), for defaults.ensure_proven; it records nothing itself.
    {"result": "pass"|"fail", "engine", "apis", "reasons", "negative_control"}."""
    eid = resolve_engine(ctx, engine_id)
    system.require(system.session(ctx.host), warn=True)
    helpers.ensure_built(ctx)
    negative, report = checked(ctx, eid, list(APIS), asked=False)
    outcome = verdict(report, negative, require=False)
    result = "pass" if outcome["engine_pass"] else "fail"
    found = {"result": result, "engine": eid, "apis": brief(report), "reasons": outcome["evidence"]}
    return {**found, "negative_control": negative}


def warm_up(ctx: Any, engine_id: str, *, keep_bottle: bool = False) -> dict[str, Any]:
    """gp-mf-smoke once per engine, until its GStreamer registry exists (setup's warm-up step)."""
    eid = resolve_engine(ctx, engine_id)
    registry = layout.gst_registry(ctx.state.root, eid)
    if os.path.isfile(registry) and os.path.getsize(registry) > 0:
        return {"engine": eid, "result": "skipped", "reason": "its GStreamer registry is already built"}
    helpers.ensure_built(ctx)
    media = test_engine(ctx, eid, ["media"], keep=keep_bottle)["apis"]["media"]
    return {
        "engine": eid,
        "result": "pass" if media["passed"] else "fail",
        "reason": media["reason"],
        "seconds": media.get("seconds"),
        "registry": os.path.isfile(registry),
    }
