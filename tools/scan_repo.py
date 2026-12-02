"""Repository scans (DESIGN.md §14.2 "scans").

Checks git-tracked files plus untracked files that git does not ignore. Prints every finding as path:line and
exits 1 when there is any. Run with --list-rules for the rules and their allowlists.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
GIT = "/usr/bin/git"
SHELLS = ("sh", "dash", "bash", "zsh", "ksh")
CLI = "src/gameport/cli.py"
EXIT_CODES = "data/exit-codes.json"
TOOL_TESTS = ("tests/unit/test_tools.py",)

MARKER_WORDS = ("TODO", "FIXME", "XXX", "HACK", "TBD", "NotImplementedError")  # scan-allow: pattern list
MARKER_WORDS_ANY_CASE = ("stub", "placeholder")  # scan-allow: pattern list
MARKER_ALLOWED_TEXT = re.compile(r"\bCW HACK \d+")  # scan-allow: pattern list
MARKER_PRAGMA = ("tools/scan_repo.py", "# scan-allow: pattern list")
RESEARCH_RECORD = ("DESIGN.md", "spike-notes.md", "topics/", "design-drafts/")
MARKER_EXEMPT = ("tests/", *("docs/research/" + name for name in RESEARCH_RECORD))
UNIMPLEMENTED_EXC = MARKER_WORDS[-1]
_UPPER, _ANY_CASE = "|".join(MARKER_WORDS), "|".join(MARKER_WORDS_ANY_CASE)
MARKER_RE = re.compile(rf"(?<![A-Za-z0-9])(?:{_UPPER})(?![A-Za-z0-9])|(?<![A-Za-z])(?i:{_ANY_CASE})")

BINARY_NAME = re.compile(
    r"(?i)(?:^|/)(?:D3DMetal|libd3dshared|nvngx)[^/]*(?:/|$)|\.(?:dylib|exe|dll|dmg)$|\.so(?:\.\d+)*$"
)
MACHO = (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba")
MAGIC = ((b"MZ", "PE"), (b"\x7fELF", "ELF"), (b"PK\x03\x04", "zip"), (b"PK\x05\x06", "zip"))
MAGIC += ((b"koly", "UDIF"), (b"\x1f\x8b", "gzip"), (b"\xfd7zXZ\x00", "xz"), *((m, "Mach-O") for m in MACHO))
SECRETS = (
    ("private key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abp]-[A-Za-z0-9-]{10,}")),
    ("password assignment", re.compile(r"(?i)\bpassword\s*=\s*[\"']?[^\s\"'`$]{4,}")),
)
PERSONAL = (
    ("home folder path", re.compile(r"(?<![\w.~-])/Users/(?!Shared/)[A-Za-z0-9._-]+/")),
    ("home folder path", re.compile(r"(?<![\w.~-])/home/[A-Za-z0-9._-]+/")),
    (
        "per-user temporary folder",
        re.compile(r"(?:/private)?/var/folders/[A-Za-z0-9_+-]{2}/[A-Za-z0-9_+-]{20,}/"),
    ),
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EMAIL_ALLOWED = re.compile(
    r"(?i)(?:no-?reply@.+|.+@users\.noreply\.github\.com|.+@example\.(?:com|org|net)"
    r"|wine-bugs@list\.winehq\.org)$"
)
EXIT_CALL_SUFFIXES = ("Error", "Exit", "exit", "fail", "die")
SH_EXIT = re.compile(r"\b(?:exit|die|fail|abort)\s+[\"']?\$?\{?([A-Za-z_]\w*|\d+)")
TEST_KEYWORD = r"(?:\b(?:rc|code|exit|exit_code|exitcode|returncode|status)\b|\bexpect\w*|==|-eq)\W{0,4}"

RULES = """\
marker         {upper} (case-sensitive) and {any_case} (any case), in non-test code
               and docs. Not checked: tests/ and the research record: {exempt}.
               Allowed: lines of {pragma_file} that end with '{pragma}', and CodeWeavers
               patch identifiers ('CW', the uppercase word, a number).
unimplemented  non-test Python functions whose body is only pass, ..., a docstring or raise {unimplemented}
dispatch       gameport.cli imports and build_parser() works; in its table (DISPATCH or dispatch_table())
               every target is a named function, every subcommand has an entry (or one for a prefix of
               it), and every key is a subcommand
exit-codes     every code in {exit_codes} except 0 is raised: in src/ inside raise, return or a call
               to a function named *Error, *Exit, exit, fail or die; in setup or bin/ after exit, die, fail
               or abort (the number, or a variable whose name ends in the code's name). Every code is named
               in a test under tests/, or its number follows rc, code, exit, status, expect*, == or -eq.
binary         Mach-O, PE, ELF, zip, gzip, xz or UDIF content, NUL bytes, or names like D3DMetal*, nvngx*,
               libd3dshared*, *.dylib, *.exe, *.dll, *.so, *.dmg; no exceptions
secret         private-key headers, GitHub, AWS and Slack tokens, a literal password value, .env files
personal       /Users/<name>/ (not /Users/Shared/), /home/<name>/, per-user temporary folders
               (/private/var/folders/<xx>/<random id>/), e-mail addresses (not noreply, example.com/.org/.net
               or wine-bugs@list.winehq.org), and the local $HOME and $USER ($USER is not checked on GitHub
               Actions, where it is the runner account)"""


class Finding(NamedTuple):
    path: str
    line: int
    rule: str
    message: str

    def __str__(self) -> str:
        where = f"{self.path}:{self.line}" if self.line else self.path
        return f"{where}: [{self.rule}] {self.message}"


def list_files(root: Path) -> list[str]:
    """Git-tracked plus untracked-but-not-ignored files; without git, a walk that honours the top-level
    .gitignore and folders whose own .gitignore is '*'."""
    if (root / ".git").exists() and os.access(GIT, os.X_OK):
        cmd = [GIT, "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        if proc.returncode == 0:
            names = {name for name in os.fsdecode(proc.stdout).split("\0") if name}
            return sorted(n for n in names if os.path.lexists(root / n) and not (root / n).is_dir())
    patterns = _ignore_patterns(root / ".gitignore")
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        base = os.path.relpath(dirpath, root).replace(os.sep, "/")
        prefix = "" if base == "." else base + "/"
        dirnames[:] = sorted(d for d in dirnames if _keep_dir(Path(dirpath, d), prefix + d, patterns))
        found.extend(prefix + f for f in filenames if not _ignored(prefix + f, False, patterns))
    return sorted(found)


def _keep_dir(path: Path, rel: str, patterns: list[str]) -> bool:
    if path.name == ".git" or _ignored(rel, True, patterns):
        return False
    return _ignore_patterns(path / ".gitignore") != ["*"]


def _ignore_patterns(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [s.strip() for s in lines if s.strip() and not s.startswith(("#", "!"))]


def _ignored(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern.endswith("/") and not is_dir:
            continue
        pat = pattern.rstrip("/")
        target = rel if "/" in pat else rel.rsplit("/", 1)[-1]
        if fnmatch.fnmatchcase(target, pat.lstrip("/")):
            return True
    return False


def shell_files(root: Path, files: list[str]) -> list[str]:
    """Files named *.sh, or whose #! line runs a Bourne-family shell."""
    found = []
    for rel in files:
        try:
            with open(root / rel, "rb") as handle:
                first = handle.readline(256).decode("utf-8", "replace")
        except OSError:
            continue
        words = first[2:].split() if first.startswith("#!") else []
        words = words[1:] if words[:1] == ["/usr/bin/env"] else words
        if rel.endswith(".sh") or (words and os.path.basename(words[0]) in SHELLS):
            found.append(rel)
    return found


def word_pattern(word: str) -> str:
    return rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])"


def identity_patterns() -> list[tuple[str, re.Pattern[str]]]:
    patterns = []
    home = os.environ.get("HOME", "").rstrip("/")
    if home:
        patterns.append(("the local home folder", re.compile(re.escape(home) + r"(?![\w.-])")))
    user = os.environ.get("USER", "")
    if len(user) > 1 and os.environ.get("GITHUB_ACTIONS") != "true":
        patterns.append(("the local user name", re.compile(word_pattern(user), re.IGNORECASE)))
    return patterns


def rule_binary(rel: str, data: bytes | None) -> list[Finding]:
    found = []
    if BINARY_NAME.search(rel):
        found.append(Finding(rel, 0, "binary", "a binary-library, executable or disk-image name"))
    if data is not None:
        kind = next((label for magic, label in MAGIC if data.startswith(magic)), "")
        kind = kind or ("UDIF" if data[-512:-508] == b"koly" else "")
        if kind or b"\0" in data:
            found.append(Finding(rel, 0, "binary", f"{kind} content" if kind else "contains NUL bytes"))
    return found


def rule_lines(rel: str, text: str, identity: list[tuple[str, re.Pattern[str]]]) -> list[Finding]:
    found = []
    markers = not rel.startswith(MARKER_EXEMPT)
    pragma = rel == MARKER_PRAGMA[0]
    for no, line in enumerate(text.splitlines(), 1):
        if markers and not (pragma and line.rstrip().endswith(MARKER_PRAGMA[1])):
            hit = MARKER_RE.search(MARKER_ALLOWED_TEXT.sub("", line))
            if hit:
                found.append(Finding(rel, no, "marker", f"leftover marker {hit.group(0)!r}"))
        found.extend(Finding(rel, no, "secret", label) for label, rx in SECRETS if rx.search(line))
        for label, rx in (*PERSONAL, *identity):
            hit = rx.search(line)
            if hit:
                found.append(Finding(rel, no, "personal", f"{label} {hit.group(0)!r}"))
        for hit in EMAIL.finditer(line):
            if not EMAIL_ALLOWED.match(hit.group(0)):
                found.append(Finding(rel, no, "personal", f"e-mail address {hit.group(0)!r}"))
    return found


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


def _is_noop(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.Pass):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return stmt.value.value is Ellipsis or isinstance(stmt.value.value, str)
    if isinstance(stmt, ast.Raise) and stmt.exc is not None:
        return _name(stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc) == UNIMPLEMENTED_EXC
    return False


def rule_unimplemented(rel: str, tree: ast.AST) -> list[Finding]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not all(map(_is_noop, node.body)):
            continue
        if not any(_name(d) == "overload" for d in node.decorator_list):
            why = f"{node.name}() has no body: only pass, ..., a docstring or raise {UNIMPLEMENTED_EXC}"
            found.append(Finding(rel, node.lineno, "unimplemented", why))
    return found


PROBE = r"""
import argparse, functools, importlib, inspect, json, re, sys
sys.path.insert(0, sys.argv[1])

def problem(target):
    try:
        fn = target
        if isinstance(target, str):
            mod, _, attr = target.partition(":") if ":" in target else target.rpartition(".")
            fn = importlib.import_module(mod if mod.split(".")[0] == "gameport" else "gameport." + mod)
            for part in attr.split("."):
                fn = getattr(fn, part)
    except Exception as exc:
        return "does not resolve (%s)" % exc
    while isinstance(fn, functools.partial):
        fn = fn.func
    fn = getattr(fn, "__func__", fn)
    fn = inspect.unwrap(fn) if callable(fn) else fn
    if not inspect.isfunction(fn):
        return "is not a function: %r" % (target,)
    return "is a lambda, not a named function" if fn.__name__ == "<lambda>" else ""

def leaves(parser, path, out):
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs:
        out.append(path)
    seen = set()
    for act in subs:
        for name, sub in act.choices.items():
            if id(sub) not in seen:
                seen.add(id(sub))
                leaves(sub, path + [name], out)

res = {"error": "", "entries": [], "leaves": []}
try:
    cli = importlib.import_module("gameport.cli")
    leaves(cli.build_parser(), [], res["leaves"])
    table = cli.DISPATCH if hasattr(cli, "DISPATCH") else cli.dispatch_table()
    for key, target in table.items():
        words = list(key) if isinstance(key, tuple) else re.split(r"[\s.:/]+", str(key).strip())
        res["entries"].append([words, problem(target)])
except Exception as exc:
    res["error"] = "%s: %s" % (type(exc).__name__, exc)
print(json.dumps(res))
"""


def rule_dispatch(root: Path) -> list[Finding]:
    def finding(message: str) -> Finding:
        return Finding(CLI, 0, "dispatch", message)

    if not (root / CLI).is_file():
        return [finding("missing: gameport.cli and its dispatch table are not written yet")]
    cmd = [sys.executable, "-I", "-B", "-c", PROBE, str(root / "src")]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    try:
        res = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return [finding(f"cannot inspect gameport.cli (exit {proc.returncode}): {proc.stderr[-300:]}")]
    if res["error"]:
        return [finding(f"gameport.cli, build_parser() or its dispatch table failed: {res['error']}")]
    entries = [(tuple(words), why) for words, why in res["entries"]]
    leaves = [tuple(path) for path in res["leaves"]]
    prefixes = {leaf[:n] for leaf in leaves for n in range(1, len(leaf) + 1)}
    found = [finding(f"the dispatch target of '{' '.join(key)}' {why}") for key, why in entries if why]
    found += [
        finding(f"dispatch key '{' '.join(key)}' is not a subcommand")
        for key, _ in entries
        if key not in prefixes
    ]
    for leaf in leaves:
        if not any(leaf[: len(key)] == key for key, _ in entries):
            found.append(finding(f"subcommand '{' '.join(leaf)}' has no dispatch entry"))
    return found


def load_codes(data: object) -> list[tuple[int, str]]:
    """(code, name) pairs: a list of {code, name} objects, optionally under "codes", or a name-to-code map."""
    if isinstance(data, dict) and "codes" in data:
        data = data["codes"]
    pairs: list[tuple[int, str]] = []
    for item in data if isinstance(data, list) else (data.items() if isinstance(data, dict) else ()):
        if isinstance(item, dict) and type(item.get("code")) is int and isinstance(item.get("name"), str):
            pairs.append((item["code"], item["name"]))
        elif isinstance(item, tuple) and type(item[1]) is int:
            pairs.append((item[1], str(item[0])))
        else:
            raise ValueError(f"every entry needs an integer code and a name, not {item!r}"[:200])
    if not pairs:
        raise ValueError("no exit codes found")
    return pairs


def _camel(name: str) -> str:
    """A CamelCase class name as it would match a code name: NeedsPathError -> ~needspath."""
    return "~" + re.sub(r"error$", "", name.replace("_", "").lower())


def _collect(node: ast.AST, names: set[str], nums: set[int], ints: bool) -> None:
    for sub in ast.walk(node):
        ident = _name(sub)
        if ident.isupper():
            names.add(ident)
        elif ident[:1].isupper():
            names.add(_camel(ident))
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            names.add(sub.value)
        elif ints and isinstance(sub, ast.Constant) and type(sub.value) is int:
            nums.add(sub.value)


def raise_sites(root: Path, files: list[str]) -> tuple[set[str], set[str], set[int]]:
    """Python names (CamelCase ones as _camel()), shell variables and numbers used where codes are raised."""
    py_names: set[str] = set()
    sh_names: set[str] = set()
    nums: set[int] = set()
    for rel in files:
        if rel.startswith("src/") and rel.endswith(".py"):
            try:
                tree = ast.parse(read_text(root / rel))
            except (SyntaxError, ValueError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Raise) and node.exc is not None:
                    _collect(node.exc, py_names, nums, True)
                elif isinstance(node, ast.Return) and node.value is not None:
                    _collect(node.value, py_names, nums, False)
                elif isinstance(node, ast.Call) and _name(node.func).endswith(EXIT_CALL_SUFFIXES):
                    for arg in [*node.args, *(k.value for k in node.keywords)]:
                        _collect(arg, py_names, nums, True)
        elif rel == "setup" or rel.startswith("bin/"):
            for token in SH_EXIT.findall(read_text(root / rel)):
                if token.isdigit():
                    nums.add(int(token))
                else:
                    sh_names.add(token)
    return py_names, sh_names, nums


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _is_test_code(root: Path, rel: str) -> bool:
    if not rel.startswith("tests/") or rel in TOOL_TESTS:
        return False
    return rel.endswith(".py") or bool(shell_files(root, [rel]))


def rule_exit_codes(root: Path, files: list[str]) -> list[Finding]:
    text = read_text(root / EXIT_CODES)
    if not text:
        return [Finding(EXIT_CODES, 0, "exit-codes", "missing: the exit-code table is not written yet")]
    try:
        codes = load_codes(json.loads(text))
    except ValueError as exc:
        return [Finding(EXIT_CODES, 0, "exit-codes", f"unreadable: {exc}")]
    py_names, sh_names, nums = raise_sites(root, files)
    tests = "\n".join(read_text(root / rel) for rel in files if _is_test_code(root, rel))
    lines = text.splitlines()
    found = []
    for code, name in codes:
        line = next((no for no, s in enumerate(lines, 1) if f'"{name}"' in s), 0)
        shell = any(t == name or t.endswith("_" + name) for t in sh_names)
        if code and name not in py_names and _camel(name) not in py_names and code not in nums and not shell:
            found.append(
                Finding(EXIT_CODES, line, "exit-codes", f"{code} {name} is never raised in src/ or setup")
            )
        if not re.search(word_pattern(name), tests) and not re.search(
            TEST_KEYWORD + rf"{code}(?![\d.])", tests
        ):
            found.append(
                Finding(EXIT_CODES, line, "exit-codes", f"{code} {name} is not referenced by any test")
            )
    return found


def scan(root: Path, files: list[str]) -> list[Finding]:
    found: list[Finding] = []
    identity = identity_patterns()
    for rel in files:
        path = root / rel
        if path.name == ".env" or path.name.startswith(".env."):
            found.append(
                Finding(rel, 0, "secret", "an environment file (.env) must not be in the repository")
            )
        try:
            data = None if path.is_symlink() else path.read_bytes()
        except OSError as exc:
            found.append(Finding(rel, 0, "read", str(exc)))
            continue
        binary = rule_binary(rel, data)
        found.extend(binary)
        if data is None or binary:
            continue
        text = data.decode("utf-8", "replace")
        found.extend(rule_lines(rel, text, identity))
        if rel.endswith(".py") and not rel.startswith("tests/"):
            try:
                found.extend(rule_unimplemented(rel, ast.parse(text, filename=rel)))
            except SyntaxError as exc:
                found.append(Finding(rel, exc.lineno or 0, "syntax", f"cannot parse: {exc.msg}"))
    found.extend(rule_dispatch(root))
    found.extend(rule_exit_codes(root, files))
    return sorted(set(found))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="repository to scan (default: this checkout)")
    parser.add_argument("--list-rules", action="store_true", help="print the rules and their allowlists")
    parser.add_argument("--list-shell", action="store_true", help="print the repository's shell scripts")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.list_rules:
        exempt, pragma = ", ".join(MARKER_EXEMPT[1:]), MARKER_PRAGMA
        print(
            RULES.format(
                upper=", ".join(MARKER_WORDS),
                any_case=", ".join(MARKER_WORDS_ANY_CASE),
                exempt=exempt,
                pragma_file=pragma[0],
                pragma=pragma[1],
                unimplemented=UNIMPLEMENTED_EXC,
                exit_codes=EXIT_CODES,
            )
        )
        return 0
    files = list_files(root)
    if args.list_shell:
        print("\n".join(shell_files(root, files)))
        return 0
    findings = scan(root, files)
    for finding in findings:
        print(finding)
    print(f"scan_repo: {len(files)} files, {len(findings)} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
