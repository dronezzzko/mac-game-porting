#!/bin/sh
# Tier A verification (DESIGN.md §14.1-§14.2). With no argument, runs every group in order, stops at the
# first failing group and prints a summary; "tools/verify.sh GROUP ..." runs only the named groups.
set -eu
unset CDPATH

usage() {
  /bin/cat <<'EOF'
usage: tools/verify.sh [GROUP ...]

Groups, in order: tools lint unit stage0 skills docs scans testprogs
With no GROUP, runs every group and stops at the first one that fails.
A missing tool or check script is a failure, never a skip.
EOF
}

case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
repo=$(cd "$here/.." && pwd -P)
cd "$repo"

failures=0

pass() {
  printf '  ok    %s\n' "$*"
}

fail() {
  printf '  FAIL  %s\n' "$*"
  failures=$((failures + 1))
}

check() {
  check_label=$1
  shift
  if "$@"; then
    pass "$check_label"
  else
    fail "$check_label (exit $?)"
  fi
}

require() {
  if [ -f "$1" ]; then
    return 0
  fi
  fail "$1 missing"
  return 1
}

py() {
  /bin/sh "$repo/tools/py" "$@"
}

devtool() {
  /bin/sh "$repo/tools/fetch-dev-tools.sh" --path "$1"
}

group_tools() {
  check "pinned dev tools, sha256-checked into .tools/ (tools/fetch-dev-tools.sh)" /bin/sh tools/fetch-dev-tools.sh
}

lint_shell() {
  set --
  shell_list=$(py tools/scan_repo.py --list-shell) || {
    fail "listing the shell scripts (tools/scan_repo.py --list-shell)"
    return 0
  }
  while IFS= read -r f; do
    if [ -n "$f" ]; then
      set -- "$@" "$f"
    fi
  done <<EOF
$shell_list
EOF
  if [ $# -eq 0 ]; then
    fail "no shell scripts found"
    return 0
  fi
  syntax_failures=$failures
  for f in "$@"; do
    first=
    IFS= read -r first <"$f" || :
    case $first in
    '#!/bin/sh') ;;
    '#!'*) fail "$f must start with #!/bin/sh (POSIX sh only), not $first" ;;
    esac
    for shell in /bin/sh /bin/dash; do
      if ! "$shell" -n "$f"; then
        fail "$shell -n $f"
      fi
    done
  done
  if [ "$failures" -eq "$syntax_failures" ]; then
    pass "#!/bin/sh, /bin/sh -n and /bin/dash -n ($# scripts)"
  fi
  if sc=$(devtool shellcheck); then
    check "shellcheck -s sh ($# scripts)" "$sc" -s sh -x "$@"
  else
    fail "ShellCheck missing: run tools/fetch-dev-tools.sh"
  fi
  if sf=$(devtool shfmt); then
    check "shfmt -d -ln posix -i 2 ($# scripts)" "$sf" -d -ln posix -i 2 "$@"
  else
    fail "shfmt missing: run tools/fetch-dev-tools.sh"
  fi
}

lint_python() {
  if rf=$(devtool ruff); then
    check "ruff check" "$rf" check .
    check "ruff format --check" "$rf" format --check .
  else
    fail "ruff missing: run tools/fetch-dev-tools.sh"
  fi
  set --
  for d in src tools tests; do
    if [ -d "$d" ]; then
      set -- "$@" "$d"
    fi
  done
  check "compileall $* (tools/py)" py -X "pycache_prefix=$repo/build/pycache" -m compileall -q "$@"
}

group_lint() {
  lint_shell
  lint_python
}

group_unit() {
  require tools/run_unit.py || return 0
  check "unit tests (tools/run_unit.py)" py tools/run_unit.py
}

group_stage0() {
  require tests/stage0/run.sh || return 0
  check "stage-0 tests (tests/stage0/run.sh)" /bin/sh tests/stage0/run.sh
}

group_skills() {
  require tools/check_skills.py || return 0
  check "skills (tools/check_skills.py)" py tools/check_skills.py
}

group_docs() {
  if require tools/check_docs.py; then
    check "docs (tools/check_docs.py)" py tools/check_docs.py
  fi
  if require tools/check_facts.py; then
    check "facts (tools/check_facts.py)" py tools/check_facts.py
  fi
}

group_scans() {
  require tools/scan_repo.py || return 0
  check "scans (tools/scan_repo.py)" py tools/scan_repo.py
}

mingw() {
  mingw_out=build/testprogs/$1
  shift
  check "$mingw_out (llvm-mingw)" "$cc" -O2 -Wall -Wextra -Werror -o "$mingw_out" "$@"
}

build_launcher() {
  dev=$(/usr/bin/xcode-select -p 2>/dev/null) || dev=
  if [ -z "$dev" ]; then
    fail "the Command Line Tools are missing (xcode-select -p failed), so the launcher cannot be built"
    return 0
  fi
  clang=$dev/usr/bin/clang
  if [ ! -x "$clang" ]; then
    clang=$(/usr/bin/xcrun --find clang 2>/dev/null) || clang=
  fi
  sdk=$(/usr/bin/xcrun --sdk macosx --show-sdk-path 2>/dev/null) || sdk=
  if [ -z "$clang" ] || [ -z "$sdk" ]; then
    fail "no clang or macOS SDK under $dev"
    return 0
  fi
  /bin/mkdir -p build/launcher
  built=0
  for src in launcher/*.c; do
    if [ -f "$src" ]; then
      built=$((built + 1))
      out=build/launcher/${src##*/}
      out=${out%.c}
      check "$out (CLT clang)" "$clang" -O2 -Wall -Wextra -Werror -mmacosx-version-min=15.0 -arch arm64 \
        -isysroot "$sdk" -framework CoreFoundation -o "$out" "$src"
    fi
  done
  if [ "$built" -eq 0 ]; then
    fail "no C source in launcher/"
  fi
}

group_testprogs() {
  if cc=$(devtool llvm-mingw); then
    /bin/mkdir -p build/testprogs
    mingw gp-d3d11-smoke.exe testprogs/d3d11_smoke.c testprogs/common.c -ld3d11 -ldxgi
    mingw gp-d3d12-smoke.exe testprogs/d3d12_smoke.c testprogs/common.c -ld3d12 -ldxgi
    mingw gp-mf-smoke.exe testprogs/mf_smoke.c -lmfplat -lmfuuid -lole32
    mingw gp-winlist.exe testprogs/winlist.c
  else
    fail "llvm-mingw missing: run tools/fetch-dev-tools.sh"
  fi
  build_launcher
}

run_group() {
  case $1 in
  tools) group_tools ;;
  lint) group_lint ;;
  unit) group_unit ;;
  stage0) group_stage0 ;;
  skills) group_skills ;;
  docs) group_docs ;;
  scans) group_scans ;;
  testprogs) group_testprogs ;;
  esac
}

known_group() {
  case $1 in
  tools | lint | unit | stage0 | skills | docs | scans | testprogs) return 0 ;;
  esac
  return 1
}

case ${1-} in
-h | --help)
  usage
  exit 0
  ;;
esac
[ $# -gt 0 ] || set -- tools lint unit stage0 skills docs scans testprogs
for group in "$@"; do
  if ! known_group "$group"; then
    echo "verify: unknown group: $group" >&2
    usage >&2
    exit 2
  fi
done

status=0
summary=
for group in "$@"; do
  if [ "$status" -ne 0 ]; then
    summary="$summary
  $group: not run"
    continue
  fi
  printf '== %s\n' "$group"
  failures=0
  run_group "$group" || failures=$((failures + 1))
  if [ "$failures" -eq 0 ]; then
    summary="$summary
  $group: PASS"
  else
    summary="$summary
  $group: FAIL ($failures)"
    status=1
  fi
done
printf '\nverify summary:%s\n' "$summary"
exit "$status"
