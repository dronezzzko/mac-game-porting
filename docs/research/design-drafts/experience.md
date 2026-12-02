# gameport design draft: end-user experience first

Draft for the lead, 2026-11-18. Angle: the shortest path from a fresh clone to playing a Windows game the
user owns from a Finder launcher, with clear path prompts, skills that feel natural in Claude Code, good
defaults per game and a troubleshooting loop that never dead-ends.

Inputs: all nine verified topic files in `docs/research/topics/`, `docs/research/spike-notes.md`, and 16
small lookups made for this draft (exp-01 to exp-16 in §0.3). Rows marked refuted are not used. Rows marked
unverified appear only as labelled assumptions. Every fact cites its ID; "inference" marks reasoning that no
source states.

## 0. Experience goals, conventions, new evidence

### 0.1 The target experience

```text
1. Put the repo on the Mac (git clone, or a downloaded folder).
2. Download Apple's "Evaluation environment for Windows games" (Apple Account sign-in); leave it in Downloads.
3. Terminal:  cd gameport && ./setup        # admin password once, Apple licences shown, the rest is automatic
4. Terminal:  claude     then   /gameport-port ~/Games/MyGame     (or type /gameport-port and drag the folder in)
5. Finder:    double-click "MyGame" in ~/Applications/Gameport
```

Principles that every section below follows:
- **P1, one command per phase.** Every wait is explained up front with its size and its reason.
- **P2, no dead ends.** Every failure ends with one next step and a distinct exit code (§5.3). The skills turn
  exit codes into questions for the user.
- **P3, no surprises.** Inspection is read-only and a plan is shown before any change. The original game folder
  is never written. Every change is recorded and can be undone.
- **P4, defaults over options.** D3DMetal where it applies, a windowed first launch, an isolated bottle, a copy
  rather than in-place. Expert switches exist but stay out of the way.

### 0.2 Conventions

- `<repo>` is the checkout. `<root>` is the state root, by default `~/Library/Application Support/gameport`.
  `<id>` is a game id such as `my-game`.
- **Brief vs. notes.** The computed brief says the user's GPTK image is not downloaded. spike-notes.md records
  the user's 4.0 beta 3 DMG downloaded, inspected and used for spike B (gptk-41, rt-43). §15 plans both phases
  and marks the B steps that spike B already covered.
- The name "gameport" is kept as the working name. It collides with an active GPL project and other uses, while
  "bottlesmith" was clear in every check (devtools-32 to devtools-35). Renaming is the user's call and should
  happen before the first public commit.

### 0.3 Evidence added for this draft (all checked 2026-11-18)

| ID | Fact | Source / command | Excerpt |
|---|---|---|---|
| exp-01 | frankea/winecx-gptk `runtime-v4.8.3` (2026-11-15) is still the newest frankea release (before it: runtime-v4.6.4, 2026-08-29). The release is **not immutable**. Homebrew's 7.0.14 release is immutable. | `gh api repos/frankea/winecx-gptk/releases`; `…/Homebrew/brew/releases/tags/7.0.14` | `runtime-v4.8.3 … immutable=false`; Homebrew `true` |
| exp-02 | dappermint/winecx-gptk `runtime-v4.8.1` (2026-10-25) is the newest dappermint release. It pins the same winecx commit as 4.8.3, with DXVK 1.10.3, DXMT 0.80 and MoltenVK 1.4.2. `Libraries.tar.gz` is 458,712,088 B, sha256 `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`. | `gh api …/dappermint/winecx-gptk/releases/tags/runtime-v4.8.1` | "winecx \| `9f3f6447844add700bc0dde650e4f398fd5f69ab`"; "Built from 58b27bf5…" |
| exp-03 | Homebrew.pkg 7.0.14 is 155,283,700 B, sha256 `8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789`. | `gh api …/Homebrew/brew/releases/tags/7.0.14` | `Homebrew.pkg 155283700 sha256:8d7adb3c…3789` |
| exp-04 | **Launcher stub.** `/usr/bin/osacompile` is a real base-OS binary (173,552 B). It builds an applet with a universal `Contents/MacOS/applet` stub, ad-hoc signed, with no `CFBundleIdentifier`. Its Info.plist already holds `NSMicrophoneUsageDescription` and `NSCameraUsageDescription`.<br>**Re-signing.** After `plutil -insert` edits and `codesign --force -s -`, the bundle verifies with the new identifier and a cdhash designated requirement. `spctl -a -t execute` rejects it, which is expected for ad-hoc code. Only `com.apple.provenance` xattrs were set. | probe applet in `.spike/research/experience/applet-probe/` (built, never run) | "Format=app bundle with Mach-O universal (x86_64 arm64)"; "satisfies its Designated Requirement"; "rejected" |
| exp-05 | **Shell folders in the runtime's Wine** (winecx 9f3f644):<br>- shell32 reads `user-dirs.dirs` from `WINE_HOST_XDG_CONFIG_HOME` (falling back to `$WINEHOMEDIR/.config`) and accepts values that start with `/` or `$HOME/`.<br>- If the target is missing it falls back to `$HOME/Documents` and the like; mountmgr "ignore[s] nonexistent link targets".<br>- mountmgr unlinks old links and removes empty folders; a non-empty folder causes a collision and is left in place.<br>- ntdll passes unix `XDG_*` variables into Windows as `WINE_HOST_XDG_*`. | raw `dlls/shell32/shellpath.c`, `dlls/mountmgr.sys/unixlib.c`, `dlls/ntdll/unix/env.c` @9f3f644 | `if (*p != '/' && strncmp( p, "$HOME/", 6 )) continue;` |
| exp-06 | `dosdevices/c:` → `../drive_c` and `z:` → `/` are created only when `mkdir("dosdevices")` succeeds, that is, in a new prefix. | `dlls/ntdll/unix/server.c` @9f3f644 lines 1350-1356 | `symlink( "/", "dosdevices/z:" );` |
| exp-07 | **winemenubuilder in this runtime:**<br>- It runs in CrossOver mode: `cx_mode = 1`, data goes to `<prefix>/windata/cxmenu`, and it spawns `wineshelllink` through a PATH lookup.<br>- The 4.8.3 `Wine/bin` holds only wine, wine64, wineloader and wineserver.<br>- The wine.inf RunServices entry for winemenubuilder is commented out (`;(cw)`). Instead, shell32 runs `winemenubuilder.exe -w "<lnk>"` every time a shortcut is saved (`StartLinkProcessor`).<br>- A load-order string without `n` or `b` means disabled. | `programs/winemenubuilder/{cxmenu,winemenubuilder}.c`, `dlls/shell32/shelllink.c`, `loader/wine.inf.in`, `dlls/ntdll/unix/loadorder.c` @9f3f644; `ls` of `.spike/rt/winecx-gptk-4.8.3/Libraries/Wine/bin` | `int cx_mode = 1;`; `swprintf( buffer, len, L" -w \"%s\"", szLink );` |
| exp-08 | **Installer switches:**<br>- Inno Setup: `/SP-`, `/SILENT`, `/VERYSILENT`, `/SUPPRESSMSGBOXES`, `/NORESTART`, `/LOG="file"`, `/DIR="x:\dirname"`; `/NOICONS` pre-checks "Don't create a Start menu folder".<br>- NSIS: `/S` and `/D=`, where `/D` must be last and unquoted.<br>- msiexec: `/i`, `/quiet`, `/passive`, `/qn`, `/norestart`, `/L*V <log>`. | jrsoftware.org/ishelp/topic_setupcmdline.htm; nsis.sourceforge.io/Docs/Chapter3.html; learn.microsoft.com …/windows-commands/msiexec | NSIS: "must be the last parameter used in the command line and must not contain any quotes" |
| exp-09 | **Dragged and pasted paths:**<br>- Apple's Terminal guide says a dragged item's "absolute path appears on the command line" and shows the escape form `My\ Disk`; it does not say whether dragged paths are escaped.<br>- The Claude Code pages fetched document drag-and-drop for images only, and say invisible Unicode is stripped from prompts with a notice. | support.apple.com/guide/terminal/trml106 and apd3cf6fe02…; code.claude.com/docs/en/common-workflows.md, interactive-mode.md | "The item’s absolute path appears on the command line."; "Removed 3 invisible characters from your prompt" |
| exp-10 | **Real binaries:** osacompile, osascript, codesign, ditto, plutil, xattr, sips, iconutil, vmmap, textutil, lsof, getconf, log, screencapture, diskutil, hdiutil, softwareupdate, installer, pkgutil and arch.<br>**CLT shims** (200,560 B): nm, make, python3 and SetFile. | `stat -f %z`, `file` | `/usr/bin/nm 200560 CLT-SHIM` |
| exp-11 | **Main-session Steam spike** (`.spike/runs/steam-gptk-1`):<br>- `SteamSetup.exe /S` exited 0 in 3 s, leaving `Steam.exe` and `uninstall.exe`.<br>- For 2 minutes the only window was class `BootstrapUpdateUIClass`, titled "Steam".<br>- The first process then exited 42 while a relaunched `Steam.exe` (etime 00:10) kept running. The spike's loop stopped at that point, and no sign-in window was seen. | timeline.txt, ps.txt, winlist-8.txt (spike outputs, not Steam data) | `steam exit=42`; `class="BootstrapUpdateUIClass" title="Steam"` |
| exp-12 | **Test programs.**<br>- Output: `key=value` lines for program, api, wine_version, adapter, vendor_id, device_id, feature_level, swap_effect, frames_presented, elapsed_ms, readback_*, result and exit_code.<br>- Exit codes 0, 2 and 10-17 (`testprogs/common.h`).<br>- Rendering: clear, present and read back the centre pixel (expected `336699ff`), with no shader compiler. | `testprogs/*.c`; `.spike/runs/d3d12-gptk-quarantined/wine.out` | `adapter=AMD Compatibility Mode`, `vendor_id=0x1002`, `result=pass` |
| exp-13 | The 4.0b3 `License.rtf` sha256 in full is `5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8` (prefix as in gptk-29). | grep of `.spike/research/gptk-verify/` captures | `5abb2d059be2…118c8` |
| exp-14 | `ps -E` showed the environment of the calling shell but not of a child `/bin/sleep` that had a variable set. Scoping Wine processes by `WINEPREFIX` via `ps` therefore cannot be relied on (not tested on Wine processes). | local probe | `grep -c GP_PROBE` → `0` |
| exp-15 | **AppleScript errors.** In `do shell script`, the error number is the command's exit status and the message is its stderr. | `osascript -e 'try' -e 'do shell script "echo … >&2; exit 54"' …` | `54 \| Game could not start: see log` |
| exp-16 | `getconf DARWIN_USER_CACHE_DIR` (a real binary) returns the per-user `/var/folders/…/C/` directory, under which D3DMetal keeps `d3dm/<game>/shaders.cache` (gptk-39). | local command | `/var/folders/…/C/` |

## 1. Runtime choice

Criteria from the user, in priority order:
- **C1:** unmodified GPTK 4 D3DMetal on macOS 27.
- **C2:** unattended install, except for user-only steps.
- **C3:** licence-clean.
- **C4:** the example game reaches its main menu, and the D3D11 and D3D12 test programs render.
- **C5:** maintained and pinnable.
- **C6:** free.
- **Steam:** bonus, not required.

| Candidate | C1 | C2 | C3 | C4 | C5 | C6 | Steam (bonus) |
|---|---|---|---|---|---|---|---|
| **frankea/winecx-gptk runtime-v4.8.3** (Wine 11.19 + CrossOver 26.3 patches; same bytes as frankea/Whisky v4.8.3) | **Yes.** D3D11 and D3D12 rendered through unmodified 4.0b3; 18 files byte-identical; vmmap shows D3DMetal (rt-43, gptk-46) | **Yes.** curl, sha256 and tar; no installer; no quarantine (rt-13, rt-49) | **Yes, with notices.** Upstream release, no Apple files (rt-17). Scripts unlicensed, archive has no licence texts (rt-17, rt-50): copy nothing, re-host nothing, list LGPL sources | **Partly.** Tests pass (rt-43). The game renders on D3DMetal, both boot videos decode fully, its window is up at t+75 s and it quits cleanly (unity-41, unity-42). The main menu has not been seen | **Yes, with risks.** Recent releases, digest plus `.sha256` (rt-13, exp-01). Mutable release (exp-01), no attestation (rt-15), closed nixpkgs 25.05 inputs (rt-16) | Yes | **Claimed:** "Steam installed, signed in and used", and a Steam game ran on D3DMetal (rt-19, stores-22). P2P assert open (stores-23), #403 open (rt-35). Sign-in not yet seen here (exp-11) |
| dappermint/winecx-gptk runtime-v4.8.1 | Unknown. Same winecx 9f3f644 source (exp-02); not run | Yes (rt-18) | Yes, with notices (rt-17) | Unknown | Yes, with risks. Digest only, mutable (exp-02) | Yes | Unknown |
| frankea/Whisky v4.8.4-beta.1 engine | Unknown: "Beta engine. Not installed automatically." (rt-18) | Yes | Yes, with notices | Unknown | Partly. Prerelease, digest only | Yes | Partly. Fixes the P2P assert; "Not yet tested … Steam's own networking" (stores-23) |
| CrossOver 26.3.0 | No as shipped: D3DMetal 3.0 (rt-27, gptk-21). A GPTK 4 swap edits a sealed app that updates revert (rt-29) | Partly. CLI usable (rt-28); licence or trial is a user step | Yes (vendor download) | Unknown. Unity video is "to be measured" (unity rec 10) | Yes. sha256 from cask and MacPorts (rt-27) | **No** (paid; 14-day trial, rt-25) | Partly. CrossTie installs Steam (stores-43); its CEF on 26.3 is unknown |
| CrossOver Preview (native ARM64 build) | No (inference): D3DMetal 4.0b3 is x86_64 only, so an arm64 Wine cannot load it (rt-41, rt-48) | Unknown (blog post returned 403, rt-48) | Yes | No for D3DMetal | Unknown | No | Unknown |
| Procyon (patches a CrossOver copy) | Unknown: "will patch your copy of crossover" (rt-29) | Unknown | Unknown | Unknown | Unknown | No (needs CrossOver) | Unknown |
| Soju engine-v1.10 | Unknown. CX 26.3 sources; binary not inspected (rt-30) | Partly. Needs extra dylibs and `DYLD_FALLBACK_LIBRARY_PATH` (rt-30, runtimes rec 5) | Yes (GPL-3.0) | Unlikely: "no GStreamer support yet" (rt-30; inference: boot videos fail) | Partly. Digest only, published 2026-11-17 | Yes | Partly. Uses a separate upstream Wine; has a GPTK mode (rt-30) |
| Sikarugir WS12WineSikarugir11.0_1 | Unknown. Hooks present (rt-32) | Partly. No GStreamer, MoltenVK or freetype (rt-32) | Unknown. Source unpublished (rt-32) | Unlikely (no GStreamer; inference) | No (source unpublished) | Yes | Unknown |
| Gcenx game-porting-toolkit 3.0-3 (Wine 7.7) | **No.** 4.0b3 needs `__wine_unix_call_dispatcher` (rt-03, rt-38, gptk-19) | Partly. Tap trust, quarantine, re-sign (rt-04, plat-05) | No. Bundles Apple's D3DMetal 3.0, re-signed ad hoc (rt-04, gptk-51) | No (follows C1) | No. Last push 2026-03-03 (rt-01) | Yes | No (stores-16, rt-34) |
| apple/homebrew-apple formula 1.1 | No (Wine 7.7; rt-03) | No. Cannot build: openssl@1.1 is gone (rt-05) | Yes | No | No (frozen 2023) | Yes | No |
| Gcenx macOS_Wine_builds 11.21 / Gcenx-tap casks / Whisky 3.1.1 engine (Gcenx 11.0_1) | No. No `macdrv_functions` (rt-10, rt-44, gptk-20); GPTK 4 over Wine 11 dies (rt-12, rt-45) | Partly (rt-09; plat-02, plat-06) | Yes | No for D3DMetal | Yes (digest, rt-09) | Yes | Partly. Works with DXVK and soju fixes, without D3DMetal (rt-34) |
| Gcenx wine-crossover 23.7.1-1 (Gcenx/winecx) | No. Removed: repo and asset return 404, and the cask was deleted on 2026-04-16 (rt-07) | No | n/a | No | No | Yes | n/a |
| homebrew/cask wine-stable, wine@devel, wine@staging | No (as above) | No. Disabled since 2026-09-01, no bypass (rt-08, plat-04) | Yes | No | No | Yes | n/a |
| WineHQ upstream (11.22; macOS pool) | No (rt-10, rt-44) | No. Newest macOS packages are 5.0 and 5.7 (rt-08) | Yes | No | Partly | Yes | Unknown |
| Mythic engine | No. Feed tops out at GPTK 3.0.0 (rt-33) | Partly | Unknown | No | No. Archived, plain-http feed (rt-33) | Yes | Unknown |
| easyrider heroic-gtpk4.0-b3 | No. Byte-patches Apple's DLLs (rt-42; §2D in gptk-32) | n/a | No (gptk-32) | n/a | n/a | Yes | n/a |
| Self-built from crossover-sources-26.3.0 or dappermint/winecx@9f3f644 | Unknown. No top-level macOS build script (rt-31) | No. Long toolchain build (inference) | Yes for LGPL sources (rt-31, rt-14); the unlicensed harness cannot be reused (rt-17) | Unknown | Partly. Tarball sha256 `ac99c8ca…6872` (rt-31) | Yes | Unknown |

Not scored as runtimes: Highball and holt-d3dmetal re-host Apple's D3DMetal (gptk-51). They are payload sources,
and C3 excludes them.

**Verdict: no candidate meets every criterion with evidence today.**
- **Best candidate:** frankea/winecx-gptk runtime-v4.8.3 meets C1, C2, C3, C5 and C6.
- **Its gap is C4.** The test programs render through D3DMetal. The example game renders through D3DMetal and
  plays its boot videos, but nobody has seen its main menu, because spike B had no Screen Recording.
- **Every other candidate** fails C1 or C6, or is unverified.

**Primary:** frankea/winecx-gptk runtime-v4.8.3, with the user's GPTK 4.0b3 overlaid unmodified as Apple's Read
Me describes (rt-25, gptk-16). Spike step B5 (§15) closes C4.

**Fallbacks, best documented first:**
- **F1, runtime rollback slot, free:** dappermint/winecx-gptk runtime-v4.8.1.
  - It is an independent build of the same winecx 9f3f644 source, with sha256 `e8b23baf…57d7` (exp-02, rt-18).
  - It stays a candidate until spike steps A13 and B3 pass on it.
- **F2, per-game renderer fallback, free, same runtime:** DXVK 1.10.3 for D3D10/11, vkd3d for D3D12, DXMT 0.80
  and wined3d, all shipped inside the runtime (rt-16, perf-n09).
  - It is not D3DMetal, so it fails C1 by definition.
  - It is proven for the test programs: D3D12 passed on vkd3d and D3D11 passed with DXVK (spike-notes).
  - It is used automatically while no GPTK is imported.
- **F3, paid, for owners only:** the CrossOver 26.3 backend with its own D3DMetal 3.0. It fails C1 for GPTK 4 and
  fails C6.

**What would change the choice:**
- If B5 fails on 4.8.3: run it on F1, then on CrossOver as the control (runtimes rec 1).
- If a newer winecx-gptk appears (series 4.9 on Wine 11.21 was built on CI but not published, rt-18): install
  it side by side with `gameport runtime install` and promote it only after `selftest` and B5 pass.

### 1.1 CrossOver as an optional backend (owners only)

- **Detection:** `CrossOver.app` in `/Applications` or `~/Applications`; read its version from Info.plist.
- **Bottles:** always under `CX_BOTTLE_PATH=<root>/crossover-bottles`, so existing CrossOver bottles are never
  touched (rt-28, runtimes rec 6). Create one with
  `…/SharedSupport/CrossOver/bin/cxbottle --create --bottle <id> --template win10_64`.
- **Launch:** `…/bin/wine --bottle <id> --cx-app <exe>` (rt-28).
- **Hands off:** never write into CrossOver.app, and offer no GPTK 4 swap (the app is sealed and Sparkle updates
  revert the swap, rt-29).
- **Format:** the same recipe format. Backend-specific keys map to CrossOver's own variable (`CX_GRAPHICS_BACKEND`,
  perf-24) and are ignored on the free runtime.

## 2. Implementation language and structure

| Concern | (i) bash 3.2 stage 0 + Python 3.9 stdlib CLI on the CLT python3 | (ii) all bash 3.2 |
|---|---|---|
| Fresh Mac | Stage 0 uses only base binaries (exp-10, plat-30). Python appears with the CLT, which stage 0 installs (plat-13) | Runs without the CLT |
| Paths with spaces, quotes, `$`, unicode | `subprocess` argv lists, no word splitting, `--` before user paths | Every expansion must be quoted; bash 3.2 runs some bash-4 code silently wrong (devtools-37, devtools-46) |
| Data | `json`, `plistlib`, `struct`, `hashlib`. `re` compiles all 401 SteamDB rules after 3 rewrites (compat-48). PE parsing fits the stdlib (compat-39). The DMG trailer licence can be read (gptk-29, gptk-47) | `/usr/bin/jq` 1.7.1 (fresh-install presence unverified, plat-30); PE parsing with `od`/`dd`; no PCRE |
| Tests | `unittest` in the stdlib; macOS runners have `/usr/bin/python3` 3.9.6 (devtools-22, devtools-23, devtools-25) | No bats on the base OS; a hand-made harness |
| Lint | ruff 0.17.5 with `target-version = "py39"` (devtools-08, devtools-11), plus ShellCheck and shfmt for the small shell part | ShellCheck cannot enforce bash 3.2 (#2615, devtools-37), so a denylist grep is needed for everything |
| Risks | CLT Python 3.9 is upstream EOL. LibreSSL 2.8.3 lacks TLS 1.3 (devtools-38), so use curl for downloads. Apple warns bundled runtimes may go away (plat-30): code stays 3.9+ compatible and `GAMEPORT_PYTHON` can point at any 3.9+ | Fewer moving parts |

**Decision: (i).**
- Stage 0 is a short bash 3.2 script that does only what must happen before Python exists: preflight, all root
  steps in one place, then a hand-off.
- Everything else is Python 3.9 stdlib, which wins on testability (stubbed `Runner`), quoting safety (argv lists)
  and lint tooling (ruff).

```text
<repo>/
  setup                         stage 0: bash 3.2, base-OS binaries only, idempotent, --dry-run, --non-interactive
  bin/gameport                  bash 3.2 wrapper: picks a python3 >= 3.9 without the CLT prompt, execs the CLI with -I
  lib/gameport/                 Python 3.9 stdlib package (no third-party imports, enforced by a test)
    cli.py errors.py            argparse tree; GameportError(code, kind, message, next_step)
    system.py                   Runner: absolute tool table, clean env, timeouts, call log (the test seam)
    paths.py                    path-input normaliser (§5.4)
    state.py manifest.py        <root>, locks (fcntl), atomic JSON writes, install manifest
    download.py                 curl -fL --retry, resume, hashlib verify
    bootstrap.py doctor.py      setup stage 1, doctor checks
    runtime.py toolkit.py       runtimes, GPTK import, engine assembly (§6)
    pe.py macho.py dmg.py lnk.py  readers: PE/COFF, Mach-O arch + exports, UDIF trailer licence, .lnk targets
    inspect.py rules/           inspection engine + data files (§8)
    wine.py bottle.py installers.py deps.py settings.py recipe.py
    launch.py supervise.py launcher.py diagnose.py selftest.py store_steam.py
  testprogs/                    Windows test programs (C sources; built locally, never committed)
  recipes/                      curated shareable recipes (JSON)
  .claude/skills/gameport-*/    SKILL.md, scripts/gameport (wrapper), references/*.md
  .claude/settings.json         deny rules (defence in depth)
  tests/                        unittest suites, stubs/, fixture builders (no binaries)
  tools/                        verify.sh, devtools.json, fetch-devtools.sh, check_skills.py, check_docs.py, scan_repo.py
  Makefile                      verify, verify-hw, testprogs, fmt
  .github/workflows/ci.yml      Tier A (§14)
  README.md CLAUDE.md LICENSE (MIT) THIRD_PARTY.md
```

**Process model:**

```text
./setup ──(root steps once: CLT, Rosetta, Homebrew)──► exec bin/gameport setup --stage1 ──► runtime, GPTK, self-tests
Claude Code skill ──► .claude/skills/<s>/scripts/gameport ──► bin/gameport ──► python3 -I lib/gameport
Finder launcher ──► <root>/tool (symlink to bin/gameport) game launch <id> --from-launcher
```

**Shell rules:**
- Start with `#!/bin/bash` and `set -euo pipefail`, and fix `PATH=/usr/bin:/bin:/usr/sbin:/sbin`. Tests may
  prepend stubs through `GAMEPORT_TEST_PATH` only.
- Call only real base binaries (exp-10).
- Never call `/usr/bin/python3`, `git`, `make` or `nm` until `xcode-select -p` succeeds and the tool exists in
  that developer dir. This is Homebrew's own guard against the install prompt (plat-13, platform rec 4).
- Resolve symlinks with a `readlink` loop, not `-f`.

**Python rules:**
- Run under `-I` and set `sys.pycache_prefix=<root>/cache/pycache` before imports.
- Use argv lists only, never `shell=True`, and set a timeout on every call.
- Download with `/usr/bin/curl` and verify with `hashlib`.
- Use JSON, not TOML: there is no `tomllib` on 3.9 (devtools-38).

## 3. Components: source, pin, verification

| Component | Exact source | Pin | Verification | Installed when / by | Facts |
|---|---|---|---|---|---|
| Command Line Tools | Software Update label "Command Line Tools for Xcode-…" through the headless marker (unverified on 27.3, plat-15); fallback `xcode-select --install` (exit 21 without a TTY) | Not pinnable (Apple serves the current one). Record `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables` (27.2.0.0.1792721180 here) | Present when `xcode-select -p` succeeds and `<dev>/usr/bin/python3` exists | Stage 0 (root) | plat-11, plat-13 to plat-15, spike-notes |
| Rosetta 2 | `softwareupdate --install-rosetta --agree-to-license`, after explicit consent | OS-managed. Record receipt `com.apple.pkg.RosettaUpdateAuto` | `arch -x86_64 /usr/bin/true` exits 0; receipt present. Re-checked by every doctor run, because Rosetta is not restored after major upgrades | Stage 0 (root) | plat-16 to plat-18 |
| Homebrew (default on; `--no-homebrew` skips it) | `https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg` | sha256 `8d7adb3c…3789`, immutable release | sha256; `pkgutil --check-signature` = Developer ID Installer, Team ID 927JGANW46, notarized; `spctl -a -t install` exits 0. Then `installer -pkg … -target /`. Any existing 7.x is accepted untouched | Stage 0 (root) | exp-03, plat-12, plat-44 |
| winetricks (pulls cabextract, p7zip) | homebrew/core `winetricks` 20260125 | Record the version. Calls use `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1`. `brew pin` only with `--pin-brew` | Homebrew's bottle checksum (`all` bottle `ae2359e4…485c`) | Stage 1 | plat-08, plat-09, plat-54 |
| osslsigncode (optional) | homebrew/core `osslsigncode` 2.16 | As above | CA bundle `code_signing_ca.pem` @`6631a5f1…`, sha256 `51fdd262…d4f6` | On demand (store route) | devtools-27, devtools-50, stores-47 |
| **Wine runtime (primary)** | `https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz` | 479,015,992 B, sha256 `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`. The `.sha256` asset must agree. The release is mutable, so this hash is the trust anchor | hashlib, then gates:<br>- `ntdll.dll` exports `__wine_unix_call_dispatcher`<br>- `winemac.so` exports `_macdrv_functions`<br>- GStreamer has isomp4, an H.264 decoder and an AAC decoder<br>- `wine --version` prints wine-11.19 | Stage 1 | rt-13, rt-14, gptk-46, unity rec 1, exp-01 |
| Wine runtime (rollback slot) | `https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz` | 458,712,088 B, sha256 `e8b23baf…57d7` | Same gates | `gameport runtime install winecx-gptk-4.8.1` | rt-18, exp-02 |
| DXVK 1.10.3 macOS repack, DXMT 0.80, MoltenVK 1.4.2 | Inside the runtime archive | Through the runtime hash | `DXVK/x64/{d3d11,d3d10core}.dll` present | With the runtime | rt-16, perf-n09 |
| **Apple GPTK (D3DMetal)** | The user's own DMG, mounted volume or folder, and nothing else | Identified by `CFBundleShortVersionString` plus SourceVersion/BuildVersion. Image sha256 recorded as information only | `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple'` (and com.apple.libd3dshared); 7 PE DLLs plus 7 `.so` symlinks; per-file sha256; copies byte-identical | `gameport toolkit import` (setup runs it when an image is found) | gptk-12, gptk-13, gptk-22, gptk-23, gptk-25, gptk rec 1 to rec 5 |
| Test-program toolchain | `https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz` | sha256 `66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c` (125,261,696 B, the local copy) | hashlib; compiler called by absolute path | Stage 1. Removed after the build unless `--keep-toolchain` | devtools-16, devtools rec 2, devtools rec 3 |
| Rule data (vendored, MIT) | SteamDB `rules.ini` @243cf74192; AWACY `games.json` @6c26305efc (sha256 `0efecbb1…f70f`); heuristics ported from Detect It Easy at a pinned commit | In repo plus THIRD_PARTY.md | Unit test: all 401 SteamDB rules compile on 3.9 | In repo | compat-01, compat-10, compat-48, compat-56, compat rec 1 |
| Steam installer (store route) | `https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe` (fallbacks: akamai, cloudflare) | Allowlist sha256 `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb` (2,380,800 B) | sha256; optional osslsigncode with signer `CN=Valve Corp.` | `gameport store steam install` | stores-01 to stores-03, stores rec 3 |
| Dev tools (repo only) | ShellCheck v0.11.0, shfmt v3.14.1, ruff 0.17.5 GitHub assets | `tools/devtools.json`:<br>- macOS: `56affdd8…0a79`, `b7c872db…47e5`, `4ffadabe…5829`<br>- Linux: `8c3be12b…7198`, `76e77641…a7bf`, `dc94b7e2…4f84` | `shasum -a 256 -c` | `make verify` fetches them into `.tools/` | devtools-02 to devtools-09 |
| Python | CLT `python3` 3.9.6; any 3.9+ accepted through `GAMEPORT_PYTHON` | Not installed separately | Version check in `bin/gameport` | — | devtools-38 |

**Third-party taps:** none. If one is ever needed:
- Install by fully qualified name.
- Record the tap's HEAD sha after every brew call and stop on a mismatch, because a `git checkout` pin is lost on
  auto-update (plat-06, plat-08, platform rec 3).

## 4. State layout, install manifest, uninstall

### 4.1 Layout under one configurable root

The root is `<root>`, `~/Library/Application Support/gameport` by default.
- **Custom root:** `setup --root DIR` moves state elsewhere, for example to an external disk. It replaces the
  default path with a symlink to DIR, so every tool, skill and launcher keeps using one well-known path.
- **Override:** the `GAMEPORT_HOME` environment variable wins, for tests.

```text
<root>/
  config.json                       launcher dir, default engine, behaviour flags (no telemetry setting: there is none)
  manifest.json                     install manifest (§4.2)
  tool -> <repo>/bin/gameport       refreshed by every ./setup; launchers call this
  locks/                            global.lock, <id>.lock (fcntl)
  cache/downloads/                  pinned archives (re-verify, offline reinstall; prunable)
  cache/gstreamer/<runtime-id>/registry.x86_64.bin    GST_REGISTRY_1_0, shared by all bottles of a runtime
  cache/mnt/                        private read-only mount points for GPTK images
  cache/toolchains/                 llvm-mingw while building the test programs
  cache/pycache/
  runtimes/<runtime-id>/            extracted runtime, verified, then made read-only (chmod -R a-w)
  toolkits/<gptk-id>/               Apple files copied unmodified: redist/lib/ + License.rtf, Acknowledgements.rtf, Read Me.rtf, import.json
  engines/<runtime-id>+<gptk-id>/   APFS clone of the runtime with the toolkit overlaid (read-only)
  engines/<runtime-id>+none -> ../runtimes/<runtime-id>      the plain engine
  selftest/bin/*.exe  selftest/results/<engine-id>/<utc>.json
  bottles/<id>/                     one per game (§7); bottles/_selftest/; bottles/steam/
  recipes/<id>.json                 local recipes written by port/troubleshoot/tune
  logs/setup/<utc>.log
  crossover-bottles/                only when the CrossOver backend is used (CX_BOTTLE_PATH)
```

Outside the root, with each path recorded in the manifest:
- **Launchers:** `~/Applications/Gameport/<Title>.app`. Finder, Spotlight and Launchpad expect apps there.
- **D3DMetal shader caches:** `$(getconf DARWIN_USER_CACHE_DIR)/d3dm/<GAME_NAME>/`, a location fixed by Apple
  (gptk-39, perf-32, exp-16). Which name D3DMetal uses is open (perf open question 9), so the launcher records new
  `d3dm/` entries by listing that folder before and after the first launch.

Nothing else is written outside the root: no `~/.wine`, no `~/.cache` (spike-notes), no shell profile.

### 4.2 Install manifest

`<root>/manifest.json` (schema `gameport.manifest/1`) is written atomically (temp file plus rename) under the
global lock. Every component records how it was obtained, so doctor and uninstall can act on facts.

```json
{
  "schema": "gameport.manifest/1",
  "tool": {"version": "0.1.0", "repo_commit": "<sha>"},
  "components": {
    "clt":       {"status": "present", "version": "27.2.0.0.1792721180", "installed_by": "system"},
    "rosetta":   {"status": "present", "installed_by": "gameport", "at": "2026-11-18T19:00:00Z"},
    "homebrew":  {"version": "7.0.14", "installed_by": "gameport", "sha256": "8d7adb3c…3789",
                  "signature": {"team_id": "927JGANW46", "notarized": true}},
    "brew:winetricks": {"version": "20260125", "installed_by": "gameport", "pinned": false},
    "runtime:winecx-gptk-4.8.3": {"path": "runtimes/winecx-gptk-4.8.3", "sha256": "08ffabd7…8818",
                  "size": 479015992, "wine_version": "wine-11.19",
                  "gates": {"unix_call_dispatcher": true, "macdrv_functions": true, "gstreamer_media": true}},
    "toolkit:gptk-4.0b3-33039000000000": {"short_version": "4.0b3", "source_version": "33039000000000",
                  "build_version": "1", "image_sha256": "afa311da…c1d", "license_sha256": "5abb2d05…18c8",
                  "license_accepted": {"at": "…", "via": "prompt"}, "files_sha256": {"…": "…"}},
    "engine:winecx-gptk-4.8.3+gptk-4.0b3-33039000000000": {"verified": true, "selftest": "selftest/results/…json"},
    "launcher:my-game": {"path": "~/Applications/Gameport/My Game.app", "cdhash": "…"},
    "external:d3dm-cache:my-game": {"path": "$DARWIN_USER_CACHE_DIR/d3dm/My Game"}
  },
  "defaults": {"engine": "winecx-gptk-4.8.3+gptk-4.0b3-33039000000000", "engine_history": []},
  "log": [{"at": "…", "action": "install", "component": "runtime:winecx-gptk-4.8.3", "result": "ok"}]
}
```

- **No personal details.** The manifest holds no user name or account. The real file stores absolute paths, but
  it lives only under `<root>` and is never committed.
- **Saved hashes.** License and image hashes are the facts above (exp-13, gptk-41).

### 4.3 Uninstall semantics

`gameport uninstall [--dry-run] [--yes] [--remove-games] [--keep-launchers] [--keep-downloads] [--remove-brew-tools]
[--remove-homebrew]`. It acts only on what the manifest lists. It stops every bottle's wineserver first
(`wineserver -k`), detaches private mounts, then removes items in reverse install order.

| Item | Default | With flag | Never touched |
|---|---|---|---|
| Runtimes, engines, toolkit copies, caches, self-tests, logs, manifest | Removed | `--keep-downloads` keeps `cache/downloads` | |
| Bottles (game copies and saves) | Kept and listed with sizes | `--remove-games` plus confirmation typed at a TTY. Without a TTY: exit 28 | |
| Launchers listed in the manifest | Removed | `--keep-launchers` | |
| D3DMetal shader caches recorded for gameport games | Removed | | Entries not recorded |
| Homebrew formulae that gameport installed | Kept | `--remove-brew-tools` | Formulae present before gameport |
| Homebrew itself | Kept | `--remove-homebrew`, only if gameport installed it: prints Homebrew's own uninstall steps (gameport runs no downloaded uninstaller) | |
| CLT, Rosetta 2 | Kept | | Always kept (system components) |
| GPTK DMG in Downloads, source game folders, other Wine prefixes, CrossOver and Whisky bottles, Steam data, shell profiles, the repo | | | Always untouched |

## 5. CLI

### 5.1 Command tree

**Global flags:**
- `--root DIR` (or `GAMEPORT_HOME`).
- `--json`: one result object on stdout; human progress goes to stderr.
- `--non-interactive`: implied when stdin or stderr is not a TTY.
- `--yes`: approves the plan shown. It never accepts a licence and never approves a deletion.
- `--dry-run`, `--verbose`, `--quiet`, `--version`, `--help`.

```text
gameport setup [--only STEP,..] [--skip STEP,..] [--no-homebrew] [--agree-rosetta-license]
               [--image PATH] [--accept-apple-license] [--runtime ID] [--require-toolkit]
               [--keep-toolchain] [--pin-brew] [--offline DIR]  STEP: clt rosetta homebrew brew-tools runtime toolkit selftest warmup
gameport doctor [--quick] [--game ID]
gameport uninstall [--remove-games] [--keep-launchers] [--keep-downloads] [--remove-brew-tools] [--remove-homebrew]
gameport toolkit import [PATH] [--accept-apple-license] [--no-use]
gameport toolkit list | use ID | rollback | verify [ID] [--repair] | remove ID
gameport runtime list | install ID | use ID | rollback | verify [ID] [--repair] | remove ID
gameport selftest [d3d11|d3d12|media|all] [--engine ID] [--keep-bottle]
gameport inspect PATH [--max-files N]
gameport port [PATH] [--name TITLE] [--id ID] [--exe RELPATH] [--folder|--installer] [--in-place]
              [--installer-ui|--silent] [--installer-arg ARG].. [--engine ID] [--plan-only] [--no-launch]
              [--allow-foreign-location]
gameport game list
gameport game show ID | settings ID
gameport game launch ID [--diagnose] [--from-launcher] [--wait] [--timeout SEC] [-- GAME_ARGS..]
gameport game stop ID [--force]
gameport game set ID KEY VALUE | unset ID KEY | undo ID [--steps N]
gameport game deps ID add DEP | list
gameport game fix ID list | apply FIX | revert FIX
gameport game logs ID [--path] [--last N]
gameport game diagnose ID
gameport game recipe ID [--export FILE]
gameport game launcher ID [--rebuild | --remove] [--dir DIR]
gameport game snapshot ID | restore ID SNAPSHOT
gameport game reveal ID
gameport game delete ID                                        (needs a TTY confirmation; exit 28 otherwise)
gameport store steam install | start | probe | stop | status [--bottle ID] [--timeout SEC]
```

The CLI follows the Agent Skills script contract: no prompts in non-interactive mode, `--help` everywhere, data on
stdout and diagnostics on stderr, `--dry-run`, idempotent steps, and distinct documented exit codes
(claudecode-40). Interactive prompts appear only for a human at a TTY.

### 5.2 Output contract

- **Errors:** `--json` errors look like
  `{"ok": false, "error": {"code": 14, "kind": "ambiguous_exe", "message": "…", "next_step": "…", "choices": [...]}}`.
- **Skills:** they branch on `code` and offer `choices` to the user with AskUserQuestion.
- **Human output:** one short line per step, then "Next:" with exactly one command or action.

### 5.3 Exit codes (complete)

| Code | Meaning | Typical next step printed |
|---|---|---|
| 0 | Success (warnings may be printed) | — |
| 1 | Internal error (bug) | Log path; please report |
| 2 | Usage error | `--help` text for the command |
| 3 | Plan shown, approval needed (non-interactive without `--yes`) | Re-run with `--yes` |
| **Path input** | | |
| 10 | No path given (non-interactive) | Pass the folder or installer path, or drag it in |
| 11 | Nothing exists at the path; the message lists the interpretations tried | Check the name; drag it in again |
| 12 | Path not readable (permissions or macOS privacy) | Settings path to the Files and Folders entry, or copy the game elsewhere |
| 13 | Not a Windows game or installer (no PE executables, unsupported type) | What was found |
| 14 | Main executable ambiguous | `--exe <relative path>` with the candidates listed |
| 15 | Refused location: too broad (`/`, `~`, `/Users`, `/System`, `/Library`, `/Applications`, `/Volumes`), inside `<root>`, or inside another Wine prefix or store library | Choose the game's own folder, or `--allow-foreign-location` |
| 16 | Kind ambiguous: a lone `.exe` that may be the game or an installer | `--folder` or `--installer` |
| **User-only steps** | | |
| 20 | Admin password needed (`sudo -n` failed) | Run `./setup` in Terminal, or set `SUDO_ASKPASS` |
| 21 | Command Line Tools need the user (installer dialog) | Click Install/Agree, then re-run |
| 22 | Rosetta 2 licence agreement needed | Run interactively, or pass `--agree-rosetta-license` |
| 23 | GPTK image needed (Apple sign-in download) | The URL and button name (§6.1) |
| 24 | Apple GPTK licence acceptance needed | Read the licence at the printed path; prompt, or `--accept-apple-license` |
| 25 | macOS privacy permission needed (Downloads access, Screen Recording for screenshots) | Exact System Settings pane |
| 26 | Gatekeeper blocked a file | Privacy & Security > Open Anyway (plat-27); never "disable Gatekeeper" |
| 27 | Store sign-in needed | "Sign in in the Steam window, then run `gameport store steam probe`" |
| 28 | Deletion needs confirmation at a terminal | The exact command to run in Terminal |
| **Verification** | | |
| 30 | Checksum mismatch | Delete the download, retry; if it repeats, the upstream file changed |
| 31 | Apple signature check failed on GPTK files | Re-download the image from Apple |
| 32 | GPTK image incomplete or unsupported version | What is missing; the supported versions |
| 33 | Runtime gate failed (exports or GStreamer media plugins missing) | `gameport runtime use <other>` |
| 34 | Homebrew package signature or notarization check failed | Do not install; retry later |
| 35 | Engine integrity failed (an overlaid file differs, a symlink became a copy) | `gameport toolkit verify --repair` |
| **Environment** | | |
| 40 | Unsupported Mac or macOS: needs Apple silicon and macOS 15 or later (gptk-28). A warning below 27, where Metal 4 is the default (perf-07) | — |
| 41 | Rosetta 2 missing or broken | `./setup --only rosetta` |
| 42 | Network or download failed after retries | Retry; `--offline DIR` |
| 43 | Not enough disk space | Needed vs free; `--in-place` or another root |
| 44 | Homebrew or a Homebrew tool missing or broken (for a feature that needs it) | `./setup --only homebrew,brew-tools` |
| 45 | State root unusable (not writable, broken symlink) | Fix or choose `--root` |
| 46 | Python/CLT missing (from `bin/gameport`) | `./setup` |
| 47 | Busy: another gameport operation holds the lock | Wait; `gameport doctor` shows the holder |
| **Games and bottles** | | |
| 50 | Installer failed, or produced no executable | Log path; `--installer-ui` |
| 51 | Blocked by the anti-cheat/DRM verdict | Why; no bypass offered |
| 52 | Bottle creation (wineboot) failed or failed its isolation check | Log path |
| 53 | Game did not start (no process or window within the timeout) | `gameport game diagnose <id>` |
| 54 | Game exited with an error during start-up | `gameport game diagnose <id>` |
| 55 | D3DMetal proof failed (self-test, or a launch that requires D3DMetal) | `gameport toolkit verify` |
| 56 | Timed out | `--timeout` |
| 57 | Unknown game id or missing bottle | `gameport game list` |
| 58 | Game is running; the operation needs it stopped | `gameport game stop <id>` |
| **Store route** | | |
| 60 | Store client download or install failed | Log path |
| 61 | Store client did not reach its sign-in window | Retry ladder step (§12) |
| 62 | Store client crash loop detected | Retry ladder step (§12) |
| 130 | Interrupted (Ctrl-C); partial work is rolled back or resumable | Re-run the same command |

**doctor:** exits with the code of the highest-priority failing check, in the order 40, 46, 41, 45, 33, 35, 31, 23,
24, 44 and so on. It exits 0 when only warnings remain. Stage 0 uses the same codes for its own failures: 2, 20,
21, 22, 30, 34, 40, 42 and 43.

### 5.4 Path input rules (typed, pasted, Finder-dragged)

**Where the path comes from:** a positional argument, or the interactive prompt.

```text
Drag the game's folder or its installer into this window, then press Return.
(You can also paste a path, or type one that starts with ~/)
>
```

**Normaliser** (`paths.py`). No step globs, lists a parent folder or searches the disk.
1. Strip one trailing CR/LF and the spaces and tabs around the text. Terminals may add a trailing space; Apple
   does not document dragged-path escaping (exp-09).
2. Reject control, bidi and zero-width characters (U+200B to U+200F, U+202A to U+202E, U+2066 to U+2069, U+FEFF),
   unless the raw string names an existing path exactly. Claude Code strips such characters from prompts
   (exp-09).
3. Build candidates in this order, expanding a leading `~` or `~/` in each:
   1. as given;
   2. without one pair of matching outer quotes, with `\" \\ \$ \`` unescaped inside double quotes;
   3. with backslash escapes outside quotes removed (`\ `, `\(`, `\'`, `\&` and so on), which is the drag and
      tab-completion form, as in Apple's `My\ Disk` example (exp-09);
   4. a `file://` URL, percent-decoded, with an empty or `localhost` host;
   5. the NFC and NFD forms of each (for HFS+ volumes; inference).
4. The first candidate that exists wins. Report both the text received and the absolute real path used.
5. If none exists, exit 11 and list the forms tried.
6. A relative path is accepted only from an interactive terminal. From skills it is refused with exit 11 and a
   request for an absolute path or a drag.
7. Refused locations exit with 15. Besides the broad ones in §5.3, this covers any path whose ancestors include
   a Wine prefix: a directory holding both `system.reg` and `dosdevices`. That covers Whisky, Heroic, Lutris and
   CrossOver bottles generically (CrossOver's default location is in rt-28). `--allow-foreign-location` lifts this
   for read-only copying.
8. User paths always follow `--` in argv, so a name starting with `-` is never read as an option.

## 6. GPTK import, versions, switch, rollback

### 6.1 Discovery

These are the only places looked at; the disk is never searched.
1. The `PATH` argument: a `.dmg`, a mounted volume, or a folder that contains `redist/lib`.
2. Already-mounted volumes named `/Volumes/Evaluation environment for Windows games*` (gptk-06).
3. The top level of `~/Downloads`, with no recursion: `Evaluation_environment_for_Windows_games_*.dmg` (the name
   is confirmed in gptk-05), then `Game_Porting_Toolkit_*.dmg` (best effort, gptk-05 and gptk-06).
   - With several matches, the highest version parsed from the name wins, and the CLI says which.
   - Reading `~/Downloads` may trigger macOS's Files and Folders prompt for the terminal app (plat-36). An EPERM
     gives exit 25, with the Settings path and the `--image` alternative.

If nothing is found, exit 23 with:
- the page https://developer.apple.com/games/game-porting-toolkit/;
- the button "Download the evaluation environment for Windows games" (gptk-01);
- the note that downloads need an Apple Account sign-in and cannot be scripted (gptk-02, gptk-03).

### 6.2 Licence before mount

- **DMG input.** Read the embedded licence agreement from the UDIF trailer without mounting: the `koly` block
  holds the plist, whose `'RTF ' 5002 "English SLA"` resource holds the text (gptk-41, gptk-47).
- **Folder or volume input.** Use `License.rtf`.
- **Showing it.** Convert with `/usr/bin/textutil -convert txt -stdout`, show it through `$PAGER` (default
  `less`), and require the typed word `agree`.
- **Without a TTY:** `--accept-apple-license` is required, otherwise exit 24. The text is also written to
  `<root>/cache/gptk-license-<sha>.txt` so the user or the skill can show it.
- **Record** the licence sha256 (known: `5abb2d05…18c8`, exp-13, gptk-29), the time and the method (`prompt` or
  `flag`). A licence with a new hash needs fresh acceptance.
- **Never** auto-accept, and never rely on hdiutil to prompt: it mounted the SLA-bearing image without a prompt
  (plat-32).

### 6.3 Mount, verify, copy

1. Mount read-only and private:
   `diskutil image attach --readOnly --nobrowse --mountPoint <root>/cache/mnt/gptk-<n> <dmg>` (plat-31,
   gptk-47). If that fails, fall back to
   `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint <dir> <dmg> </dev/null`, which spike-notes shows
   works (with a deprecation warning).
   - If the volume has no `redist/lib` but holds an `Evaluation environment for Windows games*.dmg`, attach that
     nested image too. This is best effort (gptk-06 is unverified; the Whisky importer does the same, rt-22).
2. Verify on the volume, before copying anything:
   - `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' …/external/D3DMetal.framework`
     and the same with `com.apple.libd3dshared` on `libd3dshared.dylib` (gptk-22, gptk-23).
   - Never accept "chain ends in Apple Root CA" alone (gptk rec 3).
   - `CFBundleShortVersionString` starts with `4.`. Record CFBundleVersion and the `version.plist` fields
     SourceVersion and BuildVersion: "4.0b3" may name two builds (gptk-25).
   - The set is complete: d3d10, d3d11, d3d12, d3d12core, dxgi, nvapi64 and nvngx-on-metalfx `.dll`, plus 7 `.so`
     symlinks to `../../external/libd3dshared.dylib` (gptk-12, gptk-13). Mach-O files are x86_64 (gptk-26).
   - Record the sha256 of every regular file (18 in 4.0b3, spike-notes).
   - Optional: an Authenticode check of `nvngx-on-metalfx.dll` with osslsigncode, if installed (gptk-24).
   - Failures exit 31 (signature) or 32 (incomplete or unsupported).
3. Copy:
   - `ditto <vol>/redist/lib <root>/toolkits/<gptk-id>/redist/lib`, plus the three RTFs: §2A requires the notices
     to travel with every copy (gptk-31).
   - Re-hash everything (byte-identical), check the symlinks are still symlinks, and re-run codesign at the
     destination (gptk-23).
   - Only then run `xattr -dr com.apple.quarantine <root>/toolkits/<gptk-id>`. Copies inherit the image's
     quarantine (spike-notes, plat-26). Quarantine is cleared only on these verified files.
4. Detach the private mount. Use `hdiutil detach <mountpoint>` until the `diskutil image` detach verb is verified
   (§15 B1).
5. `gptk-id` = `gptk-<short>-<source>`, for example `gptk-4.0b3-33039000000000`.

### 6.4 Engine assembly (unmodified overlay)

1. `cp -c -R <root>/runtimes/<rt> <root>/engines/<eid>.partial`: an APFS clone, instant (spike-notes).
2. `ditto <root>/toolkits/<gptk-id>/redist/lib/ <engine>/Wine/lib/`. This is an overlay: never follow Apple's
   `mv wine wine.old`, which would move Wine's own builtins away (rt-26, gptk-16).
3. MetalFX bridge, per the Read Me (gptk-15):
   - `x86_64-windows/nvngx.dll` is a byte-identical copy of `nvngx-on-metalfx.dll`, so Apple's Authenticode
     signature stays intact.
   - `x86_64-unix/nvngx.so` is a symlink to `../../external/libd3dshared.dylib` (spike-notes).
4. Integrity checks:
   - every overlaid file is byte-identical to the toolkit copy;
   - every `x86_64-unix/*.so` is a symlink; copies fail with "Failed to dlopen D3DMetal" (rt-21);
   - the runtime gates still pass (gptk-46).
5. Rename `.partial` to the final name and make the tree read-only.
6. Run `gameport selftest all --engine <eid>` (§14.3). Only a passing engine becomes "verified". A failure leaves
   it unverified and not the default, and exits 55.

Apple's D3D DLLs replace Wine's builtins for every bottle on that engine. That includes `d3d10.dll`, which exports
only 2 of the 29 functions of Wine's builtin (gptk-43). D3D10 games are therefore routed to the plain engine (§8.6)
rather than editing Apple's set.

### 6.5 Side by side, switch, rollback, no image

- **Side by side:** toolkits, runtimes and engines are separate directories, any number at a time.
  `toolkit list` and `runtime list` show the version, source/build, selftest result and the bottles using each.
- **Switch:** `toolkit use ID` and `runtime use ID` set the default engine for new games and for bottles whose
  recipe says `engine: default`. A per-game pin is `gameport game set ID engine <eid>`.
- **Rollback:** `toolkit rollback` or `runtime rollback` restores the previous default from `engine_history`.
- **Snapshots:** before any bottle changes engine, it is snapshotted with an APFS clone of `pfx/`, so
  `game restore ID SNAPSHOT` undoes a Wine prefix update.
- **Remove:** refused while a bottle pins the item.
- **No image supplied:** setup still completes everything else and exits 0 with a warning, or 23 under
  `--require-toolkit`. Doctor then reports exit 23 with the download steps.
  - Games can still be ported: `backend: auto` resolves to the plain engine (DXVK for D3D10/11, vkd3d for D3D12;
    both pass the test programs, spike-notes).
  - The plan says plainly: "D3DMetal is not available yet: this game will use DXVK. It switches to D3DMetal
    automatically after `gameport toolkit import`." The recipe keeps `auto`.
- **Update flow** (the toolkit skill):
  1. The user downloads the new image.
  2. `toolkit import <dmg>`, with the licence prompt.
  3. Engine assembly, then selftest.
  4. `toolkit use`; the previous engine is kept for rollback.

## 7. Bottles and isolation

### 7.1 Layout

```text
<root>/bottles/<id>/
  pfx/                               WINEPREFIX (drive_c, dosdevices, *.reg)
  gameport/bottle.json               engine, sync mode, Windows version, isolation state, source path (local only), copy manifest
  gameport/ledger.jsonl              every change with its undo data (§11.3)
  gameport/home/{Desktop,Documents,Downloads,Music,Pictures,Videos,Templates}   shell-folder targets inside the bottle
  gameport/xdg/{config,cache,data}/  XDG_* for every wine call; config/user-dirs.dirs maps the shell folders
  gameport/cache/{dxvk,dxmt}/        DXVK_STATE_CACHE_PATH, DXMT_SHADER_CACHE_PATH
  gameport/logs/<utc>/               per-launch logs (last 10 kept)
  gameport/snapshots/<utc>-<reason>/ APFS clones of pfx/ (last 3 kept)
  gameport/disabled/<fix-id>/        files moved aside by reversible fixes
```

The game copy lives in `pfx/drive_c/Games/<Folder>/`. Installers are staged in `pfx/drive_c/gameport/installers/`,
logs inside the bottle go to `C:\gameport\logs\`, and test programs to `C:\gameport\bin\`.

### 7.2 Creation, in order

1. Create the directories above, including all `home/*` targets. They must exist before wineboot: mountmgr ignores
   missing targets, and shell32 then falls back to `$HOME/…` (exp-05).
2. Write `gameport/xdg/config/user-dirs.dirs` with absolute targets, which shell32 accepts (exp-05):
   `XDG_DESKTOP_DIR="<abs>/gameport/home/Desktop"`, and likewise DOCUMENTS, DOWNLOAD, MUSIC, PICTURES, VIDEOS and
   TEMPLATES.
3. Build the environment from nothing (§7.3) and run `wine wineboot --init`, then `wineserver -w`. This took 41 to
   42 s with rc 0 (spike-notes).
4. Post-steps:
   - Remove `dosdevices/z:`. It is created only once, with a new prefix (exp-06), so it does not come back.
   - Import one `.reg` file with `HKCU\Software\Wine\DllOverrides` `"winemenubuilder.exe"=""`: any order string
     without `n` or `b` disables a module (exp-07).
   - Record both in `bottle.json`.
5. **Isolation check** (also run by doctor). Every symlink under `pfx/drive_c` and `pfx/dosdevices` must resolve
   inside `<root>/bottles/<id>`. The only exception is the in-place `g:` drive, which is recorded. Anything else
   exits 52 with the offending links.

Result:
- My Documents, Downloads, Pictures, Music and Videos point inside the bottle instead of the real home folders,
  which they did in the spike prefix (spike-notes).
- CrossOver's "My Mac Desktop" link follows `XDG_DESKTOP_DIR` too (exp-05).
- Saves stay with the bottle, and the Files and Folders prompts for Documents and Downloads never fire (plat-36).
- `gameport game set ID share.documents true` is the opt-in that links one folder to the real home folder. It is
  recorded in the ledger and warns that macOS may ask for access.

### 7.3 Environment for every wine call (one function, `wine.env()`)

Inherited only:
- HOME, USER, LOGNAME, LANG and LC_*, and TMPDIR.
- Every other variable is dropped. That includes a user's `WINEPREFIX`, `DYLD_*` and `GST_*`, so existing prefixes
  stay untouched.

Always set:
- `PATH=<engine>/Wine/bin:/usr/bin:/bin:/usr/sbin:/sbin`. No stray `wineshelllink` can be found (exp-07).
- `WINEPREFIX=<bottle>/pfx`.
- `XDG_CONFIG_HOME`, `XDG_CACHE_HOME` and `XDG_DATA_HOME` under `gameport/xdg/`.
- `GST_REGISTRY_1_0=<root>/cache/gstreamer/<runtime-id>/registry.x86_64.bin` (unity-35). This keeps `~/.cache`
  untouched (spike-notes).
- `WINEDLLOVERRIDES=winemenubuilder.exe=d`, plus per-launch diagnostic overrides.
- `WINEMSYNC=1` (the bottle's sync setting), identical for every wine, wineboot, reg and winetricks call. Changing
  it requires `wineserver -k` first (perf-19).
- `WINEDEBUG=fixme-all` by default (perf-28), with stderr going to the launch log.
- `DXVK_STATE_CACHE_PATH`, `DXVK_LOG_PATH` and `DXMT_SHADER_CACHE_PATH` (absolute) inside the bottle (perf-32,
  perf-n10).

Explicitly unset:
- `GST_PLUGIN_PATH`, `GST_PLUGIN_PATH_1_0` and `GST_PLUGIN_SYSTEM_PATH_1_0`. The runtime sets its own system path
  when unset (unity-46, unity rec 1).
- `WINEESYNC`, `WINEFSYNC`, `CX_GRAPHICS_BACKEND` and `METAL_DEVICE_WRAPPER_TYPE` (perf "do not write" list;
  Metal.framework reads the last one, perf-n04).
- `CX_ACTIVE_GRAPHICS_BACKEND`, except for frame generation (rt-24).

### 7.4 Copy (default) vs in-place (on request)

**Copy:**
1. `cp -c -R "<src>" "<pfx>/drive_c/Games/<Folder>.partial"` when the source and `<root>` share an APFS volume.
   This is a clone and takes about 0 s (spike-notes). Across volumes, use `ditto`.
2. Extended attributes are preserved, including any quarantine. Clearing quarantine on unverified game files would
   break the safety rule, and PE files are read as data by Wine (inference: quarantine does not block them; §15 B5
   observes it).
3. Then compare a tree manifest of relative path, size and mtime (`--verify-copy full` adds sha256), and rename
   `.partial` to the final name.
4. The source is opened read-only only. A Tier A test enforces this (§14.1).
5. Free space is checked first: copy size plus 10 %, exit 43.

**In-place** (`--in-place`):
- There is no copy. `pfx/dosdevices/g:` is a symlink to the source folder, and the game runs as `G:\<exe>`.
- The plan warns: "The game itself may write into this folder (settings, logs, saves); gameport will not."
- File-moving fixes are disabled for in-place bottles. The troubleshoot skill offers "switch to a copy" first.

### 7.5 Installers

**Detection:**
- MSI: OLE compound-file magic `D0 CF 11 E0`.
- NSIS: the "Nullsoft Install System" manifest (stores-06).
- Inno Setup: the "Inno Setup" setup-data strings and version info. GOG offline installers are Inno-based
  (compat-34).
- Anything else is "unknown" and runs with its own UI only.

**Staging:** all parts, for example `setup_x.exe` plus `setup_x-1.bin`, are cloned into
`pfx/drive_c/gameport/installers/<id>/`.

**Default: the installer's own UI**, so the user sees the vendor's licence and options, with the destination
pre-filled. `--silent` adds the no-UI switches. All switches are from exp-08.

| Type | UI run (default) | `--silent` adds |
|---|---|---|
| Inno Setup | `/SP- /DIR="C:\Games\<Title>" /LOG="C:\gameport\logs\install.log"` (no `/NOICONS`, so shortcuts appear, see below) | `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` |
| NSIS | `/D=C:\Games\<Title>` (last, unquoted) | `/S` before `/D=` |
| MSI | `msiexec /i C:\gameport\installers\<id>\<file>.msi /L*V C:\gameport\logs\msi.log` | `/qn /norestart` |
| Unknown | no arguments | not offered |

**Run and success:**
- Run under the bottle's environment, then `wineserver -w` with a 60-minute timeout (`--timeout`).
- Success is judged by new executables appearing, not by the exit code: Steam's NSIS installer returned 0 here,
  and 512 elsewhere (stores-07, exp-11).

**Finding the main executable after install:**
1. Parse new `.lnk` files in the bottle's Start Menu and Desktop for their targets. winemenubuilder is off, so they
   stay inside the bottle. Skip uninstall, readme and URL links. The `.lnk` reader is a design choice to prove in
   §15 A4.
2. Otherwise use the pre-filled install root.
3. Otherwise diff `drive_c` before and after, and take the largest new folder under `Games`, `Program Files*` or
   `GOG Games`.
4. Run the §8 ranking on the result. If it is ambiguous, ask the user, or exit 14.

**Redistributables:**
- Bundled DirectX or `DXSETUP` is never run (compat-37, compat-60).
- `UEPrereqSetup*` is skipped by default (compat-57).
- VC++ runs only when a diagnosis signature needs it (§11).
- The staged installer copy is removed after a successful install. The user's original is untouched.

### 7.6 Common Windows dependencies

`gameport game deps ID add DEP` reads the catalogue `rules/deps.json`.

| Dependency | Preferred source | Fallback | Notes |
|---|---|---|---|
| corefonts | `winetricks -q corefonts` | — | Default in the store bottle, as in CrossOver's tie, winetricks and Lutris (stores-41 to stores-43) |
| vcrun2022 | The game's own `_CommonRedist`/`__redist` VC++ installer, run with its UI (compat-38) | `winetricks -q vcrun2022` | Only when a missing-DLL signature appears |
| d3dcompiler_47 | `winetricks -q d3dcompiler_47` | — | In CrossOver's launcher dependencies (stores-43) |
| dotnet48, dotnetdesktop | winetricks | — | CLR header present (compat-39) |
| DirectX 9 redist, `mf`, mf-install | **never** | — | compat-37; Microsoft Win7 binaries (unity rec 6) |

- winetricks is run as
  `WINE=<engine>/Wine/bin/wine WINESERVER=<engine>/Wine/bin/wineserver winetricks -q <verb>` with the §7.3
  environment. It is unverified on this runtime (§15 A10).
- Every dependency install is preceded by a snapshot and recorded in the ledger as "undo = restore snapshot".

## 8. Inspection heuristics (read-only, generic, data-driven)

### 8.1 Pipeline

1. Normalise and classify the path (§5.4): folder, PE file, MSI, zip, ISO, or other (exit 13).
2. Bounded walk:
   - limits: 200,000 entries, depth 16;
   - never follow symlinks out of the tree;
   - read-only `open()` only, and nothing is cached inside the game folder.
3. **Name rules:**
   - SteamDB's 401 file-name rules, a Python port using `re.I` after three rewrites (compat-10, compat-48), give
     Engine, AntiCheat, SDK, Launcher and Evidence hits;
   - `rules/gameport.json` adds redistributable folders, store markers, installer markers and override-risk DLL
     names.
4. **PE pass:** on executables at depth 4 or less, DLLs named in the rule lists, and up to 400 more PE files by
   size. `pe.py` reads:
   - machine, subsystem, imports, delay imports and exports;
   - section names, resolving COFF long names (compat-58), and the `.bind` section (SteamStub, compat-28);
   - the CLR header and the certificate directory;
   - version-resource CompanyName, ProductName and FileVersion;
   - the Denuvo-like section heuristics, as hints only (compat-29, compat-59).
5. **Metadata files:**
   - `goggame-*.info`: `playTasks` with isPrimary, path, arguments and workingDir (compat-34);
   - `EasyAntiCheat/Settings.json`: the protected executable (compat-24);
   - `.egstore/*.mancpn` (compat-35) and `steam_appid.txt`.
6. **Main-exe ranking** (§8.2), **graphics hints** (§8.3), **override risk** (§8.4), **verdict** (§8.5),
   **backend** (§8.6).
7. **Output:** JSON with schema `gameport.inspect/1` plus a five-line human summary. Inspection never writes
   anything.

### 8.2 Main executable ranking

The scores live in `rules/main-exe.json`, not in code. Engine knowledge is data too, in `rules/engines.json`, so
the general code path knows no engine or game.

| Signal | Score | Source |
|---|---|---|
| GOG primary play task | +100 | compat-34 |
| EOS `Settings.json` protected executable | +90 | compat-24 |
| Engine layout rule matches (e.g. Unity: `{stem}_Data/` sibling; Unreal: `*/Binaries/Win64/*-Win64-Shipping.exe`) | +40 | compat-15, compat-16 (data entries) |
| GUI subsystem | +20 | compat-39 |
| x86-64 | +15 | compat-39 |
| Imports a graphics API or an engine DLL | +10 | compat-39 |
| ProductName or stem matches the folder name | +10 | design |
| Top level of the tree | +5 | design |
| Name matches `unins*`, `setup`, `install*`, `*crash*`, `*report*`, `*redist*`, `vc_redist*`, `dxsetup`, `*launcher*` helpers, `*server*`, `*editor*`, `start_protected_game` (EAC bootstrapper, compat-24) | −80 | design + compat-24 |
| Console subsystem | −50 | design |
| Inside a redistributable folder | −30 | compat-38 |

If the top score leads the next by less than 15, the result is ambiguous (exit 14, or a question).

### 8.3 Graphics, bitness, engine hints

- **APIs:** the union of graphics imports of the main exe and of the DLLs it imports from the same folder, one
  level deep. For example, UnityPlayer.dll imports d3d11, d3d12, dxgi, opengl32 and vulkan-1 (brief).
- **Agility SDK:** exported `D3D12SDKVersion` or `D3D12SDKPath` means `agility_sdk: true` (compat-17).
- **Bitness:** a 32-bit main exe sets `d3dmetal_possible: false`, because there are no i386 D3DMetal DLLs
  (gptk-42).
- **Engines:** named by SteamDB rules; the version comes from engine-DLL FileVersion, read the way MelonLoader does
  (unity-28).
- **Engine rules** also carry launch hints as data:
  - `log_args`: Unity `-logFile <path>` (unity-40);
  - `windowed_args`: Unity `-screen-fullscreen 0 -screen-width W -screen-height H` (unity-25);
  - `never_disable`: Unity `d3d12` (unity-53);
  - a boot-video folder pattern for the reversible fix (unity rec 4);
  - non-signals, such as a Unity log ending at the Enlighten line (unity-43).

### 8.4 DLL override risk

The candidate runtime loads non-Microsoft DLLs from the game folder native-first (compat-19, compat-42). Report
every d3d8, d3d9, d3d10, d3d10_1, d3d10core, d3d11, d3d12 and dxgi DLL in the folder whose CompanyName does not
start with "Microsoft", or that has no version resource (compat-47, compat rec 6). With the d3dmetal backend, those
names get `=b` per exe through `AppDefaults\<exe>\DllOverrides`. Files are never deleted or renamed.

### 8.5 Verdict tiers (shown before any bottle exists)

| Tier | Markers | Effect |
|---|---|---|
| **Blocked** | Riot Vanguard (title or AWACY match); EA Javelin `EAAntiCheat.Installer.exe`; Ricochet `Randgrid.sys`; AWACY "Denied" (inference) | Exit 51; no bottle; no bypass suggested |
| **Online will not work** | EAC (`start_protected_game.exe` plus `EasyAntiCheat/`), BattlEye `BEService*.exe` | Warn; continue only for offline modes the developer ships |
| **Per title** | GameGuard, XIGNCODE3 (`*.xem`, `xhunter1.sys`), mhyprot, Denuvo Anti-Cheat, ACE, NetEase, FACEIT | Warn, and show the AWACY status labelled "Linux status" (compat-02) |
| **Needs its store client** | SteamStub `.bind`; `steam_api*.dll` in a non-GOG folder; uplay/upc loaders; EA `__Installer/installerdata.xml`; Rockstar launcher; `.build.info`; `.egstore/` | Offer the store route (§12) |
| **Info** | `goggame-*.info`, Galaxy DLLs, VAC, VMProtect, Arxan, SecuROM/SafeDisc, Denuvo Anti-Tamper (5 activations per 24 h: avoid needless rebuilds) | Shown only |

Sources: compat rec 3, compat-11, compat-25 to compat-30, compat-33, compat-43.
- `steam_api*.dll` next to a `goggame-*.info` is Info, not "needs store". A GOG build ran without Steam
  (unity-50).
- AGW notes such as "Requires bypassing Easy Anti-Cheat" are shown as "not supported by gameport" (compat-44).

### 8.6 Backend choice (`backend: auto`)

| Condition | Engine | Backend |
|---|---|---|
| 64-bit, D3D12 or D3D11, toolkit imported | `<rt>+<gptk>` | d3dmetal |
| 64-bit, D3D12 or D3D11, no toolkit | `<rt>+none` | D3D12 → vkd3d (builtin); D3D11 → DXVK natives in `system32` with `d3d11,d3d10core=n,b` (perf-r03, perf-n09) |
| D3D10 | `<rt>+none` | DXVK (Apple's d3d10 has 2 exports, gptk-43) |
| D3D9, D3D8, ddraw, OpenGL | `<rt>+none` | wined3d (OpenGL 4.1 on macOS; warn about performance, stores-17) |
| 32-bit D3D10/11 | `<rt>+none` | DXVK x32 (perf-n09), else wined3d |
| Unknown 64-bit | `<rt>+<gptk>` | d3dmetal, recorded as a guess |

The default for Unity titles stays d3dmetal (unity rec 3) through the generic D3D11 row; nothing is Unity-specific.

## 9. Settings schema

**Scope:**
- **launch:** environment variables on the game process only.
- **exe:** registry under `HKCU\Software\Wine\AppDefaults\<exe>`.
- **bottle:** prefix-wide.

"Unset" means not exported, so the component's own default applies. Every `D3DM_*` key is gated on its name
appearing in the imported D3DMetal binary (perf recommendations).

| Key | Writes | Scope | Default | Values | Facts |
|---|---|---|---|---|---|
| `backend` | engine choice + DLL files + `DllOverrides` | exe | `auto` (§8.6) | auto, d3dmetal, dxmt, dxvk, wined3d | perf table, perf-r03, perf-n10 |
| `hud` | `MTL_HUD_ENABLED=1`; options `MTL_HUD_SCALE`, `MTL_HUD_OPACITY`, `MTL_HUD_ALIGNMENT`, `MTL_HUD_ELEMENTS`; `hud.log` adds `MTL_HUD_LOG_ENABLED=1` | launch | off (variable removed) | on, off | perf-01, perf-02, perf-39 |
| `hud.d3dm_stats` | `D3DM_SHOW_HUD_STATS=1` | launch | off | experimental (behaviour unverified) | perf-04 |
| `sync` | `WINEMSYNC=1` or unset, identical for every call; `wineserver -k` before changing | bottle | msync | msync, none | perf-18 to perf-20 |
| `d3dmetal.metalfx` (DLSS to MetalFX upscaling) | `D3DM_ENABLE_METALFX=1`, plus `nvngx.dll` and `nvapi64.dll` copied into the bottle's `system32` (Read Me step); `nvapi64` only for the game exe | launch + bottle files | off | on, off; only for games that offer DLSS; macOS 26+ | perf-09, gptk-15, perf-n12 |
| `d3dmetal.frame_generation` | `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal` | launch | off | on needs `--experimental`. Reported to end the WindowServer session on 4.0b2 | perf-12, perf-13, rt-24 |
| `d3dmetal.raytracing` | `D3DM_SUPPORT_DXR` = 1, 0 or unset | launch | unset (on for M3 and later, so on for M6) | on, off, default | perf-07, gptk-36 |
| `d3dmetal.metal4` | `D3DM_MTL4=0` or unset | launch | unset (Metal 4 on macOS 27+) | on, off (off = Metal 3, diagnostic) | perf-07 |
| `d3dmetal.max_fps` | `D3DM_MAX_FPS=<int>` | launch | unset | integer (integer parsing inferred, perf-n15) | perf-07, perf-n15 |
| `cpu.advertise_avx` | `ROSETTA_ADVERTISE_AVX=1`, or unset; never write 0 | launch | on (CrossOver's default; Apple's Read Me default is off; §15 B9 measures) | on, off | perf-14 to perf-16 |
| `windows.version` | REG_SZ `Version` under `AppDefaults\<exe>`; on winecx runtimes `CX_WINDOWS_VERSION=<name>` per launch; build-number faking needs `winecfg /v` plus HKLM `…\Windows NT\CurrentVersion` | exe | inherit (win10) | win11, win10, win81, win8, win7, vista, winxp | perf-25, perf-n07, perf-n08 |
| `dll_overrides` | REG_SZ values under `AppDefaults\<exe>\DllOverrides` (`WINEDLLOVERRIDES` only for one-off diagnostics, because children inherit it) | exe | none | n,b / b,n / n / b / disabled | perf-21, stores-21 |
| `display.high_resolution` | `Mac Driver\RetinaMode=y`, plus `LogPixels`=192 (DWORD) under `HKCU\Control Panel\Desktop` | bottle | off | on, off | perf-26, perf-27 |
| `display.capture_fullscreen` | `AppDefaults\<exe>\Mac Driver\CaptureDisplaysForFullscreen=y` | exe | off | on, off | perf-26 |
| `input.option_is_alt`, `input.command_is_ctrl` | `Left/RightOptionIsAlt`, `Left/RightCommandIsCtrl` | exe | off | on, off | perf-26 |
| `launch.args`, `launch.workdir` | command line, cwd | launch | from inspection and engine rules | list | unity-25, unity-40 |
| `debug.level` | `WINEDEBUG`; diagnose uses `+loaddll,+timestamp,+pid` with a process prefix | launch | `fixme-all` | quiet, normal, diagnose | perf-28 |
| `debug.metal_validation` | `MTL_DEBUG_LAYER=1`, `MTL_DEBUG_LAYER_ERROR_MODE=nslog` (the default mode asserts), optionally `MTL_SHADER_VALIDATION=1` | launch | off | on, off | perf-n03 |
| `debug.gpu_capture` | `MTL_CAPTURE_ENABLED=1`, `D3DM_DXIL_PROCESS_DEBUG_INFORMATION=1`, then `gpucapture` | launch | off | on, off | perf-37, gptk-35 |
| `dotnet.wxe_off` | `DOTNET_EnableWriteXorExecute=0` | launch | on (set) | on, off | perf table |
| `share.<folder>` | rewrites `user-dirs.dirs` and re-links one shell folder to the real home folder | bottle | off | on, off | exp-05, plat-36 |

**Never written:** `D3DM_VALIDATION`, `D3DM_SHADER_MODEL`, `D3DM_FORCE_D3D11`, `D3DM_FEATURE_LEVEL*`, `WINEESYNC`,
`WINEFSYNC`, `MESA_GL_VERSION_OVERRIDE`, `CX_GRAPHICS_BACKEND` (free runtime), `METAL_DEVICE_WRAPPER_TYPE`. Also not
`D3DM_DEVICE_*` or `D3DM_VENDOR_ID`, which would defeat the D3DMetal proof (perf recommendations, perf-n04,
perf-33).

## 10. Recipes and launchers

### 10.1 Recipe schema (`gameport.recipe/1`, JSON)

```json
{
  "schema": "gameport.recipe/1",
  "game":   {"id": "desperados-iii-demo", "title": "Desperados III Demo", "store": "gog",
             "store_ids": {"gog": "1793058586"}, "engine": "Unity 2018.4.15f1"},
  "match":  {"main_exe": "Desperados III.exe", "pe": "x86_64-gui",
             "files": [{"path": "Desperados III.exe", "size": 0, "sha256": "<hash>"}]},
  "source": {"kind": "folder"},
  "launch": {"exe": "Desperados III.exe", "workdir": ".",
             "first_launch_args": ["-screen-fullscreen", "0", "-screen-width", "1280", "-screen-height", "720"],
             "log_args": ["-logFile", "{logdir_win}\\Player.log"]},
  "engine": {"use": "default", "min_toolkit": "4.0b3", "tested_with": "winecx-gptk-4.8.3+gptk-4.0b3-33039000000000"},
  "settings": {"backend": "auto"},
  "deps": [],
  "fixes": [],
  "verdict": {"tier": "info", "markers": ["gog", "steamworks-dlls"]},
  "history": [{"at": "2026-11-18", "change": "none", "result": "boot videos decode; main menu not yet confirmed"}]
}
```

This example is illustrative, with values from goggame metadata (unity-30), spike B and the Unity docs
(unity-25, unity-40). It would be generated, never hand-written in code.

**Validation rules** (enforced by `recipe.py` and the repo scan):
- Relative game paths only.
- No `/Users/`, no `~`, no e-mail addresses, no URLs with query tokens, no credentials.
- No game file content, only names, sizes and hashes.
- At most 64 KB.
- Unknown keys are refused.

**Where recipes live:**
- `<root>/recipes/<id>.json` is the local recipe, regenerated after every kept change.
- `<repo>/recipes/` holds curated, shareable ones.
- `gameport port PATH` looks for a matching curated recipe, by exe name plus size and hash, and shows "a recipe
  exists for this game" in the plan.
- `game recipe ID --export FILE` writes a sanitised copy.

### 10.2 Launcher (double-clickable .app)

**Built with base-OS tools only** (exp-04, exp-10):
1. `osacompile` compiles a fixed AppleScript template with the game id and `<root>/tool` baked in.
2. `plutil` sets the Info.plist keys:
   - `CFBundleIdentifier local.gameport.game.<id>` and `CFBundleName <Title>`;
   - `LSApplicationCategoryType public.app-category.games`;
   - `LSSupportsGameMode true`; its effect through Wine's re-exec is unverified (perf-38);
   - `NSMicrophoneUsageDescription`, `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription`. Without them
     TCC can terminate an app that uses capture (plat-37). The CrossOver-patched Wine asks for the microphone itself
     (plat-46).
3. The icon is extracted from the exe's PE resources, converted with `sips` and `iconutil`, and replaces
   `applet.icns`. If that fails, a generic icon is used (§15 A9).
4. `codesign --force -s -` signs once, then `codesign --verify --strict` checks the result.

Bundle contents and location:
- **Contents:** Apple's universal applet stub, `main.scpt`, Info.plist, the icon and the ad-hoc signature.
- **Location:** `~/Applications/Gameport/<Title>.app`, configurable with `--dir`.
- **No quarantine:** the bundle is built locally, so it carries none and opens without a Gatekeeper dialog
  (plat-25, plat-27; §15 A5 confirms on 27.3).

**Byte-stable.** An ad-hoc designated requirement is a cdhash, so any change resets the Local Network,
microphone and Screen Recording grants (plat-39, plat-45, exp-04). The launcher therefore holds no settings.
Settings live in the bottle and recipe; the launcher only knows `<root>/tool` and the id. It is rebuilt only when
the root, title or icon changes, and the rebuild warns that macOS permissions reset.

**How it finds the tool:** `<root>/tool` is a symlink to `<repo>/bin/gameport`, refreshed by every `./setup`. If
the repo moves, re-running `./setup` there fixes every launcher without rebuilding.

**Behaviour:**
1. `do shell script "<root>/tool game launch <id> --from-launcher"` runs. In this mode the CLI prints one plain
   sentence on failure and exits with its code.
2. The CLI returns once the game has started: its process is alive and a visible window has appeared (gp-winlist)
   within 20 s, or the process is still alive at 20 s. It then hands the session to a detached supervisor, and the
   applet quits, so only the game shows in the Dock.
3. On a non-zero code, the error number is the exit status and the message is stderr (exp-15). The applet shows
   `display alert "<Title> could not start"` with the message and three buttons:
   - **Show Log:** `open -R` on the launch log folder.
   - **Copy Help Command:** copies `cd <repo> && claude "/gameport-troubleshoot <id>"` with `pbcopy`. No Apple
     Events to Terminal are needed, so no Automation prompt appears.
   - **OK.**
4. Specific texts:
   - the tool is missing: "Gameport was moved or removed. Run ./setup in the gameport folder; your games are safe in
     <root>";
   - exit 41: "Rosetta 2 is missing, which happens after some macOS upgrades. Run ./setup";
   - exit 26: the Open Anyway steps (plat-27).
5. The supervisor waits with `wineserver -w` until the bottle is idle, then processes the logs (§11) and writes
   `launch.json`. A crash after start-up shows the next time the launcher runs: "Last session ended unexpectedly.
   Copy Help Command?"
6. The responsible app for privacy prompts should be the launcher, so prompts name the game. This is inference,
   tested in §15 A5.

**Logs** go to `<bottle>/gameport/logs/<utc>/`:
- `launch.json`: command, engine, settings hash, timings, exit;
- `wine.log`: stderr;
- `game.log`: engine log, when the engine rule supports it;
- `windows.txt` (gp-winlist) and `ps.txt`;
- `vmmap.txt` and `loaded-libs.txt`, as D3DMetal proof;
- `gst.log` and `d3dmetal-syslog.txt` in diagnose mode.

The last 10 are kept. `game logs ID --path` prints the newest.

## 11. Diagnosis

### 11.1 Capture

- **Normal launch:** stderr to `wine.log` with `WINEDEBUG=fixme-all` (perf-28), plus the engine log.
- **`--diagnose`, used for the first launch:**
  - `WINEDEBUG=<exe>:+loaddll,+timestamp,+pid,fixme-all`;
  - `GST_DEBUG=WINE:4` with `GST_DEBUG_FILE=<logdir>/gst.log` (unity-37, unity rec 5);
  - at t+30 s and t+90 s: `vmmap -w <pid>`, gp-winlist and `ps`;
  - at the end: `/usr/bin/log show --style compact --predicate 'category == "D3DMetal"'`. Use the full path,
    because zsh shadows `log` (perf-n16).
- **Process scoping:**
  - Use the PIDs gameport spawned.
  - For the bottle, ask its own wineserver: `wineserver -k0` probe, then `wine tasklist /FO CSV` (stores-27,
    stores-29) and gp-winlist for windows (stores-45).
  - Map a Windows image to a unix PID with `pgrep -f` plus the `lsof` cwd under the bottle (stores-34).
  - Environment-based scoping through `ps` is not used (exp-14).

### 11.2 Known-failure signatures (`rules/signatures.json`)

| ID | Where / pattern | Meaning | The one next change | Facts |
|---|---|---|---|---|
| `first-run-translation` | > 60 s to first window right after a runtime install, with no error | Rosetta translating the 231 GStreamer plugins | None; wait. Setup's warm-up prevents it | spike-notes, unity-60, unity-x02 |
| `rosetta-missing` | `Bad CPU type in executable` | Rosetta absent, for example after a major upgrade | `./setup --only rosetta` (user step) | plat-16, plat-18 |
| `msync-mismatch` | `Server is running with WINEMSYNC but this process is not` | Mixed sync settings (a tool bug) | `wineserver -k`, relaunch | perf-19 |
| `d3dmetal-dlopen` | `Failed to dlopen D3DMetal` | Engine overlay broken (copies instead of symlinks) | `toolkit verify --repair` | rt-21 |
| `dll-init-failed` | `c0000142` | GPTK DLLs on a Wine without the dispatcher export | Switch to a gated engine | rt-03, rt-38 |
| `d3dmetal-fatal` | `[D3DMetal:FATAL` in stderr or the syslog | D3DMetal fatal error | `d3dmetal.metal4 off`, then backend dxmt, then dxvk | perf-31, perf-07 |
| `wined3d-no-d3d11` | `D3D11CreateDevice` E_FAIL on wined3d | Apple OpenGL 4.1 cannot do D3D11 | backend d3dmetal (or dxvk) | spike-notes, stores-17 |
| `missing-dll` | `err:module:import_dll Library X … not found` | Missing runtime DLL | `deps add <mapped dep>` (e.g. VCRUNTIME140 → vcrun2022) | perf-28, §7.6 |
| `delayload-failure` | `c06d007e` | A disabled DLL, e.g. d3d12 for Unity | Remove the override that disabled it | unity-53 |
| `video-decode-missing` | mf DLLs loaded, window up, and no `autoplug_select_cb: Using` lines or a GStreamer bus error | Media pipeline failed (black screen with a cursor) | (1) doctor's GStreamer check, (2) backend d3dmetal if on dxmt/dxvk, (3) reversible "move boot videos aside" fix where an engine rule defines the folder | unity-01 to unity-06, unity rec 3 to rec 5 |
| `shared-handle-null` | `Got null handle from IDXGIResource::GetSharedHandle` | Unity video on DXMT/DXVK | backend d3dmetal | unity-18, unity-19 |
| `steam-required` | Early exit with `steam_api*.dll` in a non-GOG folder, or `SteamAPI_Init` failure text | The game wants Steam | Store route (§12) | compat-33, unity-31 |
| `anti-cheat-exit` | EAC/BattlEye markers plus an early exit | Anti-cheat refuses | Stop; explain (no bypass) | compat rec 3 |
| `validation-assert` | Metal debug-layer assert with validation on | The default error mode asserts | `MTL_DEBUG_LAYER_ERROR_MODE=nslog` | perf-n03 |
| `gatekeeper-block` | Wine killed at exec; quarantine on runtime files; `spctl` rejects | Quarantined runtime | `runtime verify --repair` (re-verify, then clear quarantine on verified files only) | plat-25, plat-26, rt-49 |
| `webhelper-loop` | `webhelper crashing too often`, `-startcount` rising | Steam CEF crash loop | Next rung of the §12 ladder | stores-32 |
| `no-window` | Process alive 60 s, no visible window | Hidden or stuck window | Windowed args from the engine rule, then `display.capture_fullscreen` | stores-31 |
| `not-a-failure` | Engine-rule non-signals (Unity log ending at "Enlighten") | Normal | None | unity-43 |

### 11.3 One change at a time

1. `game diagnose ID` ranks the matched signatures and prints the evidence lines plus exactly one proposed change,
   as a `game set`, `game fix apply` or `game deps add` command.
2. Applying it appends to `ledger.jsonl` an entry `{id, at, kind, key, before, after, undo, reason, result:
   "pending"}`. File moves keep a sha256 manifest and restore only when the hashes match (unity rec 4).
3. The game is relaunched with `--diagnose`, then the user is asked, or the signals are checked.
4. The change is kept (`result: kept`, written into the recipe `history`) or undone with `game undo ID`.
5. Never more than one pending change. After 5 failed changes, stop and summarise. Out-of-scope ideas, such as
   anti-cheat bypasses, Microsoft media DLLs, or downgrading Steam through the Wayback Machine (stores-16), are
   never proposed.

## 12. Store-client route (Steam first, best effort)

`gameport store steam install` performs these steps.
1. **Bottle:** a dedicated `steam` bottle on the default engine, Windows 10 64-bit, with corefonts (stores rec 2,
   stores-43). On a Wine 7.7-based engine it stops with a message (stores rec 1).
2. **Download:** SteamSetup.exe from the fastly URL, with the akamai and cloudflare fallbacks. Only the allowlisted
   sha256 `7d3654…a12bcb` is accepted (stores-01, stores-02).
   - On a mismatch, exit 30 with "Valve changed the installer". The new file's signer can be shown with
     osslsigncode, if installed (`CN=Valve Corp.`; CRL policy explicit; stores-40, stores-46).
   - The allowlist is updated only through a reviewed repo change.
3. **Install:** `wine C:\gameport\installers\SteamSetup.exe /S`.
   - Success means `Program Files (x86)/Steam/Steam.exe` and `uninstall.exe` exist, matched case-insensitively.
     The spike produced `Steam.exe` (exp-11, stores-07).
4. **Graphics scoping:** `AppDefaults` per exe for steam.exe, steamwebhelper.exe, steamservice.exe,
   gameoverlayui64.exe and GameOverlayUI.exe (stores-20).
   - DXVK natives `d3d11,d3d10core=n,b`, with no dxgi, because the macOS DXVK repack ships no x64 dxgi (perf-r03,
     perf-n09). Whether DXVK's d3d11 works beside Apple's dxgi is open (stores open questions; §15 B11).
   - `nvapi`, `nvapi64` and `nvngx` are disabled for the helpers (stores-19).
   - `d3d12` is disabled for the helpers only when the payload is deployed (stores rec 5).
   - Never a global `WINEDLLOVERRIDES` (stores-21).
5. **First start:** plain `steam.exe`, with no `-silent` and no `-noverifyfiles` (stores-15, stores-08), and a
   30-minute deadline (stores rec 6). The first start downloads well over 362 MB, about 1.7 GB per gamify
   (stores-50).
6. **Progress detection without credentials.** This follows the bottle, not the first PID: the spike's first
   process exited 42 while the relaunched client ran on (exp-11).

| State | Signal |
|---|---|
| `updating` | Visible window of class `BootstrapUpdateUIClass` (exp-11) |
| `webhelper` | `bin/cef/cef.win64/steamwebhelper.exe` exists and `logs/webhelper.txt` has a new "Startup - webhelper launched" line (stores-32, stores rec 6) |
| `signin` | A visible, non-empty-rect window whose title is one of the localised `SignIn_Title` strings read from the installed client's `steamui_*-json.js`, steady for 30 s, with no new "webhelper launched" lines (stores-44, stores rec 8) |
| `crash-loop` | "webhelper crashing too often" (stores-32): exit 62 |

7. **Outcomes:**
   - Reaching `signin` exits 27 ("Sign in in the Steam window"), because sign-in is a user step. `store steam
     probe` returns 0 once the state is past sign-in or the sign-in window is up.
   - A blank or black window (no `signin` by the deadline) walks the retry ladder, one rung per attempt, and records
     the rung that worked: `-cef-disable-gpu-compositing`, then `-cef-disable-gpu`, then `-no-cef-sandbox`
     (stores rec 9). Gone flags and Whisky's environment variables are never used, and steamwebhelper is never
     replaced.
8. **Hygiene:**
   - Only when no Steam process runs in the bottle: zero `ActiveProcess\pid` and remove the htmlcache
     `Singleton*` and `*.lock` files (stores-33, stores-48).
   - `store steam stop` runs `steam.exe -shutdown` only while Steam is running, then `wineserver -w` with a
     timeout, then `-k` (stores rec 11).
9. **Launchers:**
   - "Steam (Gameport).app" for the store bottle.
   - Per-game launchers are best effort, through `steam.exe -applaunch <appid>` handed to the running client
     (stores-27).
10. **Never:**
    - copy macOS Steam's `config`, `registry.vdf` or `userdata` (stores-51);
    - enable `-cef-enable-debugging` (stores-14);
    - touch Steam libraries outside the bottle.
11. **Other stores** stay experimental and off the default path (stores rec 13).

## 13. Claude Code skills

### 13.1 Shared rules

- **Location:** project skills in `.claude/skills/<name>/SKILL.md`, named `gameport-<verb>`, with the folder name
  equal to `name` (claudecode-01, claudecode-13). The names avoid bundled and built-in names such as run, verify,
  doctor, init and status, and Apple's `porting-*` skills (claudecode-38, gptk rec 13).
- **Calling the CLI:**
  - Each skill calls the CLI through its own `scripts/gameport` wrapper, which runs
    `exec "$(cd "$(dirname "$0")/../../../.." && pwd -P)/bin/gameport" "$@"`. All five wrappers must be identical,
    which the lint checks.
  - The wrappers are built from `${CLAUDE_SKILL_DIR}`, not `${CLAUDE_PROJECT_DIR}`, so they also work under
    `--add-dir` (claudecode-18, claudecode-44).
- **`allowed-tools`** lists exact subcommands only, such as `Bash(${CLAUDE_SKILL_DIR}/scripts/gameport inspect *)`.
  - It is a convenience, not a safety boundary (claudecode-17, claudecode-20). Real guards live in the CLI: no
    deletion without a TTY (exit 28), no sudo, never writing the source folder.
  - Whether auto mode keeps these entries is open (claudecode open question 1).
- **CLI conventions:**
  - Every CLI call uses `--json` and a 10-minute Bash timeout.
  - The user's path is passed unchanged as one single-quoted argument after `--`, with `'` written as `'\''`. The
    CLI's normaliser handles drag forms.
- **Asking the user:**
  - Use AskUserQuestion, which is never auto-approved (claudecode-41), so the turn keeps its tool grant
    (claudecode-57, unverified).
  - Port, setup and toolkit run inline, never `context: fork`, because forked skills cannot ask (claudecode-30).
- **Never in a skill:**
  - `!` shell injection: it can be disabled by policy and it raises quoting risk (claudecode-28, claudecode-45).
  - The `when_to_use` field.
  - Angle brackets in descriptions. Each description stays at or under 1,024 characters (claudecode-11,
    claudecode-13).
- **Invocation control:**
  - Side-effecting or licence-bearing skills are user-only (`disable-model-invocation: true`, claudecode-15).
  - Troubleshoot and tune stay model-invocable, so "my game shows a black screen" works in plain words. They apply
    reversible changes only after a yes.
- **Repo settings:**
  - `.claude/settings.json` denies `Bash(sudo *)`, `Bash(* uninstall *)`, `Bash(* game delete *)`,
    `Bash(xattr -d *)` and `Bash(rm -rf *)`. These are defence in depth: they bind only when Claude starts at the
    repo root, and they match command text only (claudecode-07, claudecode-20, claudecode-42).
  - CLAUDE.md tells Claude about the user-only skills, because their descriptions leave context (claudecode-15).

### 13.2 The five skills

**`gameport-port` (main)**

```yaml
---
name: gameport-port
description: Takes a Windows game the user owns from a folder or installer on disk to a Finder launcher on this Mac, using Wine and Apple's D3DMetal. Inspects the given path read-only, gives an anti-cheat and DRM verdict, shows a plan, copies the game into an isolated bottle, launches it once, fixes problems one change at a time, and ends with a recipe, a launcher and how to start the game. Use when the user wants to port, install, set up or play a Windows game, .exe, GOG or Steam installer on the Mac.
argument-hint: "[game folder or installer path]"
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/gameport inspect *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport port *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game launch *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game diagnose *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game logs *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game set *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game undo *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game fix *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game show *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game recipe *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game launcher *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport doctor *)
---
```

Rules first in the body:
- The path comes only from `$ARGUMENTS` (claudecode-24). If it is empty, ask with AskUserQuestion: "Which game?
  Choose Other and paste or drag its folder or installer here." Never search, list or guess locations. Never read
  the game folder with Read, Glob or Grep; the CLI reads it (claudecode-32, claudecode rec 18).
- Stop at a Blocked verdict. Never suggest anti-cheat or DRM bypasses.
- Copy by default; use `--in-place` only on request.
- One change at a time.
- Never run setup, sudo, uninstall or delete. Exit codes 20 to 28 mean "tell the user exactly what to do".

Flow:
1. `inspect --json -- '<path>'`. Show the five-line summary and the verdict.
2. On 14 or 16, offer the `choices` through AskUserQuestion.
3. `port --plan-only --json -- '<path>'`. Show the plan, then AskUserQuestion: "Go ahead" (recommended), "Change
   something", "Stop".
4. `port --yes --json -- '<path>'`. It creates the bottle and copies or installs. For installers, first ask "Show
   the installer (you see its licence and options)" (recommended) or "Install silently".
5. `game launch <id> --diagnose --json` (windowed first launch). Then ask "What do you see?": "Main menu", "Black
   screen", "It closed or crashed", "Something else".
6. For anything but the main menu, loop with `game diagnose`: propose one change, apply it on a yes, relaunch, and
   keep or undo.
7. End with the recipe path (`game recipe <id> --export`), the launcher path, and how to start: "Double-click
   <Title> in ~/Applications/Gameport, or run `./bin/gameport game launch <id>`."

`references/`: `exit-codes.md` (code → what to say or ask), `verdicts.md`, `settings.md`. Each is linked with "read
X when Y" (claudecode-26).

**`gameport-setup`**

```yaml
---
name: gameport-setup
description: Checks and repairs this Mac's gameport environment (Command Line Tools, Rosetta 2, Homebrew, the Wine runtime, Apple's Game Porting Toolkit and the D3DMetal self-tests) and tells the user the one command to run for anything that needs an admin password or a licence. Use when the user wants to set up, install, repair or check gameport, Wine, Rosetta or GPTK on this Mac, or when a gameport command failed with a setup or doctor error.
argument-hint: "[repair]"
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/gameport doctor *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport setup --dry-run *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport selftest *)
---
```

The skill runs doctor and a dry run, and explains each item in plain words. The user runs `./setup` in their own
terminal, because auto mode blocks download-and-execute and the licences are human steps (claudecode-23,
claudecode rec 6). Afterwards it re-runs doctor.

**`gameport-troubleshoot`** (model-invocable)

```yaml
---
name: gameport-troubleshoot
description: Diagnoses a game set up with gameport that will not start, crashes, shows a black screen, has no video or sound, or renders wrongly. Reads the last launch logs through the gameport CLI, matches known failure signatures, proposes exactly one reversible change, relaunches, and keeps or undoes it based on the result. Use when the user reports a problem with a game installed through gameport or a gameport launcher.
argument-hint: "[game id]"
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game list *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game show *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game diagnose *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game logs *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game launch *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game stop *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game set *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game unset *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game undo *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game fix *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport doctor *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport selftest *)
---
```

The body runs §11.3. Each change needs a yes through AskUserQuestion. For in-place bottles, the first step offered
is "switch to a copy". Without an id it runs `game list` and asks which game.

**`gameport-tune`** (model-invocable)

```yaml
---
name: gameport-tune
description: Adjusts performance and display settings for a game set up with gameport, such as the Metal HUD, a frame-rate cap, MetalFX upscaling for DLSS games, ray tracing, AVX under Rosetta, the Metal 3 or 4 backend, sync mode, Windows version, high-resolution mode and key mapping. Changes one setting at a time, measures before and after when it can, and records the result in the game's recipe. Use when the user asks to make a gameport game faster, smoother or sharper, cap its frame rate, or show FPS.
argument-hint: "[game id] [what to improve]"
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game show *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game settings *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game set *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game unset *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game undo *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game launch *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport game logs *)
---
```

The body offers only the §9 keys, with the experimental ones flagged. Measurement uses `metal-HUD:` log lines if
§15 B10 shows where they go. Otherwise it asks the user to read the HUD.

**`gameport-toolkit`** (user-only)

```yaml
---
name: gameport-toolkit
description: Imports, switches, verifies or rolls back Apple's Game Porting Toolkit (the D3DMetal libraries from the user's own Evaluation environment for Windows games image) and the Wine runtime, then proves with the D3D11 and D3D12 self-tests that D3DMetal renders. Use when the user downloaded a new GPTK image, wants a different toolkit or runtime version, or wants to go back to the previous one.
argument-hint: "[image path | list | use ID | rollback]"
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/gameport toolkit list *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport toolkit import *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport toolkit use *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport toolkit rollback *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport toolkit verify *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport runtime list *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport runtime use *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport runtime rollback *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport selftest *) Bash(${CLAUDE_SKILL_DIR}/scripts/gameport doctor *)
---
```

Licence handling:
1. Run import without the flag. On exit 24, tell the user where the licence text is and quote its scope (§2A).
2. Ask with AskUserQuestion: "I have read Apple's licence and accept it" or "Not now".
3. Only on acceptance, re-run with `--accept-apple-license`. The manifest records `via: flag`.

`runtime install` (a download) is left to the user's terminal.

### 13.3 Docs the skills rely on

**README:**
- Quick start (§0.1).
- How it works: one diagram of runtime, toolkit overlay, engine, bottle and launcher.
- Limits:
  - 64-bit D3D11/12 for D3DMetal (gptk-42);
  - anti-cheat tiers;
  - Rosetta after macOS 27 (plat-19);
  - beta toolkit.
- Troubleshooting: the exit-code table plus `/gameport-troubleshoot`.
- Uninstall (§4.3).
- Legal:
  - GPTK licence scope quoted verbatim, "sole purpose of developing, testing, or evaluating video games" (gptk-30),
    with no legal advice;
  - no Apple files in the repo;
  - the runtime is fetched from upstream and its LGPL sources are listed (rt rec 7);
  - D3DMetal itself contains analytics events governed by macOS's analytics setting (perf-n14, inference), while
    gameport sends nothing.
- A pointer to Apple's source-level skills:
  `/plugin marketplace add apple/game-porting-toolkit`, then
  `/plugin install game-porting-skills@game-porting-toolkit` (gptk-33).
- Start `claude` at the repo root (claudecode-42), and review the skills' `allowed-tools` (claudecode rec 17).

**CLAUDE.md**, about 40 lines (claudecode-33, claudecode-34):
- commands: `make verify`, `make verify-hw`, `./bin/gameport doctor`;
- the user-only skills and when to suggest them;
- invariants:
  - never write a source game folder;
  - Apple files are never committed, modified or re-hosted;
  - no sudo from Claude;
  - Python 3.9 stdlib only, bash 3.2 for `setup` and `bin/`;
- gotchas: GStreamer registry and XDG paths, msync consistency, `/usr/bin/log` in zsh, DXVK and DXMT cache paths.

## 14. Tests and the Windows test programs

### 14.1 Tier A (no Wine, no GPU; runs on CI and in `make verify`)

| Check | Tool / method | Facts |
|---|---|---|
| Shell lint and format | ShellCheck 0.11.0 `-s bash`; `shfmt -d` with all options in `.editorconfig` (`shell_variant = bash`), never mixed with flags; `/bin/bash -n` (3.2); a denylist grep for bash-4 constructs that pass `-n` or fail silently | devtools-37, devtools-40, devtools-46, devtools rec 4 |
| Python lint and format | `ruff check` and `ruff format --check`, `target-version = "py39"`; `/usr/bin/python3 -I -m compileall -q lib`; a test that imports only stdlib modules | devtools-08, devtools-11 |
| Unit tests | `/usr/bin/python3 -I -B -m unittest discover -s tests`. Every external command goes through `system.Runner`; `FakeRunner` scripts the results | devtools-22, devtools-23 |
| Stage-0 tests | `/bin/bash setup` with `GAMEPORT_TEST_PATH=tests/stubs/bin` (fake `xcode-select`, `softwareupdate`, `arch`, `pkgutil`, `spctl`, `installer`, `sudo`, `curl`, `shasum`) | plat-30 |
| Failure paths | Stubs reproduce:<br>- no Rosetta: `arch` prints "Bad CPU type in executable" (plat-18);<br>- no image: empty Downloads → 23; Downloads EPERM → 25;<br>- bad signature: codesign exit 3 with "code failed to satisfy specified code requirement(s)" (gptk-23) → 31;<br>- Gatekeeper block: `spctl` exit 3, "rejected" (plat-28) → 26;<br>- failed installer: wine non-zero and no new exe → 50;<br>- `sudo -n` "a password is required" (plat-33) → 20;<br>- checksum mismatch → 30; disk full → 43; network → 42; CLT shim → 46 | as cited |
| Port flow end to end with fake Wine | A stub `wine` that builds a prefix skeleton (users/crossover links to "home", `dosdevices/z:`), simulates installers and games, and checks the env it got (XDG, GST, WINEMSYNC, no DYLD_*) | spike-notes |
| Source folder never written | The fixture game is `chmod -R a-w` and checksummed (path, size, mtime, sha256) before and after `inspect`, `port`, `launch` and `fix` | spike-notes (baseline method) |
| Path-input matrix | Spaces; Terminal escapes (`My\ Game\ \(1\)`); single and double quotes; `~` and `~` inside quotes; trailing space or newline; `file://` with `%20`; NFC vs NFD; symlinked folder; non-existent; file vs folder; `$`, backtick, `;`, `'`, `"`, a literal backslash in the name; leading `-`; relative path from a skill; `/`, `~` and `<root>` refused; unreadable folder; prefix ancestor refused; bidi and zero-width characters; `.exe` NSIS, Inno and unknown; `.msi`; `.bin` without `.exe` | exp-09, §5.4 |
| Inspection fixtures | `tests/fixtures/pe_builder.py` writes synthetic PE32 and PE32+ files at test time (imports, delay imports, exports, `.bind`, long section names, version resources, CLR header). No binaries are tracked | compat-28, compat-39, compat-58 |
| Rule data | All 401 SteamDB rules compile on 3.9 after the rewrites; AWACY JSON hash equals the pin | compat-48, compat-01 |
| Skill checks | `tools/check_skills.py`:<br>- frontmatter fields within the 20-field allowlist; `name` equals the folder and matches the spec regex;<br>- description at most 1,024 characters, no `<` or `>`, contains "Use when"; body under 500 lines;<br>- `allowed-tools` only `Bash(${CLAUDE_SKILL_DIR}/scripts/gameport <real subcommand> *)`; wrappers identical;<br>- every `gameport …` command in a body exists in the CLI table.<br>Also `claude plugin validate .claude/skills` when `claude` is present (YAML only) | claudecode-09, claudecode-13, claudecode-14, claudecode-25 |
| Doc checks | `tools/check_docs.py` (stdlib; prototype exists): `bash` blocks pass `/bin/bash -n`, JSON blocks parse, local links resolve, `gameport …` commands exist; external URLs opt-in | devtools-36 |
| Repo scans | `tools/scan_repo.py`:<br>- markers TODO, FIXME, XXX, stub, placeholder, "not implemented";<br>- `raise NotImplementedError`, `pass`-only or `...`-only bodies outside tests;<br>- tracked binaries (NUL bytes or Mach-O/PE/ELF magic in `git ls-files`);<br>- secrets (private-key headers, `ghp_`, AWS key shapes, `password=`);<br>- personal paths (`/Users/<name>/` other than `/Users/Shared`, e-mail addresses outside an allowlist) | spec |

### 14.2 CI and the single entry point

- **`make verify`** runs, in order: `tools/fetch-devtools.sh` (pinned, sha256-checked into `.tools/`), shell lint,
  Python lint, unit, stage-0, skills, docs, scans. It fails on the first error and prints a summary.
- **`make verify-hw`** is Tier B, local only: build the test programs, `gameport selftest all --json`, and
  optionally `GAMEPORT_TEST_GAME=<path> gameport port … --plan-only`.
- **`.github/workflows/ci.yml`**, ready for when a remote exists:
  - `lint` on `ubuntu-24.04` with the static Linux binaries;
  - `unit` on `macos-15` and `macos-26` (arm64, `/usr/bin/python3` 3.9.6, `/bin/bash` 3.2);
  - an advisory `xcode-27` job.
  - The `-intel` labels are skipped, and Wine/D3DMetal stays out of CI until the paravirtual Metal device is
    proven (devtools-19, devtools-21, devtools-45, devtools rec 6).

### 14.3 Windows D3D11 and D3D12 test programs, and the D3DMetal proof

**Sources:** `testprogs/{d3d11_smoke,d3d12_smoke,mf_smoke,winlist}.c` with `common.{c,h}`. What each does:
- create a window, a device and a flip-model swap chain;
- clear through a colour sequence and present for `--seconds` or `--frames`;
- copy the back buffer to a staging or readback resource and check that the centre pixel is `336699ff`;
- print `key=value` lines and exit 0 on pass. Codes 10 to 17 name the failed stage (exp-12).

**Build** (`make testprogs`) uses `<root>/cache/toolchains/llvm-mingw-20261104-ucrt-macos-universal/bin/x86_64-w64-mingw32-clang`,
called by absolute path, because Homebrew's GCC owns the bare name here (devtools-18, devtools rec 3).
- Flags: `-O2 -Wall -Wextra -Werror`.
- d3d11 links `-ld3d11 -ldxgi` and d3d12 links `-ld3d12 -ldxgi`; those import tables are verified (compat-39).
  mf_smoke links mfplat, mfuuid and ole32, and winlist links user32 (from their API use).
- Outputs go to `<root>/selftest/bin/`. The exes are never committed.

**`gameport selftest`** (in `bottles/_selftest`, default engine):
1. Run each exe with `--seconds 8 --report C:\gameport\selftest\<api>.txt`.
2. At t+3 s, find its unix PID and take `vmmap -w <pid>`.
3. **Pass** only if all of these hold, with no `D3DM_DEVICE_*` or `D3DM_VENDOR_ID` set (perf proof, perf-29, rt-43):
   - exit 0;
   - `result=pass` and `readback_ok=1`;
   - `adapter=AMD Compatibility Mode`, `vendor_id=0x1002` and `device_id=0x66af`;
   - vmmap lists `D3DMetal.framework/Versions/A/D3DMetal`.
4. The expected identity lives per toolkit version in `rules/d3dmetal-identity.json`. A new toolkit must still show
   the D3DMetal image in vmmap and differ from the plain-engine identity.
5. **Negative control** (Tier B): the same exes on the plain engine report "Apple M6" with vendor 0x106b, and vmmap
   shows no D3DMetal (spike-notes).
6. **Never proof:** a mapped libd3dshared, "builtin" in `+loaddll`, or the absence of D3DM log lines. The spike's
   clean D3DMetal runs logged nothing (perf-30, spike-notes).
7. **media:** `gp-mf-smoke` passes when it finds an H.264 and an AAC decoder. It doubles as setup's warm-up: it pays
   the about 2-minute Rosetta translation and builds the GStreamer registry once (spike-notes, unity rec 1).

## 15. On-hardware spike plan (main session)

Shared variables:

```bash
# run from the repo root (every path below is repo-relative)
RT=$PWD/.spike/rt/winecx-gptk-4.8.3/Libraries        # plain runtime (Wine/, DXVK/, DXMT/)
EG=$PWD/.spike/rt/winecx-4.8.3+gptk-4.0b3             # engine assembled in spike B (Wine/, DXVK/, DXMT/)
TP=$PWD/build/testprogs
# wenv <runtime> <bottle> <extra DLL overrides or ""> <command> [args...]: the §7.3 clean environment for one bottle.
# "wine" and "wineserver" resolve to the given runtime; every wineserver call goes through wenv, never against ~/.wine.
wenv() { local rt=$1 b=$2 ov=$3 c=$4; shift 4
  case $c in wine|wineserver) c="$rt/Wine/bin/$c" ;; esac
  env -i HOME="$HOME" USER="$USER" TMPDIR="$TMPDIR" PATH="$rt/Wine/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    WINEPREFIX="$b/pfx" XDG_CONFIG_HOME="$b/xdg/config" XDG_CACHE_HOME="$b/xdg/cache" XDG_DATA_HOME="$b/xdg/data" \
    GST_REGISTRY_1_0="$PWD/.spike/cache/gstreamer/registry-$(printf '%s' "$rt" | shasum | cut -c1-12).x86_64.bin" \
    WINEMSYNC=1 WINEDLLOVERRIDES="winemenubuilder.exe=d${ov:+;$ov}" WINEDEBUG=fixme-all "$c" "$@"; }
mkb() { rm -rf "$1"; mkdir -p "$1"/home/{Desktop,Documents,Downloads,Music,Pictures,Videos,Templates} "$1"/xdg/{config,cache,data}
  for d in DESKTOP:Desktop DOCUMENTS:Documents DOWNLOAD:Downloads MUSIC:Music PICTURES:Pictures VIDEOS:Videos TEMPLATES:Templates; do
    printf 'XDG_%s_DIR="%s/home/%s"\n' "${d%%:*}" "$1" "${d#*:}"; done >"$1/xdg/config/user-dirs.dirs"; }
```

### A. Runnable now, without the GPTK image

| Step | Commands | Expected | Proves |
|---|---|---|---|
| A1 Shell-folder redirect | `B=$PWD/.spike/pfx/iso-a1; mkb "$B"; wenv "$RT" "$B" "" wine wineboot --init; wenv "$RT" "$B" "" wineserver -w; find "$B/pfx/drive_c/users" -maxdepth 3 -type l -exec ls -l {} \;` | Every link, including `Desktop/My Mac Desktop`, points into `$B/home/`; none points to `~` | §7.2 isolation; safety (no home-folder access) |
| A2 No `z:`, renderers still work | `rm "$B/pfx/dosdevices/z:"; mkdir -p "$B/pfx/drive_c/gameport/bin"; cp "$TP"/*.exe "$B/pfx/drive_c/gameport/bin/"; cp "$RT"/DXVK/x64/{d3d11,d3d10core}.dll "$B/pfx/drive_c/windows/system32/"`<br>`for t in d3d11 d3d12; do wenv "$RT" "$B" "d3d11,d3d10core=n,b" wine "C:\\gameport\\bin\\gp-$t-smoke.exe" --seconds 5; done`<br>`wenv "$RT" "$B" "" wine 'C:\gameport\bin\gp-mf-smoke.exe'; ls "$B/pfx/dosdevices"` | d3d11 and d3d12 print `result=pass` (d3d12 adapter "Apple M6", 0x106b); mf prints `result=pass`; dosdevices shows only `c:` | §7.2 drive mapping; §8.6 DXVK in system32; F2 fallback |
| A3 Shortcuts stay inside | `touch "$B/marker"; cp .spike/dl/steamsetup/SteamSetup.exe "$B/pfx/drive_c/gameport/"; wenv "$RT" "$B" "" wine 'C:\gameport\SteamSetup.exe' /S; wenv "$RT" "$B" "" wineserver -w; find "$B" -iname '*.lnk' -newer "$B/marker"; find ~/Applications ~/.local ~/.config -newer "$B/marker" -maxdepth 4 2>/dev/null; ls "$B/pfx/windata" 2>&1` | `.lnk` files only under `$B` (Start Menu, `home/Desktop`); nothing new in the home locations; no `windata/cxmenu` | §7.2 winemenubuilder off (exp-07); safety |
| A4 `.lnk` → main exe | Prototype `lnk.py` (stdlib) on the A3 `.lnk` files | Target `C:\Program Files (x86)\Steam\steam.exe` | §7.5 exe finding after install |
| A5 Launcher applet | Build `Smoke.app` with `osacompile` (template from §10.2) running a script that runs gp-d3d12-smoke via `wenv`; `plutil -insert CFBundleIdentifier …`; `codesign --force -s -`; `codesign --verify --strict`; `open -W …/Smoke.app`; repeat with the script ending in `exit 54` after writing a message to stderr | First run: no Gatekeeper dialog, the window shows, then it exits. Second run: alert "… could not start" with the stderr text. If a privacy prompt appears, record which app it names | §10.2 launcher (plat-25 on 27.3, exp-15) |
| A6 Real drag text | The user drags a folder named `Path Test (1) 'q'` (in `.spike/research/experience/`) into: Terminal after `printf '%s' ` + `\| od -c`; each terminal app they use; the Claude Code prompt; the AskUserQuestion "Other" field | The exact bytes for each, saved as fixtures | §5.4 path matrix (exp-09 gap) |
| A7 Steam, following the bottle | Rerun `.spike/steam-spike.sh` changed to (a) not stop when the first PID exits, (b) poll gp-winlist plus `wine tasklist /FO CSV` in the bottle every 15 s for up to 30 min, (c) log `BootstrapUpdateUIClass`, webhelper and `SignIn_Title` states | `updating` → `webhelper` → visible "Sign in to Steam" (English client) | §12 detector (Steam bonus) |
| A8 Fresh-Mac guards | After the implementation: `env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin /bin/bash ./setup --dry-run --non-interactive; echo $?` and `DEVELOPER_DIR=/nonexistent ./bin/gameport --version; echo $?` | First: everything "present", exit 0, nothing changed. Second: exit 46, no installer dialog (the plat-43 method) | C2, idempotency, §2 shim guard |
| A9 Icon extraction | Prototype: PE `RT_GROUP_ICON` → `.ico` (from SteamSetup.exe) → `sips -s format png` → `iconutil -c icns` | PNG and icns produced | §10.2 polish |
| A10 winetricks on this runtime | Needs `brew install winetricks` (user OK). `wenv "$RT" "$B" "" /usr/bin/env PATH="$RT/Wine/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" WINE="$RT/Wine/bin/wine" WINESERVER="$RT/Wine/bin/wineserver" /opt/homebrew/bin/winetricks -q corefonts` | Exit 0; `arial.ttf` in `$B/pfx/drive_c/windows/Fonts` | §7.6 deps |
| A11 msync rule | In the A1 bottle (server started with `WINEMSYNC=1` by `wenv`): `env -i HOME="$HOME" PATH="$RT/Wine/bin:/usr/bin:/bin" WINEPREFIX="$B/pfx" wine reg query 'HKCU\Software\Wine'` while a `wenv` wine process runs | That call exits with the perf-19 message | §7.3 single-env rule |
| A12 Read-only runtime | `cp -c -R "$RT" "$PWD/.spike/rt-ro"; chmod -R a-w "$PWD/.spike/rt-ro"`; run gp-d3d12-smoke through `wenv "$PWD/.spike/rt-ro" …` in a new `mkb` bottle | `result=pass`; no write errors | §4.1 read-only engines |
| A13 Rollback slot | `mkdir -p .spike/dl/rt481 && curl -fL -o .spike/dl/rt481/Libraries.tar.gz https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz && shasum -a 256 .spike/dl/rt481/Libraries.tar.gz` = `e8b23baf…57d7`; extract to `.spike/rt/winecx-gptk-4.8.1`; `nm -gU …/winemac.so \| grep _macdrv_functions`; PE export check for the dispatcher; time the first gp-mf-smoke run, then the second | Gates pass; the smoke tests pass; the first run is about 2 min and the second about 3 s (translation cost) | F1; the §14.3 warm-up value |

### B. Needs the GPTK image (spike B already covered parts, marked "done")

| Step | Commands | Expected | Proves |
|---|---|---|---|
| B1 Licence before mount; diskutil | Prototype `dmg.py` reads the `koly` trailer plist of `~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg` and hashes the `'RTF ' 5002` resource; then `diskutil image attach --readOnly --nobrowse --mountPoint "$PWD/.spike/mnt/b1" <dmg> </dev/null`, detach with `diskutil image detach`, else `hdiutil detach` | SLA sha256 `5abb2d05…18c8`; record whether diskutil prompts, refuses or mounts; record the working detach verb | §6.2, §6.3 (gptk open question 1) |
| B2 Side-by-side import | `mkdir -p .spike/b2/tk && ditto .spike/mnt/gptk-probe/redist/lib .spike/b2/tk/redist/lib`; hash compare; `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' .spike/b2/tk/redist/lib/external/D3DMetal.framework` (and libd3dshared); `xattr -dr com.apple.quarantine .spike/b2/tk` (the copy only); `cp -c -R "$RT" .spike/b2/eng && ditto .spike/b2/tk/redist/lib/ .spike/b2/eng/Wine/lib/`; nvngx copy and symlink; `find .spike/b2/eng/Wine/lib/wine/x86_64-unix -type l \| wc -l` | 18 files identical, symlinks kept, codesign rc 0 (done once in spike B; repeat through the toolkit-dir layout) | C1 unmodified; C3 |
| B3 Proof with isolation | `B=$PWD/.spike/pfx/iso-b3; mkb "$B"; wenv "$EG" "$B" "" wine wineboot --init; rm "$B/pfx/dosdevices/z:"`; copy the test programs in; run d3d11 and d3d12 with `--seconds 8` in the background; at t+3 s `vmmap -w "$(pgrep -f gp-d3d12-smoke.exe \| head -1)" \| grep D3DMetal.framework`; repeat on `.spike/b2/eng` and, if A13 passed, on 4.8.1 + 4.0b3 | `adapter=AMD Compatibility Mode`, 0x1002, 0x66af, `result=pass`, D3DMetal in vmmap (done without isolation in spike B) | C4 test programs; F1 C1 |
| B4 Negative control | The same exes in an A1 bottle on `$RT` | "Apple M6", 0x106b, no D3DMetal in vmmap | The proof discriminates |
| B5 Example game to main menu | User: grant Screen Recording to the terminal app. `cp -c -R <game folder> "$B/pfx/drive_c/Games/"`; launch on `$EG` with the Unity windowed and `-logFile` args (recipe level); at t+90 s `screencapture -x .spike/runs/b5/menu.png`, gp-winlist, vmmap; quit with `wine taskkill /im "<exe>"`; `shasum -c .evidence/preflight/desperados3demo.sha256` from the game folder (read-only check) | The menu is visible in the PNG; D3DMetal in vmmap; clean quit; source checksums unchanged | **C4 closed** for the primary; safety (source untouched) |
| B6 libd3dshared variable | Repeat B3 and B5 with and without `CX_APPLEGPTK_LIBD3DSHARED_PATH=$EG/Wine/lib/external/libd3dshared.dylib` | Note any difference | rt open question; perf open question 8 |
| B7 D3D10 routing | Add `testprogs/d3d10_smoke.c` (device plus swap chain via `D3D10CreateDeviceAndSwapChain`); run it on `$EG` and `$RT` | Expected (inference): fails on `$EG` (2-export d3d10) and passes on `$RT` | §8.6 D3D10 row; gptk rec 7 |
| B8 Override heuristic | Copy DXVK's `d3d11.dll` (CompanyName "DXVK", compat-18) next to gp-d3d11-smoke in a `$EG` bottle; run with `WINEDEBUG=+loaddll`; then with `d3d11=b` in `AppDefaults` | First: native DXVK loads (adapter "Apple M6"). Second: D3DMetal identity | §8.4 (compat open question 1) |
| B9 Settings measurably work | gp-d3d12-smoke `--seconds 8` with `D3DM_MAX_FPS=30`; with `D3DM_MTL4=0`; A/B `ROSETTA_ADVERTISE_AVX=1` vs unset on the B5 game with `MTL_HUD_ENABLED=1` | About 240 frames vs 934 (spike B); `result=pass` on Metal 3; record HUD frame time A/B | §9 keys (perf-n15; perf open question 1) |
| B10 HUD log destination | gp-d3d12-smoke with `MTL_HUD_ENABLED=1 MTL_HUD_LOG_ENABLED=1`; check stdout, stderr and `/usr/bin/log show --last 2m \| grep metal-HUD` | Find where `metal-HUD:` lines go | tune measurement (perf open question 3) |
| B11 Steam on the D3DMetal engine | A7 on `$EG` with the §12 `AppDefaults` scoping | Sign-in window reached, or the ladder rung that works | Steam bonus; stores open questions |

## 16. Risks and open questions

### 16.1 Risks

1. **Licence scope.** Apple licenses GPTK "for the sole purpose of developing, testing, or evaluating video
   games" (gptk-30). Using it to play games one owns is the user's own decision.
   - Mitigation: quote the licence verbatim, give no legal advice, ship no Apple files, require explicit acceptance.
   - The user should decide how the project describes its purpose.
2. **Fragile free runtime.**
   - One maintainer chain.
   - A mutable release (exp-01) with no attestation (rt-15).
   - Inputs from the closed nixpkgs 25.05 channel (rt-16).
   - Mitigations:
     - the hash pin is the trust anchor;
     - archives are cached for reinstalls;
     - the 4.8.1 rollback slot;
     - the per-game renderer fallback;
     - the CrossOver option;
     - LGPL source references.
3. **Rosetta's future.** Rosetta is general-purpose only through macOS 27 (plat-19, gptk-27), and D3DMetal
   4.0b3 is x86_64 only (rt-41). The whole stack may stop working on macOS 28 unless Wine counts as a "legacy
   game". Doctor warns, and beta Macs show `game-test-tool status` (plat-20).
4. **Unproven C4.** The main menu has not been seen (B5). Until then, say "renders and decodes videos; menu not
   confirmed" (unity rec 2).
5. **Beta toolkit.** It is a beta (4.0b3, possibly two builds under one name, gptk-25), and a final may arrive
   around December 2026 (gptk-54, unverified). Side-by-side import and rollback exist for this.
6. **Untested design assumptions.** These fail safe, so a failed spike only means a design change:
   - the XDG redirect (A1);
   - `z:` removal (A2, B3);
   - launcher launch, alerts and TCC attribution on 27.3 (A5);
   - Terminal and Claude Code drag text (A6);
   - `.lnk` parsing (A4);
   - winetricks on this runtime (A10).
7. **D3D10 under the overlay.** Overlaying Apple's d3d10 for every bottle on an engine (gptk-43) is mitigated by
   routing D3D10 games to the plain engine (B7).
8. **Steam route fragility.**
   - #403 (Steam stops after a game exits, rt-35).
   - The P2P assert (stores-23).
   - Doubts over CEF on DXVK beside D3DMetal's dxgi (stores open questions).
   - Long first downloads.
   - Mitigation: it stays best effort with a state-reporting probe.
9. **CLT Python.** Apple could bump or remove the CLT `python3` (plat-30). Mitigations: 3.9+ forward-compatible
   code, `GAMEPORT_PYTHON`, and doctor exit 46.
10. **Claude Code behaviour.**
    - Does auto mode honour skill `allowed-tools` (claudecode open question 1)?
    - Does the grant survive AskUserQuestion (claudecode-57)?
    - Mitigation: guards live in the CLI, so the worst case is extra permission prompts.
11. **Linux-only data.** AWACY statuses describe Linux only (compat-02). They are labelled "Linux status" and never
    called a macOS verdict.
12. **Beta macOS.** This Mac runs a 27.3 beta (platform intro). Re-check the platform facts on a release build.
13. **Disk use.** A copy doubles a large game's disk use unless APFS clones apply (same volume). The plan shows
    sizes and free space, and offers `--in-place`.
14. **Denuvo activations.** Activation limits (compat-30) mean repeated reinstalls can lock a Denuvo title. The
    tool snapshots and restores rather than rebuilding.

### 16.2 Open questions for the lead or the user

1. **Name:** keep "gameport" or switch to "bottlesmith" (devtools-32 to devtools-35)?
2. **Root:** default root `~/Library/Application Support/gameport`, and launchers in `~/Applications/Gameport`: OK,
   or prefer a Finder-visible `~/Games/gameport`?
3. **Port invocation:** `gameport-port` is user-only, following the docs' advice for side-effecting skills. That
   means "port my game at …" in plain words needs CLAUDE.md to point to `/gameport-port`. Accept, or make it
   model-invocable, relying on its plan-approval question?
4. **AVX default:** keep CrossOver's "on" (the perf topic's choice) or Apple's "off" until B9 measures it?
5. **Homebrew:** install it by default (as the brief lists it), or only when a feature needs it (winetricks,
   osslsigncode)? This draft installs it by default and lets `--no-homebrew` skip it.
6. **CrossOver backend:** in v1, or later? This draft keeps it minimal and without a GPTK 4 swap.
7. **Licence wording:** how should the README describe the GPTK licence scope (risk 1)?
8. **Steam launchers:** are per-game Steam launchers inside the store bottle in scope for v1?
