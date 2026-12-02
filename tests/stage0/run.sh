#!/bin/sh
# Stage-0 tests (docs/research/DESIGN.md 14.2): runs ./setup and bin/gameport under /bin/sh, /bin/dash and
# /bin/bash with GAMEPORT_TEST=1 and a fresh fake system root per case, built from tests/stage0/sysroot.
# PATH points at a folder that does not exist, so a tool called without its absolute path fails the case, and no
# real tool that changes the Mac ever runs. Prints one line per case and a summary; exits 1 if any case fails.
set -eu
unset CDPATH

case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
tests=$(cd -P "$here" && pwd -P)
repo=$(cd -P "$tests/../.." && pwd -P)
fakes=$tests/sysroot
setup=$repo/setup
shim=$repo/bin/gameport

/bin/mkdir -p "$repo/build"
run_dir=$(/usr/bin/mktemp -d "$repo/build/stage0 é.XXXXXX")
trap '/bin/rm -rf "$run_dir"' EXIT

write_pins() {
  printf '{"schema": 1, "homebrew": {"version": "7.0.14", "size": %s, "team_id": "927JGANW46",\n' "$2" >"$1"
  printf '  "url": "https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg"%s}}\n' "$3" >>"$1"
}

pkg=$run_dir/Homebrew.pkg
printf 'gameport stage-0 test package\n' >"$pkg"
pkg_size=$(/usr/bin/wc -c <"$pkg")
pkg_size=${pkg_size##* }
pkg_sum=$(/usr/bin/shasum -a 256 "$pkg")
pkg_sum=${pkg_sum%% *}
other_pkg=$run_dir/other.pkg
printf 'gameport stage-0 test packagX\n' >"$other_pkg"
short_pkg=$run_dir/short.pkg
printf 'short\n' >"$short_pkg"
pins=$run_dir/pins.json
write_pins "$pins" "$pkg_size" ", \"sha256\": \"$pkg_sum\""
damaged_pins=$run_dir/damaged-pins.json
write_pins "$damaged_pins" "$pkg_size" ""
rosetta_terms="Apple lists its licence agreements at https://www.apple.com/legal/sla/"

note() {
  case_failed=1
  case_why="${case_why:+$case_why; }$*"
}

expect_exit() {
  if [ "$rc" != "$1" ]; then
    note "exit $rc, expected $1"
  fi
}

expect_text() {
  if ! /usr/bin/grep -F -q -e "$1" "$case_dir/out" "$case_dir/err"; then
    note "no output with: $1"
  fi
}

expect_call() {
  if ! /usr/bin/grep -F -q -e "$1" "$case_dir/calls.log"; then
    note "no call: $1"
  fi
}

expect_no_call() {
  if /usr/bin/grep -F -q -e "$1" "$case_dir/calls.log"; then
    note "unexpected call: $(/usr/bin/grep -F -m 1 -e "$1" "$case_dir/calls.log")"
  fi
}

expect_calls() {
  count=$(/usr/bin/grep -F -c -e "$2" "$case_dir/calls.log") || count=0
  if [ "$count" != "$1" ]; then
    note "$count calls of $2, expected $1"
  fi
}

expect_handoff() {
  if [ ! -f "$case_dir/state/gameport.args" ]; then
    note "bin/gameport did not run"
    return 0
  fi
  printf '%s\n' "$@" >"$case_dir/expected.args"
  if ! /usr/bin/cmp -s "$case_dir/expected.args" "$case_dir/state/gameport.args"; then
    note "bin/gameport got: $(/usr/bin/tr '\n' ' ' <"$case_dir/state/gameport.args")"
  fi
}

expect_no_handoff() {
  if [ -f "$case_dir/state/gameport.args" ]; then
    note "bin/gameport ran: $(/usr/bin/tr '\n' ' ' <"$case_dir/state/gameport.args")"
  fi
}

expect_installed() {
  installed=
  if [ -f "$case_dir/state/gameport.installed" ]; then
    read -r installed <"$case_dir/state/gameport.installed" || installed=
  fi
  if [ "$installed" != "$1" ]; then
    note "GAMEPORT_STAGE0_INSTALLED was '$installed', expected '$1'"
  fi
}

# expect_saved TOKENS: what ./setup keeps for stage 1 in ~/Library/Caches/gameport-stage0-installed until stage 1
# records it ('' when there is no such file).
expect_saved() {
  saved=
  if [ -f "$case_dir/home/Library/Caches/gameport-stage0-installed" ]; then
    saved=$(/usr/bin/tr '\n' ' ' <"$case_dir/home/Library/Caches/gameport-stage0-installed")
    saved=${saved% }
  fi
  if [ "$saved" != "$1" ]; then
    note "kept for stage 1: '$saved', expected '$1'"
  fi
}

expect_no_download_left() {
  for entry in "$case_dir/tmp"/* "$case_dir/tmp"/.[!.]*; do
    if [ -e "$entry" ] || [ -h "$entry" ]; then
      note "left behind in TMPDIR: ${entry##*/}"
    fi
  done
}

# put DIR REL...: the fake files REL under DIR. Executables are links: macOS checks every new executable file
# the first time it runs, which costs about 0.1 s each.
put() {
  put_dir=$1
  shift
  for rel in "$@"; do
    /bin/mkdir -p "$put_dir/${rel%/*}"
    if [ -x "$fakes/$rel" ]; then
      /bin/ln -s "$fakes/$rel" "$put_dir/$rel"
    else
      /bin/cp -p "$fakes/$rel" "$put_dir/$rel"
    fi
  done
}

# Items a case can have installed, each a tree under $items/<item>/ that one cp -R merges into the system root.
items=$run_dir/items
add_item() {
  item=$1
  shift
  put "$items/$item" "$@"
}
add_item clt Library/Developer/CommandLineTools/usr/bin/python3 Library/Developer/CommandLineTools/usr/bin/clang \
  var/db/receipts/com.apple.pkg.CLTools_Executables.pkginfo
add_item rosetta Library/Apple/usr/libexec/oah/libRosettaRuntime \
  var/db/receipts/com.apple.pkg.RosettaUpdateAuto.pkginfo
add_item brew opt/homebrew/bin/brew
add_item beta usr/bin/game-test-tool

have() {
  for item in "$@"; do
    shift
    set -- "$@" "$items/$item/"
  done
  /bin/cp -R "$@" "$sys"
}

# The tools every case has: links to the fakes and to the real tools setup uses unchanged; bin/sh is the shell
# under test, so bin/gameport runs under it too.
make_base() {
  base=$run_dir/base-$shell_name
  /bin/mkdir -p "$base/usr/bin" "$base/usr/sbin" "$base/bin"
  for tool in arch curl id plutil python3 sudo sw_vers true uname xcode-select; do
    /bin/ln -s "$fakes/usr/bin/$tool" "$base/usr/bin/$tool"
  done
  for tool in dseditgroup installer pkgutil softwareupdate spctl; do
    /bin/ln -s "$fakes/usr/sbin/$tool" "$base/usr/sbin/$tool"
  done
  for tool in df launchctl sleep; do
    /bin/ln -s "$fakes/bin/$tool" "$base/bin/$tool"
  done
  for tool in /bin/mkdir /bin/mv /bin/rm /usr/bin/getconf /usr/bin/mktemp /usr/bin/readlink /usr/bin/shasum /usr/bin/wc; do
    /bin/ln -s "$tool" "$base$tool"
  done
  /bin/ln -s "$shell" "$base/bin/sh"
}

begin() {
  case_name=$1
  case_dir=$run_dir/$shell_name/$case_name
  sys=$case_dir/sys
  /bin/mkdir -p "$case_dir/tmp" "$case_dir/home" "$case_dir/state"
  /bin/cp -R "$base" "$sys"
  : >"$case_dir/calls.log"
  : >"$case_dir/out"
  : >"$case_dir/err"
  extra_env=
  askpass=
  curl_file=$pkg
  pins_file=$pins
  case_failed=0
  case_why=
  rc=
}

# The case environment: nothing inherited, PATH useless, the fakes wired up. extra_env holds NAME=VALUE words
# without spaces; path-valued settings have their own variables.
run_env() {
  # shellcheck disable=SC2086
  /usr/bin/env -i HOME="$case_dir/home" PATH=/nonexistent TMPDIR="$case_dir/tmp/" LANG=C \
    GAMEPORT_TEST=1 GAMEPORT_TEST_SYSROOT="$sys" FAKE_HOME="$tests" FAKE_STATE="$case_dir/state" \
    FAKE_LOG="$case_dir/calls.log" FAKE_PINS="$pins_file" FAKE_CURL_FILE="$curl_file" \
    ${askpass:+"SUDO_ASKPASS=$askpass"} $extra_env "$@"
}

run() {
  rc=0
  run_env "$shell" "$setup" "$@" </dev/null >"$case_dir/out" 2>"$case_dir/err" || rc=$?
}

run_shim() {
  rc=0
  run_env "$shell" "$shim" "$@" </dev/null >"$case_dir/out" 2>"$case_dir/err" || rc=$?
}

# run_tty ANSWER ARGS: ./setup at a pseudo-terminal; ANSWER is typed at the "type yes" prompt ('' for none).
run_tty() {
  answer=$1
  shift
  rc=0
  run_env TTY_ANSWER="$answer" /usr/bin/expect -f "$tests/tty.exp" "$shell" "$setup" "$@" \
    </dev/null >"$case_dir/out" 2>"$case_dir/err" || rc=$?
}

test_plan_everything_installed() {
  have clt rosetta brew
  run --dry-run
  expect_exit 0
  expect_text "Command Line Tools  installed (/Library/Developer/CommandLineTools)"
  expect_text "Rosetta 2           installed"
  expect_text "Homebrew            installed (Homebrew 7.0.14), adopted"
  expect_call "brew [--version] [env=111]"
  expect_handoff setup --stage1 --dry-run
  expect_no_call sudo
  expect_no_call dseditgroup
}

test_dry_run_changes_nothing() {
  run --dry-run
  expect_exit 0
  expect_text "Command Line Tools  missing"
  expect_text "Rosetta 2           missing"
  expect_text "Homebrew            missing: download Homebrew 7.0.14 ($pkg_size bytes)"
  expect_text "needs the Command Line Tools' python3"
  for call in "xcode-select [--install]" sudo softwareupdate installer curl gatekeeper clt-python3 shim-python3; do
    expect_no_call "$call"
  done
  expect_no_handoff
  expect_no_download_left
  expect_saved ""
}

test_check_pending() {
  have clt brew
  run --check
  expect_exit 3
  expect_text "stage 0 would install: Rosetta 2"
  expect_no_call sudo
  expect_no_call softwareupdate
  expect_no_handoff
}

test_check_nothing_pending_asks_stage1() {
  have clt rosetta brew
  extra_env=FAKE_GAMEPORT_RC=3
  run --check
  expect_exit 3
  expect_handoff setup --stage1 --check
}

test_hand_off_passes_stage1_options() {
  have clt rosetta brew
  run --non-interactive --no-homebrew -- --gptk "/Volumes/My \"GPTK\" image's \$disk" --root "/tmp/a b"
  expect_exit 0
  expect_handoff setup --stage1 --non-interactive --no-homebrew \
    --gptk "/Volumes/My \"GPTK\" image's \$disk" --root "/tmp/a b"
  expect_installed ""
  expect_saved ""
  expect_no_call "brew [--version]"
}

test_stage1_exit_code_is_kept() {
  have clt rosetta brew
  extra_env=FAKE_GAMEPORT_RC=13
  run
  expect_exit 13
  expect_handoff setup --stage1
}

test_not_arm64() {
  have clt rosetta brew
  extra_env=FAKE_MACHINE=x86_64
  run
  expect_exit 40
  expect_text "needs Apple silicon (arm64)"
  expect_no_call xcode-select
}

test_old_macos() {
  have clt rosetta brew
  extra_env=FAKE_MACOS=14.6
  run --dry-run
  expect_exit 40
  expect_text "macOS 14.6 is too old"
  expect_no_handoff
}

test_root_refused() {
  have clt rosetta brew
  extra_env=FAKE_UID=0
  run
  expect_exit 40
  expect_text "must not run as root"
  expect_no_handoff
}

test_macos_28_warns_about_rosetta() {
  have clt rosetta brew
  extra_env=FAKE_MACOS=28.0
  run
  expect_exit 0
  expect_text "Apple keeps Rosetta only for certain older games"
  expect_handoff setup --stage1
}

test_beta_shows_game_test_mode() {
  have clt rosetta brew beta
  run
  expect_exit 0
  expect_text "This is a macOS beta"
  expect_text "Game Test Mode inactive"
}

test_no_clt() {
  have rosetta brew
  run
  expect_exit 11
  expect_text "Click Install in Apple's dialog and agree, then run ./setup again."
  expect_call "xcode-select [--install]"
  expect_no_handoff
  run_shim --version
  expect_exit 42
  expect_text "the Command Line Tools are not installed"
  expect_no_call shim-python3
  expect_no_call clt-python3
}

test_no_clt_without_desktop_session() {
  have rosetta brew
  extra_env=FAKE_SESSION=ssh-test
  run
  expect_exit 26
  expect_text "not over SSH"
  expect_no_call "xcode-select [--install]"
}

test_clt_dialog_open_already() {
  have rosetta brew
  extra_env=FAKE_CLT_INSTALL_RC=1
  run
  expect_exit 11
  expect_text "it may already be open"
}

test_clt_dialog_then_installed() {
  have rosetta brew
  extra_env=FAKE_CLT_AFTER_SLEEPS=2
  run_tty ''
  expect_exit 0
  expect_text "click Install there"
  expect_calls 2 "sleep [10]"
  expect_handoff setup --stage1
  expect_installed clt
  expect_saved clt
}

test_clt_dialog_timeout() {
  have rosetta brew
  run_tty ''
  expect_exit 11
  expect_text "still missing after 30 minutes"
  expect_calls 180 "sleep [10]"
  expect_no_handoff
}

test_clt_incomplete() {
  have rosetta brew
  put "$sys" Library/Developer/CommandLineTools/usr/bin/clang
  run
  expect_exit 42
  expect_text "no Python 3.9 or later at /Library/Developer/CommandLineTools/usr/bin/python3"
  expect_no_call "xcode-select [--install]"
  expect_no_handoff
}

test_clt_old_python() {
  have clt rosetta brew
  extra_env=FAKE_PYTHON_RC=1
  run --check
  expect_exit 42
  expect_no_handoff
}

test_no_rosetta_noninteractive() {
  have clt brew
  run
  expect_exit 12
  expect_text "Bad CPU type in executable"
  expect_text "./setup --agree-rosetta-license"
  expect_no_call sudo
  expect_no_call softwareupdate
  expect_no_handoff
}

test_no_rosetta_install_fails() {
  have clt brew
  extra_env="FAKE_SUDO_CACHED=1 FAKE_SOFTWAREUPDATE_RC=1"
  run --agree-rosetta-license
  expect_exit 41
  expect_text "softwareupdate rc 1"
  expect_call "sudo [-n] [/usr/sbin/softwareupdate] [--install-rosetta] [--agree-to-license]"
  expect_no_handoff
}

test_rosetta_still_missing_after_install() {
  have clt brew
  extra_env="FAKE_SUDO_CACHED=1 FAKE_SOFTWAREUPDATE_NOOP=1"
  run --agree-rosetta-license
  expect_exit 41
  expect_text "still missing after softwareupdate finished"
}

test_rosetta_installed_with_flag() {
  have clt brew
  extra_env=FAKE_SUDO_CACHED=1
  run --agree-rosetta-license
  expect_exit 0
  expect_text "Apple's software licence agreement for Rosetta is accepted with --agree-rosetta-license; $rosetta_terms."
  expect_call "sudo [-n] [/usr/sbin/softwareupdate] [--install-rosetta] [--agree-to-license]"
  expect_handoff setup --stage1
  expect_installed rosetta:flag
  expect_saved rosetta:flag
}

test_rosetta_kept_when_a_later_step_fails() {
  have clt
  extra_env="FAKE_SUDO_CACHED=1 FAKE_CURL_RC=6"
  run --agree-rosetta-license
  expect_exit 50
  expect_call "sudo [-n] [/usr/sbin/softwareupdate] [--install-rosetta] [--agree-to-license]"
  expect_no_handoff
  expect_saved rosetta:flag
  extra_env=FAKE_SUDO_CACHED=1
  run
  expect_exit 0
  expect_calls 1 "softwareupdate [--install-rosetta]"
  expect_installed homebrew
  expect_saved "rosetta:flag homebrew"
}

test_note_that_cannot_be_kept_only_warns() {
  have clt brew
  : >"$case_dir/home/Library"
  extra_env=FAKE_SUDO_CACHED=1
  run --agree-rosetta-license
  expect_exit 0
  expect_text "could not note in ~/Library/Caches/gameport-stage0-installed that this run installed rosetta:flag"
  expect_handoff setup --stage1
  expect_installed rosetta:flag
}

test_rosetta_prompt_accepted() {
  have clt brew
  extra_env=FAKE_SUDO_PASSWORD=ok
  run_tty yes
  expect_exit 0
  expect_text "Apple's software licence agreement for Rosetta applies ($rosetta_terms); type yes to accept it"
  expect_call "sudo [-v]"
  expect_call "sudo [/usr/sbin/softwareupdate] [--install-rosetta] [--agree-to-license]"
  expect_installed rosetta:prompt
  expect_saved rosetta:prompt
}

test_rosetta_prompt_declined() {
  have clt brew
  extra_env=FAKE_SUDO_PASSWORD=ok
  run_tty no
  expect_exit 12
  expect_text "Apple's software licence agreement for Rosetta applies ($rosetta_terms); type yes to accept it"
  expect_text "was not accepted"
  expect_no_call sudo
  expect_no_call softwareupdate
}

test_sudo_needs_password() {
  have clt brew
  run --agree-rosetta-license
  expect_exit 10
  expect_text "a password is required"
  expect_text "Run ./setup in Terminal; it asks for your password once."
  expect_call "sudo [-n] [/usr/bin/true]"
  expect_no_call softwareupdate
}

test_sudo_password_refused_at_terminal() {
  have clt brew
  run_tty yes
  expect_exit 10
  expect_call "sudo [-v]"
  expect_no_call softwareupdate
}

test_sudo_cache_expires_at_terminal() {
  have clt rosetta
  : >"$case_dir/state/sudo-cached"
  extra_env="FAKE_SUDO_EXPIRES=1 FAKE_SUDO_PASSWORD=ok"
  run_tty ''
  expect_exit 0
  expect_call "sudo [/usr/sbin/installer] [-pkg]"
  expect_no_call "sudo [-v]"
  expect_installed homebrew
}

test_sudo_cache_expires_without_terminal() {
  have clt rosetta
  : >"$case_dir/state/sudo-cached"
  extra_env=FAKE_SUDO_EXPIRES=1
  run
  expect_exit 10
  expect_text "sudo's cached password expired before installer could run"
  expect_no_call installer
  expect_no_download_left
}

test_sudo_askpass() {
  have clt brew
  askpass="$case_dir/ask pass"
  extra_env=FAKE_ASKPASS=ok
  run --agree-rosetta-license
  expect_exit 0
  expect_call "sudo [-A] [-v]"
  expect_call "sudo [-A] [/usr/sbin/softwareupdate] [--install-rosetta] [--agree-to-license]"
}

test_sudo_askpass_fails() {
  have clt brew
  askpass="$case_dir/ask pass"
  run --agree-rosetta-license
  expect_exit 10
  expect_text "SUDO_ASKPASS"
  expect_no_call softwareupdate
}

test_not_admin() {
  have clt brew
  extra_env=FAKE_ADMIN=no
  run --agree-rosetta-license
  expect_exit 46
  expect_text "is NOT a member of admin"
  expect_text "Ask an administrator of this Mac to run ./setup."
  expect_no_call sudo
}

test_admin_not_checked_without_root_steps() {
  have clt rosetta brew
  extra_env=FAKE_ADMIN=no
  run
  expect_exit 0
  expect_no_call dseditgroup
  expect_no_call sudo
}

test_homebrew_needs_desktop_session() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_SESSION=ssh-test"
  run
  expect_exit 26
  expect_text "not over SSH"
  expect_no_call "curl"
  expect_no_call "/usr/sbin/installer"
}

test_homebrew_installed() {
  have clt rosetta
  extra_env=FAKE_SUDO_CACHED=1
  run
  expect_exit 0
  expect_call "curl [-fL] [--proto] [=https] [--tlsv1.2] [--retry] [5] [--retry-delay] [5] [--connect-timeout] [20] [--speed-limit] [1024] [--speed-time] [60] [-C] [-] [-o]"
  expect_call "[https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg]"
  expect_call "pkgutil [--check-signature]"
  expect_call "gatekeeper [-a] [-t] [install]"
  expect_call "sudo [-n] [/usr/sbin/installer] [-pkg]"
  expect_call "[-target] [/]"
  expect_call "brew [--version] [env=111]"
  expect_handoff setup --stage1
  expect_installed homebrew
  expect_saved homebrew
  expect_no_download_left
}

test_homebrew_network_failure() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_CURL_RC=6"
  run
  expect_exit 50
  expect_text "curl rc 6"
  expect_no_call installer
  expect_no_download_left
}

test_homebrew_write_error() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_CURL_RC=23"
  run
  expect_exit 44
  expect_no_call installer
}

test_homebrew_checksum_mismatch() {
  have clt rosetta
  extra_env=FAKE_SUDO_CACHED=1
  curl_file=$other_pkg
  run
  expect_exit 51
  expect_text "sha256"
  expect_no_call "pkgutil [--check-signature]"
  expect_no_call installer
  expect_no_download_left
}

test_homebrew_shasum_unusable() {
  have clt rosetta
  /bin/rm "$sys/usr/bin/shasum"
  extra_env=FAKE_SUDO_CACHED=1
  run
  expect_exit 51
  expect_text "could not compute Homebrew.pkg's sha256"
  expect_no_call "pkgutil [--check-signature]"
  expect_no_call installer
  expect_no_download_left
}

test_homebrew_size_mismatch() {
  have clt rosetta
  extra_env=FAKE_SUDO_CACHED=1
  curl_file=$short_pkg
  run
  expect_exit 51
  expect_text "but data/pins.json pins $pkg_size bytes"
  expect_no_call installer
}

test_homebrew_unsigned() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_PKG_SIGNATURE=unsigned"
  run
  expect_exit 52
  expect_text "Status: no signature"
  expect_no_call installer
  expect_no_download_left
}

test_homebrew_wrong_team() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_PKG_TEAM=ABCDE12345"
  run
  expect_exit 52
  expect_text "team 927JGANW46"
  expect_no_call installer
}

test_homebrew_gatekeeper_rejects() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_SPCTL_RC=3"
  run
  expect_exit 52
  expect_text "rejected"
  expect_no_call installer
}

test_homebrew_installer_fails() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_INSTALLER_RC=1"
  run
  expect_exit 43
  expect_text "installer rc 1"
  expect_no_handoff
  expect_no_download_left
}

test_homebrew_broken_after_install() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_BREW_BROKEN=1"
  run
  expect_exit 43
  expect_text "brew doctor"
}

test_homebrew_adopted_but_broken() {
  have clt rosetta brew
  extra_env=FAKE_BREW_BROKEN=1
  run
  expect_exit 43
  expect_text "Homebrew at /opt/homebrew is broken"
  expect_no_call curl
}

test_no_homebrew() {
  have clt rosetta
  run --no-homebrew
  expect_exit 0
  expect_text "not used (--no-homebrew)"
  expect_no_call curl
  expect_no_call sudo
  expect_handoff setup --stage1 --no-homebrew
}

# record_no_homebrew ROOT VALUE: config.json in ROOT as stage 1 writes it after ./setup --no-homebrew (true).
record_no_homebrew() {
  /bin/mkdir -p "$1"
  printf '{"schema": 1, "launcher_dir": "~/Applications/Gameport", "default_engine": null, "no_gptk": false, "no_homebrew": %s}\n' \
    "$2" >"$1/config.json"
}

# An earlier --no-homebrew holds: a plain rerun, and its --check, leave Homebrew out without the flag.
test_no_homebrew_is_kept() {
  have clt rosetta
  record_no_homebrew "$case_dir/home/Library/Application Support/gameport" true
  run
  expect_exit 0
  expect_text "not used (an earlier --no-homebrew; ./setup --with-homebrew uses it again)"
  expect_call "plutil [-extract] [no_homebrew] [raw] [-o] [-]"
  expect_no_call curl
  expect_no_call sudo
  expect_handoff setup --stage1
  run --check
  expect_exit 0
  expect_handoff setup --stage1 --check
}

test_no_homebrew_is_read_from_the_root_given() {
  have clt rosetta
  record_no_homebrew "$case_dir/home/Library/Application Support/gameport" false
  record_no_homebrew "$case_dir/other root" true
  run --dry-run -- --root "$case_dir/other root"
  expect_exit 0
  expect_text "not used (an earlier --no-homebrew"
  expect_handoff setup --stage1 --dry-run --root "$case_dir/other root"
  run --dry-run
  expect_exit 0
  expect_text "Homebrew            missing: download Homebrew 7.0.14"
}

test_with_homebrew_ends_the_opt_out() {
  have clt rosetta brew
  record_no_homebrew "$case_dir/home/Library/Application Support/gameport" true
  run --with-homebrew
  expect_exit 0
  expect_text "Homebrew            installed (Homebrew 7.0.14), adopted"
  expect_no_call "plutil [-extract] [no_homebrew]"
  expect_handoff setup --stage1 --with-homebrew
}

test_disk_space() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_DF_AVAILABLE=1000"
  run
  expect_exit 44
  expect_text "MB are free"
  expect_no_call curl
  expect_no_download_left
}

test_pins_damaged() {
  have clt rosetta
  pins_file=$damaged_pins
  run --dry-run
  expect_exit 43
  expect_text "data/pins.json has no homebrew.sha256"
  expect_no_handoff
}

test_real_pins_row_is_usable() {
  have clt rosetta
  pins_file=
  run --dry-run
  expect_exit 0
  expect_text "Homebrew            missing: download Homebrew "
  expect_text "(team "
  expect_call "plutil [-extract] [homebrew.sha256] [raw] [-o] [-] [$repo/data/pins.json]"
}

test_interrupted_download() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_CURL_SIGNAL=INT"
  run
  expect_exit 130
  expect_text "interrupted"
  expect_no_call installer
  expect_no_download_left
}

test_terminated_download() {
  have clt rosetta
  extra_env="FAKE_SUDO_CACHED=1 FAKE_CURL_SIGNAL=TERM"
  run
  expect_exit 143
  expect_no_call installer
  expect_no_handoff
  expect_no_download_left
}

test_usage_errors() {
  run --bogus
  expect_exit 2
  expect_text "unknown option: --bogus"
  run --dry-run --check
  expect_exit 2
  run --uninstall --agree-rosetta-license
  expect_exit 2
  run --no-homebrew --with-homebrew
  expect_exit 2
  expect_text "--no-homebrew and --with-homebrew cannot be combined"
  run --uninstall --with-homebrew
  expect_exit 2
}

test_help() {
  run --help
  expect_exit 0
  expect_text "usage: ./setup"
  expect_text "accept Apple's software licence agreement for Rosetta without the prompt"
  expect_text "$rosetta_terms"
  if [ -s "$case_dir/calls.log" ]; then
    note "--help ran tools"
  fi
}

test_uninstall_runs_the_cli() {
  have clt rosetta brew
  run --uninstall --dry-run --non-interactive -- --remove-brew-formulae
  expect_exit 0
  expect_handoff uninstall --dry-run --non-interactive --remove-brew-formulae
}

test_uninstall_without_python() {
  have rosetta brew
  root="$case_dir/home/Library/Application Support/gameport"
  /bin/mkdir -p "$root"
  printf '%s\n' '{"schema": "gameport.manifest/1", "entries": [' \
    '{"id": "homebrew", "kind": "homebrew", "owned": false, "preexisting": true},' \
    '{"id": "brew:winetricks", "kind": "brew-formula", "owned": true, "preexisting": false},' \
    '{"id": "runtime:x", "kind": "dir", "owned": true, "path": "runtimes/x"},' \
    '{"id": "launcher:g", "kind": "app-bundle", "owned": true, "path": "~/Applications/Gameport/My Game.app"}]}' \
    >"$root/manifest.json"
  run --uninstall
  expect_exit 42
  expect_text "$root   (the gameport root"
  expect_text "/opt/homebrew/bin/brew uninstall winetricks"
  expect_text "$case_dir/home/Applications/Gameport/My Game.app   (app-bundle)"
  expect_no_call clt-python3
  expect_no_handoff
}

# Without Python: the pin setup put on winetricks comes off before its uninstall line (Homebrew refuses to
# uninstall a pinned formula, build-125), a formula gameport never pinned gets no unpin, and ./setup's note in
# ~/Library/Caches is listed, also when it is all that is left.
test_uninstall_by_hand_unpins_and_lists_the_note() {
  have rosetta brew
  root="$case_dir/home/Library/Application Support/gameport"
  note="$case_dir/home/Library/Caches/gameport-stage0-installed"
  /bin/mkdir -p "$root" "${note%/*}"
  printf '%s\n' '{"schema": "gameport.manifest/1", "entries": [' \
    '{"id": "brew:winetricks", "kind": "brew-formula", "owned": true, "preexisting": false, "pinned": true},' \
    '{"id": "brew:p7zip", "kind": "brew-formula", "owned": true, "pinned": false, "dependency_of": "winetricks"}]}' \
    >"$root/manifest.json"
  printf 'rosetta:prompt\n' >"$note"
  run --uninstall
  expect_exit 42
  expect_text "Homebrew formula winetricks: /opt/homebrew/bin/brew unpin winetricks (setup pinned it); then, only if"
  expect_text "lists nothing, /opt/homebrew/bin/brew uninstall winetricks"
  expect_text "Homebrew formula p7zip: /opt/homebrew/bin/brew uninstall p7zip (only if"
  expect_text "$note   (./setup's note of what it installed, not yet recorded)"
  /bin/rm -rf "$root"
  run --uninstall
  expect_exit 42
  expect_text "$note   (./setup's note"
}

test_uninstall_nothing_there() {
  have rosetta brew
  run --uninstall
  expect_exit 0
  expect_text "Nothing to remove"
}

test_sysroot_ignored_without_gameport_test() {
  rc=0
  /usr/bin/env -i HOME="$case_dir/home" PATH=/nonexistent GAMEPORT_TEST_SYSROOT=/fake-root \
    "$shell" -x "$setup" --help >"$case_dir/out" 2>"$case_dir/err" || rc=$?
  expect_exit 0
  expect_text "ARCH=/usr/bin/arch"
  if /usr/bin/grep -F -q -e /fake-root/usr "$case_dir/err"; then
    note "GAMEPORT_TEST_SYSROOT was used without GAMEPORT_TEST=1"
  fi
  /usr/bin/env -i HOME="$case_dir/home" PATH=/nonexistent GAMEPORT_TEST=1 GAMEPORT_TEST_SYSROOT=/fake-root \
    "$shell" -x "$setup" --help >"$case_dir/out" 2>"$case_dir/err" || rc=$?
  expect_exit 0
  expect_text "ARCH=/fake-root/usr/bin/arch"
}

test_tools_called_by_absolute_path() {
  rc=0
  unprefixed=$(/usr/bin/grep -n -E '(^|[^A-Za-z0-9_.$}/])/(usr/)?s?bin/' "$setup" |
    /usr/bin/grep -v -E '^[0-9]+:[[:space:]]*#') || unprefixed=
  if [ -n "$unprefixed" ]; then
    note "tool paths without the \$S prefix: $unprefixed"
  fi
  expect_exit 0
}

CASES="test_plan_everything_installed test_dry_run_changes_nothing test_check_pending
test_check_nothing_pending_asks_stage1 test_hand_off_passes_stage1_options test_stage1_exit_code_is_kept
test_not_arm64 test_old_macos test_root_refused test_macos_28_warns_about_rosetta test_beta_shows_game_test_mode
test_no_clt test_no_clt_without_desktop_session test_clt_dialog_open_already test_clt_dialog_then_installed
test_clt_dialog_timeout test_clt_incomplete test_clt_old_python test_no_rosetta_noninteractive
test_no_rosetta_install_fails test_rosetta_still_missing_after_install test_rosetta_installed_with_flag
test_rosetta_kept_when_a_later_step_fails test_note_that_cannot_be_kept_only_warns
test_rosetta_prompt_accepted test_rosetta_prompt_declined test_sudo_needs_password
test_sudo_password_refused_at_terminal test_sudo_cache_expires_at_terminal test_sudo_cache_expires_without_terminal
test_sudo_askpass test_sudo_askpass_fails test_not_admin
test_admin_not_checked_without_root_steps test_homebrew_needs_desktop_session test_homebrew_installed test_homebrew_network_failure
test_homebrew_write_error test_homebrew_checksum_mismatch test_homebrew_shasum_unusable test_homebrew_size_mismatch
test_homebrew_unsigned
test_homebrew_wrong_team test_homebrew_gatekeeper_rejects test_homebrew_installer_fails
test_homebrew_broken_after_install test_homebrew_adopted_but_broken test_no_homebrew test_no_homebrew_is_kept
test_no_homebrew_is_read_from_the_root_given test_with_homebrew_ends_the_opt_out test_disk_space
test_pins_damaged test_real_pins_row_is_usable test_interrupted_download test_terminated_download test_usage_errors
test_help test_uninstall_runs_the_cli
test_uninstall_without_python test_uninstall_by_hand_unpins_and_lists_the_note test_uninstall_nothing_there
test_sysroot_ignored_without_gameport_test
test_tools_called_by_absolute_path"

total=0
failures=0
for shell in /bin/sh /bin/dash /bin/bash; do
  shell_name=${shell##*/}
  if [ ! -x "$shell" ]; then
    total=$((total + 1))
    failures=$((failures + 1))
    printf '  FAIL  %s is missing\n' "$shell"
    continue
  fi
  make_base
  for case_name in $CASES; do
    begin "$case_name"
    "$case_name"
    expect_no_call UNEXPECTED
    total=$((total + 1))
    if [ "$case_failed" = 0 ]; then
      printf '  ok    %-4s %s\n' "$shell_name" "$case_name"
    else
      failures=$((failures + 1))
      printf '  FAIL  %-4s %s: %s\n' "$shell_name" "$case_name" "$case_why"
      /usr/bin/tail -n 6 "$case_dir/err" | while IFS= read -r line; do
        printf '          | %s\n' "$line"
      done
    fi
  done
done
printf 'stage0: %s of %s cases passed under /bin/sh, /bin/dash and /bin/bash\n' "$((total - failures))" "$total"
if [ "$failures" -ne 0 ]; then
  exit 1
fi
