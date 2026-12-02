"""gameport.rosetta: the macOS-upgrade check, and the guard that no gameport module builds a sudo argv (only
./setup runs sudo, DESIGN.md 5.5 stage 0)."""

from __future__ import annotations

import ast
import os
import unittest

from tests.unit.test_system import SysrootCase

from gameport import rosetta
from gameport.errors import REPO_DIR

PACKAGE = os.path.join(REPO_DIR, "src", "gameport")


def package_sources(folder: str = PACKAGE) -> dict[str, str]:
    found = {}
    for top, _, names in os.walk(folder):
        for name in sorted(n for n in names if n.endswith(".py")):
            path = os.path.join(top, name)
            with open(path, encoding="utf-8") as handle:
                found[os.path.relpath(path, REPO_DIR)] = handle.read()
    return found


def _names_sudo(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return os.path.basename(node.value) == "sudo"
    if isinstance(node, ast.JoinedStr) and node.values:
        return _names_sudo(node.values[-1])
    return False


def sudo_argv_sites(sources: dict[str, str]) -> list[str]:
    """path:line of every list or tuple whose first item is sudo: the path itself, an f-string ending in it, a
    name or attribute bound to it anywhere in the sources, or a call given one (sys_path(host, SUDO))."""
    trees = {rel: ast.parse(text, rel) for rel, text in sources.items()}
    aliases = {
        target.id
        for tree in trees.values()
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and _names_sudo(node.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    }

    def is_sudo(node: ast.AST) -> bool:
        if isinstance(node, ast.Name):
            return node.id in aliases
        if isinstance(node, ast.Attribute):
            return node.attr in aliases
        if isinstance(node, ast.Call):
            return any(is_sudo(arg) for arg in node.args)
        return _names_sudo(node)

    return [
        f"{rel}:{node.lineno}"
        for rel, tree in trees.items()
        for node in ast.walk(tree)
        if isinstance(node, (ast.List, ast.Tuple)) and node.elts and is_sudo(node.elts[0])
    ]


class NoSudoInPythonTest(unittest.TestCase):
    """./setup is the only place sudo runs (DESIGN.md 2.3, 5.5 stage 0); no gameport module may build a sudo
    argv, so no CLI command started by a skill can run anything as root."""

    def test_no_module_builds_a_sudo_argv(self) -> None:
        self.assertEqual(sudo_argv_sites(package_sources()), [])

    def test_the_scan_finds_each_way_of_writing_it(self) -> None:
        caught = {
            "constant.py": 'argv = ["/usr/bin/sudo", "-n", "/usr/bin/true"]\n',
            "alias.py": 'ROOT = "/usr/bin/sudo"\nrun((ROOT, "-v"))\n',
            "imported.py": "from gameport.system import SUDO\nrun([SUDO, *flags, cmd])\n",
            "attribute.py": "from gameport import system\nrun([system.SUDO, cmd])\n",
            "test_root.py": 'run([sys_path(host, SUDO), cmd])\nrun([f"{S}/usr/bin/sudo", cmd])\n',
            "bare.py": 'run(["sudo", "softwareupdate"])\n',
        }
        sites = sudo_argv_sites({"system.py": 'SUDO = "/usr/bin/sudo"\n', **caught})
        self.assertEqual(
            sites,
            ["constant.py:1", "alias.py:2", "imported.py:2", "attribute.py:2", "test_root.py:1",
             "test_root.py:2", "bare.py:1"],
        )  # fmt: skip
        allowed = {
            "later.py": 'SUDO = "/usr/bin/sudo"\nrun([TRUE, SUDO])\n',
            "words.py": 'NOTE = ("pseudo", "sudoers")\n',
            "empty.py": "run([])\n",
        }
        self.assertEqual(sudo_argv_sites(allowed), [])


class UpgradeTest(SysrootCase):
    def test_host_record_and_upgrade(self) -> None:
        macos = {"version": "27.3", "build": "26C5035r", "beta": True}
        ok, missing = {"status": "ok"}, {"status": "fail", "evidence": ["failed: receipt"]}
        record = rosetta.host_record(macos, ok)
        self.assertEqual({k: record[k] for k in ("macos", "build", "beta", "rosetta")}, {
            "macos": "27.3", "build": "26C5035r", "beta": True, "rosetta": True,
        })  # fmt: skip
        self.assertRegex(record["checked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(rosetta.upgrade(None, macos, missing)["status"], "ok")
        self.assertEqual(rosetta.upgrade(record, macos, missing)["status"], "ok")
        later = {"version": "27.4", "build": "26E100"}
        self.assertIn("changed", rosetta.upgrade(record, later, ok))
        gone = rosetta.upgrade(record, later, missing)
        self.assertEqual((gone["status"], gone["name"]), ("fail", "NEEDS_ROSETTA_LICENSE"))
        self.assertIn("27.3 (26C5035r) to 27.4 (26E100)", gone["message"])
