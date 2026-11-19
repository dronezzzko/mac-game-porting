"""Check results shared by `runtime verify`, `gptk verify`, engine checks and doctor (DESIGN 5.6).

Each check has a status (ok, warn or fail) and, when it fails, the exit-code name the command ends with. The
integrity check compares a tree with its recorded per-file sha256: a changed file that also carries quarantine
is QUARANTINE_BLOCKED (53), any other difference COPY_VERIFY_FAILED (89).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable

from gameport import filetree, gptk_verify
from gameport.errors import GameportError
from gameport.log import redact

MAX_EVIDENCE = 12


@dataclass
class Check:
    name: str
    status: str
    detail: str
    error: str | None = None
    evidence: list[str] = field(default_factory=list)
    repair: str | None = None

    def as_dict(self) -> dict[str, Any]:
        item = {"id": self.name, "status": self.status, "detail": self.detail}
        if self.error:
            item["error"] = self.error
        if self.evidence:
            item["evidence"] = self.evidence[:MAX_EVIDENCE]
        return item


def ok(name: str, detail: str) -> Check:
    return Check(name, "ok", detail)


def first_error(checks: list[Check], subject: str) -> GameportError | None:
    """The error of the first failing check, or None when nothing failed."""
    for check in checks:
        if check.status == "fail":
            return GameportError(
                check.error or "INTERNAL",
                f"{subject}: {check.detail}",
                evidence=check.evidence[:MAX_EVIDENCE],
                data={"checks": [c.as_dict() for c in checks]},
            )
    return None


def integrity(
    host: Any,
    top: str,
    recorded: filetree.Tree,
    *,
    deep: bool,
    exclude: Callable[[str], bool] | None = None,
) -> list[Check]:
    """Compare top with its record (sizes and link targets; sha256 too when deep) and list quarantine."""
    actual = filetree.snapshot(top, hashes=deep, exclude=exclude)
    diffs = filetree.differences(recorded, actual, hashes=deep)
    marked = set(filetree.quarantined(host, top))
    changed = [os.path.join(top, rel) for rel in filetree.changed_paths(diffs)]
    blocked = [path for path in changed if path in marked]
    checks = []
    if blocked:
        evidence = [f"quarantined and changed: {redact(path, host.home)}" for path in blocked]
        for path in blocked[:3]:
            result = gptk_verify.gatekeeper(host, path)
            evidence += [f"Gatekeeper: {line}" for line in result.evidence(3)]
        checks.append(
            Check(
                "files",
                "fail",
                f"{len(blocked)} quarantined file(s) do not match their record",
                "QUARANTINE_BLOCKED",
                evidence + diffs,
            )
        )
    elif diffs:
        checks.append(
            Check("files", "fail", f"{len(diffs)} difference(s) from the record", "COPY_VERIFY_FAILED", diffs)
        )
    else:
        checks.append(
            ok("files", f"{len(recorded)} entries match" + (" (sha256)" if deep else " (sizes and links)"))
        )
    unchanged = sorted(marked - set(changed))
    if unchanged:
        shown = [redact(path, host.home) for path in unchanged]
        checks.append(
            Check(
                "quarantine",
                "warn",
                f"{len(unchanged)} verified entries carry quarantine",
                evidence=shown,
                repair="clear",
            )
        )
    else:
        checks.append(ok("quarantine", "no quarantine"))
    return checks


def writable_entries(top: str, parts: tuple[str, ...]) -> list[str]:
    """Entries under the given sub-folders that still have a write bit (they are published read-only)."""
    found = []
    for part in parts:
        base = os.path.join(top, part)
        for dirpath, dirnames, filenames in os.walk(base):
            for name in [*dirnames, *filenames]:
                path = os.path.join(dirpath, name)
                if not os.path.islink(path) and os.lstat(path).st_mode & 0o222:
                    found.append(os.path.relpath(path, top))
        if os.path.isdir(base) and os.lstat(base).st_mode & 0o222:
            found.append(part)
    return found
