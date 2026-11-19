"""Installing Steam into its bottle (DESIGN.md 12 fetch, scoping and install rows; SPEC R-GAME-18).

SteamSetup.exe comes from Valve's https CDN (fastly, then akamai; stores-01, spike-137) and is used only
when its size and sha256 are on the allowlist in data/store-steam.json (stores-02); a mismatch deletes the
download and is CHECKSUM_MISMATCH (51). When Homebrew's osslsigncode is installed, its Authenticode signer
must contain "CN=Valve Corp." (stores-03); the leaf certificate is never pinned (stores-40), and a failure is
only a warning. Before Steam first starts, nvapi64 is disabled for steamwebhelper.exe alone through its
AppDefaults key (spike-142, stores-19); nothing is overridden globally (stores-21). The installer runs in its
own window, or with /S only after the user typed --accept-installer-eula (spike-143, stores-06).
"""

from __future__ import annotations

import os
from typing import Any

from gameport import download, filetree, layout, registry, wineenv, winerun
from gameport.errors import GameportError
from gameport.host import MISSING_RC
from gameport.log import utc_stamp
from gameport.store_steam_client import BOTTLE, installed

OSSLSIGNCODE = wineenv.BREW_BIN + "/osslsigncode"
WIN_INSTALLER = f"{layout.WIN_INSTALLERS}\\steam\\SteamSetup.exe"
APP_DEFAULTS = "HKCU\\Software\\Wine\\AppDefaults\\{exe}\\DllOverrides"
INSTALL_TIMEOUT = 600.0
VERIFY_TIMEOUT = 120.0


def installer_copy(root: str) -> str:
    """C:\\gameport\\installers\\steam\\SteamSetup.exe inside the store bottle."""
    return layout.bottle_tool_dir(root, BOTTLE, "installers", "steam", "SteamSetup.exe")


def _allowed(path: str, data: dict[str, Any]) -> bool:
    entries = data["installer"]["allowlist"]
    if not os.path.isfile(path) or os.path.getsize(path) not in {e["size"] for e in entries}:
        return False
    return filetree.sha256_file(path) in {e["sha256"] for e in entries}


def fetched(ctx: Any, data: dict[str, Any]) -> bool:
    return _allowed(installer_copy(ctx.state.root), data)


def download_installer(ctx: Any, data: dict[str, Any]) -> str:
    """The verified SteamSetup.exe in cache/downloads: every allowlisted (size, sha256) is tried in turn."""
    installer, mismatch = data["installer"], None
    for entry in installer["allowlist"]:
        item = {
            "id": installer["name"],
            "urls": installer["urls"],
            "size": entry["size"],
            "sha256": entry["sha256"],
        }
        try:
            return download.fetch(ctx.host, ctx.state.root, item, label=installer["name"])
        except GameportError as err:
            if err.name != "CHECKSUM_MISMATCH":
                raise
            mismatch = err
    raise mismatch or GameportError("CHECKSUM_MISMATCH", "no SteamSetup.exe sha256 is on the allowlist")


def check_signature(ctx: Any, path: str, data: dict[str, Any]) -> dict[str, Any]:
    """Optional: `osslsigncode verify -ignore-crl -in FILE` (an explicit offline CRL policy, stores-46)."""
    host = ctx.host
    argv = [OSSLSIGNCODE, "verify", "-ignore-crl", "-in", path]
    result = host.run(argv, host.system_env(), timeout=VERIFY_TIMEOUT, mutates=False)
    signer = data["installer"]["signer"]
    if result.rc == MISSING_RC:
        return {"status": "skipped", "detail": "osslsigncode is not installed"}
    if result.ok and signer in result.stdout + result.stderr:
        return {"status": "verified", "detail": f"Authenticode signature by {signer}"}
    detail = f"osslsigncode did not confirm a signature by {signer}; the sha256 allowlist still holds"
    warn = getattr(getattr(ctx, "ui", None), "warn", None)
    if warn is not None:
        warn(detail)
    return {"status": "warning", "detail": detail, "evidence": result.evidence(6)}


def fetch(ctx: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Download (or reuse) the allowlisted installer, check its signer, copy it into the bottle."""
    cached = download_installer(ctx, data)
    signature = check_signature(ctx, cached, data)
    with open(cached, "rb") as handle:
        content = handle.read()
    target = installer_copy(ctx.state.root)
    ctx.host.makedirs(os.path.dirname(target))
    ctx.host.write_bytes(target, content)
    return {"sha256": filetree.sha256_file(target), "signature": signature}


def scope_values(data: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [
        (APP_DEFAULTS.format(exe=item["exe"]), item["dll"], item["value"]) for item in data["app_defaults"]
    ]


def scoped(ctx: Any, record: dict[str, Any], data: dict[str, Any]) -> bool:
    """Every AppDefaults value is present (`wine reg query` exits 0)."""
    env, wine = winerun.env(ctx.state, record), winerun.wine(ctx.state, record)
    for key, name, _ in scope_values(data):
        result = ctx.host.run(
            registry.query_argv(wine, key, name), env, timeout=registry.TIMEOUT, mutates=False
        )
        if not result.ok:
            return False
    return True


def scope(ctx: Any, record: dict[str, Any], data: dict[str, Any]) -> None:
    """The per-exe DLL overrides, written before the client first starts; then the registry is saved."""
    env, wine = winerun.env(ctx.state, record), winerun.wine(ctx.state, record)
    for key, name, value in scope_values(data):
        registry.write(ctx.host, wine, env, key, name, registry.REG_SZ, value)
    winerun.wait_idle(ctx.state, record)


def run_installer(ctx: Any, record: dict[str, Any], data: dict[str, Any], *, silent: bool) -> dict[str, Any]:
    """`wine SteamSetup.exe /S`, or its own window by default; success is steam.exe plus uninstall.exe in
    Program Files (x86)/Steam, whatever the exit status (0 here, 512 in Lutris; stores-07)."""
    state, host = ctx.state, ctx.host
    if silent:
        args = [data["installer"]["silent_switch"]]
        result = winerun.run_program(state, record, WIN_INSTALLER, args, timeout=INSTALL_TIMEOUT)
        if result.timed_out:
            raise GameportError(
                "TIMEOUT",
                f"SteamSetup.exe /S did not finish within {int(INSTALL_TIMEOUT)} s",
                evidence=result.evidence(),
            )
        rc, evidence = result.rc, result.evidence(6)
    else:
        folder = os.path.join(layout.bottle_logs(state.root, BOTTLE), f"{utc_stamp()}-installer")
        host.makedirs(folder)
        argv, env = winerun.program_command(state, record, WIN_INSTALLER)
        proc = host.spawn(
            argv,
            env,
            stdout_path=os.path.join(folder, "installer.out"),
            stderr_path=os.path.join(folder, "installer.err"),
        )
        rc = proc.wait(timeout=INSTALL_TIMEOUT)
        if rc is None:
            raise GameportError(
                "TIMEOUT",
                f"Steam's installer window is still open after {int(INSTALL_TIMEOUT // 60)} minutes",
                next_step="Finish the installer window, then run `gameport store steam install` again.",
            )
        evidence = [f"SteamSetup.exe rc {rc}"]
    if not installed(state.root, data):
        raise GameportError(
            "STORE_INSTALL_FAILED",
            "SteamSetup.exe left no steam.exe and uninstall.exe in Program Files (x86)/Steam",
            evidence=evidence,
        )
    return {"mode": "silent" if silent else "window", "rc": rc}
