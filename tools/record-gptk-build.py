"""Record a GPTK build in data/gptk-builds.json: its version fields and every file's sha256 (DESIGN 3.4).

Usage: tools/py tools/record-gptk-build.py VOLUME [--image DMG] [--write]

VOLUME is the mounted volume, or a folder that holds redist/lib.

The volume must pass the import's own checks first: Apple's layout, a 4.x version and Apple's signatures with
the bundle identifiers. --image adds the disk image's name, size and sha256 (information only: Apple
re-publishes images under the same name, gptk-10) and checks that its embedded licence equals License.rtf.
Without --write the new build record is printed. No Apple bytes enter the repository, only hashes.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

from gameport import dmg, filetree, gptk_verify  # noqa: E402
from gameport.errors import GameportError  # noqa: E402
from gameport.host import Host  # noqa: E402

FACTS = ["gptk-12", "gptk-13", "gptk-22", "gptk-25", "gptk-29", "spike-107"]


def build_record(volume: str, image: str | None, host: Host) -> dict:
    lib = os.path.join(volume, "redist", "lib")
    gptk_verify.check_layout(lib)
    version = gptk_verify.read_version(lib)
    gptk_verify.check_signatures(host, lib)
    gptk_verify.check_archs(lib)
    docs = {n: filetree.sha256_file(os.path.join(volume, n)) for n in gptk_verify.DOCS}
    record = {
        "id": gptk_verify.gptk_id(version),
        "version": version,
        "license_sha256": docs["License.rtf"],
        "docs": docs,
        "recorded": datetime.date.today().isoformat(),
        "facts": FACTS,
        "files": filetree.snapshot(lib),
    }
    if image:
        embedded = dmg.read_license(image)
        if embedded is None or embedded.sha256 != docs["License.rtf"]:
            raise SystemExit("record-gptk-build: the image's embedded licence differs from License.rtf")
        record["image"] = {
            "name": os.path.basename(image),
            "size": os.path.getsize(image),
            "sha256": filetree.sha256_file(image),
        }
    return record


def merged(builds_file: str, record: dict) -> dict:
    try:
        with open(builds_file, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        data = {"schema": 1, "builds": []}
    data["builds"] = [b for b in data.get("builds", []) if b.get("id") != record["id"]] + [record]
    return data


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("volume", help="the mounted volume (or a folder) that holds redist/lib")
    parser.add_argument("--image", help="the .dmg the volume came from (information only)")
    parser.add_argument("--builds", default=gptk_verify.BUILDS_FILE, help="the builds file to update")
    parser.add_argument("--write", action="store_true", help="write the builds file instead of printing")
    args = parser.parse_args(argv)
    host = Host(home=os.path.expanduser("~"), environ=dict(os.environ))
    try:
        record = build_record(os.path.abspath(args.volume), args.image, host)
    except GameportError as err:
        print(f"record-gptk-build: {err.message}", file=sys.stderr)
        for line in err.evidence:
            print(f"  {line}", file=sys.stderr)
        return 1
    if not args.write:
        print(json.dumps(record, indent=2))
        return 0
    data = merged(args.builds, record)
    with open(args.builds, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2) + "\n")
    print(f"record-gptk-build: recorded {record['id']} ({len(record['files'])} entries) in {args.builds}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
