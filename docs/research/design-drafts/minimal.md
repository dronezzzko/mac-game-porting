# gameport design draft: minimal moving parts

Draft for the stage-1 judge, written 2026-11-18.

Angle: the fewest dependencies and components, everything pinned and verifiable, license-clean, easy to bump
when Apple ships a new GPTK build or the runtime ships a new Wine build, and small modules that can be tested
without a Mac GPU.

Inputs:
- the nine verified topic files in `docs/research/topics/`, cited by fact ID (`rt-`, `gptk-`, `plat-`,
  `devtools-`, `claudecode-`, `compat-`, `perf-`, `stores-`, `unity-`);
- the main session's `docs/research/spike-notes.md`, cited as [spike];
- extra lookups made for this draft on 2026-11-18, cited as `min-NN` (§0.2). Raw copies of the fetched pages
  and sources are in `.spike/research/design-minimal/`, which is git-ignored.

Refuted rows are not used. Unverified rows appear only as labelled assumptions. "Inference" marks my own
conclusions. Paths are repo-relative or start with `~`.

Input conflict: the brief says the user's GPTK image is not downloaded yet. spike-notes.md and docs/PROGRESS.md
say the user downloaded "Evaluation environment for Windows games 4.0 beta 3" and spike B used it. I follow the
files; §15 marks the B-steps that spike B already covered.

---

## 0. Summary

### 0.1 Decisions

| # | Decision | Choice | Main evidence |
|---|---|---|---|
| D1 | Wine runtime | frankea/winecx-gptk `runtime-v4.8.3` (Wine 11.19 + CrossOver 26.3 diff), fetched by curl, pinned by sha256 | rt-13, rt-14, rt-43, gptk-46, min-01 |
| D2 | D3DMetal fallback | dappermint/winecx-gptk `runtime-v4.8.1`: same packaging and lineage, so it is one more pin row and no new code. Unverified until spike A2/B5 | rt-18, min-02 |
| D3 | Degraded fallback | The same runtime without GPTK: its bundled DXVK 1.10.3 for D3D10/11 and Wine's vkd3d for D3D12. Adds no component | [spike], perf-n09 |
| D4 | Language | bash 3.2 stage-0 (`bootstrap`, about 150 lines) plus a Python 3.9 stdlib-only CLI on the Command Line Tools' `/usr/bin/python3` | §2 |
| D5 | Homebrew | Not used by default. `--with-homebrew` is opt-in, through the vetted .pkg, and only for osslsigncode | rt-08, plat-02, plat-06, plat-08, plat-12 |
| D6 | Windows dependencies | No winetricks. Only redistributables bundled with the game, or a file the user supplies | compat-37, compat-38, min-13 |
| D7 | Runtime trees | Each runtime has one read-only base tree. Each runtime and GPTK build pair gets an "assembled" tree: an APFS clone of the base with Apple's `redist/lib` overlaid byte-for-byte | rt rec 4, gptk-43, [spike] |
| D8 | Backends in v1 | `d3dmetal` (assembled tree), `dxvk` and `builtin` (wined3d/vkd3d; base tree). DXMT and the CrossOver adapter are deferred | perf rec table, unity rec 3 |
| D9 | Isolation | Each Wine process gets an allowlisted environment, `XDG_*` redirected into the root, local shell folders, no `z:` drive and winemenubuilder disabled | min-03 to min-05, plat-36 |
| D10 | Launchers | One generic bash `launch` script, identical in every bundle. Only Info.plist differs. Bundles are signed ad hoc once and never modified | plat-39, plat-45 |
| D11 | Helpers | `testprogs/*.c` are built locally with pinned llvm-mingw at setup. The toolchain is deleted afterwards and no binaries are tracked | devtools-12, devtools-16, stores-45 |
| D12 | Data formats | JSON everywhere: CLT Python 3.9 has no tomllib, and `/usr/bin/jq` is in the base OS | devtools-38, plat-30 |
| D13 | Skills | Five project skills named `gameport-*`. setup, port and update are user-only. Claude never passes licence flags | claudecode-15, -30, -41 |

### 0.2 New facts gathered for this draft (2026-11-18)

| ID | Fact | Source | How checked | Excerpt |
|---|---|---|---|---|
| min-01 | **frankea/winecx-gptk:** the newest release is still `runtime-v4.8.3` (2026-11-15T00:50:16Z). Assets: `Libraries.tar.gz` (479015992 B, `sha256:08ffabd7…8818`), `Libraries.tar.gz.sha256` (83 B), `WhiskyWineVersion.plist` (501 B). The release is **not immutable**.<br>**Previous:** `runtime-v4.6.4`, 481348675 B, `sha256:c8e6a10d…cb12`. | api.github.com repos/frankea/winecx-gptk/releases | `gh api …/releases`, `…/releases/tags/runtime-v4.8.3` | `"author":"github-actions[bot]","draft":false,"immutable":false` |
| min-02 | **dappermint/winecx-gptk:** the newest release is `runtime-v4.8.1` (2026-10-25T22:42:53Z). `Libraries.tar.gz` is 458712088 B, `sha256:e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`, with `.sha256` and `WhiskyWineVersion.plist` assets. Not immutable. | api.github.com repos/dappermint/winecx-gptk/releases | `gh api` | `"tag":"runtime-v4.8.1"` |
| min-03 | **z: drive:** Wine 11.19 and the runtime's tree (dappermint/winecx@9f3f644) both create `dosdevices/z:` → `/` only when `dosdevices` is first created (`server.c` 1350-1354). Deleting `z:` afterwards sticks. | raw `dlls/ntdll/unix/server.c` at wine-11.19 and 9f3f6447844a | curl + grep | `if (!mkdir( "dosdevices", 0777 ))` … `symlink( "/", "dosdevices/z:" );` |
| min-04 | **Shell folders:** in the runtime's shell32, shell-folder links are made only for folders that do not exist yet. Their default targets are `$HOME/Documents`, `$HOME/Downloads`, `$HOME/Movies` and so on. | `dlls/shell32/shellpath.c`@9f3f644 lines ~2875-2898, 3080-3094 | curl + sed | `if (PathFileExistsW(szBuildPath)) goto end;` |
| min-05 | **winemenubuilder writes outside the prefix:** it writes under `WINEHOMEDIR/.config/menus` and `WINEHOMEDIR/.local/share` unless `WINE_HOST_XDG_CONFIG_HOME` or `WINE_HOST_XDG_DATA_HOME` is set. ntdll imports host `XDG_*` variables with a `WINE_HOST_` prefix. | `programs/winemenubuilder/winemenubuilder.c` 2852-2864; `dlls/ntdll/unix/env.c` 333-341, 900 (9f3f644) | curl + grep | `heap_wprintf( L"%s/.local/share", _wgetenv(L"WINEHOMEDIR") )` |
| min-06 | **Removable volumes:** the runtime's mount manager adds a DOS drive for any removable volume that appears while it runs. | `dlls/mountmgr.sys/diskarb.c`@9f3f644 l.182 | curl + sed | `if (removable) queue_device_op( ADD_DOS_DEVICE, …` |
| min-07 | **ditto:** `ditto` keeps quarantine by default, and `--noqtn` turns that off. | `man ditto` (27.3) | man | "--noqtn  Do not preserve quarantine information." |
| min-08 | **Which tools need the CLT:**<br>- Not shims (no libxcselect): `textutil`, `sips`, `iconutil`, `jq`, `log`, `getconf`, `open` and `arch` in /usr/bin, plus `/usr/sbin/softwareupdate` and `/usr/sbin/dseditgroup`.<br>- Real tool that links libxcselect: `/usr/bin/vmmap`. It still printed its usage with `DEVELOPER_DIR=/nonexistent`.<br>- Shims: `python3`, `git`, `make`, `nm`, `otool`, `strings` and `xcrun`. With that variable, `python3` fails. | this Mac | `grep -a -c libxcselect`; `otool -L`; runs with `DEVELOPER_DIR=/nonexistent` | "xcrun: error: missing DEVELOPER_DIR path: /nonexistent" |
| min-09 | **Detaching images:** `diskutil image` has attach, info, create, resize and chpass, but no detach. man hdiutil maps detach to `diskutil eject`. | `diskutil image`; `man hdiutil` | ran | "detach  diskutil eject" |
| min-10 | **Inno Setup options:** `/VERYSILENT`, `/SUPPRESSMSGBOXES`, `/NORESTART`, `/SP-`, `/DIR="x:\dirname"` (fully qualified) and `/LOG="filename"`.<br>**Exit codes:** 0 = success, 1 = init failed, 2 = cancelled, 3 and 4 = fatal. | jrsoftware.org/ishelp topic_setupcmdline.htm, topic_setupexitcodes.htm | curl + text extract | "/DIR=" x:\ dirname " … A fully qualified pathname must be specified." |
| min-11 | **NSIS:** `/S` runs silently. `/D=` must be the last argument and must not be quoted. | nsis.sourceforge.io/Docs/Chapter3.html | curl | "must not contain any quotes, even if the path contains spaces. Only absolute paths are supported." |
| min-12 | **msiexec:** `/i` is a normal install, `/qn` shows no UI, and `/passive` and `/norestart` exist. `/l…` sets logging. | learn.microsoft.com …/windows-commands/msiexec | curl | "/qn Specifies there's no UI during the installation process." |
| min-13 | **VC++ redistributable:** accepts `/install /quiet /norestart` and `/log file`. Microsoft's download links are floating permalinks such as `https://aka.ms/vc14/vc_redist.x64.exe`, so they cannot be pinned by hash. | learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files; …/latest-supported-vc-redist | curl | "Use /quiet for fully unattended installations." / "Permalink for latest supported x64 version" |
| min-14 | **Python 3.9 is end-of-life:** the CLT's 3.9.6 is older than the last upstream security release, 3.9.25. | peps.python.org/pep-0596 | curl | "As of 2025-10-31, 3.9 has reached the end-of-life phase of its release cycle." |
| min-15 | **Inno marker:** innoextract recognises Inno installers by a loader magic `0x6f6e6e49` ("Inno") or an installer resource, plus "Inno Setup Setup Data (…)" version strings. | github.com/dscharrer/innoextract `src/loader/offsets.cpp`, `src/setup/version.cpp` | curl + grep | `SetupLoaderHeaderMagic = 0x6f6e6e49; // "Inno"` |
| min-16 | **NSIS marker:** the cached `SteamSetup.exe` contains `NullsoftInst` once and "Nullsoft Install System v3.0", and has no Inno marker. Usable as a pattern source for synthetic fixtures; Valve's binary itself is never committed. | `.spike/dl/steamsetup/SteamSetup.exe` | `grep -a -c` | `NullsoftInst` = 1 |
| min-17 | **.gitignore trap:** the repo's `.gitignore` is GitHub's Python template. It ignores `build/`, `lib/`, `lib64/`, `*.so`, `*.manifest`, `*.spec`, `env/` and `.env`, so a `lib/` source folder or a tracked `.spec` would be silently ignored. | `.gitignore` (lines 7-33, 153-157) | grep | `lib/` |
| min-18 | **Runtime layout:** the 4.8.3 runtime has `lib/wine/i386-windows` (829 files) and `x86_64-windows` (752), so 32-bit games can run on the base tree. DXVK and DXMT have `x32` and `x64` folders. Extracted size is about 1.3 GB. | `.spike/rt/winecx-gptk-4.8.3` | `ls`, `du -sh` | `i386-windows x86_64-unix x86_64-windows` |
| min-19 | **Licence file:** `LICENSE` is currently the Unlicense. The user's default is MIT (PROGRESS decision). | `LICENSE` | head | "This is free and unencumbered software released into the public domain." |
| min-20 | **bsdtar path safety:** by default bsdtar strips a leading `/` and refuses `..` entries and paths redirected through symlinks. | `man bsdtar` (`-P`) | man | "tar will refuse to extract archive entries whose pathnames contain .. or whose target directory would be altered by a symlink" |
| min-21 | **llvm-mingw 20261104:** the asset `llvm-mingw-20261104-ucrt-macos-universal.tar.xz` is 125261696 B, `sha256:66cbd517…f6bf3c` (same digest as devtools-16), at `https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/…`. | api.github.com repos/mstorsjo/llvm-mingw/releases/tags/20261104 | `gh api` | `llvm-mingw-20261104-ucrt-macos-universal.tar.xz 125261696` |

### 0.3 Moving-parts inventory (what a user's Mac ends up with)

| Part | Kind | Needed | Pinned how | Removed by `uninstall` |
|---|---|---|---|---|
| macOS base tools (curl, shasum, bsdtar, ditto, codesign, xattr, plutil, diskutil, hdiutil, textutil, osascript, jq, vmmap, log) | system | yes | n/a (checked by doctor) | n/a |
| Rosetta 2 | Apple component | yes (x86_64 Wine and D3DMetal) | n/a | no (system; printed how-to) |
| Command Line Tools (`python3` 3.9.6) | Apple component | yes (CLI) | minimum version check | no |
| Wine runtime `Libraries.tar.gz` | third-party binary | yes | sha256 + size in `data/pins.json` | yes |
| GPTK image | user's own Apple download | for D3DMetal only | build ID + Apple signature + file hashes | the imported copy, yes |
| llvm-mingw | third-party toolchain | at setup only (helpers) | sha256 | deleted right after the build |
| SteamDB rules, AWACY games.json, DIE-derived rules | vendored MIT data | yes (inspection) | upstream commit + sha256 | n/a (in repo) |
| Homebrew + osslsigncode | optional | no | Homebrew.pkg digest + signature | not by gameport |
| winetricks, cabextract, innoextract, Gcenx casks, taps | not used | no | none | none |

---

## 1. Runtime choice

C1 runs unmodified GPTK 4 D3DMetal on macOS 27. C2 installs unattended apart from user-only steps. C3 is
licence-clean. C4 takes the example game to its main menu and renders the D3D11 and D3D12 test programs. C5 is
maintained and pinnable. C6 is free. "Steam" is the optional ability to start the current Windows client.

Legend: **PASS** means evidence today, **PART** means partly shown, **UNV** means not verified, **FAIL** means
evidence against.

### 1.1 Every candidate in the runtimes topic

| # | Candidate | C1 GPTK 4 | C2 unattended | C3 licence | C4 game + tests | C5 pinnable | C6 free | Steam | Role |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **frankea/winecx-gptk runtime-v4.8.3** (byte-identical mirror at frankea/Whisky v4.8.3) | **PASS**: D3D11 FL 11_1 and D3D12 FL 12_1 on D3DMetal, vmmap shows D3DMetal.framework [rt-43]; ntdll exports the dispatcher and winemac exports `_macdrv_functions` [rt-14, gptk-46] | **PASS**: curl, sha256, tar; no installer and no admin [rt rec 3]; curl downloads are not quarantined [rt-49] | **PASS** with a notice duty: fetched from upstream, never re-hosted. The archive ships no licence texts [rt-50] and its scripts are unlicensed [rt-17], so no code is copied. LGPL sources: dappermint/winecx@9f3f644 and crossover-sources-26.3.0 [rt-14, rt-31] | **PART**: both test programs pass [rt-43]. The game renders on D3DMetal ("Renderer: AMD Compatibility Mode") [perf-29], both boot videos decode to the end and its window is up at t+75 s [unity-41, unity-42]. The **main menu has not been seen** (no Screen Recording) [unity-42] | **PASS** with risk: GitHub digest plus `.sha256` asset [rt-13]; the CI log prints the hash [rt-15]. No attestation [rt-15], release not immutable [min-01], one maintainer chain, nixpkgs 25.05 closed [rt-16] | **PASS** | **PART**: the maintainers report Steam installed, signed in and used [rt-19, stores-22]; the P2P assert is fixed only in a beta [stores-23]; #403 is open [rt-35]. The main session's Steam spike result is pending | **Primary** |
| 2 | dappermint/winecx-gptk runtime-v4.8.1 | **UNV**: same lineage, deployment target 26.0 [rt-18, rt-51] | **PASS**: same packaging [min-02] | as #1 | **UNV** | **PART**: 15 releases since 2026-08-13 [rt-18], digest + `.sha256` [min-02], not immutable | **PASS** | **UNV** | **D3DMetal fallback** after A2/B5 |
| 3 | frankea/Whisky v4.8.4-beta.1 (prerelease engine) | **UNV** | **PASS** | as #1 | **UNV** | **PART**: prerelease, "Not installed automatically." [rt-18] | **PASS** | fixes the P2P assert; Steam networking untested [stores-23] | Opt-in pin for Steam testing only |
| 4 | frankea/winecx-gptk runtime-v4.6.4 | **UNV** | **PASS** | as #1 | **UNV** | superseded [min-01] | **PASS** | Store/popups black without D3DMetal on 4.6.4-beta.1 [stores-22] | None |
| 5 | CrossOver 26.3.0, stock | **FAIL** as shipped: D3DMetal 3.0 [rt-27, gptk-21] | **PART**: zip plus GUI licence or trial; the CLI works [rt-28] | **PASS** if left unmodified | **UNV**: H.264/AAC go only through vtdec/atdec [unity-23, unity-56] | **PASS**: versioned zip + sha256 [rt-27]; Sparkle auto-updates | **FAIL**: paid, 14-day trial [rt-25] | CodeWeavers Steam CrossTie [stores-24, stores-43] | Later-phase optional backend for owners (D3DMetal 3.0) |
| 6 | CrossOver 26.3.0 private copy with GPTK 4 swapped in | **UNV**: the hooks exist [rt-10, gptk-18]; Apple's recipe drops atidxx64 [rt-47] | **PART** | **FAIL** risk: edits a sealed, auto-updating app [rt-29] | **UNV** | **PART** | **FAIL** | **UNV** | Not offered |
| 7 | Procyon (patches CrossOver) | **UNV** | **PART** | **FAIL**: "will patch your copy of crossover" [rt-29] | **UNV** | **PART** | **FAIL** | **UNV** | Not used |
| 8 | CrossOver Preview ARM64 | **FAIL**: D3DMetal is x86_64-only [rt-41]; inference [rt-48] | n/a | n/a | n/a | n/a | **FAIL** | n/a | Not used |
| 9 | Soju engine-v1.10 | **UNV**: CX 26.3 sources; binary not inspected [rt-30] | **PART**: needs `DYLD_FALLBACK_LIBRARY_PATH` plus Whisky v3.1.1 dylibs [rt-30]; `DYLD_*` is stripped through platform binaries [rt rec 5] | **PASS** (GPL scripts) | **FAIL** likely: "the Apple GPTK engine has no GStreamer support yet" [rt-30], which means black boot videos [unity-01] | **PART**: digest only | **PASS** | separate upstream Wine + webhelper wrapper [rt-30] | Not used (more parts) |
| 10 | Sikarugir WS12WineSikarugir11.0_1 | **UNV**: hooks present [rt-32] | **PART** | **FAIL** risk: engine source unpublished (its wine repo is plain upstream 11.22) [rt-32] | **FAIL** likely: no GStreamer, MoltenVK or freetype [rt-32] | **PART** | **PASS** | **UNV** | Not used |
| 11 | Gcenx game-porting-toolkit 3.0-3 (cask) | **FAIL**: Wine 7.7 lacks `__wine_unix_call_dispatcher` [rt-03, rt-38, gptk-18, gptk-19] | **PART**: cask, quarantine propagated [plat-02] | **FAIL**: bundles Apple's D3DMetal 3.0 re-signed ad hoc [rt-02, rt-04, gptk-17, gptk-32] | **FAIL** | stale for GPTK 4 [rt-01] | **PASS** | GPTK Wine crashes current Steam [rt-34] | Not used |
| 12 | apple/homebrew-apple game-porting-toolkit 1.1 | **FAIL**: Wine 7.7 [rt-05] | **FAIL**: needs openssl@1.1, now gone [rt-05] | **PASS** | **FAIL** | frozen 2023 [rt-05] | **PASS** | **FAIL** | Not used |
| 13 | Gcenx/winecx, `wine-crossover` cask | **FAIL**: repo 404, cask deleted [rt-07] | n/a | n/a | n/a | **FAIL** | **PASS** | n/a | Not used |
| 14 | homebrew/cask wine-stable, wine@devel, wine@staging | **FAIL**: upstream lacks the hooks [rt-10, rt-44] | **FAIL**: disabled, cannot be forced [rt-08, plat-04] | **PASS** | **FAIL** | **FAIL** | **PASS** | **UNV** | Not used |
| 15 | Gcenx/macOS_Wine_builds 11.21 (and the Gcenx tap casks) | **FAIL**: no `macdrv_functions`; D3DMetal dies on upstream Wine 11 [rt-10, rt-12, rt-44, rt-45] | **PASS** (tarball, sha256 [rt-09]) | **PASS** | DXVK/vkd3d only | **PASS** | **PASS** | DXVK route works for opensky [rt-34] | Not needed: #1 already bundles DXVK and vkd3d |
| 16 | WineHQ macOS pool | **FAIL**: newest packages 5.0 and 5.7 [rt-08] | **PART** | **PASS** | **FAIL** | **FAIL** | **PASS** | **FAIL** | Not used |
| 17 | Mythic engine | **FAIL**: targets GPTK 3.0.0 [rt-33] | **PART** | **PASS** | **UNV** | **FAIL**: archived engine, plain http feed [rt-33] | **PASS** | **UNV** | Not used |
| 18 | easyrider `patch_gptk.py` over Wine 7.7 | **FAIL**: modifies Apple's DLLs, and also unrelated code [rt-42] | **PART** | **FAIL**: §2D, no modification [gptk-32] | **UNV** | **PART** | **PASS** | **UNV** | Not used |
| 19 | Self-build from crossover-sources-26.3.0 | **UNV**: which CrossOver change makes D3DMetal unwinding work is unknown [rt-45] | **FAIL** for users: a long build; the frankea harness is unlicensed [rt-17] | **PASS** | **UNV** | **PASS** (tarball sha256 [rt-31]) | **PASS** | **UNV** | Documented last resort |

Highball (gptk-04, gptk-51) is not a runtime. It is listed only because it re-hosts `d3dmetal-4.0b3`, which
fails C3 for this project.

### 1.2 Verdict

- **No candidate meets every criterion with evidence today.** #1 is the only one with evidence for C1, C2,
  C3, C5 and C6. Its C4 is missing one observation: the main menu on screen. Spike step B8 closes that. Its C5
  carries three risks: one maintainer chain, releases that are not immutable (min-01), and inputs from a
  closed nixpkgs channel (rt-16).
- **Primary: #1**, pinned to `sha256:08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`.
  The download URL is the frankea/winecx-gptk release asset, with the frankea/Whisky v4.8.3 asset as a mirror.
  Both are byte-identical (rt-13).
- **D3DMetal fallback: #2** (dappermint 4.8.1). It is a pins.json row with `"default": false`. It is promoted
  only after A2 (static gates) and B5 (test programs on D3DMetal) pass. It shares #1's maintainer chain, so it
  protects against a bad build or a deleted mirror, not against the project stopping.
- **Degraded fallback:** #1 without GPTK. That is its bundled DXVK for D3D10/11 and Wine's vkd3d for D3D12.
  Both were measured on this Mac [spike: smoke tests]. It needs no extra download.
- **Optional owned backend:** CrossOver, stock, in a later phase. It would be an adapter that calls
  `wine --bottle` and `cxbottle` with `CX_BOTTLE_PATH` inside the root, and never writes into the app
  (rt-28, rt-46, rt rec 6). It brings D3DMetal 3.0 only.
- **If the lineage stops:** document a rebuild from crossover-sources-26.3.0 (#19) as a maintainer task, and
  keep the degraded fallback working.

---

## 2. Implementation language and structure

### 2.1 Options compared

| Criterion | (i) bash 3.2 stage-0 + Python 3.9 stdlib CLI | (ii) all shell (bash 3.2) |
|---|---|---|
| Runs on a fresh Mac | **Stage-0:** yes, base tools only [plat-30].<br>**Python:** needs the CLT, because `/usr/bin/python3` is a shim that opens an install prompt [plat-13, min-08]. Stage-0 installs the CLT first. | Yes for everything except the parts that need CLT tools anyway: `otool`, `nm` and `strings` are shims [plat-44, min-08] |
| PE, Mach-O and DMG parsing (inspection, GPTK checks) | **PE:** a ~60-line struct reader already read the test exes [compat-39].<br>**DMG:** the UDIF `koly` trailer plist reads with plistlib [gptk-47]. | `od`/`dd` arithmetic or CLT tools; fragile and slow |
| Rule engine (SteamDB's 401 regexes) | `re`: all 401 compile after 3 mechanical substitutions [compat-48] | POSIX ERE has no `(?:…)`; every rule would need rewriting |
| Quoting safety for game paths | argv lists and `subprocess` without a shell; `shlex` for pasted paths | Every expansion must be quoted; Finder escapes have to be undone by hand |
| Tests with stubbed system commands | `unittest` + `unittest.mock` (stdlib); one host seam | bats (a new dependency) or homemade PATH shims |
| Lint and format | ruff 0.17.5 with `target-version = "py39"` [devtools-08, devtools-11]; bash 3.2 rules still apply to the small shell parts | **shellcheck:** has no bash-3.2 mode [devtools-37].<br>**bash 3.2:** silently mis-runs `{1..5..2}` and `$EPOCHSECONDS` [devtools-46]. |
| On CI runners | `/usr/bin/python3` 3.9.6 on macos-15, macos-26 and xcode-27 [devtools-22, devtools-23, devtools-25] | bash 3.2 on every macOS image [devtools-24] |
| Long-term risk | CLT Python 3.9.6 is EOL upstream [min-14]. Code stays valid on 3.9 and later. | none for bash 3.2, but large shell code is hard to maintain |

### 2.2 Choice: (i)

The bootstrap is about 150 lines of bash 3.2 that only check the host and get Rosetta 2 and the CLT. Everything
else runs in Python, called as `/usr/bin/python3 -I` (isolated: ignores `PYTHON*` variables and the user's
site-packages). The rules:
- stdlib only, with no `pip`, venv or vendored wheels;
- no `match` statements and no runtime `X | None` annotations. CLT 3.9.6 raises TypeError on the latter
  [claudecode-49], so use `from __future__ import annotations`;
- extraction uses `/usr/bin/tar` (bsdtar, with safe defaults [min-20]), because 3.9's tarfile lacks extraction
  filters (inference: the filter API arrived after 3.9.6);
- downloads use curl, because LibreSSL 2.8.3 in CLT Python has no TLS 1.3 [devtools-38].

Shell stays only where it must:
- `bootstrap`;
- `bin/gameport`, an 8-line shim;
- the launcher's `launch` script;
- `tools/*.sh`.

All shell files use `#!/bin/bash`, pass `shellcheck -s bash` and `/bin/bash -n`, and pass a grep denylist for
bash 4 constructs [devtools rec 4]. shfmt takes all options as flags and none from EditorConfig [devtools-40].

### 2.3 Repository layout

```
bootstrap                    bash 3.2 stage-0: host, admin, Rosetta, CLT; then exec bin/gameport setup
bin/gameport                 shim: checks the selected developer dir has python3, then exec /usr/bin/python3 -I src/gameport_main.py
src/gameport_main.py         puts src/ on sys.path (needed under -I), calls gameport.cli.main
src/gameport/                stdlib-only package (named src/, not lib/: the Python .gitignore ignores lib/, min-17)
  cli.py          argparse tree, JSON envelope, interactive/non-interactive switch
  exitcodes.py    the single exit-code table (docs are generated from it)
  host.py         THE seam: every subprocess, every write, the write guard, dry-run recording
  paths.py        user path normalization (Finder drag, quotes, ~, file://)
  pins.py         data/pins.json, download + sha256 verification, cache
  root.py         state root, lock, config, manifest, journal
  system.py       macOS, Rosetta, CLT, admin and TCC checks (setup and doctor)
  runtime.py      install, verify, base tree, assembled trees
  dmg.py          UDIF koly trailer + SLA extraction (pure)
  pe.py           PE reader: headers, sections, imports, delay imports, exports, CLR, version resource (pure)
  macho.py        thin Mach-O header and arch reader (pure)
  gptk.py         discovery, licence, mount, verify, copy, builds, switch and rollback
  rules.py        loads data/rules/*, SteamDB rules.ini with the 3 substitutions (pure)
  inspect.py      folder and installer inspection, verdicts (pure apart from reads)
  bottle.py       create, isolate, check, tree pointer
  installer.py    installer detection + silent strategies + main-exe search after install
  settings.py     settings schema -> env, registry and overrides (pure)
  recipe.py       recipe schema, validation, privacy lint (pure)
  launch.py       hermetic env, process supervision, per-launch logs
  launcher.py     .app bundle writer
  diagnose.py     log collection + signature matching (data-driven)
  steam.py        store route (Steam)
  selftest.py     test programs + D3DMetal proof
  helpers.py      llvm-mingw fetch, build testprogs/, prune
  doctor.py
data/
  pins.json                  runtimes, toolchain, dev tools, Steam installer allowlist
  gptk-builds.json           known GPTK builds: version fields + sha256 of every file (no Apple bytes)
  settings-schema.json  recipe-schema.json  signatures.json  engines.json
  rules/steamdb-rules.ini    vendored, MIT, pinned commit
  rules/awacy-games.json     vendored, MIT, pinned commit
  rules/protectors.json      ported from Detect It Easy heuristics (MIT)
  rules/markers.json         our installer, store, redistributable and override-risk tables
launcher/launch              the one generic launcher script (copied into every bundle)
testprogs/                   existing C sources (d3d11_smoke, d3d12_smoke, mf_smoke, winlist, common)
tests/unit/  tests/fixtures/  tests/hw/
tools/verify  tools/lint.sh  tools/check_docs.py  tools/check_skills.py  tools/scan_repo.py
tools/fetch-dev-tools.sh  tools/build-testprogs.sh  tools/pin-runtime.py  tools/record-gptk-build.py
.claude/skills/gameport-{setup,port,troubleshoot,tune,update}/SKILL.md (+ references/)
.claude/settings.json        deny rules only
.github/workflows/verify.yml Tier A (kept for when the repo gets a remote; local git only for now)
Makefile                     verify, verify-hw, lint, test: one line each, calling tools/verify
README.md  CLAUDE.md  THIRD_PARTY.md  LICENSE (MIT, replacing the Unlicense, min-19)  .gitignore (project-specific, replacing the Python template, min-17)
```

### 2.4 Module rules

- **One choke point.** `host.py` is the only module that may spawn a process or write the filesystem. Pure
  modules (dmg, pe, macho, rules, inspect's scoring, settings, recipe) take bytes or dicts and return dicts, so
  they unit-test without a Mac.
- **Write guard.** Every write, move, delete, chmod and xattr goes through `host.write_guard(path)`. It
  resolves the real path and allows only:
  - the tool root;
  - the configured launcher directory;
  - the outside-root paths already recorded in the manifest, such as D3DMetal shader caches.

  Anything else raises, and the CLI exits 25 for a source folder and 1 otherwise. That single check enforces
  "never write to the source game folder" and "never touch other prefixes, bottles, Steam libraries or shell
  profiles".
- **Size budget.** No module over about 400 lines. Each command handler stays under 60 lines and calls module
  functions.
- **Errors.** Errors are values `GameportError(code, message, next_step)`. Only `cli.py` maps them to exit codes.

---

## 3. Components: source, pin, verification

### 3.1 Required

| Component | Install source (exact) | Pin | Verification | Facts |
|---|---|---|---|---|
| Rosetta 2 | `sudo softwareupdate --install-rosetta --agree-to-license`, only after the user agrees | n/a | `arch -x86_64 /usr/bin/true` exits 0; receipt `com.apple.pkg.RosettaUpdateAuto` | plat-16, plat-17, plat-18 |
| Command Line Tools | `xcode-select --install` (Apple's dialog, with its own licence panel), then poll | Python ≥ 3.9 | `xcode-select -p` succeeds and `$dev/usr/bin/python3` exists; `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables` | plat-13, plat-14, plat rec 4, devtools-38 |
| Wine runtime | `https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz`, mirror `https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz` | sha256 `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`, size 479015992 | **Archive:**<br>- hash equals the pin;<br>- the pin equals the GitHub digest and the `.sha256` asset (pin time).<br>**Tree after extraction:**<br>- a per-file sha256 list is recorded;<br>- no `com.apple.quarantine` anywhere;<br>- read-only permissions. | rt-13, rt-15, rt-49, min-01 |
| Inside the runtime (no separate download) | DXVK 1.10.3 macOS repack, DXMT 0.80, MoltenVK 1.4.2, GStreamer 1.26.3 (231 plugins), FFmpeg 7.1.1, wine-mono, wine-gecko | covered by the runtime pin | **Media check:** `lib/gstreamer-1.0` has `libgstisomp4`, an H.264 decoder (`libgstapplemedia`, `libgstlibav` or `libgstopenh264`) and an AAC decoder. | rt-16, unity-20, unity-39, unity rec 1 |
| GPTK libraries | The user's own `Evaluation_environment_for_Windows_games_*.dmg`, or the mounted volume, or a folder holding `redist/lib`. The tool cannot fetch Apple's DMG (302 to sign-in) | GPTK build ID = `CFBundleShortVersionString`-`SourceVersion`-`BuildVersion` | See §6 | gptk-02, gptk-05, gptk-22, gptk-23, gptk-25 |
| llvm-mingw (setup only) | `https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz` | sha256 `66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c` | sha256; the build must pass `-Wall -Wextra -Werror`. Move to 20261117 (`98d340bb…46aa`) after A6 | devtools-12, devtools-16, min-21, devtools rec 2 |
| Vendored data | SteamDB `rules.ini` @`243cf74192`; AWACY `games.json` @`6c26305efc`; DIE heuristics ported from @`987f00d813` | commit + sha256 in `THIRD_PARTY.md` | A unit test compiles all 401 SteamDB rules under `/usr/bin/python3` | compat-01, compat-10, compat-48, compat-56, compat rec 1 |

### 3.2 Optional

| Component | When | Source | Pin / verification | Facts |
|---|---|---|---|---|
| Fallback runtime | `gameport runtime install winecx-gptk-4.8.1` | `https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz` | sha256 `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`, 458712088 B | min-02, rt-18 |
| Steam installer | `gameport store steam install` | `https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe` (akamai and cloudflare as fallbacks) | sha256 allowlist, seeded with `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb` | stores-01, stores-02 |
| Homebrew | `setup --with-homebrew` only | `Homebrew.pkg` 7.0.14 release asset | **Package checks:**<br>- the release digest matches;<br>- `pkgutil --check-signature` shows Developer ID Installer, team 927JGANW46;<br>- `spctl -a -t install` exits 0.<br>**Install:** `sudo installer -pkg … -target /`. | plat-12, plat-44, plat rec 2 |
| osslsigncode | Authenticode check of Steam's installer or `nvngx-on-metalfx.dll` | `brew install osslsigncode` (2.16, bottle only for macOS 27) with `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1` | `-CAfile` and `-TSA-CAfile` set to `code_signing_ca.pem`@`6631a5f1…` (sha256 `51fdd262ac181824c46dd94a2d5fb252e557973fef83fb971019aa090ff7d4f6`); choose a CRL policy explicitly | devtools-27, devtools-50, stores-46, stores-47, plat-54 |
| Dev and CI tools | `tools/fetch-dev-tools.sh` into `.tools/` | shellcheck v0.11.0 `darwin.aarch64.tar.xz`, shfmt v3.14.1 `darwin_arm64`, ruff 0.17.5 `aarch64-apple-darwin.tar.gz` | sha256 `56affdd8…0a79`, `b7c872db…47e5`, `4ffadabe…5829`; `shasum -a 256 -c` | devtools-02, devtools-06, devtools-08 |

### 3.3 Deliberately not used

| Not used | Why |
|---|---|
| Homebrew casks for Wine | **Official casks:** disabled, cannot be forced [rt-08, plat-04].<br>**Casks generally:** every download is quarantined and the quarantine spreads to all files [plat-02].<br>**Third-party taps:** need trust [plat-06], cannot be pinned by checkout [plat-08], and their Ruby hooks are deprecated [plat-42]. |
| winetricks verbs | Adds a script plus cabextract and p7zip [plat-09]. `mf` pulls Microsoft Windows 7 binaries [unity-33, unity rec 6]. Microsoft's VC++ links float [min-13]. |
| innoextract | Lags Inno Setup 6.3+, and GOG multi-part installers may be encrypted [compat-52, compat rec 9]. |
| DXMT backend (v1) | One more test path, and it mishandles Unity's shared video textures [unity-18, unity-47]. Deferred, not removed: it is already in the runtime. |
| Wine-side helpers from Whisky or winecx-gptk | GPL-3.0 or unlicensed: cite facts only and copy no code [rt-17, compat-49]. |

### 3.4 Pins and updates

`data/pins.json` (excerpt):

```json
{
  "schema": 1,
  "runtimes": [
    {
      "id": "winecx-gptk-4.8.3",
      "default": true,
      "kind": "winecx-tarball",
      "wine_version": "11.19",
      "release": "frankea/winecx-gptk@runtime-v4.8.3",
      "urls": [
        "https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz",
        "https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz"
      ],
      "size": 479015992,
      "sha256": "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818",
      "layout": {"root": "Libraries", "wine": "Libraries/Wine", "dxvk": "Libraries/DXVK"},
      "gates": {"ntdll_exports_wine_unix_call_dispatcher": true,
                "winemac_exports_macdrv_functions": true,
                "plist_gptkCapable": true},
      "lgpl_sources": ["https://github.com/dappermint/winecx/tree/9f3f6447844a",
                       "https://media.codeweavers.com/pub/crossover/source/crossover-sources-26.3.0.tar.gz"],
      "verified": [{"date": "2026-11-18", "macos": "27.3 (26C5035r)", "hw": "Apple M6",
                    "gptk": "4.0b3-33039000000000-1", "d3d11": "pass", "d3d12": "pass",
                    "example_game": "renders; main menu not yet observed"}]
    }
  ]
}
```

Maintainer flow when a new Wine runtime ships (`tools/pin-runtime.py <owner/repo> <tag>`):
1. Read the release with `gh api` and download it into a new empty folder.
2. Check the archive's sha256 against both the GitHub digest and the `.sha256` asset.
3. List and extract only `ntdll.dll`, `ntdll.so` and `winemac.so`. Check the gates:
   - the PE export table has `__wine_unix_call_dispatcher` (rt-38, gptk rec 6);
   - `nm -gU` shows `_macdrv_functions` (CLT tools are fine for maintainers).
4. Append a pin with `"default": false`.
5. Run `make verify-hw RUNTIME=<id>`. Record the results under `verified`, then flip `default`.

Users keep every installed runtime side by side and switch per bottle (§6.6). A pin bump never changes an
existing bottle.

Maintainer flow when Apple ships a new GPTK build: run `tools/record-gptk-build.py <volume>` on your own image.
It appends the version fields and every file's sha256 to `data/gptk-builds.json`. No Apple bytes enter the repo
(gptk rec 4, gptk rec 9). Then run Tier B against that build.

---

## 4. State layout, manifest and uninstall

### 4.1 Root

Default root: `~/Library/Application Support/gameport`. Override it with `--root DIR` or `GAMEPORT_ROOT`, in that
order. Wine copes with spaces in the path; CrossOver uses the same parent folder [rt-28], and spike A7 tests it.
The root must be on a local volume. APFS gives free clones (spike: `cp -c -R` took 0 s); other file systems
fall back to full copies.

```
<root>/
  config.json                    defaults: runtime, gptk build, launcher dir, state schema version
  manifest.json                  install manifest (4.2)
  journal.jsonl                  append-only change log: switch, rollback, tune, file moves
  .lock                          flock for mutating commands
  bin/gameport                   2-line script: exec '<checkout>/bin/gameport' "$@" (launchers call this)
  cache/downloads/<sha256>       content-addressed archives (kept for reinstall and offline rollback)
  runtimes/<rt>/base/            extracted runtime, read-only, no quarantine
  runtimes/<rt>/base.files.json  per-file sha256 list made at extraction
  runtimes/<rt>/trees/<build>/   assembled tree: APFS clone of base + Apple redist/lib overlay
  gptk/<build>/redist/lib/       verified copy of Apple's files, read-only
  gptk/<build>/docs/             License.rtf, Acknowledgements.rtf, Read Me.rtf (notices travel with the copy, gptk-31)
  gptk/<build>/import.json       image sha256 and where-from, signatures, file hashes, D3DM_* names, licence record
  helpers/<id>/gp-*.exe          built from testprogs/ (id = toolchain sha256 + source tree sha256)
  var/xdg/{cache,config,data}/   XDG_* for every Wine process (min-05, unity-35)
  var/gstreamer/registry-<tree>.x86_64.bin   GST_REGISTRY_1_0 per tree
  bottles/<id>/bottle.json       runtime, tree, sync mode, isolation state, game binding (local only)
  bottles/<id>/prefix/           WINEPREFIX
  bottles/<id>/disabled/         files moved out of the game copy by `tune files disable`, plus a hash manifest
  bottles/<id>/cache/            DXVK state cache and logs
  bottles/<id>/logs/<UTC>/       one folder per launch; logs/latest points at the newest
  recipes/<id>.json              portable recipe (no personal paths)
~/Applications/Gameport/<Name>.app            launchers (configurable; recorded in the manifest)
$(getconf DARWIN_USER_CACHE_DIR)/d3dm/<NAME>/ D3DMetal shader cache; cannot be moved (perf-32); recorded by observation
```

Outside the root, writes happen only to the launcher folder, the D3DMetal shader cache (written by D3DMetal
itself, gptk-39) and Rosetta's system AOT cache (unity-60). The latter two are noted in doctor and in the
README.

The D3DMetal cache folder name is not documented (perf open q9). So `launch` lists `d3dm/` entries that are
newer than the launch start and records them on the bottle's manifest entry. Cleanup then never guesses.

### 4.2 Manifest

```json
{
  "schema": 1,
  "root": "~/Library/Application Support/gameport",
  "tool": {"version": "0.1.0", "checkout": "~/src/gameport"},
  "entries": [
    {"id": "sys:rosetta", "kind": "system", "installed_by_gameport": true, "removable": false},
    {"id": "sys:clt", "kind": "system", "installed_by_gameport": false, "removable": false},
    {"id": "runtime:winecx-gptk-4.8.3", "kind": "runtime", "path": "runtimes/winecx-gptk-4.8.3",
     "source": {"url": "https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz",
                "sha256": "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818"}},
    {"id": "gptk:4.0b3-33039000000000-1", "kind": "gptk", "path": "gptk/4.0b3-33039000000000-1",
     "source": {"image_sha256": "afa311da371f5b6dd970b45378a3d3df567cc9e535818f56f9b3f9d4c9537c1d",
                "where_from_host": "download.developer.apple.com"},
     "license": {"sha256": "5abb2d05…18c8", "accepted_at": "2026-11-18T19:20:00Z", "how": "prompt"}},
    {"id": "tree:winecx-gptk-4.8.3+4.0b3-33039000000000-1", "kind": "tree",
     "path": "runtimes/winecx-gptk-4.8.3/trees/4.0b3-33039000000000-1"},
    {"id": "helpers:…", "kind": "helpers", "path": "helpers/…"},
    {"id": "bottle:desperados-iii-demo", "kind": "bottle", "path": "bottles/desperados-iii-demo",
     "outside_root": [
       {"kind": "launcher", "path": "~/Applications/Gameport/Desperados III Demo.app"},
       {"kind": "d3dm-cache", "path": "$DARWIN_USER_CACHE_DIR/d3dm/Desperados III"}]}
  ]
}
```

Paths under the home folder are stored with `~`. The manifest is local state. It is not a recipe and is never
shared.

### 4.3 Uninstall semantics

- `gameport uninstall [--dry-run] [--keep-bottles] [--yes]` removes exactly what the manifest lists, in this
  order:
  1. stop running wineservers, after a confirmation;
  2. remove launchers, but only bundles whose Info.plist `GameportRoot` equals this root;
  3. remove the recorded `d3dm` cache folders;
  4. remove the root.
- Bottles hold save games: the spike found saves under `drive_c/users/crossover/AppData/Local/…`. So every
  bottle needs a confirmation. A non-interactive run without `--yes` exits 18. `--keep-bottles` keeps
  `bottles/` and `recipes/`.
- Deletion never follows symlinks. That matters because an in-place bottle's `dosdevices/g:` points at the
  user's source folder. A unit test proves that uninstalling an in-place bottle leaves the source folder
  untouched.
- System components (Rosetta, CLT, Homebrew) are never removed. Uninstall prints Apple's or Homebrew's own
  removal steps and says which of them gameport installed.
- `./bootstrap --uninstall` calls `gameport uninstall` when the CLT Python exists. Otherwise it prints the root
  path and the launcher paths, read from `manifest.json` with `/usr/bin/jq`, so the user can remove them by hand.
- `game remove <id>` and `bottle delete <id>` follow the same rules for one bottle.

---

## 5. CLI

### 5.1 Command tree

```
gameport [--root DIR] [--json] [--non-interactive] [--yes] [--dry-run] [-v] <command>

  setup      [--runtime ID] [--gptk PATH|auto|none] [--accept-gptk-license] [--agree-rosetta-license]
             [--no-helpers] [--with-homebrew] [--require-gptk]
  doctor     [--require-gptk]
  uninstall  [--keep-bottles]
  runtime    list | install [ID] | verify [ID] | use ID [--bottle ID|--all] | rollback [--bottle ID] | remove ID
  gptk       find | import [PATH] [--accept-gptk-license] | list | verify [BUILD] | license [BUILD]
             | use BUILD|none [--bottle ID|--all] | rollback [--bottle ID] | remove BUILD
  inspect    PATH
  port       PATH [--copy|--in-place] [--name NAME] [--exe REL] [--recipe FILE] [--plan-only]
             [--accept-installer-eula] [--allow-foreign-prefix] [--allow-steam-library] [--no-launch] [--resume]
  game       list | show ID | launch ID [--diagnose] [--seconds N] | stop ID | remove ID
             | launcher ID [create [--dir DIR] | remove | verify] | recipe ID [export [--to FILE] | validate FILE]
  tune       ID show | set KEY=VALUE | unset KEY | undo | history
             | files disable GLOB | files restore [GLOB] | files list
             | deps list | deps add VERB [--file PATH] | deps remove VERB
  diagnose   ID [--last|--run] [--snapshot]
  store      steam install [--accept-installer-eula] | start | status | stop | remove
  selftest   [d3d11|d3d12|mf|all] [--backend d3dmetal|dxvk|builtin] [--bottle ID]
  helpers    build | verify
  help       exit-codes [--markdown]
```

- `tune set` takes exactly one `KEY=VALUE`. Two are a usage error. This enforces "one change at a time" in the
  tool, not only in the skill.
- `--yes` answers yes/no confirmations only. It never implies licence acceptance.

### 5.2 Behaviour shared by all commands

- **Output.** With `--json`, stdout carries one JSON object:
  `{"ok", "code", "name", "message", "next", "data"}`. Progress and diagnostics go to stderr [claudecode-40].
- **Prompts.** The CLI prompts only when stdin is a TTY and `--non-interactive` is absent. Otherwise, any
  needed answer becomes its own exit code (10–19) with the flag to add.
- **Dry runs.** `--dry-run` makes `host.py` record mutating actions instead of running them. It prints the
  plan and exits 0 if the plan is valid.
- **Idempotency.**
  - Every step checks state before acting: a runtime with a matching hash is skipped, and so is a tree whose
    file list already matches.
  - `port` stores its phase in `bottle.json` (created, imported, deps, configured, launched, done).
  - `port --resume` continues from the last completed phase when the source fingerprint is unchanged.
- **Locking.** Mutating commands take `<root>/.lock`. `launch` takes only a per-bottle lock.
- **Hermetic subprocess environment for Wine.** It is built from an allowlist (`HOME USER LOGNAME TMPDIR LANG
  LC_*`, `PATH=/usr/bin:/bin:/usr/sbin:/sbin`) plus gameport's own variables. That keeps a user's `DYLD_*`,
  `WINE*`, `GST_PLUGIN_PATH*`, `DXVK_*`, `MTL_*` and `ROSETTA_*` settings out [unity rec 1, perf-14].

### 5.3 Exit codes (complete; `help exit-codes --markdown` generates the README copy)

| Code | Name | Meaning (and next step) |
|---|---|---|
| 0 | OK | success, including a valid `--dry-run` |
| 1 | INTERNAL_ERROR | unexpected exception; the traceback goes to `<root>/logs/internal/` |
| 2 | USAGE | bad command line |
| **10** | NEEDS_ADMIN | an admin password is required (`sudo -n` printed "a password is required" [plat-33]). Run `./bootstrap` in Terminal |
| **11** | NEEDS_ROSETTA_LICENSE | Rosetta install needs Apple's licence agreement: answer the prompt or pass `--agree-rosetta-license` [plat-17] |
| **12** | NEEDS_CLT_DIALOG | finish Apple's Command Line Tools installer dialog, then rerun [plat-14] |
| **13** | NEEDS_GPTK_DOWNLOAD | no GPTK image found: download "evaluation environment for Windows games" at developer.apple.com/games/game-porting-toolkit/ (Apple Account sign-in) [gptk-01, gptk-02] |
| **14** | NEEDS_GPTK_LICENSE | GPTK licence not accepted: answer the prompt or pass `--accept-gptk-license` |
| **15** | NEEDS_PRIVACY_GRANT | macOS privacy control denied access (EPERM), for example to Downloads [plat-36]. Allow it in System Settings > Privacy & Security |
| **16** | NEEDS_GATEKEEPER_OK | Gatekeeper blocked a launch: use Open Anyway in Privacy & Security [plat-27] |
| **17** | NEEDS_STORE_SIGNIN | the store client is waiting at its sign-in window: the user signs in |
| **18** | NEEDS_CONFIRMATION | destructive or large action: answer the prompt or pass `--yes` |
| **19** | NEEDS_EULA | a silent install skips the vendor's licence page: answer the prompt or pass `--accept-installer-eula` |
| 20 | PATH_MISSING | no path given and prompting is impossible |
| 21 | PATH_NOT_FOUND | nothing exists at any reading of the input (all readings listed) |
| 22 | PATH_NOT_GAME | no Windows executable or supported installer at the path |
| 23 | PATH_NO_PERMISSION | POSIX permission denied (EACCES) |
| 24 | PATH_REFUSED | protected path: the tool root, `/`, the home folder itself, a system folder, another Wine prefix or bottle, or a Steam library without opt-in |
| 25 | SOURCE_WRITE_REFUSED | the action would write into the user's source folder (in-place mode) |
| 26 | EXE_AMBIGUOUS | several main-exe candidates: pass `--exe` |
| 27 | INPUT_UNSUPPORTED | for example an ARM64 or 16-bit PE, an encrypted multi-part installer, or an archive type |
| 28 | ANTICHEAT_BLOCKED | the verdict is "blocked"; no bottle was created |
| 29 | GPTK_AMBIGUOUS | several different GPTK images found: pass the path |
| 30 | HOST_UNSUPPORTED | not Apple silicon, or macOS older than 15 [gptk-28] |
| 31 | ROSETTA_MISSING | Rosetta absent and installing it was not requested |
| 32 | CLT_MISSING | Command Line Tools or python3 missing (min-08) |
| 33 | NOT_AN_ADMIN | the account is not in group admin [plat-34]: ask an administrator |
| 34 | DISK_FULL | not enough free space for the plan |
| 35 | ROOT_UNUSABLE | the root is not writable, is locked, or has a newer state schema |
| 36 | NETWORK_FAILED | download failed on every URL |
| 37 | CHECKSUM_MISMATCH | downloaded bytes do not match the pin |
| 38 | RUNTIME_MISSING | runtime not installed, or its tree fails verification |
| 39 | GPTK_MISSING | the action needs D3DMetal but no GPTK build is imported |
| 40 | GPTK_SIGNATURE_BAD | `codesign -R` (identifier + anchor apple) failed [gptk-22, gptk-23] |
| 41 | GPTK_CONTENT_BAD | layout, symlinks, version fields or copy integrity wrong |
| 42 | GATEKEEPER_REJECTED | spctl rejects a quarantined file the tool would use [plat-26, plat-28] |
| 43 | RUNTIME_GATE_FAILED | runtime lacks the D3DMetal hooks |
| 44 | DOWNLOAD_UNTRUSTED | installer hash not allowlisted, or signature check failed |
| 45 | QUARANTINE_REFUSED | quarantine removal requested on files that were not verified |
| 50 | WINEBOOT_FAILED | prefix creation failed |
| 51 | INSTALLER_FAILED | installer failed, timed out, or produced no new executable |
| 52 | GAME_EXITED | the game ended early; see `diagnose` |
| 53 | GAME_NO_WINDOW | no visible window before the deadline |
| 54 | RENDER_PROOF_FAILED | D3DMetal was expected but not proven (adapter identity + vmmap) |
| 55 | BOTTLE_BUSY | a wineserver for the bottle is still running |
| 56 | SYNC_MISMATCH | WINEMSYNC differs between server and client [perf-19] |
| 57 | STORE_PROBE_FAILED | the store client never reached a stable sign-in window |
| 58 | SELFTEST_FAILED | a test program failed |
| 59 | HELPERS_BUILD_FAILED | building `testprogs/` failed |
| 60 | NOT_FOUND | unknown game, bottle, runtime or GPTK ID |
| 61 | RECIPE_INVALID | schema or privacy lint failed |
| 62 | IN_USE | the version is still used by a bottle |
| 63 | ALREADY_EXISTS | ID conflict: use `--name` or `--resume` |
| 64 | NOTHING_TO_UNDO | the journal has no earlier state |
| 130 | INTERRUPTED | Ctrl-C |

`doctor` exits with the code of the first failing required check, in this order: host, admin (only if a root
step is pending), Rosetta, CLT, root, runtime, GPTK (only with `--require-gptk`), helpers, bottles, launchers.

### 5.4 Bootstrap (stage-0) flow

`./bootstrap [--dry-run] [--non-interactive] [--agree-rosetta-license] [--uninstall] [-- <setup options>]`
1. **Host:** `uname -m` must be `arm64` and `sw_vers -productVersion` at least 15.0 (otherwise exit 30). On 28
   or later, warn that Rosetta is games-only [plat-19].
2. **Admin:** only if step 3 or 4 has work to do, check `dseditgroup -o checkmember -m "$USER" admin`
   [plat-34] (exit 33). Then probe `sudo -n true`. Use one `sudo -v` in this terminal, because the sudo cache
   is per terminal [plat-52], or `SUDO_ASKPASS` with `sudo -A` [plat rec 9].
3. **Rosetta:** if `arch -x86_64 /usr/bin/true` fails:
   - interactive: show the licence notice, ask, then run `sudo softwareupdate --install-rosetta --agree-to-license`;
   - non-interactive: only with `--agree-rosetta-license` (otherwise exit 11).
   - Recheck after a major macOS upgrade, because Rosetta is not restored [plat-16].
4. **CLT:** if `xcode-select -p` fails or `$dev/usr/bin/python3` is missing:
   - interactive: run `xcode-select --install`, then poll every 10 s for up to 30 min;
   - non-interactive: exit 12.

   The headless `softwareupdate` marker route is not used: it is unverified on 27.3 [plat-15], and it would
   bypass Apple's licence panel.
5. `exec bin/gameport setup "$@"`. In `--dry-run`, stage-0 prints its own pending actions and passes
   `--dry-run` on.

Getting the repo onto a fresh Mac: `git clone` itself triggers the CLT prompt (`/usr/bin/git` is a shim
[plat-13]). A downloaded archive avoids that. The repo is local-only for now, so the README says "copy or clone
the checkout, then run `./bootstrap`". It never suggests `curl | bash`, which auto mode also blocks
[claudecode-23].

`gameport setup` (stage-1), idempotent:
1. init the root;
2. install the runtime (download to cache, sha256, bsdtar into a temp folder, layout and media checks, file
   list, chmod a-w, rename into place);
3. GPTK import (§6) if an image is given or found and the licence is accepted; otherwise a warning;
4. assembled tree;
5. helpers (§14.5);
6. `selftest mf` as a GStreamer and Rosetta warm-up, then `selftest d3d11 d3d12` with proof when GPTK is
   present;
7. doctor summary and exit code.

Without GPTK, setup exits 0 with a warning. With `--require-gptk` it exits 13.

---

## 6. GPTK import

### 6.1 Discovery

- **Given a path:** a `.dmg`, a mounted volume, or a folder that contains `redist/lib`.
- **Given nothing (or `--gptk auto`):** look only at the top level of `~/Downloads` for
  `Evaluation_environment_for_Windows_games_*.dmg` and `Game_Porting_Toolkit_*.dmg` [gptk-05]. Also look at
  already mounted `/Volumes/Evaluation environment for Windows games*`. gptk-06 confirms that volume name;
  the rest of that row is unverified.
  - The first read of `~/Downloads` may raise a Files & Folders prompt for the terminal app [plat-36]. EPERM
    becomes exit 15.
  - Several different builds: interactive, ask; non-interactive, exit 29.
- **Nested image (best effort):** if a mounted volume lacks `redist/lib` but holds an evaluation-environment
  `.dmg`, attach that too. Whisky's importer does the same [rt-22]. That a full toolkit image nests it is
  unverified for 4.0b3 [gptk-06].

### 6.2 Licence, before anything is copied

1. Read the SLA from the DMG's UDIF `koly` trailer plist (`'RTF ' 5002 "English SLA"`) without mounting
   [gptk-41, gptk-47]. When the input is a folder or volume, read `License.rtf` instead.
2. Convert it with `textutil -convert txt -stdout`. `textutil` is a base-OS binary [min-08].
3. Show it through `less`, then ask "Type accept to accept Apple's licence". A non-interactive run needs
   `--accept-gptk-license`, otherwise exit 14.
4. Record sha256, time and method (`prompt` or `flag`) in `import.json`. If a later image carries a licence
   with a different hash, ask again. The known text EA18380 hashes to `5abb2d05…18c8` [gptk-29].

hdiutil cannot be relied on to show the licence: the spike mounted the DMG without a prompt [plat-32], so the
tool shows it itself [gptk rec 2]. Claude never passes the flag (§13).

### 6.3 Mount

- Mount with `diskutil image attach --readOnly --nobrowse --mountPoint <root>/tmp/mnt-<n> <dmg> </dev/null`
  [plat-31, gptk rec 1].
- If that fails, fall back to `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint …`, which is
  deprecated but works [spike, plat-31].
- Detach with `diskutil eject <mountpoint>` [min-09].
- Whether `diskutil` prompts for the SLA is unknown [gptk open q1]; spike B2 checks it.

### 6.4 Verify on the volume, copy, verify the copy

1. **Apple signatures:**
   `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' external/D3DMetal.framework`,
   and the same with `com.apple.libd3dshared` for `external/libd3dshared.dylib` [gptk-22, gptk-23, rt rec 4].
   Exit 40 on failure. "Ends in Apple Root CA" is never accepted on its own, because Developer ID chains end
   there too [gptk-23].
2. **Fields:**
   - `CFBundleShortVersionString` starts with `4.` [gptk rec 3];
   - `version.plist` SourceVersion and BuildVersion become part of the build ID [gptk-25];
   - every Mach-O is x86_64, read with `macho.py` [gptk-26].
3. **Layout:**
   - the 7 PE DLLs (d3d10, d3d11, d3d12, d3d12core, dxgi, nvapi64, nvngx-on-metalfx) are present [gptk-12];
   - every `x86_64-unix/*.so` is a symlink to `../../external/libd3dshared.dylib` [gptk-13].

   Exit 41 otherwise.
4. **Known build:** compare all file hashes with `data/gptk-builds.json`.
   - **Known:** this pins the unsigned PE DLLs too; only `nvngx-on-metalfx.dll` carries Authenticode
     [gptk-24].
   - **Unknown:** import with a warning, record "PE hashes unrecognised", and note the `kMDItemWhereFroms` host
     (the user's file shows download.developer.apple.com [gptk-41, spike]).
5. **Copy:** `ditto --noqtn <vol>/redist/lib/ <root>/gptk/<build>/redist/lib/` [min-07], and copy the three RTFs.
   - The source was verified first, so this is the only "clear quarantine" step. Copies would otherwise inherit
     Safari's quarantine [spike, plat-26].
   - The copy is re-verified: signatures plus byte identity against the volume. Then chmod a-w.
   - quarantine is never removed from game folders [plat rec 7].
6. **Record the variables the build supports:** scan the D3DMetal binary for `D3DM_*` names. Settings offer
   only names that are present [perf rec].

### 6.5 Assembled tree (per runtime and build)

1. `cp -c -R runtimes/<rt>/base runtimes/<rt>/trees/<build>`. That is an APFS clone [spike]; on other file
   systems it falls back to `ditto`.
2. `ditto gptk/<build>/redist/lib/ trees/<build>/Wine/lib/`. This overlay replaces only same-named files. Do
   not follow Apple's `mv wine wine.old`: it would move Wine's builtins away [rt-26].
3. MetalFX, per the Read Me [gptk-15, rt-25]:
   - add `x86_64-windows/nvngx.dll` as a byte-identical copy of `nvngx-on-metalfx.dll`;
   - add `x86_64-unix/nvngx.so` as a symlink to `../../external/libd3dshared.dylib`.

   The spike did exactly this, and no Apple byte changes.
4. Check the result:
   - every file under `redist/lib` is byte-identical in the tree [spike];
   - the `.so` files are symlinks and not copies, because copies fail in `dlopen` [rt-21];
   - `codesign` still passes [spike].

Known side effect: Apple's 2-export `d3d10.dll` replaces Wine's 29-export one on that tree [gptk-43]. That is
why D3D10 games use the base tree with DXVK (§9).

### 6.6 Side-by-side versions, switch, rollback

- Builds live side by side in `gptk/<build>/`, runtimes in `runtimes/<rt>/`, and trees per pair.
- `gameport gptk use <build>|none [--bottle ID|--all]` and `gameport runtime use <rt> …` re-point
  `bottle.json` → `tree`. Without `--bottle`, only the default for new bottles changes. Before the switch,
  wineserver must be stopped (otherwise exit 55). Each switch writes a journal line `{op, scope, from, to}`.
- `gameport gptk rollback [--bottle ID]` and `runtime rollback` apply the inverse of the newest matching journal
  line. With none, they exit 64.
- `remove` refuses while a bottle uses the version (exit 62) and asks for confirmation.
- Inference, checked in B10: one prefix can move between the base and assembled trees of the same Wine build
  without `wineboot -u`, because `wine.inf` is identical.

### 6.7 Defined behaviour without an image

- `setup` completes everything else, exits 0 and prints the next step (13).
- `gptk import` with nothing found exits 13. It names Apple's page and button [gptk-01] and says an Apple
  Account is required [gptk-02, gptk-03].
- `port` still works. `graphics.backend=auto` resolves to `dxvk` for D3D10/11 and `builtin` (vkd3d) for D3D12,
  on the base tree, and the plan says "D3DMetal unavailable: GPTK not imported".
- After a later import, `doctor` lists the bottles that could switch. The user switches with `gptk use`, one
  bottle at a time.
- `--backend d3dmetal` without GPTK exits 39.

---

## 7. Bottles, isolation, import, installers

### 7.1 Creation

The rule is one bottle per game, plus one per store client.

```
env -i <allowlist> WINEPREFIX=<root>/bottles/<id>/prefix WINEDLLOVERRIDES='winemenubuilder.exe=' \
  XDG_CACHE_HOME=… XDG_CONFIG_HOME=… XDG_DATA_HOME=… GST_REGISTRY_1_0=… [WINEMSYNC=1] \
  <tree>/Wine/bin/wine wineboot --init && <tree>/Wine/bin/wineserver -w
```

An empty load order disables a DLL [perf-21]. wineboot took about 41-42 s in the spike.

### 7.2 Isolation measures (all checked again by `bottle check` before each launch)

| Item | Wine's default | gameport action | Evidence |
|---|---|---|---|
| Shell folders | Documents, Downloads, Music, Pictures and Videos link to the real macOS folders [plat-36, spike] | after wineboot, replace each symlink with an empty folder (unlink, never follow); Wine only links missing folders | min-04 |
| `z:` drive | `z:` → `/` | delete `dosdevices/z:` after wineboot; Wine creates it only with `dosdevices` | min-03 |
| winemenubuilder | writes `~/.config/menus` and `~/.local/share` | `HKCU\Software\Wine\DllOverrides\winemenubuilder.exe` = "" plus `XDG_*` pointing into the root, as a second safeguard | min-05, perf-21 |
| GStreamer registry and cache | `~/.cache/gstreamer-1.0/registry.x86_64.bin` [spike] | `GST_REGISTRY_1_0` per tree and `XDG_CACHE_HOME` inside the root; `GST_PLUGIN_PATH*` never set | unity-35, unity-46, unity rec 1 |
| DXVK state cache | written to the working directory [spike] | `DXVK_STATE_CACHE_PATH` and `DXVK_LOG_PATH` inside the bottle | perf rec |
| Removable volumes | the mount manager adds drives for removable media while it runs | accepted residual exposure (inference); documented | min-06 |
| macOS-side files Wine might write (preferences, saved state) | unknown | measured by spike A3; any findings go into the manifest's outside-root list | — |

### 7.3 Importing the game

Default is copy into `drive_c/Games/<Name>/`:
- with `cp -c -R` when source and root are on the same APFS volume (0 s, no extra space [spike]);
- otherwise with `ditto`, after a free-space check (exit 34).

Quarantine on the source is kept as is and reported in the plan; never strip it silently [plat rec 7].

In-place, only with `--in-place`:
- `dosdevices/g:` → the source folder, and the game runs as `G:\<exe>`;
- the plan warns that the game itself may write into its folder;
- every `tune files` operation then exits 25.

Protected sources (exit 24) unless opted in:
- a folder inside another Wine prefix, detected by an ancestor holding `system.reg` and `dosdevices`
  (`--allow-foreign-prefix`; CrossOver's default bottle path is one example [rt-28]);
- any path containing `steamapps/common` (`--allow-steam-library`).

Opt-in still means read-only copying.

### 7.4 Installers

| Type | Detection (bounded byte scan + PE fields) | Silent command inside the bottle | Success check | Facts |
|---|---|---|---|---|
| Inno Setup (GOG) | loader magic "Inno" or the installer resource; "Inno Setup Setup Data (" | `setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR="C:\Games\<Name>" /LOG="C:\gameport\logs\install.log"` | exit 0 and new `.exe` files under the target (1 = init failure, 2 = cancelled, 3 or 4 = fatal) | min-10, min-15, compat-34 |
| NSIS | `NullsoftInst`, or a manifest "Nullsoft Install System" | `setup.exe /S /D=C:\Games\<Name>`, with `/D=` last and unquoted | new files (exit codes vary: 0 or 512 [stores-07]) | min-11, min-16, stores-06 |
| MSI | OLE compound-file signature (inference: standard magic) | `msiexec /i <pkg> /qn /norestart`, logged with `/l` options | new files; product installs where the package says | min-12 |
| VC++ redistributable (bundled with the game) | file name and version resource in `_CommonRedist`, `__redist` or `Redist` | `/install /quiet /norestart /log C:\gameport\logs\vcredist.log` | exit 0 | min-13, compat-38 |
| Multi-part GOG (`setup_x.exe` + `setup_x-N.bin`) | sibling `.bin` files with the same stem | copy or clone every part together, then run as Inno | as Inno; encrypted RAR parts exit 27 | compat-52 |
| Unknown | none of the above | run it visibly; the user clicks through (exit 19 if non-interactive) | new files | — |

Rules for installers:
- **Licence pages.** A silent install skips the vendor's licence page, so it needs `--accept-installer-eula` or a
  prompt (exit 19 otherwise).
- **Where it runs from.** The installer runs from a clone or copy inside `<bottle>/installer/`. The clone is
  free on the same APFS volume. That folder is deleted after a successful install.
- **Never run DirectX setup.** `DXSETUP.exe` in `_CommonRedist`, `DirectX/` or `__Installer/directx/redist` is
  never run [compat-37, compat-60]. `UEPrereqSetup_x64.exe` is skipped by default [compat-57].
- **Finding the main exe afterwards:**
  1. Compare a (path, size, mtime) snapshot of `drive_c` taken before and after the install, excluding
     `windows/` and `Temp`.
  2. Take the new `.exe` files and rank them with the scorer from §8.
  3. Shortcuts the installer created inside the prefix (Start Menu or Desktop `.lnk`, read as MS-SHLLINK
     targets) count as strong evidence. That installers create them there is an assumption that spike A3
     checks.

---

## 8. Inspection heuristics (read-only, data-driven)

Inspection never executes anything from the game folder.

### 8.1 Pipeline

1. **Walk the folder.** Use `os.scandir`, to depth 4, for at most 200k entries. Collect relative path, size and
   extension.
2. **Name rules.**
   - Match every relative path against `steamdb-rules.ini` [compat-10, compat-48].
   - Use our `markers.json` for installers, store markers, redistributables and override risk.
   - SteamDB lowercases paths and rules, and its Evidence hits only feed a second pass [compat-48].
3. **PE parse of candidates.** Candidates are `.exe` files at depth ≤ 3 and `.dll` files next to them; only
   headers are read. The parser reads:
   - machine (x86 or x86_64), PE32 or PE32+, subsystem;
   - imports, delay imports and exports [compat-39];
   - CLR header;
   - sections, with COFF long names resolved [compat-58];
   - version resource (CompanyName, ProductName, FileVersion);
   - whether a security directory is present.
4. **Pick the main exe from metadata first** [compat rec 5]:
   - GOG `goggame-*.info` `playTasks[isPrimary]` [compat-34];
   - EOS `EasyAntiCheat/Settings.json` [compat-24];
   - Unreal `*/Binaries/Win64/*-Shipping.exe` [compat-16].

   Then score the rest:
   - +GUI subsystem;
   - +a sibling folder sharing the exe's stem;
   - +the name resembles the folder name;
   - +size;
   - −a denylist: `unins*`, `*crash*`, `*setup*`, `*redist*`, `vc_redist*`, `dxsetup*`, `*prereq*`, and any
     launcher whose sibling has a better score.

   If the top two are within a margin: interactive, ask; non-interactive, exit 26.
5. **Graphics hints.** Union the imports and delay imports of the main exe and of the engine DLLs it loads:
   d3d8, d3d9, d3d10, d3d10_1, d3d11, d3d12, dxgi, opengl32 and vulkan-1 [compat-39]. Also flag the Agility SDK
   exports `D3D12SDKVersion` and `D3D12SDKPath` [compat-17]. For the example game this union comes from its
   engine DLL. That is generic: "DLLs imported by the main exe".
6. **Bitness.** A 32-bit main exe goes to the base tree: D3DMetal has no i386 DLLs [gptk-42], while the runtime
   has i386 Wine and DXVK x32 [min-18].
7. **Bundled redistributables.** Report `_CommonRedist`, `__redist`, `DirectX/` and `__Installer` contents
   [compat-38, compat-60].
8. **DLL override risk.** List any d3d8, d3d9, d3d10, d3d10_1, d3d10core, d3d11, d3d12 or dxgi DLL in the game
   folder whose CompanyName does not start with "Microsoft", or that has no version resource. The runtime
   loads those native-first [compat-19, compat-42, compat-47]. The backend then sets `<name>=b` for them
   (recipe setting, no file change).
9. **Store, DRM and anti-cheat markers → verdict tier.** All inputs are file-name rules and PE facts; nothing
   is engine-specific.

### 8.2 Verdict tiers (compat rec 3, as data in `markers.json`)

| Tier | Triggers | Effect |
|---|---|---|
| blocked | `EAAntiCheat.Installer.exe` [compat-26]; `Randgrid.sys` [compat-26]; Riot Vanguard by exact store ID or title [compat-25]; an AWACY "Denied" entry matched by exact Steam or Epic ID [compat-01] | exit 28 before any bottle exists |
| online-broken | EAC (`start_protected_game.exe` + `EasyAntiCheat/`, `EasyAntiCheat*.dll`); BattlEye (`BEService*.exe`) [compat-11, compat-21, compat-23] | warn; continue only for offline modes |
| per-title | GameGuard, XIGNCODE3 (`*.xem`), miHoYo, Denuvo Anti-Cheat, ACE, NetEase, FACEIT [compat-27, compat-43] | warn, show AWACY's Linux status as Linux-only [compat-02]; never block |
| needs-store | SteamStub `.bind` [compat-28]; `steam_api*.dll` when no `goggame-*.info` is present [compat-33]; `uplay_r1_loader*`, EA `__Installer`/`Core/Activation*`, `Rockstar-Games-Launcher.exe`, `.build.info`, `.egstore/`, the SteamDB [Launcher] list [compat-36, compat-54] | offer the store route (§12) |
| info | `goggame-*.info`, `Galaxy*.dll` [compat-51], VAC, VMProtect, Arxan, SecuROM, SafeDisc, Denuvo Anti-Tamper hints [compat-29, compat-31, compat-59] | shown; for Denuvo, warn about 5 activations per 24 h [compat-30] |

Rules for verdicts:
- A name-only AWACY match is a warning that asks the user to confirm, never a block.
- AGW and PCGW data is never bundled (CC BY-NC-SA) [compat rec 2].
- Bypasses are never suggested [compat rec 4].
- The example game therefore lands in "info": GOG, with Steamworks DLLs present but a GOG info file
  [compat-33, unity-50].

---

## 9. Settings schema

Scope: `exe` keys write `HKCU\Software\Wine\AppDefaults\<exe>\…` or env for that launch only. `bottle` keys are
prefix-wide. "Unset" means not exported, so the component's own default applies.

| Key | Scope | Values (default) | Mechanism | Facts |
|---|---|---|---|---|
| `graphics.backend` | exe | auto, d3dmetal, dxvk, builtin (auto) | **Tree and DLLs:** d3dmetal uses the assembled tree; dxvk and builtin use the base tree. dxvk also copies DXVK x64 `d3d11.dll` and `d3d10core.dll` into system32 and sets AppDefaults `d3d11,d3d10core=n,b` (never dxgi).<br>**auto rules:**<br>- d3d12 or d3d11 → d3dmetal if GPTK is present, else builtin or dxvk;<br>- d3d10 → dxvk;<br>- d3d8, d3d9, ddraw, opengl → builtin (wined3d);<br>- 32-bit → base tree. | perf rec table, perf-n09, perf-r03, perf-36, gptk-42, gptk-43, unity rec 3 |
| `graphics.dll_overrides` | exe | map DLL → n,b, b,n, n, b or "" ({}) | REG_SZ under AppDefaults `<exe>\DllOverrides`; never a global `WINEDLLOVERRIDES` | perf-21, stores-21 |
| `d3dmetal.raytracing` | exe | default, on, off (default) | `D3DM_SUPPORT_DXR=1` or `0`; unset by default (on for M3 and later) | gptk-36, perf-07 |
| `d3dmetal.metal_backend` | exe | default, metal3 (default) | `D3DM_MTL4=0` for metal3 | gptk-36, perf-07 |
| `d3dmetal.max_fps` | exe | integer or null (null) | `D3DM_MAX_FPS=<n>`; integer by inference | gptk-36, perf-n15 |
| `d3dmetal.metalfx` | bottle + exe | off, on (off) | `D3DM_ENABLE_METALFX=1`, plus `nvngx.dll` and `nvapi64.dll` copied from the tree into the prefix's system32 (Read Me) | gptk-15, gptk-36, perf-09 |
| `d3dmetal.frame_generation` | exe | off, experimental (off) | `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal`. That DLSS-G maps to MetalFX frame interpolation is inference. A third party reports the WindowServer watchdog ending the session | rt-24, perf-12, perf-13, gptk-48 |
| `d3dmetal.libd3dshared_path` | bottle | off, on (off, as measured) | `CX_APPLEGPTK_LIBD3DSHARED_PATH=<tree>/Wine/lib/external/libd3dshared.dylib` | rt-24, rt-43, perf-30; decided by B6 |
| `hud.enabled` / `hud.log` | exe | bool (false) | `MTL_HUD_ENABLED=1`, and `MTL_HUD_LOG_ENABLED=1`, which needs the HUD; turning off means unsetting | perf-01, perf-39 |
| `hud.elements`, `hud.scale`, `hud.opacity`, `hud.alignment` | exe | strings (unset) | `MTL_HUD_ELEMENTS`, `MTL_HUD_SCALE`, `MTL_HUD_OPACITY`, `MTL_HUD_ALIGNMENT` | perf-02 |
| `cpu.advertise_avx` | exe | bool (false) | `ROSETTA_ADVERTISE_AVX=1`, else unset; never write `0` | gptk-36, perf-14, perf-15, perf-16 |
| `sync.mode` | bottle | none, msync (none until B7) | `WINEMSYNC=1` on every `wine`, `wineboot`, `reg` and `wineserver` call; `wineserver -k` before changing it | perf-18, perf-19, perf-20 |
| `windows.version` | exe | win11, win10, win81, win8, win7, vista, winxp … (inherit win10) | REG_SZ `Version` under AppDefaults `<exe>` | perf-25, perf-n08, stores-10 |
| `windows.build` | bottle | integer (unset) | `winecfg /v <name>`, then HKLM `…\Windows NT\CurrentVersion` CurrentBuild and CurrentBuildNumber | perf-n08, gptk rec 12 |
| `display.high_resolution` | bottle | bool (false) | `Mac Driver\RetinaMode=y` plus `Control Panel\Desktop\LogPixels`=192 (DWORD) | perf-26, perf-27 |
| `display.capture_fullscreen` | exe | bool (false) | AppDefaults `<exe>\Mac Driver\CaptureDisplaysForFullscreen=y` | perf-26 |
| `input.option_as_alt`, `input.command_as_ctrl` | exe | bool (false) | `Left/RightOptionIsAlt`, `Left/RightCommandIsCtrl` | perf-26 |
| `launch.args` | exe | list ([]) | appended argv; engine-specific suggestions live in `data/engines.json` (Unity: `-screen-fullscreen 0 -screen-width W -screen-height H`, `-logFile`) | unity-25, unity-40, compat rec 7 |
| `debug.level` | launch | quiet, normal, diagnose (normal) | **normal:** `WINEDEBUG=fixme-all`.<br>**quiet:** stderr to /dev/null turns Wine logging off.<br>**diagnose:** `WINEDEBUG=<exe>:+loaddll,+timestamp,+pid` and `GST_DEBUG=WINE:4` with `GST_DEBUG_FILE` in the log folder. | perf-28, unity-37 |
| `debug.metal_validation` | launch | bool (false) | `MTL_DEBUG_LAYER=1` + `MTL_DEBUG_LAYER_ERROR_MODE=nslog`; the default mode asserts | perf-n03, perf-37 |
| `debug.gpu_capture` | launch | bool (false) | `MTL_CAPTURE_ENABLED=1` + `D3DM_DXIL_PROCESS_DEBUG_INFORMATION=1`, then `gpucapture` | gptk-35, perf-37 |
| `dotnet.wxe_off` | exe | bool (false) | `DOTNET_EnableWriteXorExecute=0` | perf rec table |

Rules for settings:
- **Never written:** `D3DM_VALIDATION`, `D3DM_SHADER_MODEL`, `D3DM_FORCE_D3D11`, `D3DM_FEATURE_LEVEL*`,
  `WINEESYNC`, `WINEFSYNC`, `MESA_GL_VERSION_OVERRIDE`, `CX_GRAPHICS_BACKEND` and `METAL_DEVICE_WRAPPER_TYPE`
  [perf rec]. `METAL_DEVICE_WRAPPER_TYPE` is excluded because Metal itself reads it [perf-n04]. Nor
  `D3DM_NO_WINDOW`, which DTS calls unsupported [gptk-40].
- **D3DM_* gating:** a `D3DM_*` key is offered only if its name was found in the imported build (§6.4 step 6).
- **AVX default:** unset by default, which is Apple's documented default and what was measured. This deviates
  from the perf topic's suggestion of "on" until an A/B run says otherwise.

---

## 10. Recipes and launchers

### 10.1 Recipe (`<root>/recipes/<id>.json`; shareable copies go in the repo's `recipes/` only after review)

```json
{
  "schema": "gameport.recipe/1",
  "id": "desperados-iii-demo",
  "name": "Desperados III Demo",
  "match": {"exe": "Desperados III.exe", "exe_size": 653312, "exe_sha256": "<sha256 of the exe>",
            "markers": ["goggame-1793058586.info"]},
  "source": {"kind": "folder"},
  "location": "copy",
  "exe": "Desperados III.exe",
  "workdir": ".",
  "launch": {"args": ["-screen-fullscreen", "0", "-screen-width", "1280", "-screen-height", "720"]},
  "runtime": {"id": "winecx-gptk-4.8.3", "gptk": "4.0b3-33039000000000-1"},
  "settings": {"graphics.backend": "d3dmetal", "sync.mode": "none"},
  "deps": [],
  "file_changes": [],
  "history": [{"at": "2026-11-18T19:30:00Z", "change": "launch.args=windowed 1280x720", "result": "kept",
               "evidence": "window visible at t+75 s"}],
  "verified": [{"date": "2026-11-18", "macos": "27.3", "hw": "Apple M6", "outcome": "window, videos decoded"}]
}
```

The `exe_size` above is a placeholder. The real port fills it in.

`file_changes` entries look like this:

```json
{"op": "move-out", "path": "<rel path>", "sha256": "…", "reason": "boot video black screen"}
```

`gameport recipe validate` lint (exit 61):
- no absolute paths, no `~`, no `..`, no drive letters outside `C:\Games\<Name>`;
- no user names, emails, URLs with query strings, or keys that look like credentials (`token`, `password`,
  `cookie`, `session`);
- no game files, only hashes and relative paths.

The source path lives only in local `bottle.json`.

### 10.2 Launcher bundle

`~/Applications/Gameport/<Name>.app` (configurable; recorded in the manifest):
- `Contents/Info.plist`:
  - `CFBundleIdentifier` `local.gameport.<id>`. A non-registrable prefix, so it impersonates no organisation.
  - `CFBundleExecutable` `launch`, `CFBundlePackageType` `APPL`.
  - `LSApplicationCategoryType` `public.app-category.games`.
  - `LSSupportsGameMode` true. Its effect is untested [perf-38].
  - `NSMicrophoneUsageDescription`, `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription`
    [plat rec 10, plat-37, plat-46].
  - `GameportRoot` and `GameportGameID`.
- `Contents/MacOS/launch`: the generic script from `launcher/launch`, byte-identical in every bundle:

```bash
#!/bin/bash
set -u
here=$(cd "$(dirname "$0")/.." && pwd -P) || exit 1
plist="$here/Info.plist"
root=$(/usr/bin/plutil -extract GameportRoot raw -o - "$plist") || exit 1
id=$(/usr/bin/plutil -extract GameportGameID raw -o - "$plist") || exit 1
tool="$root/bin/gameport"
if [ ! -x "$tool" ]; then
  /usr/bin/osascript -e 'on run argv' -e 'display alert "gameport is missing" message (item 1 of argv)' \
    -e 'end run' "Expected $tool. Run ./bootstrap in your gameport checkout." >/dev/null 2>&1
  exit 1
fi
exec "$tool" launch "$id" --from-launcher
```

- `Contents/Resources/AppIcon.icns` (optional): the exe's RT_GROUP_ICON converted with `sips` and `iconutil`.
  Both are base OS [min-08].

How the bundle is built and behaves:
- **Signing.** Sign ad hoc once with `codesign --force --sign - <app>`; this works without the CLT [plat-43].
  The bundle is never touched again, because an ad-hoc designated requirement is a cdhash: any change resets
  microphone, Local Network and Screen Recording grants [plat-39, plat-45]. Settings changes touch only
  `<root>`.
- **No Gatekeeper prompt.** The bundle is created locally, so it carries no quarantine and Gatekeeper does not
  prompt [plat-25]. XProtect still scans it on first open [plat-50].
- **Errors.** `launch --from-launcher` reports errors with `osascript` alerts. Text is passed as argv, never
  interpolated into AppleScript. There is an "Open log" button (`open -R <log>`). On the first start of a cold
  tree it shows a notification ("first start can take a few minutes"), because the spike waited about 2 min
  for Rosetta AOT [spike, unity-x02].
- **Logs.** `<root>/bottles/<id>/logs/<UTC>/`: `launch.json` (resolved env and argv, home path shown as `~`),
  `wine.out`, `wine.err`, `gst.log` (diagnose mode), the engine log when the recipe asks for one,
  `d3dm-cache.txt`, and `vmmap.txt` with `--snapshot`. The newest 10 are kept.
- **Unknowns.** TCC attribution for a script-based bundle, and its Dock behaviour, are unknown. Spike A5
  decides. If prompts name bash or Terminal instead of the bundle, the fallback is a 30-line C stub compiled
  once with the CLT's clang, which stays the parent and waits.

---

## 11. Diagnosis

### 11.1 What every launch records

- `wine.out` and `wine.err`;
- the Wine debug channels for the chosen `debug.level`;
- `GST_DEBUG_FILE` in diagnose mode;
- the engine log, where `data/engines.json` knows a documented switch (Unity `-logFile` [unity-40]);
- `/usr/bin/log show --style compact --start <t0> --predicate 'category == "D3DMetal"'`, by full path because
  zsh's `log` builtin shadows it [perf-n16, gptk-39];
- process list scoped to the bottle;
- `gp-winlist` output (visible windows with class, title and image [stores-45]);
- on request, `vmmap -w <pid>` [perf-31].

### 11.2 Known-failure signatures (`data/signatures.json`; each proposes one change)

| ID | Pattern (where) | Meaning | One proposed change | Facts |
|---|---|---|---|---|
| media.black-screen | Window visible but the user reports black with a cursor, and `gst.log` has no `autoplug_select_cb: Using` lines or a bus error | The game's videos cannot play | An engine-scoped remedy from data (Unity: `tune files disable "<Game>_Data/StreamingAssets/bootup/*"`). It moves files into `bottles/<id>/disabled/` with hashes, never renames them, and `files restore` undoes it | unity-01, unity-05, unity-06, unity rec 4 |
| media.first-start | First launch on a cold tree or registry, long gap before the first pipeline | Rosetta AOT translation of 231 plugins | Wait; `selftest mf` warms it up | [spike], unity-60, unity-x02 |
| engine.log-stops | Player.log ends at "Setting up 6 worker threads for Enlighten." | Not a failure for this engine version | none (informational) | unity-43 |
| unity.null-shared-handle | Engine log: "Got null handle from IDXGIResource::GetSharedHandle" | Shared video textures unsupported on this backend | `graphics.backend=d3dmetal` | unity-16, unity-18 |
| wine.sync-mismatch | "Server is running with WINEMSYNC but this process is not" / "Failed bootstrap_look_up" | Mixed msync settings | `wineserver -k`; keep one `sync.mode` | perf-19 |
| gptk.so-copied | `Failed to dlopen D3DMetal` assertion | `.so` bridges are copies, not symlinks | `gptk verify --repair-tree` (re-assemble the tree) | rt-21 |
| gptk.dll-init | `c0000142` / STATUS_DLL_INIT_FAILED on Apple DLLs | ntdll lacks `__wine_unix_call_dispatcher` | Use the pinned runtime | rt-03, rt-38 |
| gptk.upstream-unwind | "calling personality routine in system library not supported yet" | Upstream Wine without CrossOver's changes | Use the pinned runtime | rt-45 |
| d3dmetal.no-drawable | "Failed to get drawable for HWND" | Window or drawable problem | Windowed `launch.args` | gptk-40 |
| wined3d.d3d11 | `D3D11CreateDevice` E_FAIL on builtin | wined3d's OpenGL path cannot do D3D11 here | `graphics.backend=d3dmetal` or `dxvk` | [spike], stores-17 |
| loadorder.proxy | `+loaddll` shows the game folder's d3d11 or dxgi loaded "native" while the backend is d3dmetal | Proxy DLL (DXVK or ReShade) wins native-first | `graphics.dll_overrides <dll>=b` | compat-19, compat-42 |
| unity.delayload-d3d12 | `0xC06D007E` at start | d3d12 disabled for a Unity player | Remove that override | unity-53 |
| rosetta.gone | "Bad CPU type in executable" | Rosetta missing (it is not restored after a major upgrade) | `./bootstrap` | plat-16, plat-18 |
| metal.validation | Metal debug-layer assertion | Validation on with the default error mode | `debug.metal_validation=false` | perf-n03 |
| steam.webhelper-loop | "webhelper crashing too often", rising `-startcount` | Chromium helper crash loop | Next rung of the Steam ladder (§12) | stores-32 |
| steam.p2p-assert | "No control data returned even though we asked for TOS?" | 4.8.3 networking bug | Opt-in runtime pin 4.8.4-beta.1 | stores-23 |

### 11.3 One change at a time

`diagnose <id> --last` returns `{symptom, matched_signatures, proposed_change}`, with at most one proposed
change. A run then goes:
1. The user (or the skill, after AskUserQuestion) applies it with `tune <id> set KEY=VALUE`, which takes
   exactly one change.
2. `game launch <id> --diagnose` runs again.
3. The outcome is compared on: process alive, visible window, D3DMetal proof, and the user's answer about the
   main menu.
4. The change is kept or undone (`tune <id> undo`).

Every step goes into the recipe's `history` with its evidence. The human is the oracle for "main menu
reached": there is no generic machine signal, and Player.log lines are engine-specific.

---

## 12. Store-client route (Steam first, best effort)

1. **Gate.** Only on the winecx runtimes, version 4.8.3 or later [stores rec 1].
2. **Bottle.** A dedicated bottle `store-steam`, Windows 10 [stores-10], on the assembled tree, so that games
   started from Steam get D3DMetal [stores-22]. No core fonts by default; whether they are needed is the
   main session's Steam spike to settle [stores open q].
3. **Download.** Fetch `SteamSetup.exe` from the fastly URL, with fallbacks. Accept only the allowlisted sha256
   (exit 44 otherwise). An optional osslsigncode check requires a subject containing `CN=Valve Corp.` and
   valid timestamp and signature lines; leaf certificates are never pinned [stores-03, stores-04, stores-40].
4. **Install.** `wine SteamSetup.exe /S` with a timeout, after `--accept-installer-eula` or a prompt (Steam's
   agreement). Success means `Program Files (x86)/Steam/steam.exe` and `uninstall.exe` exist, whatever the
   exit code (0 or 512) [stores-06, stores-07].
5. **Scoping.** AppDefaults entries for `steam.exe`, `steamwebhelper.exe`, `steamservice.exe`,
   `gameoverlayui64.exe` and `GameOverlayUI.exe` [stores-19, stores-20]:
   - `d3d11,d3d10core=n,b`, with the DXVK x64 DLLs in system32 (no dxgi [perf-35]);
   - `nvapi`, `nvapi64` and `nvngx` = "";
   - `d3d12` = "" only because D3DMetal is deployed.
   Games inherit none of these.
6. **First run.** Plain `steam.exe`, with no `-silent` and no `-noverifyfiles`, and up to 30 min allowed
   [stores rec 6].
7. **Success without credentials** (exit 0 from `store steam install`). For at least 30 s within the deadline,
   all of these hold [stores rec 8]:
   - steam.exe and at least one steamwebhelper.exe are alive for this bottle;
   - no new "webhelper launched" lines appear;
   - no "crashing too often" line appears [stores-32];
   - `gp-winlist` shows a visible window with a non-empty rect whose title is one of the `SignIn_Title` values
     read from the installed client's own `steamui_*-json.js` (localised) [stores-44].

   `store steam status` then reports 17 while that window persists and 0 once a main window replaces it.
8. **Retry ladder,** one rung per run, with the result recorded: `-cef-disable-gpu-compositing`, then
   `-cef-disable-gpu`, then `-no-cef-sandbox` [stores-12, stores-13, stores rec 9]. Never the removed flags,
   never a webhelper shim.
9. **Hygiene and stop.**
   - Only when no steam.exe runs: zero `ActiveProcess\pid` and remove htmlcache locks [stores-33, stores-48].
   - Stop with `steam.exe -shutdown`, only if Steam is running, then `wineserver -w` with a timeout, then
     `wineserver -k` [stores rec 11].
10. **Never** copy macOS Steam's `config`, `registry.vdf` or `userdata` [stores-51]. No credentials are ever
    read, written or logged.

---

## 13. Claude Code skills

Project skills live in `.claude/skills/gameport-*/SKILL.md` [claudecode-01]. Names avoid bundled commands and
Apple's `porting-*` skills [claudecode-38, gptk rec 13].

Rules for all five skills:
- Each skill is self-contained and does not rely on CLAUDE.md, which is not loaded under `--add-dir`
  [claudecode-43].
- The CLI path comes from `${CLAUDE_SKILL_DIR}` [claudecode-18, claudecode-44].
- No `!` injection [claudecode-45].
- No `context: fork`: the skills must be able to ask the user questions [claudecode-30].
- Body under about 200 lines, rules first [claudecode-25, claudecode-27].
- Descriptions are at most 1024 characters, with no `<` or `>` [claudecode-11, claudecode-13].

`allowed-tools` lists only the CLI. It is a convenience, not a safety boundary [claudecode-17, claudecode-20].
The real limits are the CLI's write guard and exit codes.

### 13.1 gameport-port (main)

```yaml
---
name: gameport-port
description: Takes a Windows game the user owns from a local folder or installer path to a working macOS launcher with Wine and Apple's D3DMetal. Inspects it read-only, gives an anti-cheat and DRM verdict, shows a plan, imports it into an isolated bottle, tunes one change at a time, and ends with a recipe, a Finder launcher and how to start it. Use when the user wants to port, install, run or play a Windows game, .exe or installer on this Mac with GPTK, Wine or D3DMetal.
argument-hint: "[game folder or installer path]"
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport *)
---
```

Responsibilities, in order:
1. **Get the path.** Read it from `$ARGUMENTS` [claudecode-24]. If it is empty, ask with AskUserQuestion
   [claudecode-41]. Never search the disk or guess. Pass the text unchanged as one single-quoted argument and
   let `paths.py` normalise it.
2. **Inspect.** `gameport inspect --json --non-interactive '<path>'`. Explain the verdict. "Blocked" ends the
   skill, and no workaround is ever offered.
3. **Plan.** `port --plan-only --json`. Show the plan and ask once. Then run `port --yes`. On exit 19 (EULA) or
   14 (GPTK licence), the user runs the command with the flag in Terminal; Claude never adds licence flags.
4. **Launch.** `game launch <id> --diagnose`, then ask the user what they see (main menu, black screen with
   cursor, crash, other).
5. **Tune.** One change at a time via `diagnose`, then `tune set`, relaunch, then keep or `tune undo`.
6. **Finish.** `game launcher <id> create` and `game recipe <id> export`. Report the launcher path, how to
   start it, the recipe path and what was verified.

### 13.2 gameport-setup

```yaml
---
name: gameport-setup
description: Checks and repairs this Mac's gameport environment (Rosetta 2, Command Line Tools, the pinned Wine runtime, imported Game Porting Toolkit libraries, helper programs) with gameport doctor, and gives the exact Terminal command for every step only the user can do. Use when the user asks to set up, install, repair or uninstall gameport, or when a gameport command reports a missing dependency.
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport doctor *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport setup --non-interactive *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport uninstall --dry-run *)
---
```

Responsibilities:
- Run `doctor --json`, then `setup --non-interactive` for the unprivileged parts.
- Map hands-on codes 10–16 to Terminal instructions: `./bootstrap`, and `gameport gptk import`, which the user
  runs themselves.
- Never run sudo, never pass licence flags.
- For uninstall, show only `--dry-run` and tell the user to run the real command.

### 13.3 gameport-troubleshoot (Claude may invoke it)

```yaml
---
name: gameport-troubleshoot
description: Diagnoses a gameport game that does not start, shows a black screen, crashes or renders wrongly, by reading its launch logs through gameport diagnose and proposing exactly one reversible change. Use when a ported Windows game fails, freezes, has no window, black screen, missing video or sound, or crashes.
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport diagnose *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game show *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
---
```

Responsibilities:
- Read-only by default.
- A change is applied only after AskUserQuestion, through `gameport tune`. That command is not pre-approved, so
  it needs its own permission.

### 13.4 gameport-tune (Claude may invoke it)

```yaml
---
name: gameport-tune
description: Changes one per-game setting of a ported game (Metal HUD, sync mode, MetalFX, ray tracing, Metal 3 fallback, frame cap, AVX advertising, Windows version, DLL overrides, windowed launch) and records it in the recipe so it can be undone. Use when the user asks to turn a gameport setting on or off, compare performance, or undo a change.
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport tune *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
---
```

### 13.5 gameport-update

```yaml
---
name: gameport-update
description: Updates the toolkit: imports a newer Game Porting Toolkit image the user downloaded, installs a newer pinned Wine runtime, and switches or rolls back bottles one at a time. Use when the user has a new GPTK download, wants a newer runtime, or wants to roll back after an update.
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport gptk *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport runtime *) Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport selftest *)
---
```

Responsibilities:
- The GPTK licence is accepted by the user in Terminal (exit 14 explains how).
- After an import, run `selftest` with proof.
- Switch one bottle at a time, relaunch to check, and roll back on regression.

### 13.6 Repo settings and docs for Claude

`.claude/settings.json` holds deny rules only. They bind without trust, but only when Claude starts at the repo
root, and they match command text only [claudecode-07, claudecode-20, claudecode-42]:
- `Bash(*--accept-gptk-license*)`, `Bash(*--agree-rosetta-license*)`, `Bash(*--accept-installer-eula*)`;
- `Bash(sudo *)`;
- `Bash(*gameport uninstall --yes*)`, `Bash(*gameport game remove*)`, `Bash(*gameport bottle delete*)`.

CLAUDE.md, about 60 lines [claudecode-33, claudecode-34]:
- **Commands:** `make verify` (Tier A) and `make verify-hw` (Tier B).
- **Invariants:**
  - no Apple or Valve binaries in git;
  - writes only through `host.py`;
  - bash 3.2 rules for shell;
  - py39 target for Python.
- **Gotchas:**
  - GStreamer registry and XDG paths;
  - D3DMetal's cache lives outside the root;
  - the Python `.gitignore` template trap;
  - llvm-mingw is called by absolute path, because Homebrew's mingw-w64 owns `x86_64-w64-mingw32-gcc` on PATH
    [devtools-18].
- **Claude Code version:** at least the stable cask, 2.1.311 [claudecode-39].

README outline:
- Quick start: `./bootstrap`, then `claude` at the repo root, then `/gameport-port "<path>"`. Starting there
  is the only way to load the repo's settings [claudecode-42].
- How it works: runtime, trees, bottles, recipes, launchers.
- Limits:
  - no anti-cheat or DRM workarounds;
  - 64-bit only for D3DMetal;
  - macOS 28 and the Rosetta risk;
  - the GPTK licence scope.
- Troubleshooting, with the exit-code table.
- Uninstall.
- Legal:
  - verbatim licence scope quotes [gptk-30, gptk-31, gptk-32];
  - "gameport never ships Apple, Valve or Wine binaries";
  - LGPL source links for the runtime;
  - inference: D3DMetal itself may send usage analytics under the system's Mac Analytics setting [perf-n14].
    gameport adds no telemetry.
- Pointer to Apple's source-level skills, using their exact install commands [gptk-33].

---

## 14. Tests, verification entry point, CI and test programs

### 14.1 Entry points

- `make verify` = `tools/verify` = Tier A. It needs no Wine, GPU, network beyond pinned tool downloads, or GPTK.
- `make verify-hw` = Tier B, local only. It needs an installed runtime; with GPTK it also runs the D3DMetal
  proofs.

### 14.2 Tier A (local and CI)

| Check | Tool | Detail |
|---|---|---|
| Shell lint and format | shellcheck v0.11.0 `-s bash`, `/bin/bash -n`, shfmt v3.14.1 `-d -ln bash -i 2`, a denylist grep for bash 4 constructs | devtools-01, devtools-37, devtools-40, devtools-46, devtools rec 4 |
| Python lint and format | ruff 0.17.5 `check` and `format --check`, `target-version = "py39"` | devtools-08, devtools-11 |
| Python compile | `/usr/bin/python3 -I -m compileall -q src tools tests` | devtools-22 |
| Unit tests | `/usr/bin/python3 -I -m unittest discover -s tests/unit` | stdlib only |
| C build | `tools/build-testprogs.sh` with pinned llvm-mingw, `-Wall -Wextra -Werror` (cached in CI) | devtools-12, devtools-15, devtools-16 |
| Skill check | `tools/check_skills.py`, plus `claude plugin validate .claude/skills` when `claude` is on PATH (YAML parse only) | claudecode-14, claudecode rec 11 |
| Docs check | `tools/check_docs.py`, a stdlib Markdown checker | devtools-36 |
| Repo scan | `tools/scan_repo.py` | below |

The skill check (`tools/check_skills.py`):
- a minimal frontmatter parser for our restricted YAML subset (no PyYAML [claudecode-49]);
- fields from the 20-field allowlist [claudecode-09];
- `name` equals the folder and matches the spec regex [claudecode-13];
- description at most 1024 characters, with no `<` or `>`;
- body under 500 lines [claudecode-25];
- user-only skills set `disable-model-invocation: true`;
- no `context: fork` and no `!` injection;
- every `allowed-tools` entry matches `Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport …)`.

The docs check (`tools/check_docs.py`):
- relative links resolve;
- each `gameport <cmd>` in docs and skills exists in the argparse tree;
- every bash fence passes `/bin/bash -n`;
- the README exit-code table equals the `help exit-codes --markdown` output;
- no absolute home paths.

The repo scan (`tools/scan_repo.py`) fails on:
- markers: `TODO`, `FIXME`, `XXX`, `stub`, `placeholder` and `NotImplementedError` (its own pattern list is
  allowlisted);
- unimplemented branches: an AST scan for functions whose body is only `pass`, `...` or `raise
  NotImplementedError`; argparse subcommands without a handler; exit codes declared but never raised or never
  tested;
- tracked binaries: `git ls-files -z` contents with a NUL byte or a magic number (MZ, Mach-O `cffaedfe` and
  `cafebabe`, PK, gzip, `koly`); file names `D3DMetal*`, `libd3dshared*`, `*.dylib`, `nvngx*`, `*.exe`, `*.dll`;
- secrets: private-key headers, `ghp_`, `github_pat_`, `AKIA`, `xox[abp]-`, and `.env` files;
- personal paths: `/Users/<name>/`, `/home/<name>/` and `/private/var/folders/…` in tracked text.

### 14.3 Stubs and failure paths (unit tests through a FakeHost)

`FakeHost` maps argv patterns to `(rc, stdout, stderr)`, using texts captured on this Mac or quoted in the topic
files. File operations run on real temp folders.

| Case | Stubbed output | Expected |
|---|---|---|
| No Rosetta | `arch -x86_64 /usr/bin/true` → rc 1 "Bad CPU type in executable" [plat-18] | doctor 31; bootstrap non-interactive 11; with the flag and no cached sudo, 10 |
| sudo needs a password | `sudo -n true` → rc 1 "a password is required" [plat-33] | 10 |
| Not an admin | `dseditgroup` → rc 67 "is NOT a member of admin" [plat-34] | 33 |
| No CLT | `xcode-select -p` rc 2; python3 "xcrun: error: missing DEVELOPER_DIR path" [min-08] | `bin/gameport` 32, bootstrap 12 |
| No image | empty `~/Downloads`, nothing mounted | `gptk import` 13; `setup` 0 with a warning, or 13 with `--require-gptk` |
| Downloads denied | `os.scandir` raises EPERM | 15 |
| Licence not accepted | non-interactive without the flag | 14; nothing copied (checked on the temp root) |
| Bad signature | `codesign --verify … -R=…` → rc 3 "code failed to satisfy specified code requirement(s)" [gptk-23] | 40; nothing copied |
| Broken layout | a `.so` that is a regular file | 41 |
| Gatekeeper block | quarantine xattr present; `spctl -a -t open --context context:primary-signature` → rc 3 "rejected" [plat-26, plat-28] | 42; launcher open blocked → 16 |
| Checksum mismatch | downloaded bytes differ from the pin | 37; the cache entry is deleted |
| Network failure | curl rc 6, 7 or 28 on every URL | 36 |
| Failed installer | wine rc 1, or Inno rc 2, and no new `.exe` | 51 |
| Anti-cheat block | fixture folder containing `EAAntiCheat.Installer.exe` | 28; no bottle folder created |
| Source write | `tune files disable` on an in-place bottle | 25; the source is untouched |
| Uninstall with an in-place bottle | `dosdevices/g:` → source folder | the source is untouched |
| Busy bottle | `wineserver -k0`-style probe says it is up | 55 |
| Sync mismatch | wine.err fixture line [perf-19] | 56 and the signature matched |
| Every exit code | meta-test | each code in `exitcodes.py` is raised by at least one test |

### 14.4 Path-input matrix (`tests/unit/test_paths.py`)

| Input as received | Expected |
|---|---|
| `/tmp/x/My Game` (one argv) | that folder |
| `~/x/My Game` and `'~/x/My Game'` with literal quotes | `~` expanded |
| `"/tmp/x/My Game"` with literal double quotes (pasted) | quotes stripped |
| `/tmp/x/My\ Game` (Finder drag pasted into a prompt or `$ARGUMENTS`) | unescaped |
| `/tmp/x/Game\'s\ \(GOTY\)` | `\'`, `\(` and `\)` unescaped |
| `file:///tmp/x/My%20Game/` | URL-decoded |
| trailing newline or spaces from a paste | stripped only if the stripped form exists |
| a raw form and an unescaped form that both exist | raw wins, with a warning |
| an NFC input for an NFD name | found (APFS lookups; inference, tested) |
| empty string (non-interactive) | 20 |
| nothing exists | 21, listing every reading tried |
| `setup_game.exe` | installer kind |
| `…/Game.exe` | folder = parent, exe preselected |
| a path inside the root, `/`, `~`, or `/System/…` | 24 |
| inside a Wine prefix, or `…/steamapps/common/…`, without opt-in | 24 |
| EACCES | 23 |
| EPERM | 15 |

### 14.5 The Windows test programs

The programs are the existing `testprogs/` sources: `d3d11_smoke.c`, `d3d12_smoke.c`, `mf_smoke.c`, `winlist.c`
and `common.c`/`common.h`.

**Build.** `tools/build-testprogs.sh` calls `$LLVM/bin/x86_64-w64-mingw32-clang` by absolute path [devtools rec 3]:
- `-O2 -Wall -Wextra -Werror`;
- link libraries per program: `-ld3d11 -ldxgi`, `-ld3d12 -ldxgi`, `-lmfplat -lmfuuid -lole32`, `-luser32`;
- outputs go to `build/testprogs/gp-*.exe` for developers and `<root>/helpers/<id>/` for users.

The mingw-w64 headers and import libraries for D3D11, D3D12 and DXGI ship inside llvm-mingw [devtools-15].

**Setup flow.** Download about 125 MB once; extraction holds about 785 MB until the build ends, then everything
is deleted [devtools-12, devtools-48]. The four exes come to about 400 KB.

**Output.** One `key=value` line per fact, on stdout and in `--report FILE`. The keys:
- `program`, `api`, `wine_version`;
- `adapter`, `vendor_id`, `device_id`, `dedicated_video_memory_mb`, `feature_level`;
- `swap_effect`, `frames_presented`, `elapsed_ms`;
- `readback_center`, `readback_expected`, `readback_ok`;
- `result`, `exit_code`, `reason`.

Exit codes are 0 (pass), 2 (usage), and 10 to 17 for window, factory, device, swap chain, render, present,
readback and closed. Each program creates a device and a swap chain, presents frames for
`--frames N --seconds N`, clears to 0x336699 on the final frame, and reads it back. `gp-mf-smoke` prints
decoder counts and HRESULTs and exits 20, 21 or 22 on failure. `gp-winlist` prints one `window pid=…
visible=… rect=… class=… title=… image=…` line per window.

**Proof that D3DMetal rendered.** `selftest`, and Tier B with GPTK, require all of:
1. `result=pass`, `readback_ok=1`, exit 0;
2. `adapter=AMD Compatibility Mode`, `vendor_id=0x1002`, `device_id=0x66af`, with no `D3DM_DEVICE_*` or
   `D3DM_VENDOR_ID` override set [perf-29, perf-33];
3. `vmmap -w <pid>` of the running test (run with `--seconds 10`) lists
   `D3DMetal.framework/Versions/A/D3DMetal` [spike, perf rec];
4. a negative control: the same exe on the base tree reports `Apple M6` / `0x106b` and no D3DMetal mapping
   [spike].

These are never accepted as proof: a mapped libd3dshared, "builtin" in `+loaddll`, or D3DM log lines, present
or absent. The first two appear without D3DMetal too [perf-30]. The clean 4.0b3 runs logged no D3DM lines at
all [spike, gptk rec 11].

### 14.6 CI

`.github/workflows/verify.yml`, ready for when a remote exists:
- jobs on `macos-15` and `macos-26` (arm64) run `make verify` on `/usr/bin/python3` 3.9.6 and bash 3.2;
- `xcode-27` (preview, macOS 27.0.1) runs as an advisory job [devtools rec 6];
- no `-intel` labels, whose images are frozen [devtools-44];
- the pinned tools and llvm-mingw are cached and keyed by sha256;
- no Wine, D3DMetal or game jobs. The paravirtual Metal device on the runners is untested [devtools-45], and
  GPTK must never reach CI.

### 14.7 Tier B (`make verify-hw`, `tests/hw/`)

- `selftest mf`, `selftest d3d11` and `selftest d3d12` on the base tree with dxvk and builtin.
- With GPTK: the same on the assembled tree with proof, plus the negative control.
- An isolation audit: no shell-folder symlinks, no `z:`, nothing new in `~/.config`, `~/.local`, `~/.cache` or
  `~/Library/Preferences` after a run.
- An optional end-to-end port: `GAMEPORT_E2E_PATH=<game folder>` and `GAMEPORT_E2E_EXPECT=window` in an
  untracked local file. It runs the full `port` and `launch`, checks the window, and writes nothing into the
  source (sha256 baseline compared before and after, as `.evidence/preflight` does today).

---

## 15. On-hardware spike plan for the main session

Shared preamble (bash, repo root). `.spike/` is self-ignored. Every step uses throwaway prefixes under
`$S`. Commands inside tables write a shell pipe as `\|` so the Markdown table stays intact; type a plain `|`.

```bash
S=.spike/design-min; mkdir -p "$S"/{xdg/cache,xdg/config,xdg/data,gst,runs}
BASE=$PWD/.spike/rt/winecx-gptk-4.8.3/Libraries     # 4.8.3, no GPTK
ASM=$PWD/.spike/rt/winecx-4.8.3+gptk-4.0b3          # 4.8.3 + GPTK 4.0b3 (spike B)
TP=$PWD/build/testprogs
LLVM=$PWD/.tools/llvm-mingw-20261104-ucrt-macos-universal
iso() { env -i HOME="$HOME" USER="$USER" TMPDIR="$TMPDIR" LANG=en_US.UTF-8 \
  PATH=/usr/bin:/bin:/usr/sbin:/sbin XDG_CACHE_HOME="$PWD/$S/xdg/cache" XDG_CONFIG_HOME="$PWD/$S/xdg/config" \
  XDG_DATA_HOME="$PWD/$S/xdg/data" GST_REGISTRY_1_0="$PWD/$S/gst/registry.x86_64.bin" "$@"; }
mkpfx() { iso WINEPREFIX="$1" WINEDLLOVERRIDES='winemenubuilder.exe=' "$2/bin/wine" wineboot --init \
  && iso WINEPREFIX="$1" "$2/bin/wineserver" -w && mkdir -p "$1/drive_c/gameport" && cp "$TP"/gp-*.exe "$1/drive_c/gameport/"; }
```

`.spike/run-snap.sh` already starts an exe, snapshots `ps` and `vmmap` after N seconds, can run gp-winlist and
take a screenshot, quits the exe, and collects the D3DMetal log. Steps below reuse it as
`iso [VARS] .spike/run-snap.sh <wine-root> <prefix> <outdir> <snap-s> <quit-s|0> <image> <win-exe> [args]`.

### 15.A Steps that do not need the GPTK image

| Step | Commands | Expected result | Proves |
|---|---|---|---|
| A1 Pin re-check | `gh api repos/frankea/winecx-gptk/releases/tags/runtime-v4.8.3 --jq '.assets[]\|[.name,.size,.digest]\|@tsv'`; `shasum -a 256 .spike/dl/winecx-gptk-4.8.3/Libraries.tar.gz`; `cat .spike/dl/winecx-gptk-4.8.3/Libraries.tar.gz.sha256` | All three show `08ffabd7…8818` and size 479015992 | C5 |
| A2 Fallback runtime gates | `D=.spike/research/dl/dappermint-4.8.1; mkdir "$D"`; `curl -fL --proto '=https' -o "$D/Libraries.tar.gz" https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz`; `shasum -a 256 "$D/Libraries.tar.gz"`; `m=$(tar -tzf "$D/Libraries.tar.gz" \| grep -E '/x86_64-(windows/ntdll\.dll\|unix/winemac\.so)$'); echo "$m"`; `mkdir "$D/x" && tar -xzf "$D/Libraries.tar.gz" -C "$D/x" $m`; `"$LLVM/bin/llvm-objdump" -p "$(find "$D/x" -name ntdll.dll)" \| grep -c __wine_unix_call_dispatcher`; `nm -gU "$(find "$D/x" -name winemac.so)" \| grep -c _macdrv_functions` | `e8b23baf…57d7`; both counts at least 1 | C1 readiness of the fallback (static) |
| A3 Isolation | `P=$PWD/$S/pfx-iso; touch $S/stamp; mkpfx "$P" "$BASE/Wine"`; `find ~/.config ~/.local ~/.cache ~/Library/Preferences ~/Applications ~/Desktop -maxdepth 3 -newer $S/stamp 2>/dev/null`; `for d in Documents Downloads Music Pictures Videos; do l="$P/drive_c/users/crossover/$d"; [ -L "$l" ] && rm "$l" && mkdir "$l"; done; rm "$P/dosdevices/z:"`; `iso WINEPREFIX="$P" "$BASE/Wine/bin/wine" wineboot -u; iso WINEPREFIX="$P" "$BASE/Wine/bin/wineserver" -w; ls -la "$P/drive_c/users/crossover" "$P/dosdevices"`; then copy DXVK x64 `d3d11.dll` and `d3d10core.dll` into `$P/drive_c/windows/system32` and run `iso WINEPREFIX="$P" WINEDLLOVERRIDES='d3d11,d3d10core=n,b' "$BASE/Wine/bin/wine" 'C:\gameport\gp-d3d11-smoke.exe'` | `find` prints no Wine-made files; after `wineboot -u` the folders are still real folders and `z:` is gone; the smoke test passes from `C:` without `z:` | Safety rules, min-03 and min-04 in practice |
| A4 CLT-absent detection | `DEVELOPER_DIR=/nonexistent /usr/bin/python3 -I -c 'print(1)'; echo rc=$?`; `xcode-select -p; echo rc=$?` | The xcrun error and non-zero rc; the real path and rc 0 | Stage-0 detection logic (C2) |
| A5 Launcher prototype | Build `$S/Probe.app` per §10.2, launching `gameport`'s future `launch` via a stub script that runs `iso WINEPREFIX=… "$BASE/Wine/bin/wine" 'C:\gameport\gp-d3d11-smoke.exe'` with DXVK overrides; `codesign --force --sign - $S/Probe.app`; `codesign -d -r- $S/Probe.app`; `open -W $S/Probe.app`; rebuild and compare the cdhash | Window opens. Record the Dock icons and the name in the Rosetta usage notice [plat-19]. Identical rebuild gives an identical cdhash | Launcher deliverable; byte-stability |
| A6 Toolchain bump | `D=.tools/dl/llvm-mingw-20261117; mkdir -p "$D"`; `curl -fL -o "$D/l.tar.xz" https://github.com/mstorsjo/llvm-mingw/releases/download/20261117/llvm-mingw-20261117-ucrt-macos-universal.tar.xz`; `shasum -a 256 "$D/l.tar.xz"`; extract and build the 4 programs with `-Wall -Wextra -Werror` using both toolchains | `98d340bb…46aa`; both build cleanly | C5 (toolchain pin) |
| A7 Root with spaces | `P="$PWD/$S/with space/pfx"; mkdir -p "$(dirname "$P")"; mkpfx "$P" "$BASE/Wine"`, then the A3 DXVK smoke run in that prefix | Smoke test passes | Default root choice |
| A8 Cold GStreamer cost per tree | `cp -c -R "$BASE" "$S/rt-moved"`; `rm -f "$S/gst/registry.x86_64.bin"`; `time iso WINEPREFIX="$PWD/$S/pfx-iso" "$S/rt-moved/Wine/bin/wine" 'C:\gameport\gp-mf-smoke.exe'` | `result=pass`. The time shows whether Rosetta's AOT cache follows the copy (about 3 s) or not (about 2 min) | Whether every new tree needs the `selftest mf` warm-up |
| A9 msync and signatures | `iso WINEMSYNC=1 WINEPREFIX="$P" "$BASE/Wine/bin/wineserver" -p5 &`; then `iso WINEPREFIX="$P" "$BASE/Wine/bin/wine" 'C:\gameport\gp-d3d11-smoke.exe' 2>"$S/mismatch.err"`; `iso WINEPREFIX="$P" "$BASE/Wine/bin/wineserver" -k`; then all calls with `WINEMSYNC=1` | Mismatch text from perf-19 captured verbatim for `signatures.json`; consistent msync passes | Diagnose signatures; default `sync.mode` (base tree) |
| A10 Native-first load order on the base tree | Copy `$BASE/DXVK/x64/d3d11.dll` and `d3d10core.dll` into `$P/drive_c/gameport/`; `iso WINEPREFIX="$P" WINEDEBUG=+loaddll "$BASE/Wine/bin/wine" 'C:\gameport\gp-d3d11-smoke.exe' 2>&1 \| grep -i 'd3d11.dll'` | "native" for the game-folder d3d11 with no override [compat-42] | Override-risk detection (§8.1 step 8) |
| A11 Steam | Main session's running spike (`.spike/runs/steam-gptk-1`); this draft did not read it | Fold its result into §12 | Steam (optional) |

### 15.B Steps that need the GPTK image (the user's 4.0b3 is on disk; spike B covered B3, B4 and part of B5)

| Step | Commands | Expected result | Proves |
|---|---|---|---|
| B1 Licence without mounting | A 40-line `/usr/bin/python3 -I` script (prototype of `dmg.py`): read the last 512 bytes (`koly`), then `XMLOffset`/`XMLLength`, plistlib, `resource-fork` → `'RTF '` id 5002 data; sha256 of that versus `shasum -a 256 .spike/mnt/gptk-probe/License.rtf` | Equal (`5abb2d05…18c8`) [gptk-29] | §6.2 design; licence shown before mount |
| B2 diskutil mount | `diskutil eject .spike/mnt/gptk-probe` (ends the old spike mount); `mkdir -p $S/mnt; diskutil image attach --readOnly --nobrowse --mountPoint "$PWD/$S/mnt" ~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg </dev/null; echo rc=$?`; `ls "$S/mnt"`; `diskutil eject "$PWD/$S/mnt"` | rc 0 with no SLA prompt (or record the actual behaviour) | gptk open q1; §6.3 |
| B3 Copy semantics (redo) | `ditto --noqtn "$S/mnt/redist/lib/" "$S/gptk-copy/"`; `xattr -lr "$S/gptk-copy" \| grep -c com.apple.quarantine`; `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' "$S/gptk-copy/external/D3DMetal.framework"; echo rc=$?`; same for `com.apple.libd3dshared` | count 0 (plain ditto gave 34 [plat-26]); rc 0 | §6.4; quarantine rule |
| B4 Tree assembly (redo) | `cp -c -R "$BASE" "$S/tree"`; `ditto "$S/gptk-copy/" "$S/tree/Wine/lib/"`; nvngx step; `(cd "$S/gptk-copy" && find . -type f -exec shasum -a 256 {} + \| sort) > $S/a.txt`; same under `"$S/tree/Wine/lib"` restricted to those paths > `$S/b.txt`; `diff $S/a.txt $S/b.txt`; `find "$S/tree/Wine/lib/wine/x86_64-unix" -type l -lname '../../external/libd3dshared.dylib' \| wc -l` | No diff; 8 symlinks (7 + nvngx.so) | §6.5; "unmodified" |
| B5 Test programs with proof | `P=$PWD/$S/pfx-asm; mkpfx "$P" "$S/tree/Wine"`; `iso .spike/run-snap.sh "$S/tree/Wine" "$P" "$S/runs/d3d12" 5 0 gp-d3d12-smoke.exe 'C:\gameport\gp-d3d12-smoke.exe' --seconds 10`; `grep -c 'D3DMetal.framework/Versions/A/D3DMetal' $S/runs/d3d12/vmmap.txt; grep -E '^(adapter\|vendor_id\|device_id\|feature_level\|readback_ok\|result)=' $S/runs/d3d12/wine.out`; repeat for d3d11; negative control: the same exes on `$BASE/Wine` in A3's prefix | count ≥ 1, `AMD Compatibility Mode`, `0x1002`, `0x66af`, FL 12_1 and 11_1, `readback_ok=1`, `result=pass`; the base tree shows `Apple M6`, `0x106b` and count 0 | C1, C4 (test programs), §14.5 proof |
| B6 libd3dshared variable | B5 and B8 again with `CX_APPLEGPTK_LIBD3DSHARED_PATH="$S/tree/Wine/lib/external/libd3dshared.dylib"` added to `iso` | Same pass, or a documented difference | Default of `d3dmetal.libd3dshared_path` [rt rec 5] |
| B7 msync on D3DMetal | B5 and B8 with `WINEMSYNC=1` on every call, in a fresh prefix | Pass with no sync errors | Default `sync.mode` |
| B8 Example game main menu | Grant Screen Recording to the terminal; check with `osascript -l JavaScript -e 'ObjC.import("CoreGraphics"); $.CGPreflightScreenCaptureAccess()'` (expect true [plat-38]); warm up first: `cp "$TP"/gp-*.exe .spike/pfx/game-gptk/drive_c/gameport/; iso WINEPREFIX="$PWD/.spike/pfx/game-gptk" "$ASM/Wine/bin/wine" 'C:\gameport\gp-mf-smoke.exe'` (expect `result=pass`); then `iso SPIKE_SCREENSHOT=1 SPIKE_WINLIST='C:\gameport\gp-winlist.exe' .spike/run-snap.sh "$ASM/Wine" "$PWD/.spike/pfx/game-gptk" "$S/runs/game-menu" 90 120 'Desperados III.exe' 'C:\Games\Desperados 3 Demo\Desperados III.exe' -screen-fullscreen 0 -screen-width 1280 -screen-height 720 -logFile 'C:\gameport\logs\Player.log'` | `screenshot.png` shows the main menu (the user confirms); winlist shows `UnityWndClass` visible; vmmap shows D3DMetal | **C4** (the missing observation); unity open q1 |
| B9 Override on the assembled tree | Put `$BASE/DXVK/x64/d3d11.dll` next to `gp-d3d11-smoke.exe` in `$P/drive_c/gameport/`; run without any override; then `iso WINEPREFIX="$P" "$S/tree/Wine/bin/wine" reg add 'HKCU\Software\Wine\AppDefaults\gp-d3d11-smoke.exe\DllOverrides' /v d3d11 /d b /f` and run again | Without the override, `adapter=Apple M6` (DXVK native wins); with `d3d11=b`, `AMD Compatibility Mode` | §8.1 step 8 and `graphics.dll_overrides` |
| B10 Tree switch and rollback | Prefix from A3 (created on base): run the B5 d3d11 smoke with `"$S/tree/Wine/bin/wine"`, then again with `"$BASE/Wine/bin/wine"` plus DXVK overrides | D3DMetal identity, then `Apple M6`; no prefix-update dialog or `wineboot -u` | §6.6 switch and rollback without new bottles |
| B11 D3DMetal cache naming | `ls "$(getconf DARWIN_USER_CACHE_DIR)/d3dm/"` after B5 and B8 | Folder names recorded, for example the exe base name | Uninstall cleanup [perf open q9] |
| B12 Steam on the assembled tree | Main session's Steam spike, repeated on the assembled tree with §12 step 5 scoping | Sign-in window visible and stable for 30 s | Steam (optional) |

---

## 16. Risks and open questions

### 16.1 Risks

| Risk | Impact | Mitigation |
|---|---|---|
| **The free runtime rests on one maintainer chain.** dappermint publishes and frankea mirrors. Its scripts are unlicensed and its releases are not immutable [rt-17, rt-18, min-01]. | The pin's source could disappear or change. | sha256 pins; archives kept in `cache/downloads`; fallback pin (#2); the degraded DXVK and vkd3d path; documented rebuild from CrossOver sources. Their scripts cannot be forked (no licence). |
| **Stale build inputs.** nixpkgs 25.05 is closed, and x86_64-darwin is dropped in 26.11 [rt-16]. | Future runtime builds may stall. | Watch the releases; the pins carry `verified` records. |
| **Rosetta's future.** Rosetta is general-purpose only through macOS 27; 28 keeps a games subset [plat-19, gptk-27]. Wine and D3DMetal are x86_64-only [rt-41, perf-17]. | The whole stack may stop on macOS 28. | doctor warns on 28. Open question: does Wine count as a "legacy game"? |
| **GPTK is a beta.** "4.0b3" may name two builds, and Apple re-publishes DMGs under the same name [gptk-25, gptk-10]. | Silent content changes. | The build ID uses SourceVersion and BuildVersion; `gptk-builds.json` hashes; never key on file names. |
| **libd3dshared patches Wine's unix-call and entry-point tables** [rt-40]. | A Wine bump can break D3DMetal. | Bottles stay on their pair; Tier B on every pin bump; rollback. |
| **The main menu has not been observed (C4).** | The C4 pass is incomplete. | Spike B8. |
| **CLT Python 3.9.6 is end-of-life upstream** [min-14]. | Bugs and security fixes depend on Apple. | Stdlib only; code valid on 3.9 and later; untrusted files parsed with bounded `struct` code; plistlib only on the DMG trailer and Info.plist. |
| **TCC attribution for script-based launchers is unknown.** | Prompts may name bash or Terminal. | Spike A5; compiled-stub fallback. |
| **Apple's d3d10.dll on the assembled tree** [gptk-43]. | D3D10 games break there. | D3D10 goes to the base tree with DXVK; optional D3D10 smoke test as a follow-up. |
| **Steam on 4.8.3:** the P2P assert [stores-23] and #403 [rt-35]. | The secondary route is flaky. | Opt-in beta pin; best-effort label. |
| **The DMG licence is not enforced by the mount tools** [plat-32]. | Licence acceptance could be skipped. | The tool shows and records it itself; deny rules keep Claude from passing the flag. |
| **D3DMetal's CoreAnalytics link** [perf-n14] (inference: analytics). | Conflicts with "no telemetry" expectations. | README disclosure; gameport adds none. |
| **The target Mac runs a macOS 27.3 beta** [platform summary]. | Behaviour may change at release. | Re-run Tier B on the release build. |
| **Name collision** with "gameport" [devtools-32, devtools-33, devtools-34]. | Confusion. | The user decides before the first public commit ("bottlesmith" was clear [devtools-35]). |
| **The Python `.gitignore` template** [min-17]. | Sources silently untracked. | Replace it in the scaffold commit. |
| **The shell-folder fix relies on Wine not relinking existing folders** [min-04]. | Leaks into `~/Documents`. | `bottle check` before every launch; spike A3. |
| **Unity's shared-texture video path on D3DMetal is unknown** [unity summary]. | Black videos in other Unity titles. | The data-driven boot-video remedy; per-title recipes. |
| **MoltenVK is deprecated by Khronos** [perf-35]. | The DXVK fallback ages. | A v2 option if needed; DXMT is already in the runtime. |
| **The GPTK image has no license-free install route.** | It always stays a hands-on step. | Clear exit 13 and README steps. |

### 16.2 Open questions (for the judge or the user)

1. **Homebrew.** The brief lists Homebrew as part of the environment. This draft makes it opt-in
   (`--with-homebrew`), because no default feature needs it (D5). Does the user accept that?
2. **Helpers at setup.** Should setup build them by default (125 MB download, deleted afterwards), or only on
   first need? This draft says by default, with `--no-helpers`.
3. **Two defaults set from measurements rather than the perf topic's suggestions:** `sync.mode` none and
   `cpu.advertise_avx` off. B7 and an A/B run decide.
4. **Launcher location** `~/Applications/Gameport/`. Is that acceptable outside the root, given that it is
   recorded and removed by uninstall?
5. **CrossOver adapter.** Defer to a later phase (this draft), or include it in v1 for owners?
6. **Do the main session's Steam spike findings** (task b0zpgnqqm) need core fonts or VC++ in the Steam bottle?
7. **`diskutil image attach` and the SLA** (B2); a nested full-toolkit image (gptk-06 unverified).
8. **Does auto mode keep `Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport *)` allow rules,** and do they match
   when the checkout path contains spaces [claudecode open q1, q3]?
9. **Does an AskUserQuestion answer keep the skill's `allowed-tools` grant** for the rest of the turn
   [claudecode-57, unverified]?
10. **Cold-cache cost of a new tree** (A8): run `selftest mf` per tree, or only per runtime?
11. **Which shortcut locations do Inno and NSIS installers use inside a prefix** (A3/installer test)?
12. **Agility SDK titles** that ship `D3D12\D3D12Core.dll`, given that GPTK brings its own d3d12core
    [compat-53, compat open q2].

---

## Assumptions (defaults chosen in this draft)

- **Fallback choice:** dappermint 4.8.1 is the D3DMetal fallback because it is the same packaging, so it adds
  no code. It is not independent of the primary's maintainers.
- **Backends:** v1 ships three (d3dmetal, dxvk, builtin). DXMT and the CrossOver adapter come later.
- **Windows dependencies:** only bundled or user-supplied redistributables in v1. No floating Microsoft
  permalinks (min-13).
- **Root:** default `~/Library/Application Support/gameport`. Overrides: `--root`, then `GAMEPORT_ROOT`.
- **Licences:** every licence (GPTK, Rosetta, installer EULAs, Steam) needs a prompt or a user-typed flag.
  Claude never passes one.
- **MSI detection:** the OLE compound-file magic is a standard file signature (inference, not fetched today).
  Installer `.lnk` locations are an assumption until A3 checks them.
- **Example recipe:** it uses the example game only as illustration. Nothing in code or rules names it.
