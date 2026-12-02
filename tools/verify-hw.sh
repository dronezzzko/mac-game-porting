#!/bin/sh
# Tier B hardware checks (DESIGN.md §14.1, SPEC R-VER-04): local only, run by the main session on the Mac,
# never in CI. It builds the test programs, runs `bin/gameport selftest all --negative-control --json`, then,
# with GPTK imported, the D3DMetal proofs of every GPTK engine (`--require-d3dmetal`), and, when
# GAMEPORT_E2E_PATH is set in the environment or in the untracked local.mk, an end-to-end port of that folder
# that compares the source's tree hash before and after. Outputs go to build/verify-hw/<UTC>/ (git-ignored).
# Prints a summary; exits 1 on any failure, 2 on a usage error.
set -eu
unset CDPATH

usage() {
  /bin/cat <<'EOF'
usage: tools/verify-hw.sh

Tier B, on this Mac only: test programs, selftest with the negative control, the D3DMetal proofs of every
imported GPTK build, and optionally an end-to-end port of GAMEPORT_E2E_PATH (environment or local.mk).
EOF
}

case ${1-} in
-h | --help)
  usage
  exit 0
  ;;
esac
if [ $# -gt 0 ]; then
  usage >&2
  exit 2
fi

case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
repo=$(cd "$here/.." && pwd -P)
cd "$repo"

gp=$repo/bin/gameport
stamp=$(/bin/date -u +%Y%m%dT%H%M%SZ)
out=build/verify-hw/$stamp
/bin/mkdir -p "$out"

failures=0
summary=

note() {
  summary="$summary
  $1"
}

pass() {
  printf '  ok    %s\n' "$1"
  note "ok    $1"
}

fail() {
  printf '  FAIL  %s\n' "$1"
  note "FAIL  $1"
  failures=$((failures + 1))
}

skip() {
  printf '  skip  %s\n' "$1"
  note "skip  $1"
}

py() {
  /bin/sh "$repo/tools/py" "$@"
}

ENGINES_PY='import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8")).get("data") or {}
for build in data.get("gptk") or []:
    for item in build.get("engines") or []:
        print(item["id"])'

GAME_ID_PY='import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8")).get("data") or {}
game = data.get("game")
found = data.get("id") or data.get("game_id") or (game.get("id") if isinstance(game, dict) else game)
print(found or "")'

TREE_HASH_PY='import hashlib, os, stat, sys
top, digest = sys.argv[1], hashlib.sha256()
for dirpath, dirnames, filenames in os.walk(top):
    dirnames.sort()
    for name in sorted(dirnames + filenames):
        path = os.path.join(dirpath, name)
        st = os.lstat(path)
        rel = os.path.relpath(path, top).encode("utf-8", "surrogateescape")
        digest.update(rel + b"\0" + str(stat.S_IMODE(st.st_mode)).encode() + b"\0")
        if stat.S_ISLNK(st.st_mode):
            digest.update(b"link\0" + os.fsencode(os.readlink(path)))
        elif stat.S_ISREG(st.st_mode):
            with open(path, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
print(digest.hexdigest())'

e2e_path() {
  found=${GAMEPORT_E2E_PATH-}
  if [ -z "$found" ] && [ -f local.mk ]; then
    found=$(/usr/bin/sed -n \
      's/^[[:space:]]*\(export[[:space:]][[:space:]]*\)\{0,1\}GAMEPORT_E2E_PATH[[:space:]]*[:?]\{0,1\}=[[:space:]]*//p' \
      local.mk | /usr/bin/tail -n 1)
  fi
  printf '%s' "$found" | /usr/bin/sed 's/[[:space:]]*$//'
}

echo "== test programs"
if /bin/sh tools/build-testprogs.sh >"$out/build-testprogs.txt" 2>&1; then
  pass "test programs built with llvm-mingw (tools/build-testprogs.sh)"
else
  fail "test programs did not build (exit $?): $out/build-testprogs.txt"
fi

echo "== selftest"
if "$gp" --json selftest all --negative-control >"$out/selftest.json" 2>"$out/selftest.err" </dev/null; then
  pass "selftest all --negative-control on the default engine"
else
  fail "selftest all --negative-control (exit $?): $out/selftest.json"
fi

echo "== D3DMetal proofs"
if "$gp" --json gptk list >"$out/gptk-list.json" 2>"$out/gptk-list.err" </dev/null; then
  if py -c "$ENGINES_PY" "$out/gptk-list.json" >"$out/engines.txt" 2>"$out/engines.err"; then
    if [ ! -s "$out/engines.txt" ]; then
      skip "no GPTK build is imported, so there is no D3DMetal proof to run"
    fi
    while IFS= read -r eid; do
      [ -n "$eid" ] || continue
      report=$out/proof-$eid.json
      if "$gp" --json selftest all --engine "$eid" --require-d3dmetal --negative-control \
        >"$report" 2>"$report.err" </dev/null; then
        pass "D3DMetal proven on $eid (two signals, negative control)"
      else
        fail "D3DMetal proof on $eid (exit $?): $report"
      fi
    done <"$out/engines.txt"
  else
    fail "gptk list printed no engine list that could be read: $out/engines.err"
  fi
else
  fail "gptk list (exit $?): $out/gptk-list.json"
fi

echo "== end-to-end port"
e2e=$(e2e_path)
if [ -z "$e2e" ]; then
  skip "GAMEPORT_E2E_PATH is not set (environment or local.mk)"
elif [ ! -d "$e2e" ]; then
  fail "GAMEPORT_E2E_PATH is not a folder"
elif ! before=$(py -c "$TREE_HASH_PY" "$e2e" 2>"$out/tree-before.err"); then
  fail "could not hash the source folder before the port, so it was not ported: $out/tree-before.err"
else
  if "$gp" --json port --yes --no-launch -- "$e2e" >"$out/port.json" 2>"$out/port.err" </dev/null; then
    pass "port --yes --no-launch"
    game=$(py -c "$GAME_ID_PY" "$out/port.json" 2>"$out/port-id.err") || game=
    if [ -z "$game" ]; then
      fail "port reported no game id: $out/port.json"
    else
      if "$gp" --json game launch "$game" --test >"$out/launch.json" 2>"$out/launch.err" </dev/null; then
        rc=0
      else
        rc=$?
      fi
      case $rc in
      0 | 23) pass "game launch $game --test (exit $rc; 23 leaves the main menu to a person)" ;;
      *) fail "game launch $game --test (exit $rc): $out/launch.json" ;;
      esac
      if [ "$rc" -eq 0 ] || [ "$rc" -eq 23 ]; then
        if "$gp" --json game screenshot "$game" >"$out/screenshot.json" 2>"$out/screenshot.err" </dev/null; then
          pass "game screenshot $game (the path is in $out/screenshot.json)"
        else
          rc=$?
          if [ "$rc" -eq 17 ]; then
            skip "game screenshot $game: Screen Recording is not granted to this terminal app (exit 17)"
          else
            fail "game screenshot $game (exit $rc): $out/screenshot.json"
          fi
        fi
      fi
      "$gp" --json game stop "$game" >"$out/stop.json" 2>"$out/stop.err" </dev/null || :
    fi
  else
    fail "port (exit $?): $out/port.json"
  fi
  if ! after=$(py -c "$TREE_HASH_PY" "$e2e" 2>"$out/tree-after.err"); then
    fail "could not hash the source folder after the port: $out/tree-after.err"
  elif [ "$before" = "$after" ]; then
    pass "the source folder's tree hash is unchanged"
  else
    fail "the source folder changed during the port (tree hash $before, then $after)"
  fi
fi

printf '\nverify-hw summary (outputs in %s):%s\n' "$out" "$summary"
if [ "$failures" -ne 0 ]; then
  exit 1
fi
