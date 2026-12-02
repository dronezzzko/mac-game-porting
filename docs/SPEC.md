# gameport requirements specification

Date: 2026-11-18, amended on 2026-11-19 after the stage 3 review and the Tier B runs. This file says what gameport
must do and how each requirement is checked; DESIGN.md says how it is built, and FACTS.md holds the evidence.
Sources, highest precedence first:
1. The user's task text: every objective, default, deliverable, constraint, tier and acceptance criterion is below.
2. `docs/research/DESIGN.md`, whose "Main-session reconciliation" block (O1-O5) overrides the rest: the name is
   `gameport` (read every "bottlesmith" there as "gameport", O1), licence flags follow O2, skill invocation O3,
   deny rules O4, and the Steam route reached its sign-in window (O5).
3. Facts: every ID such as `gptk-36` is a row of `docs/research/FACTS.md`, which collects the rows of
   `docs/research/topics/*.md`, the judge's checks (`judge-NN`, DESIGN Appendix A), the draft lookups (`rel-`,
   `min-`, `exp-`, DESIGN Appendix B) and today's measurements from spike-notes.md (`spike-NN`). "gptk rec 13" is
   recommendation 13 of a topic file, and "open question N" is one of its open questions. PROGRESS means
   `docs/PROGRESS.md`.

`§N` alone is a DESIGN.md section, "this spec §N" one here; `<root>` is the state root and `<id>` a game id. Tiers:
**A** anywhere, no side effects (`make verify`); **B** target Mac, no credentials (`make verify-hw`, R-VER script
steps); **C** needs the user (`docs/ACCEPTANCE.md`); **review** is a cold start, skill trial or reviewer.

## 1. Purpose and scope

gameport is an open-source repository built around Apple's Game Porting Toolkit (GPTK) 4. It lets the user, and
anyone who clones it, (1) set up a Mac with one command and (2) invoke a Claude Code skill that asks for the path to
a Windows game they own and takes it from "files on disk" to "launches from Finder". "Port" means installing and
running unmodified retail Windows games through GPTK's evaluation environment (Wine plus Apple's D3DMetal), not
rewriting a game's source code. The unhappy paths (a missing or wrong game path, no GPTK image, no Rosetta, a
Gatekeeper block, a failed installer, a black screen on launch) get the same care as the happy path (this spec §5.5).

| In scope | Rule |
|---|---|
| Name | `gameport` for the command, the repository and the skill prefix. It is kept because it collides with no existing command or formula (devtools-32, O1); rename only on such a collision |
| Form | a CLI plus Claude Code skills; no GUI app |
| Runtime | free and scriptable by default: the pinned frankea/winecx-gptk runtime-v4.8.3 (Wine 11.19 with CrossOver's macOS patches; rt-13, rt-14) plus the user's own GPTK 4 libraries. CrossOver is an optional backend for people who already have it (R-RT-17) |
| Game input | always a local path the user supplies: a folder holding the game's Windows files, or an installer file. With no path the tool asks; it never searches the disk for games |
| Store clients | installing a store client into a bottle, Steam first, is a secondary, best-effort route, labelled so |
| Target | macOS 27 on Apple silicon. The target Mac is an Apple M6 with 32 GB on macOS 27.3 build 26C5035r (spike-01, spike-03), a beta release (plat-20; §16 risk 14) |
| Licence and git | the repository licence is MIT. Git stays local: commits at green milestones; remotes, pushing and publishing belong to the user |

**Out of scope:** source-level porting (Apple's own skills cover it, R-DOCS-01), anti-cheat or DRM workarounds,
virtual machines, cloud gaming. The docs name virtual machines and cloud gaming as alternatives for games that cannot
run (R-DOCS-02).

## 2. Glossary

| Term | Meaning |
|---|---|
| root | The one folder holding all gameport state (`<root>`): `~/Library/Application Support/gameport` by default, or `--root DIR`, `GAMEPORT_ROOT`, or `setup --root DIR` (§4.1, O1) |
| runtime | A pinned, verified, read-only Wine build fetched from its upstream release. It holds no Apple files (rt-17). The default is winecx-gptk 4.8.3, Wine 11.19 with CrossOver's macOS patches (rt-13, rt-14) |
| engine | One runtime plus one imported GPTK build, named `<runtime-id>+<gptk-id>`: an APFS clone of the runtime with Apple's `redist/lib` laid over it unmodified. `<runtime-id>+none` is the runtime alone, used while no GPTK is imported (§6.4) |
| bottle | One isolated Wine prefix per game (and one per store client) under `<root>/bottles/<id>/`, pinned to one engine, with its own logs, change ledger and snapshots. It holds the game's saved games (spike-62, spike-165; §7.1) |
| recipe | A declarative JSON file per game (`gameport.recipe/1`) that says how to install and run it: settings, DLL overrides, file fixes, verdict, verification and history. It holds no game content, credentials or personal paths (§10.1) |
| launcher | A double-clickable macOS app in `~/Applications/Gameport/` that starts one game through the CLI and reports failures in alerts (§10.2) |
| hands-on step | A step only the user can do: an administrator password, Apple's CLT dialog, an Apple sign-in to download GPTK, a licence, a macOS privacy or Gatekeeper dialog, a store sign-in or two-factor code, an installer window, confirming what is on screen. The tool stops with a code in 10-26, says exactly what to do, and resumes on the next run (§5.3) |
| backend | The Direct3D implementation a game runs on: `d3dmetal` (Apple's D3DMetal; 64-bit D3D11 and D3D12, gptk-42), `dxvk` (DXVK 1.10.3 over MoltenVK; D3D10 and D3D11, perf-35), `wined3d` (Wine's OpenGL path; D3D9 and older), `dxmt` (experimental, only when named). Without GPTK, D3D12 runs on Wine's builtin vkd3d (§8.3, §9) |
| example game | The user's GOG build of the Desperados III demo, used for Tier B and Tier C. Nothing outside its recipe may be specific to it |

## 3. Requirements

Each row: one testable statement, the DESIGN section implementing it ("none": see this spec §6.4), and its tier.

### 3.1 Bootstrap (R-BOOT)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-BOOT-01 | `./setup` is the single command that takes a copied or cloned checkout on macOS 27 (Apple silicon) to a working environment: Command Line Tools, Rosetta 2, Homebrew, the pinned Wine runtime, the GPTK libraries from the user's image, winetricks, the Windows test programs and the launcher binary, ending with a passing `bin/gameport doctor` | §5.5, §3.1 | B; A for root steps (this spec §6.3) |
| R-BOOT-02 | Stage 0 (`./setup`, `bin/gameport`) assumes nothing a fresh Mac lacks: it is POSIX sh (`#!/bin/sh`, `set -eu`, no bashisms), calls base-OS tools by absolute path only (plat-30), passes `shellcheck -s sh`, `/bin/sh -n` and `/bin/dash -n`, and its tests pass under `/bin/sh`, `/bin/dash` and `/bin/bash` (judge-05, judge-14) | §2.2, §14.2 | A |
| R-BOOT-03 | Python runs only after the CLT step, found through `xcode-select -p` and never through the `/usr/bin/python3` shim (plat-13); it must be 3.9 or later, uses the standard library only and starts with `-I -B`; `GAMEPORT_PYTHON` may name another Python 3.9+ | §2.2, O1 | A |
| R-BOOT-04 | Every mutating step runs probe, plan, apply, verify, record, and a step whose probe finds it done and verified is skipped, so a second `./setup` runs no apply and leaves the manifest and the root unchanged apart from its own log and journal | §5.1 | A, B |
| R-BOOT-05 | `./setup --dry-run` prints stage 0's and stage 1's plans, runs no mutating step and exits 0; `--check` exits 3 while work is pending, NEEDS_GPTK_IMAGE (13) when the only pending work is a GPTK import and no image is there, and 0 when none is. A `--gptk PATH` that names no GPTK image shows in both as the code setup would stop with before its first step (such as 30 when nothing is there, or 54 when it is not a GPTK image), and a real run stops with that code before its first step, writing nothing to the root | §5.1, §5.5, §6.6 | A, B |
| R-BOOT-06 | In non-interactive mode (`--non-interactive`, or no TTY on stdin) no command prompts or waits for input: each answer it would need ends the run with that answer's own code in 10-26 and the exact command to run | §5.1 | A |
| R-BOOT-07 | An interrupted run resumes at the first step that is not done; SIGINT detaches images, releases locks, marks the journal and exits 130 (SIGTERM 143) | §5.1 | A |
| R-BOOT-08 | Setup exits 40 when the Mac is not arm64 or runs macOS older than 15.0 (gptk-28), or when run as root; on macOS 28 or later it warns that Rosetta is kept only for games (plat-19) | §5.5 | A |
| R-BOOT-09 | A missing CLT is installed only through Apple's `xcode-select --install` dialog, so the user accepts Apple's licence in Apple's own panel (plat-14); setup polls every 10 s for up to 30 min, exits 11 when non-interactive or while the dialog is open, and 26 without a desktop (Aqua) session | §5.5, D7 | A |
| R-BOOT-10 | Rosetta is checked on every run with the three plat-18 checks, because a macOS upgrade can remove it (plat-16); a missing Rosetta is installed with `softwareupdate --install-rosetta --agree-to-license` (plat-17) only after the user's acceptance, at ./setup's prompt, which says where Apple lists its licences, or with the `--agree-rosetta-license` flag the user typed (this spec §5.4), otherwise 12; still missing afterwards gives 41 | §5.5, §3.1 | A |
| R-BOOT-11 | An existing `/opt/homebrew/bin/brew` is adopted; otherwise the pinned Homebrew.pkg 7.0.14 is downloaded with curl and installed only after its size and sha256 match `data/pins.json`, `pkgutil --check-signature` shows Developer ID Installer with Team ID 927JGANW46 and `spctl -a -t install` exits 0 (plat-12, plat-44, judge-03); `--no-homebrew` opts out, `config.json` records it and later runs keep it (stage 0 reads it with plutil, build-180) until `--with-homebrew` | §3.1, §5.5, D6 | A |
| R-BOOT-12 | Admin rights are sought only while a root step is pending: a non-member of group admin gets 46 (plat-34); without cached credentials (`sudo -n true`, plat-33) an interactive run asks once with `sudo -v` in that terminal (plat-52), and a non-interactive run uses `SUDO_ASKPASS` or exits 10. Only stage 0 runs sudo: a Tier A test fails if any module of the Python package builds an argv that starts with sudo (`tests/unit/test_rosetta.py`) | §5.5 | A |
| R-BOOT-13 | Every download outside Homebrew (runtime, Homebrew.pkg, llvm-mingw, SteamSetup.exe, dev tools) has its URL, size and sha256 in `data/pins.json` or an allowlist, is fetched over https with curl (never urllib, devtools-38) and is used only when size and sha256 match; a mismatch deletes the partial file and exits 51, and a network failure keeps it for resume and exits 50 | §3.1, §3.2, §3.4 | A |
| R-BOOT-14 | Homebrew use is limited to homebrew/core, with no third-party tap, so there is no tap to pin (plat-06, plat-08); gameport's brew calls set `HOMEBREW_NO_AUTO_UPDATE=1`, `HOMEBREW_NO_INSTALL_UPGRADE=1` and `HOMEBREW_NO_ANALYTICS=1` (plat-54, judge-18); the winetricks version is recorded and doctor reports drift; setup pins the winetricks it installs (`brew pin`, plat-09), so `brew upgrade` leaves it at that version, and uninstall takes that pin off again, also when it keeps the formula (build-125); a winetricks that was already installed is adopted and never pinned (DECISIONS D-42) | §3.1, D6 | A |
| R-BOOT-15 | Each step that installs or adopts something appends an entry to `<root>/manifest.json` (schema `gameport.manifest/1`) only after its verify passes, marks adopted items `preexisting: true`, writes home-folder paths as `~`, and records every owned path outside the root | §4.4 | A |
| R-BOOT-16 | `gameport uninstall` (or `./setup --uninstall`) prints its removal plan from the manifest (`--dry-run` stops there with 0) and, after confirmation, removes every entry the manifest marks owned (Homebrew formulae only with `--remove-brew-formulae` and only when nothing else uses them), keeps bottles unless `--delete-games` is confirmed per bottle, and exits 0, or 95 with what is left. It also takes off the pin setup put on winetricks and removes ./setup's stage-0 note (this spec §6.4); in the root's `bin/`, `cache/` and `games/` it removes only gameport's own entries, its plan names each game record (`games/<id>`) and anything that is not gameport's (in `bottles/`, a folder without `bottle.json`), which stays, and `layout.json` goes last, or stays while anything that is not gameport's stays, so every command still runs in that root | §4.5 | A, B |
| R-BOOT-17 | Uninstall never touches Homebrew itself, the CLT, Rosetta, CrossOver, Whisky bottles, Steam libraries, other Wine prefixes, the GPTK image or source game folders, and prints where each one's own removal steps are | §4.5 | A |
| R-BOOT-18 | After an uninstall, `./setup` reinstalls to a passing `bin/gameport doctor` | §4.5 | B |

### 3.2 Runtime management (R-RT)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-RT-01 | The default runtime is frankea/winecx-gptk runtime-v4.8.3 `Libraries.tar.gz`, fetched from its upstream release (or the byte-identical frankea/Whisky v4.8.3 mirror) and accepted only when size and sha256 match its pin (rt-13); it is then extracted, recorded with per-file hashes and made read-only | §1.3, §3.1 | A, B |
| R-RT-02 | A runtime is pinned or installed only if its `ntdll.dll` exports `__wine_unix_call_dispatcher`, its `winemac.so` exports `_macdrv_functions` (gptk-19, gptk-20, gptk-46), and its GStreamer has `libgstisomp4` plus an H.264 and an AAC decoder; otherwise 56 | §3.1, §3.4 | A, B |
| R-RT-03 | GPTK comes only from the user's own image: a `.dmg`, a mounted volume or a folder holding `redist/lib`, given as `gameport gptk import PATH` or `setup --gptk PATH`; without a path the tool looks only at mounted volumes named `/Volumes/Evaluation environment for Windows games*` and the top level of `~/Downloads` (`Evaluation_environment_for_Windows_games_*.dmg`, and `Game_Porting_Toolkit_*.dmg` best effort; gptk-05, gptk-06), never recursively | §6.1 | A |
| R-RT-04 | Several candidate images make an interactive run ask and a non-interactive run exit 22 with the list; a Safari `.download` partial gives 54; a Files & Folders denial on `~/Downloads` gives 16 (plat-36) | §6.1 | A |
| R-RT-05 | Before anything is mounted or copied, the licence is read (from the DMG's UDIF trailer, or `License.rtf` for a folder or volume; gptk-29, judge-13), shown, written to `<root>/cache/gptk-license-<sha>.txt` and accepted only as this spec §5.4 allows; without acceptance the import exits 14 and copies nothing | §6.2, O2 | A, B |
| R-RT-06 | The image is attached read-only at a private mount point with `diskutil image attach --readOnly --nobrowse --mountPoint`, falling back to hdiutil (plat-31, gptk-47, judge-10), and is always detached afterwards (`diskutil eject`, else `hdiutil detach`); an attach failure gives 55 | §6.3 | A, B |
| R-RT-07 | Nothing is imported unless, on the volume, the layout matches (gptk-12, gptk-13), `CFBundleShortVersionString` starts with `4.` (gptk-25), `codesign --verify --strict -R` passes with `identifier "com.apple.D3DMetal" and anchor apple` on the framework and `identifier "com.apple.libd3dshared" and anchor apple` on the dylib (gptk-22, gptk-23), every Mach-O is x86_64 (gptk-26) and lies inside the framework or the dylib, and no link leads out of `redist/lib` (links resolved as the kernel resolves them, chains included, build-135); a signature failure or native code outside the two signed components gives 52, and a layout, version or link failure 54 | §6.3 | A, B |
| R-RT-08 | Every imported file's sha256 is compared with `data/gptk-builds.json`: a known build imports whole; any other 4.x build (an id not on record, or one whose files differ) imports with a recorded warning that names the differences and brings only Apple's documented layout (gptk-12, gptk-13); the warning names the first five entries it leaves out and how many more there are, and import.json's `not_imported` records the first 20; a major version other than 4 is refused with 54 | §6.3, §3.4 | A |
| R-RT-09 | The copy is made with `ditto` into staging (symlinks kept, Apple's three RTF notices included, gptk-31), stripped of the entries the import leaves out, verified again (hashes, symlinks, `codesign -R`; 89 on a mismatch), cleared of `com.apple.quarantine` only after that verification (plat-26), made read-only and published by a rename. A known build must carry the three notices as `data/gptk-builds.json` records them (gptk-08; 54 otherwise), and they travel with every copy: `gptk/<id>/docs/`, each engine's `apple-notices/`, and a bottle's `prefix/apple-notices/` while Apple's MetalFX DLLs are placed there. A lost or changed notice fails `gptk verify` and doctor with 89; a re-import restores the GPTK copy's, and `gptk verify --repair` an engine's without assembling it again; restoring an engine's notices, or assembling it again, also brings them into each bottle that holds Apple's DLLs from it, under that bottle's lock (a busy bottle is skipped with a warning) | §6.3 | A, B |
| R-RT-10 | Apple's files are used unmodified: an engine is an APFS clone of the runtime with `redist/lib` laid over it byte for byte, the MetalFX names made as Apple's Read Me says (a byte-identical `nvngx.dll`, a symlink `nvngx.so`; gptk-15), every `x86_64-unix/*.so` kept a symlink, and no file patched, re-signed or replaced (gptk-32); a check confirms byte identity and `codesign -R` in place | §6.4 | A, B |
| R-RT-11 | An engine becomes `verified`, and eligible as the default, only after the D3D11 and D3D12 self-tests pass with both D3DMetal proof signals (§11.4); a failing engine is kept as `unproven` and the step exits 85 | §6.4, §11.4 | B |
| R-RT-12 | Runtimes, GPTK builds and engines live side by side in separate folders, any number at once; `gameport gptk list` and `gameport runtime list` show each one's version, source, build, self-test result and the games using it | §6.5 | A |
| R-RT-13 | Switching is one command: `gameport gptk use ID` or `gameport runtime use ID` changes only the default for new games (self-test first, then an atomic config write and a history entry); with `--game ID` it moves one game after an APFS snapshot of its prefix, assembling the engine if needed but running no self-test (prove a new engine first with `selftest all --engine <id>`), and refuses with 92 while that game runs | §6.5 | A, B |
| R-RT-14 | Rollback is one command: `gameport gptk rollback` or `gameport runtime rollback` (optionally `--game ID`) re-applies the previous history entry for that scope, restores the snapshot when the runtime differs, and exits 96 when there is no earlier entry; a `--game` rollback that restores the snapshot asks for the game's id first and, without a terminal, exits 20 naming `gameport game undo <id> --confirm <id>` (R-SAFE-08) | §6.5 | A, B |
| R-RT-15 | A pin bump or a new default never changes an existing bottle, which keeps its own engine pin; `remove ID` exits 94 while anything uses ID and needs confirmation (20) | §3.4, §6.5 | A |
| R-RT-16 | Without an imported GPTK, setup, port, launchers and doctor behave exactly as this spec §5.1 defines | §6.6 | A, B |
| R-RT-17 | A user who already has CrossOver can use it as an optional backend through its own command-line tools, with `CX_BOTTLE_PATH` inside the root and nothing written into CrossOver.app (rt-28) | §1.3 F3 (later phase) | B |

### 3.3 Porting by path (R-PORT)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-PORT-01 | `gameport port [options] -- PATH` and `gameport inspect -- PATH` take exactly one path as an argument after `--`, so a path that starts with `-` is still a path | §5.1, §5.2 | A |
| R-PORT-02 | With no path at an interactive TTY, `port` and `inspect` ask with the prompt in this spec §5.2 and accept a typed, pasted or Finder-dragged path | §5.4 | A, B |
| R-PORT-03 | With no path in non-interactive mode, `port` and `inspect` exit 21 with "Pass the game folder or installer: drag it from Finder"; an invalid path exits with its cause's own code (30-34, 22, 24 or 16) and a message that lists the readings tried | §5.3, §5.4 | A |
| R-PORT-04 | Path input follows this spec §5.2, and every row of the path matrix in `tests/unit/test_paths.py` passes on real temporary folders | §5.4, §14.3 | A |
| R-PORT-05 | Neither the CLI nor any skill globs, lists a parent folder or searches the disk for games; the only places read are the path the user gave and, for GPTK, the two fixed places in R-RT-03 | §5.4, §6.1, §13.1 | A, review |
| R-PORT-06 | Inspection never writes to or executes anything from the game folder: it walks at most 200,000 entries to depth 12 within a time budget, never follows a symlink out of the tree, and opens files read-only | §8.1 | A |
| R-PORT-07 | Inspection reports the main executable (ranked by `data/main-exe.json`; a lead under 15 points asks, or exits 22 with `choices`), its machine and 32- or 64-bit format, the engine (`data/engines.json`), Direct3D and other graphics imports and delay imports (compat-39) and the graphics DLLs those files name without importing (D-40), bundled redistributables, the installer type, and store-client, DRM and anti-cheat markers, as `gameport.inspect/1` JSON plus a five-line summary | §8.1, §8.2, §8.6 | A |
| R-PORT-08 | The verdict (blocked, online-broken, per-title, needs-store or info) is shown before any bottle exists; a blocked game exits 35 with the reason in plain words and no bypass (compat rec 3, compat rec 4); AWACY data is labelled "Linux status" (compat-02) | §8.5 | A |
| R-PORT-09 | `backend: auto` follows the §8.3 table: 64-bit D3D11 or D3D12 goes to d3dmetal when GPTK is imported; a `d3d10.dll` import goes to DXVK on the `+none` engine (gptk-43); D3D9, D3D8, ddraw or OpenGL go to wined3d; a 32-bit game goes to DXVK x32 or wined3d (gptk-42); ARM64, 16-bit or DOS executables exit 38; dxmt is used only when named | §8.3 | A |
| R-PORT-10 | `port` shows its plan before changing anything (source, copy or in-place mode, bytes, bottle, engine, backend, verdict); `--plan-only` stops there, and a non-interactive run without `--yes` exits 3 | §5.1, §5.3, §13.2 | A |
| R-PORT-11 | Each game gets its own bottle, made with the §7.3 environment, `XDG_*` folders and shell folders inside the bottle (`user-dirs.dirs`), `z:` removed and winemenubuilder disabled; every symlink under `prefix/drive_c` and `prefix/dosdevices` resolves inside the bottle (only a recorded in-place `g:` excepted), else 80 with the links listed | §7.1, §7.2 | A, B |
| R-PORT-12 | The game is copied by default with `cp -c -R` (an APFS clone on the same volume) after a free-space check (44), validated by file count and total bytes (36) and checked against the isolation rule before it is renamed into place (80 removes the partial copy, so a rerun copies again); `--in-place` instead maps a `g:` drive to the source, and the plan warns that the game itself may write there | §7.4 | A, B |
| R-PORT-13 | An installer (Inno Setup, NSIS, MSI or unknown) runs from a clone inside the bottle with its own window by default (outside the desktop (Aqua) session that gives 26 before the installer starts); without a TTY the run detaches and exits 19 and `gameport port --resume <id>` continues; success means a new main executable; failure gives 81 and a passed deadline 86 | §7.5 | A |
| R-PORT-14 | A source inside another Wine prefix (an ancestor holding `system.reg` and `dosdevices`) or a `steamapps/common` folder exits 24 unless `--allow-foreign-source` is given, and is then still copied; so does a folder holding links that lead out of it, which `--allow-foreign-source` leaves out of the copy. Links are resolved as the kernel resolves them: chains are followed, at most 32 links (build-135), and a dangling or looping link counts too | §5.4, §7.2 | A |

### 3.4 Game lifecycle (R-GAME)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-GAME-01 | Bottles are managed with `gameport game list`, `show`, `snapshot`, `restore` and `delete ID`; delete needs a TTY confirmation or `--confirm ID` and otherwise exits 20 | §5.2 | A |
| R-GAME-02 | `gameport game deps ID add VERB` accepts only the allowlist in `data/deps.json` (corefonts, vcrun2022, d3dcompiler_47, cjkfonts), prefers the game's bundled VC++ installer (compat-38), snapshots the prefix first, records "undo = restore snapshot", exits 82 on failure, and never installs DirectX setup, `mf` or native mfplat (compat-37, unity rec 6); a verb that comes under a licence (Microsoft's, for corefonts, vcrun2022 and d3dcompiler_47; build-98 to build-101) is installed only after the user accepts it as this spec §5.4 says, otherwise it exits 25 with nothing changed | §7.6, O2 | A, B |
| R-GAME-03 | `gameport game set ID KEY=VALUE` takes exactly one key per call (two give 2) and records before and after in the bottle's ledger; `gameport game undo ID` reverts the last change, and an undo that puts a snapshot back (a `game deps` install, a switch to another runtime, a `game restore`) first needs the typed id or `--confirm ID` (R-SAFE-08) | §5.2, §9 | A |
| R-GAME-04 | The settings map as follows: `hud.enabled` to `MTL_HUD_ENABLED=1` (perf-01); `sync` to `WINEMSYNC=1` or unset (perf-18); `d3dmetal.metalfx` to `D3DM_ENABLE_METALFX=1` plus the Read Me's reversible copy of `nvngx.dll` and `nvapi64.dll` into `system32` (gptk-15, gptk-36); `d3dmetal.frame_generation` as this spec §6.1 says; `d3dmetal.raytracing` to `D3DM_SUPPORT_DXR` (gptk-36); `cpu.advertise_avx` to `ROSETTA_ADVERTISE_AVX=1`, off meaning unset (perf-15, perf-16); `windows.version` to `Version` under `AppDefaults\<exe>` (perf-25); `dll_overrides.<dll>` to `AppDefaults\<exe>\DllOverrides` (perf-21) | §9 | A, B |
| R-GAME-05 | A `D3DM_*` setting is offered only when its name is present in the imported D3DMetal binary | §6.3, §9 | A |
| R-GAME-06 | Launch-scope variables reach only the game process, never the whole bottle (stores-21); `WINEMSYNC` has one value for every Wine call in a bottle and changes only after `wineserver -k` (perf-19); a polluted host environment never reaches a Wine call | §7.3, §9 | A |
| R-GAME-07 | Every launch writes `bottles/<id>/logs/<UTC>/` (`launch.json` with argv, engine, settings hash and environment keys only, `wine.log`, the engine log when engine data defines one, window and process lists), keeps the newest 10, and `gameport game logs ID` shows them | §10.2 | A |
| R-GAME-08 | `gameport game launch ID --diagnose` followed by `gameport game diagnose ID` matches `data/signatures.json` (each signature has a fixture log and a test) and returns at most one proposed change | §11.1, §11.2, §11.3 | A |
| R-GAME-09 | A new change is refused with 94 while the previous one has no keep-or-undo verdict; after 5 rejected changes, or when no fix is left, the recipe becomes `not-working` and the evidence bundle path is printed | §11.3 | A |
| R-GAME-10 | No command, signature or skill proposes an anti-cheat or DRM bypass, Microsoft media DLLs or a Steam downgrade | §11.3 | A, review |
| R-GAME-11 | `gameport game recipe ID [--export FILE]` writes a `gameport.recipe/1` recipe (source fingerprint, install mode, engine needs, bottle, launch, settings, DLL overrides, fixes, verdict, verification, history); `gameport recipe validate FILE` (97) and the repo scan reject unknown keys, personal paths, e-mail addresses, credential-like keys or high-entropy strings, file contents, and files over 64 KB | §10.1 | A |
| R-GAME-12 | Machine-local data (source path, bottle id, launcher path) lives only in `<root>/games/<id>/local.json` and is never exported | §10.1 | A |
| R-GAME-13 | File fixes are data in `data/engines.json`, applied only in the bottle's copy by moving files into `bottles/<id>/disabled/<fix-id>/` with a sha256 manifest, recorded in the ledger and the recipe, reverted only when the hashes match, and refused on an in-place game (37) | §10.1, §7.4 | A |
| R-GAME-14 | `gameport game launcher ID create` makes `~/Applications/Gameport/<Title>.app` (or `--dir`; `<Title> (<id>).app` when the title's name is another game's launcher, DECISIONS D-43) holding the launcher binary, which reads `GameportTool` and `GameportGameId` from its Info.plist (bundle id `local.gameport.<id>`), runs `gameport game launch <id> --from-launcher`, waits and returns its status; when the tool cannot run (the root's pointer is missing, or its checkout was moved or deleted, so sh exits 126 or 127, build-150) it shows the "gameport is missing or was moved" alert and exits 93; an existing path gameport does not own is never overwritten (94) | §10.2, O1 | A, B |
| R-GAME-15 | A launcher is ad-hoc signed once and never modified afterwards, because any change resets its privacy grants (plat-39, plat-45); `gameport game launcher ID verify` checks its signature, quarantine and tool path | §10.2 | A, B |
| R-GAME-16 | A launch's preflight, a launcher's included, checks the desktop (Aqua) session (26), Rosetta (12), the engine and its files (93, 53, 90), GPTK when the recipe needs d3dmetal (13), the bottle state (91, 92, 94), the isolation rule and free space; a launcher shows each failure as an alert with Show Log, Copy Help Command and OK, passing the text to `/usr/bin/osascript` as argv | §10.2 | A |
| R-GAME-17 | `gameport game stop ID` quits the game with WM_CLOSE (`wine taskkill /im <exe>`) and uses `wineserver -k` only after a timeout | §10.2 | B |
| R-GAME-18 | `gameport store steam install` is labelled secondary and best effort, uses a dedicated `store-steam` bottle, accepts SteamSetup.exe only with an allowlisted sha256 (stores-01, stores-02), sets DLL overrides per exe and never globally, follows the bottle rather than the first process, and exits 18 once Steam's sign-in window is up | §12, O5 | A, B |
| R-GAME-19 | The store route exits 100 on a runtime other than winecx-gptk 4.8.3 or later (stores rec 1), 101 when the installer leaves no `steam.exe`, and 102 on a webhelper crash loop or no sign-in window by the deadline after the retry ladder (stores-32) | §12 | A |

### 3.5 Health check (R-HEALTH)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-HEALTH-01 | `gameport doctor` reports each dependency (host, CLT, Python, clang, Rosetta, Homebrew, winetricks, each runtime, GPTK build and engine, GStreamer media plugins, test programs, launcher binary, bottles, launchers, privacy state) with `id`, `status` (ok, warn, fail or skip), `version`, `source` and `next_step` | §5.6 | A, B |
| R-HEALTH-02 | `doctor` exits 0 when nothing fails, and otherwise with the code of the first failing check in dependency order plus that check's next step; warnings fail only with `--strict`; `--json` lists every check | §5.6 | A |
| R-HEALTH-03 | `doctor --deep` re-runs every manifest entry's recorded checks, and doctor warns when the repo path holds spaces or shell-special characters (claudecode open question 3) | §4.4, §13.1 | A |

### 3.6 Claude Code skills (R-SKILL)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-SKILL-01 | Five skills are committed under `.claude/skills/`: `gameport` (port a game end to end; the main skill), `gameport-setup` (set up or repair the Mac), `gameport-troubleshoot` (a game that will not start or runs badly), `gameport-tune` (performance), `gameport-update` (a new GPTK or Wine build); each folder name equals its `name` (claudecode-13), and none collides with a bundled or built-in command or Apple's `porting-*` skills (claudecode-38, gptk rec 13) | §13.1, §13.2, O1 | A |
| R-SKILL-02 | Each description leads with the use case and says when to use the skill ("Use when", with the words users type; claudecode-35), has no `<` or `>`, and is at most 1,024 characters (claudecode-13), inside the 1,536-character listing cut (claudecode-11) | §13.1 | A |
| R-SKILL-03 | Each SKILL.md body is under 500 lines (claudecode-25), states what to do with the rules first, and loads details from `references/*.md` on demand, each linked as "read X when Y" (claudecode-26, claudecode-27); `references/exit-codes.md` is generated from `data/exit-codes.json` | §13.1 | A |
| R-SKILL-04 | Deterministic steps are bundled as the repository's own CLI, which skills call as `"${CLAUDE_SKILL_DIR}/../../../bin/gameport"` (claudecode-18, claudecode-44) with `--json --non-interactive`, branching on `code`, showing `next_step.text` and offering `choices` through AskUserQuestion; every `bin/gameport` line in a skill parses against the real argument parser | §13.1, §14.2 | A |
| R-SKILL-05 | `allowed-tools` lists only exact gameport subcommands: never `Bash(*)`, an interpreter, a destructive subcommand or a licence flag (claudecode-17, claudecode-20, claudecode-21) | §13.1 | A |
| R-SKILL-06 | `gameport-setup` and `gameport-update` set `disable-model-invocation: true` (user-only, since they can run uninstall or remove old versions); `gameport`, `gameport-troubleshoot` and `gameport-tune` stay model-invocable because every change they make is reversible and asked for first (claudecode-15); an undo that puts a snapshot back, saved games included, also needs the typed id (R-SAFE-08) | O3 | A |
| R-SKILL-07 | No skill uses `context: fork`, which could not ask questions (claudecode-30), or `!` command injection (claudecode-28, claudecode-45) | §13.1 | A |
| R-SKILL-08 | The porting skill takes the path only from its argument (`$ARGUMENTS`, claudecode-24); with none it asks through AskUserQuestion and never searches, lists or guesses; it passes the user's text unchanged as one single-quoted argument after `--`, and never reads the game folder with Read, Glob or Grep (claudecode-32) | §13.1, §13.2 | review |
| R-SKILL-09 | The porting skill runs `inspect`, states the anti-cheat and DRM verdict, stops with a plain verdict when the game cannot work (35, 38, 34), shows the plan and asks, ports, test-launches and asks what the user sees, runs the one-change loop, and ends with `game confirm`, `game launcher … create`, `game recipe … --export` and a summary giving the recipe path, the launcher path and how to start the game | §13.2 | review, B |
| R-SKILL-10 | The troubleshooting skill changes one thing at a time: each `game set`, `game fix` or `game deps` call needs a yes through AskUserQuestion first, and for an in-place game the first offer is "switch to a copy"; a fix that was not about the main menu is kept with `game confirm ID --keep`, which records no main-menu verdict | §13.2 | review |
| R-SKILL-11 | The tuning skill offers only the §9 keys, marks the experimental ones, gives the WindowServer warning before frame generation (perf-13), asks before each change, and keeps a change with `game confirm ID --keep` | §13.2 | review |
| R-SKILL-12 | The setup skill runs `doctor --json`, works on the first failing check only, and hands any step that needs sudo, a TTY or a licence to the user as one exact Terminal command; the update skill imports a newer GPTK or runtime side by side, proves it with the self-tests, and switches or rolls back one game at a time | §13.2 | review |
| R-SKILL-13 | `.claude/settings.json` holds exactly the deny rules `Bash(*sudo *)`, `Bash(*sudo)`, `Bash(*xattr *)` and `Bash(*spctl *)`, and the ask rules `Bash(*--accept-gptk-license*)`, `Bash(*--agree-rosetta-license*)`, `Bash(*--accept-installer-eula*)`, `Bash(*--confirm*)`, `Bash(*--delete-games*)`, `Bash(*--remove-brew-formulae*)`, `Bash(*game launcher * remove*)`, `Bash(./setup*)`, `Bash(*/setup)`, `Bash(*/setup *)` and `Bash(*sh setup*)`, which force a permission prompt for every command carrying a licence flag or a destructive confirmation, and for `./setup`, also run as `sh setup` or `bash setup` (never for the CLI's own `bin/gameport setup`); the CLI's own guards stay the primary ones (R-SAFE-08, this spec §5.4) | O4, D-18, build-97 | A |
| R-SKILL-14 | `tools/check_skills.py` checks R-SKILL-01 to R-SKILL-07 and also that each frontmatter block parses as YAML, its fields are among Claude Code's 20 accepted fields (claudecode-09), `argument-hint` is a quoted string, and every file a skill references exists; `claude plugin validate .claude/skills` runs where `claude` is installed and checks YAML only (claudecode-14) | §14.2 | A |

### 3.7 Documentation (R-DOCS)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-DOCS-01 | README.md has a quick start (copy or clone the folder, download Apple's evaluation environment into Downloads, `./setup`, start `claude` at the repo root and run `/gameport <path>`, double-click the launcher), how it works (runtime, GPTK overlay, engine, bottle, launcher), what happens without a GPTK image, known limits, the hands-on steps, troubleshooting with one `#exit-NN` anchor per exit code, uninstall, legal notes, and a pointer to Apple's source-level skills with their install commands (gptk-33) | §13.3 | A, review |
| R-DOCS-02 | The README's limits say D3DMetal is x86_64 only and needs Rosetta (rt-41, plat-19), covers 64-bit D3D11 and D3D12 (gptk-42) and is a beta, give the anti-cheat tiers, label Steam best effort, and name virtual machines and cloud gaming as alternatives for games that cannot run, with no product claim that FACTS.md does not hold | §13.3; VM and cloud mention: none | review |
| R-DOCS-03 | The README says to start `claude` at the repo root (claudecode-42), gives the minimum Claude Code version 2.1.311 (claudecode-39), says to review the skills' `allowed-tools` (claudecode-06), and never suggests `curl \| bash` (claudecode-23) | §13.3, §5.5 | A, review |
| R-DOCS-04 | CLAUDE.md is short (about 60 lines; under 200, claudecode-33) and holds only what cannot be read from the repository: the verification commands (`make verify`, `make verify-hw`, `bin/gameport doctor`, `tools/fetch-dev-tools.sh`), the hands-on steps, the safety rules and invariants (with this spec §5.4's licence rule in place of DESIGN §13.3's "no licence flags from Claude", O2), and when to suggest the user-only skills (claudecode-34) | §13.3 | A, review |
| R-DOCS-05 | THIRD_PARTY.md lists every vendored file (SteamDB `rules.ini`, AWACY `games.json`, the Detect It Easy heuristics) with its upstream commit, sha256 and copyright line (compat-01, compat-10), and the runtime's LGPL source locations (rt-14, rt-17) | §3.1, §13.3 | A, review |
| R-DOCS-06 | `tools/check_docs.py` passes: relative links and anchors resolve, every exit code has an anchor, `sh` blocks pass `/bin/sh -n`, JSON blocks parse, every `gameport` command line parses against the CLI with its flags, and the README exit-code table equals `gameport help exit-codes --markdown` (devtools-36) | §14.2 | A |

### 3.8 Tests, entry point, CI and the verification tiers (R-VER)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-VER-01 | `make verify`, a thin wrapper over `tools/verify.sh` (which also runs without make), runs Tier A in the order fetch-dev-tools, lint, unit, stage0, skills, docs, scans; it stops at the first failing group, prints a summary, exits 0 only when every group passes, and needs no Wine, GPU, GPTK or game | §14.1 | A |
| R-VER-02 | The lint group checks every script: `shellcheck -s sh` and `shfmt -d -ln posix -i 2` on shell files, `ruff check` and `ruff format --check` (py39) on Python, using the pinned ShellCheck v0.11.0, shfmt v3.14.1 and ruff 0.17.5 fetched into `.tools/` and checked with `shasum -a 256 -c` (devtools-01 to devtools-09, devtools-40) | §3.1, §14.1, §14.2 | A |
| R-VER-03 | `.github/workflows/verify.yml` runs the same Tier A groups: lint on ubuntu-24.04 (DESIGN §14.4's label; no FACTS.md row checks that runner yet, so it is unconfirmed); unit and stage0 on macos-15 and macos-26 arm64 runners with `/usr/bin/python3` 3.9.6 (devtools-22, devtools-23); an advisory xcode-27 job (devtools-25); actions pinned by full commit SHA; no Intel labels (devtools-44); no Wine, D3DMetal or game job (devtools-45). It stays dormant while the repo is local-only | §14.4 | A, review |
| R-VER-04 | `make verify-hw` runs Tier B locally: it builds the test programs, runs `bin/gameport selftest all --negative-control --json` with the D3DMetal proofs when GPTK is imported, and optionally ports a folder named in an untracked local file, comparing its tree hash before and after | §14.1 | B |
| R-VER-05 | The Windows test programs are built from `testprogs/` with the pinned llvm-mingw 20261104 (devtools-16) called by absolute path with `-O2 -Wall -Wextra -Werror`; the D3D11 and D3D12 programs create a window, device and swap chain, present frames, check the centre pixel and exit 0 on a pass; no built binary is committed | §14.5 | A, B |
| R-VER-06 | Tier B bootstrap: from a fresh clone, `./setup` completes, a second `./setup` changes nothing (`./setup --check` exits 0), and `bin/gameport doctor` exits 0 | §5.5, §14.1 | B |
| R-VER-07 | Tier B test programs: `gp-d3d11-smoke` and `gp-d3d12-smoke` pass in a fresh bottle with both D3DMetal proof signals, the `+none` negative control reports "Apple M6" with no D3DMetal mapping, and both programs pass again when started from a generated launcher, with both signals | §11.4, §14.5 | B |
| R-VER-08 | Tier B example game: ported from its folder once by argument and once by answering the prompt, started from its generated launcher, taken past its boot videos to the main menu and quit cleanly, with a screenshot, the Unity player log and both D3DMetal proof signals as evidence, and its original folder still matching its preflight checksum list | §14.1, §15 B6 | B |
| R-VER-09 | Tier B store route: under `gameport store steam install` the Windows Steam installer completes and the client reaches its sign-in window, or the report shows with evidence why the chosen runtime cannot run it and the docs list that limit | §12, O5 | B |
| R-VER-10 | Tier B uninstall: `gameport uninstall --remove-brew-formulae` removes every owned manifest entry and keeps bottles unless their removal is confirmed, and a following `./setup` works again | §4.5 | B |
| R-VER-11 | `docs/ACCEPTANCE.md` holds a ten-minute Tier C script: play the example game for a few minutes (video, audio, mouse and keyboard, save and reload) and port a second game of the user's by path; it is reported as pending until the user runs it | none | C |
| R-VER-12 | Cold start: an agent given only a fresh clone follows the README (dry runs where a step would change the Mac) and reports every place it had to guess; each guess is fixed in the README or reported open | none | review |
| R-VER-13 | Skill trials in fresh contexts: each skill gets realistic requests, a failure scenario and a request that should not trigger it; the porting skill also gets the example game's path, no path (it must ask) and a path that is not a Windows game | none | review |
| R-VER-14 | Reviewers check correctness against this spec, security (privilege use, download verification, quoting, destructive paths), licensing and documentation accuracy, and no finding that affects correctness, safety, legality or usability stays open | none | review |

### 3.9 Legal (R-LEGAL)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-LEGAL-01 | gameport is for games the user owns, and the README says so: it ports only games the user supplies by local path, ships or suggests no crack, and documents, suggests or performs no DRM or anti-cheat circumvention | §8.5, §11.3 | A, review |
| R-LEGAL-02 | No Apple binary, Wine build, installer, disk image or game file is ever committed: the scan fails on any tracked file with NUL bytes or Mach-O, PE, ELF, zip, gzip or `koly` magic, or a name such as `D3DMetal*`, `libd3dshared*`, `*.dylib`, `nvngx*`, `*.exe` or `*.dll` | §14.2 | A |
| R-LEGAL-03 | Third-party payloads are fetched at install time from their original source (the runtime from its upstream release, Homebrew.pkg from Homebrew's release, SteamSetup.exe from Valve's CDN, llvm-mingw from its release) and never re-hosted; GPTK comes only from the user's own download (gptk-02, gptk rec 9) | §3.1 | A, review |
| R-LEGAL-04 | Logs, screenshots and other evidence showing game content stay on the Mac and out of git: tool logs live under `<root>`, the repository's evidence and spike folders are git-ignored, and the binary scan rejects tracked images | §4.2, §14.2 | A |
| R-LEGAL-05 | Accepting a licence (Apple's GPTK licence, Rosetta's, an installer's EULA, a Windows dependency's licence) is always the user's explicit choice as this spec §5.4 defines, never silent, and `--yes` never accepts one | §5.1, §6.2, O2 | A, review |
| R-LEGAL-06 | The README quotes the GPTK licence scope verbatim ("sole purpose of developing, testing, or evaluating video games", §2A, with §2C and §2D; gptk-30 to gptk-32) and gives no legal advice | §13.3 | review |
| R-LEGAL-07 | `LICENSE` is the MIT licence, THIRD_PARTY.md carries the third-party notices, and Apple's three RTF notices travel with every copy of Apple's files: the imported GPTK copy, each engine, and a bottle while Apple's MetalFX DLLs are placed there (gptk-31, R-RT-09) | §0.5, §2.3, §6.3 | A |
| R-LEGAL-08 | Code and data are copied only from MIT-licensed sources (SteamDB rules, AWACY, Detect It Easy); Whisky, winecx-gptk, Heroic, legendary, Bottles and Steamless code and AGW, PCGW and ProtonDB data are cited as facts only (compat-49, compat rec 2, rt-17) | §3.3 | review |

### 3.10 Hands-on steps (R-HANDS)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-HANDS-01 | Each hands-on step is detected and ends the run with its own code and one exact instruction, never a hang: admin password 10, CLT dialog 11, Rosetta licence 12, Apple sign-in for the GPTK download 13, GPTK licence 14, Files & Folders 16, Screen Recording 17, store sign-in and two-factor 18, installer window 19, confirmation 20, visual check 23, installer EULA 25, desktop session 26 | §5.3 | A |
| R-HANDS-02 | After the user acts, rerunning the printed command (`./setup`, `gameport port --resume <id>`, `gameport store steam status`) continues at the first unfinished step without redoing finished ones | §5.1, §7.5, §12 | A |
| R-HANDS-03 | gameport never asks for, reads, stores or logs a password, an Apple Account detail, a store credential or a two-factor code: sudo asks in the user's own terminal, and store sign-in happens in the store's own window | §5.5, §12 | A, review |
| R-HANDS-04 | Apple's authenticated download is never scripted or probed; the tool prints Apple's page and button and says the download needs an Apple Account sign-in (gptk-01, gptk-02, gptk-03) | §6.6 | A, review |
| R-HANDS-05 | gameport never changes a global security setting (SIP, Gatekeeper, `spctl` policy) and never advises turning one off (plat-28). No gameport step opens an app Gatekeeper assesses in this version (D-20), so there is no Gatekeeper hands-on code | §5.3 | A, review |
| R-HANDS-06 | Quarantine is removed only from files whose signature or checksum gameport has just verified, and never from game files (plat rec 7) | §6.3, §7.4 | A |
| R-HANDS-07 | Every wait has a deadline (CLT 30 min, image attach 120 s, wineboot 300 s, installers 60 min, Steam install 10 min, Steam first run 30 min), after which the run exits with its code instead of hanging | §5.5, §6.3, §7.1, §7.5, §12 | A |

### 3.11 Safety (R-SAFE)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-SAFE-01 | All tool state lives under one configurable root: `~/Library/Application Support/gameport` by default, `--root DIR` or `GAMEPORT_ROOT` for tests, and `setup --root DIR` for real use, which leaves a symlink at the default path so no shell profile changes; the only paths gameport keeps outside it are the launcher folder and D3DMetal's shader cache, both in the manifest, and two that the manifest does not record: the default-root link of `setup --root DIR`, and ./setup's note of what it installed (`~/Library/Caches/gameport-stage0-installed`) until stage 1 records it; uninstall removes them (launchers only while unchanged; this spec §6.4, DECISIONS D-45) | §4.1, §4.3, O1 | A |
| R-SAFE-02 | A root that is not on a local APFS or HFS+ volume, lies inside `~/Library/Mobile Documents`, `~/Desktop`, `~/Documents` or the repository, or contains a newline, `"` or `\` is refused with 45, and so is an existing folder without `layout.json` that holds anything gameport does not leave in a root, or that cannot be read; that refusal names the files to move out | §4.1 | A |
| R-SAFE-03 | One host module performs every process spawn, write, move, delete, chmod and xattr call, and its guard allows only the root, the launcher folder, manifest-recorded external caches and the exact paths a command is given or keeps outside the root (a `--dir` launcher, a recipe export, the default-root link, ./setup's stage-0 note); any other path gives 39 with nothing written | §2.4 | A |
| R-SAFE-04 | gameport never writes to the folder a game is ported from, in either mode: Tier A runs inspect, port, installer, launch and fix against a read-only fixture and compares tree hashes, and Tier B compares the example game's folder with its preflight checksum list | §7.4 | A, B |
| R-SAFE-05 | Every per-game file change happens only in the bottle's copy, is reversible (a snapshot, or a move-aside with hashes) and is recorded in the ledger and the recipe | §7.6, §10.1, §11.3 | A |
| R-SAFE-06 | Without an explicit opt-in gameport touches no existing Wine prefix, CrossOver or Whisky bottle, Steam library or shell profile: `WINEPREFIX` is always explicit (never `~/.wine`), CrossOver bottles go through `CX_BOTTLE_PATH` inside the root (rt-28), and a foreign source needs `--allow-foreign-source` and is copied | §4.3, §7.2, §7.3 | A |
| R-SAFE-07 | Deletes use `lstat`, remove symlinks without following them and refuse mount points, so deleting a bottle whose `g:` points at a source folder leaves that folder intact | §2.4 | A |
| R-SAFE-08 | A bottle, which holds saved games (spike-62, spike-165), is deleted only after confirmation: at a TTY the user types the id, otherwise `--confirm <id>` is required (20 without it). An undo that puts a snapshot back (a `game deps` install, a switch to another runtime, a `game restore`) takes the saved games back with the whole prefix, so it needs the same confirmation; the prefix it replaces is kept as a `<UTC>-pre-undo` snapshot (`kept_as` in the result), and pre-undo and pre-restore snapshots are never pruned (DECISIONS D-41). A skill passes `--confirm` only for an action the user asked for and confirmed through AskUserQuestion in that session, a timeout never counts, and `--yes` never approves a deletion. O3 and O4 do not say how a skill supplies `--confirm`; this rule applies O2's consent pattern and waits for the main session's confirmation (DECISIONS D-13) | §4.5, §5.1, O3, O4 | A, review |
| R-SAFE-09 | gameport has no telemetry and no telemetry setting, sends nothing about the user or their games, sets `HOMEBREW_NO_ANALYTICS=1` on its brew calls (judge-18), and the README discloses that D3DMetal itself links CoreAnalytics (perf-n14, purpose inferred) | §4.2, §11.1 | A, review |
| R-SAFE-10 | Concurrent operations are serialised: an exclusive global lock guards setup, runtime, GPTK and uninstall operations (91 while held), and per-bottle locks guard changes and launches: a change gets 92 while the bottle's wineserver runs (stores-27), also for a game started from its launcher, which holds the bottle until it quits (build-120), and 91 while another gameport command holds the bottle, or a launch does with its wineserver down (DECISIONS D-47) | §2.4 | A |

### 3.12 Accuracy (R-ACC)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-ACC-01 | Every version, URL, flag and environment variable in code or docs traces to a row of `docs/research/FACTS.md` that gives its source, date and how it was verified | none | review |
| R-ACC-02 | Anything unconfirmed is labelled "unconfirmed" or "not yet measured" with its reason in the docs and, where users meet it, in CLI output (for example settings marked experimental) | §9 | review |
| R-ACC-03 | A requirement that proves infeasible is reported with its evidence, as in this spec §6, and never approximated | none | review |
| R-ACC-04 | Each runtime row in `data/pins.json` records its verification: date, macOS build, hardware, GPTK build and test results | §3.4 | A |

### 3.13 Testing (R-TEST)

| ID | Requirement | DESIGN | Tier |
|---|---|---|---|
| R-TEST-01 | Unit tests fake every external command through one fake host whose scenarios (argv prefix, rc, stdout, stderr, delay) use texts captured on the target Mac or quoted in the topic files, cover the failure paths no Rosetta, no image, bad signature, Gatekeeper block and failed installer, and include every test named in §14.2 | §14.2 | A |
| R-TEST-02 | Path-input tests run on real temporary folders and cover spaces, `~`, quotes and backslash escapes, a trailing slash, a relative path, a symlink, a nonexistent path, a file where a folder is expected, a folder that is not a Windows game, a folder that holds the root and a lone file that is not a folder, an `.exe` or an `.msi` (all 31 matrix rows) | §14.3 | A |
| R-TEST-03 | Tests show general behaviour: fixtures are synthetic files built at test time, and no code, data or test outside `recipes/` names or special-cases a fixture or the example game; the scan rejects any curated recipe's title, id or main-exe name there | §2.3, §10.1 | A |
| R-TEST-04 | Every exit code has at least one raise site and one test, and `data/exit-codes.json`, the error module, stage 0's constants and the README anchors agree | §5.3, §14.2 | A |
| R-TEST-05 | The scans reject leftover work markers (the pattern list in `tools/scan_repo.py`), unimplemented branches (empty or unimplemented bodies, a subcommand without a handler or help test, a step without probe, apply and verify, a signature without a fixture, a settings key without a mapping and a test), tracked binaries, secrets and personal paths | §14.2 | A |
| R-TEST-06 | No failing check is weakened, skipped or deleted to reach green; a check changes only when the requirement it tests changes | none | review |

## 4. Acceptance criteria

The user's criteria, each with the requirements it covers and its checks (command names from §5.2 and §14).

**AC1.** On macOS 27 with Apple silicon, one command takes a fresh clone to a working environment. A rerun changes nothing, --dry-run changes nothing, and each hands-on step produces exact guidance and a distinct exit code instead of a hang.
- Covers R-BOOT-01 to R-BOOT-15, R-HANDS-01, R-HANDS-02, R-HANDS-07, R-VER-06. Verified by Tier B script step (fresh `git clone` into an empty folder, `./setup`, then `./setup --check` exits 0 and a second `./setup` skips every step with the manifest unchanged; `./setup --dry-run` with the manifest and root contents compared before and after; `bin/gameport doctor` exits 0). Tier A `make verify` groups unit and stage0 for every hands-on code. The root-only steps are Tier A only on this Mac (this spec §6.3).

**AC2.** The runtime uses unmodified, signature-verified GPTK 4 D3DMetal, and the behavior without an image is defined, documented, and tested.
- Covers R-RT-01 to R-RT-16, this spec §5.1. Verified by Tier A `make verify` (`test_image_bad_signature`, `test_image_unsigned`, `test_image_wrong_version`, `test_unix_bridge_not_symlink`, `test_quarantine_cleared_only_after_verify`, `test_license_not_accepted`, `test_no_image`); Tier B `bin/gameport gptk import <image>`, `bin/gameport gptk verify` and `make verify-hw` (`bin/gameport selftest all --negative-control --json`); `tools/check_docs.py` and the documentation reviewer for the README's no-image section.

**AC3.** The port command and the porting skill take a game's path as an argument, ask for it when it is missing, and never search the disk. In non-interactive mode a missing or invalid path produces a clear message and a distinct exit code.
- Covers R-PORT-01 to R-PORT-05, R-PORT-14, R-SKILL-08, this spec §5.2. Verified by Tier A `tests/unit/test_paths.py` (all rows; row 24 gives 21) and a fake-host check that `port` lists no folder outside the given path; Tier B script step `bin/gameport port -- '<folder>'`, and `bin/gameport port` at a pseudo-terminal answered with the path (driven by `/usr/bin/expect`, present on the target Mac, spike-15); skill trials (R-VER-13), where the no-path trial must ask.

**AC4.** The example game, ported from its folder, starts from its generated launcher and reaches the main menu, with the Tier B evidence, and its original folder is unchanged. Nothing outside its recipe is specific to it.
- Covers R-PORT-06 to R-PORT-12, R-GAME-14 to R-GAME-17, R-SAFE-04, R-TEST-03, R-VER-08. Verified by Tier B script step R-VER-08: `bin/gameport port -- '<folder>'`; `open` on the generated `.app`; after the boot videos, a `bin/gameport game screenshot <id>` screenshot of the game's window (needs Screen Recording, code 17), the Unity player log in the run folder ("Direct3D 11.0 [level 11.1]", "AMD Compatibility Mode", spike-120, spike-161, perf-29), and `vmmap -w` listing `D3DMetal.framework/Versions/A/D3DMetal` (checked on every matching PID, since a name match can return the loader, spike-166); the person confirms with `bin/gameport game confirm <id> --main-menu yes`; `bin/gameport game stop <id>` ends it cleanly; the source folder is compared with its preflight checksum list (4,810 files, PROGRESS). Tier A `make verify` scans for R-TEST-03.

**AC5.** Tier A passes from a clean checkout through the single entry point, and CI runs the same tier. Every other Tier B item passes on the target Mac with evidence, or is reported "not run" with the reason and the command for the user to run.
- Covers R-VER-01 to R-VER-10. Verified by `make verify` exiting 0 in a fresh clone; review that `.github/workflows/verify.yml` runs `tools/verify.sh` with the same groups (no remote exists yet); `make verify-hw` and the Tier B script steps, each reported pass with evidence paths, or "not run" with the reason and the exact command.

**AC6.** Every independent check passes: the cold start succeeds from the README alone, each skill passes its trials, and no review finding that affects correctness, safety, legality, or usability remains open. The porting skill, run on the example game's path and on a test program's path, produces a recipe, a working launcher, and a summary each time.
- Covers R-SKILL-01 to R-SKILL-14, R-DOCS-01 to R-DOCS-04, R-VER-12 to R-VER-14. Verified by review (cold-start agent, skill trials, reviewers); Tier B script step: the `gameport` skill run on the example game's path and on `gp-d3d11-smoke.exe`'s path, each ending with a recipe that passes `bin/gameport recipe validate`, a launcher that passes `bin/gameport game launcher <id> verify` and starts the program, and a summary.

**AC7.** The repository contains no to-do markers, stand-in code, filler text, or unimplemented paths, and tracks no third-party binaries, disk images, credentials, or personal paths.
- Covers R-TEST-05, R-LEGAL-02, R-GAME-11. Verified by `make verify` group scans (`tools/scan_repo.py`): marker, unimplemented-branch, tracked-binary, secret and personal-path scans. Wording: AC7 is the one criterion not copied verbatim. In the user's text its first three items are three of the marker words that the repo scan (`tools/scan_repo.py`) rejects in this file, so this line states what they mean instead; the words themselves are in the scan's pattern list (R-TEST-05). The rest of the sentence is verbatim.

**AC8.** Every factual claim traces to FACTS.md, and unverified items are labeled.
- Covers R-ACC-01 to R-ACC-04, R-DOCS-02. Verified by review: the documentation reviewer checks every version, URL, flag and environment variable in code and docs against FACTS.md, and that each unverified item is labelled.

**AC9.** docs/ACCEPTANCE.md covers Tier C and is reported as pending.
- Covers R-VER-11. Verified by review: `docs/ACCEPTANCE.md` exists, covers both Tier C items in about ten minutes, and the final report lists Tier C as pending.

## 5. Defined behaviours

### 5.1 Without a GPTK image (§6.6; R-RT-16)

| Situation | Behaviour |
|---|---|
| `./setup` finds no image in the two places of R-RT-03 | finishes every other step, including the `<runtime>+none` engine and its fallback self-test (D3D12 on vkd3d, D3D11 on DXVK); records `gptk.status = "absent"`; exits 13 with Apple's page https://developer.apple.com/games/game-porting-toolkit/, the button "Download the evaluation environment for Windows games", and a note that the download needs an Apple Account sign-in and cannot be scripted (gptk-01, gptk-02, gptk-03). A rerun after the download skips the finished steps |
| setup with `--no-gptk` | records the explicit opt-out in `config.json` and exits 0; later runs, plain `./setup` and `--check` included, keep it until `--gptk PATH` or `gptk import` imports an image, which clears it; doctor then reports `gptk` as a warning |
| `port` | still works: `backend: auto` picks the `+none` engine with DXVK for D3D10 and D3D11 (`d3d11,d3d10core=n,b`, never dxgi; perf-n09, perf-r03) and Wine's vkd3d for D3D12. The plan says plainly that D3DMetal is not available because GPTK is not imported, and names the fallback. The recipe records `"provisional": "gptk-absent"` |
| a later `gptk import` | `gptk import`, setup's gptk step (the rerun after the download) and `doctor` list the games still on a provisional backend, each with `gameport game set <id> engine=default` (the import's and setup's JSON carry them as `data.provisional_games`); each moves with that one recorded, reversible change and a test launch, and keeping it clears the recipe's mark. Nothing switches silently |
| a launcher whose recipe needs d3dmetal | its preflight shows the code-13 alert and does not start the game |
| `doctor` | `gptk` fails with 13, or warns after `--no-gptk` |

Measured in spike A without GPTK (spike-47 to spike-52, spike-56, spike-61): `gp-d3d12-smoke` passed on Wine's builtin d3d12 (vkd3d over MoltenVK, 239
frames, readback 336699ff); `gp-d3d11-smoke` failed on wined3d (`D3D11CreateDevice` E_FAIL) and passed on the
runtime's DXVK with `d3d11,d3d10core=n,b`; each reported "Apple M6", vendor 0x106b. The example game on DXVK logged
"Direct3D 11.0 [level 11.0]"; whether its boot videos play there is not yet measured (the run was cut short). This
fallback (F2) is not D3DMetal and never satisfies AC2 or AC4 (§1.3). Tests: `test_no_image` (A), `+none` self-test (B).

### 5.2 Path input (§5.4; R-PORT-01 to R-PORT-05)

1. **Source.** The one positional argument after `--`, or, at an interactive TTY, this prompt:
   ```text
   Drag the game's folder or its installer into this window, then press Return.
   (You can also paste a path or type one that starts with ~/)
   >
   ```
2. **Normalising** (pure code; it never globs, lists a parent folder or searches the disk):
   1. Strip one trailing CR or LF and the surrounding spaces and tabs. A raw name that exists unstripped wins.
   2. Reject control, bidi and zero-width characters (31), unless the raw string names an existing path exactly.
   3. Build readings in this order, expanding a leading `~` or `~/` in each: as given; without one pair of matching
      outer quotes, with `\"`, `\\`, `\$` and `` \` `` unescaped inside double quotes; with backslash escapes outside
      quotes removed (`\ `, `\(`, `\'`, `\&` and so on, the form Terminal's drag and tab completion are expected to
      produce); a `file://` URL with an empty or `localhost` host, percent-decoded; the NFC and NFD forms of each.
   4. The first reading that exists wins. The JSON reports `input.received`, `input.resolved` (the real path) and
      `input.readings_tried`. If none exists: 30. If two different readings exist: 22 with both as `choices`.
3. **Relative paths** are accepted only at an interactive TTY, which shows the absolute path for confirmation;
   anywhere else they give 30 with a request for an absolute path.
4. **Refused places** give 33: `/`, the home folder itself, the `/Users` folder, `/Applications`, `/System`, `/Library`,
   `/Volumes`, `<root>`, a folder that holds `<root>` (and a lone game `.exe` in one), a bottle, or a tree of more
   than 200,000 files. A path inside another Wine prefix or a `steamapps/common` folder gives 24 (R-PORT-14).
   EPERM gives 16 (Files & Folders) and EACCES 32.
5. **Classifying.** A folder (34 if it holds no PE executable or installer); a PE `.exe`, an installer or a game by
   the §7.5 detection, else by `--folder` or `--installer`, else 22 (a lone game `.exe` makes its parent the source
   and preselects it); an `.msi`; anything else gives 31 with a hint (`.app`, `.dmg`, `.iso`, an archive, a `.bin`
   installer part, a document, a `.dll` or a script, a Windows path such as `C:\Games\X`). A DOS or 16-bit program
   gives 38 whatever its name, and an `.exe` or `.msi` without its header 34.
6. **Skills** pass the user's text unchanged as one single-quoted argument after `--`, writing `'` as `'\''` (§13.1).

### 5.3 Exit codes (§5.3, D14)

`data/exit-codes.json` is the single source: the error module, stage 0's constants, README anchors and the skills'
`references/exit-codes.md` derive from it or are tested against it (R-TEST-04), and
`gameport help exit-codes --markdown` prints it.

| Codes | Class | Members |
|---|---|---|
| 0 | success | including a valid `--dry-run` |
| 1, 2, 3 | internal, usage, pending | 1 unexpected error (log path given); 2 bad flags or arguments; 3 `--check` found work, or a plan needs `--yes` |
| 10-26 | hands-on steps and answers only the user can give | 10 admin password, 11 CLT dialog, 12 Rosetta licence, 13 GPTK image, 14 GPTK licence, 16 Files & Folders, 17 Screen Recording, 18 store sign-in, 19 installer window, 20 confirmation, 21 path needed, 22 choice needed, 23 visual check, 24 opt-in needed, 25 installer EULA, 26 desktop session |
| 30-39 | path and input | 30 not found, 31 unsupported type, 32 no permission, 33 forbidden place, 34 no Windows game, 35 verdict blocked, 36 source changed during the copy, 37 in-place conflict, 38 game unsupported, 39 write refused |
| 40-46 | host | 40 host unsupported, 41 Rosetta unavailable, 42 CLT unavailable, 43 Homebrew failed, 44 disk space, 45 root unsuitable, 46 not an admin account |
| 50-57 | download and trust | 50 network, 51 checksum mismatch, 52 signature invalid, 53 quarantine blocked, 54 GPTK image invalid, 55 image attach failed, 56 runtime incompatible, 57 unpinned artifact |
| 80-89 | operations | 80 Wine failed, 81 installer failed, 82 dependency failed, 83 launch failed, 84 render unproven, 85 self-test failed, 86 timeout, 87 launcher failed, 88 file change failed, 89 copy verify failed |
| 90-97 | state | 90 state invalid, 91 locked, 92 bottle busy, 93 not found, 94 conflict, 95 uninstall incomplete, 96 nothing to undo, 97 recipe invalid |
| 100-102 | store route | 100 runtime unsupported, 101 install failed, 102 bootstrap failed |
| 130, 143 | signals | SIGINT, SIGTERM: images detached, lock released, journal marked |

Codes 64-78 stay unused because sysexits(3) defines them (rel-12, DESIGN Appendix A); 126-128 belong to the shell.
Stage 0 uses the same numbers for its subset (2, 3, 10-12, 26, 40-44, 46, 50-52, 130). Every failure ends with what
failed, the evidence, one next step and a `README.md#exit-NN` anchor; `--json` gives one object with `code`, `name`,
`message`, `next_step`, `choices` and `log`.

### 5.4 Licence acceptance (O2; §6.2, §5.5, §7.5)

- **The CLI** accepts a licence only at a TTY prompt or through an explicit flag: `accept` typed at the GPTK prompt
  or `--accept-gptk-license`; `yes` at the Rosetta prompt or `--agree-rosetta-license`; an installer's own window,
  or for `--silent`, `accept` typed at the CLI's prompt or `--accept-installer-eula` (25 without either, DESIGN
  §7.5); a Windows dependency's licence, `accept` typed at the `game deps … add` prompt or
  `--accept-installer-eula` (25 without either). Nothing else accepts; `--yes` never does.
- **A skill** may pass one of those flags only after the user explicitly accepts in that session through
  AskUserQuestion, having been shown the licence scope and the path of the full text (for GPTK,
  `gameport gptk license <dmg>` writes it to `<root>/cache/gptk-license-<sha>.txt` and returns the path and sha256;
  for a dependency, the 25 result's `data.license` gives the licence's name and its URL or where its text is).
  A timeout or an unclear answer is never acceptance; `allowed-tools` never pre-approves a licence flag (R-SKILL-05).
- **No deny rule** blocks the licence flags (O2, O4); the two rules above are the guards, and an ask rule makes Claude Code
  show the exact command for approval before any licence flag runs (R-SKILL-13, build-97). The user authorized flag
  acceptance for test runs on the target Mac (O2, PROGRESS).
- **Records.** Each acceptance goes into `state/licenses.json` with the time and `via` ("prompt" or "flag"): for
  GPTK with the licence text's sha256 and, for a `.dmg`, the image's sha256; for an installer's EULA (a port's
  `--silent` run, or `store steam install --silent`) with the sha256 of the copy that runs, the one staged in the
  bottle or the allowlisted SteamSetup.exe, before it starts; for Rosetta with the macOS build, which stage 1
  records from ./setup's note even when the run that installed Rosetta stopped first (DECISIONS D-45); for a
  dependency with its verb and the licence's name. Each new image asks again, and a changed text hash is called
  out; each dependency install asks again.
- **The GPTK text shown** is the image's embedded licence agreement, identical to `License.rtf` (gptk-29, judge-13),
  never an Apache-2.0 file a full-toolkit image may hold (gptk-07, unverified); hdiutil mounted it silently (plat-32).
  At a terminal the CLI prints the whole text first, with every control character but newline and tab removed,
  then the scope (for the licence text on record) and where the text is saved; `--accept-gptk-license` names only
  that file.
- **Apple's own panels.** The CLT licence is accepted in Apple's dialog (plat-14). The Rosetta install runs with sudo
  (§5.5), which skills never run (R-SKILL-13), so in practice its acceptance happens in the user's Terminal. Its
  `--agree-to-license` skips Apple's own prompt, which points at Apple's list of licence agreements, so ./setup's
  prompt, the `--agree-rosetta-license` help and the notice that flag prints give that address,
  https://www.apple.com/legal/sla/ (build-145).

### 5.5 The named unhappy paths

| Unhappy path | Behaviour | Codes | Tier A tests |
|---|---|---|---|
| Missing or wrong game path | asks at a TTY; otherwise exits with the cause's code and the readings tried (this spec §5.2) | 21, 30-34, 22, 24, 16 | `tests/unit/test_paths.py` |
| No GPTK image | this spec §5.1 | 13 | `test_no_image` |
| No Rosetta | setup asks for the licence or exits 12, and 41 if the install fails; a launcher's preflight shows the code-12 alert, which says macOS upgrades can remove Rosetta (plat-16); "Bad CPU type in executable" matches the `rosetta-missing` signature | 12, 41 | `test_no_rosetta_noninteractive`, `test_no_rosetta_install_fails`, `test_no_rosetta_at_launch` |
| Gatekeeper block | a quarantined executable under the root that fails its manifest hash: 53, repaired with `gameport setup --repair`; gameport opens no app Gatekeeper assesses (D-20) | 53 | `test_gatekeeper_block` |
| Failed installer | an error code or no new executable gives 81 with the log; an open window without a TTY, or a stalled dialog, gives 19 and `port --resume`; a window run outside the desktop session gives 26 before the installer starts; a passed deadline gives 86 and marks the bottle dirty | 81, 19, 26, 86, 25 | `test_installer_failed_inno_rc4`, `test_installer_cancelled_rc5`, `test_installer_no_new_exe`, `test_installer_window_noninteractive`, `test_a_window_run_outside_the_desktop_session_is_26`, `test_installer_stalled_dialog`, `test_installer_timeout`, `test_silent_needs_eula` |
| Black screen on launch | the skill asks what the user sees; `game diagnose` matches signatures such as `video-decode-missing`, `d3dm-no-drawable` and `no-window` and proposes one reversible change at a time; the person confirms the result. The example game's known black screen (Wine bug 49287, unity-01) did not reproduce on the default runtime (unity-41, unity-42) | 83, 84, 23 | the §11.2 signature fixtures |

## 6. Known infeasible or unconfirmed items

### 6.1 Frame generation

- Apple's 4.0b3 Read Me documents five variables (`D3DM_SUPPORT_DXR`, `ROSETTA_ADVERTISE_AVX`, `D3DM_ENABLE_METALFX`,
  `D3DM_MTL4`, `D3DM_MAX_FPS`) and no frame-generation switch (gptk-36, gptk-48, spike-104); Apple's page lists frame
  generation among the toolkit's Metal features (gptk-37).
- The 4.0b3 binaries contain DLSS frame-generation code (`nvngx_dlssg.dll`, `ngx::FrameGenerator`; perf-12). That it
  maps to MetalFX frame interpolation, which exists from macOS 26 (perf-11), is inference (gptk-48, unconfirmed).
- The only known switch is third-party: in the runtime's Wine (winecx 9f3f644), `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal`
  reports the WDDM 2.7 hardware-scheduling caps, and frankea/Whisky uses it as its only frame-generation switch for
  Streamline titles (perf-12, rt-24). One third-party report: with it on, MetalFX command buffers failed and
  WindowServer's watchdog ended the session (D3DMetal 4.0b2 on an M5; perf-13).

Can be offered: `d3dmetal.frame_generation`, off by default, labelled experimental and unconfirmed, set only with
`--experimental` after the tune skill's warning. It sets `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal` for the game process
only, can matter only for games that ship DLSS frame generation, and the HUD's "MetalFX Frame Interpolator" row shows
whether it engaged (perf-n13).

Cannot be offered: an Apple-documented switch; frame generation for games without DLSS frame generation; any claim
that it works or is safe; a measurement here, as neither the test programs nor the example game use DLSS (perf
recommendations). Whether `D3DM_ENABLE_METALFX` also gates it is unknown (perf open question 7). MetalFX upscaling is
documented (`D3DM_ENABLE_METALFX=1`, macOS 26+, DLSS games; gptk-36, perf-09) but not yet measured, for that reason.

### 6.2 The example game's main menu

Spike B (spike-120 to spike-130, unity-41, unity-42, perf-29): the game rendered on D3DMetal (log: "Renderer: AMD Compatibility Mode
(ID=0x66af)"; D3DMetal.framework mapped), both boot videos decoded to the end, a visible `UnityWndClass` window was up
at t+75 s, and WM_CLOSE ended it within 1 s. The main menu was not seen then: `screencapture` failed ("could not create
image from display") as the terminal app lacked Screen Recording.

Tier B settled it on 2026-11-19. The example game was ported once by path and once by answering the prompt; each
copy was moved to the GPTK engine with one recorded change, started from its own launcher and reached its main menu
on D3DMetal (its Player.log names "AMD Compatibility Mode (ID=0x66af)", and vmmap lists D3DMetal.framework).
`game screenshot` captured each main menu, the user confirmed both with `game confirm <id> --main-menu yes`, and
`game stop` closed each with WM_CLOSE. Afterwards the source folder's checksum list equals its preflight list (4,810
files). Evidence: `.evidence/tierb/13-game-d3dmetal/` (by path), `.evidence/tierb/15-prompt-game-d3dmetal/` (by
prompt) and `.evidence/preflight/`. R-VER-08 and AC4 are met; how the game looks, sounds and plays is Tier C
(`docs/ACCEPTANCE.md`, pending).

### 6.3 Root-only setup steps on the target Mac

The user's settings deny `sudo` (PROGRESS), and the CLT (27.2.0.0.1792721180), Rosetta and Homebrew 7.0.14 are already
installed (spike-04 to spike-09), so the CLT dialog, the Rosetta install and the Homebrew.pkg install cannot run here and no
fresh-Mac run is possible. Tier A covers every branch with faked commands (the two `test_no_rosetta_*` setup tests,
`test_sudo_needs_password`, `test_not_admin`, `test_no_clt`, and `tests/stage0/run.sh` under three shells with a fake
system root), using Apple's and Homebrew's documented commands (plat-12, plat-14, plat-17). Tier B here sees only the
adopt-and-skip path; a first fresh-Mac run is a follow-up (§16 risks 7 and 8).

### 6.4 Other unconfirmed or partly met items

| Item | Status and evidence | Decided by |
|---|---|---|
| D3DMetal's shader cache | stays outside the root, at `$(getconf DARWIN_USER_CACHE_DIR)/d3dm/<GAME_NAME>/shaders.cache`; no variable moves it (gptk-39, perf-32). "All state under one root" therefore holds except for this folder and the launcher folder, both recorded and removed by uninstall, and ./setup's note of what it installed, `~/Library/Caches/gameport-stage0-installed`, which stage 1 deletes once it has recorded it and uninstall lists and removes (DECISIONS D-45). Measured today: one folder per executable image name, shared with every other Wine wrapper on the Mac, so gameport records only folders that appear after its own launch and carry the name of the program it started (spike-167 to spike-169), and `game delete` and uninstall remove only entries that name one folder in `d3dm/` | run iso1 |
| Homebrew formula versions | decided: setup pins the winetricks it installs (`brew pin`, plat-09), so a later `brew upgrade` leaves it at the recorded version, and uninstall takes the pin off again, also when it keeps the formula (build-125); a winetricks that was already installed is adopted and never pinned | DECISIONS D-42 |
| Steam route | the sign-in window "Sign in to Steam" appeared about 5 min after the first launch on 4.8.3 + 4.0b3 with only `nvapi64` disabled for `steamwebhelper.exe`; the first `steam.exe` exited 42 and relaunched, and `steam.exe -shutdown` stopped it in 3 s (O5, spike-142 to spike-150). Tier B on 2026-11-19 ran the CLI's route on the GPTK engine: `gameport store steam install --silent --accept-installer-eula`, with the user's acceptance of Valve's installer terms, reached the steady sign-in window in about 10 minutes and exited 18, `store steam status` reported the same, and `store steam stop` stopped the client (`.evidence/tierb/14-steam/`). The fuller per-exe scoping of §12 is not measured (the CLI disables only `nvapi64` for `steamwebhelper.exe`); Steam's networking on 4.8.3 has a known assert (stores-23) | R-VER-09 |
| Uninstall on this Mac (R-VER-10) | Tier B has run only the dry run: `gameport uninstall --dry-run` exited 0 and changed nothing in the root (`.evidence/tierb/09-uninstall-dry-run/`). The uninstall and the following `./setup` are still to come | R-VER-10 |
| CrossOver backend (R-RT-17) | a user default, but DESIGN schedules the adapter for a later phase (§1.3 F3, §16.2 question 9) | open |
| Finder-drag path bytes | the bytes Terminal and Claude Code produce for a Finder drag are not yet measured, and the escaping is undocumented (exp-09); this spec §5.2's readings cover the known forms | step A11 |
| `diskutil image attach` and the licence | whether it prompts is unknown (gptk open question 1); gameport shows and records the licence itself | step B2 |
| `z:` removed, shell folders inside the bottle | measured today: with `z:` removed and the clean environment, the D3D11, D3D12 and media test programs passed on D3DMetal, the example game rendered and quit cleanly, and no symlink left the bottle (spike-152 to spike-165); its main menu is this spec §6.2 | run iso1 |
| Launcher | measured today: the launcher binary builds, is ad-hoc signed, starts through Launch Services (`open -W`), spawns the tool and waits, and `gp-d3d12-smoke` passed on D3DMetal through it (spike-170 to spike-178). In Tier B both copies of the example game reached their main menus started from their launchers (this spec §6.2), and a Tier A test runs the built launcher, with its alert call hooked, through a missing pointer and a moved or deleted checkout to the missing-or-moved alert (build-150). Privacy-prompt attribution (plat-37) and Dock behaviour remain unverified (§16 risk 12) | step A5 |
| winetricks on this runtime | not yet measured | step A12 |
| Defaults `sync` none, `cpu.advertise_avx` unset, `CX_APPLEGPTK_LIBD3DSHARED_PATH` unset; settings taking effect | the defaults match what spike B ran with and may change after measurement (D15); the effect of `ROSETTA_ADVERTISE_AVX` on macOS 27.3 (perf-14) and where `MTL_HUD_LOG_ENABLED` output goes (perf open question 3) are not yet measured | steps A4, B8, B10 |
| D3D10 games | Apple's `d3d10.dll` exports 2 of Wine's 29 functions and replaces the builtin on GPTK engines (gptk-43), so D3D10 games run on DXVK, not D3DMetal | §16 risk 10 |
| Platform life | macOS 27.3 here is a beta; after macOS 27, Rosetta is kept only for games (gptk-27, plat-19), and the whole stack is x86_64 under Rosetta (rt-41) | §16 risks 2, 14 |
| Requirements with no DESIGN section yet | R-ACC-01, R-ACC-03, R-VER-11 to R-VER-14, R-TEST-06, the README's mention of virtual machines and cloud gaming (R-DOCS-02), and the "referenced files exist" skill check (R-SKILL-14) | lead |
