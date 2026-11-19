"""Where a GPTK image may be: a given path, or exactly two fixed places, never a disk search (DESIGN 6.1).

Without a path gameport lists only /Volumes (volumes named "Evaluation environment for Windows games*",
gptk-06) and the top level of ~/Downloads (Evaluation_environment_for_Windows_games_*.dmg, gptk-05, and
Game_Porting_Toolkit_*.dmg as a best effort). A Safari partial (*.download) is GPTK_IMAGE_INVALID (54); macOS
privacy refusing ~/Downloads is NEEDS_FILES_ACCESS (16).
"""

from __future__ import annotations

import errno
import fnmatch
import os
import re
import stat
from dataclasses import dataclass
from typing import Any

from gameport import paths
from gameport.errors import GameportError
from gameport.log import redact

VOLUMES = "/Volumes"
VOLUME_PREFIX = "Evaluation environment for Windows games"
DMG_PATTERNS = ("Evaluation_environment_for_Windows_games_*.dmg", "Game_Porting_Toolkit_*.dmg")
PARTIAL = ".download"
REDIST = ("redist", "lib")
_VERSION = re.compile(r"(\d+(?:\.\d+)+)(?:[ _-]*(?:beta|b)[ _-]*(\d+))?", re.IGNORECASE)


@dataclass
class Candidate:
    path: str
    kind: str
    version: str | None

    def label(self, home: str) -> str:
        what = {
            "dmg": "disk image",
            "volume": "mounted volume",
            "folder": "folder",
            "partial": "unfinished download",
        }
        version = self.version or "unknown version"
        return f"{version} ({what.get(self.kind, self.kind)}): {redact(self.path, home)}"

    def choice(self, home: str) -> dict[str, str]:
        return {"value": self.path, "label": self.label(home)}


class FindFS:
    """The only reads discovery makes; tests replace it to simulate a privacy denial."""

    def listdir(self, path: str) -> list[str]:
        return os.listdir(path)

    def kind(self, path: str) -> str:
        """dir, file, other or missing; a privacy or permission refusal raises PermissionError."""
        try:
            mode = os.stat(path).st_mode
        except (FileNotFoundError, NotADirectoryError):
            return "missing"
        if stat.S_ISDIR(mode):
            return "dir"
        return "file" if stat.S_ISREG(mode) else "other"

    def entry_kind(self, path: str) -> str:
        """kind() for a listed entry: one that cannot be read is skipped, never fatal."""
        try:
            return self.kind(path)
        except OSError:
            return "missing"


def version_of(name: str) -> str | None:
    """ "4.0 beta 3" from Evaluation_environment_for_Windows_games_4.0_beta_3.dmg or the volume name."""
    match = _VERSION.search(name)
    if match is None:
        return None
    return match.group(1) + (f" beta {match.group(2)}" if match.group(2) else "")


def privacy_error(path: str, exc: OSError, home: str) -> GameportError:
    shown = redact(path, home)
    if exc.errno == errno.EPERM:
        return GameportError(
            "NEEDS_FILES_ACCESS",
            f"macOS did not allow reading {shown} (Privacy & Security > Files & Folders)",
            evidence=[f"{shown}: {exc.strerror}"],
            next_step="Allow the app you run gameport from in System Settings > Privacy & Security > Files & "
            "Folders, or pass the image's path: gameport gptk import <dmg>.",
        )
    return GameportError("PATH_NO_PERMISSION", f"{shown} cannot be read: {exc.strerror}", evidence=[shown])


def find_images(home: str, *, fs: FindFS | None = None, volumes: str | None = None) -> list[Candidate]:
    """Candidates from the two fixed places only, neither listed recursively."""
    fs, volumes = fs or FindFS(), volumes or VOLUMES
    found = []
    try:
        names = fs.listdir(volumes)
    except OSError:
        names = []
    for name in sorted(names):
        if name.startswith(VOLUME_PREFIX) and fs.entry_kind(os.path.join(volumes, name)) == "dir":
            found.append(
                Candidate(os.path.join(volumes, name), "volume", version_of(name[len(VOLUME_PREFIX) :]))
            )
    downloads = os.path.join(home, "Downloads")
    try:
        names = fs.listdir(downloads)
    except FileNotFoundError:
        names = []
    except PermissionError as exc:
        raise privacy_error(downloads, exc, home) from exc
    for name in sorted(names):
        path = os.path.join(downloads, name)
        if any(fnmatch.fnmatchcase(name, p) for p in DMG_PATTERNS) and fs.entry_kind(path) == "file":
            found.append(Candidate(path, "dmg", version_of(name)))
        elif any(fnmatch.fnmatchcase(name, p + PARTIAL) for p in DMG_PATTERNS):
            found.append(Candidate(path, "partial", version_of(name)))
    return found


def resolve_user_path(ctx: Any, raw: str) -> str:
    """The image, volume or folder the user typed, pasted or dragged in (DESIGN 5.4), as a real path."""
    return paths.normalise(raw, home=ctx.home, cwd=ctx.cwd, interactive=ctx.interactive).resolved


def classify(path: str, home: str, *, fs: FindFS | None = None) -> Candidate:
    """The candidate for an explicit path: a .dmg, a mounted volume or a folder holding redist/lib."""
    fs = fs or FindFS()
    shown = redact(path, home)
    try:
        kind = fs.kind(path)
    except PermissionError as exc:
        raise privacy_error(path, exc, home) from exc
    name = os.path.basename(path.rstrip("/"))
    if path.rstrip("/").endswith(PARTIAL):
        raise GameportError(
            "GPTK_IMAGE_INVALID",
            f"{shown} is a download Safari has not finished",
            next_step="Let the download finish in Safari, then pass the .dmg.",
        )
    if kind == "missing":
        raise GameportError("PATH_NOT_FOUND", f"{shown} does not exist", evidence=[shown])
    if kind == "file" and name.lower().endswith(".dmg"):
        return Candidate(path, "dmg", version_of(name))
    if kind == "dir":
        mounted = os.path.ismount(path)
        if fs.kind(os.path.join(path, *REDIST)) == "dir" or mounted:
            return Candidate(path, "volume" if mounted else "folder", version_of(name))
    raise GameportError(
        "GPTK_IMAGE_INVALID",
        f"{shown} is not a GPTK disk image, a mounted GPTK volume or a folder holding redist/lib",
        evidence=[shown],
    )


def _deduplicate(candidates: list[Candidate]) -> list[Candidate]:
    """A mounted volume and its own .dmg name the same version: keep the volume, which needs no attach."""
    volumes = {c.version for c in candidates if c.kind == "volume" and c.version}
    return [c for c in candidates if not (c.kind == "dmg" and c.version in volumes)]


def choose(ctx: Any, candidates: list[Candidate]) -> Candidate:
    """One candidate: asked at a terminal, else NEEDS_CHOICE (22); none is NEEDS_GPTK_IMAGE (13)."""
    complete = _deduplicate([c for c in candidates if c.kind != "partial"])
    if not complete:
        if candidates:
            raise GameportError(
                "GPTK_IMAGE_INVALID",
                "the only GPTK image in ~/Downloads is a download Safari has not finished",
                evidence=[redact(c.path, ctx.home) for c in candidates],
            )
        raise no_image()
    if len(complete) == 1:
        return complete[0]
    picked = ctx.ui.choose(
        "Several GPTK images were found. Which one should gameport import?",
        [c.choice(ctx.home) for c in complete],
        message=f"{len(complete)} GPTK images were found; pass the one to import",
        next_step={"text": "Pass the image to import.", "command": "gameport gptk import <dmg>"},
    )
    return next(c for c in complete if c.path == picked["value"])


def no_image() -> GameportError:
    """NEEDS_GPTK_IMAGE (13) with Apple's page, its button and the sign-in note (DESIGN 6.6, gptk-01-03)."""
    return GameportError(
        "NEEDS_GPTK_IMAGE",
        "no GPTK image was found in ~/Downloads or among the mounted volumes",
        data={
            "page": "https://developer.apple.com/games/game-porting-toolkit/",
            "button": "Download the evaluation environment for Windows games",
            "note": "The download needs an Apple Account sign-in in your browser; gameport cannot fetch it.",
        },
    )
