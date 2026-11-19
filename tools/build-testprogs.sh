#!/bin/sh
# Developer build of the Windows test programs (DESIGN.md §14.5): the pinned llvm-mingw from .tools/
# (tools/fetch-dev-tools.sh, sha256-checked), called by absolute path with -O2 -Wall -Wextra -Werror, on
# the same sources and libraries as tools/verify.sh and src/gameport/helpers_build.py.
# Usage: tools/build-testprogs.sh [OUTDIR]   (default: build/testprogs). No binary is ever committed.
set -eu
unset CDPATH

case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
repo=$(cd "$here/.." && pwd -P)
cd "$repo"

case ${1-} in
-h | --help)
  echo "usage: tools/build-testprogs.sh [OUTDIR]   (default: build/testprogs)"
  exit 0
  ;;
-*)
  echo "usage: tools/build-testprogs.sh [OUTDIR]" >&2
  exit 2
  ;;
esac
if [ $# -gt 1 ]; then
  echo "usage: tools/build-testprogs.sh [OUTDIR]" >&2
  exit 2
fi
out=${1:-build/testprogs}

if ! cc=$(/bin/sh tools/fetch-dev-tools.sh --path llvm-mingw); then
  echo "build-testprogs: llvm-mingw is missing or unverified: run tools/fetch-dev-tools.sh llvm-mingw" >&2
  exit 3
fi
/bin/mkdir -p "$out"

status=0
build() {
  target=$out/$1
  shift
  if "$cc" -O2 -Wall -Wextra -Werror -o "$target" "$@"; then
    printf '  ok    %s\n' "$target"
  else
    printf '  FAIL  %s\n' "$target"
    status=1
  fi
}

build gp-d3d11-smoke.exe testprogs/d3d11_smoke.c testprogs/common.c -ld3d11 -ldxgi
build gp-d3d12-smoke.exe testprogs/d3d12_smoke.c testprogs/common.c -ld3d12 -ldxgi
build gp-mf-smoke.exe testprogs/mf_smoke.c -lmfplat -lmfuuid -lole32
build gp-winlist.exe testprogs/winlist.c
exit "$status"
