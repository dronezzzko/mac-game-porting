#!/bin/sh
# Fetches the pinned developer tools into .tools/, checking each download's sha256 before it is extracted.
# Pins: docs/research/topics/devtools.md (devtools-02 to devtools-09, devtools-16) and DESIGN.md §3.1.
set -eu
unset CDPATH

usage() {
  /bin/cat <<'EOF'
usage: tools/fetch-dev-tools.sh [--check] [NAME ...]
       tools/fetch-dev-tools.sh --path NAME

Downloads the pinned ShellCheck, shfmt, ruff and llvm-mingw into .tools/ and checks each download's
sha256 before extracting it. A tool that is already present and verified is skipped. NAME is one of
shellcheck, shfmt, ruff or llvm-mingw (default: all four).

  --check      download nothing; exit 3 if a named tool is missing or unverified
  --path NAME  print the verified executable of NAME; exit 3 if it is missing
EOF
}

die() {
  die_code=$1
  shift
  printf 'fetch-dev-tools: %s\n' "$*" >&2
  exit "$die_code"
}

say() {
  printf 'fetch-dev-tools: %s\n' "$*"
}

case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
repo=$(cd "$here/.." && pwd -P)
tools=$repo/.tools

platform=$(/usr/bin/uname -s)-$(/usr/bin/uname -m)
case $platform in
Darwin-arm64) platform=darwin-arm64 ;;
Linux-x86_64) platform=linux-x86_64 ;;
*) die 40 "unsupported platform $platform (macOS on arm64 or Linux on x86_64 only)" ;;
esac

pin() {
  kind=tar
  case $1 in
  shellcheck)
    label=shellcheck-v0.11.0 dl=shellcheck-v0.11.0/shellcheck.tar.xz inst=shellcheck-v0.11.0
    top=shellcheck-v0.11.0 exe=shellcheck
    case $platform in
    darwin-arm64)
      url=https://github.com/koalaman/shellcheck/releases/download/v0.11.0/shellcheck-v0.11.0.darwin.aarch64.tar.xz
      sha=56affdd8de5527894dca6dc3d7e0a99a873b0f004d7aabc30ae407d3f48b0a79
      ;;
    linux-x86_64)
      url=https://github.com/koalaman/shellcheck/releases/download/v0.11.0/shellcheck-v0.11.0.linux.x86_64.tar.xz
      sha=8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198
      ;;
    esac
    ;;
  shfmt)
    kind=bin label=shfmt-v3.14.1 dl=shfmt-v3.14.1/shfmt inst=shfmt-v3.14.1 top='' exe=shfmt
    case $platform in
    darwin-arm64)
      url=https://github.com/mvdan/sh/releases/download/v3.14.1/shfmt_v3.14.1_darwin_arm64
      sha=b7c872db63553ccffc7253aba3ed7d4885a27d83f1ba567b1138c6315a5847e5
      ;;
    linux-x86_64)
      url=https://github.com/mvdan/sh/releases/download/v3.14.1/shfmt_v3.14.1_linux_amd64
      sha=76e77641faa025814b77f153b29796b8e6fa2fca03e0c76a691608b86c7ea7bf
      ;;
    esac
    ;;
  ruff)
    label=ruff-0.17.5 dl=ruff-0.17.5/ruff.tar.gz inst=ruff-0.17.5 exe=ruff
    case $platform in
    darwin-arm64)
      top=ruff-aarch64-apple-darwin
      url=https://github.com/astral-sh/ruff/releases/download/0.17.5/ruff-aarch64-apple-darwin.tar.gz
      sha=4ffadabec5c5fee1ddb2eecac0787ffe6fa18c665b73da9258b84211f40c5829
      ;;
    linux-x86_64)
      top=ruff-x86_64-unknown-linux-musl
      url=https://github.com/astral-sh/ruff/releases/download/0.17.5/ruff-x86_64-unknown-linux-musl.tar.gz
      sha=dc94b7e225b8910fb6f55298ada32d00e356dbd195a5ffb647847f388cb54f84
      ;;
    esac
    ;;
  llvm-mingw)
    label=llvm-mingw-20261104 dl=llvm-mingw-20261104/llvm-mingw.tar.xz exe=bin/x86_64-w64-mingw32-clang
    case $platform in
    darwin-arm64)
      top=llvm-mingw-20261104-ucrt-macos-universal
      url=https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz
      sha=66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c
      ;;
    linux-x86_64)
      top=llvm-mingw-20261104-ucrt-ubuntu-22.04-x86_64
      url=https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-ubuntu-22.04-x86_64.tar.xz
      sha=919380403de87dca3c581c2053230cd298af5e891286628ba0613b7fed370926
      ;;
    esac
    inst=$top
    ;;
  *) return 1 ;;
  esac
  dest=$tools/$inst stamp=$tools/$inst.verified archive=$tools/dl/$dl
}

verified() {
  if [ ! -f "$stamp" ] || [ ! -x "$dest/$exe" ]; then
    return 1
  fi
  IFS= read -r recorded <"$stamp" || return 1
  [ "$recorded" = "$sha" ]
}

sha_ok() {
  got=
  [ -f "$1" ] || return 1
  got=$(/usr/bin/shasum -a 256 "$1") || return 1
  got=${got%% *}
  [ "$got" = "$sha" ]
}

download() {
  part=$archive.part
  /bin/mkdir -p "${archive%/*}"
  /bin/rm -f "$part"
  say "$label: downloading $url"
  if ! /usr/bin/curl -fL --proto '=https' --tlsv1.2 --retry 5 --retry-delay 5 --connect-timeout 20 \
    --speed-limit 1024 --speed-time 60 -o "$part" "$url"; then
    /bin/rm -f "$part"
    die 50 "$label: download failed: $url"
  fi
  if ! sha_ok "$part"; then
    /bin/rm -f "$part"
    die 51 "$label: sha256 mismatch for $url: expected $sha, got ${got:-nothing}; the download was deleted"
  fi
  /bin/mv -f "$part" "$archive"
}

unpack() {
  stage=$tools/.staging-$inst
  /bin/rm -rf "$stage"
  /bin/mkdir -p "$stage"
  if [ "$kind" = bin ]; then
    /bin/mkdir -p "$stage/$inst"
    /bin/cp "$archive" "$stage/$inst/$exe"
    /bin/chmod 755 "$stage/$inst/$exe"
  else
    /usr/bin/tar -xf "$archive" -C "$stage" || die 1 "$label: could not extract $archive"
    [ -d "$stage/$top" ] || die 1 "$label: $top/ is missing from $archive"
    if [ "$top" != "$inst" ]; then
      /bin/mv "$stage/$top" "$stage/$inst"
    fi
  fi
  [ -x "$stage/$inst/$exe" ] || die 1 "$label: $exe is missing from $archive"
  /bin/rm -rf "$dest" "$stamp"
  /bin/mv "$stage/$inst" "$dest"
  /bin/rm -rf "$stage"
  printf '%s\n' "$sha" >"$stamp"
}

ensure() {
  pin "$1"
  if verified; then
    say "$label: ok"
    return 0
  fi
  if [ "$mode" = check ]; then
    say "$label: missing or unverified (run tools/fetch-dev-tools.sh)"
    missing=1
    return 0
  fi
  if sha_ok "$archive"; then
    say "$label: reusing $archive (sha256 verified)"
  else
    download
  fi
  if [ -x "$dest/$exe" ] && [ ! -e "$stamp" ]; then
    printf '%s\n' "$sha" >"$stamp"
    say "$label: ok (adopted the existing $inst; its archive's sha256 verified)"
    return 0
  fi
  unpack
  say "$label: installed into .tools/$inst"
}

mode=fetch
missing=0
case ${1-} in
-h | --help)
  usage
  exit 0
  ;;
--check)
  mode=check
  shift
  ;;
--path)
  [ $# -eq 2 ] || {
    usage >&2
    exit 2
  }
  pin "$2" || die 2 "unknown tool: $2 (shellcheck, shfmt, ruff or llvm-mingw)"
  verified || die 3 "$label is missing or unverified: run tools/fetch-dev-tools.sh"
  printf '%s\n' "$dest/$exe"
  exit 0
  ;;
-*)
  usage >&2
  exit 2
  ;;
esac

[ $# -gt 0 ] || set -- shellcheck shfmt ruff llvm-mingw
for name in "$@"; do
  pin "$name" || die 2 "unknown tool: $name (shellcheck, shfmt, ruff or llvm-mingw)"
done
/bin/mkdir -p "$tools"
[ -f "$tools/.gitignore" ] || printf '*\n' >"$tools/.gitignore"
for name in "$@"; do
  ensure "$name"
done
[ "$missing" -eq 0 ] || exit 3
