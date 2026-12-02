"""The first steps of `gameport setup` (DESIGN 5.5 stage 1, steps 1 to 4): the root, the records of what
stage 0 found or installed, the Homebrew formulae, the pinned runtime and the helper programs.

Every step's probe reads the state as it is now, so a rerun skips finished work and leaves the manifest
unchanged (R-BOOT-04), and a dry run or check only reads (R-BOOT-05). Probes never raise: a probe that cannot
tell reports the step as pending, and the step itself then fails with the real error.
"""

from __future__ import annotations

import json
import os
from typing import Any

from gameport import (
    brew,
    defaults,
    download,
    engine,
    gptk_license,
    helpers_build,
    layout,
    pins,
    rosetta,
    runtime,
    runtime_check,
    system,
)
from gameport import (
    setup_peers as peers,
)
from gameport import state as state_mod
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.steps import Step

ROSETTA_LICENSE = "rosetta"
STAGE0_IDS = ("system:clt", "system:rosetta", "homebrew")
# Under the home folder; ./setup's KEPT_DIR and KEPT_NAME name the same file.
STAGE0_KEPT = system.STAGE0_NOTE
HOST_FIELDS = ("schema", "macos", "build", "beta", "rosetta")


def same(first: Any, second: Any) -> bool:
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def safely(probe: Any) -> bool:
    try:
        return bool(probe())
    except GameportError:
        return False


class Stage1:
    """What every setup step shares: the context, the options, the runtime setup installs and the outcome.

    The opt-outs hold across runs: no_gptk is --no-gptk, or config.json's no_gptk while no --gptk PATH is
    given (a successful GPTK import clears it, gptk.import_image); no_homebrew is --no-homebrew, or
    config.json's no_homebrew, unless --with-homebrew clears it."""

    def __init__(self, ctx: Any, args: Any) -> None:
        self.ctx, self.args = ctx, args
        self.host, self.state, self.root = ctx.host, ctx.state, ctx.state.root
        self.doc = pins.load()
        self.runtime_id = self._runtime()
        self.row = pins.runtime_pin(self.runtime_id, self.doc)
        self._probes: dict[str, dict[str, Any]] = {}
        self.formulae: list[dict[str, Any]] = []
        recorded = self._recorded_config()
        self.recorded_no_gptk = bool(recorded.get("no_gptk"))
        self.no_gptk = bool(args.no_gptk) or (self.recorded_no_gptk and not args.gptk)
        self.no_homebrew = (bool(args.no_homebrew) or bool(recorded.get("no_homebrew"))) and not bool(
            args.with_homebrew
        )

    def _recorded_config(self) -> dict[str, Any]:
        """config.json as an earlier run left it; unreadable counts as nothing recorded (the root step then
        fails with the real error)."""
        try:
            return self.state.config()
        except GameportError:
            return {}

    def _runtime(self) -> str:
        """The default engine's runtime when installed and pinned, else the pinned default (DESIGN 3.4)."""
        current = defaults.parts(defaults.current(self.state))[0]
        if current and engine.runtime_installed(self.root, current) and pins.is_pinned(current, self.doc):
            return current
        return pins.default_runtime(self.doc)["id"]

    def shown(self, path: str) -> str:
        return redact(path, self.ctx.home)

    def probe(self, name: str) -> dict[str, Any]:
        """A host check, run once per setup: stage 0 has finished, so the answers do not change mid-run."""
        if name not in self._probes:
            checks = {
                "clt": system.clt,
                "rosetta": system.rosetta,
                "macos": system.macos,
                "homebrew": brew.detect,
            }
            self._probes[name] = checks[name](self.host)
        return self._probes[name]

    # root ----------------------------------------------------------------------------------------------

    def wanted_config(self) -> dict[str, bool]:
        """The opt-outs config.json records: a --gptk PATH run keeps no_gptk until its import succeeds."""
        return {"no_gptk": bool(self.args.no_gptk) or self.recorded_no_gptk, "no_homebrew": self.no_homebrew}

    def default_link_ok(self) -> bool:
        """The default root path is the root itself, or a link to it (setup --root, DESIGN 4.1)."""
        return os.path.realpath(state_mod.default_root(self.ctx.home)) == os.path.realpath(self.root)

    def root_done(self) -> bool:
        pointer = layout.tool_pointer(self.root)
        try:
            with open(pointer, encoding="utf-8") as handle:
                pointer_ok = handle.read() == state_mod.pointer_script(self.state.repo)
        except OSError:
            pointer_ok = False
        if self.state.layout_version() != state_mod.LAYOUT_VERSION or not pointer_ok:
            return False
        if not os.access(pointer, os.X_OK) or not os.path.isfile(self.state.path("config.json")):
            return False
        config = self.state.config()
        if any(config.get(key) != value for key, value in self.wanted_config().items()):
            return False
        return not self.args.setup_root or self.default_link_ok()

    def make_root(self) -> None:
        if self.args.setup_root:
            state_mod.link_default_root(self.host, self.root, self.ctx.home)
        self.host.makedirs(self.root)
        self.state.ensure_layout()
        self.state.write_tool_pointer()
        self.state.update_config(**self.wanted_config())

    def root_plan(self) -> str:
        text = f"set up the gameport root {self.shown(self.root)}: layout.json, bin/gameport and config.json"
        if self.args.setup_root:
            text += f", with a link to it at {self.shown(state_mod.default_root(self.ctx.home))}"
        return text

    def root_step(self) -> Step:
        return Step(
            "root",
            self.root_plan,
            self.make_root,
            probe=self.root_done,
            verify=self.root_done,
            error="ROOT_UNSUITABLE",
        )

    # stage-0 records -----------------------------------------------------------------------------------

    def kept_path(self) -> str:
        """./setup's note of what it installed, one GAMEPORT_STAGE0_INSTALLED token a line, kept until this
        step records it: a run that stopped first (a failed download, an unsuitable root) left it behind."""
        return os.path.join(self.ctx.home, *STAGE0_KEPT)

    def stage0_environ(self) -> dict[str, str]:
        """GAMEPORT_STAGE0_INSTALLED as the records read it: the kept tokens, then this run's, which win."""
        try:
            with open(self.kept_path(), encoding="utf-8", errors="replace") as handle:
                kept = handle.read().split()
        except OSError:
            kept = []
        tokens = [*kept, *(self.ctx.environ.get(system.STAGE0_ENV) or "").split()]
        return {system.STAGE0_ENV: " ".join(tokens)}

    def _system_entry(self, entry_id: str, item: str, check: dict[str, Any]) -> dict[str, Any]:
        previous = self.state.manifest().find(entry_id) or {}
        installed = system.stage0_installed(self.stage0_environ())
        entry = {
            "id": entry_id,
            "kind": "system",
            "owned": False,
            "version": check.get("version"),
            "installed_by_gameport": bool(previous.get("installed_by_gameport")) or item in installed,
        }
        via = installed.get(item) or (previous.get("license") or {}).get("via")
        if item == ROSETTA_LICENSE and via in rosetta.LICENSE_VIA:
            entry["license"] = {"via": via}
        return entry

    def stage0_entries(self) -> list[dict[str, Any]]:
        """The manifest entries for the Command Line Tools, Rosetta 2 and Homebrew as they are now."""
        entries = []
        for entry_id, item in (("system:clt", "clt"), ("system:rosetta", ROSETTA_LICENSE)):
            check = self.probe(item)
            if check["status"] == "ok":
                entries.append(self._system_entry(entry_id, item, check))
        homebrew = None if self.no_homebrew else self.probe("homebrew")
        if homebrew is not None and homebrew["status"] == "ok":
            previous = self.state.manifest().find("homebrew")
            entries.append(brew.homebrew_entry(homebrew, self.stage0_environ(), previous=previous))
        return entries

    def host_record(self) -> dict[str, Any]:
        return rosetta.host_record(self.probe("macos"), self.probe(ROSETTA_LICENSE))

    def _host_unchanged(self) -> bool:
        try:
            with open(layout.host_json(self.root), encoding="utf-8") as handle:
                recorded = json.load(handle)
        except (OSError, ValueError):
            return False
        wanted = self.host_record()
        return isinstance(recorded, dict) and all(recorded.get(k) == wanted.get(k) for k in HOST_FIELDS)

    def rosetta_acceptance(self) -> dict[str, Any] | None:
        """The licence acceptance stage 0 reported for the Rosetta it installed, unless already on record for
        this macOS build (reported by the run that installed Rosetta, and kept by ./setup until recorded)."""
        via = system.stage0_installed(self.stage0_environ()).get(ROSETTA_LICENSE)
        build = self.probe("macos").get("build")
        if via not in rosetta.LICENSE_VIA:
            return None
        for item in gptk_license.acceptances(self.root):
            if item.get("license") == ROSETTA_LICENSE and item.get("macos_build") == build:
                return None
        return {"license": ROSETTA_LICENSE, "accepted_at": utc_iso(), "via": via, "macos_build": build}

    def stage0_done(self) -> bool:
        if os.path.lexists(self.kept_path()):
            return False
        manifest = self.state.manifest()
        if any(not same(manifest.find(entry["id"]), entry) for entry in self.stage0_entries()):
            return False
        return self._host_unchanged() and self.rosetta_acceptance() is None

    def stage0_check(self) -> None:
        """Stage 1 needs what stage 0 installs: the Command Line Tools (42) and Rosetta 2 (12, ./setup)."""
        system.require(self.probe("clt"))
        system.require(self.probe(ROSETTA_LICENSE))

    def stage0_record(self) -> None:
        manifest = self.state.manifest()
        for entry in self.stage0_entries():
            if not same(manifest.find(entry["id"]), entry):
                manifest.add_entry(entry)
        if not self._host_unchanged():
            self.host.write_json(layout.host_json(self.root), self.host_record())
        acceptance = self.rosetta_acceptance()
        if acceptance is not None:
            path = layout.licenses_json(self.root)
            records = [*gptk_license.acceptances(self.root), acceptance]
            self.host.write_json(path, {"schema": gptk_license.SCHEMA, "acceptances": records})
        kept = self.kept_path()
        if os.path.lexists(kept):
            self.host.allow(kept, tree=False)
            self.host.remove(kept)

    def stage0_plan(self) -> str:
        text = (
            "record the Command Line Tools, Rosetta 2 and Homebrew in the manifest, and the Mac in host.json"
        )
        kept = self.kept_path()
        if os.path.lexists(kept):
            text += f", with what an earlier ./setup run installed (then delete {self.shown(kept)})"
        if safely(lambda: self.probe(ROSETTA_LICENSE)["status"] != "ok"):
            text += " (Rosetta 2 is missing: ./setup installs it first, after you accept its licence)"
        return text

    def stage0_step(self) -> Step:
        return Step(
            "stage0",
            self.stage0_plan,
            self.stage0_check,
            probe=lambda: safely(self.stage0_done),
            verify=lambda: self.probe("clt")["status"] == "ok",
            record=self.stage0_record,
            error="CLT_UNAVAILABLE",
        )

    # Homebrew formulae ---------------------------------------------------------------------------------

    def brew_done(self) -> bool:
        manifest = self.state.manifest()
        return all(brew.formula_done(self.host, f, manifest.find(f"brew:{f}")) for f in brew.FORMULAE)

    def install_formulae(self) -> None:
        manifest = self.state.manifest()
        self.formulae = [
            brew.ensure_formula(self.host, f, previous=manifest.find(f"brew:{f}")) for f in brew.FORMULAE
        ]

    def record_formulae(self) -> None:
        for entry in self.formulae:
            pulled_in = entry.pop("pulled_in", [])
            self.state.manifest().add_entry(entry)
            for dependency in pulled_in:
                self.state.manifest().add_entry(dependency)

    def brew_step(self) -> Step:
        return Step(
            "brew-tools",
            "; ".join(brew.plan(f) for f in brew.FORMULAE),
            self.install_formulae,
            probe=lambda: safely(self.brew_done),
            verify=lambda: all(brew.installed_version(self.host, f) for f in brew.FORMULAE),
            record=self.record_formulae,
            error="HOMEBREW_FAILED",
        )

    # runtime -------------------------------------------------------------------------------------------

    def offline_dirs(self) -> list[str] | None:
        """--offline DIR as the runtime install takes it; the helpers build reads the same folders."""
        return helpers_build.offline_dirs(self.ctx)

    def runtime_done(self) -> bool:
        rid = self.runtime_id
        installed = runtime.is_installed(self.root, self.row)
        recorded = self.state.manifest().find(runtime.manifest_id(rid)) is not None
        if not (installed and recorded and engine.none_engine_ok(self.root, rid)):
            return False
        if self.args.repair:
            checks = runtime_check.check(self.ctx, rid, deep=True, pins_doc=self.doc)
            return all(item.status != "fail" and not item.repair for item in checks)
        return True

    def install_runtime(self) -> None:
        rid = self.runtime_id
        if self.args.repair and runtime.is_installed(self.root, self.row):
            runtime_check.verify(self.ctx, rid, deep=True, fix=True, pins_doc=self.doc)
            engine.ensure_none(self.ctx, rid)
            return
        runtime.install(self.ctx, rid, offline_dirs=self.offline_dirs(), pins_doc=self.doc)

    def runtime_plan(self) -> str:
        rid = self.runtime_id
        if self.args.repair and runtime.is_installed(self.root, self.row):
            return f"check {rid} file by file and repair it from its pinned archive"
        size = download.human_bytes(int(self.row["size"]))
        where = "from the --offline folder" if self.args.offline else "over https"
        return (
            f"download {rid} ({size}) {where} and check its sha256, extract it, check its gates, publish it "
            f"read-only and link the engine {layout.engine_id(rid, None)}"
        )

    def runtime_step(self) -> Step:
        return Step(
            "runtime",
            self.runtime_plan,
            self.install_runtime,
            probe=lambda: safely(self.runtime_done),
            verify=self.runtime_done,
            error="RUNTIME_INCOMPATIBLE",
        )

    # helper programs and the launcher binary -----------------------------------------------------------

    def helpers_done(self) -> bool:
        return not peers.missing_helpers(self.root) and peers.launcher_binary_ready(self.root)

    def build_helpers(self) -> None:
        peers.call(peers.ENSURE_BUILT, self.ctx, keep_toolchain=bool(self.args.keep_toolchain), mode="apply")
        peers.call(peers.LAUNCHER_BINARY, self.ctx)

    def helpers_step(self) -> Step:
        keep = " (keeping the toolchain)" if self.args.keep_toolchain else ", then delete the toolchain"
        source = "fetch the pinned llvm-mingw"
        if self.args.offline:
            source = "take the pinned llvm-mingw from the download cache or the --offline folder"
        plan = (
            f"{source} and build the Windows test programs ({', '.join(peers.HELPERS)})"
            f"{keep}; build the launcher binary with the Command Line Tools' clang"
        )
        return Step(
            "helpers",
            plan,
            self.build_helpers,
            probe=lambda: safely(self.helpers_done),
            verify=self.helpers_done,
            error="SELFTEST_FAILED",
        )

    def base_steps(self) -> list[Step]:
        found = [self.root_step(), self.stage0_step()]
        if not self.no_homebrew:
            found.append(self.brew_step())
        return [*found, self.runtime_step(), self.helpers_step()]
