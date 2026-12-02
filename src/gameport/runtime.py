"""Pinned Wine runtimes: download, extract, normalise, check and publish read-only (DESIGN 3.1, 3.4, 4.2).

The archive is extracted with /usr/bin/tar into <root>/tmp staging (bsdtar refuses `..` entries, min-20); the
pin row's "layout" map turns the archive's sub-trees into wine/, dxvk/ and dxmt/. Only a tree that passes the
gates (runtime_gates) gets a files.json, loses its write bits and is renamed into runtimes/<id>/.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from typing import Any

from gameport import download, engine, filetree, layout, pins, runtime_gates
from gameport.errors import GameportError
from gameport.log import redact, utc_iso
from gameport.steps import Step, run_steps

TAR = "/usr/bin/tar"
FILES_SCHEMA = 1
INSTALL_CHECKS = ["sha256", "layout", "gates", "gstreamer", "no-quarantine"]


def manifest_id(runtime_id: str) -> str:
    return f"runtime:{runtime_id}"


def staging_dir(root: str, runtime_id: str) -> str:
    return os.path.join(layout.tmp_dir(root), f"runtime-{runtime_id}")


def read_files(root: str, runtime_id: str) -> dict[str, Any] | None:
    """runtimes/<id>/files.json, or None when the runtime is not installed (STATE_INVALID when damaged)."""
    path = layout.runtime_files_json(root, runtime_id)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError(
            "STATE_INVALID", f"files.json of runtime {runtime_id} is unreadable: {exc}"
        ) from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise GameportError("STATE_INVALID", f"files.json of runtime {runtime_id} is damaged")
    return data


def installed_ids(root: str) -> list[str]:
    folder = layout.runtimes_dir(root)
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if os.path.isfile(layout.runtime_files_json(root, n)))


def is_installed(root: str, row: dict[str, Any]) -> bool:
    """On disk with a files.json recorded for exactly this pin's archive."""
    try:
        record = read_files(root, row["id"])
    except GameportError:
        return False
    if record is None or record.get("archive", {}).get("sha256") != row["sha256"]:
        return False
    return all(
        os.path.isdir(os.path.join(layout.runtime_dir(root, row["id"]), p)) for p in layout.RUNTIME_PARTS
    )


class Installer:
    """One runtime install as journaled steps: download, install, none-engine."""

    def __init__(
        self, ctx: Any, row: dict[str, Any], *, offline_dirs: Iterable[str] | None, doc: dict[str, Any]
    ):
        self.ctx, self.host, self.root, self.row = ctx, ctx.host, ctx.state.root, row
        self.rid = row["id"]
        self.offline_dirs = None if offline_dirs is None else list(offline_dirs)
        self.media = pins.media(doc)
        self.archive: str | None = None

    def _fetch(self) -> str:
        if self.archive is None:
            progress = bool(getattr(self.ctx, "interactive", False)) and not getattr(self.ctx, "json", False)
            self.archive = download.fetch(
                self.host,
                self.root,
                self.row,
                offline_dirs=self.offline_dirs,
                progress=progress,
                label=self.rid,
            )
        return self.archive

    def archive_ready(self) -> bool:
        cached = download.cached_path(self.root, self.row["sha256"])
        return os.path.isfile(cached) and download.matches(cached, self.row["size"], self.row["sha256"])[0]

    def recorded(self) -> bool:
        return (
            is_installed(self.root, self.row)
            and self.ctx.state.manifest().find(manifest_id(self.rid)) is not None
        )

    def discard_staging(self) -> None:
        self.host.remove(staging_dir(self.root, self.rid))

    def _extract(self, archive: str) -> tuple[str, dict[str, Any]]:
        stage = staging_dir(self.root, self.rid)
        self.host.remove(stage)
        tmp = self.host.makedirs(layout.tmp_dir(self.root))
        download.require_space(self.host, tmp, pins.extracted_bytes(self.row), f"extracting {self.rid}")
        raw = self.host.makedirs(os.path.join(stage, "archive"))
        result = self.host.run([TAR, "-x", "-f", archive, "-C", raw], self.host.system_env(), writes=[stage])
        if not result.ok:
            if download.is_no_space(result.stderr):
                raise download.disk_full(self.host, tmp, f"extracting {self.rid}", result.evidence())
            message = "tar could not extract the verified runtime archive"
            raise GameportError("INTERNAL", message, evidence=result.evidence())
        tree = self.host.makedirs(os.path.join(stage, "runtime"))
        for part, rel in self.row["layout"].items():
            source = os.path.join(raw, *rel.split("/"))
            if os.path.islink(source) or not os.path.isdir(source):
                raise GameportError("RUNTIME_INCOMPATIBLE", f"the archive of {self.rid} has no {rel} folder")
            self.host.rename(source, os.path.join(tree, part))
        plist = self.row.get("version_plist")
        version = runtime_gates.read_version_plist(os.path.join(raw, *plist.split("/"))) if plist else {}
        return tree, version

    def _verify_tree(self, tree: str, version: dict[str, Any]) -> list[dict[str, Any]]:
        """Links first (the gates read files through them), then gates, then quarantine; files.json last."""
        snapshot = filetree.snapshot(tree)
        bad = filetree.escaping_links(snapshot)
        if bad:
            raise GameportError(
                "RUNTIME_INCOMPATIBLE", f"links in {self.rid} point outside the runtime", evidence=bad[:10]
            )
        gates = runtime_gates.check(self.host, tree, self.row, self.media, version)
        runtime_gates.require(gates, self.rid)
        if filetree.quarantined(self.host, tree):
            self.host.remove_xattr(tree, filetree.QUARANTINE, recursive=True)
            left = filetree.quarantined(self.host, tree)
            if left:
                raise GameportError(
                    "QUARANTINE_BLOCKED",
                    f"com.apple.quarantine could not be removed from the verified runtime {self.rid}",
                    evidence=[redact(p, self.host.home) for p in left[:10]],
                )
        record = {
            "schema": FILES_SCHEMA,
            "runtime": self.rid,
            "created": utc_iso(),
            "archive": {"sha256": self.row["sha256"], "size": self.row["size"], "urls": pins.urls(self.row)},
            "wine_version": self.row.get("wine_version"),
            "version_plist": version,
            "gates": [gate.as_dict() for gate in gates],
            "files": snapshot,
        }
        self.host.write_json(os.path.join(tree, "files.json"), record)
        return record["gates"]

    def install(self, force: bool = False) -> None:
        if not force and is_installed(self.root, self.row):
            self._record()
            return
        tree, version = self._extract(self._fetch())
        self._verify_tree(tree, version)
        for part in layout.RUNTIME_PARTS:
            self.host.chmod_tree_readonly(os.path.join(tree, part))
        self.host.chmod_tree_readonly(os.path.join(tree, "files.json"))
        self._keep_none_engine_record(tree)
        filetree.publish(self.host, tree, layout.runtime_dir(self.root, self.rid))
        self.discard_staging()
        self._record()

    def _keep_none_engine_record(self, tree: str) -> None:
        """A repaired runtime holds the same pinned bytes, so the +none engine keeps its self-test record."""
        old = os.path.join(layout.runtime_dir(self.root, self.rid), "engine.json")
        if os.path.isfile(old):
            with open(old, "rb") as handle:
                self.host.write_bytes(os.path.join(tree, "engine.json"), handle.read())

    def _record(self) -> None:
        manifest = self.ctx.state.manifest()
        manifest.add_entry(
            {
                "id": manifest_id(self.rid),
                "kind": "dir",
                "owned": True,
                "path": layout.runtime_dir(self.root, self.rid),
                "wine_version": self.row.get("wine_version"),
                "source": {
                    "urls": pins.urls(self.row),
                    "size": self.row["size"],
                    "sha256": self.row["sha256"],
                },
                "verified": {"at": utc_iso(), "checks": list(INSTALL_CHECKS)},
            }
        )
        cached = download.cached_path(self.root, self.row["sha256"])
        if os.path.isfile(cached):
            manifest.add_entry(
                {
                    "id": f"download:{self.row['sha256']}",
                    "kind": "file",
                    "owned": True,
                    "path": cached,
                    "for": manifest_id(self.rid),
                }
            )

    def steps(self, force: bool = False) -> list[Step]:
        size = download.human_bytes(self.row["size"])
        return [
            Step(
                "download",
                f"download {self.rid} ({size}) and check its sha256",
                self._fetch,
                probe=lambda: (not force and self.recorded()) or self.archive_ready(),
                error="NETWORK",
            ),
            Step(
                "install",
                f"extract {self.rid}, check its gates and publish it read-only in runtimes/",
                lambda: self.install(force),
                probe=lambda: not force and self.recorded(),
                cleanup=self.discard_staging,
                error="RUNTIME_INCOMPATIBLE",
            ),
            Step(
                "none-engine",
                f"link the engine {layout.engine_id(self.rid, None)} to the runtime",
                lambda: engine.ensure_none(self.ctx, self.rid),
                probe=lambda: engine.none_engine_ok(self.root, self.rid),
            ),
        ]


def install(
    ctx: Any,
    runtime_id: str,
    *,
    mode: str = "apply",
    offline_dirs: Iterable[str] | None = None,
    pins_doc: dict[str, Any] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Install one pinned runtime (UNPINNED_ARTIFACT 57 for any other id). mode is apply, dry_run or check;
    offline_dirs (even empty) forbids the network; force re-extracts an installed runtime (repair)."""
    doc = pins_doc if pins_doc is not None else pins.load()
    row = pins.runtime_pin(runtime_id, doc)
    installer = Installer(ctx, row, offline_dirs=offline_dirs, doc=doc)
    result = run_steps(ctx, f"runtime-install-{runtime_id}", installer.steps(force), mode)
    result.update(runtime=runtime_id, path=layout.runtime_dir(ctx.state.root, runtime_id))
    return result
