"""Apple's GPTK licence: read before anything is mounted or copied, shown, accepted by the user, recorded.

For a .dmg the text is the image's own 'RTF ' 5002 "English SLA" resource, identical to License.rtf
(judge-13, gptk-29); for a mounted volume or a folder it is License.rtf. The CLI accepts it only when the
user types `accept` at a terminal prompt, after the whole text, the scope and where the text is saved, or
passes --accept-gptk-license (DESIGN O2); otherwise NEEDS_GPTK_LICENSE (14) with nothing mounted or copied.
Every import asks again; each acceptance goes into state/licenses.json.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
from dataclasses import dataclass
from typing import Any

from gameport import dmg, layout
from gameport.errors import GameportError
from gameport.gptk_find import Candidate, privacy_error
from gameport.log import redact, utc_iso

TEXTUTIL = "/usr/bin/textutil"
LICENSE_FILE = "License.rtf"
IMPORT_COMMAND = "gameport gptk import <dmg>"
ACCEPT_WORD = "accept"
SCHEMA = 1
SCOPE = (
    "Section 2A(i) of Apple's licence for these files lets you \"install, internally use, and test the "
    "Apple Software for the sole purpose of developing, testing, or evaluating video games for use on "
    'Apple-branded products".',
    'Its IMPORTANT NOTE says: "You may only use this Apple Software in connection with non-copyrighted '
    "materials, materials in which you own the copyright, or materials you are authorized or legally "
    'permitted to use."',
    "It allows distribution only for non-commercial purposes (2A, 2C) and forbids modifying the files (2D); "
    "gameport uses them unmodified and never redistributes them.",
)


@dataclass
class LicenseText:
    sha256: str
    kind: str
    text_path: str
    source: str
    known: bool
    text: str = ""

    def as_dict(self, home: str) -> dict[str, Any]:
        return {
            "license_sha256": self.sha256,
            "license_path": redact(self.text_path, home),
            "kind": self.kind,
            "source": self.source,
            "known_license": self.known,
        }


def text_path(root: str, sha256: str) -> str:
    """<root>/cache/gptk-license-<sha>.txt (DESIGN 6.2), so a skill can show the user the full text."""
    return layout.gptk_license_text(root, sha256)


def _read_rtf(path: str, home: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError as exc:
        raise GameportError(
            "GPTK_IMAGE_INVALID",
            f"{redact(path, home)} is missing: this is not Apple's evaluation environment",
        ) from exc
    except PermissionError as exc:
        raise privacy_error(path, exc, home) from exc


def _convert(host: Any, rtf_path: str) -> str:
    result = host.run([TEXTUTIL, "-convert", "txt", "-stdout", rtf_path], host.system_env(), mutates=False)
    if not result.ok or not result.stdout.strip():
        raise GameportError(
            "INTERNAL", "textutil could not convert the licence to text", evidence=result.evidence()
        )
    return result.stdout


def _write_if_changed(host: Any, path: str, data: bytes) -> None:
    """The licence files are named by their sha256: rewrite one only when it is missing or differs, so a rerun
    of setup changes nothing."""
    try:
        with open(path, "rb") as handle:
            if handle.read() == data:
                return
    except FileNotFoundError:
        pass
    host.write_bytes(path, data)


def read(host: Any, root: str, candidate: Candidate, known: set[str]) -> LicenseText:
    """The licence for candidate, written as text into the root's cache (GPTK_IMAGE_INVALID when absent)."""
    if candidate.kind == "dmg":
        try:
            resource = dmg.read_license(candidate.path)
        except dmg.ImageError as exc:
            raise GameportError("GPTK_IMAGE_INVALID", f"{redact(candidate.path, host.home)}: {exc}") from exc
        except PermissionError as exc:
            raise privacy_error(candidate.path, exc, host.home) from exc
        if resource is None:
            raise GameportError(
                "GPTK_IMAGE_INVALID",
                "this disk image carries no licence agreement, so it is not "
                "Apple's evaluation environment for Windows games",
            )
        sha, kind = resource.sha256, resource.kind.strip()
        target = text_path(root, sha)
        if resource.plain_text() is not None:
            text = resource.plain_text() or ""
        else:
            rtf = os.path.splitext(target)[0] + ".rtf"
            _write_if_changed(host, rtf, resource.data)
            text = _convert(host, rtf) if not host.dry_run else ""
        source = "image"
    else:
        rtf = os.path.join(candidate.path, LICENSE_FILE)
        data = _read_rtf(rtf, host.home)
        sha, kind, source = hashlib.sha256(data).hexdigest(), LICENSE_FILE, "volume"
        target = text_path(root, sha)
        text = _convert(host, rtf)
    _write_if_changed(host, target, text.encode("utf-8"))
    return LicenseText(sha, kind, target, source, sha in known, text)


def image_license_sha256(path: str) -> str | None:
    """The sha256 of a disk image's embedded licence, or None when it has none or cannot be read."""
    try:
        resource = dmg.read_license(path)
    except (OSError, dmg.ImageError):
        return None
    return None if resource is None else resource.sha256


def printable(text: str) -> str:
    """The licence text with every control character but newline and tab removed (carriage returns become
    newlines): the text comes from the image, and an escape sequence in it must not drive the terminal."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or not (ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0))


def acceptances(root: str) -> list[dict[str, Any]]:
    path = layout.licenses_json(root)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise GameportError("STATE_INVALID", f"state/licenses.json is unreadable: {exc}") from exc
    items = data.get("acceptances") if isinstance(data, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def notes(lic: LicenseText, root: str) -> list[str]:
    """What the user must know before accepting: an unknown text, or one that differs from the last one."""
    found = []
    if not lic.known:
        found.append(
            f"This licence text (sha256 {lic.sha256}) is not the one gameport has on record; read it in "
            "full before accepting."
        )
    previous = [a for a in acceptances(root) if a.get("license_sha256")]
    if previous and previous[-1]["license_sha256"] != lic.sha256:
        found.append(
            f"It differs from the licence you accepted on {previous[-1].get('accepted_at')} "
            f"(sha256 {previous[-1]['license_sha256']})."
        )
    return found


def accept(
    ctx: Any, lic: LicenseText, *, flag: bool, image: dict[str, Any], image_path: str | None = None
) -> dict[str, Any]:
    """The user's acceptance, by the typed flag or the typed word; otherwise NEEDS_GPTK_LICENSE (14)."""
    shown = redact(lic.text_path, ctx.home)
    extra = notes(lic, ctx.state.root)
    scope = list(SCOPE) if lic.known else []
    if flag:
        via = "flag"
        ctx.ui.info(
            f"Apple's GPTK licence is accepted with --accept-gptk-license; the full text is in {shown}."
        )
        for line in extra:
            ctx.ui.warn(line)
    else:
        data = {**lic.as_dict(ctx.home), "image": image, "scope": scope, "notes": extra}
        if not ctx.interactive:
            raise GameportError(
                "NEEDS_GPTK_LICENSE",
                "Apple's GPTK licence has not been accepted; nothing was mounted or copied",
                next_step={
                    "text": f"Read the licence in {shown}, then run the import in Terminal and type accept, "
                    "or type --accept-gptk-license yourself.",
                    "command": f"gameport gptk import {shlex.quote(image_path)}"
                    if image_path
                    else IMPORT_COMMAND,
                },
                data=data,
            )
        text = printable(lic.text)
        full = [text.rstrip(), ""] if text.strip() else []
        lines = [*full, *scope, f"The full text is in {shown}.", *extra]
        if not ctx.ui.confirm_word(ACCEPT_WORD, "\n".join(lines), error_name="NEEDS_GPTK_LICENSE"):
            raise GameportError(
                "NEEDS_GPTK_LICENSE", "the licence was not accepted; nothing was mounted or copied", data=data
            )
        via = "prompt"
    record = {
        "license_sha256": lic.sha256,
        "image_sha256": image.get("sha256"),
        "image": image.get("name"),
        "accepted_at": utc_iso(),
        "via": via,
    }
    path = layout.licenses_json(ctx.state.root)
    ctx.host.write_json(path, {"schema": SCHEMA, "acceptances": [*acceptances(ctx.state.root), record]})
    return record
