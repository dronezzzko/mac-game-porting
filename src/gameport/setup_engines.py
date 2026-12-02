"""The engine steps of `gameport setup` (DESIGN 5.5 stage 1, steps 5 and 6; 6.4; 6.6): import the user's GPTK
image when there is one, warm up each engine's media plug-ins, self-test each engine, and make the best proven
engine the default for new games.

Without an image the gptk step records `gptk.status = absent` in the manifest and setup still finishes every
other step, including the warm-up and self-test of the +none engine (DXVK and vkd3d); setup then ends with
NEEDS_GPTK_IMAGE (13), and a rerun does nothing until an image appears. A failed self-test is recorded, the
engine stays unproven and is never made the default; setup then ends with SELFTEST_FAILED (85). The default
step never overrides a proven default the user chose: a GPTK engine, or +none chosen over a GPTK engine.

A --gptk PATH that names no GPTK image stops a real run before its first step, and the dry run and the check
say so. After an import, setup names each game still on a provisional backend with the change that moves it.
"""

from __future__ import annotations

import os
from typing import Any

from gameport import defaults, engine, filetree, gptk, gptk_find, gptk_store, layout
from gameport import setup_peers as peers
from gameport.errors import GameportError
from gameport.setup_steps import Stage1, safely
from gameport.steps import Step

GPTK_ENTRY = GPTK_STEP = "gptk"
ABSENT, IMPORTED, OPTED_OUT = "absent", "imported", "opted-out"
REIMPORT = {
    "text": "Download the image from Apple again (or find the one you have), then run ./setup -- --repair.",
    "command": "gameport gptk import <dmg>",
}


class EngineSteps:
    def __init__(self, stage: Stage1) -> None:
        self.stage, self.ctx, self.args = stage, stage.ctx, stage.args
        self.host, self.state, self.root = stage.host, stage.state, stage.root
        self.status: dict[str, Any] | None = None
        self.warnings: list[str] = []
        self.provisional: list[dict[str, Any]] = []

    def engine_for(self, gid: str | None) -> str:
        return layout.engine_id(self.stage.runtime_id, gid)

    def builds(self) -> list[str]:
        """Imported GPTK builds with an engine on setup's runtime, oldest import first."""
        found = [
            gid
            for gid in gptk_store.imported_ids(self.root)
            if engine.read_engine(self.root, self.engine_for(gid)) is not None
        ]
        return sorted(
            found, key=lambda gid: str((gptk_store.read_import(self.root, gid) or {}).get("imported"))
        )

    def recorded_status(self) -> dict[str, Any] | None:
        entry = self.state.manifest().find(GPTK_ENTRY)
        return None if entry is None else {k: entry[k] for k in ("status", "build") if k in entry}

    def sound(self, gid: str) -> bool:
        """--repair's bar: the copy equals its record, no file lost its protection, the overlay holds."""
        if not gptk_store.intact(self.root, gid):
            return False
        if any(item.repair for item in gptk_store.check_build(self.ctx, gid)):
            return False
        lib = layout.gptk_redist_lib(self.root, gid)
        return not engine.overlay_problems(layout.engine_dir(self.root, self.engine_for(gid)), lib)

    # gptk ----------------------------------------------------------------------------------------------

    def importer(self) -> gptk.Importer:
        return gptk.Importer(
            self.ctx, self.args.gptk, accept_flag=bool(self.args.accept_gptk_license), use=False
        )

    def given_image_error(self) -> GameportError | None:
        """The error the gptk step would stop with because --gptk PATH names no GPTK image, such as 30 when
        nothing is there or 54; read as that step reads it, by stat alone with no hashing. None otherwise."""
        if not self.args.gptk:
            return None
        try:
            gptk_find.classify(gptk_find.resolve_user_path(self.ctx, self.args.gptk), self.ctx.home)
        except GameportError as err:
            err.step = err.step or GPTK_STEP
            return err
        return None

    def gptk_preflight(self) -> None:
        """A real run stops before its first step when --gptk PATH names no GPTK image, not at the gptk step
        after the runtime download and the helper build."""
        err = self.given_image_error()
        if err is not None:
            raise err

    def gptk_done(self) -> bool:
        if self.args.gptk:
            importer = self.importer()
            if not importer.already_imported() or importer.gid not in self.builds():
                return False
            gid = importer.gid
        else:
            gids = self.builds()
            if not gids:
                if self.stage.no_gptk:
                    return self.recorded_status() == {"status": OPTED_OUT}
                return not gptk_find.find_images(self.ctx.home) and self.recorded_status() == {
                    "status": ABSENT
                }
            gid = gids[-1]
        if self.recorded_status() != {"status": IMPORTED, "build": gid}:
            return False
        return not self.args.repair or self.sound(gid)

    def _import(self, path: str | None) -> str:
        result = gptk.import_image(
            self.ctx,
            path,
            accept_flag=bool(self.args.accept_gptk_license),
            use=False,
            pins_doc=self.stage.doc,
        )
        self.warnings += result["warnings"]
        for line in result["warnings"]:
            self.ctx.ui.warn(line)
        self.provisional = list(result.get("provisional_games") or [])
        self.show_provisional()
        return str(result["gptk"])

    def show_provisional(self) -> None:
        """DESIGN 6.6: the games ported before this import that still play on a fallback, each with the one
        change that moves it to the default engine, which setup's last step makes the proven GPTK engine."""
        if not self.provisional:
            return
        self.ctx.ui.out(
            f"{len(self.provisional)} game(s) ported before GPTK was imported still play on DXVK or vkd3d, "
            "and nothing moves them by itself. When setup has finished, move each one with one recorded, "
            "reversible change, then test-launch it:"
        )
        for game in self.provisional:
            name = f"{game['title']} ({game['id']})" if game.get("title") else game["id"]
            self.ctx.ui.out(f"  {name}: {game['command']}")

    def _protect(self, gid: str) -> None:
        """Quarantine off and write bits off again on a verified copy (what `gptk verify --repair` does)."""
        top = layout.gptk_dir(self.root, gid)
        for item in gptk_store.check_build(self.ctx, gid):
            if item.repair == "clear":
                filetree.clear_quarantine(self.host, top)
            elif item.repair == "read-only":
                self.host.chmod_tree_readonly(os.path.join(top, "redist"))

    def gptk_apply(self) -> None:
        gids = self.builds()
        damaged = bool(gids) and self.args.repair and not gptk_store.intact(self.root, gids[-1])
        if self.args.gptk:
            importer = self.importer()
            gid = str(importer.gid) if importer.already_imported() else self._import(self.args.gptk)
        elif gids and not damaged:
            gid = gids[-1]
        elif self.stage.no_gptk and not gids:
            self.status = {"status": OPTED_OUT}
            return
        elif gptk_find.find_images(self.ctx.home):
            gid = self._import(None)
        elif damaged:
            raise GameportError(
                "COPY_VERIFY_FAILED",
                f"the GPTK copy {gids[-1]} no longer matches what was imported, and no image is there to "
                "repair it",
                next_step=REIMPORT,
            )
        else:
            self.status = {"status": ABSENT}
            return
        if self.args.repair:
            self._protect(gid)
        engine.assemble(self.ctx, self.stage.runtime_id, gid)
        self.status = {"status": IMPORTED, "build": gid}

    def gptk_record(self) -> None:
        if self.status is not None:
            self.state.manifest().add_entry(
                {"id": GPTK_ENTRY, "kind": "status", "owned": False, **self.status}
            )

    def gptk_plan(self) -> str:
        imports = (
            "show Apple's licence and ask you to accept it, verify Apple's signatures, copy the files and "
            f"assemble the engine {self.engine_for('<build>')}"
        )
        if self.args.gptk:
            given = f"import Apple's GPTK libraries from {self.stage.shown(self.args.gptk)}"
            err = self.given_image_error()
            if err is not None:
                return f"{given}, but {err.message} (setup would stop with {err.code} before its first step)"
            return f"{given}: {imports}"
        gids = self.builds()
        if gids:
            return f"record GPTK {gids[-1]} as imported" + (
                ", re-checked file by file" if self.args.repair else ""
            )
        if self.stage.no_gptk:
            return "record that gameport is set up without GPTK (--no-gptk)"
        images: list[Any] = []
        if not safely(lambda: images.extend(gptk_find.find_images(self.ctx.home)) is None):
            return "look for your GPTK image in ~/Downloads and /Volumes"
        if images:
            return f"import Apple's GPTK libraries from {images[0].label(self.ctx.home)}: {imports}"
        return (
            "look for your GPTK image in ~/Downloads and /Volumes: none is there now, so setup finishes "
            "every other step and ends with NEEDS_GPTK_IMAGE (13)"
        )

    def gptk_step(self) -> Step:
        return Step(
            GPTK_STEP,
            self.gptk_plan,
            self.gptk_apply,
            probe=lambda: safely(self.gptk_done),
            record=self.gptk_record,
            error="COPY_VERIFY_FAILED",
        )

    def status_now(self) -> dict[str, Any] | None:
        return self.status or self.recorded_status()

    # warm-up and self-test -----------------------------------------------------------------------------

    def current(self) -> str | None:
        current = defaults.current(self.state)
        try:
            layout.split_engine_id(current or "")
        except ValueError:
            return None
        return current

    def gptk_targets(self) -> list[str]:
        """The GPTK builds to prove: the default engine's when it is on setup's runtime, and the build the
        gptk step records (else the newest import), so an engine this run assembled is warmed up and
        self-tested."""
        found = []
        current = self.current()
        if current:
            runtime_id, gid = layout.split_engine_id(current)
            if gid and runtime_id == self.stage.runtime_id and engine.read_engine(self.root, current):
                found.append(gid)
        gids = self.builds()
        recorded = (self.status_now() or {}).get("build")
        latest = recorded if recorded in gids else (gids[-1] if gids else None)
        return found + ([latest] if latest and latest not in found else [])

    def targets(self) -> list[str]:
        """The +none engine, then the GPTK engines to prove."""
        return [self.engine_for(None), *(self.engine_for(gid) for gid in self.gptk_targets())]

    def warm(self, eid: str) -> bool:
        registry = layout.gst_registry(self.root, eid)
        return os.path.isfile(registry) and os.path.getsize(registry) > 0

    def warm_up(self) -> None:
        for eid in self.targets():
            if self.warm(eid):
                continue
            peers.call(peers.WARM_UP, self.ctx, eid)
            if not self.warm(eid):
                raise GameportError(
                    "SELFTEST_FAILED",
                    f"the media warm-up on {eid} did not build its GStreamer registry",
                    next_step={"command": f"gameport selftest media --engine {eid} --keep-bottle"},
                )

    def warm_step(self) -> Step:
        plan = (
            f"run gp-mf-smoke once on {self.describe_targets()}: Rosetta translates the media plug-ins "
            "(about 2 minutes the first time) and GStreamer builds each engine's registry"
        )
        return Step(
            "warm-up",
            plan,
            self.warm_up,
            probe=lambda: safely(lambda: all(self.warm(eid) for eid in self.targets())),
            verify=lambda: all(self.warm(eid) for eid in self.targets()),
            error="SELFTEST_FAILED",
        )

    def describe_targets(self) -> str:
        names = self.targets()
        return (
            " and ".join(names) if len(names) > 1 else f"{names[0]} (and the GPTK engine once it is imported)"
        )

    def proven(self, eid: str) -> bool:
        return engine.selftest_status(self.root, eid) == engine.PASS

    def failed(self) -> list[str]:
        return [eid for eid in self.targets() if not self.proven(eid)]

    def self_test(self) -> None:
        """Every target engine is tested; a failure is recorded (unproven) and the next engine still runs."""
        for eid in self.targets():
            try:
                defaults.ensure_proven(self.ctx, eid)
            except GameportError as err:
                if err.name != "SELFTEST_FAILED":
                    raise

    def selftest_step(self) -> Step:
        plan = (
            f"self-test D3D11, D3D12 and media on {self.describe_targets()}; a GPTK engine passes only with "
            "both D3DMetal proof signals"
        )
        return Step(
            "selftest",
            plan,
            self.self_test,
            probe=lambda: safely(lambda: not self.failed()),
            error="SELFTEST_FAILED",
        )

    # the default engine --------------------------------------------------------------------------------

    def best(self) -> str | None:
        """The last proven GPTK target (the newest import before the default's), else the proven +none
        engine."""
        return next((eid for eid in reversed(self.targets()) if self.proven(eid)), None)

    def chose_none(self, current: str) -> bool:
        """The user moved the default from a GPTK engine to this one (`gptk use none`)."""
        for item in defaults.history(self.root):
            before = item.get("from")
            if item.get("to") == current and before and not str(before).endswith("+" + layout.NO_GPTK):
                return True
        return False

    def tested(self, eid: str) -> bool:
        record = engine.read_engine(self.root, eid) or {}
        return (record.get("selftest") or {}).get("last") is not None

    def default_done(self) -> bool:
        best, current = self.best(), self.current()
        if best is None:
            return bool(self.args.skip_selftest) or all(self.tested(eid) for eid in self.targets())
        if current == best:
            return True
        if not current or not self.proven(current):
            return False
        if layout.split_engine_id(current)[1] is not None or layout.split_engine_id(best)[1] is None:
            return True
        return self.chose_none(current)

    def make_default(self) -> None:
        best = self.best()
        if best is not None:
            defaults.switch(self.ctx, "gptk" if layout.split_engine_id(best)[1] else "runtime", best)

    def default_plan(self) -> str:
        best = self.best()
        if best:
            return f"make {best} the default engine for new games"
        return "make the best engine that passes its self-test the default for new games (GPTK's, if any)"

    def default_step(self) -> Step:
        return Step(
            "default",
            self.default_plan,
            self.make_default,
            probe=lambda: safely(self.default_done),
            verify=self.default_done,
            error="SELFTEST_FAILED",
        )

    def engine_steps(self) -> list[Step]:
        found = [self.gptk_step(), self.warm_step()]
        if not self.args.skip_selftest:
            found.append(self.selftest_step())
        return [*found, self.default_step()]
