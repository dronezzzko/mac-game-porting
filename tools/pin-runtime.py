"""Pin a new Wine runtime release as one data/pins.json row with "default": false (DESIGN 3.4).

Usage: tools/py tools/pin-runtime.py OWNER/REPO TAG [--id ID] [--asset NAME] [--work DIR] [--write]
       [--release-json FILE] [--archive FILE]

1. Read the release with `gh api repos/OWNER/REPO/releases/tags/TAG` (or a saved copy, --release-json).
2. Download the asset into a new empty folder (or use --archive) and require its sha256 to equal both the
   GitHub digest and the `<asset>.sha256` asset.
3. Extract only ntdll.dll, ntdll.so and winemac.so, and check the two export gates: the PE export table has
   __wine_unix_call_dispatcher (rt-38) and `nm -gU` shows _macdrv_functions (gptk-20).
4. Print the row, or append it with --write. Then run `make verify-hw RUNTIME=<id>`, record the result under
   "verified", fill in lgpl_sources and wine_version, and only then flip "default".
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from typing import Any

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

from gameport import download, filetree, pins, runtime_gates  # noqa: E402
from gameport.errors import GameportError  # noqa: E402
from gameport.host import Host  # noqa: E402

DEFAULT_ASSET = "Libraries.tar.gz"
DEFAULT_LAYOUT = {"wine": "Libraries/Wine", "dxvk": "Libraries/DXVK", "dxmt": "Libraries/DXMT"}
MEMBERS = (
    "Libraries/Wine/lib/wine/x86_64-windows/ntdll.dll",
    "Libraries/Wine/lib/wine/x86_64-unix/ntdll.so",
    "Libraries/Wine/lib/wine/x86_64-unix/winemac.so",
)
_DIGEST = re.compile(r"^sha256:([0-9a-f]{64})$")


class PinError(Exception):
    pass


def runtime_id(repo: str, tag: str) -> str:
    """winecx-gptk + runtime-v4.8.3 -> winecx-gptk-4.8.3."""
    version = re.sub(r"^(runtime-)?v", "", tag)
    return f"{repo.split('/')[-1].lower()}-{version}".lower()


def asset(release: dict[str, Any], name: str) -> dict[str, Any]:
    for item in release.get("assets", []):
        if item.get("name") == name:
            return item
    raise PinError(f"the release has no asset named {name}")


def expected_sha256(release: dict[str, Any], name: str, sha_file_text: str) -> str:
    """The sha256 both GitHub's digest and the published .sha256 asset give; they must agree."""
    match = _DIGEST.match(str(asset(release, name).get("digest", "")))
    if match is None:
        raise PinError(f"GitHub reports no sha256 digest for {name}")
    published = sha_file_text.split()[0] if sha_file_text.split() else ""
    if published != match.group(1):
        raise PinError(f"the digest {match.group(1)} and {name}.sha256 ({published or 'empty'}) differ")
    return match.group(1)


def build_row(
    repo: str,
    tag: str,
    release: dict[str, Any],
    name: str,
    sha256: str,
    gates: dict[str, bool],
    rid: str | None = None,
) -> dict[str, Any]:
    item = asset(release, name)
    url = str(item.get("browser_download_url", ""))
    if not url.startswith("https://"):
        raise PinError(f"{name} has no https download URL")
    return {
        "id": rid or runtime_id(repo, tag),
        "default": False,
        "wine_version": None,
        "release": f"{repo}@{tag}",
        "immutable_release": bool(release.get("immutable", False)),
        "urls": [url],
        "size": int(item["size"]),
        "sha256": sha256,
        "layout": dict(DEFAULT_LAYOUT),
        "version_plist": "Libraries/WhiskyWineVersion.plist",
        "gates": {**gates, "plist_gptkCapable": True, "gstreamer_media": True},
        "lgpl_sources": [],
        "verified": [],
    }


def check_gates(host: Host, folder: str) -> dict[str, bool]:
    top = os.path.join(folder, "Libraries")
    tree = os.path.join(folder, "tree")
    os.makedirs(os.path.join(tree, "wine"), exist_ok=True)
    os.replace(os.path.join(top, "Wine"), os.path.join(tree, "wine"))
    gates = {}
    for gate in runtime_gates.export_gates(host, tree, key_files=False):
        gates[gate.name] = gate.ok
        print(f"pin-runtime: {gate.name}: {gate.detail}", file=sys.stderr)
    return gates


def release_text(host: Host, args: argparse.Namespace) -> str:
    if args.release_json:
        with open(args.release_json, encoding="utf-8") as handle:
            return handle.read()
    gh = shutil.which("gh") or "gh"
    return run(host, [gh, "api", f"repos/{args.repo}/releases/tags/{args.tag}"])


def run(host: Host, argv: list[str]) -> str:
    result = host.run(argv, host.system_env())
    if not result.ok:
        raise PinError(f"{os.path.basename(argv[0])} failed: " + " ".join(result.excerpt(3)))
    return result.stdout


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="OWNER/REPO, for example frankea/winecx-gptk")
    parser.add_argument("tag", help="the release tag, for example runtime-v4.8.3")
    parser.add_argument("--id", help="the runtime id (default: <repo>-<version>)")
    parser.add_argument("--asset", default=DEFAULT_ASSET)
    parser.add_argument("--work", help="where to make the new empty download folder")
    parser.add_argument("--release-json", help="a saved `gh api` release response instead of asking GitHub")
    parser.add_argument("--archive", help="an already downloaded asset instead of downloading it")
    parser.add_argument("--write", action="store_true", help="append the row to data/pins.json")
    args = parser.parse_args(argv)
    host = Host(home=os.path.expanduser("~"), environ=dict(os.environ))
    folder = tempfile.mkdtemp(prefix="pin-runtime-", dir=args.work)
    try:
        release = json.loads(release_text(host, args))
        sha_url = asset(release, args.asset + ".sha256")["browser_download_url"]
        sha_text = run(host, [download.CURL, *download.CURL_FLAGS[:-2], sha_url])
        sha256 = expected_sha256(release, args.asset, sha_text)
        archive = args.archive or os.path.join(folder, args.asset)
        if not args.archive:
            run(host, download.curl_argv(asset(release, args.asset)["browser_download_url"], archive))
        if filetree.sha256_file(archive) != sha256:
            raise PinError(f"{archive} does not hash to {sha256}")
        run(host, ["/usr/bin/tar", "-x", "-f", archive, "-C", folder, *MEMBERS])
        row = build_row(args.repo, args.tag, release, args.asset, sha256, check_gates(host, folder), args.id)
    except (PinError, GameportError, OSError, KeyError, ValueError) as exc:
        print(f"pin-runtime: {getattr(exc, 'message', exc)}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if not all(row["gates"].values()):
        print("pin-runtime: the runtime fails a gate; it cannot be pinned", file=sys.stderr)
        return 1
    print(json.dumps(row, indent=2))
    if args.write:
        with open(pins.PINS_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
        if any(r.get("id") == row["id"] for r in data["runtimes"]):
            print(f"pin-runtime: {row['id']} is already pinned", file=sys.stderr)
            return 1
        data["runtimes"].append(row)
        with open(pins.PINS_FILE, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
