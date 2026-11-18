# gameport design draft: reliability and unhappy paths first

Draft of 2026-11-18, written from one angle: design around everything that can go wrong. It covers a missing or
wrong path, no GPTK image, no Rosetta, a Gatekeeper block, a bad signature, a failed installer, a black screen and
every hands-on step. Each one gets a distinct exit code, exact guidance, resumability and idempotence.

**Inputs.** All nine verified topic files in `docs/research/topics/` (runtimes, gptk, platform, devtools,
claudecode, compat, perf, stores, unity). No refuted row is used. Unverified rows appear only as labelled
assumptions. The main session's leads are in `docs/research/spike-notes.md`. A few extra lookups made for this draft
are listed in Appendix A as `rel-NN`.

**Conventions.**
- `[rt-13]` cites a topic fact ID. "rec N" cites a topic's recommendation N.
- "Inference" marks reasoning that no source states directly.
- `$ROOT` is the gameport state root. `$REPO` is the checkout. `~` stands for the user's home folder.

**Input discrepancy.** The brief says the user's GPTK image is not downloaded yet. spike-notes and docs/PROGRESS.md
say the 4.0 beta 3 image was downloaded, inspected and used for spike B on 2026-11-18. The design handles both
states, and the spike plan in §15 marks each B step as done or remaining.

---

## 0. The design on one page

- **Failure model.** Every mutating command runs as a list of *steps*. Each step has `probe → plan → apply →
  verify → record`. The rules that follow from that:
  - A step that probes "done and verified" is skipped. That gives idempotence: a re-run is a no-op.
  - `--dry-run` prints the plans. `--check` exits 3 if any step would run.
  - Steps are journaled and protected by a lock. A failed or interrupted run resumes at the first step that is not
    done.
  - Every failure maps to one documented exit code with one exact next step.
  - A hands-on step is a distinct exit code, never a hidden prompt.
- **Runtime.**
  - Primary: frankea/winecx-gptk `runtime-v4.8.3` (Wine 11.19 carrying CrossOver 26.3's patches), with the user's
    unmodified GPTK 4 laid over it as Apple's Read Me describes.
  - Fallback F1: the same runtime without GPTK (DXMT, DXVK or vkd3d).
  - Fallback F2: an existing CrossOver 26.3 install, opt-in, as a backend for owners.
  - **No candidate is proven on every criterion today**: the example game's main menu has not been seen yet (§1).
- **Language.** A POSIX `sh` stage 0 (`setup.sh`) handles the host checks and the Command Line Tools, then hands
  over to a CLI written in Python 3.9 using only the standard library (`bin/gameport`, run on the CLT's
  `/usr/bin/python3`).
- **State.** All state lives under one root, `~/Library/Application Support/gameport` by default. An install
  manifest drives uninstall. Only launchers and D3DMetal's own shader cache live outside the root, and both are
  tracked.
- **Safety.** The real boundary is the CLI:
  - It refuses to write to the source folder, to foreign bottles or to anything outside its root.
  - Deletions go through one guarded function.
  - Skills only add convenience ([claudecode-17], [claudecode-20]).

---

## 1. Runtime choice

Criteria from the user: C1 runs unmodified GPTK 4 D3DMetal on macOS 27. C2 installs unattended apart from user-only
steps. C3 is licence-clean. C4 takes the example game to its main menu and renders the D3D11 and D3D12 test
programs. C5 is maintained and pinnable. C6 is free. Steam support is a plus, not a requirement.

| # | Candidate | C1 unmodified GPTK 4 on macOS 27 | C2 unattended | C3 licence-clean | C4 game menu + D3D11/12 | C5 maintained, pinnable | C6 free | Steam (plus) |
|---|---|---|---|---|---|---|---|---|
| 1 | **frankea/winecx-gptk runtime-v4.8.3** (Wine 11.19 + CX 26.3 diff) | **PASS**: 4.0b3 overlaid byte-identical; D3D11 FL 11_1 and D3D12 FL 12_1 smoke tests on D3DMetal; vmmap shows D3DMetal.framework [rt-43, gptk-46] | **PASS**: curl + sha256 + tar; no cask, no quarantine [rt-13, rt-49, rt rec 3] | **PASS, with caveats**: fetched from the original release, no Apple files inside [rt-17]. No licence texts in the archive [rt-50] and no licence on the build scripts [rt-17], so gameport ships LGPL source pointers [rt-14, rt-31] | **PARTIAL**: test programs pass [rt-43]. Game runs on D3DMetal, both boot videos decode fully, window up at t+75 s [unity-41, unity-42]. Main menu not seen (no Screen Recording) [spike-notes] | **PASS, at risk**: exact digest, a `.sha256` asset and a byte-identical mirror [rt-13]. CI log ties the hash, but there is no attestation [rt-15]. Steady releases [rt-18]. One maintainer chain; nixpkgs 25.05 inputs [rt-16] | PASS | Maintainer reports sign-in and use without payload [rt-19, stores-22]. P2P asserts [stores-23]; #403 [rt-35]. Not verified here (spike A9 and B10) |
| 2 | dappermint/winecx-gptk runtime-v4.8.1 (upstream harness) | unverified (same lineage) [rt-18] | same method [rt-18] | same caveats [rt-17] | untested | digest `e8b23baf…57d7`, floor macOS 26.0 [rt-18, rt-51] | PASS | unknown |
| 3 | frankea/Whisky v4.8.4-beta.1 engine | unverified | "Beta engine. Not installed automatically." [rt-18] | as 1 | untested | prerelease digest `4b2aa369…9fc2` [rt-18] | PASS | networking fix [stores-23]; untested |
| 4 | CrossOver 26.3.0 (CodeWeavers) | **FAIL as shipped**: bundles D3DMetal 3.0 [rt-27, gptk-21]. A GPTK 4 swap edits a sealed, auto-updating app [rt-29], and the layouts differ [rt-47] | partial: zip sha256 known from cask and MacPorts [rt-27]; buying a licence is a user step; first open may need Gatekeeper approval (inference) | PASS if the user owns it | untested | pinnable zip, but Sparkle auto-updates it [rt-29] | **FAIL** (14-day trial) [rt-25] | CrossTie exists [stores-43]; CEF rendering unknown [rt open q] |
| 5 | Soju engine-v1.10 (from CX 26.3 sources) | unverified | partial: needs `DYLD_FALLBACK_LIBRARY_PATH` plus frankea v3.1.1 dylibs [rt-30]; DYLD_* is stripped through platform binaries [rt rec 5] | GPL scripts; original release | untested; "no GStreamer support yet" [rt-30] means a video risk | digest `09cdba26…c85b` [rt-30] | PASS | separate upstream Wine plus webhelper wrapper [rt-30] |
| 6 | Sikarugir 11.0_1 engine | unverified; hooks present [rt-32] | no GStreamer, MoltenVK or freetype [rt-32] | **risk**: matching source unpublished [rt-32] | untested | digest `67e29fb3…0a0e` [rt-32] | PASS | unknown |
| 7 | Gcenx GPTK 3.0-3 (Wine 7.7) | **FAIL**: dispatcher lookup fails [rt-03, rt-38, gptk-19] | cask quarantine and ad-hoc re-sign [rt-04] | **FAIL**: redistributes and re-signs Apple files [rt-04, gptk-17, gptk-51] | n/a | stale for 4.x [rt-01] | PASS | crashes current Steam [rt-34] |
| 8 | apple/homebrew-apple 1.1 | FAIL [rt-05] | **FAIL**: cannot build (openssl@1.1 gone) [rt-05] | — | — | frozen 2023 [rt-05] | PASS | — |
| 9 | Upstream Wine (Gcenx 11.21, WineHQ, casks) | **FAIL**: no `macdrv_functions` or GPTK hooks [rt-10, rt-44, gptk-20] | casks disabled [rt-08, plat-04]; tarball OK [rt-09] | PASS | non-D3DMetal only | digest `9909b486…a0ce` [rt-09] | PASS | unknown |
| 10 | Mythic engine | FAIL (targets GPTK 3.0.0) [rt-33] | http URLs [rt-33] | — | — | stale [rt-33] | PASS | — |
| 11 | easyrider patch | **FAIL**: rewrites Apple's DLLs and corrupts unrelated code [rt-42] | — | **FAIL** (§2D) [gptk-32] | — | — | PASS | — |
| 12 | Procyon (patches CrossOver) | FAIL (modifies CrossOver) [rt-29] | — | doubtful | — | — | FAIL | — |
| 13 | Own build from crossover-sources-26.3.0 | unknown (unwinding fix unknown) [rt-45] | **FAIL**: no top-level build script, long build [rt-31] | PASS | — | tarball pinnable [rt-31] | PASS | — |

**Verdict: no candidate meets every criterion on today's evidence.**
- Candidate 1 meets C1, C2, C3, C5 and C6, and the test-program half of C4. The open part of C4 is seeing the
  example game's main menu, which spike step B5 closes.
- Every other D3DMetal-capable candidate is either untested (2, 3, 5, 6) or fails C1 and C6 (CrossOver).

**Choices.**
- **Primary R1:** `runtime-v4.8.3` `Libraries.tar.gz` (479,015,992 B, sha256
  `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`) [rt-13], with the user's GPTK 4.0b3 laid over
  it (§6).
- **Fallback F1** (automatic, same download): R1 without GPTK, the `+none` flavour.
  - D3D12 goes through vkd3d over MoltenVK; D3D12 smoke PASS at FL 11_0 [spike-notes].
  - D3D11 goes through DXMT or DXVK 1.10.3; DXVK D3D11 smoke PASS [spike-notes; perf-n09].
  - This fallback is not D3DMetal. It is used only when no image is available and the user chooses it explicitly
    (§6.8).
- **Fallback F2** (opt-in, owners only): CrossOver 26.3.0 as installed by the user, with its bundled D3DMetal 3.0.
  - Bottles go under the root through `CX_BOTTLE_PATH` [rt-28, rt rec 6].
  - gameport never writes into CrossOver.app and never swaps GPTK 4 into it [rt-29].
- **Watch list:** dappermint 4.8.1 and the unpublished 4.9 series [rt-18], 4.8.4-beta.1 (Steam networking)
  [stores-23], and Soju engine-v1.10 [rt-30]. Each needs the §15 gates before it can be pinned.

---

## 2. Implementation language and structure

### 2.1 Options compared

| Criterion | (i) POSIX-sh stage 0 + Python 3.9 stdlib CLI | (ii) all-shell (bash 3.2) |
|---|---|---|
| Runs on a fresh Mac | Stage 0 uses only base tools. Stage 1 needs the CLT: `/usr/bin/python3` is an xcode-select shim that offers the CLT install [plat-13, rel-14]. The CLT is a required deliverable anyway | Yes: curl, shasum, `/usr/bin/jq` 1.7.1, plutil, ditto, codesign and the rest are real binaries [plat-30, plat-44, rel-14] |
| Quoting safety (spaces, quotes, backslashes, Unicode in game paths) | argv lists and never `shell=True`. Finder and pasted strings parse with `shlex`; no expansion ever happens | Every expansion must be quoted by hand. Unescaping without `eval` is fragile. bash 3.2 runs some bash-4 code silently and wrongly [devtools-46] |
| Structured data | json, plistlib, struct (PE and Mach-O), hashlib, fcntl, all stdlib [compat-39, devtools-36] | jq for JSON; PE and Mach-O parsing is impractical |
| Testability with stubbed system commands | One runner seam plus `unittest.mock`. Errors are exceptions that map to exit codes. Temp dirs serve as fixtures | A stub dir on PATH plus a hand-written harness. Failure paths need a stub script each |
| Lint and format | ruff 0.17.5 with `target-version = "py39"` [devtools-08, devtools-11] | ShellCheck 0.11.0 has no bash-3.2 mode [devtools-37]; shfmt 3.14.1 [devtools-05]; plus a denylist grep |
| Timeouts, signals, cleanup | `subprocess` timeouts, `try/finally` (always detach images, release locks) | Background-plus-kill loops, as in `.spike/run-snap.sh` |
| Longevity | CLT Python is 3.9.6 [devtools-38], and upstream 3.9 is end-of-life [rel-08]. Apple warns bundled runtimes may go [plat-30] | bash 3.2 is frozen but present. shasum is a Perl script [plat-30] |
| CI | `/usr/bin/python3` 3.9.6 on macos-15, macos-26 and xcode-27 runners [devtools-22, devtools-23, devtools-25] | bash 3.2.57 on every image [devtools-24] |

**Choice: (i).** These reasons decide it from the reliability angle:
1. Path handling is the most common user-facing failure, and only (i) can do it without shell evaluation.
2. Every failure path the brief names needs a unit test with stubbed commands. In (i) that is one fake runner;
   in (ii) it is dozens of stub scripts.
3. PE inspection, plist and JSON manifests, and DMG trailer parsing all need binary parsing, and the standard
   library already has it.

The CLT is required by the bootstrap deliverable anyway, so (i) adds no new hands-on step.

How the longevity risks are handled:
- Code stays within 3.9 syntax and stdlib, avoiding modules removed in 3.12 and 3.13 (`distutils`, `imp`,
  `pipes`).
- CI also runs the unit tests on the newest toolcache Python, 3.14 [devtools-24].
- Downloads use curl, never urllib (LibreSSL 2.8.3 has no TLS 1.3) [devtools-38, devtools rec 5].
- Stage 0 keeps a shell "doctor-lite" that still explains the next step when Python is missing.

### 2.2 Stage 0 rules (`setup.sh`, `bin/gameport`)

- `#!/bin/sh` and `set -eu`, with no bashisms. If started by zsh (`$ZSH_VERSION` set) it re-execs `/bin/sh`.
- Linted with `shellcheck -s sh`. Tested under `/bin/sh` (bash 3.2 in sh mode), `/bin/dash` and `/bin/bash`
  [rel-13].
- System tools are called by absolute path only, so Homebrew's GNU tools or a user PATH cannot shadow them. Two
  examples: GNU `cp` has no clonefile `-c`, and Homebrew's mingw-w64 GCC owns `x86_64-w64-mingw32-gcc` on PATH
  [devtools-18].
- Python is located without ever touching the shim: `dev=$(/usr/bin/xcode-select -p)`, then
  `$dev/usr/bin/python3`, which must exist and report 3.9 or later. Only then does it run
  `exec "$dev/usr/bin/python3" -I -B "$lib/gameport_main.py" "$@"`. `-I` ignores `PYTHON*` variables and the user
  site. Homebrew uses the same guard idea [plat rec 4].
- Test seam: when `GAMEPORT_TEST_MODE=1`, every tool path is prefixed with `$GAMEPORT_TEST_SYSROOT`. A Tier A test
  asserts that this is ignored when test mode is off.

### 2.3 Python CLI rules

- **Runner seam.** `gameport/runner.py` is the only code that starts processes. It takes an argv list, an explicit
  env (§7.3), a timeout, a cwd and an optional stdin, and logs argv, rc and duration.
- **Errors.** A `GameportError(code, message, next_step, evidence)` is raised. The top-level handler prints it and
  exits with its code. Any other exception means exit 1 and a pointer to the log.
- **Output contract** [claudecode-40]:
  - stdout carries data. With `--json` that is exactly one JSON object (§5.3).
  - stderr carries human messages and progress.
  - The CLI never prompts unless stdin is a TTY and `--non-interactive` is absent. Claude Code's Bash tool has no
    TTY, so hands-on codes come back to the skill.
- **Writes.** JSON goes to a temp file, then `fsync`, then `os.replace`. Staging dirs live in `$ROOT/tmp` on the
  same volume, so publishing is an atomic rename.
- **Locks.** `fcntl.flock`: an exclusive lock on `state/locks/global.lock` for setup, runtime, gptk and uninstall,
  and per-bottle locks (exclusive to mutate, shared to launch). The kernel releases a lock when its holder dies.
- **Deletes.** Only `safe_remove(path)` deletes. It checks that the realpath is inside `$ROOT`, or that the path is
  an owned external entry in the manifest. It `lstat`s and removes symlinks themselves without following them, and
  refuses mount points. A Tier A test deletes a bottle whose `dosdevices/z:` points at a fixture "root" and checks
  that the target survives.

### 2.4 Repository layout

```
setup.sh                         stage 0 (POSIX sh): host checks, sudo grouping, CLT, then exec stage 1
bin/gameport                     sh shim: safe python lookup, exec lib/gameport_main.py
lib/gameport_main.py             adds its own dir to sys.path (needed under -I), calls gameport.cli.main
lib/gameport/                    stdlib-only package
  cli.py errors.py runner.py sysbin.py steps.py state.py fsutil.py log.py
  host.py download.py pins.py runtime.py gptk.py dmg.py bottle.py env.py
  installer.py pathinput.py inspect/{pe.py,rules.py,awacy.py,verdict.py}
  settings.py recipe.py launcher.py diagnose.py doctor.py store_steam.py uninstall.py
share/gameport/                  data, not code
  pins.json exit-codes.json signatures.json settings.json engines.json markers.json
  rules/steamdb-rules.ini        (MIT, pinned commit; THIRD_PARTY.md)
  data/awacy-games.json          (MIT, pinned commit)
launcher/stub.c                  Finder launcher stub (built locally with the CLT's clang)
testprogs/                       d3d11_smoke.c d3d12_smoke.c mf_smoke.c winlist.c common.{c,h} build.sh
recipes/                         shareable recipes (no game content, no personal paths)
tests/{unit,stage0,fixtures,stubs}/
tools/{verify.sh,lint.sh,fetch-dev-tools.sh,check_docs.py,check_skills.py,scan_repo.py,py}
.claude/skills/gameport-*/SKILL.md (+ references/)   .claude/settings.json (deny rules)
Makefile (verify → tools/verify.sh)   README.md   CLAUDE.md   THIRD_PARTY.md   LICENSE (MIT)
```

`gameport setup` installs a copy of `lib/` and `share/` into `$ROOT/app/<version>/`. Finder launchers therefore
keep working if the checkout moves or is deleted (§10.2).

---

## 3. Components: source, pin, verification

| Component | Install source | Pin | Verification | Owned / removal | Failure codes |
|---|---|---|---|---|---|
| Command Line Tools | headless marker method plus `softwareupdate -i <label>` under sudo, time-limited [plat-11]; fallback `xcode-select --install` (GUI, Agree/Disagree) [plat-14] | Apple's current; record `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables` | `xcode-select -p`; `$dev/usr/bin/python3` ≥ 3.9; the marker route is unproven on 27.3 [plat-15] | system; never removed | 10, 11, 42 |
| Rosetta 2 | `softwareupdate --install-rosetta`, with `--agree-to-license` only after explicit acceptance [plat-17] | Apple | `arch -x86_64 /usr/bin/true` rc 0, receipt `com.apple.pkg.RosettaUpdateAuto`, `libRosettaRuntime` file [plat-18]. Re-checked on every run, because a major upgrade removes it [plat-16] | system; never removed | 10, 12, 41 |
| Homebrew | adopt an existing `/opt/homebrew/bin/brew`; otherwise `Homebrew.pkg` | `https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg`, 155,283,700 B, sha256 `8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789` [plat-12, rel-19] | sha256; `pkgutil --check-signature` shows Developer ID Installer, Team ID 927JGANW46; `spctl -a -t install` rc 0; never `xcrun stapler` [plat-12, plat-44]. The first `brew` run fetches portable Ruby [plat-12] | owned only if gameport installed it; never auto-removed (uninstall prints Homebrew's own instructions) | 10, 43, 51, 52 |
| winetricks (+ cabextract, p7zip) | homebrew/core formula [plat-09]; **no taps** | version recorded (20260125 today); `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1` in gameport's brew calls only [plat-54]. Formulae cannot be pinned to an exact version; doctor reports drift | Homebrew's bottle checksums; optional `HOMEBREW_VERIFY_ATTESTATIONS` [plat-09] | owned only if newly installed; removed only with `uninstall --remove-brew-formulae` | 43, 82 |
| Wine runtime R1 | `https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz`; mirror `https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz` [rt-13] | 479,015,992 B, sha256 `08ffabd7…8818` (full value in §1) [rt-13] | size, sha256 (hashlib), equality with the `.sha256` asset; layout check [rel-18]; `wine --version` = `wine-11.19`; export gates (§6.5); mono and gecko present [rel-18]; no quarantine [rt-49] | owned | 50, 51, 56, 57 |
| GPTK libraries | **only the user's own image**; gameport cannot fetch it [gptk-02] | recorded, not pinned: `CFBundleShortVersionString`, `SourceVersion`, `BuildVersion`, DMG sha256 (info only, since Apple re-publishes under the same name) [gptk-10, gptk-25] | Apple code requirement per Mach-O, arch, layout, symlinks, byte-identical copy (§6.4) | owned copies | 13, 14, 16, 22, 52, 54, 55, 89 |
| llvm-mingw (builds the helpers) | `https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz` | sha256 `66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c` [devtools-16]; move to 20261117 only after a `-Werror` rebuild and re-run [devtools rec 2] | sha256; invoked by absolute path [devtools rec 3]; ~785 MB extracted, ~217 MB prunable [devtools-48] | owned; `--prune-toolchain` | 50, 51 |
| gp-* helpers | built from `testprogs/` | toolchain pin plus a source tree hash | `-Wall -Wextra -Werror` (as the existing build); the selftest runs them | owned | 85 |
| Finder launcher stub | `launcher/stub.c` built with the CLT's clang | source hash | `codesign -s -`, then `codesign --verify --strict` | owned | 87 |
| Detection data | vendored: SteamDB rules.ini @`243cf74192` [compat-10]; AWACY games.json @`6c26305efc` [compat-01]; Detect It Easy heuristics ported from a pinned commit [compat-56] | commit + sha256 in THIRD_PARTY.md | a Tier A test compiles all 401 rules on 3.9 after the three substitutions [compat-48] | repo | — |
| osslsigncode (optional) | homebrew/core 2.16; bottle exists for macOS 27 only [devtools-27, stores-47] | version recorded | `-CAfile` and `-TSA-CAfile` = `code_signing_ca.pem` @`6631a5f10b2c2dfde39a332e59dab4dfaa4a8e62`, sha256 `51fdd262ac181824c46dd94a2d5fb252e557973fef83fb971019aa090ff7d4f6` [devtools-50]; explicit CRL policy [stores-46] | owned if installed | warning only |
| Steam installer (optional) | `https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe`; akamai and cloudflare fallbacks [stores-01] | sha256 `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb` [stores-02] | allowlisted sha256; optional Authenticode signer `CN=Valve Corp.` (never pin the leaf) [stores-03, stores-40] | cached; installed into the store bottle | 51, 101 |
| CrossOver (optional F2) | the user's existing app only; gameport never downloads or installs it | version from Info.plist | `codesign --verify --strict` (Developer ID, CodeWeavers) [gptk-23]; quarantine check | never owned | 15 |
| Dev tools (Tier A only) | ShellCheck v0.11.0, shfmt v3.14.1, ruff 0.17.5 GitHub assets | digests [devtools-02, -03, -06, -07, -08, -09] | `shasum -a 256 -c` [devtools rec 2] | `.tools/` (git-ignored) | — |

Download rules for everything that does not come through Homebrew:
- The command is `/usr/bin/curl -fL --proto '=https' --tlsv1.2 --retry 5 --retry-delay 5 --connect-timeout 20
  --speed-limit 1024 --speed-time 60 -C - -o $ROOT/cache/downloads/<sha256>.part <url>`.
- The size is checked, then the sha256. A match is renamed to `<sha256>`. A mismatch is deleted and exits 51.
- A network failure keeps the `.part` file for resume and exits 50.
- HTTP-only mirrors are never used. CrossOver's own tie for Steam points at `http://` [stores-43]; gameport uses
  the https CDN URL.

---

## 4. State layout, install manifest, uninstall

### 4.1 Root

The default is `~/Library/Application Support/gameport`. `--root DIR` or `GAMEPORT_ROOT` overrides it.

The root is refused with exit 45 when any of these holds:
- It is not on a local APFS or HFS+ volume. The check is `diskutil info -plist` on its mount, which catches exFAT
  (inference: no symlinks for `dosdevices`) and network volumes.
- It sits under `~/Library/Mobile Documents`, `~/Desktop` or `~/Documents`, which iCloud may sync or evict
  (inference).
- It sits inside `$REPO`, because the checkout may be deleted.
- It contains a newline.

Spaces are allowed: the default contains one, and Tier A runs the whole suite with a root containing a space and
non-ASCII characters. Windows programs never see the unix root path; they see `C:\…`.

```
$ROOT/
├── layout.json                       {"layout": 1}; migrations journaled, refuse newer (90)
├── bin/gameport                      stable shim used by launchers → app/current
├── app/<cli-version>/{lib,share}/    installed CLI copy; app/current -> <cli-version>
├── defaults.json                     default runtime flavour for new bottles
├── state/
│   ├── manifest.json                 install manifest (4.2)
│   ├── journal/<op-id>.jsonl         one line per step event: begin/done/failed/skipped
│   ├── history.jsonl                 runtime/GPTK switches (rollback source)
│   ├── licenses.json                 GPTK SLA acceptances: text sha256, time, "prompt"|"flag", image sha256
│   ├── host.json                     last macOS build seen, Rosetta state, GUI session type
│   └── locks/global.lock
├── cache/
│   ├── downloads/<sha256>[.part]     content-addressed, resumable
│   ├── xdg/{cache,data,config}/      XDG_* for every Wine and winetricks call (7.3)
│   └── gst/<flavour>/registry.x86_64.bin
├── toolchains/llvm-mingw-20261104-ucrt-macos-universal/
├── helpers/<toolchain>-<srchash>/gp-{d3d11-smoke,d3d12-smoke,mf-smoke,winlist}.exe
├── runtimes/
│   ├── base/winecx-gptk-4.8.3/       pristine extract, read-only perms (~1.4 GB) [rel-22]
│   └── assembled/winecx-gptk-4.8.3+gptk-4.0b3-33039000000000.1/ and …+none/  (APFS clones + overlay)
├── gptk/4.0b3-33039000000000.1/      pristine redist/lib + License.rtf, Read Me.rtf, Acknowledgements.rtf + import.json
├── bottles/<bottle-id>/{bottle.json,prefix/,changes/,snapshots/,cache/{dxvk,dxmt},exchange/,.lock}
├── games/<game-id>/{recipe.json,local.json}   local.json = source path, bottle id, launcher path; never exported
├── logs/{setup,cli}/<UTC>-<cmd>.log and logs/games/<game-id>/<UTC>/ (+ latest symlink)
├── mnt/<op-id>/                      private read-only mount points
└── tmp/                              staging (same volume → atomic rename)
```

Some things live outside the root. Each one is a manifest entry:
- **Launchers:** `~/Applications/gameport/<Title>.app`, or `--launcher-dir`.
- **D3DMetal's shader cache:** `$(getconf DARWIN_USER_CACHE_DIR)/d3dm/<GAME_NAME>/shaders.cache`. No variable
  moves it [gptk-39, perf-32]. It is recorded as "external, created by D3DMetal, offered for cleanup". Whether
  `GAME_NAME` is the exe basename is still open [perf open q 9].
- **Optional PATH block:** only with `setup --add-to-path`. It is a marked block in `~/.zprofile`, backed up first.

Transient, never ours: Wine's server dir in `/tmp/.wine-<uid>`, and Rosetta's AOT cache in `/private/var/db/oah`
[unity-60].

### 4.2 Manifest format

```json
{
  "schema": "gameport.manifest/1",
  "root": "<absolute root>",
  "entries": [
    {"id": "runtime:winecx-gptk-4.8.3", "kind": "dir", "path": "runtimes/base/winecx-gptk-4.8.3", "owned": true,
     "source": {"url": "https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz",
                "sha256": "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818", "size": 479015992},
     "verified": {"at": "2026-11-18T20:00:00Z", "checks": ["sha256", "layout", "exports", "no-quarantine"]},
     "step": "runtime.install"},
    {"id": "gptk:4.0b3-33039000000000.1", "kind": "dir", "path": "gptk/4.0b3-33039000000000.1", "owned": true,
     "source": {"image_sha256": "afa311da…c1d", "license_sha256": "5abb2d05…18c8"}},
    {"id": "brew:winetricks", "kind": "brew-formula", "version": "20260125", "owned": true, "preexisting": false},
    {"id": "system:rosetta", "kind": "system", "owned": false, "note": "ensured, never removed"},
    {"id": "launcher:desperados-iii-demo", "kind": "app-bundle", "path": "~/Applications/gameport/Desperados III Demo.app",
     "owned": true, "tree_sha256": "…", "bundle_id": "local.gameport.desperados-iii-demo"},
    {"id": "external:d3dm-cache", "kind": "external-cache", "path": "<DARWIN_USER_CACHE_DIR>/d3dm", "owned": false,
     "cleanup": "offer"}
  ]
}
```

Rules for the manifest:
- Entries are appended after a step's verify passes, never before.
- `preexisting: true` marks something gameport found and adopted (Homebrew, winetricks, CrossOver). Adopted things
  are never removed.
- `doctor --deep` re-runs each entry's `verified.checks`.

### 4.3 Uninstall semantics

`gameport uninstall [--dry-run] [--delete-bottles] [--keep-cache] [--remove-brew-formulae] [--yes --confirm uninstall]`

1. Take the global lock (91 if busy). If any bottle's wineserver runs, exit 92. `--stop` is offered; it shuts games
   down cleanly first (§10.3).
2. Print the removal plan from the manifest. `--dry-run` stops here with exit 0.
3. Non-interactive runs without `--yes --confirm uninstall` exit 20. Interactive runs ask the user to type
   `uninstall`.
4. Remove launchers. A launcher is removed only if its Info.plist key `GameportGameId` and its `tree_sha256` match.
   If the user changed it, it is skipped and listed (94).
5. Bottles hold saves (saves land in the prefix [spike-notes]). **They are kept by default.**
   - `--delete-bottles` asks again per bottle, by typing its id, or needs `--confirm <id>` per bottle.
   - Kept bottles stay in place. The root is reduced to `bottles/` plus a README.
6. Remove runtimes, GPTK copies, helpers, toolchains, caches (unless `--keep-cache`), `app/` and `state/`, all
   through `safe_remove`.
7. External caches: list the `d3dm/<name>` dirs whose mtime is after the root was created and ask about each.
8. Homebrew formulae marked `owned`: only with `--remove-brew-formulae`, and only formulae nothing else depends on
   (`brew uses --installed`). Otherwise print the command.
9. Never touched: Homebrew itself, the CLT, Rosetta, CrossOver, Whisky, Steam libraries and existing Wine prefixes.
   Print where each one's own uninstall instructions are.
10. Remove the `~/.zprofile` block if setup added it, matching the exact markers.
11. Exit 0, or 95 with the list of what is left.

---

## 5. CLI command tree and exit codes

### 5.1 Commands

Global flags: `--root DIR`, `--json`, `--non-interactive` (implied when stdin is not a TTY), `--verbose`,
`--log-file F`, and `--version`. Every mutating command also takes `--dry-run`.

```
setup        [--dry-run|--check] [--repair] [--gptk PATH|--no-gptk] [--accept-gptk-license]
             [--accept-rosetta-license] [--no-homebrew] [--skip-selftest] [--prune-toolchain]
             [--add-to-path] [--yes]
doctor       [--deep] [--strict] [--check ID...]
uninstall    [--dry-run] [--delete-bottles] [--keep-cache] [--remove-brew-formulae] [--stop] [--yes --confirm uninstall]
runtime      list | install [ID] [--archive FILE] | verify [ID] [--deep] | use ID (--default|--bottle B)
             | rollback (--default|--bottle B) | remove ID [--yes --confirm ID] | add-crossover [--app PATH]
gptk         find | license --show [PATH] | import [PATH] [--accept-gptk-license] [--no-switch] | list
             | verify [VER] [--repair] | use VER (--default|--bottle B) [--no-selftest]
             | rollback (--default|--bottle B) | remove VER [--yes --confirm VER]
selftest     [--flavour F] [--api d3d11|d3d12|mf|all] [--require-d3dmetal] [--keep-bottle] [--warmup]
path         normalize (--raw STRING | --stdin)
inspect      (PATH | --raw STRING) [--fail-on blocked|warn]
port         (PATH | --raw STRING) [--name TITLE] [--exe RELPATH] [--in-place] [--allow-foreign-source]
             [--interactive-installer] [--installer-type inno|nsis|msi] [--backend auto|d3dmetal|dxmt|dxvk|wined3d]
             [--recipe FILE] [--no-launcher] [--verify-copy] [--require-visual] [--resume GAME] [--yes]
game         list | info G | launch G [--diagnose] [--test] [--timeout S] | stop G | logs G [--last]
             | confirm G --main-menu yes|no | files G (list|restore)
tune         G show | G set KEY=VALUE | G unset KEY | G revert [--last] | G history
diagnose     G [--run latest|<UTC>]
bottle       list | info B | deps B add VERB | snapshot B | restore B SNAPSHOT | kill B | delete B [--yes --confirm B]
recipe       show G | validate FILE | export G [--to DIR]
launcher     create G [--dir DIR] | verify [G] | rebuild (G|--all) | remove G
store        steam install | steam start | steam status | steam stop | steam adopt APPID
```

`--` ends option parsing, so a path that starts with `-` is safe. `port` and `inspect` accept exactly one path.

### 5.2 Exit codes (single source of truth: `share/gameport/exit-codes.json`)

Codes 64–78 are deliberately unused, because sysexits(3) gives them other meanings [rel-12]. 126 and 127 are left
to the shell. Stage 0 uses the same numbers for its subset (2, 10, 11, 40, 42, 44, 45, 50, 51), and a Tier A test
checks that the docs, `errors.py` and the stage-0 constants agree.

| Code | Name | Class | Raised when | Exact next step printed |
|---|---|---|---|---|
| 0 | OK | — | success (also a printed `--dry-run` plan) | — |
| 1 | INTERNAL | bug | unexpected exception | log path, plus "please report" |
| 2 | USAGE | input | bad flags or arguments | `gameport <cmd> --help` |
| 3 | PENDING | check | `--check` found steps to run | rerun without `--check` |
| 10 | NEEDS_ADMIN | hands-on | root step but `sudo -n true` fails, no TTY, or not in admin (dseditgroup rc 67) [plat-33, plat-34] | "Run `./setup.sh` in Terminal; it asks for your password once" (or set `SUDO_ASKPASS`) |
| 11 | NEEDS_CLT_INSTALL | hands-on | CLT missing; headless install unavailable or failed; dialog opened [plat-11, plat-14] | "Click Install, accept, wait, then run `./setup.sh` again" |
| 12 | NEEDS_ROSETTA_LICENSE | hands-on | Rosetta missing and no acceptance | `./setup.sh --accept-rosetta-license`, or `softwareupdate --install-rosetta` yourself [plat-17] |
| 13 | NEEDS_GPTK_IMAGE | hands-on (Apple sign-in) | no image found (§6.8) | Apple page steps [gptk-01, gptk-02, gptk-05], then `gameport gptk import <dmg>` |
| 14 | NEEDS_GPTK_LICENSE | hands-on | SLA not accepted or declined | `gameport gptk license --show <dmg>`, then the prompt or `--accept-gptk-license` |
| 15 | NEEDS_GATEKEEPER_APPROVAL | hands-on (Gatekeeper) | the optional CrossOver.app is quarantined or blocked | open it once from Finder; else System Settings > Privacy & Security > Open Anyway [plat-27] |
| 16 | NEEDS_FILES_ACCESS | hands-on (privacy) | EPERM on a TCC-protected place (~/Downloads, ~/Desktop, ~/Documents, removable or network volumes) [plat-36] | allow the terminal app in Privacy & Security > Files & Folders, or move the game |
| 17 | NEEDS_SCREEN_RECORDING | hands-on (privacy) | a visual proof was requested and `CGPreflightScreenCaptureAccess` is false [spike-notes, plat-38] | grant Screen & System Audio Recording to the named app |
| 18 | NEEDS_STORE_SIGN_IN | hands-on (store) | the Steam sign-in window is up (§12) | "Sign in in the Steam window; then `gameport store steam status`" |
| 19 | NEEDS_INSTALLER_INTERACTION | hands-on | unknown installer type, or a silent run stalled on a visible dialog | `gameport port --interactive-installer -- '<path>'` in Terminal |
| 20 | NEEDS_CONFIRMATION | hands-on | destructive action in a non-interactive run | rerun with `--yes --confirm <id>` |
| 21 | NEEDS_PATH | input | `port` or `inspect` without a path, non-interactive | "Pass the game folder or installer: drag it from Finder into Terminal" |
| 22 | NEEDS_CHOICE | input | several main exes, images or installers; candidates in JSON | `--exe <relpath>` or an explicit image path |
| 23 | NEEDS_VISUAL_CHECK | hands-on | automatic checks passed and `--require-visual` was given | `gameport game confirm <id> --main-menu yes\|no` |
| 24 | NEEDS_OPT_IN | input | source inside a foreign bottle, Steam library or other prefix; or a per-game change needs copy mode | `--allow-foreign-source` (always copies) |
| 30 | PATH_NOT_FOUND | path | no interpretation of the input exists (all tried ones are listed) | check the path |
| 31 | PATH_UNSUPPORTED | path | `.app`, `.dmg`, `.iso`, archives, a `.bin` installer part, a Windows path | type-specific hint (mount or extract first; pass `setup_*.exe`; give the macOS path) |
| 32 | PATH_NO_PERMISSION | path | EACCES (POSIX permissions) | `ls -ld` hint |
| 33 | PATH_FORBIDDEN | path | `/`, the home folder itself, `/Applications`, `/System`, `$ROOT` or a gameport bottle; more than 200,000 files | give the game's own folder |
| 34 | NO_WINDOWS_GAME | path | no PE executable in scope | — |
| 35 | VERDICT_BLOCKED | verdict | Riot Vanguard, EA Javelin, Ricochet, or AWACY "Denied" [compat rec 3] | explanation; no bypass ever [compat rec 4] |
| 36 | SOURCE_CHANGED | copy | file count or bytes differ after the copy (source changing) | close what updates it and rerun |
| 37 | INPLACE_CONFLICT | copy | a per-game file change was requested on an in-place game | re-port in copy mode |
| 38 | GAME_UNSUPPORTED | verdict | ARM64 PE or 16-bit/DOS executable | — |
| 40 | HOST_UNSUPPORTED | host | not arm64; macOS < 15 [gptk-28, plat-12]; run as root (refused like Homebrew [plat-10]); no Aqua session for a GUI step [rel-15] | — |
| 41 | ROSETTA_UNAVAILABLE | host | install failed, or still missing afterwards | `softwareupdate --install-rosetta` output in the log |
| 42 | CLT_UNAVAILABLE | host | CLT or python3 still missing after an install attempt | `xcode-select --install` |
| 43 | HOMEBREW_FAILED | host | brew missing or broken, or a formula install failed | `brew doctor`; or `--no-homebrew` |
| 44 | DISK_SPACE | host | pre-check failed or ENOSPC | free N GB on volume X |
| 45 | ROOT_UNSUITABLE | host | §4.1 rules | choose `--root` on a local APFS volume |
| 50 | NETWORK | download | curl failed after retries; the `.part` file is kept | rerun to resume |
| 51 | CHECKSUM_MISMATCH | trust | size or sha256 differs from the pin | partial deleted; rerun; report if repeated |
| 52 | SIGNATURE_INVALID | trust | Apple requirement fails (codesign rc 1 or 3 [rel-11]); pkg signer or team wrong; Authenticode invalid | never imported; re-download from Apple |
| 53 | QUARANTINE_BLOCKED | trust | a quarantined executable under `$ROOT` does not match its manifest hash | `gameport setup --repair` |
| 54 | GPTK_IMAGE_INVALID | trust | not an evaluation-environment image, unexpected layout, version not 4.x, nested image missing, or a Safari `.download` partial | re-download |
| 55 | IMAGE_ATTACH_FAILED | trust | `diskutil image attach` and the hdiutil fallback both failed | re-download (corrupt or incomplete) |
| 56 | RUNTIME_INCOMPATIBLE | trust | ntdll lacks `__wine_unix_call_dispatcher`, winemac lacks `_macdrv_functions`, wrong arch, or mono/gecko missing | use a pinned gptkCapable runtime |
| 57 | UNPINNED_ARTIFACT | trust | `--archive` file is not in `pins.json` | — |
| 80 | WINE_FAILED | ops | wineboot or wineserver error | log excerpt plus `gameport bottle info` |
| 81 | INSTALLER_FAILED | ops | installer error code (e.g. Inno 1, 3, 4, 7, 8; 2 or 5 means cancelled [rel-02]) or no new exe | log path; `--interactive-installer` |
| 82 | DEPENDENCY_FAILED | ops | a winetricks verb failed | winetricks log |
| 83 | LAUNCH_FAILED | ops | game exited early with a failure signature, or no window before the deadline | `gameport diagnose <id>` |
| 84 | RENDER_UNPROVEN | ops | d3dmetal required, but the two-signal proof failed (§14.6) | `gameport diagnose <id>` |
| 85 | SELFTEST_FAILED | ops | a D3D11, D3D12 or MF smoke failed | `gameport selftest --api X --keep-bottle` |
| 86 | TIMEOUT | ops | a deadline passed (installer, wineboot, Steam bootstrap) | rerun to resume |
| 87 | LAUNCHER_FAILED | ops | clang, codesign or Info.plist write failed | — |
| 88 | FILE_CHANGE_FAILED | ops | a reversible move or restore failed its hash check | `gameport game files <id> list` |
| 89 | COPY_VERIFY_FAILED | ops | a GPTK, runtime or game copy does not match its source | staging discarded; rerun |
| 90 | STATE_INVALID | state | manifest or journal unreadable, or a newer layout | `gameport doctor --deep` |
| 91 | LOCKED | state | another gameport operation runs | wait |
| 92 | BOTTLE_BUSY | state | the bottle's wineserver is up (`wineserver -k0` probe [stores-27]) | quit the game, or `gameport game stop` |
| 93 | NOT_FOUND | state | unknown game, bottle, runtime or version id | `… list` |
| 94 | CONFLICT | state | target exists and is not gameport-owned, or is still in use | — |
| 95 | UNINSTALL_INCOMPLETE | state | some entries remain | list |
| 100 | STORE_RUNTIME_UNSUPPORTED | store | Steam route on a runtime other than winecx-gptk ≥ 4.8.3 or CrossOver 26 [stores rec 1] | — |
| 101 | STORE_INSTALL_FAILED | store | `SteamSetup.exe /S` left no `steam.exe` or `uninstall.exe` [stores rec 4] | log |
| 102 | STORE_BOOTSTRAP_FAILED | store | webhelper crash loop or no sign-in window by the deadline [stores-32] | the retry ladder (§12) |
| 130 / 143 | INTERRUPTED / TERMINATED | signal | SIGINT or SIGTERM: images detached, lock released, journal marked | rerun to resume |

`doctor` exits with the code of the **first failing check in dependency order** (host, CLT, Rosetta, Homebrew,
runtime, GPTK, helpers, bottles, launchers). The JSON lists every check, so a skill always gets one next step at a
time. Warnings do not fail unless `--strict` is given.

### 5.3 JSON envelope and message shape

```json
{"ok": false, "code": 13, "name": "NEEDS_GPTK_IMAGE", "step": "gptk.discover",
 "message": "No Game Porting Toolkit image was found in ~/Downloads or /Volumes.",
 "next_step": {"text": "Sign in at the URL, click 'Download the evaluation environment for Windows games', then import it.",
               "url": "https://developer.apple.com/games/game-porting-toolkit/",
               "command": "gameport gptk import ~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg"},
 "log": "<root>/logs/cli/2026-11-18T20-00-00Z-setup.log", "data": {}}
```

Human output always has four lines: **what failed**, **evidence** (rc and a short log excerpt), **next step**
(command or UI path), and **docs** (`README.md#exit-13`).

### 5.4 doctor checks

Each check reports `id`, `status` (ok, warn, fail or skip), `version`, `source` and `next_step`:

| Check | What it looks at |
|---|---|
| `host.macos` | Warn on 28 or later (Rosetta games-only [plat-19]); on betas, show `game-test-tool status` [plat-20] |
| `host.arch` | arm64 |
| `host.memory` | Warn below 16 GB [gptk-28] |
| `host.session` | Aqua [rel-15] |
| `host.disk` | free space on the root's volume |
| `root.fs` | §4.1 rules |
| `clt` | `xcode-select -p` and the CLT version |
| `python` | version ≥ 3.9 |
| `rosetta` | the three checks in §3 [plat-18] |
| `homebrew` | version and prefix |
| `winetricks` | version |
| `runtime.<id>` | sha256 recorded, key files, exports, no quarantine, `wine --version` |
| `gptk.<ver>` | `codesign -R` re-run, symlinks, hash manifest, licence acceptance on record |
| `flavour.<id>` | overlay equal to the pristine copy; last selftest result and date |
| `helpers` | built gp-* exes present |
| `gstreamer.<flavour>` | isomp4, an H.264 decoder and an AAC decoder present [unity rec 1] |
| `bottles.<id>` | pin valid, shell folders are real dirs, winemenubuilder disabled, no stale server |
| `launchers.<id>` | signature valid, root path valid, tree hash unchanged, no quarantine |
| `privacy` | Screen Recording state via the read-only JXA preflight [plat-38] (info) |
| `host.upgrade` | macOS build changed since last run: re-check Rosetta [plat-16], suggest `selftest --warmup` |

---

## 6. GPTK import

### 6.1 Discovery (never a disk search)

`gameport gptk import [PATH]`. PATH may be a `.dmg`, a mounted volume or a folder that contains `redist/lib`.

Without PATH, it looks in exactly two places, both non-recursive:
- **`~/Downloads`, top level only**, matching `Evaluation_environment_for_Windows_games_*.dmg` and
  `Game_Porting_Toolkit_*.dmg` [gptk-05].
- **`/Volumes/Evaluation environment for Windows games*`**: volumes the user mounted in Finder, which also showed
  them the SLA [gptk-06].

What it does with the results:
- **One match** is used.
- **Several matches** prompt in an interactive run. A non-interactive run exits 22 and lists them with version
  guesses from the file names.
- **Safari partials** (`*.download`, Safari's in-progress suffix; inference) are rejected with 54.
- **EPERM on ~/Downloads** exits 16 (TCC Files & Folders [plat-36]). The fallback is an explicit path, or mounting
  the image in Finder.

### 6.2 Nested images

Only the standalone evaluation-environment DMG has a confirmed layout [gptk-05, gptk-08]. For a full-toolkit image:
1. Mount the outer image read-only.
2. If `redist/lib` sits at its root, use it.
3. Otherwise look at the outer volume's top two levels for `Evaluation environment*.dmg` and mount that, one level
   of nesting at most. This route is best-effort and unverified for 4.0b3 [gptk-06].

Never show or record the Apache-2.0 file a full-toolkit image may carry [gptk-07, gptk rec 2]. The licence of
record is the evaluation environment's.

### 6.3 Licence: show, then accept explicitly, then mount

1. Read the SLA from the DMG itself, **before mounting**: the UDIF `koly` trailer plist holds `'RTF ' 5002 "English
   SLA"` [gptk-29, gptk-41, gptk-47]. `hdiutil udifderez` fails while an image is attached; the trailer read works
   [gptk-47].
2. Render it with `textutil -convert txt -stdout` (a real binary [rel-14]) and page it on a TTY.
3. Compare its sha256 with any acceptance already in `state/licenses.json`. A different text always re-prompts.
   The known text is `5abb2d05…18c8` [gptk-29].
4. Accept in one of two ways:
   - an interactive prompt where the user types `accept`;
   - `--accept-gptk-license`, explicitly. In a skill that means only after the user saw the text and said yes in
     AskUserQuestion (§13).
   Anything else exits 14. Acceptance is **never** assumed, and hdiutil cannot be relied on to prompt: it mounted
   this image silently with stdin from `/dev/null` [plat-32].
5. Record `{license_sha256, image_sha256, accepted_at, via}`.

### 6.4 Mount, verify, copy

- **Mount.** `diskutil image attach --readOnly --nobrowse --mountPoint $ROOT/mnt/<op> <dmg> </dev/null`, with a
  120 s timeout [rel-10, gptk-47].
  - Fallback: `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint <dir> <dmg> </dev/null`, which still works
    but prints a deprecation warning [spike-notes, plat-31].
  - Never convert the image to UDTO [plat rec 8].
- **Detach.** In `finally`: `diskutil eject <mountpoint>` (there is no `diskutil image detach` [rel-10]), with
  `hdiutil detach` as fallback. A failed detach is a warning: the mount point is logged and removed next run.
- **Verify on the volume.** Any failure here stops the import, copies nothing and keeps the staging dir only for
  the log:
  1. Layout: `redist/lib/external/{D3DMetal.framework, libd3dshared.dylib}`, `wine/x86_64-windows/` with the 7
     DLLs, and `wine/x86_64-unix/` with the 7 names, each a symlink to `../../external/libd3dshared.dylib`
     [gptk-12, gptk-13]. Otherwise 54.
  2. Version: Info.plist `CFBundleShortVersionString` matches `4.*`. Record `SourceVersion` and `BuildVersion` from
     `version.plist` [gptk-25]. Otherwise 54.
  3. Code requirement: `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple'` on the
     framework, and the same with `com.apple.libd3dshared` on the dylib [gptk-22, gptk-23, rt rec 4]. rc 1 or 3
     means 52 [rel-11]. "Chain ends in Apple Root CA" is never accepted as proof, because Developer ID chains end
     there too [gptk-23].
  4. `spctl -a -t open --context context:primary-signature` accepted, as an extra check [plat-26].
  5. Arch: x86_64 Mach-O header on every Mach-O, parsed in Python with no `lipo` [gptk-26, rt-41]. Otherwise 54.
  6. A hash manifest of the 7 PE DLLs, which the copy is compared against [gptk rec 4].
  7. Optional: `osslsigncode verify` on `nvngx-on-metalfx.dll`, signer Apple Inc. [gptk-24]. A warning only.
- **Copy.** `ditto <vol>/redist/lib/ $ROOT/tmp/<op>/redist/lib/` keeps the symlinks [rt rec 4]. Also copy the
  three RTFs, because §2A says notices must be reproduced on each copy [gptk-31].
- **Re-verify the copy.** Same hashes, same symlinks, and `codesign -R` again in the new location (spike B showed
  it still passes [spike-notes]). A mismatch is 89.
- **Quarantine.** The copies inherit `com.apple.quarantine` from the Safari image [spike-notes]. Only after
  verification: `xattr -drs com.apple.quarantine <copy>` (the flags the Gcenx cask uses [rt-04]). Then make the
  pristine copy read-only and publish it with an atomic rename to `gptk/<ver>-<src>.<build>/`.

### 6.5 Assembly into a runtime flavour (unmodified Apple files)

1. APFS-clone the base runtime: `cp -c -R base/<rt> tmp/<op>/` [rel-09]. `cp -c` falls back to a full copy on its
   own; the free-space pre-check covers that case.
2. Overlay: `ditto gptk/<ver>/redist/lib/ tmp/<op>/Wine/lib/`. This is exactly spike B's assembly, and it never
   follows Apple's `mv wine wine.old`, which would remove Wine's builtins [rt-26].
3. MetalFX names from the Read Me [gptk-15, spike-notes]:
   - `nvngx.dll` is a byte-identical copy of `nvngx-on-metalfx.dll`, so its embedded signature is kept.
   - `nvngx.so` is a symlink to `../../external/libd3dshared.dylib`.
4. Check that every unix bridge is still a symlink [rt-21]. A copy fails with `Failed to dlopen D3DMetal` [rt-21].
5. Export gates, parsed in Python (no `nm` needed) [gptk rec 6]:
   - `x86_64-windows/ntdll.dll` exports `__wine_unix_call_dispatcher`;
   - `x86_64-unix/winemac.so` exports `_macdrv_functions`.
   Otherwise 56. Apple's import tables cannot show this need [rt-38].
6. Never write: interposer copies [rt-23], byte patches [rt-42] or re-signing [gptk-32].
7. Keep the Read Me default: Apple's `d3d10.dll` replaces Wine's builtin d3d10 in this flavour [gptk-43].
   Inspection sends games that import `d3d10.dll` to the `+none` flavour (§8).
8. Warm up (§14.6): gp-mf-smoke builds the GStreamer registry under `cache/gst/<flavour>/` and pays Rosetta's AOT
   cost once [unity rec 1, spike-notes]. Then gp-d3d11-smoke and gp-d3d12-smoke run with the two-signal proof.
9. Publish to `runtimes/assembled/<rt>+gptk-<ver>/`. A failed selftest keeps the flavour but marks it `unproven`,
   and it is not made the default (85).

### 6.6 Side-by-side versions, switch, rollback

- Versions are keyed `4.0b3-33039000000000.1`. "4.0b3" can name more than one build [gptk-25]. Each runtime and
  GPTK pair is its own flavour.
- `gptk use VER --default`:
  1. Assemble the flavour if needed.
  2. Run the selftest in a throwaway bottle (skip only with `--no-selftest`).
  3. Write `defaults.json` atomically and append `{scope, from, to, at}` to `history.jsonl`.
  Existing bottles keep their own pins, so nothing changes under a working game.
- `gptk use VER --bottle B`:
  - Exit 92 if B's wineserver runs.
  - Snapshot B first (APFS clone of `prefix/` to `snapshots/<UTC>-pre-switch`).
  - Change the pin and record history. A Wine-version change triggers Wine's own prefix update on the next start
    (inference; checked in spike B8). The snapshot makes that reversible.
- `rollback` re-applies the previous history entry for that scope, and restores the snapshot when the Wine version
  differs.
- `remove VER`:
  - Exit 94 while any bottle or the default uses VER.
  - Then confirmation (20), then `safe_remove` of the version and its flavours.

### 6.7 Failure table

| Situation | Code |
|---|---|
| No image | 13 |
| Several images | 22 |
| Files & Folders denied | 16 |
| Licence declined or no flag | 14 |
| Attach fails | 55 |
| Not a GPTK evaluation image | 54 |
| Signature or requirement fails | 52 |
| Copy mismatch | 89 |
| Runtime gate fails | 56 |
| Selftest fails | 85 (flavour kept as `unproven`) |
| Ctrl-C | 130; next run detaches stale mounts and discards staging |

### 6.8 Defined behaviour when no image is supplied

- **`setup`** runs every other step: CLT, Rosetta, Homebrew, runtime, helpers, the `+none` flavour and its fallback
  selftest (D3D12 on vkd3d, D3D11 on DXVK).
  - It records `gptk.status = "absent"` and exits **13** with the download steps.
  - A rerun after the download skips the finished steps.
  - `--no-gptk` records an explicit opt-out and exits 0.
- **`port`** stops before creating a bottle and exits 13, unless `--backend dxmt|dxvk|wined3d` was given
  explicitly.
  - With a backend, the recipe records `"graphics.backend": "<x>"` and `"provisional": "gptk-absent"`.
  - After an import, `tune G set graphics.backend=auto` switches the game to D3DMetal as one change.
- **`doctor`** shows `gptk` as a warning, or a failure with `--strict`.
- **A launcher** whose recipe needs d3dmetal shows the code-13 dialog.

---

## 7. Bottles, isolation, copy vs in-place, installers

### 7.1 Bottle model

- One bottle per game by default, so failures, sync mode and settings stay isolated. Store clients get one bottle
  each [stores rec 2].
- A fresh bottle is about 0.6 GB [rel-22]. Windows 10 is Wine's default [perf-25, stores-10].
- The Windows user is `crossover` [spike-notes, unity-24]. Recipes therefore use `%USERPROFILE%`-relative paths,
  never names.
- `bottle.json` holds: `state` (creating, ready, dirty), the flavour pin, `sync`, the isolation policy,
  `created_by: gameport`, the Wine version, and the source fingerprint.

Creation steps, all resumable:
1. Write `state=creating`.
2. `wine wineboot --init` with the env from §7.3; timeout 300 s, measured at 41 s [spike-notes]. Then
   `wineserver -w` (120 s).
3. Isolation (§7.2).
4. Verify:
   - `drive_c/windows/system32` exists;
   - the shell folders are real dirs;
   - `reg query` shows the winemenubuilder override;
   - Tier B only: nothing under `~/.config/menus`, `~/.local/share/applications` or `~/Library/Caches/winetricks`
     is newer than the start marker.
5. `state=ready`.

A failure is 80. On resume, a `creating` bottle is cleared with `safe_remove` and recreated.

### 7.2 Isolation

| Leak | Evidence | Measure |
|---|---|---|
| Shell folders link to the real `~/Documents`, `~/Downloads`, `~/Music`, `~/Pictures` and `~/Videos` | [spike-notes, plat-36] | After wineboot, replace each symlink with a real dir inside the bottle. Every launch preflight re-checks and logs a re-created link. This also avoids Files & Folders prompts [plat rec 10] |
| winemenubuilder writes `$WINEHOMEDIR/.config/menus/applications-merged` and `$WINEHOMEDIR/.local/share/…` (desktop entries, icons, associations) | [rel-05] | `HKCU\Software\Wine\DllOverrides` `winemenubuilder.exe` = `""` (disabled [rel-06]). Defense in depth: host `XDG_DATA_HOME` and `XDG_CONFIG_HOME` under the root, which Wine passes as `WINE_HOST_XDG_*` [rel-05] |
| GStreamer registry in `~/.cache/gstreamer-1.0` | [spike-notes, unity-35] | `GST_REGISTRY_1_0` per flavour, plus `XDG_CACHE_HOME` under the root |
| DXVK writes its state cache into the cwd | [spike-notes] | `DXVK_STATE_CACHE_PATH` and `DXVK_LOG_PATH` → `bottles/<b>/cache/dxvk` [perf rec] |
| DXMT cache | [perf-n10] | `DXMT_SHADER_CACHE_PATH` = absolute `bottles/<b>/cache/dxmt` |
| winetricks cache goes to `~/Library/Caches/winetricks` | [rel-07] | `XDG_CACHE_HOME` under the root |
| `z:` maps to `/`, so the whole Mac is visible to Windows programs | [rel-17] | Policy `standard` keeps `z: → /` (the proven setup). Policy `strict` maps `z:` to `bottles/<b>/exchange/` and becomes the default only if spike A5/B6 shows D3DMetal and the game unaffected. libd3dshared uses `ntdll_get_dos_file_name` [rt-40], so the risk is real (inference) |
| D3DMetal shader cache outside the root | [gptk-39] | tracked (§4.1) |
| Existing prefixes and bottles | — | `WINEPREFIX` is always explicit, so `~/.wine` is never used. CrossOver goes through `CX_BOTTLE_PATH=$ROOT/bottles-cx` [rt-28]. Sources inside CrossOver, Whisky or Steam folders need `--allow-foreign-source` (24) and are always copied |
| Cursor confinement via an event tap needs Accessibility | [plat-47] | never set `UseConfinementCursorClipping=n` |

### 7.3 Environment contract (every Wine, wineserver, wineboot, reg and winetricks call)

Start from an allowlist of host variables: `HOME USER LOGNAME LANG LC_* TMPDIR`, plus
`PATH=/usr/bin:/bin:/usr/sbin:/sbin` (winetricks calls add `/opt/homebrew/bin`). Then set:

| Variable | Value | Fact |
|---|---|---|
| `WINEPREFIX` | `$ROOT/bottles/<b>/prefix` | — |
| `WINEDEBUG` | `fixme-all` by default; `<exe>:+loaddll,+timestamp,+pid` in diagnose mode; stderr to `/dev/null` turns logging off | [perf-28] |
| `WINEMSYNC` | `1` or unset, **the same for every call in a bottle**. Change it only after `wineserver -k` | [perf-18, perf-19] |
| `XDG_CACHE_HOME`, `XDG_DATA_HOME`, `XDG_CONFIG_HOME` | `$ROOT/cache/xdg/{cache,data,config}` | [unity-35, rel-05, rel-07] |
| `GST_REGISTRY_1_0` | `$ROOT/cache/gst/<flavour>/registry.x86_64.bin` | [unity-35] |
| `GST_PLUGIN_PATH`, `GST_PLUGIN_PATH_1_0`, `GST_PLUGIN_SYSTEM_PATH_1_0` | unset (the runtime sets its own) | [unity-46, unity rec 1] |
| `DXVK_STATE_CACHE_PATH`, `DXVK_LOG_PATH`, `DXMT_SHADER_CACHE_PATH` | inside the bottle | [perf-32, perf-n10] |
| game-only variables | from settings (§9), only in the game process's env | [perf rec] |

Rules for everything else:
- **Stripped from the host env:** every `WINE*`, `DYLD_*`, `GST_*`, `DXVK_*`, `DXMT_*`, `D3DM_*`, `MTL_*`,
  `METAL_*`, `CX_*`, `ROSETTA_*` and `MESA_*`.
- **Never written:** `WINEESYNC`, `WINEFSYNC`, `D3DM_VALIDATION`, `D3DM_SHADER_MODEL`, `MESA_GL_VERSION_OVERRIDE`,
  `CX_GRAPHICS_BACKEND` [perf rec], and `METAL_DEVICE_WRAPPER_TYPE`, which Metal.framework itself reads
  [perf-n04].
- **Left unset by default:** `CX_APPLEGPTK_LIBD3DSHARED_PATH` (spike B rendered without it [rt-43]); A/B in spike
  B7 [rt rec 5].
- **Tier A test:** a polluted host env, for example `WINEPREFIX=~/.wine DYLD_INSERT_LIBRARIES=x`, never reaches
  the runner.

### 7.4 Copy (default) vs in-place (`--in-place`)

| | Copy (default) | In-place (opt-in) |
|---|---|---|
| How | `cp -c -R <src>/ prefix/drive_c/Games/<id>/` (clonefile, about 0 s on the same APFS volume; a full copy across volumes [rel-09, spike-notes]) into a staging dir, then rename | `dosdevices/g:` points at the source folder; the exe runs from `G:\` |
| Space pre-check | same volume: 2 GB margin; other volume: source bytes + 2 GB (44) | none |
| Validation | file count and total bytes (36 on mismatch); `--verify-copy` hashes both sides (89) | none |
| The game may write into its own folder | only in the copy | **in the user's folder**; gameport warns before starting |
| Per-game file changes (e.g. disable boot videos) | allowed, reversible, inside the copy | refused (37) |
| Symlinks pointing outside the source | refused unless `--allow-foreign-source` (`cp -R` copies links as links [rel-09]) | same |

gameport never writes to the source in either mode:
- Inspection opens files read-only.
- Installers and their `.bin` parts are cloned into `drive_c/gameport/installers/<id>/` and run from there.
- Tier A runs the whole port flow against a `chmod -R a-w` fixture and compares tree hashes before and after.

### 7.5 Installers

| Type | Detection (read-only) | Silent command (run from the bottle copy) | Success |
|---|---|---|---|
| Inno Setup (GOG offline installers [compat-34]) | Inno setup-data markers in the PE overlay, with rules ported from Detect It Easy (MIT [compat-49]) at a pinned commit. That DIE carries Inno and NSIS rules is an assumption to check at port time | `setup.exe /SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOICONS /DIR="C:\Games\<id>" /LOG="C:\gameport\logs\install.log"` [rel-01] | rc 0 [rel-02] **and** a new main exe under `/DIR` |
| NSIS | manifest "Nullsoft Install System" [stores-06] | `setup.exe /S /D=C:\Games\<id>`; `/D` last, unquoted, absolute [rel-03] | files, not rc (Steam's setup returns 512 in Lutris [stores-07, stores rec 4]) |
| MSI | OLE compound-file magic plus `.msi` | `wine msiexec /i C:\gameport\installers\<id>\x.msi /qn /l*v C:\gameport\logs\msi.log`. Wine's msiexec takes `/i`, `/q[n]`, `/passive` and `/l…` [rel-04]; the `*v` log modifiers are Windows syntax, untested under Wine | new main exe |
| Unknown or InstallShield | — | interactive only: in a TTY run, start the GUI and wait; non-interactive runs exit 19 | new main exe |

- **Multi-part installers.** Only the directory of the given file is listed (not recursively). Files that share
  the installer's stem with `.bin` or `-N.bin` names are shown in the plan and cloned with it. Multi-part GOG
  installers may not be inspectable statically [compat-52]; running them is the supported route.
- **Watchdog.**
  - The deadline is 60 min by default.
  - If `drive_c` stops growing for 5 min while gp-winlist shows a visible window, the installer is waiting on a
    dialog. An interactive run says "An installer window needs you: '<title>'". A non-interactive run exits 19 and
    lists the titles.
  - After the deadline it exits 86. The bottle is marked `dirty`, and `port --resume <id>` reruns the installer.
- **Bundled redists.**
  - Never run DXSETUP or DirectX folders [compat-37, compat-60].
  - Run a bundled `vc_redist*.exe` only when the main exe's import closure needs `msvcp`/`vcruntime` DLLs that the
    bottle lacks [compat rec 8].
  - Skip `UE*PrereqSetup_x64.exe` by default [compat-57].
- **Finding the main exe after install**, in order:
  1. GOG `goggame-*.info` `playTasks[isPrimary]` [compat-34];
  2. new `.exe` files under the `/DIR` we passed (a before/after diff of `drive_c`, excluding `windows/`);
  3. the inspection ranking (§8).
  One candidate is used; several exit 22.
- **Dependencies** (winetricks verbs on an allowlist: `corefonts`, `cjkfonts`, `d3dcompiler_47`, `vcrun2022`):
  - Each install takes a pre-change APFS snapshot of the prefix (`bottle snapshot`) and is recorded in the recipe.
  - `bottle restore` undoes it.
  - Failure is 82, with the winetricks log.

---

## 8. Inspection heuristics (generic and data-driven)

`gameport inspect` is read-only and bounded: one folder or installer, at most 200,000 files and a depth of 12. It
never follows symlinks out of the tree, and it has a time budget. The code knows no engine or game; engine
knowledge is **data** in `share/gameport/engines.json`, `markers.json` and the vendored SteamDB rules.

1. **Main exe from metadata first** [compat rec 5]:
   - GOG `playTasks` (isPrimary, workingDir, arguments) [compat-34];
   - EOS `EasyAntiCheat/Settings.json` [compat-24];
   - Unreal's `<Project>/Binaries/Win64/*-Win64-Shipping.exe` rather than the root bootstrap exe [compat-16].
2. **PE scan of each candidate**, in stdlib `struct` [compat-39]:
   - machine (i386, x86_64, ARM64), PE32 or PE32+, subsystem;
   - imports and delay imports (data dir 200/216) [compat-39];
   - exports (`D3D12SDKVersion`/`D3D12SDKPath` mark the Agility SDK) [compat-17];
   - the CLR header (208/224);
   - section names with COFF long names resolved (`/4` style) [compat-58];
   - version resources (CompanyName, ProductName);
   - overlay size, which suggests an installer or packer.
3. **Ranking** prefers a GUI subsystem, a name close to the folder or product name, and engine siblings named by
   the data. It demotes names on the non-game list (`unins*.exe`, crash handlers, redist installers, DXSETUP) from
   `markers.json`. It never demotes "launcher" by name alone.
4. **Graphics hints** come from the imports of the exe and its first-level local DLLs: d3d8, d3d9, d3d10(_1),
   d3d11, d3d12, dxgi, ddraw, opengl32 and `vulkan-1` [compat-39]. Example: UnityPlayer.dll imports several of
   these, and the result is reported as "candidates", not a verdict.
5. **Proxy DLLs.** Any d3d8, d3d9, d3d10, d3d10_1, d3d10core, d3d11, d3d12 or dxgi DLL in the folder is flagged
   when its CompanyName does not start with "Microsoft" or it has no version resource [compat rec 6, compat-47].
   - The runtime loads such files native-first [compat-19, compat-42].
   - For D3DMetal, the recipe gets `AppDefaults\<exe>\DllOverrides` `=b` for those names.
6. **Bitness and backend** (`auto`) [perf rec, gptk-42]:
   - 64-bit with d3d12 → d3dmetal.
   - 64-bit with d3d11 and no d3d10 → d3dmetal when GPTK is imported, otherwise dxmt, then dxvk.
   - Imports `d3d10.dll` → the `+none` flavour [gptk-43].
   - 32-bit → no D3DMetal (no i386 DLLs); d3d10/11 go to DXVK or DXMT x32 [rel-18], others to wined3d.
   - d3d9, d3d8, ddraw and opengl32 → wined3d [perf rec].
   - ARM64 PE → 38.
7. **Redists:** `_CommonRedist`, `__redist`, `DirectX/`, `__Installer/directx/redist`, `vc_redist*`, UE
   prerequisites [compat-38, compat-57, compat-60].
8. **Store, DRM and anti-cheat markers:**
   - SteamDB `[AntiCheat]` and `[Launcher]` rules, compiled with `re.I` [compat-11, compat-48, compat-54];
   - SteamStub through a `.bind` section [compat-28];
   - Denuvo hints, which are hints only [compat-29, compat-59];
   - store files: `steam_api*.dll` (means "may relaunch through Steam" [compat-33]), `goggame-*.info`,
     `Galaxy*.dll`, `.egstore/`, `uplay_r1_loader*`, `__Installer/installerdata.xml`, `.build.info` [compat rec 3];
   - VAC and Denuvo Anti-Tamper cannot be detected by file name [compat-12].
9. **AWACY lookup** by a Steam app id found inside the folder (`steam_appid.txt`) or by exact name. It is reported
   as a *Linux* status [compat-02]. It never reads `steamapps/appmanifest_*.acf` outside the given folder
   [compat open q 8].
10. **Verdict tiers** [compat rec 3]:

    | Tier | Examples | Action |
    |---|---|---|
    | `blocked` | Vanguard, Javelin, Ricochet, AWACY Denied | stop before any bottle (35) |
    | `online-broken` | EAC, BattlEye | warn; offline modes only |
    | `per-title` | GameGuard, XIGNCODE3, mhyprot, Denuvo Anti-Cheat, ACE | warn; show the AWACY status |
    | `needs-store` | — | the §12 route |
    | `info` | — | — |
    | `ok` | — | — |

    There is never a bypass [compat rec 4].

The JSON output has these fields: `path`, `kind`, `installer{type,evidence,parts}`,
`candidates[{relpath,machine,pe,subsystem,score,reasons,imports,delay_imports,exports,clr,version}]`, `main_exe`,
`graphics{apis,agility_sdk,proxy_dlls}`, `engine[{name,rule,evidence}]`, `redists`,
`markers{anticheat,drm,store,launchers}`, `awacy{match,status,meaning:"Linux"}`, `verdict{tier,reasons}`,
`backend{recommended,why}`, `bitness`, `limits{files_scanned,truncated}`.

---

## 9. Settings schema (per game unless marked bottle-wide)

These rules apply to every setting:
- "Unset" means not exported, so the component's own default applies.
- Each `D3DM_*` key is offered only if its name appears in the imported D3DMetal binary [perf rec].
- Environment variables go only into the **game process** env, through the launcher. They are never bottle-wide,
  so Steam and launcher helpers do not inherit them [perf rec, stores-21].
- `tune set` changes **one key per invocation**.

| Key | Writes | Default | Values / notes | Facts |
|---|---|---|---|---|
| `graphics.backend` | flavour pin + `AppDefaults\<exe>\DllOverrides` (+ DXVK/DXMT DLLs as native) | `auto` (§8) | d3dmetal, dxmt (`dxgi,d3d11,d3d10core=n,b`), dxvk (`d3d11,d3d10core=n,b`, never dxgi), wined3d | [perf rec, perf-r03, perf-n09, perf-n10] |
| `hud.enabled` | `MTL_HUD_ENABLED=1`; off = **unset** | off | the HUD shows GPTk counters, MetalFX state, frame interpolator | [perf-01, perf-03, perf-n13, perf-39] |
| `hud.log` | `MTL_HUD_LOG_ENABLED=1` (needs the HUD on) | off | where the output goes is open (spike A11) | [perf-01] |
| `hud.elements` / `hud.scale` / `hud.alignment` | `MTL_HUD_ELEMENTS`, `MTL_HUD_SCALE`, `MTL_HUD_ALIGNMENT` | unset | — | [perf-02] |
| `d3dmetal.max_fps` | `D3DM_MAX_FPS=<int>` | unset | integer (inferred) | [gptk-36, perf-n15] |
| `d3dmetal.raytracing` | `D3DM_SUPPORT_DXR=0\|1` | unset (on for M3 and later, so on for M6) | — | [gptk-36, perf-07] |
| `d3dmetal.metal4` | `D3DM_MTL4=0` | unset (Metal 4 on macOS 27) | 0 = Metal 3; a diagnostic fallback | [gptk-36] |
| `d3dmetal.metalfx_upscaling` | `D3DM_ENABLE_METALFX=1` + copy `nvngx.dll` and `nvapi64.dll` into `windows\system32` (reversible bottle change) + `nvapi64=""` in AppDefaults for launcher helpers | off | only for games offering DLSS | [gptk-15, gptk-36, perf-09, perf-n12, stores-19] |
| `d3dmetal.frame_generation` | `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal` | off | **experimental**: reported to end the WindowServer session on 4.0b2. The tune skill warns first | [perf-12, perf-13, rt-24]; mapping is [gptk-48] (unverified) |
| `cpu.advertise_avx` | `ROSETTA_ADVERTISE_AVX=1`; off = unset, never `0` | unset (Read Me default, and what spike B ran with) | publishes CPUID only; AVX512 unsupported | [gptk-36, perf-14, perf-15, perf-16] |
| `sync` (bottle-wide) | `WINEMSYNC=1` or unset, identical for every call; `wineserver -k` before a change | unset (the spike's scripts did not set it [rel-21]); flips to msync only if spike A6 shows a gain | — | [perf-18, perf-19, perf-20] |
| `windows.version` | REG_SZ `HKCU\Software\Wine\AppDefaults\<exe>\Version`, or `CX_WINDOWS_VERSION=<name>` per launch | inherit (win10) | ntdll names: win11, win10, win81, win8, win7, vista, winxp… | [perf-25, perf-n07, perf-n08] |
| `windows.build` (bottle-wide) | `winecfg /v <name>`, then HKLM `…\Windows NT\CurrentVersion` CurrentBuild and CurrentBuildNumber | inherit | applies only with no HKCU Version | [perf-n08, gptk rec 12] |
| `dll_overrides.<exe>.<dll>` | REG_SZ under `AppDefaults\<exe>\DllOverrides` | none | `n`, `b`, `n,b`, `b,n`, `""`; never global `WINEDLLOVERRIDES` | [perf-21, rel-06, stores-21] |
| `display.high_resolution` (bottle-wide) | `Mac Driver\RetinaMode=y` + `LogPixels` DWORD 192 | off | prefix-wide by design | [perf-26, perf-27] |
| `display.capture_fullscreen` | `AppDefaults\<exe>\Mac Driver\CaptureDisplaysForFullscreen=y` | off | — | [perf-26] |
| `input.option_as_alt` / `input.command_as_ctrl` | `Left/RightOptionIsAlt`, `Left/RightCommandIsCtrl` | n | — | [perf-26] |
| `launch.args` | appended to the exe command line (engine data supplies Unity's `-screen-fullscreen 0 -screen-width W -screen-height H -logFile …`) | from inspection | — | [unity-25, unity-40] |
| `debug.level` | `WINEDEBUG` | `fixme-all` | quiet, default, diagnose | [perf-28] |
| `debug.metal_validation` | `MTL_DEBUG_LAYER=1` + `MTL_DEBUG_LAYER_ERROR_MODE=nslog` (+ shader validation to stderr) | off | the default error mode asserts | [perf-n03, perf-37] |
| `debug.gpu_capture` | `MTL_CAPTURE_ENABLED=1` + `D3DM_DXIL_PROCESS_DEBUG_INFORMATION=1` | off | then `/usr/bin/gpucapture` | [perf-37] |
| `media.disable_gst_bytestream` | DWORD `HKCU\Software\Wine\MediaFoundation\DisableGstByteStreamHandler=1` | unset | diagnostic only | [unity-11, unity-52, unity rec 7] |

---

## 10. Recipes and launchers

### 10.1 Recipe schema (`gameport.recipe/1`)

```json
{
  "schema": "gameport.recipe/1",
  "id": "desperados-iii-demo",
  "title": "Desperados III Demo",
  "source": {"kind": "folder", "store": "gog", "store_ids": {"gog": "1793058586"},
             "fingerprint": {"main_exe_relpath": "Desperados III.exe", "main_exe_sha256": "…", "file_count": 4810}},
  "install": {"mode": "copy", "installer": null},
  "runtime": {"flavour_min": "winecx-gptk-4.8.3", "gptk_min": "4.0b3", "requires": ["d3dmetal"]},
  "bottle": {"windows_version": "win10", "sync": "default", "isolation": "standard", "deps": []},
  "launch": {"exe_relpath": "Desperados III.exe", "workdir_relpath": ".", "args": ["-screen-fullscreen", "0"]},
  "settings": {"graphics.backend": "d3dmetal", "hud.enabled": false},
  "dll_overrides": {},
  "file_changes": [{"id": "boot-videos", "op": "move", "from_glob": "Desperados III_Data/StreamingAssets/bootup/*",
                    "to": "gameport/disabled/bootup/", "applied": false, "reason": "signature black-screen-user"}],
  "verdict": {"tier": "info", "markers": ["steam_api64.dll (GOG build: may relaunch through Steam)"]},
  "verification": {"d3dmetal_proven": true, "window_seen": true, "main_menu": "unverified",
                   "checked_on": {"macos": "27.3", "runtime": "winecx-gptk-4.8.3", "gptk": "4.0b3 (33039000000000.1)"}},
  "history": [{"at": "…", "change": "settings.graphics.backend=d3dmetal", "result": "improved"}]
}
```

- **Where recipes live.** The active copy is `$ROOT/games/<id>/recipe.json`. Shareable copies go to
  `$REPO/recipes/<id>.json` via `recipe export`, after `recipe validate` passes. Machine-local data (absolute
  source path, bottle id, launcher path) lives only in `games/<id>/local.json` and is never exported.
- **Validation** is strict. Unknown keys are rejected, and these are refused:
  - any unix absolute path, `~`, `$HOME` or `/Users/`;
  - `C:\users\<name>` for any name other than `crossover` or `Public`;
  - e-mail addresses;
  - keys named password, token, secret or cookie;
  - high-entropy strings outside the `*sha256` fields;
  - file contents of any kind.
- **The boot-video example is data, not code.** Engine data supplies the glob, and the generic `move` operation
  applies it [unity rec 4].

### 10.2 Launcher

- **Location:** `~/Applications/gameport/<Title>.app`, or `--dir`. An existing path that gameport does not own is
  never overwritten (94).
- **Bundle contents:**
  - `Contents/MacOS/launcher`: a Mach-O stub compiled from `launcher/stub.c` with the CLT's clang (inference: about
    60 lines).
  - `Contents/Info.plist` with these keys:
    - `CFBundleIdentifier local.gameport.<id>`
    - `GameportRoot` and `GameportGameId`
    - `LSApplicationCategoryType public.app-category.games`
    - `LSSupportsGameMode true` (may let Game Mode engage; untested [perf-38])
    - `LSMinimumSystemVersion 15.0`
    - `NSMicrophoneUsageDescription`, `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription`. Without a
      usage key, macOS kills an app that asks for the mic [plat-37], and the patched Wine asks for it itself
      [plat-46]. Whether TCC reads this plist for a Wine child is unverified.
    - `LSUIElement true`, so no second, dead Dock icon (to verify in spike A7).
  - `Contents/Resources/AppIcon.icns`, extracted best-effort from the exe's icon resources with `sips` and
    `iconutil` (both real binaries [rel-14]). Nothing binary is committed to the repo.
- **Signing.** `codesign -s - --force`, once. The launcher stays **byte-stable**, because an ad-hoc designated
  requirement is a cdhash, and any rewrite resets the mic, Local Network and Screen Recording grants [plat-39,
  plat-45].
  - Per-game data never lives in the bundle.
  - `launcher rebuild` warns that grants will need re-approval.
- **No quarantine.** Built locally, it carries none. If the bundle is copied to another Mac it gets quarantined and
  Gatekeeper refuses ad-hoc code [plat-24], so the docs say to rebuild instead. `launcher verify` checks the
  signature, the quarantine and the root.
- **Run flow.** The stub reads `GameportRoot`.
  - If `$GameportRoot/bin/gameport` is missing, it shows a native alert (CFUserNotification): "gameport is not
    installed at <root>. Run `gameport launcher rebuild`." It then exits 93.
  - Otherwise it execs `/bin/sh $GameportRoot/bin/gameport game launch <id> --from-launcher`.
- **Preflight**, under 1 s, each failure shown as an `osascript` alert with **Show Log**, **Copy Diagnosis** and
  **OK** buttons:
  - Rosetta: code 12 dialog, which says major upgrades remove it [plat-16];
  - the flavour exists and its key files match the manifest (53 or 90);
  - GPTK present when required (13);
  - the bottle is ready and not locked (91 or 92);
  - shell folders are still real dirs;
  - free disk space;
  - the macOS build changed: an info banner says the first launch may take about 2 minutes while Rosetta
    retranslates [spike-notes].
- **Launch.** Run the game from its unix workdir with `wine "<exe>" <args>` and the §7.3 env plus settings, under a
  shared bottle lock.
- **Logs.** Everything goes to `$ROOT/logs/games/<id>/<UTC>/`: `wine.err`, `stdout`, engine logs (Unity
  `-logFile`), `env.txt` (values redacted to keys only for user vars), `timeline.txt`. A `latest` symlink points at
  the newest run.
- **After exit.** `wineserver -w` (timeout) runs, then a signature scan (§11). If the game exited within 30 s, or
  a failure signature matched, an alert offers to show the diagnosis.
- **Quit.** `game stop` sends `wine taskkill /im <exe>` (WM_CLOSE). Spike B's game quit within 1 s [spike-notes].
  After a timeout comes `wineserver -k`.

---

## 11. Diagnosis

### 11.1 Capture

`game launch --diagnose` adds:
- `WINEDEBUG=<exe>:+loaddll,+timestamp,+pid` [perf-28];
- `GST_DEBUG=WINE:4` with `GST_DEBUG_FILE` inside the run dir [unity-37, unity rec 5];
- the engine log argument from engine data [unity-40];
- a `vmmap -w <pid>` snapshot at t+N s [perf-31];
- a `gp-winlist` snapshot [stores-45];
- `/usr/bin/log show --predicate 'category == "D3DMetal"'` for the run window. It is called by full path, because
  zsh's `log` builtin shadows it [gptk-39, perf-n16]. An empty result proves nothing: spike B's clean D3DMetal runs
  logged nothing there [spike-notes, gptk rec 11];
- `ps` scoped to the bottle.

Everything stays on this Mac. No telemetry. The README notes that D3DMetal itself contains a CoreAnalytics event
governed by the system's analytics setting [perf-n14] (inference on purpose).

### 11.2 Known-failure signatures (`share/gameport/signatures.json`; each one has a fixture log and a Tier A test)

| ID | Where | Match | Meaning | The one next change | Facts |
|---|---|---|---|---|---|
| `rosetta-missing` | stderr | `Bad CPU type in executable` | Rosetta gone | install Rosetta (12) | [plat-18] |
| `msync-mismatch` | stderr | `Server is running with WINEMSYNC but this process is not` / `Failed bootstrap_look_up` | mixed sync settings | `wineserver -k`, relaunch with the bottle's setting | [perf-19] |
| `gptk-dlopen` | stderr | `Failed to dlopen D3DMetal` | unix bridges are copies | `gptk verify --repair` (reassemble) | [rt-21] |
| `dll-init-failed` | stderr | `c0000142` on D3DMetal DLLs | the runtime lacks the dispatcher export | use a gptkCapable runtime | [rt-03, rt-38] |
| `unwind-unsupported` | stderr | `calling personality routine in system library not supported yet` | the runtime lacks CrossOver's unwind support | switch runtime | [rt-45] |
| `d3dm-no-drawable` | stderr | `Failed to get drawable for HWND` | D3DMetal got no surface | windowed launch args; `D3DM_NO_WINDOW` is not supported | [gptk-40] |
| `wined3d-d3d11-efail` | log | `D3D11CreateDevice` failed on builtin wined3d | macOS OpenGL 4.1 limit | backend d3dmetal (or dxvk) | [spike-notes, stores-17] |
| `media-no-decoder` | GST log | no `autoplug_select_cb: Using` line, or a bus error | demuxer or decoder missing | `selftest --api mf`; then `runtime verify --deep` | [unity rec 4, unity rec 5, unity-41] |
| `mf-stub` | stderr | `fixme:mfplat:mfsource_CreatePresentationDescriptor` | stub media source path | confirm the GStreamer path, then the boot-video fallback | [unity-02] |
| `unity-null-shared-handle` | engine log | `Got null handle from IDXGIResource::GetSharedHandle` | shared-texture video unsupported (DXMT, wined3d) | backend d3dmetal | [unity-18, unity-16] |
| `delayload-disabled` | stderr | `c06d007e` | a delay-loaded DLL was disabled (for example d3d12 for Unity) | remove that override | [unity-53] |
| `metal-validation-assert` | stderr | a Metal debug-layer assertion | validation in assert mode | error mode nslog, or turn it off | [perf-n03] |
| `mic-denied` | stderr | `Microphone/audio capture permission was denied.` | TCC denial | Privacy & Security > Microphone | [plat-46] |
| `steam-webhelper-loop` | Steam logs | `webhelper crashing too often, stopping restart` | CEF crash loop | the next retry-ladder flag (§12) | [stores-32] |
| `steam-tos-assert` | Steam logs | `No control data returned even though we asked for TOS?` | networking bug in 4.8.3 | opt-in 4.8.4-beta.1 flavour | [stores-23] |
| `black-screen-user` | the user's report + engine data names a boot-video folder + no `media-no-decoder` | — | boot video not presented | **reversible** boot-video move (copy mode only) | [unity-01, unity-05, unity-06, unity rec 4] |
| **anti-signature** `unity-enlighten-tail` | engine log | ends at `Setting up \d+ worker threads for Enlighten` | normal for this player; **never** a trigger alone | — | [unity-43] |

### 11.3 One change at a time

1. **Collect.** `game launch <id> --diagnose`, then `diagnose <id>`. It sorts the evidence into proven-good signals
   (window seen, D3DMetal mapped, no failure signature) and matched signatures, using a fixed priority order.
2. **Propose.** The first candidate change not already tried, according to `recipe.history`.
3. **Approve.** The user approves through the skill (AskUserQuestion), or uses `tune` by hand.
4. **Apply.** `tune <id> set K=V` records before and after. It refuses (94) while an earlier change has no
   verdict, so changes never stack.
5. **Re-run** with the same capture, then compare. Better means keep it and record `improved`. The same or worse
   means `tune revert --last`, with the result recorded.
6. **Stop** on success, or when the ladder runs out. In that case:
   - the recipe status becomes `not-working`;
   - the evidence bundle path is printed;
   - optional next routes: F2 CrossOver for owners, AWACY or AGW notes as facts only;
   - **never** anti-cheat or DRM workarounds [compat rec 4].

---

## 12. Store-client route (Steam first, best-effort)

| Step | Action | Evidence of success | Failure code |
|---|---|---|---|
| gate | runtime is winecx-gptk ≥ 4.8.3 or CrossOver 26 | — | 100 [stores rec 1] |
| bottle | dedicated `steam` bottle, win10, `corefonts` [stores rec 2, stores-43] | bottle ready | 80, 82 |
| fetch | fastly URL, then akamai or cloudflare; allowlisted sha256; optional `osslsigncode verify` with an explicit CRL policy [stores-01, stores-02, stores rec 3, stores-46] | hash ok | 50, 51, 52 |
| install | `wine C:\gameport\installers\steam\SteamSetup.exe /S`, timeout 10 min | `Program Files (x86)/Steam/steam.exe` and `uninstall.exe` exist; rc is ignored (0 vs 512) [stores-07, stores rec 4] | 101, 86 |
| scoping | `AppDefaults` for steam.exe, steamwebhelper.exe, steamservice.exe, gameoverlayui64.exe and GameOverlayUI.exe: DXVK `d3d11,d3d10core=n,b` with DXVK DLLs in the bottle's system32 (out of Steam's reach; inference); `nvapi,nvapi64,nvngx=""` for helpers; `d3d12=""` only when GPTK is deployed. Never a global override [stores-19, stores-20, stores-21, perf-r03] | `reg query` | 80 |
| first run | plain `steam.exe`, no `-silent`, no `-noverifyfiles`; deadline 30 min [stores rec 6, stores-15] | `bin/cef/cef.win64/steamwebhelper.exe` exists; a new `Startup - webhelper launched` line [stores-32] | 102, 86 |
| sign-in probe | for ≥ 30 s: steam.exe plus ≥ 1 steamwebhelper.exe for this bottle (ps scoped by prefix cwd [stores-34]); no new launches; a visible, non-empty window whose title is one of the `SignIn_Title` strings read from the installed client's `steamui_*-json.js` [stores-44, stores-31] | probe passes | **exit 18** (hands-on sign-in) |
| retry ladder | `-cef-disable-gpu-compositing`, then `-cef-disable-gpu`, then `-no-cef-sandbox`, recording what worked; never the removed flags [stores rec 9, stores-11, stores-12, stores-13] | probe passes | 102 |
| signed in (no credentials) | `store steam status`: the main window replaces the sign-in title, plus a "Logged On" state in `connection_log.txt` (state words only; never copied out) [stores-32] | status `signed-in` | 18 until then |
| hygiene | only when no steam.exe runs: zero `ActiveProcess\pid`, remove htmlcache `Singleton*`/`*.lock` [stores-33, stores-48] | — | — |
| stop | `steam.exe -shutdown` only if running, then `wineserver -w` (timeout), then `-k` [stores rec 11] | — | 86 |
| adopt a game | `store steam adopt <appid>` makes a recipe and launcher that run `steam.exe -applaunch <appid>` in the Steam bottle [stores-27] | window seen | 83 |

Never: copying macOS Steam's `config`, `registry.vdf` or `userdata` [stores-51], DevTools flags [stores rec 10],
shimming steamwebhelper.exe [stores rec 9], or downgrading Steam [stores rec 1].

Other stores (GOG Galaxy, Epic, EA app, Battle.net, Ubisoft) are marked experimental, with CrossOver F2 recommended
[stores rec 13]. GOG offline installers go through the normal path flow.

---

## 13. Claude Code skills (`.claude/skills/`)

### 13.1 Rules shared by all skills

- **Names** are `gameport-<verb>`: lowercase, folder name equal to `name`, and clear of bundled names (run, verify,
  doctor…), of `synced`, of `anthropic-skills`, and of Apple's `porting-*` skills [claudecode-13, claudecode-38,
  claudecode-56, gptk rec 13].
- **Descriptions** are 1024 characters or fewer, with no `<` or `>` [claudecode-11, claudecode-13]. They follow
  the pattern "capability sentence, then Use when…" [claudecode-35].
- **`argument-hint` is quoted**, because YAML would parse `[…]` as a list (inference). The lint checks that it is
  a string.
- **CLI path.** Skills call `bin/gameport …` with Claude started at the repo root, which is the only start that
  also loads `.claude/settings.json` [claudecode-42]. Each skill also says how to fall back to
  `"${CLAUDE_SKILL_DIR}/../../../bin/gameport"` under `--add-dir` [claudecode-43, claudecode-44]. Whether rules
  match quoted paths with spaces is an open question [claudecode open q 3].
- **`allowed-tools`** lists only exact gameport subcommands. It never includes interpreters, `Bash(*)` or
  destructive subcommands [claudecode-17, claudecode-21].
- **Inline only**, never `context: fork`, so the skills can ask the user [claudecode-30].
- **No `!` injection** [claudecode-45].
- **Bodies** are about 200 lines and rules come first. Exit-code handling lives in `references/exit-codes.md`,
  which is generated from `exit-codes.json` [claudecode-25, claudecode-26].
- **Paths.** Raw user paths go only to `bin/gameport path normalize --raw '<as typed>'` (single quotes, with `'`
  written as `'\''`). After that, only the `quoted` field of its JSON reply is reused. The CLI does every read of
  the game folder [claudecode rec 18].
- **Hands-on codes** (10 to 24) are explained to the user with the CLI's `next_step` text. Steps that need a TTY
  (`./setup.sh`, sudo, licence prompts) are handed to the user to run in Terminal [claudecode rec 6].

### 13.2 The five skills

```yaml
---
name: gameport-port
description: Ports a Windows game the user owns to this Mac from its local folder or installer path, using Wine and Apple's D3DMetal. Inspects it read-only, gives an anti-cheat and DRM verdict, shows a plan, imports it into an isolated bottle, test-launches it, fixes one thing at a time, and ends with a recipe, a Finder launcher and how to start it. Use when asked to port, install, run or play a Windows game, .exe or installer on macOS.
argument-hint: "[game folder or installer path]"
disable-model-invocation: true
allowed-tools:
  - Bash(bin/gameport path normalize *)
  - Bash(bin/gameport inspect *)
  - Bash(bin/gameport port *)
  - Bash(bin/gameport game info *)
  - Bash(bin/gameport game launch *)
  - Bash(bin/gameport game confirm *)
  - Bash(bin/gameport diagnose *)
  - Bash(bin/gameport tune *)
  - Bash(bin/gameport launcher create *)
  - Bash(bin/gameport recipe show *)
  - Bash(bin/gameport doctor *)
---
```

Responsibilities, in order:
1. Read `$ARGUMENTS`. If it is empty, ask with AskUserQuestion. **Never search the disk and never guess**
   [claudecode-24, claudecode-41].
2. Normalize the path and handle 30 to 33, 16 and 24.
3. Inspect. Explain the verdict. On 35, stop.
4. Run `port --dry-run` and show the plan. Ask, including the exe choice on 22.
5. Run `port --yes`. Hands-on codes (13, 14, 19) are explained, and the user runs the given command.
6. Run `game launch --test`. On failure, run the §11.3 loop, one change at a time, asking before each.
7. Ask the user to confirm the main menu, then run `game confirm`.
8. Run `launcher create`.
9. Finish with the recipe path, the launcher path, and "double-click it, or run `gameport game launch <id>`".

```yaml
---
name: gameport-setup
description: Checks and repairs this Mac's gameport environment (Command Line Tools, Rosetta 2, Homebrew, the Wine runtime, Apple's Game Porting Toolkit libraries, helper tools) by running gameport doctor and explaining each failing check with its exact next step. Use when setup failed, after a macOS update, or when gameport reports something missing.
disable-model-invocation: true
allowed-tools:
  - Bash(bin/gameport doctor *)
  - Bash(bin/gameport setup --dry-run *)
  - Bash(bin/gameport setup --check *)
  - Bash(bin/gameport setup --non-interactive *)
  - Bash(bin/gameport runtime verify *)
  - Bash(bin/gameport gptk find *)
  - Bash(bin/gameport selftest *)
---
```

It runs doctor and works on the first failing check only. Repairs that need no admin rights or licence run
non-interactively. For 10, 11 and 12 it tells the user to run `./setup.sh` in Terminal.

```yaml
---
name: gameport-troubleshoot
description: Diagnoses a ported game that will not start, shows a black screen, crashes or plays no video. Collects logs with gameport diagnose, matches known failure signatures, proposes exactly one reversible change, re-tests, and keeps or reverts it. Use when a gameport game or its launcher does not work.
argument-hint: "[game id]"
allowed-tools:
  - Bash(bin/gameport diagnose *)
  - Bash(bin/gameport game info *)
  - Bash(bin/gameport game logs *)
  - Bash(bin/gameport game launch *)
  - Bash(bin/gameport tune *)
  - Bash(bin/gameport doctor *)
---
```

It is model-invocable, because its changes are reversible. Its body requires asking before every `tune set`, and
it never touches files outside what gameport reports.

```yaml
---
name: gameport-tune
description: Changes one per-game setting of a gameport game (Metal HUD, frame-rate cap, MetalFX upscaling, frame generation, ray tracing, AVX advertising, sync mode, Windows version, DLL overrides), records it in the game's recipe, and can revert it. Use when the user wants more performance, an FPS overlay, or a specific Wine or D3DMetal setting for a game.
argument-hint: "[game id] [setting=value]"
allowed-tools:
  - Bash(bin/gameport tune *)
  - Bash(bin/gameport game info *)
  - Bash(bin/gameport game launch *)
---
```

It changes one key per turn. Before enabling frame generation it gives the experimental warning [perf-13].

```yaml
---
name: gameport-update-toolkit
description: Imports a newer Game Porting Toolkit image or Wine runtime side by side, verifies Apple's signatures, runs the D3D11 and D3D12 self-tests, and switches or rolls back the default or one game's bottle. Use when Apple ships a new Game Porting Toolkit or a game needs an older toolkit.
argument-hint: "[path to the GPTK .dmg]"
disable-model-invocation: true
allowed-tools:
  - Bash(bin/gameport gptk find *)
  - Bash(bin/gameport gptk license *)
  - Bash(bin/gameport gptk import *)
  - Bash(bin/gameport gptk list *)
  - Bash(bin/gameport gptk verify *)
  - Bash(bin/gameport gptk use *)
  - Bash(bin/gameport gptk rollback *)
  - Bash(bin/gameport runtime list *)
  - Bash(bin/gameport selftest *)
---
```

The licence flow:
1. Run `gptk license --show <dmg>`.
2. Show the user the text path and summary.
3. Ask with AskUserQuestion: "Do you accept Apple's licence?"
4. Pass `--accept-gptk-license` only on an explicit yes.

`gptk remove` is not in its allowed-tools.

### 13.3 Invocation control and destructive commands

- **User-only** (`disable-model-invocation: true`): port, setup and update-toolkit, because their side effects are
  large and touch the system [claudecode-15].
- **Model-invocable:** troubleshoot and tune, because their changes are reversible and they ask first.
- **No skill** runs `uninstall`, `bottle delete`, `gptk remove`, `runtime remove` or `launcher remove`.
- **`.claude/settings.json` denies** `Bash(bin/gameport uninstall *)`, `Bash(bin/gameport bottle delete *)`,
  `Bash(bin/gameport gptk remove *)`, `Bash(bin/gameport runtime remove *)`, `Bash(sudo *)`, `Bash(xattr -d *)` and
  `Bash(spctl *)`. These deny rules bind without trust, but only when Claude starts at the repo root, and they
  match command text only [claudecode-07, claudecode-20, claudecode-42].
- **The real guard** is the CLI. Without a TTY, destructive commands need `--yes --confirm <id>`.

### 13.4 Docs (deliverable 7)

- **README.md** covers:
  - quick start: get the repo, then `./setup.sh`;
  - what you will be asked to do: the §5.2 hands-on table;
  - how it works: a diagram of runtime + GPTK overlay → bottle → launcher;
  - limits: x86_64-only D3DMetal tied to Rosetta [rt-41, plat-19], 64-bit only for D3DMetal [gptk-42],
    anti-cheat tiers, Steam best-effort, GPTK beta;
  - troubleshooting with one anchor per exit code (`#exit-NN`);
  - uninstall;
  - legal: GPTK licence scope quoted (§2A, §2C, §2D [gptk-30, gptk-31, gptk-32]), no Apple files in the repo, no
    legal advice, THIRD_PARTY pointers, no telemetry from gameport plus the D3DMetal analytics note [perf-n14];
  - a pointer to Apple's source-level skills: `/plugin marketplace add apple/game-porting-toolkit`, then
    `/plugin install game-porting-skills@game-porting-toolkit` [gptk-33].
- **CLAUDE.md** is about 60 lines [claudecode-33, claudecode-34]:
  - exact commands: `make verify`, `bin/gameport doctor`, `tools/fetch-dev-tools.sh`;
  - invariants: never write to the source, no Apple payload in git, state only under the root, exit-code JSON is
    the source of truth;
  - gotchas: llvm-mingw by absolute path [devtools rec 3], `/usr/bin/log` [perf-n16], the bash 3.2 denylist
    [devtools rec 4], the GST and DXVK cache variables.

---

## 14. Tests and verification

### 14.1 Entry points

- `make verify` (a thin wrapper around `tools/verify.sh`, which works without make) runs, in order: `lint`,
  `unit`, `stage0`, `skills`, `docs`, `scans`. It exits non-zero on the first failing group and prints a summary.
- `make verify-hw` runs Tier B locally. It needs an Aqua session and optionally a GPTK image and a game path given
  as `GAMEPORT_HW_GAME=<path>`. It is never run in CI.
- `tools/py` runs `"$(xcode-select -p)/usr/bin/python3" -I -B`, so the developer tools never hit the shim.

### 14.2 Tier A (CI and local, no Wine or GPU needed)

**Lint:**
- `shellcheck -s sh setup.sh bin/gameport` and `shellcheck -s bash tools/*.sh tests/stage0/*.sh` [devtools rec 4];
- `shfmt -d` with flags only (never mixed with EditorConfig) [devtools-40];
- `/bin/sh -n`, `/bin/dash -n` and `/bin/bash -n` on every script [devtools-37];
- a bash-3.2 denylist grep: `declare -A/-n/-g`, `local -n`, `${v,,}`, `${v^^}`, `${v@`, negative subscripts,
  `mapfile`, `readarray`, `coproc`, `wait -n`, `printf '%(`, `globstar`, `{a..b..step}`, `$EPOCH` [devtools rec 4];
- `ruff check` and `ruff format --check` with `target-version = "py39"` [devtools rec 5].

**Unit tests** (`tools/py -m unittest discover -s tests/unit`):
- run on `/usr/bin/python3` 3.9.6, plus the newest toolcache Python in CI;
- every external command goes through `FakeRunner`, driven by JSON scenarios (`argv_prefix`, rc, stdout, stderr,
  delay);
- the file system uses real temp dirs.

**Required failure paths** (test names are the contract):

| Test | Scenario (stubbed) | Expected |
|---|---|---|
| `test_no_rosetta_noninteractive` | `arch` rc 1, "Bad CPU type in executable" [plat-18] | 12; nothing installed |
| `test_no_rosetta_install_fails` | the above + `--accept-rosetta-license`, softwareupdate rc 1 | 41; journal shows the step failed |
| `test_no_rosetta_at_launch` | launcher preflight | code-12 dialog text; game not started |
| `test_no_image` | empty `~/Downloads` fixture, nothing in `/Volumes` | setup completes the other steps, exits 13, manifest says `gptk absent`; rerun is a no-op until an image appears |
| `test_downloads_tcc_denied` | `PermissionError(EPERM)` on listing | 16 |
| `test_image_bad_signature` | codesign rc 3 "failed to satisfy" [rel-11] | 52; no `gptk/` dir; image detached; staging removed |
| `test_image_unsigned` | codesign rc 1 "not signed at all" | 52 |
| `test_image_wrong_version`, `test_unix_bridge_not_symlink` | Info.plist "3.0"; a regular `.so` | 54 |
| `test_gatekeeper_quarantine_verified` | quarantine xattr + hash matches the manifest | stripped, logged, continue |
| `test_gatekeeper_quarantine_unverified` | quarantine + hash mismatch; `spctl` rc 3 [plat-28] | 53 |
| `test_crossover_quarantined` | F2 app carries quarantine | 15 |
| `test_installer_failed_inno_rc4`, `test_installer_cancelled_rc5` | `wine setup.exe` rc 4 / 5 [rel-02] | 81 ("fatal error" / "cancelled") |
| `test_installer_no_new_exe` | rc 0, no new exe | 81 |
| `test_installer_stalled_dialog` | no `drive_c` growth + visible window in gp-winlist | 19, titles listed |
| `test_installer_timeout` | deadline passes | 86, bottle `dirty`; `--resume` reruns |
| `test_checksum_mismatch` | wrong bytes | 51; `.part` deleted |
| `test_network_resume` | curl rc 28, then success | 50, then rerun uses `-C -` and ends 0 |
| `test_disk_precheck`, `test_enospc_mid_copy` | statvfs low; ENOSPC | 44; staging removed |
| `test_lock_held`, `test_bottle_busy` | flock held; `wineserver -k0` rc 0 | 91; 92 |
| `test_interrupt_resume` | SIGINT during extract | 130; rerun discards staging, ends 0 |
| `test_source_never_written` | read-only fixture through inspect, port and installer | tree hash unchanged |
| `test_delete_does_not_follow_links` | bottle with `z:` → fixture "/" and Documents → fixture home | targets untouched |
| `test_env_scrubbing`, `test_msync_consistent` | polluted host env | runner env exact; one WINEMSYNC value per bottle |
| `test_uninstall_owned_only` | adopted Homebrew; bottles present | only owned entries go; bottles kept; non-interactive without confirm → 20 |
| `test_recipe_rejects_personal` | `/Users/x`, e-mail, token-like strings | validation error |
| `test_exit_codes_consistent` | — | `exit-codes.json` = `errors.py` = stage-0 constants = README anchors |
| `test_every_code_raised_and_tested` | — | each code has ≥ 1 raise site and ≥ 1 test |

**Stage-0 tests.** `tests/stage0/run.sh` runs `setup.sh` under `/bin/sh`, `/bin/dash` and `/bin/bash` with
`GAMEPORT_TEST_MODE=1` and a stub sysroot, and asserts exit codes and messages. The scenarios are:
- Intel, macOS 14, or root → 40;
- no CLT plus no sudo → 10;
- no CLT plus the dialog route → 11;
- CLT present but no Python → 42;
- a stage-1 handoff argv check.

### 14.3 Path-input matrix (`tests/unit/test_pathinput.py`; real temp dirs with these names)

| # | Raw input | Expected |
|---|---|---|
| 1 | `/tmp/x/Games/Game` | that dir |
| 2 | `~/Games/Game` | expanded |
| 3 | `'~/Games/My Game'` (literal quotes, typed at a prompt) | quotes stripped, then expanded |
| 4 | `"/tmp/x/My Game/"` | trailing slash kept as a dir |
| 5 | `/tmp/x/My\ Game/Setup\ \(1\).exe` (Terminal drag style; to be confirmed in A8) | shlex single token |
| 6 | `/tmp/x/Game  ` + newline (paste) | stripped; an unstripped name that exists still wins |
| 7 | `file:///tmp/x/My%20Game/` | URL-decoded |
| 8 | NFC `é` where the disk has NFD | resolves; realpath reported |
| 9 | CJK and emoji names | resolves |
| 10 | `/tmp/x/Assassin's Creed` (unquoted apostrophe; shlex fails) | literal used |
| 11 | ``/tmp/x/$HOME/`id` `` (a literal `$` and backticks) | no expansion; literal (or 30) |
| 12 | relative `./Game` | resolved against cwd, the absolute path shown for confirmation |
| 13 | a symlink to the folder | target resolved |
| 14 | `.app` | 31 ("macOS app") |
| 15 | `.dmg`, `.iso`, `.zip`, `.rar`, `.7z` | 31 + "mount or extract first" |
| 16 | `setup_x.exe`, `.msi` | installer flow |
| 17 | `setup_x-1.bin` | 31 + "pass setup_x.exe" |
| 18 | folder with no PE | 34 |
| 19 | `/`, `~`, `/Applications`, `$ROOT/...`, a bottle path | 33 |
| 20 | inside `~/Library/Application Support/CrossOver/Bottles` or a `steamapps/common` | 24 |
| 21 | not existing | 30 with the interpretations tried |
| 22 | empty or whitespace, non-interactive | 21 |
| 23 | two paths (two dragged items) | 22 |
| 24 | `C:\Games\X` | 31 + "give the macOS path" |
| 25 | EPERM | 16 |
| 26 | EACCES | 32 |
| 27 | leading `-` (`-weird`) | treated as a path after `--` |
| 28 | a name with an embedded newline | 31 |

### 14.4 Skill, doc and repo checks

- **`tools/check_skills.py`** [claudecode rec 11]:
  - frontmatter keys are on the 20-field allowlist, with warnings for non-spec fields;
  - `name` equals the folder and matches the spec regex; description ≤ 1024 characters with no `<` or `>`;
  - `argument-hint` is a string; the body is under 500 lines;
  - every `allowed-tools` entry is `Bash(bin/gameport <real subcommand> *)` or the `${CLAUDE_SKILL_DIR}` variant;
  - no destructive subcommand appears; the three user-only skills carry `disable-model-invocation: true`;
  - no `context: fork`; every `bin/gameport …` command in a body parses against the real argparse tree.
  - `claude plugin validate .claude/skills` runs too where it is installed, but it checks YAML only
    [claudecode-14].
- **`tools/check_docs.py`**, grown from the 121-line prototype [devtools-36]:
  - relative links and anchors resolve, and every exit code has `#exit-NN`;
  - fenced sh/bash blocks pass `/bin/bash -n`, and JSON blocks parse;
  - every `gameport …` or `bin/gameport …` line parses against the CLI, flags included;
  - external URL checks are opt-in (`--online`).
- **`tools/scan_repo.py`** scans for:
  - `TODO`, `FIXME`, `XXX`, `HACK`, `stub`, `placeholder` and `NotImplementedError` in non-test code (allowlisted
    for `tests/stubs/`);
  - unimplemented branches: every subcommand has a handler and a `--help` test; every Step implements probe, apply
    and verify; every signature has a fixture; every settings key has a mapping and a test;
  - tracked binaries: `git ls-files` content sniffing for NUL bytes, Mach-O, PE, ELF, archive or image magic, with
    no exceptions;
  - secrets: private-key headers, `ghp_`/`github_pat_`, `AKIA…`, `password\s*=`;
  - personal paths: `/Users/[^/]+` (except `/Users/Shared`), `/home/`, e-mail addresses, and locally the literal
    values of `$HOME` and `$USER`.

### 14.5 CI (dormant while the repo is local-only)

`.github/workflows/verify.yml`, with actions pinned by full commit SHA:
- **`lint` on ubuntu-24.04** uses the static Linux ShellCheck, shfmt and ruff-musl binaries [devtools-03,
  devtools-07, devtools-09, devtools rec 6].
- **`unit` on macos-15 and macos-26 (arm64)** runs `/usr/bin/python3` 3.9.6 [devtools-22, devtools-23] and the
  toolcache 3.14, plus stage0 under `/bin/sh`, `/bin/dash` and `/bin/bash`.
- **Advisory `xcode-27` job** [devtools-25].
- **No `-intel` labels**, since those images are frozen [devtools-44].
- **No Wine or GPU jobs**: the paravirtual Metal device is unproven [devtools-45].

Until there is a remote, `make verify` is the gate.

### 14.6 D3D11 and D3D12 test programs, and proof that D3DMetal rendered

- **Sources.** `testprogs/d3d11_smoke.c`, `testprogs/d3d12_smoke.c` and `testprogs/common.{c,h}` are in the repo.
  Each creates a window, a device and a swap chain, presents frames, reads back the centre pixel and exits 0 on a
  pass.
  - Options: `--frames N --seconds N --width N --height N --report PATH`.
  - Output: `key=value` lines such as `program`, `adapter`, `vendor_id`, `device_id`, `feature_level`,
    `swap_effect`, `frames_presented`, `elapsed_ms`, `readback_*`, `result=pass|fail`, `exit_code` and `reason`.
  - Exit codes: 0 PASS, 2 USAGE, 10 WINDOW, 11 FACTORY, 12 DEVICE, 13 SWAPCHAIN, 14 RENDER, 15 PRESENT,
    16 READBACK, 17 CLOSED [rel-20].
  - `mf_smoke.c` checks the H.264 and AAC MFTs [spike-notes]. `winlist.c` lists windows [stores-45].
- **Build.** `testprogs/build.sh` calls `$ROOT/toolchains/llvm-mingw-20261104-ucrt-macos-universal/bin/x86_64-w64-mingw32-clang`
  by absolute path with `-Wall -Wextra -Werror`. It links against the mingw-w64 import libraries
  (`libd3d11.a`, `libd3d12.a`, `libdxgi.a`, `libdxguid.a` [devtools-15]); the exact flags come from today's
  working build. Output goes to `$ROOT/helpers/<toolchain>-<srchash>/`, so no binary is ever committed.
- **Proof that D3DMetal rendered**, required by `selftest --require-d3dmetal`, by `game launch --test` with a
  d3dmetal backend, and by doctor:
  1. With no `D3DM_VENDOR_ID`, `D3DM_DEVICE_ID` or `D3DM_DEVICE_DESCRIPTION` in the env [perf-33], the reported
     adapter is the identity on record for that GPTK version. For 4.0b3 that is "AMD Compatibility Mode", vendor
     0x1002, device 0x66af [spike-notes, perf-29].
  2. `vmmap -w <pid>`, taken while frames are presented (`--seconds 8`), lists
     `D3DMetal.framework/Versions/A/D3DMetal` [spike-notes, perf rec].
  3. Negative control: the same exe on the `+none` flavour reports "Apple M6" / 0x106b [spike-notes]. This proves
     the harness can tell the two apart.
  Not proof: a mapped libd3dshared or "builtin" in `+loaddll` [perf-30], and the absence of D3DM log lines
  [spike-notes, gptk rec 11].
  For unknown future versions, check 1 relaxes to "differs from the negative control".

---

## 15. On-hardware spike plan (main session)

Paths are repo-relative. `R=.spike/rt/winecx-gptk-4.8.3/Libraries/Wine`,
`RG=.spike/rt/winecx-4.8.3+gptk-4.0b3/Libraries/Wine`, `T=build/testprogs`. "Done" refers to spike-notes.

Every run uses this isolated env, which was new in this draft:

```sh
iso_env() { # $1 = prefix dir name under .spike/pfx
  export WINEPREFIX="$PWD/.spike/pfx/$1" WINEDEBUG=fixme-all \
         XDG_CACHE_HOME="$PWD/.spike/cache/xdg/cache" XDG_DATA_HOME="$PWD/.spike/cache/xdg/data" \
         XDG_CONFIG_HOME="$PWD/.spike/cache/xdg/config" GST_REGISTRY_1_0="$PWD/.spike/cache/gst/$1.bin"
  unset GST_PLUGIN_PATH GST_PLUGIN_PATH_1_0 GST_PLUGIN_SYSTEM_PATH_1_0 WINEMSYNC
}
```

### (A) Runnable without the GPTK image

| Step | Commands | Expected | Proves |
|---|---|---|---|
| A1 host probe (done; rerun as a doctor regression) | `sw_vers -productVersion; uname -m; /usr/bin/arch -x86_64 /usr/bin/true; echo rc=$?; /usr/sbin/pkgutil --pkg-info=com.apple.pkg.RosettaUpdateAuto; "$(xcode-select -p)/usr/bin/python3" -I -c 'import sys;print(sys.version)'; /usr/sbin/dseditgroup -o checkmember -m "$(id -un)" admin; launchctl managername` | 27.3, arm64, rc=0, receipt, 3.9.6, "is a member", Aqua | C2 prerequisites; doctor |
| A2 resumable runtime fetch (fetch done; resume is new) | `D=.spike/research/dl/rt-resume; mkdir -p "$D"; curl -fL --proto '=https' -C - -o "$D/L.tgz" https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz`, Ctrl-C at ~30 %, rerun the same command; `shasum -a 256 "$D/L.tgz"; stat -f %z "$D/L.tgz"; xattr -l "$D/L.tgz"` | `08ffabd7…8818`, 479015992, `com.apple.provenance` only | C2, C5, resumability |
| A3 export-gate parser | run the prototype `lib/gameport/runtime.py --gate` on `$R/lib/wine/x86_64-windows/ntdll.dll` and `$R/lib/wine/x86_64-unix/winemac.so`, then on Gcenx 3.0-3's `ntdll.dll` from `.spike/research/dl/` | 4.8.3 passes both; 3.0-3 lacks the dispatcher (matches gptk-46, rt-03) | C1 gate code |
| A4 isolated `+none` bottle | `iso_env a4; touch .spike/runs/a4.start; "$R/bin/wine" wineboot --init; "$R/bin/wineserver" -w`; replace the 5 shell-folder links with dirs; `"$R/bin/wine" reg add 'HKCU\Software\Wine\DllOverrides' /v winemenubuilder.exe /t REG_SZ /d '' /f`; run `$T/gp-d3d12-smoke.exe --seconds 8` and the DXVK D3D11 run as in spike A; `find ~/.cache ~/.local ~/.config ~/Library/Caches/winetricks -newer .spike/runs/a4.start 2>/dev/null` | both smoke PASS (D3D12 "Apple M6", FL 11_0); `find` prints nothing | F1 for C4; isolation (§7.2) |
| A5 `z:` strict mapping | `mkdir -p .spike/pfx/a4/exchange; ln -sfn ../exchange .spike/pfx/a4/dosdevices/z:`; rerun the A4 smoke tests | PASS; repeat in B4 and B6 with D3DMetal and the game | `strict` default decision |
| A6 msync A/B and guard | prefix a6m with `WINEMSYNC=1` on every call: wineboot + smoke ×3 each in a4 and a6m, compare `elapsed_ms`; then start a6m's `wineserver -p` with `WINEMSYNC=1` and run `wine cmd /c exit` without it | both pass; the second shows `Server is running with WINEMSYNC but this process is not` [perf-19] | `sync` default; signature fixture |
| A7 launcher prototype | build `launcher/stub.c` with `/usr/bin/clang -O2 -framework CoreFoundation`; assemble the `.app` with §10.2 keys; `codesign -s - --force X.app; codesign --verify --strict X.app; xattr -l X.app`; `open X.app` (stub runs a prototype that launches gp-d3d11-smoke); rename the root to force the missing-root alert | runs; no quarantine; alert shown; one Dock icon only (observe) | deliverable 4 (Finder launch), error dialogs |
| A8 path forms (hands-on, 2 min) | the user drags a folder named `My Game's (1)` into Terminal at a `read -r p; printf '%s\n' "$p"` prompt, and pastes the same path into Claude Code | the raw strings, saved as fixtures for §14.3 rows 5 and 10 | path matrix realism |
| A9 Steam spike (running) | evaluate `.spike/runs/steam-gptk-1` against the §12 probe | sign-in window or a failure signature | Steam (plus) |
| A10 HUD log channel | `iso_env a4; MTL_HUD_ENABLED=1 MTL_HUD_LOG_ENABLED=1 "$R/bin/wine" $T/gp-d3d12-smoke.exe --seconds 8 2>a10.err`; `/usr/bin/log show --last 2m --predicate 'subsystem == "com.apple.metal.hud"'` | `metal-HUD:` lines somewhere (stdout, stderr or log) | FPS evidence without Screen Recording [perf open q 3] |
| A11 stage-0 without the CLT | not testable here without removing the CLT (destructive); rely on stubs, and optionally a fresh Mac (user decision) | — | stays a labelled risk (§16) |

### (B) Needs the user's GPTK image (most already ran; rerun under the design's procedure)

| Step | Commands | Expected | Proves |
|---|---|---|---|
| B1 SLA before mount | the prototype reads the DMG's UDIF trailer, extracts `'RTF ' 5002`, and runs `shasum -a 256` on it | `5abb2d05…18c8` [gptk-29] | §6.3 |
| B2 non-deprecated mount (new) | `M=.spike/mnt/b2; mkdir -p "$M"; diskutil image attach --readOnly --nobrowse --mountPoint "$M" ~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg </dev/null; ls "$M"; diskutil eject "$M"` | mounts with no prompt, ejects cleanly (open [gptk open q 1]) | C2, §6.4 |
| B3 import + assemble via the prototype (done by hand) | prototype `gptk import` + assemble into `.spike/rt/b3`; `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' …/external/D3DMetal.framework`; the same for libd3dshared; `xattr -lr` before and after | 18 files byte-identical, symlinks kept, quarantine only on unverified files | C1, C3 |
| B4 smoke on D3DMetal, isolated, with proof (done non-isolated) | `iso_env b4` on `$RG` (+ A5 `z:` variant); `gp-d3d11-smoke --seconds 8` and `gp-d3d12-smoke --seconds 8`; `vmmap -w <pid>` at t+4 s; negative control on `$R` | "AMD Compatibility Mode" 0x1002/0x66af + D3DMetal mapped; control "Apple M6" | C1, C4 (programs) |
| B5 **main menu** (open) | grant Screen Recording to the terminal app (hands-on); launch the copied example game windowed (`-screen-fullscreen 0 -screen-width 1280 -screen-height 720`); `/usr/sbin/screencapture -x .spike/runs/b5/menu.png` at t+90 s; inspect, or have the user confirm by eye | main menu visible | **C4 (the last open item)** |
| B6 port-by-path end to end | prototype `port --yes -- '<game folder>'` (APFS clone), launcher, the user double-clicks it in Finder; after quit, `cd "<game folder>" && shasum -a 256 -c "$OLDPWD/.evidence/preflight/desperados3demo.sha256" \| grep -vc ': OK$'` | game window, then 0 non-OK lines | deliverables 3/4; "never write to source" |
| B7 `CX_APPLEGPTK_LIBD3DSHARED_PATH` A/B | B4 + B6 with it set to `$RG/lib/external/libd3dshared.dylib` | no regression, else keep unset | env default [rt rec 5] |
| B8 rollback drill | switch a test bottle between `+none` and `+gptk` with wineserver stopped, smoke after each; then a Wine-version switch with the snapshot restored | identity flips each time; restored prefix starts | §6.6 |
| B9 d3d10 impact (optional new testprog) | a `d3d10_smoke` on `$RG` vs `$R` | documents whether D3D10 titles need `+none` | [gptk-43] |
| B10 Steam with GPTK deployed | the §12 flow on `$RG` with helper-scoped DXVK and nvapi disabled for helpers | sign-in window → 18 | Steam (plus) [stores open q] |
| B11 settings smoke | `D3DM_MTL4=0` smoke passes; `D3DM_MAX_FPS=30 … --seconds 8` gives `frames_presented` ≈ 240 (uncapped run: 934 [spike-notes]); HUD visible (screenshot) | as stated | §9 mappings |

---

## 16. Risks and open questions

**Risks.**
1. **The free runtime rests on one maintainer chain.** It has no licence texts [rt-50], unlicensed scripts
   [rt-17], no attestation [rt-15] and inputs from closed nixpkgs 25.05 [rt-16].
   - Mitigations: pins plus a cached archive, the watch list in §1, the F2 path, and LGPL source pointers.
2. **Rosetta's general-purpose life ends with macOS 27, and D3DMetal 4.0b3 is x86_64-only** [rt-36, rt-41, plat-19,
   gptk-27]. Whether Wine counts as a "legacy game" on macOS 28 is unknown [plat open q]. doctor warns on 28 or
   later.
3. **GPTK 4 is a beta.** A final release may change the layout or ABI. libd3dshared patches Wine's call tables
   [rt-40], so a Wine bump can break the pairing [rt open q]. A December final is only a guess [gptk-54,
   unverified]. Mitigations: the selftest before any switch, and side-by-side flavours.
4. **The CLT is required, and its Python is 3.9.6, past upstream end-of-life** [devtools-38, rel-08]. Apple may
   change or remove it [plat-30], and the headless CLT install is unproven on 27.3 [plat-15]. Mitigations: 3.9
   syntax tested on 3.14 as well, and stage 0 explains the next step without Python.
5. **The licence gate is only gameport's prompt**, because hdiutil did not prompt [plat-32]. `diskutil image
   attach` licence behaviour is unknown [gptk open q 1].
6. **C4 is not met yet** (main menu unseen), and Screen Recording is a hands-on grant [spike-notes].
7. **Native-first DLL loading.** Proxy DLLs in game folders win over D3DMetal unless overridden [compat-42]. This
   is static evidence only [compat open q 1].
8. **Apple's d3d10 replaces Wine's in the GPTK flavour** [gptk-43]. Mitigated by routing to `+none` and spike B9.
9. **Steam:** P2P asserts [stores-23], #403 [rt-35], CEF black windows [stores-17, stores-18]. It stays
   best-effort.
10. **TCC attribution for launchers is unverified** [plat-37]. The Info.plist usage keys are a precaution.
11. **Strict `z:` mapping may break path conversions** (inference from `ntdll_get_dos_file_name` [rt-40]). Gated on
    spikes A5 and B6.
12. **The macOS build here is a 27.3 beta**: `game-test-tool` ships only on betas and is present [plat-20], and the
    platform topic notes Apple titles the 27.3 notes "Beta 2". Platform facts need re-checking on a release build.
13. **GOG multi-part installers** may defeat static inspection [compat-52].
14. **Anti-cheat and DRM detection** has blind spots (VAC, Denuvo Anti-Tamper [compat-12]) and hint-only rules
    [compat-59].
15. **Disk use:** a runtime is about 1.4 GB per flavour on disk before clone sharing, the toolchain is about
    0.8 GB, and each bottle is about 0.6 GB [rel-22, devtools-48].

**Open questions for the main session or the user.**
1. Does the Steam spike (A9) reach the sign-in window on 4.8.3, and which overrides did it need?
2. `strict` vs `standard` `z:` default (A5, B4, B6), and msync on or off (A6).
3. Does `diskutil image attach` mount the SLA image silently, and does `diskutil eject` detach it (B2)?
4. Does `${CLAUDE_SKILL_DIR}` survive a symlinked skill folder or a repo path with spaces, and do `allowed-tools`
   rules match quoted commands [claudecode open q 3]? Does auto mode keep skill grants [claudecode open q 1]? Does
   a grant survive an AskUserQuestion answer [claudecode-57]?
5. Should the default root be space-free (for example `~/Library/gameport`) to protect third-party scripts, even
   though Windows programs never see it? This draft keeps the standard location and tests spaces.
6. Where does `MTL_HUD_LOG_ENABLED` output go for a Wine process (A10)?
7. Is the D3DMetal cache dir name the exe basename [perf open q 9]?
8. Project name: "gameport" collides with an active GPL project and the Linux joystick subsystem [devtools-33,
   devtools-34]. This is the user's call, to make before any public commit [devtools rec 1].

---

## Appendix A. Extra facts checked for this draft (2026-11-18)

Downloaded pages and sources are in `.spike/research/design-reliability/` (git-ignored). Local commands ran
read-only on the target Mac.

| ID | Fact | Source | Checked via |
|---|---|---|---|
| rel-01 | Inno Setup: `/VERYSILENT`, `/SP-`, `/SUPPRESSMSGBOXES` ("Only has an effect when combined with /SILENT or /VERYSILENT"), `/NORESTART`, `/NOICONS`, `/NOCANCEL`, `/LOG="filename"`, `/DIR="x:\dirname"` ("A fully qualified pathname must be specified") | https://jrsoftware.org/ishelp/topic_setupcmdline.htm | curl + text extract |
| rel-02 | Inno exit codes: "0 Setup was successfully run to completion"; 1 failed to initialize; 2 cancel before install; 3 and 4 fatal errors; 5 cancel during install; 7 and 8 Preparing-to-Install stops (8 needs a restart) | https://jrsoftware.org/ishelp/topic_setupexitcodes.htm | curl |
| rel-03 | NSIS: "/S runs the installer or uninstaller silently". `/D` "must be the last parameter used in the command line" and "must not contain any quotes, even if the path contains spaces"; "Only absolute paths are supported." | https://nsis.sourceforge.io/Docs/Chapter3.html | curl |
| rel-04 | Wine 11.19 msiexec parses `/i` (l.723), `/l` (l.898), `/q` with `n` (l.998) and `/passive`, which appends `REBOOTPROMPT="S"` (l.1044-1047) | raw wine-mirror `wine-11.19/programs/msiexec/msiexec.c` | curl + grep |
| rel-05 | winemenubuilder 11.19 writes menus to `%s/.config/menus/applications-merged` and data to `%s/.local/share` under `WINEHOMEDIR`, unless `WINE_HOST_XDG_CONFIG_HOME` or `WINE_HOST_XDG_DATA_HOME` is set (l.2831-2842). ntdll prefixes host `XDG_*` variables with `WINE_HOST_` (`is_special_env_var`: `STARTS_WITH( var, "XDG_" )`) | `programs/winemenubuilder/winemenubuilder.c`, `dlls/ntdll/unix/env.c` @wine-11.19 | curl + grep |
| rel-06 | `WINEDLLOVERRIDES`: "The library may also be disabled ('')" | `tools/wine/wine.man.in` @wine-11.19 | curl + grep |
| rel-07 | winetricks 20260125-next: on macOS `XDG_CACHE_HOME="${XDG_CACHE_HOME:-${HOME}/Library/Caches}"` and `W_CACHE="${W_CACHE:-${XDG_CACHE_HOME}/winetricks}"`; it links `W_CACHE` into `dosdevices` temporarily (l.4886-4887) | raw Winetricks/winetricks master `src/winetricks` | curl + grep |
| rel-08 | "As of 2025-10-31, 3.9 has reached the end-of-life phase of its release cycle." | https://peps.python.org/pep-0596/ | curl |
| rel-09 | `cp -c`: "copy files using clonefile(2)"; on another filesystem "cp will fallback to using copyfile(2)". `-R` "also causes symbolic links to be copied, rather than indirected through"; a source ending in `/` copies the directory's contents | `man cp` (macOS 27.3) | man |
| rel-10 | `diskutil image` subcommands: attach, info, create, resize, chpass (no detach). `diskutil eject [force] MountPoint\|DiskIdentifier\|DeviceNode`. attach takes `--readOnly --nobrowse --mountPoint --mountOptions --noMount --plist` | `diskutil image`, `diskutil eject`, `diskutil image attach` usage | ran (usage only) |
| rel-11 | codesign: "exits 0 if all operations succeed", 1 on failure, 2 for invalid arguments, 3 when a path "failed to satisfy the requirement specified with the -R option" | `man codesign` DIAGNOSTICS | man |
| rel-12 | sysexits defines EX_USAGE (64) through EX_CONFIG (78) | `man sysexits` | man |
| rel-13 | `/private/var/select/sh -> /bin/bash`; `/bin/dash` exists (420992 B) | this Mac | `ls -l` |
| rel-14 | `otool -L` shows libxcselect in python3, clang, make, nm and otool (200560-byte shims), and not in jq, textutil, osascript, osacompile, xattr, ditto, diskutil, hdiutil, file, getconf, tmutil, log, pgrep, plutil, iconutil or sips. `vmmap` (392960 B) links both libxcselect and CoreSymbolication, so CLT-free behaviour is unverified | this Mac | `stat`, `otool -L` |
| rel-15 | `launchctl managername` prints `Aqua` in this GUI session; man: "prints the name of the launchd job manager" | this Mac; `man launchctl` | ran |
| rel-16 | Claude Code's Bash tool environment here has `CLAUDECODE=1` | this Mac | `env` |
| rel-17 | Spike prefix `.spike/pfx/game-gptk/dosdevices`: `c: -> ../drive_c`, `z: -> /`; users `crossover`, `Public` | repo `.spike` | `ls -l` |
| rel-18 | 4.8.3 layout: `lib/wine/{i386-windows (829 entries), x86_64-windows (752), x86_64-unix}`; `share/wine/{fonts,gecko (2.47.4 x86/x86_64),mono (wine-mono-11.3.0),nls,wine.inf,winmd}`; `Libraries/DXVK/{dxvk.conf,x32,x64}`, `Libraries/DXMT/{x32,x64}`; x86_64-windows has msiexec, reg, start, taskkill, tasklist, wineboot, winecfg and winemenubuilder `.exe` | `.spike/rt/winecx-gptk-4.8.3` | `ls` |
| rel-19 | Homebrew `7.0.14` (published 2026-11-16T09:31:45Z) `Homebrew.pkg`, 155283700 B, digest `sha256:8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789` | `gh api repos/Homebrew/brew/releases/latest` | gh api |
| rel-20 | Test programs print `key=value` via `gp_report`; `gp_finish` adds `result=pass\|fail`, `exit_code`, `reason`; exit enum PASS 0, USAGE 2, WINDOW 10 … CLOSED 17; options `--frames --seconds --width --height --report` | `testprogs/common.{h,c}`, `d3d1{1,2}_smoke.c` | read |
| rel-21 | `.spike/run-snap.sh` exports only `WINEPREFIX`, `WINEDEBUG` (default `err+all,fixme-all`) and `GST_DEBUG`. The caller env was not recorded [rt-43], so "spike B ran msync-off" is inference | `.spike/run-snap.sh` | read |
| rel-22 | `du -sk`: base runtime 1389472 KiB, assembled 1456448 KiB (du counts clones in full), the smoke-test prefix 635000 KiB, the game prefix 8003336 KiB (includes the clone) | `.spike/rt`, `.spike/pfx` | `du -sk` |
