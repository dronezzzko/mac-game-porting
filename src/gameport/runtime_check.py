"""`runtime verify` and doctor's runtime.<id>: the pin, the recorded files, quarantine, the gates and
`wine --version` (DESIGN 3.1, 5.6). With repair, damage is fixed by re-extracting the pinned archive.
"""

from __future__ import annotations

import os
from typing import Any

from gameport import checks, filetree, layout, pins, runtime, runtime_gates
from gameport.checks import Check
from gameport.errors import GameportError

WINE_VERSION_TIMEOUT = 120


def _exclude(rel: str) -> bool:
    return rel.split("/", 1)[0] not in layout.RUNTIME_PARTS


def _wine_version(ctx: Any, runtime_id: str, expected: str | None) -> Check:
    """`wine --version` with a prefix inside the root that it never creates (it exits before any prefix)."""
    wine = os.path.join(layout.runtime_dir(ctx.state.root, runtime_id), "wine", "bin", "wine")
    prefix = os.path.join(layout.tmp_dir(ctx.state.root), "wine-version-prefix")
    result = ctx.host.run(
        [wine, "--version"],
        ctx.host.system_env({"WINEPREFIX": prefix}),
        timeout=WINE_VERSION_TIMEOUT,
        mutates=False,
    )
    reported = result.stdout.strip().splitlines()[-1] if result.ok and result.stdout.strip() else ""
    if not result.ok:
        return Check(
            "wine-version",
            "warn",
            "wine --version did not run (is Rosetta installed?)",
            evidence=result.evidence(4),
        )
    if expected and reported != expected:
        return Check(
            "wine-version",
            "fail",
            f"wine reports {reported!r}, the pin says {expected!r}",
            "RUNTIME_INCOMPATIBLE",
        )
    return checks.ok("wine-version", reported or "no version printed")


def check(
    ctx: Any, runtime_id: str, *, deep: bool = False, pins_doc: dict[str, Any] | None = None
) -> list[Check]:
    """Every check for one installed runtime, first failure first in dependency order."""
    doc = pins_doc if pins_doc is not None else pins.load()
    root = ctx.state.root
    record = runtime.read_files(root, runtime_id)
    if record is None:
        return [Check("present", "fail", f"the runtime {runtime_id} is not installed", "NOT_FOUND")]
    found = [checks.ok("present", f"installed {record.get('created', '')}".strip())]
    row = next((r for r in pins.runtime_rows(doc) if r["id"] == runtime_id), None)
    sha = record.get("archive", {}).get("sha256")
    if row is None or row["sha256"] != sha:
        found.append(
            Check(
                "pinned",
                "fail",
                "it was not installed from an archive pinned in data/pins.json",
                "UNPINNED_ARTIFACT",
                [f"archive sha256 {sha}"],
            )
        )
        return found
    found.append(checks.ok("pinned", f"{row['release']} sha256 {sha[:12]}"))
    top = layout.runtime_dir(root, runtime_id)
    found += checks.integrity(ctx.host, top, record["files"], deep=deep, exclude=_exclude)
    if any(c.status == "fail" for c in found):
        return found
    gates = runtime_gates.check(ctx.host, top, row, pins.media(doc), record.get("version_plist") or {})
    failed = [g for g in gates if not g.ok]
    found.append(
        Check(
            "gates",
            "fail",
            "; ".join(g.detail for g in failed),
            "RUNTIME_INCOMPATIBLE",
            [line for g in failed for line in g.evidence],
        )
        if failed
        else checks.ok("gates", f"{len(gates)} gates pass")
    )
    writable = checks.writable_entries(top, layout.RUNTIME_PARTS)
    found.append(
        Check(
            "read-only",
            "warn",
            f"{len(writable)} entries are writable",
            evidence=writable[:10],
            repair="read-only",
        )
        if writable
        else checks.ok("read-only", "read-only")
    )
    found.append(_wine_version(ctx, runtime_id, row.get("wine_version")))
    return found


def repair(
    ctx: Any, runtime_id: str, found: list[Check], *, pins_doc: dict[str, Any] | None = None
) -> list[str]:
    """Fix what the checks found: re-extract on damage, else clear verified quarantine, restore read-only."""
    done = []
    top = layout.runtime_dir(ctx.state.root, runtime_id)
    if any(c.status == "fail" and c.error != "UNPINNED_ARTIFACT" for c in found):
        runtime.install(ctx, runtime_id, pins_doc=pins_doc, force=True)
        return ["re-extracted the pinned archive"]
    for item in found:
        if item.repair == "clear":
            ctx.host.remove_xattr(top, filetree.QUARANTINE, recursive=True)
            done.append("removed quarantine from the verified runtime files")
        elif item.repair == "read-only":
            for part in layout.RUNTIME_PARTS:
                ctx.host.chmod_tree_readonly(os.path.join(top, part))
            done.append("made the runtime read-only again")
    return done


def verify(
    ctx: Any, runtime_id: str, *, deep: bool, fix: bool, pins_doc: dict[str, Any] | None = None
) -> dict:
    """The `runtime verify` result for one runtime; the first failing check is raised unless fix repairs it.
    Repairing quarantine needs the sha256 pass, so fix implies deep."""
    found = check(ctx, runtime_id, deep=deep or fix, pins_doc=pins_doc)
    repaired: list[str] = []
    if fix and any(c.status != "ok" for c in found):
        repaired = repair(ctx, runtime_id, found, pins_doc=pins_doc)
        found = check(ctx, runtime_id, deep=True, pins_doc=pins_doc)
    error = checks.first_error(found, f"runtime {runtime_id}")
    if error is not None:
        if error.name in ("COPY_VERIFY_FAILED", "QUARANTINE_BLOCKED", "RUNTIME_INCOMPATIBLE") and not fix:
            error.next_step = {"command": f"gameport runtime verify {runtime_id} --repair"}
        raise error
    return {"runtime": runtime_id, "checks": [c.as_dict() for c in found], "repaired": repaired}


def require_installed(root: str, runtime_id: str) -> dict[str, Any]:
    record = runtime.read_files(root, runtime_id)
    if record is None:
        raise GameportError(
            "NOT_FOUND",
            f"the runtime {runtime_id} is not installed",
            next_step={"command": f"gameport runtime install {runtime_id}"},
        )
    return record
