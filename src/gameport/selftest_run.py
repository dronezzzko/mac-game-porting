"""Running the Windows test programs in a self-test bottle (DESIGN.md 14.5, 11.4; spike-112 to spike-116,
spike-133, spike-159).

Each engine gets its own bottle, bottles/_selftest-<engine id>, made by the bottle module with the same
isolation as a game. A D3D program is started with Host.spawn and presents frames for 10 s; once it prints
`swap_effect=` (the line before its frame loop) the D3DMetal proof is taken while it runs. On a +none engine
the D3D11 program uses the runtime's DXVK (d3d11.dll and d3d10core.dll beside it, `d3d11,d3d10core=n,b`,
spike-50, perf-n09), and D3D12 Wine's vkd3d (spike-47). gp-mf-smoke finds and activates the H.264 and AAC
decoders (spike-133); its first run also pays Rosetta's translation of the GStreamer plugins (spike-131).
D3DMetal's shader-cache entries that a D3D program makes (spike-169) are recorded as owned in the manifest,
so uninstall removes them (DESIGN 4.3, D-36).
"""

from __future__ import annotations

import os
import time
from typing import Any

from gameport import bottle, helpers, layout, proof, runlogs, wineenv, winerun
from gameport.errors import GameportError
from gameport.log import redact, utc_stamp

BOTTLE_PREFIX = "_selftest-"
KIND = "selftest"
CACHE_OWNER = "_selftest"
API_PROGRAMS = {"d3d11": "gp-d3d11-smoke", "d3d12": "gp-d3d12-smoke", "media": "gp-mf-smoke"}
D3D_APIS = ("d3d11", "d3d12")
D3D_ARGS = ("--seconds", "10")
FRAMES_MARK = "swap_effect="
DXVK_DLLS = ("d3d11.dll", "d3d10core.dll")
DXVK_OVERRIDE = "d3d11,d3d10core=n,b"
START_DEADLINE = 300.0
EXIT_DEADLINE = 120.0
MEDIA_TIMEOUT = 900.0
POLL = 0.5
SETTLE = 1.0
D3D_EXITS = {
    2: "usage",
    10: "window",
    11: "DXGI factory",
    12: "device",
    13: "swap chain",
    14: "render",
    15: "present",
    16: "readback",
    17: "window closed",
}
MEDIA_EXITS = {20: "MFStartup failed", 21: "no H.264 decoder", 22: "no AAC decoder"}
_sleep = time.sleep
_now = time.monotonic


def bottle_id(eid: str) -> str:
    return BOTTLE_PREFIX + eid


def is_none(eid: str) -> bool:
    return layout.split_engine_id(eid)[1] is None


def log_dir(ctx: Any, eid: str) -> str:
    """logs/selftest/<UTC>-<engine>/ under the root: kept after the bottle is removed."""
    folder = os.path.join(layout.logs_dir(ctx.state.root, "selftest"), f"{utc_stamp()}-{eid}")
    return ctx.host.makedirs(folder)


def prepare(ctx: Any, eid: str, apis: list[str]) -> dict[str, Any]:
    """Make (or reuse) the engine's self-test bottle and copy in the programs the APIs need. A bottle of
    another kind under that id (a game ported with `--id _selftest-...`) is never used, so never deleted."""
    bid = bottle_id(eid)
    existing = bottle.try_load(ctx.state, bid)
    if existing is not None and existing.get("kind") != KIND:
        raise GameportError(
            "CONFLICT",
            f"the bottle {bid} is a {existing.get('kind')} bottle, not a self-test bottle, so the self-test "
            "neither uses nor deletes it",
            next_step={
                "text": f"Port that game again under another --id, so the self-test can use {bid}.",
                "command": None,
            },
        )
    record = bottle.create(ctx, bid, engine_id=eid, kind=KIND)
    helpers.stage(ctx, bid, [API_PROGRAMS[api] for api in apis])
    if "d3d11" in apis and is_none(eid):
        dxvk = os.path.join(layout.engine_part(ctx.state.root, eid, "dxvk"), "x64")
        helpers.stage_files(ctx, bid, [(os.path.join(dxvk, name), name) for name in DXVK_DLLS])
    return record


def finish(ctx: Any, record: dict[str, Any], *, keep: bool) -> bool:
    """End the bottle's wineserver, then remove the bottle unless it is kept; True when it is kept."""
    winerun.stop_server(ctx.state, record)
    if keep or record.get("kind") != KIND:
        return True
    bottle.delete(ctx, record["id"], confirmed=True)
    return False


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _await_frames(proc: Any, out: str) -> bool:
    """True once the program reached its frame loop and still runs; False when it ended or hung first."""
    end = _now() + START_DEADLINE
    while _now() < end:
        if proc.poll() is not None:
            return False
        if FRAMES_MARK in _read(out):
            return True
        _sleep(POLL)
    return False


def _reason(report: dict[str, str], rc: int | None, exits: dict[int, str]) -> str:
    if rc is None:
        return "it did not exit"
    if report.get("reason"):
        return report["reason"]
    return f"exit {rc}" + (f" ({exits[rc]})" if rc in exits else "")


def _summary(report: dict[str, str]) -> dict[str, str]:
    keys = ("adapter", "vendor_id", "device_id", "feature_level", "frames_presented", "elapsed_ms")
    keys += ("readback_center", "readback_ok", "wine_version", "h264_decoders", "aac_decoders")
    return {k: report[k] for k in keys if k in report}


def run_d3d(
    ctx: Any, record: dict[str, Any], api: str, folder: str, *, negative: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One D3D program: spawn, prove while it presents frames, wait, parse its key=value report."""
    state, host = ctx.state, ctx.host
    name = API_PROGRAMS[api]
    extra = {wineenv.DLL_OVERRIDES: DXVK_OVERRIDE} if api == "d3d11" and is_none(record["engine"]) else None
    argv, env = winerun.program_command(state, record, helpers.windows_path(name), D3D_ARGS, extra=extra)
    out, err = os.path.join(folder, f"{name}.out"), os.path.join(folder, f"{name}.err")
    cache_before = proof.shader_cache_names(state)
    proc = host.spawn(argv, env, stdout_path=out, stderr_path=err)
    capture = None
    if _await_frames(proc, out):
        _sleep(SETTLE)
        report = _read(out)
        capture = proof.capture(ctx, record["id"], f"{name}.exe", report=report, negative=negative, env=env)
    rc = proc.wait(timeout=EXIT_DEADLINE)
    if rc is None:
        proc.kill()
        winerun.stop_server(state, record)
        proc.wait(timeout=10.0)
    runlogs.record_new_cache(state, CACHE_OWNER, cache_before, only=f"{name}.exe")
    report = proof.parse_report(_read(out))
    passed = rc == 0 and report.get("result") == "pass" and report.get("readback_ok") == "1"
    return {
        "api": api,
        "program": name,
        "rc": rc,
        "passed": passed,
        "reason": "" if passed else _reason(report, rc, D3D_EXITS),
        "report": _summary(report),
        "proof": capture,
        "dll_overrides": extra.get(wineenv.DLL_OVERRIDES) if extra else None,
        "log": redact(out, state.home),
    }


def run_media(ctx: Any, record: dict[str, Any], folder: str) -> dict[str, Any]:
    """gp-mf-smoke: MFStartup, then an H.264 and an AAC decoder found and activated (spike-133)."""
    state, host = ctx.state, ctx.host
    name = API_PROGRAMS["media"]
    started = _now()
    result = winerun.run_program(state, record, helpers.windows_path(name), (), timeout=MEDIA_TIMEOUT)
    out = os.path.join(folder, f"{name}.out")
    host.write_text(out, result.stdout)
    host.write_text(os.path.join(folder, f"{name}.err"), result.stderr)
    report = proof.parse_report(result.stdout)
    rc = None if result.timed_out else result.rc
    passed = rc == 0 and report.get("result") == "pass"
    if passed:
        reason = ""
    elif rc is None:
        reason = f"it did not finish within {int(MEDIA_TIMEOUT)} s"
    else:
        reason = _reason(report, rc, MEDIA_EXITS)
    return {
        "api": "media",
        "program": name,
        "rc": rc,
        "passed": passed,
        "reason": reason,
        "report": _summary(report),
        "proof": None,
        "seconds": round(_now() - started, 1),
        "log": redact(out, state.home),
    }
