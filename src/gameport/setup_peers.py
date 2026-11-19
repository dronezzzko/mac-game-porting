"""Functions of other gameport modules that setup, doctor and uninstall load at call time: the helper
programs, the self-test warm-up, launchers, launches, recipes and the Steam client. A module or function that
is not there becomes INTERNAL (1) "not built yet", exactly as cli.load_handler reports a missing handler.
"""

from __future__ import annotations

import os
from typing import Any

from gameport import filetree, layout
from gameport.errors import REPO_DIR

HELPER_PATH = "gameport.helpers:helper_path"
ENSURE_BUILT = "gameport.helpers:ensure_built"
LAUNCHER_BINARY = "gameport.helpers:launcher_binary"
WARM_UP = "gameport.selftest:warm_up"
LAUNCHER_VERIFY = "gameport.launcher:verify"
LAUNCHER_REMOVE = "gameport.launcher:remove_owned"
STOP_GAME = "gameport.launch:stop_game"
STORE_DATA = "gameport.store_steam_client:load_data"
STORE_STOP = "gameport.store_steam_client:stop_client"
RECIPE_LOAD = "gameport.recipe:load"
HELPERS = ("gp-d3d11-smoke", "gp-d3d12-smoke", "gp-mf-smoke", "gp-winlist")
LAUNCHER_SOURCE = os.path.join(REPO_DIR, "launcher", "launcher.c")


def call(target: str, *args: Any, **kwargs: Any) -> Any:
    from gameport import cli

    return cli.load_handler(target)(*args, **kwargs)


def missing_helpers(root: str) -> list[str]:
    """The Windows test programs that are not built yet."""
    return [name for name in HELPERS if not call(HELPER_PATH, root, name)]


def launcher_binary_path(root: str) -> str:
    """The launcher binary as it is built once: cache/launcher/<sha256 of launcher/launcher.c>/launcher."""
    return layout.launcher_cache(root, filetree.sha256_file(LAUNCHER_SOURCE))


def launcher_binary_ready(root: str) -> bool:
    try:
        return os.access(launcher_binary_path(root), os.X_OK)
    except OSError:
        return False
