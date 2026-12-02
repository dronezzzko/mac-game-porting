"""Importing the user's own GPTK build (DESIGN 6.1-6.3, 6.6, 6.7).

Order: find the image, show and accept its licence, attach it read-only, verify on the volume (layout,
version, Apple's signatures, x86_64, native code only in the signed components, known file hashes, the
notices of a known build), `ditto` redist/lib and the three RTF notices into <root>/tmp staging, keep only
the verified entries (a build not on record brings only Apple's layout), verify the copy again, run
Gatekeeper's assessment, and only then remove com.apple.quarantine from the verified copies, make them
read-only and rename them to gptk/<gptk-id>/. Every failure removes staging and detaches the image. Then the
engine for the default runtime is assembled and, unless --no-use, self-tested and made the default. The
result lists the games still on a provisional backend, each with the change that moves it.
"""

from __future__ import annotations

import os
from typing import Any

from gameport import (
    bottle,
    defaults,
    download,
    engine,
    filetree,
    gptk_find,
    gptk_license,
    gptk_mount,
    gptk_store,
    gptk_verify,
    layout,
    pins,
    recipe,
)
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.steps import Step, run_steps

DITTO = "/usr/bin/ditto"
IMPORT_SCHEMA = 1
MOUNT_OP = "gptk-import"
NESTED_OP = "gptk-import-nested"
NESTED_PREFIXES = ("evaluation environment", "evaluation_environment")
PROVISIONAL = "gptk-absent"
SHOWN = 5


def staging_dir(root: str) -> str:
    return os.path.join(layout.tmp_dir(root), "gptk-import")


def _listed(items: list[str], sep: str = ", ") -> str:
    more = f"{sep}and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
    return sep.join(items[:SHOWN]) + more


def provisional_games(state: Any) -> list[dict[str, Any]]:
    """Games ported before GPTK was imported whose bottle still runs on a +none engine (DESIGN 6.6), each with
    the one recorded, reversible change that moves it. A recipe or bottle that cannot be read is doctor's to
    report."""
    found = []
    for game_id in recipe.game_ids(state.root):
        try:
            doc = recipe.load(state.root, game_id)
            record = bottle.try_load(state, bottle.bottle_for_game(state, game_id))
            on_fallback = record is not None and layout.split_engine_id(record["engine"])[1] is None
        except (GameportError, ValueError):
            continue
        if on_fallback and doc.get("provisional") == PROVISIONAL:
            command = f"gameport game set {game_id} engine=default"
            found.append({"id": game_id, "title": doc.get("title"), "command": command})
    return found


class Importer:
    def __init__(
        self,
        ctx: Any,
        path: str | None,
        *,
        accept_flag: bool,
        use: bool,
        builds: dict[str, Any] | None = None,
        fs: gptk_find.FindFS | None = None,
        pins_doc: dict[str, Any] | None = None,
    ) -> None:
        self.ctx, self.host, self.root = ctx, ctx.host, ctx.state.root
        self.path, self.accept_flag, self.use, self.fs, self.pins_doc = path, accept_flag, use, fs, pins_doc
        self.builds = builds if builds is not None else gptk_verify.load_builds()
        self.candidate: gptk_find.Candidate | None = None
        self.image: dict[str, Any] = {}
        self.acceptance: dict[str, Any] = {}
        self.lic: gptk_license.LicenseText | None = None
        self.gid: str | None = None
        self.eid: str | None = None
        self.mounts: list[str] = []
        self.warnings: list[str] = []
        self.facts: dict[str, Any] = {}

    def resolve(self) -> gptk_find.Candidate:
        if self.candidate is None:
            if self.path:
                resolved = gptk_find.resolve_user_path(self.ctx, self.path)
                self.candidate = gptk_find.classify(resolved, self.ctx.home, fs=self.fs)
            else:
                self.candidate = gptk_find.choose(self.ctx, gptk_find.find_images(self.ctx.home, fs=self.fs))
            path, is_image = self.candidate.path, self.candidate.kind == "dmg"
            try:
                sha, size = (filetree.sha256_file(path), os.path.getsize(path)) if is_image else (None, None)
            except PermissionError as exc:
                raise gptk_find.privacy_error(path, exc, self.ctx.home) from exc
            self.image = {
                "name": os.path.basename(path.rstrip("/")),
                "kind": self.candidate.kind,
                "sha256": sha,
                "size": size,
            }
        return self.candidate

    def license_step(self) -> None:
        candidate = self.resolve()
        known = gptk_verify.known_licenses(self.builds)
        self.lic = gptk_license.read(self.host, self.root, candidate, known)
        self.acceptance = gptk_license.accept(
            self.ctx, self.lic, flag=self.accept_flag, image=self.image, image_path=candidate.path
        )

    def already_imported(self) -> bool:
        """The copy step's probe: this image (by sha256) or this folder's build is imported and intact."""
        candidate = self.resolve()
        if candidate.kind == "dmg":
            ids = [gid for gid in gptk_store.imported_ids(self.root) if self._from_this_image(gid)]
        else:
            try:
                version = gptk_verify.read_version(os.path.join(candidate.path, "redist", "lib"))
            except GameportError:
                return False
            ids = [gptk_verify.gptk_id(version)]
        for gid in ids:
            if gptk_store.intact(self.root, gid):
                self.gid = gid
                return True
        return False

    def _from_this_image(self, gid: str) -> bool:
        record = gptk_store.read_import(self.root, gid) or {}
        return record.get("source", {}).get("image_sha256") == self.image["sha256"]

    def _nested(self, top: str) -> str:
        """A volume without redist/lib may hold the evaluation image two levels down (best effort, rt-22)."""
        if os.path.isdir(os.path.join(top, "redist", "lib")):
            return top
        folders = [top] + [
            os.path.join(top, n) for n in sorted(os.listdir(top)) if os.path.isdir(os.path.join(top, n))
        ]
        found = [
            os.path.join(folder, n)
            for folder in folders
            for n in sorted(os.listdir(folder))
            if n.lower().startswith(NESTED_PREFIXES) and n.lower().endswith(".dmg")
        ]
        if not found:
            raise gptk_verify.invalid(
                "the image has no redist/lib and no nested evaluation-environment image"
            )
        if self.lic is None or gptk_license.image_license_sha256(found[0]) != self.lic.sha256:
            raise gptk_verify.invalid(
                "the nested image carries a different licence; mount it in Finder and import that volume",
                [redact(found[0], self.host.home)],
            )
        return self._attach(found[0], layout.mnt_dir(self.root, NESTED_OP))

    def _attach(self, image: str, point: str) -> str:
        """The point is registered before attaching, so an attach cut off by Ctrl-C is detached as well."""
        self.mounts.append(point)
        gptk_mount.attach(self.host, image, point)
        return point

    def _imported_part(
        self, gid: str, tree: filetree.Tree
    ) -> tuple[filetree.Tree, list[str], str, list[str]]:
        """What is imported: a known build whole; any other only within Apple's layout, since nothing pins
        the rest. Returns the entries, the top-most entries left out, the build status and its differences."""
        status, diffs = gptk_verify.build_status(self.builds, gid, tree)
        if status == "known":
            return tree, [], status, diffs
        files, left_out = gptk_verify.layout_part(tree)
        if left_out:
            status, diffs = gptk_verify.build_status(self.builds, gid, files)
            self.warnings.append(
                f"{len(left_out)} entries in the image's redist/lib are outside Apple's layout, so they were "
                f"not imported: {_listed(left_out)}"
            )
        return files, left_out, status, diffs

    def _notices(self, top: str, gid: str, status: str) -> dict[str, str]:
        """Apple's three notices on the image; a known build must carry them as recorded, else 54."""
        if status == "known":
            recorded = (gptk_verify.find_build(self.builds, gid) or {}).get("docs") or {}
            problems = gptk_verify.notice_differences(top, gptk_verify.DOCS, recorded)
            if problems:
                raise gptk_verify.invalid(
                    f"the image lacks Apple's notices of GPTK {gid} as recorded; nothing was imported",
                    problems,
                )
        docs = {}
        for name in gptk_verify.DOCS:
            path = os.path.join(top, name)
            if os.path.isfile(path) and not os.path.islink(path):
                docs[name] = filetree.sha256_file(path)
        missing = [n for n in gptk_verify.DOCS if n not in docs]
        if missing:
            self.warnings.append("the image lacks Apple's notices " + ", ".join(missing))
        return docs

    def _verify_source(self, top: str) -> dict[str, Any]:
        lib = os.path.join(top, "redist", "lib")
        gptk_verify.check_layout(lib)
        version = gptk_verify.read_version(lib)
        signatures = gptk_verify.check_signatures(self.host, lib)
        archs = gptk_verify.check_archs(lib)
        gptk_verify.check_native(archs)
        tree = filetree.snapshot(lib)
        escaping = filetree.escaping_links(tree)
        if escaping:
            raise gptk_verify.invalid("links in the image point outside redist/lib", escaping[:10])
        gid = gptk_verify.gptk_id(version)
        files, left_out, status, diffs = self._imported_part(gid, tree)
        if status != "known":
            self.warnings.append(
                f"GPTK {gid} is not a build gameport has on record, so its unsigned files are unrecognised "
                f"({_listed(diffs, '; ')}); it is imported with this warning"
            )
        return {
            "id": gid,
            "version": version,
            "signatures": signatures,
            "archs": archs,
            "files": files,
            "not_imported": left_out[:20],
            "build_status": status,
            "build_differences": diffs[:20],
            "docs": self._notices(top, gid, status),
            "d3dm_names": gptk_verify.d3dm_names(lib),
        }

    def _drop_unimported(self, copy: str) -> None:
        """ditto copies all of redist/lib; whatever is not part of the import leaves staging before the copy
        is checked, so it is never verified, cleared of quarantine or published."""
        extra = set(filetree.snapshot(copy, hashes=False)) - set(self.facts["files"])
        for rel in sorted(extra):
            if rel.rpartition("/")[0] not in extra:
                self.host.remove(os.path.join(copy, rel))

    def _copy(self, top: str, stage: str) -> None:
        """ditto into staging, then the same checks on the copy; quarantine is removed only after them."""
        facts = self.facts
        lib, copy = os.path.join(top, "redist", "lib"), os.path.join(stage, "redist", "lib")
        tmp = self.host.makedirs(layout.tmp_dir(self.root))
        docs_bytes = sum(os.path.getsize(os.path.join(top, n)) for n in facts["docs"])
        source_bytes = filetree.total_bytes(filetree.snapshot(lib, hashes=False))
        download.require_space(self.host, tmp, source_bytes + docs_bytes, f"copying {facts['id']}")
        self.host.makedirs(stage)
        result = self.host.run([DITTO, lib + "/", copy + "/"], self.host.system_env(), writes=[stage])
        if not result.ok:
            if download.is_no_space(result.stderr):
                raise download.disk_full(self.host, tmp, "copying Apple's files", result.evidence())
            raise GameportError(
                "COPY_VERIFY_FAILED", "ditto could not copy Apple's files", evidence=result.evidence()
            )
        self._drop_unimported(copy)
        for name in facts["docs"]:
            with open(os.path.join(top, name), "rb") as handle:
                self.host.write_bytes(os.path.join(stage, "docs", name), handle.read())
        diffs = filetree.differences(facts["files"], filetree.snapshot(copy))
        if diffs:
            message = "the copy does not match the image; staging was discarded"
            raise GameportError("COPY_VERIFY_FAILED", message, evidence=diffs)
        try:
            gptk_verify.check_layout(copy)
            gptk_verify.check_signatures(self.host, copy)
        except GameportError as err:
            message = f"the copy failed its re-check: {err.message}"
            raise GameportError("COPY_VERIFY_FAILED", message, evidence=err.evidence) from err
        facts["gatekeeper"] = gptk_verify.check_gatekeeper(self.host, copy)
        filetree.clear_quarantine(self.host, stage)

    def _publish(self, stage: str) -> None:
        gid, facts = self.facts["id"], self.facts
        record = {
            "schema": IMPORT_SCHEMA,
            "id": gid,
            "imported": utc_iso(),
            "source": {
                "kind": self.image["kind"],
                "image": self.image["name"],
                "image_sha256": self.image["sha256"],
                "image_size": self.image["size"],
            },
            "license": {k: self.acceptance.get(k) for k in ("license_sha256", "via", "accepted_at")},
            "warnings": list(self.warnings),
            **{k: v for k, v in facts.items() if k != "id"},
        }
        self.host.write_json(os.path.join(stage, "import.json"), record)
        for part in ("redist", "docs", "import.json"):
            if os.path.lexists(os.path.join(stage, part)):
                self.host.chmod_tree_readonly(os.path.join(stage, part))
        final = layout.gptk_dir(self.root, gid)
        filetree.publish(self.host, stage, final)
        self.ctx.state.manifest().add_entry(
            {
                "id": gptk_store.manifest_id(gid),
                "kind": "dir",
                "owned": True,
                "path": final,
                "version": facts["version"]["CFBundleShortVersionString"],
                "build_status": facts["build_status"],
                "source": {"image": self.image["name"], "image_sha256": self.image["sha256"]},
                "license": {
                    "sha256": self.acceptance.get("license_sha256"),
                    "via": self.acceptance.get("via"),
                },
            }
        )

    def copy_step(self) -> None:
        self.warnings += gptk_mount.detach_stale(self.host, self.root)
        candidate, stage = self.resolve(), staging_dir(self.root)
        self.host.remove(stage)
        try:
            top = candidate.path
            if candidate.kind == "dmg":
                top = self._attach(candidate.path, layout.mnt_dir(self.root, MOUNT_OP))
            top = self._nested(top)
            self.facts = self._verify_source(top)
            self.gid = self.facts["id"]
            if not self._same_as_imported():
                self._copy(top, stage)
                self._publish(stage)
        except BaseException:
            self.host.remove(stage)
            raise
        finally:
            for point in reversed(self.mounts):
                self.warnings += gptk_mount.detach(self.host, point)
            self.mounts = []

    def _same_as_imported(self) -> bool:
        """The verified source equals an intact earlier copy of the same build: nothing to copy."""
        return gptk_store.intact(self.root, self.gid or "", self.facts["files"], self.facts["docs"])

    def cleanup(self) -> None:
        for point in reversed(self.mounts):
            gptk_mount.detach(self.host, point)
        self.mounts = []
        self.host.remove(staging_dir(self.root))

    def engine_step(self) -> None:
        current_runtime = defaults.parts(defaults.current(self.ctx.state))[0]
        runtime_id = current_runtime or pins.default_runtime(self.pins_doc)["id"]
        if not engine.runtime_installed(self.root, runtime_id):
            self.warnings.append(
                f"the runtime {runtime_id} is not installed, so no engine was built yet: "
                f"gameport runtime install {runtime_id}"
            )
            return
        self.eid = engine.assemble(self.ctx, runtime_id, self.gid or "")

    def default_step(self) -> None:
        if self.eid is not None:
            self.facts["default"] = defaults.switch(self.ctx, "gptk", self.eid)

    def steps(self) -> list[Step]:
        found = [
            Step(
                "licence",
                "show Apple's GPTK licence and record your acceptance",
                self.license_step,
                probe=lambda: False,
                error="NEEDS_GPTK_LICENSE",
            ),
            Step(
                "copy",
                "attach the image read-only, verify Apple's files, copy them and verify the copy",
                self.copy_step,
                probe=self.already_imported,
                cleanup=self.cleanup,
                error="COPY_VERIFY_FAILED",
            ),
            Step(
                "engine", "assemble the engine for the default runtime", self.engine_step, probe=lambda: False
            ),
        ]
        if self.use:
            plan = "self-test the engine and make it the default for new games"
            found.append(Step("default", plan, self.default_step, probe=lambda: False))
        return found


def import_image(
    ctx: Any,
    path: str | None = None,
    *,
    accept_flag: bool = False,
    use: bool = True,
    mode: str = "apply",
    builds: dict[str, Any] | None = None,
    fs: gptk_find.FindFS | None = None,
    pins_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`gptk import` and setup's gptk step. Raises the DESIGN 6.7 codes; returns the import summary, with
    the games an applied import may now move off a provisional backend (none in a dry run or a check). An
    applied import ends an earlier --no-gptk: config.json's no_gptk goes back to false."""
    importer = Importer(ctx, path, accept_flag=accept_flag, use=use, builds=builds, fs=fs, pins_doc=pins_doc)
    result = run_steps(ctx, "gptk-import", importer.steps(), mode)
    if mode == "apply" and ctx.state.config().get("no_gptk"):
        ctx.state.update_config(no_gptk=False)
    record = gptk_store.read_import(ctx.state.root, importer.gid) if importer.gid else None
    result.update(
        gptk=importer.gid,
        engine=importer.eid,
        warnings=importer.warnings,
        license=importer.acceptance,
        image=importer.image,
        build_status=(record or {}).get("build_status"),
        version=(record or {}).get("version"),
        default=importer.facts.get("default"),
        provisional_games=provisional_games(ctx.state) if mode == "apply" else [],
    )
    return result
