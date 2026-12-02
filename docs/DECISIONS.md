# Decision record

This file records gameport's decisions as of 2026-11-19: what was chosen, what else was considered, why, the evidence, and whether a measurement still has to confirm it. Sources: the judged design in `docs/research/DESIGN.md` (its §0.1 table D1-D17, as amended by the "Main-session reconciliation" block O1-O5 at its top, which overrides the rest; every `bottlesmith` there reads as `gameport`), the verified fact files in `docs/research/topics/`, the main session's measurements on the target Mac (Apple M6, macOS 27.3 build 26C5035r) in `docs/research/spike-notes.md`, `docs/PROGRESS.md`, the Tier B runs on that Mac on 2026-11-19 (each cited by its folder in `.evidence/tierb/`), and the stage 3 review's findings, cited by ID (CR-, SEC-, LIC- and DOC- numbers, recorded in `.evidence/stage3/` and named in the commits that fixed them). Where the judge's choice and the final one differ, both are given, with the reason for the change.

**Citations.** Every fact ID is a row of `docs/research/FACTS.md`: topic rows such as `rt-13` or `plat-32`, the judge's checks `judge-NN` (DESIGN.md Appendix A) and the draft lookups `rel-`, `min-` and `exp-` (DESIGN.md Appendix B). "rec N" is a topic file's recommendation N. Spike-note sections are cited by tag, and each tag stands for a block of FACTS.md `spike-NN` rows: [S-host] host baseline (spike-01 to spike-18); [S-rt] runtime candidate (spike-19 to spike-45); [S-smoke] smoke tests without GPTK (spike-46 to spike-52); [S-dxvk] the example game through DXVK (spike-53 to spike-62); [S-img] the GPTK image (spike-63 to spike-104); [S-B] "Spike B", the GPTK assembly and the test programs on D3DMetal (spike-105 to spike-117); [S-game] the example game on D3DMetal (spike-118 to spike-132); [S-mf] the Media Foundation self-test (spike-133 to spike-136); [S-steam] the Steam client run (spike-142 to spike-151); [S-iso] the isolated-bottle run iso1 (spike-152 to spike-169); [S-A5] the A5 launcher run (spike-170 to spike-179). PROGRESS means `docs/PROGRESS.md`.

**Status.** "Decided" means settled; "measured" means a run on the target Mac backs it. "Pending X" names the DESIGN.md §15 spike step, or the user's answer, that confirms or overturns it. The table near the end shows which steps are done. Anything not confirmed is labelled "unconfirmed" or "not yet measured".

## Index

| ID | Decision | Source | Status |
|---|---|---|---|
| D-01 | Name `gameport` (judge proposed `bottlesmith`) | D1, O1 | Decided |
| D-02 | Primary runtime: winecx-gptk `runtime-v4.8.3` plus the user's GPTK 4 | D2 | Decided; C4 met in Tier B (B6) |
| D-03 | The primary runtime meets every criterion since Tier B | D3 | Decided, measured: B6 passed in Tier B |
| D-04 | Fallbacks: F1 winecx-gptk 4.8.1, F2 DXVK and vkd3d, F3 CrossOver | D4 | F1 pending A10, B12; F2 pending A2; F3 pending the user |
| D-05 | POSIX sh stage 0, Python 3.9 standard-library CLI | D5 | Decided |
| D-06 | Homebrew on by default, homebrew/core only | D6 | Decided |
| D-07 | Command Line Tools through Apple's dialog | D7 | Decided; A13 pending |
| D-08 | Engines: a runtime clone plus Apple's unmodified overlay | D8 | Decided, measured; A6, B4 pending |
| D-09 | Bottle isolation | D9 | Decided, measured |
| D-10 | Licences: prompt or flag; a skill passes a flag only after explicit consent | D10, O2 | Decided |
| D-11 | Launcher: a small C program that spawns the CLI and waits | D11 | Decided, partly measured |
| D-12 | The safety boundary is the CLI | D12 | Decided |
| D-13 | Five skills; `gameport`, troubleshoot and tune model-invocable | D13, O1, O3 | Decided; one detail to confirm |
| D-14 | One exit-code table | D14 | Decided |
| D-15 | Measured defaults: sync none, AVX unset, libd3dshared variable unset | D15 | Pending A4, B8, B10 |
| D-16 | Windows dependencies: a winetricks allowlist | D16 | Pending A12 |
| D-17 | Installers run their own window by default | D17 | Decided |
| D-18 | Deny rules for sudo, xattr and spctl; ask rules for licence flags, destructive confirmations and ./setup | §13.3, O4, build-97 | Decided |
| D-19 | CLI plus Claude Code skills, no GUI app | user default | Decided |
| D-20 | Free runtime by default; CrossOver optional | user default | Free default decided; CrossOver pending the user |
| D-21 | Porting starts from a given path; the disk is never searched | user default | Decided; A11 pending |
| D-22 | Copy by default; in place only on request | brief | Decided |
| D-23 | Store clients: Steam first, secondary, best effort | user default, O5 | Decided |
| D-24 | MIT replaces the Unlicense | user default | Decided |
| D-25 | Local git only | user default | Decided |
| D-26 | Progress file at `docs/PROGRESS.md` | user instruction | Decided |
| D-27 | `.evidence/` and `.spike/` self-ignored, never committed | process | Decided |
| D-28 | Pinned developer tools in `.tools/` | process | Decided |
| D-29 | GStreamer registry and XDG cache inside the root | spike | Decided, measured |
| D-30 | Media warm-up per engine with gp-mf-smoke | spike | Decided; scope pending A6 |
| D-31 | D3DMetal proof: adapter identity plus loaded image | spike | Decided, measured |
| D-32 | Quarantine cleared only on verified copies | spike | Decided; B3 pending |
| D-33 | The tool shows the GPTK licence itself | spike | Decided; B2 pending |
| D-34 | No game-file change for the example game | spike | Decided; main menu seen in Tier B; video display pending Tier C |
| D-35 | Steam detection follows the bottle; `nvapi64` off for the webhelper | spike, O5 | Decided; wider scoping not yet measured |
| D-36 | D3DMetal shader cache: own only entries seen appearing | spike | Decided, measured |
| D-37 | Behaviour without a GPTK image | DESIGN.md §0.4, §6.6 | Decided; A2 pending |
| D-38 | State root and launcher folder | DESIGN.md §4.1, O1 | Decided; A7 done in Tier B; the user pending |
| D-39 | Uninstall keeps bottles | DESIGN.md §4.5 | Decided |
| D-40 | Graphics DLLs a binary names count as sources | build-103 | Decided |
| D-41 | An undo that restores a snapshot asks for the typed id; pre-undo snapshots are never pruned | stage 3 review (SEC-03) | Decided |
| D-42 | setup pins the winetricks it installs, and uninstall takes the pin off | stage 3 review (CR-06) | Decided |
| D-43 | A second game with the same title gets `<Title> (<id>).app` | Tier B | Decided, measured |
| D-44 | `game screenshot` takes the game's largest window at any layer, the topmost among equals | Tier B | Decided, measured |
| D-45 | ./setup's stage-0 note in `~/Library/Caches`, outside the root and not in the manifest | stage 3 review (LIC-05) | Decided |
| D-46 | Recipes allow Windows switches but still refuse personal paths | stage 3 review (CR-01) | Decided |
| D-47 | A change while a launcher-started game runs is 92, not 91 | stage 3 review (CR-05) | Decided |

## Judged design (DESIGN.md §0.1, as amended by O1-O5)

### D-01 Tool name: `gameport`
- **Final (O1):** `gameport` is the command, repository and skill prefix: package `src/gameport/`, entry `src/gameport_main.py`, variables `GAMEPORT_ROOT`, `GAMEPORT_PYTHON` and `GAMEPORT_TEST*`, root `~/Library/Application Support/gameport`, launchers in `~/Applications/Gameport/`, schemas `gameport.manifest/1` and `gameport.recipe/1`, bundle ids `local.gameport.<id>`, Info.plist keys `GameportGameId` and `GameportTool`.
- **Judge (D1):** rename to `bottlesmith`, counting an active GPL-3.0 project called GamePort, the GitHub user `gameport` and the Linux joystick subsystem as collisions. **Why changed:** the user's rule renames only on a collision with an existing command or formula, and there is none.
- **Alternatives:** `bottlesmith`, clear in every registry checked (devtools-35, judge-04).
- **Evidence:** devtools-32 (no Homebrew formula or cask, no PyPI, crates.io or RubyGems package, no macOS command or man page; the npm package has no bin), devtools-33, devtools-34, devtools rec 1.
- **Status:** Decided. The A5 launcher run already used `local.gameport.<id>`, `GameportTool` and `GameportGameId` [S-A5].

### D-02 Primary runtime: frankea/winecx-gptk `runtime-v4.8.3`
- **Decision:** the `Libraries.tar.gz` asset of frankea/winecx-gptk `runtime-v4.8.3` (Wine 11.19 with CrossOver 26.3's patches; 479,015,992 bytes, sha256 `08ffabd7…8818`), fetched with curl from the upstream release or its byte-identical frankea/Whisky v4.8.3 mirror and never re-hosted, with the user's own unmodified GPTK 4 laid over it (D-08).
- **Alternatives:** the 19 candidates in DESIGN.md §1.2, among them Wine 7.7-based GPTK builds (no `__wine_unix_call_dispatcher` export: rt-03, rt-38), upstream Wine and the Homebrew Wine casks (no D3DMetal hooks; the casks are disabled: rt-10, plat-04), stock CrossOver 26.3 (paid; ships D3DMetal 3.0: rt-25, rt-27), CrossOver with GPTK 4 swapped in (edits a sealed app: rt-29) and a self-build from CrossOver sources (rt-31, rt-45).
- **Reason:** the only candidate with evidence for C1 (unmodified GPTK 4), C2 (unattended), C3 (licence-clean), C5 (maintained, pinnable) and C6 (free); here it ran the D3D11 test at feature level 11_1 and the D3D12 test at 12_1 on D3DMetal [S-B].
- **Evidence:** rt-13, rt-14, rt-43, gptk-46, judge-01, DESIGN.md §1.2-§1.3.
- **Status:** Decided. C4's main-menu observation passed in Tier B on 2026-11-19 (B6, D-03). Accepted risks: one maintainer chain, a mutable release with no attestation (the sha256 is the trust anchor) and inputs from the closed nixpkgs 25.05 channel (rt-15, rt-16, judge-01; DESIGN.md §16.1 risk 1).

### D-03 The primary runtime meets every criterion since Tier B
- **Decision:** the primary runtime (D-02) with the user's GPTK 4 meets all six criteria of DESIGN.md §1.1 (C1 unmodified GPTK 4, C2 unattended, C3 licence-clean, C4 the example game to its main menu plus the D3D11 and D3D12 test programs, C5 pinnable, C6 free). The judged decision D3 found no candidate with evidence for all six: the primary had C1, C2, C3, C5, C6 and the test-program half of C4. Tier B supplied the other half of C4 on 2026-11-19: the example game's main menu on D3DMetal, which the user confirmed on screen.
- **Alternatives:** counting C4 as met from logs and window state alone; rejected, because no generic machine signal shows a main menu and a person has to confirm it (DESIGN.md §11.3, unity rec 2).
- **Reason:** before Tier B the game rendered on D3DMetal (Player.log reports the D3DMetal adapter and vmmap lists D3DMetal), both boot videos decoded to the end, its window was up at t+75 s and it quit cleanly on WM_CLOSE ([S-game], [S-iso]), but no screenshot existed, because Screen Recording was not granted to the terminal app [S-host]. In Tier B `game screenshot` saved the main menu and the user confirmed it with `game confirm <id> --main-menu yes` (build-155).
- **Evidence:** DESIGN.md §1.3, unity-41, unity-42, perf-29, build-155.
- **Status:** Decided, measured: B6 passed in Tier B on 2026-11-19. The example game, ported once by path and once by answering the prompt, reached its main menu on D3DMetal from each copy's launcher, with screenshots and the user's confirmation (`.evidence/tierb/13-game-d3dmetal/`, `.evidence/tierb/15-prompt-game-d3dmetal/`), and both test programs passed in `make verify-hw` with the D3DMetal proofs and the negative control (`.evidence/tierb/12-verify-hw/`). The primary therefore has evidence for C4 as well. Tier C, the user's ten-minute play test (`docs/ACCEPTANCE.md`), is still pending.

### D-04 Fallback runtimes F1, F2, F3
- **Decision:** F1 is dappermint/winecx-gptk `runtime-v4.8.1` (the same winecx `9f3f644` source) as a `data/pins.json` row with `"default": false`. F2 is the primary runtime without GPTK: its bundled DXVK 1.10.3 for D3D10/11 and Wine's vkd3d for D3D12, used automatically while no GPTK is imported and named in the plan. F3 is the user's existing CrossOver 26.3, driven through its CLI with `CX_BOTTLE_PATH` inside the root and never modified; it brings D3DMetal 3.0, not 4.
- **Alternatives:** Gcenx wine-devel 11.21 as a DXVK/vkd3d-only fallback (rt rec 2); a watch list with Soju engine-v1.10 and the 4.8.4-beta.1 engine (DESIGN.md §1.3).
- **Reason:** F1 covers a bad build or a deleted asset, not the lineage stopping (rt-18, judge-02); F2 keeps games playable without an image (D-37); F3 serves people who already own CrossOver (D-20).
- **Evidence:** rt-18, rt-27, rt-28, rt-29, rt rec 6, gptk-21, judge-02, [S-smoke] (D3D12 passed on vkd3d at feature level 11_0; D3D11 passed on DXVK with `d3d11,d3d10core=n,b` and failed on wined3d).
- **Status:** F1 pending A10 and B12. F2 decided; its isolated-bottle run through AppDefaults is pending A2, and the example game on DXVK is unproven, because that run was cut off before its videos [S-dxvk]. F3 is designed but placed after v1 (DESIGN.md §1.3); pending the user's answer to §16.2 Q9 (D-20).

### D-05 Implementation language
- **Decision:** stage 0 (`./setup`, `bin/gameport`) is POSIX sh using base-OS tools by absolute path, linted with `shellcheck -s sh`, parsed with `/bin/sh -n` and `/bin/dash -n`, and tested under both shells. Everything else is a Python 3.9 standard-library CLI run on the Command Line Tools' python3 with `-I -B`.
- **Alternatives:** all shell in bash 3.2 (the minimal and experience drafts; devtools rec 4); any Python package or newer Python (absent on a fresh Mac).
- **Reason:** game paths travel as argv lists with no shell evaluation; PE, Mach-O, UDIF and plist parsing need only the standard library (compat-39, judge-13); one fake host covers every failure test; ShellCheck has no bash-3.2 mode and bash 3.2 runs some bash-4 code silently wrong, while `-s sh` flags bashisms such as process substitution, brace expansion, `[[ ]]`, arrays, `pipefail` and `local` (devtools-37, devtools-46, judge-05). A fresh Mac has no Homebrew and no usable Python (`/usr/bin/python3` is a shim that opens the CLT installer, plat-13), so stage 0 installs the CLT first and finds python3 through `xcode-select -p`.
- **Evidence:** judge-05, judge-14 (`/bin/dash` present; CLT python3 3.9.6), devtools-22 to devtools-25, devtools-38 (downloads use curl, since LibreSSL 2.8.3 lacks TLS 1.3), compat-48, DESIGN.md §2.
- **Status:** Decided. Python 3.9.6 is past upstream end of life (DESIGN.md §16.1 risk 7); `GAMEPORT_PYTHON` can name another Python 3.9 or later.

### D-06 Homebrew on by default, homebrew/core only
- **Decision:** an existing `/opt/homebrew/bin/brew` is adopted; otherwise stage 0 downloads the pinned `Homebrew.pkg` 7.0.14, checks its sha256, requires `pkgutil --check-signature` to show "Developer ID Installer" with Team ID 927JGANW46 and `spctl -a -t install` to exit 0, then runs `sudo installer -pkg … -target /`. No third-party taps. The tool's own brew calls set `HOMEBREW_NO_AUTO_UPDATE=1`, `HOMEBREW_NO_INSTALL_UPGRADE=1` and `HOMEBREW_NO_ANALYTICS=1`. `--no-homebrew` opts out.
- **Alternatives:** Homebrew opt-in (minimal draft, plat rec 2); Homebrew's `install.sh`, which needs a cached sudo in the same terminal (plat-10, plat-52); Wine casks and third-party taps (casks are quarantined and the Wine casks disabled; taps need trust and lose a `git checkout` pin: plat-02, plat-04, plat-06, plat-08).
- **Reason:** the brief lists Homebrew in the bootstrap; the `.pkg` is notarized and checkable with base-OS tools (`xcrun stapler` is a CLT shim, plat-44).
- **Evidence:** plat-12, plat-44, plat-54, judge-03, judge-18.
- **Status:** Decided. The root steps (Homebrew.pkg, Rosetta) cannot run here because the user's settings deny sudo (PROGRESS); faked-command Tier A tests cover them until a real fresh-Mac run (DESIGN.md §16.1 risk 8).

### D-07 Command Line Tools through Apple's dialog
- **Decision:** `xcode-select --install` opens Apple's dialog with its licence panel; stage 0 polls every 10 s for up to 30 minutes, needs a desktop (Aqua) session (26) and exits 11 in a non-interactive run.
- **Alternatives:** the headless "install on demand" marker route that Homebrew's installer uses (plat-11).
- **Reason:** the marker route rests on one secondary report for macOS 27 (plat-15) and skips Apple's licence panel (plat-14).
- **Evidence:** plat-11, plat-14, plat-15, DESIGN.md §5.5.
- **Status:** Decided. A real CLT install cannot be tested here without removing the CLT (DESIGN.md §16.1 risk 7); stage 0's detection logic is pending A13.

### D-08 Engines: a runtime clone plus Apple's unmodified overlay
- **Decision:** one verified, read-only tree per runtime and one engine per (runtime, GPTK build): an APFS clone (`cp -c -R`) of the runtime with Apple's `redist/lib` copied over it byte for byte with `ditto`, plus the Read Me's MetalFX names (`nvngx.dll` as a byte-identical copy of `nvngx-on-metalfx.dll`, `nvngx.so` as a symlink to `../../external/libd3dshared.dylib`). Apple's files are never patched, re-signed or wrapped, and the `x86_64-unix/*.so` bridges stay symlinks.
- **Alternatives:** Apple's literal `mv wine wine.old`, which moves Wine's own builtins away (rt-26); interposer copies (rt-23); byte patches (rt-42); a separate GPTK DLL folder (whether unmodified GPTK works from one is unconfirmed; winecx searches its own `lib/wine` before `WINEDLLPATH`, perf-23).
- **Reason:** GPTK stays unmodified, as Apple's licence requires (§2D, gptk-32), and engines sit side by side for switching and rollback.
- **Evidence:** rt rec 4, rt-21, rt-26, gptk-15, gptk-16, [S-B] (all 18 regular files byte-identical, symlinks kept, `codesign --verify --strict -R='anchor apple'` passes in the new place).
- **Status:** Decided; the overlay is measured [S-B]. The read-only engine and the design's checks are pending A6 and B4. Known side effect: Apple's 2-export `d3d10.dll` replaces Wine's 29-export one on GPTK engines, so games that import `d3d10.dll` go to the `+none` engine with DXVK (gptk-43, DESIGN.md §6.4).
- **Amended after the stage 3 review (LIC-03):** each engine also carries Apple's three notices, read-only, in `apple-notices/`, checked with the overlay, and a bottle holds the engine's notices in `prefix/apple-notices/` while Apple's MetalFX DLLs are placed in it (gptk-31). An engine that lacks only the notices gets them back without being assembled again, so its files and self-test verdict stay; Tier B repaired the engine on this Mac that way (`.evidence/tierb/16-notices-migration/`). After the final review (COR-03, SAF-01), restoring an engine's notices or assembling it again also brings them into each bottle that holds Apple's DLLs from it, under that bottle's lock; a busy bottle is skipped with a warning and gets them at its next change.

### D-09 Bottle isolation
- **Decision:** one bottle per game. Every Wine call gets an environment built from nothing (only `HOME`, `USER`, `LOGNAME`, `LANG`, `LC_*` and `TMPDIR` are inherited) with `XDG_CONFIG_HOME`, `XDG_CACHE_HOME` and `XDG_DATA_HOME` inside the bottle; `user-dirs.dirs` points every shell folder into the bottle's `home/`; after wineboot, `z:` is removed and winemenubuilder disabled; every symlink under `prefix/drive_c` and `prefix/dosdevices` must resolve inside the bottle (80 otherwise).
- **Alternatives:** replacing the shell-folder links with folders after wineboot (reliability and minimal drafts), which misses the real `Desktop` folder whose `My Mac Desktop` link points at `~/Desktop` (judge-06, judge-07); keeping `z:`; pointing `z:` at a bottle-local `exchange/` folder (the fallback).
- **Reason:** a fresh prefix links Documents, Downloads, Music, Pictures and Videos to the real home folders and maps `/` as `z:` ([S-rt], judge-07), so Windows programs would see the whole Mac and trigger Files & Folders prompts (plat-36).
- **Evidence:** judge-06, judge-07, judge-08, plat-36, unity-35, DESIGN.md §7.1-§7.3.
- **Status:** Decided, measured in run iso1 (a subset of A1, B5 and B6, on the GPTK engine): 0 invariant violations with `z:` removed; the D3D11, D3D12 and media self-tests pass; the example game renders on D3DMetal; `~/.cache` is unchanged and nothing is written under the bottle's `home/` [S-iso]. The `exchange/` fallback has not been needed. The main-menu check, part of B6, passed in Tier B on 2026-11-19 (D-03).

### D-10 Licence acceptance
- **Final (O2):** the CLI accepts a licence (GPTK, Rosetta, an installer's EULA) only at a TTY prompt or through an explicit flag (`--accept-gptk-license`, `--agree-rosetta-license`, `--accept-installer-eula`). A skill may pass such a flag only after the user explicitly accepts in that session through AskUserQuestion, having been shown the licence scope and the path of the full text. A timeout or an unclear answer is never acceptance. No deny rules on licence flags.
- **Judge (D10):** only the user accepts, at a Terminal prompt or with a flag the user types; Claude never passes a licence flag, and deny rules back that up. **Why changed:** the user explicitly authorized flag acceptance for test runs (PROGRESS), and the requirement is "prompt or flag".
- **Alternatives:** the drafts' "the skill passes the flag after AskUserQuestion", without the scope and full-text conditions (DESIGN.md §0.3); relying on the disk-image tools to prompt (D-33).
- **Reason:** acceptance stays an explicit user choice, never silent; AskUserQuestion is never auto-approved in any permission mode (claudecode-41); Rosetta's own flag accepts "without any user interaction" (plat-17), so the tool must gate it.
- **Evidence:** gptk rec 2, gptk-29, plat-17, plat-32, claudecode-41, DESIGN.md §6.2.
- **Status:** Decided. DESIGN.md text saying Claude never passes a licence flag (§0.3, §0.4, §6.2 step 3, and §13.3 with its CLAUDE.md invariant) is superseded. Each acceptance is recorded in `state/licenses.json` (SPEC.md §5.4, Records): GPTK's with the licence sha256 and, for a `.dmg`, the image sha256 (D-33); an installer EULA's, before the installer starts, with the sha256 of the copy that runs (the staged copy for a port, the allowlisted SteamSetup.exe for `store steam install --silent`); Rosetta's from ./setup's note when the run that installed it stopped before stage 1 (D-45). ./setup's Rosetta prompt, the `--agree-rosetta-license` help and the notice that flag prints say where Apple lists its licence agreements, https://www.apple.com/legal/sla/, the list Apple's own prompt names and `--agree-to-license` skips (build-145). These came from the stage 3 review (LIC-04, LIC-05, LIC-06, LIC-07). The acceptance for today's test runs is logged in `.evidence/` (PROGRESS).

### D-11 Launcher: a small C program that spawns the CLI and waits
- **Decision:** a short C program (CoreFoundation and `posix_spawn`; source in DESIGN.md Appendix C, kept under `launcher/`), built once at setup with the CLT's clang and copied byte for byte into each `.app`. It reads `GameportTool` and `GameportGameId` from Info.plist, spawns `gameport game launch <id> --from-launcher`, waits and returns its status. The bundle is ad-hoc signed once and never changed afterwards.
- **Alternatives:** a C program that `exec`s the CLI (reliability draft); a shell-script bundle (minimal draft); an `osacompile` applet (experience draft; kept as the documented fallback, exp-04).
- **Reason:** the bundle's own process stays the parent and, unconfirmed (inference), the responsible process for privacy prompts; an ad-hoc designated requirement is a cdhash, so any change resets the microphone, Local Network and Screen Recording grants (plat-39, plat-45); two builds of the source differ, so it is built once and copied (judge-15); a locally built bundle carries no quarantine (plat-25).
- **Evidence:** plat-25, plat-37, plat-39, plat-43, plat-45, judge-15, [S-A5].
- **Status:** Decided; A5 measured that the bundle signs and verifies, carries no quarantine, opens through Launch Services (`open -W`), that its launcher spawns the tool with `game launch <id> --from-launcher` and waits, and that a D3D12 test program passed on D3DMetal through it [S-A5]. In Tier B on 2026-11-19 the example game reached its main menu on D3DMetal from each copy's launcher (D-03). After the stage 3 review (DOC-03) the launcher also shows its "gameport is missing or was moved" alert, and exits 93, when the tool exits 126 or 127: the root's `bin/gameport` pointer outlives a moved or deleted checkout, and sh then exits with one of those codes (build-150). A Tier A test runs the built launcher, with the alert call hooked, through each of those cases. The alert on screen and which app macOS names in privacy prompts are not yet measured (DESIGN.md §16.1 risk 12).

### D-12 The safety boundary is the CLI
- **Decision:** one module (`host.py`) is the only code that spawns processes or changes files. Its write guard allows only the root, the launcher folder and manifest-recorded external caches (39 otherwise); deletes never follow symlinks and refuse mount points; destructive verbs need a TTY confirmation or `--confirm <id>`; `game set` takes exactly one `KEY=VALUE`, and a new change is refused while an earlier one has no verdict.
- **Alternatives:** guards in the skills' `allowed-tools` or in `.claude/settings.json` rules.
- **Reason:** `allowed-tools` pre-approves and restricts nothing (claudecode-17); permission rules match command text only and are no security boundary (claudecode-20); rules that must always hold belong outside skill text (claudecode-27).
- **Evidence:** claudecode-17, claudecode-20, claudecode-27, DESIGN.md §2.4, §5.2, §11.3.
- **Status:** Decided. Tier A tests `test_write_guard`, `test_source_never_written`, `test_delete_does_not_follow_links` and `test_one_change_at_a_time` carry it (DESIGN.md §14.2; written in the build stage).

### D-13 Five skills, and which ones Claude may start
- **Final (O1, O3):** project skills `gameport` (the main porting skill), `gameport-setup`, `gameport-troubleshoot`, `gameport-tune` and `gameport-update`. `gameport`, `gameport-troubleshoot` and `gameport-tune` are model-invocable; `gameport-setup` and `gameport-update` are user-only (`disable-model-invocation: true`). Each calls `"${CLAUDE_SKILL_DIR}/../../../bin/gameport"`, runs inline (never `context: fork`) and asks through AskUserQuestion.
- **Judge (D13):** `bottlesmith-port`, `-setup`, `-troubleshoot`, `-tune` and `-update`, with port, setup and update user-only. **Why changed:** the main skill is non-destructive, and every change it makes is reversible and asked first; setup and update can run destructive operations (uninstall, removing old versions) when the user asks, with the CLI's confirmations, and the brief makes destructive skills user-only.
- **Alternatives:** a CLI path from the cwd or from `${CLAUDE_PROJECT_DIR}`, which points elsewhere under `--add-dir` (claudecode-44); per-skill wrapper scripts (experience draft).
- **Reason:** a user-only skill's description leaves Claude's context and Claude cannot start it (claudecode-15); a forked skill cannot ask the user (claudecode-30); `${CLAUDE_SKILL_DIR}` is substituted in the body and in `allowed-tools` (claudecode-18); the names avoid bundled and built-in names and Apple's `porting-*` skills (claudecode-38, gptk rec 13).
- **Evidence:** claudecode-15, claudecode-18, claudecode-30, claudecode-38, claudecode-41, claudecode-44.
- **Status:** Decided. One detail to confirm: without a TTY, DESIGN.md §4.5 and §5.2 accept a destructive command only with a `--confirm <id>` the user types, and O3 and O4 do not say how a skill supplies it. SPEC.md R-SAFE-08 reads it the way O2 treats licence flags: a skill passes `--confirm <id>` only for an action the user asked for and confirmed through AskUserQuestion in that session; a timeout never counts, and `--yes` never approves a deletion. The main session has to confirm or change that reading.

### D-14 One exit-code table
- **Decision:** `data/exit-codes.json` is the single source of truth: 10-26 hands-on steps, 30-39 path and input, 40-46 host, 50-57 download and trust, 80-89 operations, 90-97 state, 100-102 store route, 130 and 143 signals. Stage 0 uses the same numbers for its subset.
- **Alternatives:** the minimal draft's 10-64 and the experience draft's 10-62 layouts (DESIGN.md §0.4).
- **Reason:** every hands-on step and failure gets its own code that a skill can branch on (claudecode-40); 64-78 stay unused because sysexits(3) defines them (rel-12, re-checked by the judge).
- **Evidence:** DESIGN.md §5.3, §0.4, claudecode-40.
- **Status:** Decided; a Tier A test checks that the table, `errors.py`, stage 0 and the README anchors agree (DESIGN.md §14.2).

### D-15 Defaults set from measurement
- **Decision:** `sync` is none (`WINEMSYNC` unset), `cpu.advertise_avx` is unset (never `0`), and `CX_APPLEGPTK_LIBD3DSHARED_PATH` is unset; each matches what the passing runs used.
- **Alternatives:** msync and AVX advertising on by default (the perf topic's recommendations, following CrossOver's `ROSETTA_ADVERTISE_AVX=1`, perf-15; the experience draft); setting the libd3dshared variable, as CrossOver and Soju do (rt-24).
- **Reason:** no alternative has a measurement on this Mac; Apple's Read Me default for AVX is off (gptk-36, perf-07); the spike runs set no `WINEMSYNC` (judge-17, [S-iso]) and rendered without the libd3dshared variable (rt-43, and run iso1, whose `env -i` environment held no such variable [S-iso]); one `WINEMSYNC` value must hold for every call in a bottle (perf-19).
- **Evidence:** judge-17, perf-07, perf-15, perf-18, perf-19, rt-24, rt-43, gptk-36.
- **Status:** Pending A4 and B8 (msync), B8 (the libd3dshared variable) and B10 (AVX); each may flip its default.

### D-16 Common Windows dependencies
- **Decision:** an allowlist of winetricks verbs from homebrew/core (`corefonts`, `vcrun2022`, `d3dcompiler_47`, `cjkfonts`), each preceded by an APFS snapshot of the prefix and recorded with "restore the snapshot" as its undo; a game's own bundled VC++ installer is preferred. DirectX setup, `winetricks mf`, mf-install and native mfplat are never used.
- **Alternatives:** no winetricks (minimal draft), which drops the brief's dependency deliverable; Microsoft's media DLLs (unity-33, unity-34).
- **Reason:** Microsoft's DirectX runtime "will not run" under Wine (compat-37); the media verbs pull Windows 7 binaries (unity rec 6); CrossOver's Steam tie, winetricks and Lutris all add Core Fonts to store bottles (stores-41 to stores-43).
- **Evidence:** compat-37, compat-38, unity rec 6, stores rec 2, plat-09 (winetricks 20260125 in homebrew/core), DESIGN.md §7.6.
- **Status:** Pending A12: winetricks has not been run against this runtime. Tier B's first setup on 2026-11-19 installed winetricks 20260125 with cabextract and p7zip from homebrew/core (`.evidence/tierb/01-setup-first/`). The winetricks setup installs is now pinned as well as recorded, and uninstall takes the pin off again (D-42).

### D-17 Installers run their own window by default
- **Decision:** an installer starts with its own window and the destination pre-filled, so the user sees the vendor's licence there. `--silent` needs the user's EULA acceptance (`--accept-installer-eula` or a prompt; 25 otherwise). Without a TTY the installer starts detached and the command exits 19 until the user finishes the window and runs `port --resume <id>`. Success means a new main executable, not an exit code.
- **Alternatives:** silent installs by default (reliability draft).
- **Reason:** silent switches hide the wizard, where the licence page lives (unconfirmed inference from Inno Setup's documentation, DESIGN.md §7.5); exit codes are a weak success signal: Steam's NSIS installer exited 0 on a silent install, while Lutris' Steam script expects return code 512 (stores-07).
- **Evidence:** rel-01 and rel-03 (re-checked by the judge), min-12 and exp-08 (draft lookups, DESIGN.md Appendix B), stores-06, stores-07, DESIGN.md §7.5.
- **Status:** Decided. O2 covers `--accept-installer-eula` too; because the tool has no copy of an installer's licence text before the installer runs (inference, unconfirmed), the window run stays the default. Wine's `msiexec` switches are untested under Wine (DESIGN.md Appendix B). After the stage 3 review a window run checks the desktop (Aqua) session first and stops with 26 before the installer starts when there is none, as over SSH (CR-03), and a `--silent` run records the acceptance with the sha256 of the staged copy that runs, so a port resumed after the original's volume is gone still records it (LIC-04).

### D-18 Claude Code permission rules
- **Final (O4, amended after the wave B review, the stage 3 review (SEC-04) and the final review (SAF-02)):** `.claude/settings.json` holds deny rules only for `Bash(*sudo *)`, `Bash(*sudo)`, `Bash(*xattr *)` and `Bash(*spctl *)`, plus ask rules for every command that carries a licence flag or a destructive confirmation, and for `./setup`: `Bash(*--accept-gptk-license*)`, `Bash(*--agree-rosetta-license*)`, `Bash(*--accept-installer-eula*)`, `Bash(*--confirm*)`, `Bash(*--delete-games*)`, `Bash(*--remove-brew-formulae*)`, `Bash(*game launcher * remove*)`, `Bash(./setup*)`, `Bash(*/setup)`, `Bash(*/setup *)` and `Bash(*sh setup*)` (`sh setup` or `bash setup` from the gameport folder; it does not match `bin/gameport setup`).
- **Why the ask rules were added:** the wave B docs reviewer found that the skills' wildcard `allowed-tools` entries (for example `port *`) also pre-approve those flags, so a licence flag could run with no permission prompt at all. Claude Code evaluates deny, then ask, then allow, and an ask rule prompts even over a matching allow rule and even in auto mode (build-97). The ask rules add the human's approval of the exact command on top of the skills' AskUserQuestion consent (O2), without blocking anything the user wants.
- **Judge (DESIGN.md §13.3):** the same four, plus the uninstall, `game delete`, `gptk remove`, `runtime remove` and `store steam remove` commands, the three licence flags and `--confirm`. **Why changed:** the CLI's confirmations are the guard, licence flags follow O2 (D-10), and those rules would block the user-requested Tier B uninstall test.
- **Alternatives:** allow rules for the CLI, which wait for workspace trust (claudecode-07); no settings file.
- **Reason:** the kept rules stop Claude from running as root, clearing quarantine by hand or touching Gatekeeper's state (plat-28), none of which the tool needs from Claude. Deny rules apply without trust but only when Claude starts at the repo root, and they match command text only (claudecode-07, claudecode-20, claudecode-42).
- **Evidence:** claudecode-07, claudecode-20, claudecode-42, plat-28, PROGRESS (the user's settings deny sudo).
- **Status:** Decided.

## User defaults

### D-19 CLI plus Claude Code skills, no GUI app
- **Decision:** a CLI (`bin/gameport`, a POSIX sh shim that runs the Python package) plus the five project skills in `.claude/skills/` that call it (D-13). No GUI app; the only graphical pieces are the generated Finder launchers and their alerts.
- **Alternatives:** a GUI app (excluded by the brief); plugin or marketplace packaging (deferred, claudecode rec 1); saved workflows, which need a paid plan and can be turned off (claudecode-10).
- **Reason:** committed project skills reach everyone who clones the repo (claudecode-01); the CLI follows the Agent Skills script rules: no prompts in non-interactive mode, JSON on stdout, diagnostics on stderr, `--dry-run`, idempotent steps, documented exit codes (claudecode-40).
- **Evidence:** claudecode-01, claudecode-10, claudecode-40, claudecode rec 7, DESIGN.md §2.3, §5.1.
- **Status:** Decided.

### D-20 Free runtime by default; CrossOver optional
- **Decision:** the default path is free and scriptable (D-02, with F2 while no GPTK is imported). CrossOver is an optional backend for people who already have it (F3, D-04): the tool uses the user's app through its CLI and never downloads, installs or changes it.
- **Alternatives:** CrossOver as the default (paid after a 14-day trial, and it ships D3DMetal 3.0: rt-25, rt-27, gptk-21); a private CrossOver copy with GPTK 4 swapped in (breaks the app's seal, and updates revert it: rt-29, rt rec 6).
- **Reason:** the brief's default; C1 needs GPTK 4 and C6 needs a free path.
- **Evidence:** rt-25, rt-27, rt-28, rt-29, rt-46, rt rec 6, DESIGN.md §1.3.
- **Status:** Free default decided. The CrossOver adapter is designed, but DESIGN.md places it after v1 (§1.3, §16.2 Q9), which narrows the brief's default; pending the user's answer. This version only detects CrossOver for doctor; the unused gate for the adapter and exit 15, which only it raised, were removed on 2026-11-19 (DESIGN.md §5.3, amended).

### D-21 Porting starts from a path the user gives; the disk is never searched
- **Decision:** `inspect` and `port` take exactly one path after `--`. With none, a TTY prompt accepts a typed, pasted or Finder-dragged path; a non-interactive run exits 21. A pure normaliser (it never globs, lists a parent or searches) tries readings in order: as given, without one pair of outer quotes, without backslash escapes, as a `file://` URL, in NFC and NFD. The first that exists wins; two different existing readings exit 22; none exits 30 with the readings tried. Relative paths are accepted only at a TTY, with confirmation. The porting skill takes the path only from `$ARGUMENTS`, asks through AskUserQuestion when it is empty, and never searches, lists or guesses. The one bounded lookup is for the GPTK image: already-mounted volumes with the confirmed name and the top level of `~/Downloads`, not recursive, as the brief allows.
- **Alternatives:** scanning common game folders or store libraries (excluded by the brief).
- **Reason:** the brief's default; `$ARGUMENTS` keeps an unquoted path with spaces whole (claudecode-24); Claude asks only when the skill says so (claudecode-41); the CLI does every read of the game folder, which avoids auto mode's first-read prompt (claudecode-32).
- **Evidence:** claudecode-24, claudecode-32, claudecode-41, claudecode rec 4, gptk-05, gptk-06, DESIGN.md §5.4, §6.1, §14.3.
- **Status:** Decided; the exact bytes that a Finder drag and a paste deliver are pending A11 (two minutes of the user's time).

### D-22 Copy by default; in place only on request
- **Decision:** `port` copies the game with `cp -c -R` into `prefix/drive_c/Games/<Folder>.partial/` and renames it when done (an APFS clone, about 0 s, on the same volume), then checks file count and bytes (36 on a mismatch). `--in-place` maps the source as drive `g:` and refuses file fixes (37). The tool never writes the source in either mode, and quarantine on game files is reported, never stripped.
- **Alternatives:** running in place by default, which lets the game write into the user's folder.
- **Reason:** the brief's safety rules: never write to the source folder; per-game file changes only in the bottle's copy, reversible and recorded.
- **Evidence:** rel-09 (`cp -c` clones and falls back to a copy; re-checked by the judge), plat rec 7, [S-dxvk] and [S-game] (clones took about 0 s), DESIGN.md §7.4.
- **Status:** Decided. Tier A `test_source_never_written` covers it (DESIGN.md §14.2). The Tier B comparison passed on 2026-11-19: after both ports and their D3DMetal runs, the example game's folder still matches its preflight checksum list (4,810 files; `.evidence/preflight/`, `.evidence/tierb/15-prompt-game-d3dmetal/`). Since the stage 3 review (SEC-05) the copy is also checked against the isolation rule before it is renamed into place, so a failure (80) removes the partial copy and a rerun copies again; links that leave the source are judged as the kernel resolves them (build-135).

### D-23 Store clients: Steam first, secondary and best effort
- **Decision:** `gameport store steam` installs the Windows Steam client into its own `store-steam` bottle on the default engine, and the docs and the tool's output label the route best effort. It runs only on winecx-gptk 4.8.3 or later (100 otherwise), accepts the installer from Valve's CDN only by an allowlisted sha256, and treats sign-in as the user's step (18). Other store clients stay experimental, with CrossOver recommended for them.
- **Alternatives:** making a store client the main route; supporting other stores by default (stores rec 13).
- **Reason:** the brief's default; the runtime's maintainers report Steam installed, signed in and used on 4.8.3 without a GPTK payload (rt-19, stores-22), while 4.8.3 still asserts on every P2P or relay connection, fixed only in 4.8.4-beta.1 (stores-23).
- **Evidence:** O5, [S-steam], stores rec 1, stores rec 2, stores-01, stores-02, stores-22, stores-23, DESIGN.md §12.
- **Status:** Decided. On the primary engine with GPTK deployed, the client reached its "Sign in to Steam" window (O5); that run started from a fresh prefix, and its notes record no Core Fonts or VC++ step. In Tier B on 2026-11-19 the CLI's own route did the same: `gameport store steam install --silent --accept-installer-eula`, with the user's acceptance of Valve's installer terms, reached the sign-in window on the GPTK engine in about 10 minutes and exited 18, and `store steam stop` stopped the client (`.evidence/tierb/14-steam/`). Signing in and Steam's networking are not tested, because no credentials are ever handled.

### D-24 MIT replaces the Unlicense
- **Decision:** the repository's original Unlicense `LICENSE` is replaced with MIT. Vendored MIT data (SteamDB rules, the AWACY list, ported Detect It Easy heuristics) is listed in `THIRD_PARTY.md` with its commit, sha256 and copyright line. No Apple file, Wine build, installer or game file is committed or re-hosted; the runtime is fetched from upstream, with its LGPL source locations recorded.
- **Alternatives:** keeping the Unlicense.
- **Reason:** the brief's default; MIT data may be bundled with its notice, while GPL-3.0, CC BY-NC-ND and unlicensed code is cited as facts only (compat-49, rt-17); the runtime archive ships no licence texts (rt-50); Apple's licence allows only non-commercial distribution of unmodified files with notices (gptk-31, gptk-32), and the project ships none.
- **Evidence:** judge-16, compat rec 1, compat-49, rt-17, rt-50, gptk-31, gptk-32, PROGRESS.
- **Status:** Decided; the foundation build writes the MIT file and the scaffold commit carries it (PROGRESS). On 2026-11-18 the working tree's `LICENSE` already held the MIT text; until the scaffold commit, the committed copy is the Unlicense.

### D-25 Local git only
- **Decision:** the repository stays local. Commits happen at green milestones (after `make verify` passes); remotes, pushing and publishing are the user's. The Tier A CI workflow (`.github/workflows/verify.yml`) is committed but stays dormant until a remote exists; until then `make verify` is the gate.
- **Alternatives:** creating a remote and running CI now (the user's call).
- **Reason:** the brief's default; publishing is a user step.
- **Evidence:** DESIGN.md §14.1, §14.4; devtools-19 to devtools-25 (the runners CI will use).
- **Status:** Decided.

## Main-session process

### D-26 Progress file at `docs/PROGRESS.md`
- **Decision:** the main session keeps its resume snapshot (state, the user's answers, running work, next step) in `docs/PROGRESS.md`.
- **Alternatives:** a self-ignored progress folder at the repo root.
- **Reason:** the user's instruction.
- **Evidence:** PROGRESS ("Progress file here (user instruction)").
- **Status:** Decided; in use.

### D-27 Evidence and spike files stay out of git
- **Decision:** spike material (runtimes, prefixes, mounts, downloads, run logs) lives in `.spike/`, and evidence (the example game's preflight checksum list, the logged licence acceptance for test runs, screenshots and logs to come) in `.evidence/`. Each folder holds its own `.gitignore` of `*`, so neither is committed, whatever the repo `.gitignore` says.
- **Alternatives:** entries in the repo `.gitignore` (today GitHub's Python template, which the scaffold replaces, DESIGN.md §0.5); committing redacted evidence.
- **Reason:** these folders hold Apple binaries, Wine builds, installers, game files and logs of game content, all of which must stay local; their findings reach the repo as text in `docs/research/`.
- **Evidence:** PROGRESS, judge-16, DESIGN.md §14.2 (the tracked-binary and personal-path scans).
- **Status:** Decided; in effect.

### D-28 Pinned developer tools in `.tools/`
- **Decision:** ShellCheck v0.11.0, shfmt v3.14.1 and ruff 0.17.5 (macOS arm64 and Linux x86_64 assets) and llvm-mingw 20261104 (macOS universal) are fetched into the self-ignored `.tools/` by `tools/fetch-dev-tools.sh` and checked against pinned sha256 values with `shasum -a 256 -c`; `gh release verify-asset` is an optional extra for shfmt and ruff only. The compiler is called by absolute path. llvm-mingw moves to 20261117 only after the test programs are rebuilt with `-Werror` and re-run.
- **Alternatives:** Homebrew formulae (no checksum pin, and no use on the Linux lint job); Homebrew's GCC mingw-w64, which owns the bare `x86_64-w64-mingw32-gcc` name on this Mac (devtools-18).
- **Reason:** the same lint and build results on this Mac and in CI, with no binary in git.
- **Evidence:** devtools-01 to devtools-09, devtools-12, devtools-16, devtools-43, devtools rec 2, devtools rec 3.
- **Status:** Decided; llvm-mingw 20261104 is in `.tools/` and built every test program with `-Wall -Wextra -Werror` (PROGRESS); the fetch script comes with the foundation build.

## Decisions from the on-hardware spikes

### D-29 GStreamer registry and XDG cache inside the root
- **Decision:** every Wine call sets `GST_REGISTRY_1_0` to `<root>/cache/gst/<engine-id>/registry.x86_64.bin` and the `XDG_*` folders inside the bottle, and unsets `GST_PLUGIN_PATH`, `GST_PLUGIN_PATH_1_0` and `GST_PLUGIN_SYSTEM_PATH_1_0`. For the same reason DXVK gets `DXVK_STATE_CACHE_PATH` and `DXVK_LOG_PATH` inside the bottle.
- **Alternatives:** GStreamer's default `~/.cache/gstreamer-1.0/registry.x86_64.bin`, which the first spike run wrote outside the prefix [S-dxvk]; one registry per runtime instead of per engine (unity rec 1).
- **Reason:** all tool state belongs under one root; GStreamer reads `GST_REGISTRY_1_0` first and otherwise the XDG cache folder (unity-35); with the plugin path unset, the runtime's winegstreamer uses its own plugins and a user's GStreamer cannot add any (unity-46); DXVK otherwise writes its state cache into the current folder [S-smoke].
- **Evidence:** unity-35, unity-46, unity rec 1, [S-dxvk], [S-smoke], [S-game], [S-iso].
- **Status:** Decided, measured: with both set, `~/.cache` stayed untouched in the D3DMetal game runs and in iso1 [S-game], [S-iso].

### D-30 Media warm-up per engine with gp-mf-smoke
- **Decision:** after building each engine, setup runs gp-mf-smoke (from `testprogs/mf_smoke.c`), which finds and activates the H.264 and AAC decoders. That pays Rosetta's first-run translation of the runtime's 231 GStreamer plugins and builds the registry before any game starts. A launch after a macOS build change warns that the first start may take about 2 minutes.
- **Alternatives:** no warm-up, so the first game launch waits; a warm-up once per runtime install (unity rec 1; [S-mf] calls the test suitable per runtime).
- **Reason:** on a fresh runtime the first launch waited about 2 minutes before the videos started while Rosetta translated the plugins; once that translation was cached, a cold registry rebuild took 3 s ([S-dxvk], [S-game], [S-mf]).
- **Evidence:** [S-mf], unity-60, unity-x02, DESIGN.md §5.5 step 6, §10.2, §11.2 (`first-run-translation`).
- **Status:** Decided; whether each new engine needs it, or once per runtime is enough, is pending A6.

### D-31 Proof that D3DMetal rendered
- **Decision:** `selftest`, `game launch --test` and `doctor` require two signals, with no `D3DM_VENDOR_ID`, `D3DM_DEVICE_ID` or `D3DM_DEVICE_DESCRIPTION` set: (1) the adapter on record for the imported GPTK build, for 4.0b3 "AMD Compatibility Mode", vendor 0x1002, device 0x66af; (2) `D3DMetal.framework/Versions/A/D3DMetal` in `vmmap -w` of the process while it presents frames, checked for every matching PID. A negative control on the `+none` engine must report "Apple M6", vendor 0x106b, with no D3DMetal mapping. If d3dmetal is required and the proof fails, the command exits 84.
- **Alternatives:** the adapter name alone; a mapped libd3dshared; "builtin" in `+loaddll` output; D3DM log lines.
- **Reason:** every path without D3DMetal reports "Apple M6" (vendor 0x106b) [S-smoke], so the identity separates the paths and the loaded image confirms it; libd3dshared loads whether or not D3DMetal renders, and Apple's DLLs carry Wine's builtin marker (perf-30); clean runs printed no D3DM lines (perf-r02, [S-B]); the `D3DM_*` identity variables feed Wine's GPU entries and may change the reported adapter (unconfirmed; perf-29, perf-33); `pgrep -f` can return the loader's PID instead of the game's [S-iso].
- **Evidence:** [S-smoke], [S-B], [S-game], [S-iso], [S-A5], perf-29, perf-30, perf-33, perf-r02, gptk rec 11, DESIGN.md §11.4.
- **Status:** Decided, measured on both test programs, the example game and a launcher run. For an unknown future GPTK build, signal 1 relaxes to "differs from the negative control" and signal 2 stays mandatory.
- **Amended after the wave B review (game launches):** most games write no log that names the adapter, so signal 1 is unavailable for them and `game launch --test` would always have ended in RENDER_UNPROVEN 84. A game launch is now proven by signal 2 alone (the engine's D3DMetal mapped in a process of the game), with signal 1 recorded as extra evidence when an engine log provides it; 84 when no D3DMetal image is mapped, or when the log names another adapter. `selftest` keeps requiring both signals. The launch data reports `proof.level` as `two-signal` or `images`.

### D-32 Quarantine cleared only on verified copies
- **Decision:** `gptk import` copies `redist/lib` from the read-only mount into staging with `ditto`, re-verifies the copy (each file's sha256, the symlinks, and the code requirements `identifier "com.apple.D3DMetal" and anchor apple` and `identifier "com.apple.libd3dshared" and anchor apple`), and only then runs `xattr -drs com.apple.quarantine` on that staging copy, before making it read-only. Quarantine is never removed from anything else, game folders included.
- **Alternatives:** keeping the inherited quarantine, since Wine loaded the quarantined Apple-signed dylibs without a prompt [S-B]; copying with `ditto --noqtn`, which drops quarantine before anything is verified; a cask-style `xattr -drs` with an ad-hoc re-sign, which modifies Apple's files (gptk-17, gptk-32).
- **Reason:** the files on the mounted volume carry no xattrs, yet every copied file, folder and symlink inherited `com.apple.quarantine` from the Safari-downloaded image ([S-B], plat-26); the brief allows clearing quarantine only on files whose signature or checksum is verified; with the root otherwise free of quarantine, doctor and the launch preflight treat quarantine there as a finding (53 when the file also fails its manifest hash).
- **Evidence:** [S-img], [S-B], plat-21, plat-26, plat rec 7, gptk-22, gptk-23, rt rec 4, DESIGN.md §6.3.
- **Status:** Decided; Tier A `test_quarantine_cleared_only_after_verify` covers the order (DESIGN.md §14.2); the design's import path on the hardware is pending B3.
- **Amended after the stage 3 review (SEC-01):** only the two signed components were signature-checked, and a build not on record brought every file of the image, so an unsigned Mach-O could lose its quarantine and replace Wine's own libraries in the engine. Now a Mach-O outside `external/D3DMetal.framework` and `external/libd3dshared.dylib` is refused with 52 before anything is copied, and a build not on record brings only Apple's documented layout (gptk-12, gptk-13): what lies outside it leaves staging right after `ditto`, before the copy is re-checked and before quarantine is removed. For such a build the forwarder DLLs are checked only against the image itself, since no record pins them, under the import's warning.

### D-33 The tool shows the GPTK licence itself
- **Decision:** before mounting, the CLI reads the licence embedded in the image (resource `'RTF '` 5002 "English SLA" from the UDIF `koly` trailer, identical to `License.rtf`, sha256 `5abb2d05…18c8`), converts it with `textutil`, pages it at a TTY and writes a text copy into the root so a skill can show its path. Acceptance follows D-10, is recorded with the licence and image sha256, and is asked again for every new image. Mounting uses `diskutil image attach --readOnly --nobrowse --mountPoint` with stdin from `/dev/null` (fallback `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint`), and `diskutil eject` detaches.
- **Alternatives:** relying on the disk-image tools' own licence prompt; reading the licence with `hdiutil udifderez`, which is deprecated and fails while the image is attached (gptk-47); converting the image to UDTO (never, plat rec 8).
- **Reason:** `hdiutil attach` mounted the licence-bearing image in 3 s with no prompt ([S-img], plat-32), so Apple's licence would otherwise be accepted silently; hdiutil itself points to `diskutil image attach` (plat-31).
- **Evidence:** [S-img], plat-31, plat-32, gptk-29, gptk-41, gptk-47, judge-10, judge-13, gptk rec 2.
- **Status:** Decided. B1 (reading the licence before mounting) was run by the judge (judge-13); whether `diskutil image attach` prompts is pending B2.
- **Amended after the stage 3 review (LIC-06):** there is no pager. At a TTY the CLI prints the whole text before the scope and the prompt, with every control character but newline and tab removed, because the text comes from the image and an escape sequence in it must not drive the terminal; `--accept-gptk-license` shows only the path of the saved text. The image sha256 is recorded for a `.dmg` only: a mounted volume or a folder has no image file to hash.

### D-34 No game-file change for the example game
- **Decision:** the example game's recipe changes no game file. It carries only recipe-level Unity player arguments for a windowed first launch (`-screen-fullscreen 0 -screen-width 1280 -screen-height 720`) and `-logFile` into the bottle's log folder. The generic, reversible boot-video `move-aside` fix stays engine data, offered only on the `video-decode-missing` signature or a black screen the user reports; nothing in the code names the example game.
- **Alternatives:** applying the boot-video fix by default, the workaround from Wine bug 49287 and the developer's support post (unity-03, unity-05; renaming the files does not help, unity-06); `winetricks mf` or mf-install (Microsoft Windows 7 binaries, unity-33, unity-34; never).
- **Reason:** the known black screen (unity-01, unity-02) did not reproduce on this runtime: H.264 and AAC decoded through the bundled GStreamer, both video pipelines ran their full length with no bus errors, and the game window was up at t+75 s ([S-game], [S-iso], unity-41, unity-42).
- **Evidence:** [S-game], [S-iso], unity-41, unity-42, unity-43, unity rec 2, unity rec 4, DESIGN.md §10.1, §11.2.
- **Status:** Decided. The main menu was confirmed on screen in Tier B on 2026-11-19 (B6, D-03). That the boot videos show moving pictures is the first check of the Tier C script (`docs/ACCEPTANCE.md`); until it is run the docs say "videos decode; display not yet confirmed" (unity rec 2).

### D-35 Steam sign-in detection follows the bottle
- **Decision:** the Steam detector watches the bottle (its wineserver, gp-winlist's window list and Steam's own logs), not the first PID. The store bottle disables `nvapi64` for `steamwebhelper.exe` through `HKCU\Software\Wine\AppDefaults\steamwebhelper.exe\DllOverrides`. Reaching the sign-in window exits 18; `steam.exe -shutdown` stops the client.
- **Alternatives:** following the first `steam.exe`, which exits 42 and relaunches (the spike script's mistake, judge-17); `tasklist /fi WINDOWTITLE`, whose filter Wine ignores (stores-29); scoping processes by environment through `ps` (exp-14).
- **Reason:** in run steam-gptk-1 the `/S` install finished in 3 s, the first `steam.exe` exited 42 after a self-update and the client relaunched itself; a visible `SDL_app` window titled "Sign in to Steam" from `steamwebhelper.exe` then appeared, about 5 minutes after the first launch, and `-shutdown` ended every Steam process in 3 s (O5, [S-steam]). Chromium probes for an NVIDIA GPU, and loading D3DMetal takes the helper down, per Whisky (stores-19).
- **Evidence:** O5, [S-steam], judge-17, stores-19, stores-32, stores-44, DESIGN.md §12.
- **Status:** Decided for detection and the `nvapi64` override. That run used only this override, so DESIGN.md §12's other scoping rows (DXVK on the helpers; `nvapi`, `nvngx` and `d3d12` disabled for them) are not yet measured on this engine (B13 with full scoping; A9 on the plain runtime). Not recorded in that run: the 30 s steadiness and webhelper-log checks of the `signin` state, and whether the window painted its content (no screenshot). In Tier B on 2026-11-19 the CLI's detector, which needs the sign-in window steady for 30 s with no new webhelper launch, reached `signin` with the same single override (`.evidence/tierb/14-steam/`); whether the window painted its content is still not recorded.

### D-36 D3DMetal's shader cache: own only what appears
- **Decision:** D3DMetal's shader cache under `$(getconf DARWIN_USER_CACHE_DIR)d3dm/` cannot be moved, so the launcher lists that folder before and after each launch and records on the game, in the manifest, only entries that appeared after its own launch; uninstall removes only those.
- **Alternatives:** deriving the folder from the game's name; a variable that moves the cache (none exists).
- **Reason:** the cache keeps one folder per executable image name, shared by every Wine wrapper on the Mac, and it already held entries from other software dated before this work [S-iso].
- **Evidence:** gptk-39, perf-32, [S-iso], DESIGN.md §4.3.
- **Status:** Decided, measured; B11's naming question is answered [S-iso]. With the launchers (D-38), this is the only thing outside the root that the tool records in the manifest. ./setup's stage-0 note is the one file outside the root that the manifest does not record, apart from the default-root link that `setup --root DIR` leaves, and uninstall removes it too (D-45). Unconfirmed (inference): a folder for a common image name such as `steam.exe` may later be used by another Wine wrapper too.
- **Amended after the stage 3 review (SEC-06):** the end of a test, diagnose or launcher run and `game stop` recorded every new folder in `d3dm/`, so one that another Wine wrapper made meanwhile could be deleted with the game. Now an entry counts as the game's only when it appeared after its own launch and carries the name of the program the launch started, as the next launch's catch-up already required. `game delete` and uninstall remove only manifest entries that name one folder in `d3dm/`, and `game delete` reports any other recorded path as `cache_left`, leaving it on disk.

## Other judged decisions

### D-37 Behaviour without a GPTK image
- **Decision:** `setup` completes every other step, including the `+none` engine and its fallback self-test, records `gptk.status = "absent"`, and exits 13 with the download steps: Apple's Game Porting Toolkit page, its "Download the evaluation environment for Windows games" button, and a note that the download needs an Apple Account sign-in and cannot be scripted. `--no-gptk` records an opt-out and exits 0. `port` still works on F2, says so in the plan and marks the recipe provisional. After a later import nothing switches silently: each game moves with one recorded, reversible change and a test launch.
- **Alternatives:** exit 0 with a warning (the minimal and experience drafts).
- **Reason:** the GPTK libraries are part of the bootstrap deliverable, so their absence is not success, and a hands-on code tells a skill exactly what the user must do; a tool cannot fetch the image (gptk-02).
- **Evidence:** gptk-01, gptk-02, gptk-03, [S-smoke], DESIGN.md §0.4, §6.6.
- **Status:** Decided; Tier A `test_no_image` covers it (DESIGN.md §14.2), and F2 in an isolated bottle is pending A2.
- **Amended after the stage 3 review (CR-04):** `gptk import` and setup's gptk step now name those games: the import's result lists each game whose bottle is still on a `+none` engine as `provisional_games` (id, title and its `gameport game set <id> engine=default` command), and both commands print the list. doctor checks the bottle's engine too, and keeping an engine change onto a GPTK engine clears the recipe's provisional mark. In Tier B both copies of the example game moved to the GPTK engine with one recorded change each (`gptk use <gptk-id> --game <id>`), kept once their main menus were confirmed (D-03).

### D-38 State root and launcher folder
- **Decision:** all tool state lives under one root, by default `~/Library/Application Support/gameport`. `setup --root DIR` creates DIR and puts a symlink to it at the default path, so skills and launchers need no environment variable and no shell-profile change; `--root` and `GAMEPORT_ROOT` override it for tests. A root that is not on a local APFS or HFS+ volume, sits inside `~/Desktop`, `~/Documents`, `~/Library/Mobile Documents` or the repo, or contains a newline, `"` or `\` is refused (45). Launchers go to `~/Applications/Gameport/` and are recorded in the manifest.
- **Alternatives:** `--root` or an environment variable alone (the reliability and minimal drafts), which launchers and skills would then need too.
- **Reason:** the brief asks for one configurable root and forbids shell-profile changes without opt-in; spaces are allowed because the default path has one, as does CrossOver's bottle path (rt-28).
- **Evidence:** DESIGN.md §0.4, §4.1-§4.3, O1, rt-28.
- **Status:** Decided. A bottle under a root with a space (A7) works: every Tier B run on 2026-11-19 used the default root, whose path holds a space; the self-tests passed there (`.evidence/tierb/12-verify-hw/`), and the example game reached its main menu from bottles under it, whose isolation every launch checks (`.evidence/tierb/13-game-d3dmetal/`). Whether `~/Applications/Gameport/` suits the user is open (DESIGN.md §16.2 Q12).
- **Amended after the stage 3 review (SEC-02):** the root check took an existing folder without `layout.json` as gameport's whenever its top-level names matched the layout, and uninstall then deleted those folders whole, with the user's files in them. Now such a folder is accepted only when it holds nothing but what gameport leaves in a root: empty layout folders, Finder's `.DS_Store`, an interrupted first setup's lock and journal files, and what an uninstall that kept bottles leaves (its README, `bottles/<id>` with `bottle.json`, the `games/<id>` records, `cache/downloads`, `crossover-bottles`). Anything else, or a folder that cannot be read, is refused with 45, and the refusal names the files to move out.

### D-39 Uninstall keeps bottles
- **Decision:** `gameport uninstall` removes what the manifest records as owned (runtimes, GPTK copies, engines, helpers, caches, logs, state, unchanged launchers, recorded D3DMetal cache entries) and keeps bottles unless `--delete-games` is confirmed per bottle. It never touches Homebrew itself, the CLT, Rosetta, CrossOver, Whisky bottles, Steam libraries, other Wine prefixes, the GPTK image or source game folders; Homebrew formulae it installed go only with `--remove-brew-formulae`. `--dry-run` prints the plan and changes nothing.
- **Alternatives:** removing everything under the root, bottles included.
- **Reason:** bottles hold saved games: saves land inside the prefix ([S-dxvk], [S-iso]).
- **Evidence:** DESIGN.md §4.5, [S-dxvk], [S-iso].
- **Status:** Decided. Tier B has run only the dry run so far, which exited 0 and changed nothing (`.evidence/tierb/09-uninstall-dry-run/`); the uninstall-and-reinstall run (R-VER-10) is still to come. How a skill gives the confirmation follows SPEC.md R-SAFE-08, pending the main session's confirmation noted in D-13.
- **Amended after the stage 3 review (SEC-02, CR-06):** in the root's `bin/`, `cache/` and `games/` only gameport's own entries go: `bin/gameport`; the downloads, GStreamer registries, launcher binary, licence texts and toolchain; and the `games/<id>` records, a valid id holding `recipe.json` or `local.json`. Each folder goes once it is empty. Anything else stays and is listed as not gameport's, the plan names every game record it removes or keeps, the README it leaves is never written over a README.txt of the user's, and `layout.json` goes last, so a run that leaves something still finds its root. **Amended after the final review (COR-02):** uninstall and the root rule share one classification: a folder in `bottles/` without `bottle.json` is not a bottle: it is not gameport's, so it stays and is listed as such; while anything that is not gameport's stays, `layout.json` stays too, so the root stays gameport's and `./setup`, `uninstall --delete-games` and every other command still run there; the README says gameport leaves those files alone. Uninstall also takes off the pin setup put on winetricks (D-42) and removes ./setup's stage-0 note (D-45).

### D-40 Graphics DLLs a binary names count as sources
- **Decision:** besides imports and delay imports, inspection scans the initialized, non-executable sections of the main executable and of the DLLs it imports from its own folder for the graphics DLL names of `data/markers.json` (ASCII, and UTF-16LE), at most 64 MiB per file. Each name the file does not import is a source with `how: named`. The backend counts a named Direct3D 11 or 12 only when no import already settles the generation (no Direct3D 9-or-older and no modern Direct3D import), and says so in its reason.
- **Alternatives:** an engine rule ("Unity means D3D11"), which is engine-specific and guesses from the engine's default; parsing the player's own graphics-API settings, which differ per engine and version.
- **Reason:** a player that loads its renderer by name has no import to find. Under the import rule alone the demo went to wined3d, even with GPTK imported (build-103). A name found in error costs little: the GPTK engine and DXVK leave Wine's OpenGL and Direct3D 9 in place, so the game's other APIs still run. A missed name loses D3DMetal.
- **Evidence:** build-103, unity-59, DESIGN.md §8.3 (amended).
- **Status:** Decided. Unit tests cover ASCII and UTF-16 names, names in code sections, partial names and a Direct3D 9 import; the demo's real inspection is build-103.

## Decisions after the stage 3 review and Tier B (2026-11-19)

### D-41 An undo that restores a snapshot asks for the typed id
- **Decision:** `game undo <id>` of a change whose undo puts a snapshot back needs the game's id (its bottle's id) typed at a terminal, or `--confirm <id>`; without either it stops with NEEDS_CONFIRMATION (20) and changes nothing. Such changes are a `game deps` install, an engine switch to another runtime (`runtime use <runtime> --game <id>`, or `game set <id> engine=...`), and a `game restore`. The question says that saved games and other progress since the change roll back, and names the snapshot that keeps the bottle as it is now. That `<UTC>-pre-undo` snapshot is reported as `kept_as` and in the undone verdict, and `game restore <id> <kept_as>` brings it back. Pre-undo and pre-restore snapshots are never pruned and do not count towards the newest 3. Undoing a setting, a file fix or a switch that keeps the runtime asks nothing, and `game restore` itself asks nothing.
- **Alternatives:** dropping `game undo *` from the skills' allowed-tools; carrying the current `drive_c/users` tree into the restored prefix, which keeps the saves but mixes two states of the bottle; asking before every undo; leaving the pre-undo snapshot to pruning, which deleted it after three more snapshot-taking changes.
- **Reason:** saves live inside the prefix (spike-62, spike-165), so putting a snapshot back takes them back as surely as deleting the bottle, which R-SAFE-08 already guards with the typed id. The skills pre-approve `game undo *`, so the CLI's confirmation is the guard (D-12), and the ask rule `Bash(*--confirm*)` makes Claude Code show the confirming command to the user (build-97). Keeping the replaced prefix for good makes the undo itself reversible.
- **Evidence:** spike-62, spike-165, build-97, SEC-03; `tests/unit/test_changes.py`, `test_deps_undo.py`, `test_snapshots.py`.
- **Status:** Decided; Tier A only, not yet run on the target Mac. `runtime rollback --game` and `gptk rollback --game` take no `--confirm`: when the rollback undoes the newest change and so restores its snapshot, they ask the same question at a terminal, and without one they stop with 20 naming `gameport game undo <id> --confirm <id>`, which runs the same undo.

### D-42 setup pins the winetricks it installs, and uninstall takes the pin off
- **Decision:** setup's brew-tools step installs winetricks from homebrew/core, runs `brew pin winetricks` and records `"pinned": true` in the formula's manifest entry; the step counts as done only while that pin is on, so a rerun puts it back. A winetricks that was installed before setup is adopted (`preexisting`) and never pinned. Uninstall takes gameport's own pin off whether it keeps the formula or removes it with `--remove-brew-formulae`, and in that case before the `brew uses` check, so a formula that another one still needs is unpinned too. A pin that will not come off is left (95) with the `brew unpin` command. A pin on an adopted formula is the user's and is never touched.
- **Alternatives:** no pin, only the recorded version and doctor's drift report (the original D-16 and SPEC.md R-BOOT-14); `brew version-install`, which installs an older formula version in one step (plat-09).
- **Reason:** the brief asks for pinned versions. gameport's own `brew install` does not upgrade an outdated formula (`HOMEBREW_NO_INSTALL_UPGRADE`, plat-54), but the user's own `brew upgrade` would move winetricks on; a pin stops that (plat-09, build-125). A pinned formula is also refused by `brew uninstall` without `--force` (build-125), so the pin must not outlive gameport: uninstall takes it off even when the formula stays.
- **Evidence:** plat-09, plat-54, build-125, CR-06; `tests/unit/test_brew.py`, `test_uninstall.py`.
- **Status:** Decided. Tier B's first setup ran this step (`.evidence/tierb/01-setup-first/`); taking the pin off on this Mac waits for the Tier B uninstall run.

### D-43 A second game with the same title gets `<Title> (<id>).app`
- **Decision:** `game launcher <id> create` names the bundle after the game's title. When `<Title>.app` in the launcher folder is another game's gameport launcher (its Info.plist names another `GameportGameId`), the new bundle is `<Title> (<id>).app`. Anything else at the path, an app gameport did not make or a launcher that was changed, still stops with CONFLICT (94), and a conflict says whose launcher is in the way.
- **Alternatives:** stopping with 94, the old behaviour, whose message also called the other game's launcher "not a launcher gameport made"; renaming or replacing the first game's launcher, which gameport never changes once it is made (D-11).
- **Reason:** two games may share a title, as the same game ported twice does (R-VER-08 ports the example game by path and by prompt), and a launcher belongs to one game (`local.gameport.<id>`, SPEC.md R-GAME-14). The id makes the second name unique without touching the first bundle, whose privacy grants a rebuild would reset (plat-39, plat-45).
- **Evidence:** plat-39, plat-45; `.evidence/tierb/15-prompt-game-d3dmetal/`; `tests/unit/test_launcher.py`.
- **Status:** Decided, measured: in Tier B the copy ported by prompt got `<Title> (<id>).app`, and the game reached its main menu from it.

### D-44 `game screenshot` takes the game's largest window at any layer, the topmost among equals
- **Decision:** `game screenshot <id>` reads the on-screen windows of every layer from CoreGraphics' window list (`CGWindowListCopyWindowInfo(1 | 16, 0)`, which needs no grant, build-104), keeps those owned by the game's processes, and captures the largest; among windows of the same size it takes the topmost, the one with the highest layer. `screencapture -x -o -l <number>` then captures only that window (build-105), after the Screen Recording preflight (17 without the grant).
- **Alternatives:** layer-0 windows only, with the window number as the tie-break (the command's first version); capturing the whole screen, which would show whatever else is on it.
- **Reason:** on this Mac the example game's window moved from layer 0 to layer 26, above the menu bar, once the player clicked into it, and after the game captured the display its content window sat at layer 2147483629, one above a black window of the same process and size at 2147483628 (`CGShieldingWindowLevel()`). The layer-0 filter missed the game, and the number tie-break then picked the black window, which gave an all-black picture (build-107).
- **Evidence:** build-104, build-105, build-107; `tests/unit/test_screenshot.py`.
- **Status:** Decided, measured: the retaken pictures show the main menu, by path and by prompt, both taken from layer 2147483629 (`.evidence/tierb/13-game-d3dmetal/`, `.evidence/tierb/15-prompt-game-d3dmetal/`). The game has to be on screen: in Tier B some attempts stopped with 93 ("no window of … is on screen"), and build-107 found the on-screen list without the game's window while the terminal was in front.

### D-45 ./setup's stage-0 note, outside the root and not in the manifest
- **Decision:** besides passing `GAMEPORT_STAGE0_INSTALLED` to stage 1, ./setup appends each thing it installs (`clt`, `rosetta:prompt` or `rosetta:flag`, `homebrew`) to `~/Library/Caches/gameport-stage0-installed`. Stage 1 reads the note with the variable, records what it says (the manifest entries with `installed_by_gameport`, and Rosetta's licence acceptance in `state/licenses.json`) and then deletes it; until then `setup --check` reports stage0 as pending. A note that cannot be written only warns. Uninstall lists the note in its plan and removes it. It is the one file outside the root that the manifest does not record, apart from the default-root link that `setup --root DIR` leaves (D-38); the launchers and D3DMetal's cache folders outside the root are recorded (D-36, D-38).
- **Alternatives:** the variable alone, which lost the record whenever a run stopped before stage 1's stage0 step (a failed Homebrew download after Rosetta, an unsuitable root, Ctrl-C); the root, which stage 1 has not yet made or checked when stage 0 runs; the checkout's git-ignored `build/`, which the review proposed.
- **Reason:** Rosetta's `--agree-to-license` accepts Apple's licence without any prompt of its own (plat-17), so gameport's record of when and how the user accepted it is the only one, and it has to survive a run that stops between stage 0 and stage 1. The root cannot hold it, since that stop may be the root's own refusal (45). A file in the home folder serves whichever checkout runs stage 1 next (inference: a note in `build/` would stay with one checkout and go with it).
- **Evidence:** plat-17, LIC-05; `tests/stage0/run.sh`, `tests/unit/test_setup_steps_kept.py`, `test_uninstall.py`.
- **Status:** Decided; Tier A only, since the root steps cannot run on this Mac (SPEC.md §6.3). The note belongs to the user account, not to a root: with two roots, the stage 1 that runs first records it.

### D-46 Recipes allow Windows switches but still refuse personal paths
- **Decision:** the recipe privacy rule (DESIGN.md §10.1) reads a one-part `/word` as a Windows switch, so it is not refused. It still refuses a unix path of two or more parts; a `~` that starts a word with `/` or the end of the text right after it (`~/Games`, or the last character of `Game ~`); `$HOME` or `${HOME}` at the start of a word; a switch that holds `~` or `$HOME`; and anything under `/Users`, `/home`, `/private`, `/Volumes` or `/var/folders`, also with backslashes after it (`/Users\<name>`). A word starts the text or follows a space, a quote, `=`, `(`, `,` or `;`. Any other `~` passes, such as one between words (`Game ~ Edition`). Drive paths keep their own rule: `C:\Games\<Folder>`, and only the Windows users crossover and Public.
- **Alternatives:** the old rule, which read every word that starts with `/` as a unix path; a separate rule for `launch.args` that refuses only absolute macOS paths.
- **Reason:** a GOG primary play task's arguments become `launch.args` (compat-34), and Windows programs take `/word` switches, such as Inno Setup's `/SP-` (rel-01) or msiexec's `/i` (rel-04); a switch with a drive path in it, such as Inno Setup's `/DIR="x:\dirname"`, is still refused by the drive rule. Under the old rule such a port failed its last step with 97 after the copy, and so did a title with " ~ ". The first version of the change let `/Users\<name>\Games` and a switch that holds `$HOME` through, so a home folder now counts with either slash, and a switch that holds `~` or `$HOME` counts as a path.
- **Evidence:** compat-34, rel-01, rel-04, CR-01; `tests/unit/test_recipe.py`, `test_port_cmd.py`.
- **Status:** Decided (Tier A).

### D-47 A change while a launcher-started game runs is 92, not 91
- **Decision:** when a change command's exclusive bottle lock is refused, gameport tries a shared one. If it can have it, only launches hold the bottle (build-120): with the bottle's wineserver up, the change is BOTTLE_BUSY (92) with `gameport game stop <id>`, as for a game started without its launcher; with it down (while the launcher's alert is open, for example) it stays LOCKED (91), now naming the launch. A conflict with another change command stays 91.
- **Alternatives:** probing the wineserver before taking the exclusive lock in every change command, the review's other option; 92 for every conflict.
- **Reason:** `game launch --from-launcher` holds the shared lock until the game and its wineserver exit, so every change (`game set`, `unset`, `undo`, `confirm`, `snapshot`, `restore`, `deps add`, `fix apply` and `revert`, the engine switches) failed with 91, whose evidence named the last exclusive holder, a command that had already finished. 92 gives the step that helps; `game stop` would end another change halfway, so a conflict between changes stays 91.
- **Evidence:** build-120, stores-27 (the `wineserver -k0` probe behind 92), CR-05; `tests/unit/test_bottle.py`.
- **Status:** Decided (Tier A).

## Spike steps behind the statuses

State as recorded in `docs/research/spike-notes.md` on 2026-11-18, and after the Tier B runs on 2026-11-19 (`.evidence/tierb/`).

| Step (DESIGN.md §15) | What it settles | State | Evidence |
|---|---|---|---|
| A1 | the isolated bottle (D-09) | done as part of run iso1, on the GPTK engine rather than the plain runtime: links, `dosdevices` and `~/.cache` checked; the `windata` and wider home-folder checks are not recorded | [S-iso] |
| A2 | F2 renderers in an isolated bottle (D-04, D-37) | pending | none yet |
| A4 | msync A/B on the plain runtime (D-15) | pending | none yet |
| A5 | the launcher (D-11) | partly done: in Tier B the example game reached its main menu from its launchers; the missing-or-moved alert's cases are a Tier A test with the alert call hooked (build-150); the alert on screen and privacy-prompt attribution are not recorded | [S-A5], `.evidence/tierb/15-prompt-game-d3dmetal/` |
| A6 | warm-up per engine or per runtime; the read-only engine (D-08, D-30) | pending | none yet |
| A7 | a root path with a space (D-38) | done in Tier B: every run used the default root, whose path holds a space | `.evidence/tierb/12-verify-hw/`, `.evidence/tierb/13-game-d3dmetal/` |
| A9 | Steam on the plain runtime with DESIGN.md §12's scoping (D-35) | pending | none yet |
| A10, B12 | F1's export gates and its test programs on D3DMetal (D-04) | pending | none yet |
| A11 | the bytes a Finder drag and a paste deliver (D-21) | pending; needs the user | none yet |
| A12 | winetricks on this runtime (D-16) | pending; winetricks is installed since Tier B's setup | none yet |
| A13 | stage 0's guards without touching the CLT (D-07) | pending | none yet |
| B1 | the licence read before mounting (D-33) | done by the judge | judge-13 |
| B2 | whether `diskutil image attach` prompts (D-33) | pending | none yet |
| B3, B4 | the design's import order and engine checks (D-08, D-32) | pending; the Read Me assembly is measured | [S-B] |
| B5 | the D3D11 and D3D12 proof in an isolated bottle without `z:` (D-09, D-31) | done, apart from the negative control, which ran only in spike A's ordinary prefix [S-smoke] | [S-iso] |
| B6 | the main menu on screen; the source folder unchanged (D-02, D-03, D-34) | done in Tier B: by path and by prompt, each copy reached its main menu on D3DMetal from its launcher, with screenshots and the user's confirmation, quit on WM_CLOSE, and the source folder still matches its preflight checksum list | [S-game], [S-iso], `.evidence/tierb/13-game-d3dmetal/`, `.evidence/tierb/15-prompt-game-d3dmetal/` |
| B8 | msync and the libd3dshared variable on D3DMetal (D-15) | pending | none yet |
| B10 | settings take effect; AVX A/B (D-15) | pending | none yet |
| B11 | D3DMetal shader-cache naming (D-36) | done | [S-iso] |
| B13 | Steam with GPTK deployed (D-23, D-35) | done for the CLI's route: in Tier B `gameport store steam install` reached the sign-in window (exit 18) with only `nvapi64` off for `steamwebhelper.exe`; DESIGN.md §12's fuller scoping and the window's content are not recorded | [S-steam], O5, `.evidence/tierb/14-steam/` |

## Open points

- **For the user:** run the ten-minute Tier C script in `docs/ACCEPTANCE.md`; say whether the CrossOver backend must ship in v1 (D-20, DESIGN.md §16.2 Q9); confirm `~/Applications/Gameport/` for launchers (D-38, Q12); decide how the README describes the project's purpose against the GPTK licence scope (DESIGN.md §16.1 risk 5, §16.2 Q2); spend two minutes on A11.
- **For the main session:** whether SPEC.md R-SAFE-08's reading stands for how a skill supplies the CLI's confirmation for destructive commands without a TTY (D-13, D-39); whether the Steam bottle keeps DESIGN.md §12's full scoping or only the measured `nvapi64` override (D-35); the Tier B uninstall-and-reinstall run (R-VER-10, D-39).
