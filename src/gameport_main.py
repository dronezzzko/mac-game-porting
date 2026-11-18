"""Entry point run by bin/gameport as `python3 -I -B src/gameport_main.py ...`."""

from __future__ import annotations

import os
import sys


def _run() -> int:
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    from gameport.cli import main

    try:
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        code = 1
    return code


if __name__ == "__main__":
    sys.exit(_run())
