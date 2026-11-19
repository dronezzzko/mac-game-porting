#!/bin/sh
# Sourced by the fake system tools under tests/stage0/sysroot. FAKE_LOG is the call log, FAKE_STATE a folder that
# keeps state between calls, FAKE_HOME is tests/stage0, and GAMEPORT_TEST_SYSROOT is the per-case system root.
# Arguments are logged as [arg] with the system-root prefix removed, so tests can match plain paths.

fake_log() {
  fake_line=$1
  shift
  for fake_arg in "$@"; do
    fake_line="$fake_line [${fake_arg#"$GAMEPORT_TEST_SYSROOT"}]"
  done
  printf '%s\n' "$fake_line" >>"$FAKE_LOG"
}

fake_unexpected() {
  fake_log UNEXPECTED "$@"
  printf 'fake %s: unexpected arguments\n' "$1" >&2
  exit 2
}

# Executables are linked, not copied: macOS checks each new executable file the first time it runs (slow).
fake_install() {
  for fake_rel in "$@"; do
    /bin/mkdir -p "$GAMEPORT_TEST_SYSROOT/${fake_rel%/*}"
    if [ -x "$FAKE_HOME/sysroot/$fake_rel" ]; then
      /bin/ln -s "$FAKE_HOME/sysroot/$fake_rel" "$GAMEPORT_TEST_SYSROOT/$fake_rel"
    else
      /bin/cp -p "$FAKE_HOME/sysroot/$fake_rel" "$GAMEPORT_TEST_SYSROOT/$fake_rel"
    fi
  done
}

fake_install_clt() {
  fake_install Library/Developer/CommandLineTools/usr/bin/python3 Library/Developer/CommandLineTools/usr/bin/clang \
    var/db/receipts/com.apple.pkg.CLTools_Executables.pkginfo
}

fake_install_rosetta() {
  fake_install Library/Apple/usr/libexec/oah/libRosettaRuntime \
    var/db/receipts/com.apple.pkg.RosettaUpdateAuto.pkginfo
}
