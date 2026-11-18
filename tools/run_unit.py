"""Run the unit tests under `python3 -I -B` (which drops the script folder from sys.path).

Usage: tools/run_unit.py [-v] [MODULE_OR_TEST ...], for example `tools/run_unit.py test_paths` or
`tools/run_unit.py tests.unit.test_host.HostGuardTest`. With no names it discovers tests/unit.
"""

from __future__ import annotations

import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def main(argv: list[str]) -> int:
    for path in (REPO, os.path.join(REPO, "src")):
        if path not in sys.path:
            sys.path.insert(0, path)
    verbosity = 2 if "-v" in argv else 1
    names = [arg if arg.startswith("tests.") else f"tests.unit.{arg}" for arg in argv if arg != "-v"]
    loader = unittest.TestLoader()
    if names:
        suite = loader.loadTestsFromNames(names)
    else:
        suite = loader.discover(start_dir=os.path.join(REPO, "tests", "unit"), top_level_dir=REPO)
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
