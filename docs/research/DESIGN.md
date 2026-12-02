# bottlesmith: the chosen design

> **Main-session reconciliation (2026-11-18, after the judge). Read this first; it overrides the text below.**
> - **O1 Name: the project keeps `gameport`** (D1 overturned). The user's rule was to rename only on a collision with an
>   existing command or formula, and devtools-32 shows none (no Homebrew formula or cask, no PyPI/crates/RubyGems package,
>   no macOS command or man page; the npm package has no bin). Read every `bottlesmith` below as `gameport`: command
>   `gameport`, package `src/gameport/`, `src/gameport_main.py`, env `GAMEPORT_ROOT`/`GAMEPORT_PYTHON`/`GAMEPORT_TEST*`,
>   root `~/Library/Application Support/gameport`, launchers `~/Applications/Gameport/`, schemas `gameport.manifest/1` and
>   `gameport.recipe/1`, bundle ids `local.gameport.<id>`, plist keys `GameportGameId`/`GameportTool`. Skills: `gameport`
>   (the main porting skill), `gameport-setup`, `gameport-troubleshoot`, `gameport-tune`, `gameport-update`.
> - **O2 Licences (D10 changed):** the CLI still accepts a licence only at a TTY prompt or through an explicit flag. A skill
>   may pass a licence flag only after the user explicitly accepts in that session through AskUserQuestion, having been
>   shown the licence scope and the path of the full text; a timeout or an unclear answer is never acceptance. No deny
>   rules on licence flags (the user explicitly authorized flag acceptance for test runs; the requirement is "prompt or flag").
> - **O3 Skill invocation (D13 changed):** `gameport`, `gameport-troubleshoot` and `gameport-tune` are model-invocable
>   (non-destructive, every change reversible and asked first). `gameport-setup` and `gameport-update` are user-only
>   (`disable-model-invocation: true`) because they can run destructive operations (uninstall, removing old versions)
>   when the user asks, with the CLI's confirmations.
> - **O4 `.claude/settings.json`:** deny rules only for `Bash(*sudo *)`, `Bash(*sudo)`, `Bash(*xattr *)` and
>   `Bash(*spctl *)`. No deny rules on uninstall/delete/remove or licence flags: the CLI's confirmations are the guard, and
>   such rules would block the user-requested Tier B uninstall test. Amended after the wave B review: ask rules (not deny)
>   on the licence flags and destructive confirmations, and on `./setup` in the spellings D-18 lists, so Claude Code
>   always shows the user the exact command (D-18, SPEC R-SKILL-13).
> - **O5 Steam (resolves the judge's Steam risk):** on the 4.8.3 + 4.0b3 engine with `nvapi64` disabled for
>   `steamwebhelper.exe`, `SteamSetup.exe /S` installed in 3 s; the client self-updated, the first `steam.exe` exited 42 and
>   relaunched, and a visible window "Sign in to Steam" (class `SDL_app`, image `steamwebhelper.exe`) appeared about 5 min
>   after the first launch; `steam.exe -shutdown` stopped it in 3 s. See docs/research/spike-notes.md.

Judged design, 2026-11-18. It merges three independent drafts (`design-drafts/reliability.md`, `minimal.md`,
`experience.md`) into one design for the project the brief calls "gameport". The project wraps Apple's Game
Porting Toolkit (GPTK) evaluation environment, Wine plus Apple's D3DMetal, so a Mac user can (1) set up a Mac
with one command and (2) use a Claude Code skill that takes an unmodified retail Windows game they own from a
local path to a Finder launcher.

**Inputs.**
- The nine verified topic files in `docs/research/topics/`, cited by fact ID (`rt-`, `gptk-`, `plat-`,
  `devtools-`, `claudecode-`, `compat-`, `perf-`, `stores-`, `unity-`). "rec N" cites a topic's recommendation N.
- `docs/research/spike-notes.md`, cited as [spike].
- The three drafts. Their own lookups (`rel-NN`, `min-NN`, `exp-NN`) are not in the topic files. This design
  uses one only where the judge re-checked it today or where it decides nothing. Appendix B lists each one.
- The judge's own checks today, cited as `judge-NN` (Appendix A).

**Conventions.**
- No refuted row (perf-r01, perf-r02, unity-x01) is cited as support; the verified rows that replace them are
  cited instead. Unverified rows appear only as labelled assumptions, and "inference" marks reasoning that no
  source states.
- **`SPIKE:`** marks every point the on-hardware spike (§15) must confirm or overturn. Each such point names
  the spike step that decides it.
- `<root>` is the state root and `<repo>` is the checkout. `~` stands for the user's home folder.

---

## 0. Decisions on one page

### 0.1 Decision table

| # | Decision | Choice | Main evidence |
|---|---|---|---|
| D1 | Tool name | **`bottlesmith`** (command, repo, skill prefix). The brief keeps "gameport" unless the devtools topic found a collision, and it found one: an active GPL-3.0 project called GamePort, also about Steam games, plus the GitHub user `gameport` and the Linux joystick subsystem. "bottlesmith" was clear in every registry and on GitHub today. Renaming is cheap now: nothing is committed (§0.5) | devtools-32 to devtools-35, devtools rec 1, judge-04 |
| D2 | Primary runtime | frankea/winecx-gptk `runtime-v4.8.3` `Libraries.tar.gz`: Wine 11.19 with CrossOver 26.3's patches, 479,015,992 B, sha256 `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`. It is fetched with curl and the user's unmodified GPTK 4 is laid over it | rt-13, rt-14, rt-43, gptk-46, judge-01 |
| D3 | Verdict on the criteria | **No candidate meets every criterion with evidence today.** The primary meets C1, C2, C3, C5 and C6, and the test-program half of C4. The example game's main menu has not been seen yet. **SPIKE: B6** closes that | §1.3 |
| D4 | Fallbacks | **F1** (D3DMetal-capable, not the default until it passes the spike): dappermint/winecx-gptk `runtime-v4.8.1`, the same winecx `9f3f644` source, as one extra pin row. **F2** (degraded, automatic when no GPTK is imported): the same runtime's bundled DXVK 1.10.3 for D3D10/11 and Wine's vkd3d for D3D12. **F3** (later phase, owners only): stock CrossOver 26.3 with its own D3DMetal 3.0, never modified | rt-18, judge-02, [spike], rt-27, rt-29 |
| D5 | Language | Stage 0 (`./setup`, `bin/bottlesmith`) in **POSIX sh** using base-OS tools only, linted with `shellcheck -s sh` and run under `/bin/sh` and `/bin/dash`. Everything else is a **Python 3.9 standard-library CLI**, run on the Command Line Tools' python3 with `-I -B` | §2, judge-05, judge-14 |
| D6 | Homebrew | **On by default**, because the brief lists it in the bootstrap. An existing install is adopted; otherwise the vetted, notarized `Homebrew.pkg` 7.0.14 is installed. homebrew/core only, no third-party taps. `--no-homebrew` opts out | plat-12, plat-44, judge-03 |
| D7 | Command Line Tools | Apple's `xcode-select --install` dialog, so the user accepts Apple's licence in Apple's own panel. The headless marker route is not used: it is unverified on 27.3 and skips that panel | plat-14, plat-15 |
| D8 | Engines | One read-only tree per runtime. One "engine" per (runtime, GPTK build): an APFS clone of the runtime with Apple's `redist/lib` overlaid byte-for-byte, as Apple's Read Me describes | rt rec 4, gptk-16, rt-26, [spike] |
| D9 | Isolation | Each bottle gets a clean environment and `XDG_*` folders inside the bottle. Its `user-dirs.dirs` points every shell folder into the bottle. `z:` is removed and winemenubuilder disabled, and an invariant check requires every symlink in the prefix to resolve inside the bottle. **SPIKE: A1, B5, B6** | judge-06, judge-07, plat-36, unity-35 |
| D10 | Licences | Licences (GPTK, Rosetta, installer EULAs) are accepted only by the user: at a prompt in Terminal, or with a flag the user types. Claude never passes a licence flag. `.claude/settings.json` deny rules back that up | gptk rec 2, plat-32, claudecode-07, claudecode-20 |
| D11 | Launcher | A small C stub compiled once at setup with the CLT's clang and copied into every `.app`. It reads two Info.plist keys, spawns `bottlesmith game launch <id>`, and waits. The bundle is ad-hoc signed once and never modified. **SPIKE: A5** | plat-39, plat-45, judge-15 |
| D12 | Safety boundary | The CLI, not the skills. One host seam (`host.py`) is the only code that spawns processes or writes files. Its write guard allows only the root, the launcher folder and manifest-recorded external caches | claudecode-17, claudecode-20 |
| D13 | Skills | Five project skills: `bottlesmith-port`, `-setup`, `-troubleshoot`, `-tune` and `-update`. Port, setup and update are user-only. Each calls the CLI through `${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith` | claudecode-15, claudecode-18, claudecode-44 |
| D14 | Exit codes | One table in `data/exit-codes.json`. Ranges: 10-26 hands-on steps, 30-39 path and input, 40-46 host, 50-57 download and trust, 80-89 operations, 90-97 state, 100-102 store route, 130/143 signals. The sysexits range 64-78 is unused | §5.3, rel-12 |
| D15 | Defaults set from measurement | `sync` is none, `cpu.advertise_avx` is unset and `CX_APPLEGPTK_LIBD3DSHARED_PATH` is unset. Each matches what spike B ran with. **SPIKE: A4, B8, B10** may flip them | judge-17, perf-07, rt-43 |
| D16 | Windows dependencies | A short allowlist of winetricks verbs (homebrew/core). The game's own bundled VC++ installer is preferred. DirectX setup, `mf` and mf-install are never used | compat-37, unity rec 6, stores rec 2 |
| D17 | Installers | The installer's own window runs by default, so the user sees the vendor's licence. Silent mode needs an EULA acceptance the user gives | min-12, rel-01, rel-03, exp-08 |

### 0.2 How the drafts scored

Scores run from 1 (weak) to 5 (strong). Each one was checked against the topic files and the judge's re-checks.

| Axis | reliability | minimal | experience |
|---|---|---|---|
| Correctness against verified facts | 4: the runtime table holds. Its spike paths for the assembled runtime are wrong (`…/Libraries/Wine`, judge-16), and its isolation misses `Desktop/My Mac Desktop` (judge-07) | 4: correct facts. It misses the same Desktop link, and its exit code 64 sits inside the sysexits range | 4: correct facts, with exp-05/06/11 confirmed by the judge. It names a `diskutil image detach` verb that does not exist (judge-10) and uses the undocumented `=d` override form |
| Coverage of deliverables and unhappy paths | **5**: every failure class has a code, plus journaled and resumable steps and the full required failure-test list | 3: Homebrew is opt-in and winetricks dropped, against the brief's bootstrap and dependency deliverables | 4: strong port flow and Steam state machine; a thinner failure-test list |
| Simplicity | 3: a large table, a CLI copy inside the root, extra `bottle`/`path`/`recipe` nouns | **5**: one host seam, pins as data, the gates checked at pin time | 4 |
| Safety | 4: a strong delete guard. The skill may pass the GPTK licence flag, and installers run silent by default | **5**: a write guard, Claude never passes licence flags, deny rules | 4: the best shell-folder isolation; the skill may pass the licence flag |
| Licence cleanliness | 5 | 5 | 5 |
| Testability | **5**: a runner seam, test names as the contract, stage-0 tests under three shells | 4 | 4 |

**Base: the reliability draft.** It has the widest coverage of deliverables and unhappy paths, which is what
an unattended, multi-step installer most needs. **Grafts:**
- From minimal: the single host seam and write guard; `data/pins.json` and `data/gptk-builds.json` as one-row
  bumps; checking the runtime gates at pin time; dappermint 4.8.1 as a D3DMetal fallback pin; "Claude never
  passes licence flags", with deny rules; the generated `<root>/bin/bottlesmith` pointer instead of a second
  copy of the CLI.
- From experience: the `user-dirs.dirs` shell-folder redirect and the "every symlink resolves inside the
  bottle" invariant; the installer's own window as the default; the Steam detector that follows the bottle,
  not the first PID; the custom-root symlink; main-exe ranking as data; the `choices` list in error JSON;
  launcher alert buttons; the word "engine".

### 0.3 Fact-check of the drafts: what was discarded

| Draft claim | Problem | Evidence | Outcome |
|---|---|---|---|
| reliability §15: `RG=.spike/rt/winecx-4.8.3+gptk-4.0b3/Libraries/Wine` | The assembled spike runtime has no `Libraries/` level | judge-16 | Spike paths rewritten (§15) |
| reliability §7.2 and minimal §7.2: replace the five shell-folder symlinks with folders | This runtime also makes `Desktop` a real folder that holds `My Mac Desktop -> ~/Desktop` (CrossOver Hack 12791) | judge-06, judge-07 | Replaced by the `user-dirs.dirs` redirect plus a generic link check |
| experience §6.3 and §15 B1: detach with `diskutil image detach` | `diskutil image` has attach, info, create, resize and chpass only | judge-10, min-09, rel-10 | `diskutil eject <mountpoint>`, with `hdiutil detach` as fallback |
| experience §7.3: `WINEDLLOVERRIDES=winemenubuilder.exe=d` | Works per the parser, but the documented way to disable a DLL is an empty string | rel-06, perf-21 | `winemenubuilder.exe=` (empty) |
| minimal D5 and D6: Homebrew opt-in, no winetricks | The brief lists Homebrew in the bootstrap and asks for common Windows dependencies. CrossOver's tie, winetricks and Lutris all install Core Fonts in the store bottle | stores rec 2, stores-41 to stores-43 | Homebrew on by default; a winetricks allowlist |
| experience §1: dappermint 4.8.1 is "an independent build" | It is a separate build of the same winecx commit by the upstream harness, so it shares the maintainer chain | judge-02, rt-18, rt-51 | Kept as F1, described as a build-level fallback only |
| experience: `cpu.advertise_avx` and `sync` on by default | Neither has a measurement on this Mac. Apple's Read Me default for AVX is off, and spike B ran with msync unset | perf-07, gptk-36, judge-17 | Measured defaults, flipped only by the spike (D15) |
| reliability §13 and experience §13: the skill passes the GPTK licence flag after AskUserQuestion | Weaker than a human-only acceptance: nothing stops a model from adding the flag | claudecode-17, claudecode-20 | D10 |
| reliability §7.5: installers run silent by default | Silent switches skip the vendor's licence page | rel-01, min-12 | D17 |
| All three drafts: keep the name "gameport" | The brief's rule says rename on a collision, and the collision is confirmed | devtools-33, judge-04 | D1 |

No draft argument rested on a refuted row. The runtime scores in §1.2 were re-derived from the topic facts.
Where a draft scored a cell differently, the cell's text says why.

### 0.4 Conflicts resolved

| Topic | reliability | minimal | experience | Decision and reason |
|---|---|---|---|---|
| Stage-0 shell | POSIX sh | bash 3.2 | bash 3.2 | **POSIX sh.** ShellCheck has no bash-3.2 mode (devtools-37). Its `-s sh` mode does flag brace expansion, `[[ ]]`, arrays, `pipefail`, `local` and bash-only variables such as `EPOCHSECONDS` (judge-05), so portability becomes machine-checked. `/bin/dash` is on the base OS (judge-14) |
| CLT install | headless marker, then dialog | dialog only | headless marker, then dialog | **Dialog only** (D7). plat-15 is unverified on 27.3, and the dialog shows Apple's licence panel (plat-14) |
| Homebrew | adopt or install | opt-in | default on | **Default on** (D6) |
| Fallback runtime | same runtime without GPTK; dappermint on a watch list | dappermint pin row | dappermint slot plus renderers | **F1 dappermint pin row (non-default) + F2 renderers** (D4) |
| Shell folders | replace links with folders | replace links with folders | `user-dirs.dirs` into the bottle | **user-dirs.dirs** (D9, judge-06) |
| `z:` drive | kept by default; strict mode after the spike | removed | removed | **Removed by default. SPIKE: B5, B6.** If D3DMetal or the game needs it, fall back to `z:` pointing at a bottle-local `exchange/` folder |
| Launcher | C stub that `exec`s the CLI | bash script, C stub as fallback | osacompile applet that quits early | **C stub that spawns and waits** (D11). The bundle's own code stays the responsible process (inference; **SPIKE: A5**). The osacompile applet (exp-04) is the documented fallback |
| CLI location for launchers | copy into `<root>/app/<ver>` | generated pointer script | symlink `<root>/tool` | **Generated pointer** `<root>/bin/bottlesmith`: one code copy, no version skew; `./setup` rewrites it after a move |
| Custom root | `--root`, `GAMEPORT_ROOT` | `--root`, env | symlink at the default path | **`setup --root DIR` puts a symlink at the default path**, so skills and launchers need no environment variable. `--root` and `BOTTLESMITH_ROOT` still win for tests |
| Engine naming | flavour | tree | engine | **engine** |
| Licence acceptance via Claude | allowed after AskUserQuestion | never | allowed after AskUserQuestion | **Never** (D10) |
| Installer default | silent | silent with EULA flag | own UI | **Own UI; silent only with a user-given EULA acceptance** (D17) |
| No-image setup result | exit 13 | exit 0 with a warning | exit 0 with a warning | **Exit 13** (a pending hands-on step), exit 0 with `--no-gptk`. The GPTK libraries are part of the bootstrap deliverable, so their absence is not success |
| After a later GPTK import | user switches one game | user switches per bottle | games switch automatically | **No silent switch.** `gptk import` lists games on fallback backends, and each one moves with one recorded, reversible change |
| Exit-code layout | 10-24 / 30-38 / 40-45 / 50-57 / 80-102 | 10-64 | 10-62 | **The reliability layout**, extended (§5.3) |
| DXMT backend | available | deferred | available | **Available only when named explicitly** (`backend=dxmt`), never chosen by `auto`. It mishandles Unity video (unity-18, unity-47) and Steam's webhelper (stores-18) |
| Skill CLI path | `bin/gameport` relative to the cwd | `${CLAUDE_SKILL_DIR}/../../../bin/gameport` | per-skill wrapper script | **`${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith`** (claudecode rec 3): no extra files, and it works under `--add-dir` |

### 0.5 Input discrepancies

- **GPTK image.** The brief says the user's GPTK image is not downloaded yet. `docs/PROGRESS.md` says the 4.0 beta 3
  image is in `~/Downloads` and that the user allowed licence acceptance for test runs. The spike notes record it
  being inspected and used, and the volume is still attached at `.spike/mnt/gptk-probe` (judge-16). The design
  treats the image as a user-supplied input in both states. Every §15 step that needs it is marked
  `needs image`.
- **sudo.** `docs/PROGRESS.md` says the user's settings deny `sudo`, so §15 contains no sudo step. The root-only
  setup steps (Rosetta, the CLT, Homebrew.pkg) are covered by stubbed Tier A tests and stay a labelled risk
  (§16).
- **Repo state.** `LICENSE` is the Unlicense and `.gitignore` is GitHub's Python template, which ignores `lib/`,
  `build/`, `*.so`, `*.spec` and `*.manifest` (judge-16, min-17, min-19). The scaffold commit replaces both
  (MIT and a project `.gitignore`), and the code lives in `src/`.

---

## 1. Runtime choice

### 1.1 Criteria (the user's, in priority order)

C1 runs unmodified GPTK 4 D3DMetal on macOS 27. C2 installs unattended, apart from steps only the user can do.
C3 is licence-clean. C4 takes the example game to its main menu and renders D3D11 and D3D12 test programs. C5 is
maintained and pinnable. C6 is free. Starting the current Windows Steam client is a plus, not a requirement.

### 1.2 Every candidate

Legend: **PASS** means evidence today, **PART** means partly shown, **UNV** means not verified, and **FAIL** means
evidence against.

| # | Candidate | C1 GPTK 4, unmodified | C2 unattended | C3 licence-clean | C4 game menu + D3D11/12 | C5 maintained, pinnable | C6 free | Steam (plus) | Role |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **frankea/winecx-gptk runtime-v4.8.3** (same bytes as frankea/Whisky v4.8.3) | **PASS**: the 4.0b3 overlay is byte-identical; D3D11 at FL 11_1 and D3D12 at FL 12_1 on D3DMetal; vmmap lists D3DMetal.framework (rt-43); ntdll exports the dispatcher and winemac exports `_macdrv_functions` (rt-14, gptk-46) | **PASS**: curl, sha256, tar; no installer, no admin; curl adds no quarantine (rt rec 3, rt-49) | **PASS with notices**: fetched from the upstream release, never re-hosted; holds no Apple files (rt-17). No licence texts in the archive (rt-50) and unlicensed build scripts (rt-17), so no code is copied and the LGPL sources are listed (rt-14, rt-31) | **PART**: both test programs pass (rt-43). The game renders on D3DMetal ("Renderer: AMD Compatibility Mode", perf-29), both boot videos decode to the end and its window is up at t+75 s (unity-41, unity-42). **The main menu has not been seen** | **PASS with risks**: GitHub digest plus a `.sha256` asset and a byte-identical mirror (rt-13); the CI log prints the hash (rt-15). No attestation (rt-15); the release is not immutable (judge-01); one maintainer chain; inputs from the closed nixpkgs 25.05 channel (rt-16) | PASS | PART: the maintainers report Steam installed, signed in and used (rt-19, stores-22). The P2P assert is fixed only in a beta (stores-23), #403 is open (rt-35), and the main session's spike saw no sign-in window in 2 minutes (judge-17) | **Primary** |
| 2 | dappermint/winecx-gptk runtime-v4.8.1 | UNV: the same winecx `9f3f644` (judge-02), deployment target 26.0 (rt-18) | PASS: same packaging | as #1 | UNV | PART: 15 releases since 2026-08-13 (rt-18); digest plus `.sha256`; not immutable (judge-02) | PASS | UNV | **F1**, after spike A10 and B12 |
| 3 | frankea/Whisky v4.8.4-beta.1 engine | UNV | PASS | as #1 | UNV | PART: a prerelease, "Beta engine. Not installed automatically." (rt-18) | PASS | fixes the P2P assert; Steam networking untested (stores-23) | Watch list (Steam) |
| 4 | frankea/winecx-gptk runtime-v4.6.4 | UNV | PASS | as #1 | UNV | superseded (judge-01) | PASS | Store and popups black without D3DMetal on 4.6.4-beta.1 (stores-22) | None |
| 5 | CrossOver 26.3.0, stock | **FAIL** as shipped: bundles D3DMetal 3.0 (rt-27, gptk-21) | PART: the CLI works without the GUI (rt-28); a licence or trial is a user step | PASS if left unmodified | UNV: H.264 and AAC only through vtdec and atdec (unity-23, unity-56) | PASS: a versioned zip with sha256 (rt-27); Sparkle auto-updates it | **FAIL**: paid, 14-day trial (rt-25) | the CrossTie installs Steam (stores-43); CEF on 26.3 unknown | **F3**, later phase, owners only |
| 6 | CrossOver 26.3 with GPTK 4 swapped into a private copy | UNV: the hooks exist (rt-10) but Apple's recipe drops atidxx64 (rt-47) | PART | **FAIL** risk: edits a sealed, auto-updating app (rt-29) | UNV | PART | **FAIL** | UNV | Not offered |
| 7 | Procyon (patches CrossOver) | UNV | PART | **FAIL**: "will patch your copy of crossover" (rt-29) | UNV | PART | **FAIL** | UNV | Not used |
| 8 | CrossOver Preview, native ARM64 | **FAIL** (inference): D3DMetal 4.0b3 is x86_64 only (rt-41, rt-48) | n/a | n/a | n/a | n/a | **FAIL** | n/a | Not used |
| 9 | Soju engine-v1.10 | UNV: built from CrossOver 26.3 sources; binary not inspected (rt-30) | PART: needs `DYLD_FALLBACK_LIBRARY_PATH` plus Whisky v3.1.1 dylibs (rt-30); `DYLD_*` is stripped through platform binaries (rt rec 5) | PASS (GPL scripts) | likely **FAIL**: "the Apple GPTK engine has no GStreamer support yet" (rt-30), so boot videos would fail (inference, unity-01) | PART: digest only | PASS | uses a separate upstream Wine plus a webhelper wrapper (rt-30) | Watch list |
| 10 | Sikarugir WS12WineSikarugir11.0_1 | UNV: hooks present (rt-32) | PART: no GStreamer, MoltenVK or freetype (rt-32) | **FAIL** risk: its engine source is unpublished (rt-32) | likely FAIL (no GStreamer) | PART | PASS | UNV | Not used |
| 11 | Gcenx game-porting-toolkit 3.0-3 (Wine 7.7) | **FAIL**: 4.0b3 looks up `__wine_unix_call_dispatcher`, which Wine 7.7 lacks (rt-03, rt-38, gptk-18, gptk-19) | PART: a cask, so quarantine spreads to every file (plat-02) | **FAIL**: bundles Apple's D3DMetal 3.0, re-signed ad hoc (rt-04, gptk-17, gptk-51) | FAIL | stale for GPTK 4 (rt-01) | PASS | GPTK's Wine crashes the current Steam (rt-34) | Not used |
| 12 | apple/homebrew-apple game-porting-toolkit 1.1 | **FAIL**: Wine 7.7 (rt-05) | **FAIL**: needs openssl@1.1, which is gone (rt-05) | PASS | FAIL | frozen in 2023 (rt-05) | PASS | FAIL | Not used |
| 13 | Gcenx/winecx (`wine-crossover` cask) | **FAIL**: repo 404; cask deleted 2026-04-16 (rt-07) | n/a | n/a | n/a | FAIL | PASS | n/a | Not used |
| 14 | homebrew/cask wine-stable, wine@devel, wine@staging | **FAIL**: upstream Wine lacks the hooks (rt-10, rt-44) | **FAIL**: disabled, with no bypass (rt-08, plat-04) | PASS | FAIL | FAIL | PASS | UNV | Not used |
| 15 | Gcenx macOS_Wine_builds 11.21, Gcenx-tap casks, Whisky 3.1.1 engine | **FAIL**: no `macdrv_functions`; D3DMetal dies on upstream Wine 11 (rt-10, rt-12, rt-44, rt-45, gptk-20) | PASS as a tarball with sha256 (rt-09) | PASS | DXVK and vkd3d only | PASS | PASS | works with DXVK plus Soju's fixes (rt-34) | Not needed: #1 bundles DXVK and vkd3d |
| 16 | WineHQ macOS pool | **FAIL**: newest packages are 5.0 and 5.7 (rt-08) | PART | PASS | FAIL | FAIL | PASS | FAIL | Not used |
| 17 | Mythic engine | **FAIL**: targets GPTK 3.0.0 (rt-33) | PART | PASS | UNV | **FAIL**: archived, plain-http feed (rt-33) | PASS | UNV | Not used |
| 18 | easyrider `patch_gptk.py` over Wine 7.7 | **FAIL**: rewrites Apple's DLLs and corrupts unrelated code (rt-42) | PART | **FAIL**: §2D forbids modification (gptk-32) | UNV | PART | PASS | UNV | Not used |
| 19 | Self-build from crossover-sources-26.3.0 or winecx `9f3f644` | UNV: which CrossOver change makes D3DMetal's unwinding work is unknown (rt-45) | **FAIL** for users: no top-level macOS build script, a long build (rt-31) | PASS for the LGPL sources; the frankea harness is unlicensed (rt-17) | UNV | PASS: tarball sha256 `ac99c8ca…6872` (rt-31) | PASS | UNV | Documented last resort for maintainers |

Not runtimes: Highball and holt-d3dmetal re-host Apple's D3DMetal (gptk-51), so C3 excludes them as payload
sources.

### 1.3 Verdict

- **No candidate meets every criterion with evidence today.** #1 is the only candidate with evidence for C1, C2,
  C3, C5 and C6. Its C4 lacks one observation: the example game's main menu on screen, which spike B6 captures.
  Its C5 carries three risks: one maintainer chain, a release that is not immutable, and inputs from a closed
  nixpkgs channel.
- **Primary: #1.** The URL is
  `https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz`. The mirror
  `https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz` is byte-identical (rt-13). The
  sha256 is the trust anchor, because the release is mutable (judge-01).
- **F1, D3DMetal fallback: #2.** It is a `pins.json` row with `"default": false`, promoted only after spike A10
  (static gates) and B12 (test programs on D3DMetal) pass. Its sha256 is
  `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7` and its size 458,712,088 B (judge-02). It
  protects against a bad build or a deleted asset, not against the lineage stopping.
- **F2, degraded and free: #1 without GPTK.** DXVK 1.10.3 handles D3D10/11 and Wine's vkd3d handles D3D12. Both
  passed the test programs on this Mac ([spike]). bottlesmith uses it automatically while no GPTK is imported and
  says so in the plan. It is not D3DMetal, so it fails C1 by definition.
- **F3, owners only, later phase: #5**, as an adapter. It calls `wine --bottle` and `cxbottle --create --template
  win10_64` with `CX_BOTTLE_PATH=<root>/crossover-bottles`, and never writes into CrossOver.app (rt-28, rt-46,
  rt rec 6). It brings D3DMetal 3.0, not 4.
- **Watch list:** the unpublished dappermint 4.9 series on Wine 11.21 (rt-18), frankea 4.8.4-beta.1 for Steam
  networking (stores-23), and Soju engine-v1.10 (rt-30). Each needs the same gates before it is pinned (§3.4).
- **What would change the choice:** if B6 fails on #1, run it on F1, then on CrossOver as the control (runtimes
  rec 1). If the lineage stops, a maintainer rebuilds from `crossover-sources-26.3.0` (#19), and F2 keeps
  working meanwhile.

---

## 2. Implementation language and structure

### 2.1 Options compared

| Criterion | (i) POSIX-sh stage 0 + Python 3.9 stdlib CLI | (ii) all shell (bash 3.2) |
|---|---|---|
| Runs on a fresh Mac | **Stage 0:** base-OS tools only. curl, shasum, plutil (which reads JSON: judge-12), ditto, codesign, pkgutil, spctl, xattr, osascript and dash are real binaries (plat-30, plat-44, judge-14).<br>**Python:** `/usr/bin/python3` is an xcode-select shim that opens the CLT installer (plat-13), so stage 0 installs the CLT first. The CLT is needed anyway (clang builds the launcher stub). | Yes, except PE and Mach-O inspection, which needs CLT shims (`otool`, `nm`, `strings`) (plat-44) |
| Parsing (PE, Mach-O, UDIF trailer, plists, JSON) | `struct`, `plistlib`, `json` and `hashlib`. A ~60-line PE reader worked (compat-39), and the UDIF `koly` licence reader works on the user's DMG (judge-13) | `od`/`dd` arithmetic; fragile |
| Rule engine (SteamDB's 401 regexes) | `re`: all 401 compile after three mechanical rewrites (compat-48) | POSIX ERE has no `(?:…)`; every rule needs rewriting |
| Quoting of game paths (spaces, quotes, `$`, Unicode) | argv lists and never `shell=True`; no expansion ever happens | Every expansion quoted by hand; Finder escapes undone by hand |
| Tests with stubbed system commands | `unittest` and `unittest.mock`, both stdlib, behind one host seam | a stub directory on PATH plus a home-made harness |
| Lint and format | ruff 0.17.5 with `target-version = "py39"` (devtools-08, devtools-11). The small shell part passes `shellcheck -s sh`, which flags non-POSIX syntax (judge-05) | ShellCheck has no bash-3.2 mode (devtools-37), and bash 3.2 silently mis-runs some bash-4 code (devtools-46) |
| CI | `/usr/bin/python3` is 3.9.6 on the macos-15, macos-26 and xcode-27 runners (devtools-22, devtools-23, devtools-25) | bash 3.2.57 on every macOS image (devtools-24) |
| Longevity | CLT Python 3.9.6 is past upstream end-of-life (rel-08, min-14). Apple warns bundled runtimes may go (plat-30) | bash 3.2 is frozen but present |

### 2.2 Choice: (i)

The deciding reasons:
1. Path handling is the most common user-facing failure, and only (i) handles it without shell evaluation.
2. Every unhappy path the brief names needs a unit test with stubbed commands. In (i) that is one fake host.
3. Inspection, GPTK checks and the licence reader all parse binary formats, and the standard library already
   does that.
4. The CLT is installed anyway, so (i) adds no hands-on step.

**Stage 0 rules** (`./setup`, `bin/bottlesmith`, `launcher/` helper scripts, `tools/*.sh`):
- **Syntax:** `#!/bin/sh`, `set -eu`, no `pipefail` (judge-05), no bashisms.
- **Checks:** `shellcheck -s sh` (warnings are errors), `/bin/sh -n` and `/bin/dash -n`, and tests run under
  `/bin/sh` (bash 3.2 in POSIX mode) and `/bin/dash`. Shell files are formatted with `shfmt -d -ln posix -i 2`,
  with options as flags only, never mixed with EditorConfig (devtools-40).
- **System tools:** called by absolute path only (`/usr/bin/curl`, `/usr/bin/plutil` and so on). Homebrew's GNU
  tools and Homebrew's mingw-w64 on PATH therefore cannot shadow them (devtools-18).
- **Finding Python without the shim:**
  1. `dev=$(/usr/bin/xcode-select -p 2>/dev/null)`.
  2. Require `"$dev/usr/bin/python3"` to exist and report 3.9 or later. This is the guard Homebrew uses (plat rec 4).
  3. `BOTTLESMITH_PYTHON` may name another Python 3.9+, for when Apple changes the CLT.
  4. `exec "$py" -I -B "$repo/src/bottlesmith_main.py" "$@"`. Here `-I` ignores `PYTHON*` variables and the user
     site, and `-B` writes no bytecode into the checkout.
- **Test seam:** with `BOTTLESMITH_TEST_SYSROOT` set and `BOTTLESMITH_TEST=1`, every absolute tool path gets
  that prefix. A Tier A test proves the variable is ignored when `BOTTLESMITH_TEST` is unset.

**Python rules:**
- Standard library only; a test fails on any non-stdlib import.
- 3.9 syntax: no `match` and no runtime `X | None` annotations, which raise TypeError on 3.9.6 (claudecode-49).
  Use `from __future__ import annotations`.
- Archives are extracted with `/usr/bin/tar` (bsdtar refuses `..` and symlink-redirected paths, min-20) rather
  than 3.9's tarfile.
- Downloads use curl, never urllib, because LibreSSL 2.8.3 has no TLS 1.3 (devtools-38).
- Unit tests also run on the newest toolcache Python in CI (devtools-24).

### 2.3 Repository layout

```text
setup                          stage 0 (POSIX sh): host checks, admin, CLT dialog, Rosetta, Homebrew.pkg, then
                               exec bin/bottlesmith setup --stage1
bin/bottlesmith                POSIX sh shim: safe python lookup, exec src/bottlesmith_main.py
src/bottlesmith_main.py        puts src/ on sys.path (needed under -I), calls bottlesmith.cli.main
src/bottlesmith/               stdlib-only package (src/, not lib/: the current .gitignore ignores lib/)
  cli.py          argparse tree, JSON envelope, interactive/non-interactive switch, exit-code mapping
  errors.py       BottlesmithError(code, message, next_step, evidence, choices); codes from data/exit-codes.json
  host.py         THE seam: every subprocess, every write/move/delete/xattr, the write guard, dry-run recording
  steps.py        Step(probe, plan, apply, verify, record); journal; resume; --check
  state.py        root resolution and suitability, fcntl locks, atomic JSON writes, manifest
  pins.py download.py                      data/pins.json, curl downloads, resume, size + sha256
  system.py       macOS, Rosetta, CLT, admin, Aqua and TCC preflight checks (doctor, setup)
  runtime.py engine.py gptk.py dmg.py      runtimes, engines, GPTK import, UDIF trailer licence reader
  pe.py macho.py lnk.py                    pure readers: PE/COFF, Mach-O header + arch, MS-SHLLINK targets
  paths.py        user path normaliser (§5.4)
  inspect.py rules.py verdict.py           inspection, SteamDB/AWACY/DIE-derived rules, verdict tiers
  bottle.py wineenv.py installer.py deps.py settings.py recipe.py
  launch.py launcher.py diagnose.py selftest.py helpers.py store_steam.py doctor.py uninstall.py
data/
  exit-codes.json pins.json gptk-builds.json settings-schema.json recipe-schema.json
  signatures.json engines.json main-exe.json markers.json deps.json d3dmetal-identity.json
  rules/steamdb-rules.ini (MIT, pinned)  rules/awacy-games.json (MIT, pinned)  rules/protectors.json (from DIE, MIT)
launcher/stub.c                the launcher stub (§10.2)
testprogs/                     d3d11_smoke.c d3d12_smoke.c mf_smoke.c winlist.c common.{c,h} (existing sources)
recipes/                       curated shareable recipes (JSON; no game content, no personal paths)
tests/{unit,stage0,fixtures,hw}/   fixture builders write synthetic PE files at test time; no binaries tracked
tools/                         verify.sh fetch-dev-tools.sh build-testprogs.sh pin-runtime.py record-gptk-build.py
                               check_skills.py check_docs.py scan_repo.py py (runs the CLT python3 with -I -B)
.claude/skills/bottlesmith-{port,setup,troubleshoot,tune,update}/SKILL.md (+ references/)
.claude/settings.json          deny rules only (§13.3)
.github/workflows/verify.yml   Tier A; dormant while the repo is local-only
Makefile                       verify, verify-hw, lint, test: one line each, calling tools/verify.sh
README.md CLAUDE.md THIRD_PARTY.md LICENSE (MIT) .gitignore (project-specific)
```

### 2.4 Module rules

- **One choke point.** `host.py` is the only module that spawns a process or changes the file system. Pure
  modules (`dmg`, `pe`, `macho`, `lnk`, `rules`, `verdict`, `settings`, `recipe`, `paths`) take bytes or dicts and
  return dicts, so they are unit-tested without a Mac.
- **Write guard.** Every write, move, delete, chmod and xattr call goes through `host.guard(path)`. It resolves the
  real path and allows only:
  - the root;
  - the configured launcher folder;
  - paths already recorded as owned in the manifest, such as D3DMetal shader-cache folders, for cleanup.

  Anything else raises `WRITE_REFUSED` (39). This single check enforces "never write to the source game folder"
  and "never touch other prefixes, bottles, Steam libraries or shell profiles".
- **Deletes.** `host.remove()` uses `lstat`, removes symlinks themselves and never follows them, and refuses mount
  points. A Tier A test deletes a bottle whose `dosdevices/g:` points at a fixture source folder and checks that
  the target survives.
- **Process runner.** Runs argv lists only, with an explicit environment (§7.3), a timeout, a cwd and optional
  stdin. It logs argv, rc and duration, redacting the user's home folder to `~`.
- **Errors.** A `BottlesmithError` carries `code`, `message`, `next_step`, `evidence` and optional `choices`. Only
  `cli.py` maps it to an exit code. Any other exception exits 1 with the log path.
- **Atomic state.** JSON is written to a temp file, fsynced, then renamed with `os.replace`. Staging folders live
  in `<root>/tmp` on the same volume, so publishing is an atomic rename.
- **Locks.** `fcntl.flock`: an exclusive global lock for setup, runtime, gptk and uninstall operations, plus
  per-bottle locks (exclusive to change a bottle, shared to launch it).
- **Size budget.** No module over about 400 lines, and each command handler under 60 lines.

> **Amended (D-47, build-120):** `game launch --from-launcher` keeps the bottle's shared lock until the game and its
> wineserver exit. When a change command's exclusive lock is refused, it tries a shared one: if it gets it, only
> launches hold the bottle, so with the wineserver up the change is BOTTLE_BUSY (92) with `gameport game stop <id>`,
> and with it down (while the launcher's alert is open, for example) LOCKED (91), naming the launch. A conflict
> with another change command stays 91, since `game stop` would end that change halfway.

---

## 3. Components: source, pin, verification

### 3.1 Required and optional components

| Component | Source (exact) | Pin | Verification | Owned / removed by uninstall | Codes |
|---|---|---|---|---|---|
| Command Line Tools | `xcode-select --install` (Apple's dialog with its own licence panel); stage 0 then polls every 10 s for up to 30 min (plat-14) | not pinnable; record `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables` (27.2.0.0.1792721180 here, devtools-25) | `xcode-select -p` succeeds and `$dev/usr/bin/python3` (≥ 3.9) and `$dev/usr/bin/clang` exist | system; never removed | 11, 26, 42 |
| Rosetta 2 | `sudo softwareupdate --install-rosetta --agree-to-license`, only after the user accepts at a prompt or types `--agree-rosetta-license` (plat-17) | Apple | `arch -x86_64 /usr/bin/true` exits 0, the `com.apple.pkg.RosettaUpdateAuto` receipt exists, and `Library/Apple/usr/libexec/oah/libRosettaRuntime` is a file (plat-18). Checked on every run, because a major upgrade removes Rosetta (plat-16) | system; never removed | 10, 12, 41 |
| Homebrew | adopt `/opt/homebrew/bin/brew` if present (7.0.14 here); otherwise `https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg` | 155,283,700 B, sha256 `8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789`, immutable release (judge-03) | sha256; `pkgutil --check-signature` shows Developer ID Installer with Team ID 927JGANW46; `spctl -a -t install` exits 0; never `xcrun stapler`, which is a CLT shim (plat-12, plat-44). Then `sudo installer -pkg … -target /`. The first `brew` run downloads portable Ruby (plat-12) | owned only if bottlesmith installed it; never auto-removed (uninstall prints Homebrew's own steps) | 10, 43, 51, 52 |
| winetricks (pulls cabextract, p7zip) | homebrew/core `winetricks`; no taps | record the version (20260125 today, plat-09). bottlesmith's own brew calls set `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1 HOMEBREW_NO_ANALYTICS=1` (plat-54, judge-18) and `HOMEBREW_NO_AUTOREMOVE=1`, so an uninstall removes no unused dependency it did not name (build-108). doctor reports drift | Homebrew bottle checksums | owned only if newly installed; removed only with `uninstall --remove-brew-formulae` | 43, 82 |
| Wine runtime (primary) | `https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz`, mirror `https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz` | 479,015,992 B, sha256 `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818` (rt-13, judge-01) | size and sha256 (hashlib); layout; gates (§3.4); `wine --version` is `wine-11.19`; GStreamer has `libgstisomp4`, an H.264 decoder and an AAC decoder (unity rec 1); wine-mono and wine-gecko present; no `com.apple.quarantine` (rt-49); then `chmod -R a-w` | owned | 50, 51, 56, 57 |
| Wine runtime (F1) | `https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz` | 458,712,088 B, sha256 `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7` (judge-02) | same checks; `"default": false` until spike B12 | owned | same |
| DXVK 1.10.3 macOS repack, DXMT 0.80, MoltenVK 1.4.2, GStreamer 1.26.3 (231 plugins), FFmpeg 7.1.1, wine-mono, wine-gecko | inside the runtime archive (rt-16, unity-20) | covered by the runtime hash | `DXVK/x64/{d3d11,d3d10core}.dll` present (perf-n09) | with the runtime | — |
| GPTK libraries | **only the user's own image**: a DMG, a mounted volume or a folder holding `redist/lib`. A tool cannot fetch it (302 to sign-in, gptk-02) | recorded, not pinned: `CFBundleShortVersionString`, `SourceVersion` and `BuildVersion` (gptk-25); per-file sha256 compared with `data/gptk-builds.json`; the DMG sha256 is information only (Apple re-publishes under the same name, gptk-10) | §6.3 | the imported copy is owned | 13, 14, 16, 22, 52, 54, 55, 89 |
| llvm-mingw (builds the test programs) | `https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz` | sha256 `66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c` (devtools-16). Move to 20261117 (`98d340bb…46aa`) only after a `-Werror` rebuild and re-run (devtools rec 2) | sha256; compiler called by absolute path (devtools rec 3); about 785 MB extracted (devtools-48), deleted after the build unless `--keep-toolchain` | owned | 50, 51, 85 |
| Test programs (gp-d3d11-smoke, gp-d3d12-smoke, gp-mf-smoke, gp-winlist) | built from `testprogs/` | toolchain sha256 plus source-tree sha256 | `-O2 -Wall -Wextra -Werror` (the existing build passes it, PROGRESS) | owned | 85 |
| Launcher stub | `launcher/stub.c`, built once with the CLT's clang and `-isysroot "$(xcrun --sdk macosx --show-sdk-path)"` (judge-15) | source sha256; the built binary is cached by its sha256 | compiles with `-Wall -Wextra -Werror`; two builds are not byte-identical, so the cached binary is copied, never rebuilt per game (judge-15) | owned | 87 |
| Detection data (vendored) | SteamDB `rules.ini` @`243cf74192` (compat-10); AWACY `games.json` @`6c26305efc`, sha256 `0efecbb1…f70f` (compat-01); Detect It Easy heuristics ported from @`987f00d813` (compat-56) | commit, sha256 and copyright line in THIRD_PARTY.md | a unit test compiles all 401 SteamDB rules on 3.9 (compat-48) | repo | — |
| osslsigncode (optional) | homebrew/core 2.16 (bottle for macOS 27 only, devtools-27, stores-47) | version recorded | `-CAfile` and `-TSA-CAfile` = `code_signing_ca.pem` @`6631a5f10b2c2dfde39a332e59dab4dfaa4a8e62`, sha256 `51fdd262ac181824c46dd94a2d5fb252e557973fef83fb971019aa090ff7d4f6` (devtools-50); an explicit CRL policy (stores-46). A failure is a warning | owned if installed | — |
| Steam installer (store route) | `https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe`; akamai and cloudflare as fallbacks (stores-01) | sha256 allowlist seeded with `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb` (stores-02) | the allowlisted sha256; optionally an Authenticode signer containing `CN=Valve Corp.` (never pin the leaf, stores-40) | cached; installed into the store bottle | 51, 52, 101 |
| CrossOver (F3, later phase) | the user's existing app only; never downloaded or installed | version from Info.plist | `codesign --verify --strict` (Developer ID CodeWeavers, gptk-23); quarantine check | never owned | 15 |
| Dev tools (repo only) | ShellCheck v0.11.0, shfmt v3.14.1 and ruff 0.17.5 GitHub assets | macOS `56affdd8…0a79`, `b7c872db…47e5`, `4ffadabe…5829`; Linux `8c3be12b…7198`, `76e77641…a7bf`, `dc94b7e2…4f84` (devtools-02 to devtools-09) | `shasum -a 256 -c`; `gh release verify-asset` as an optional extra for shfmt and ruff only (devtools-43) | `.tools/` (git-ignored) | — |

> **Amended (D-42, build-125):** winetricks is pinned. Setup runs `brew pin winetricks` after installing it and
> records `"pinned": true` in its manifest entry, and the step counts as done only while that pin is on. A
> winetricks that was installed before is adopted and never pinned. Uninstall takes gameport's pin off whether it
> keeps the formula or removes it (before the `brew uses` check), because `brew upgrade` skips a pinned formula and
> `brew uninstall` refuses one; a pin that will not come off is left (95) with the `brew unpin` command.

### 3.2 Download rules (everything outside Homebrew)

- **Command:**

  ```text
  /usr/bin/curl -fL --proto '=https' --tlsv1.2 --retry 5 --retry-delay 5 --connect-timeout 20 \
    --speed-limit 1024 --speed-time 60 -C - -o <root>/cache/downloads/<sha256>.part <url>
  ```

  Files fetched with curl get only `com.apple.provenance`, no quarantine (rt-49, plat-21).
- **Verify:** check the size, then the sha256. A match is renamed to `<sha256>`. A mismatch deletes the `.part`
  file and exits 51. A network failure keeps the `.part` file for resume and exits 50.
- **Mirrors:** tried in order. HTTP-only URLs are never used; CrossOver's Steam tie points at `http://`
  (stores-43), and bottlesmith uses the https CDN.
- **Offline:** `setup --offline DIR` reinstalls from `<root>/cache/downloads` or `DIR`, still checking hashes.

> **Amended (stage 3 review):** `--offline DIR` covers the two pinned archives stage 1 downloads, the runtime and
> llvm-mingw (also when the self-test builds the helpers in that run): each comes from the download cache or DIR,
> never over the network, and is 50 ("offline: … is not in the download cache or in DIR") when neither holds it.
> Homebrew.pkg (stage 0), Homebrew formulae and SteamSetup.exe have no offline route, and `runtime install` and
> `store steam install` take no `--offline`.

### 3.3 Deliberately not used

| Not used | Why |
|---|---|
| Homebrew casks for Wine; third-party taps | Official Wine casks are disabled and cannot be forced (rt-08, plat-04). Every cask is quarantined and the quarantine spreads to all files (plat-02). Third-party taps need trust (plat-06), cannot be pinned by checkout (plat-08), and their Ruby hooks are deprecated (plat-42) |
| Homebrew's `install.sh` | It needs a cached sudo in the same terminal (plat-10, plat-52). The `.pkg` is notarized and checkable with base tools (plat-12) |
| `winetricks mf`, mf-install, DirectX setup, native mfplat | Microsoft Windows 7 binaries (unity-33, unity-34, unity rec 6); DirectX setup "will not run" (compat-37) |
| innoextract | lags Inno Setup 6.3+, and GOG multi-part installers may be encrypted (compat-52) |
| Any code from Whisky, winecx-gptk, Heroic, legendary, Bottles or Steamless | GPL-3.0, unlicensed or CC BY-NC-ND: cite facts only (rt-17, compat-49) |
| AGW, PCGW, CodeWeavers or ProtonDB data | CC BY-NC-SA, no licence, or ODbL and Linux-only (compat rec 2) |

### 3.4 Pins and one-row bumps

`data/pins.json` is the single source of truth for every non-Homebrew download. Stage 0 reads its Homebrew row with
`/usr/bin/plutil -extract homebrew.sha256 raw -o - data/pins.json`, which works on JSON (judge-12). The Python CLI
reads the rest. Excerpt:

```json
{
  "schema": 1,
  "homebrew": {"version": "7.0.14", "size": 155283700, "team_id": "927JGANW46",
               "url": "https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg",
               "sha256": "8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789"},
  "runtimes": [
    {"id": "winecx-gptk-4.8.3", "default": true, "wine_version": "wine-11.19",
     "release": "frankea/winecx-gptk@runtime-v4.8.3", "immutable_release": false,
     "urls": ["https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz",
              "https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz"],
     "size": 479015992, "sha256": "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818",
     "layout": {"wine": "Libraries/Wine", "dxvk": "Libraries/DXVK", "dxmt": "Libraries/DXMT"},
     "gates": {"ntdll_exports___wine_unix_call_dispatcher": true, "winemac_exports__macdrv_functions": true,
               "plist_gptkCapable": true, "gstreamer_media": true},
     "lgpl_sources": ["https://github.com/dappermint/winecx/tree/9f3f6447844add700bc0dde650e4f398fd5f69ab",
                      "https://media.codeweavers.com/pub/crossover/source/crossover-sources-26.3.0.tar.gz"],
     "verified": [{"date": "2026-11-18", "macos": "27.3 (26C5035r)", "hw": "Apple M6",
                   "gptk": "4.0b3-33039000000000-1", "d3d11": "pass", "d3d12": "pass",
                   "example_game": "renders; main menu not yet observed"}]},
    {"id": "winecx-gptk-4.8.1", "default": false, "wine_version": "wine-11.19",
     "release": "dappermint/winecx-gptk@runtime-v4.8.1",
     "urls": ["https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz"],
     "size": 458712088, "sha256": "e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7",
     "verified": []}
  ]
}
```

**When a new Wine runtime ships:** the maintainer runs `tools/pin-runtime.py <owner/repo> <tag>`.
1. Read the release with `gh api`, download the asset into a new empty folder, and check that its sha256 equals
   both the GitHub digest and the `.sha256` asset.
2. Extract only `ntdll.dll`, `ntdll.so` and `winemac.so`, and check the gates:
   - the PE export table has `__wine_unix_call_dispatcher` (rt-38);
   - `nm -gU` shows `_macdrv_functions` (gptk-20).

   An import-table check of Apple's DLLs cannot see this need (rt-38).
3. Append a row with `"default": false`. Run `make verify-hw RUNTIME=<id>`, record the result under `verified`,
   then flip `default`.

bottlesmith re-runs the same two export checks at install time, as defence in depth. It uses `pe.py` for the PE
side and the CLT's `nm` for `winemac.so`; that tool exists because the CLT is required.

**When Apple ships a new GPTK build:** the maintainer runs `tools/record-gptk-build.py <mounted volume>`. It
appends the version fields and every file's sha256 to `data/gptk-builds.json`. No Apple bytes enter the repo
(gptk rec 4, gptk rec 9).
- Users can import an unknown 4.x build: they get a warning and "PE hashes unrecognised" is recorded.
- A major version other than 4 is refused with 54 until a maintainer adds it.

> **Amended (SEC-01):** such a build brings only Apple's documented layout, and native code outside the two signed
> components is refused with 52 (§6.3, amended).

A pin bump never changes an existing bottle: each bottle pins its own engine (§6.5).

---

## 4. State layout, install manifest, uninstall

### 4.1 Root

- **Default:** `~/Library/Application Support/bottlesmith`.
- **Overrides:** `--root DIR`, then `BOTTLESMITH_ROOT`; both exist mainly for tests.
- **Custom root for real use:** `setup --root DIR` creates DIR and places a symlink to it at the default path.
  Skills and launchers then reach the custom root without any environment variable or shell-profile change
  (experience §4.1). Uninstall removes that symlink.
- **Refused roots** (exit 45):
  - not on a local APFS or HFS+ volume (`diskutil info -plist` on its mount point);
  - inside `~/Library/Mobile Documents`, `~/Desktop` or `~/Documents`, which iCloud may sync or evict (inference);
  - inside `<repo>`;
  - containing a newline, `"` or `\`. Those characters would have to be escaped in `user-dirs.dirs` (judge-06),
    so refusing them is simpler.
- **Spaces are allowed.** The default path contains one, and CrossOver's own bottle path has one too (rt-28).
  **SPIKE: A7** runs a bottle under a path with a space.

> **Amended (D-38, SEC-02):** an existing folder without `layout.json` is refused too (45) when it holds anything
> gameport does not leave in a root, or cannot be read. Allowed are empty layout folders, Finder's `.DS_Store`, an
> interrupted first setup's lock and journal files, and what an uninstall that kept bottles leaves (its README,
> `bottles/<id>` with `bottle.json`, the `games/<id>` records, `cache/downloads`, `crossover-bottles`). The
> refusal names the files to move out.

### 4.2 Layout

```text
<root>/
  layout.json                         {"layout": 1}; newer layouts are refused (90); migrations are journaled
  config.json                         launcher folder, default engine, behaviour flags (there is no telemetry setting)
  manifest.json                       install manifest (4.4)
  bin/bottlesmith                     generated 2-line POSIX sh: exec '<repo>/bin/bottlesmith' "$@" (launchers call it)
  state/journal/<op-id>.jsonl         one line per step event: begin, done, failed, skipped
  state/history.jsonl                 runtime and GPTK default switches (the rollback source)
  state/licenses.json                 acceptances: licence sha256, image sha256, time, "prompt" or "flag"
  state/host.json                     last macOS build seen, Rosetta state
  state/locks/global.lock
  cache/downloads/<sha256>[.part]     content-addressed and resumable; kept for offline reinstall and rollback
  cache/gst/<engine-id>/registry.x86_64.bin    GST_REGISTRY_1_0, one per engine
  cache/stub/<sha256>/launcher        the launcher stub binary, built once
  helpers/<toolchain-sha>-<src-sha>/gp-{d3d11-smoke,d3d12-smoke,mf-smoke,winlist}.exe
  runtimes/<runtime-id>/              extracted runtime, verified, read-only; plus files.json (per-file sha256)
  gptk/<gptk-id>/redist/lib/          verified copy of Apple's files, read-only
  gptk/<gptk-id>/docs/                License.rtf, Acknowledgements.rtf, Read Me.rtf (notices travel with the copy, gptk-31)
  gptk/<gptk-id>/import.json          version fields, file hashes, signatures, D3DM_* names, licence record
  engines/<runtime-id>+<gptk-id>/     APFS clone of the runtime plus Apple's overlay, read-only
  engines/<runtime-id>+none -> ../runtimes/<runtime-id>
  bottles/<id>/                       one per game, plus bottles/_selftest and bottles/store-steam (layout in §7.1)
  games/<id>/recipe.json              the active recipe (portable)
  games/<id>/local.json               machine-local: source path, bottle id, launcher path; never exported
  logs/{setup,cli}/<UTC>-<cmd>.log    plus per-launch logs inside each bottle
  mnt/<op-id>/                        private read-only mount points
  tmp/                                staging on the same volume, so publishing is an atomic rename
  crossover-bottles/                  F3 only, as CX_BOTTLE_PATH
```

> **Amended (LIC-03, SEC-01):** `engines/<runtime-id>+<gptk-id>/apple-notices/` holds read-only copies of the three
> RTF notices, checked with the overlay (§6.4). `bottles/<id>/prefix/apple-notices/` holds the engine's notices
> while a setting has placed Apple's `nvngx.dll` and `nvapi64.dll` in that prefix: inside the prefix, so snapshots
> carry it, and outside `drive_c`. `import.json` also records `not_imported`, the entries outside Apple's layout
> that the import left out, and `build_differences`.

`<gptk-id>` is `4.0b3-<SourceVersion>-<BuildVersion>`, for example `4.0b3-33039000000000-1`, because "4.0b3" may
name more than one build (gptk-25).

### 4.3 Outside the root (each path is recorded in the manifest)

- **Launchers:** `~/Applications/Bottlesmith/<Title>.app`, or `--dir`.
- **D3DMetal's shader cache:** `$(getconf DARWIN_USER_CACHE_DIR)d3dm/<GAME_NAME>/shaders.cache`. No variable moves
  it (gptk-39, perf-32). How D3DMetal derives `<GAME_NAME>` is unknown (perf open question 9). So the launcher
  lists the `d3dm/` folder before and after each launch and records any new entry on the game. Cleanup never
  guesses. **SPIKE: B11.**
- **Transient, never owned:** Wine's server folder under `/tmp/.wine-<uid>`, and Rosetta's AOT cache in
  `/private/var/db/oah` (unity-60).

Nothing else is written outside the root: no `~/.wine`, no `~/.cache` ([spike] showed GStreamer writing there
unless redirected), and no shell profile.

> **Amended (D-36, D-45):** a new `d3dm/` entry is recorded on the game only when it carries the name of the
> program the launch started, since a new entry under another name may be another Wine wrapper's, and
> `game delete` and uninstall remove only manifest entries that name one folder in `d3dm/`. One more file is
> written outside the root: ./setup's note of what stage 0 installed, `~/Library/Caches/gameport-stage0-installed`.
> Stage 1 deletes it once it has recorded it, and uninstall lists and removes it. Apart from the default-root link
> of `setup --root DIR` (§4.1), it is the one file outside the root that the manifest does not record; the
> launchers and the `d3dm/` folders above are recorded.

### 4.4 Manifest (schema `bottlesmith.manifest/1`)

```json
{
  "schema": "bottlesmith.manifest/1",
  "tool": {"version": "0.1.0", "repo_commit": "<sha>"},
  "entries": [
    {"id": "system:clt", "kind": "system", "owned": false, "version": "27.2.0.0.1792721180"},
    {"id": "system:rosetta", "kind": "system", "owned": false, "installed_by_bottlesmith": true},
    {"id": "homebrew", "kind": "homebrew", "owned": false, "preexisting": true, "version": "7.0.14"},
    {"id": "brew:winetricks", "kind": "brew-formula", "owned": true, "preexisting": false, "version": "20260125"},
    {"id": "runtime:winecx-gptk-4.8.3", "kind": "dir", "path": "runtimes/winecx-gptk-4.8.3", "owned": true,
     "source": {"url": "https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz",
                "size": 479015992, "sha256": "08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818"},
     "verified": {"at": "2026-11-18T20:00:00Z", "checks": ["sha256", "layout", "gates", "gstreamer", "no-quarantine"]}},
    {"id": "gptk:4.0b3-33039000000000-1", "kind": "dir", "path": "gptk/4.0b3-33039000000000-1", "owned": true,
     "source": {"image_sha256": "afa311da371f5b6dd970b45378a3d3df567cc9e535818f56f9b3f9d4c9537c1d",
                "where_from_host": "download.developer.apple.com"},
     "license": {"sha256": "5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8", "via": "prompt"}},
    {"id": "engine:winecx-gptk-4.8.3+4.0b3-33039000000000-1", "kind": "dir", "owned": true,
     "path": "engines/winecx-gptk-4.8.3+4.0b3-33039000000000-1", "selftest": "pass"},
    {"id": "launcher:example-game", "kind": "app-bundle", "owned": true,
     "path": "~/Applications/Bottlesmith/Example Game.app", "bundle_id": "local.bottlesmith.example-game",
     "tree_sha256": "<hash>"},
    {"id": "external:d3dm-cache:example-game", "kind": "external-cache", "owned": true,
     "path": "$DARWIN_USER_CACHE_DIR/d3dm/<observed name>"}
  ]
}
```

Rules for the manifest:
- An entry is appended only after its step's verify passes.
- `preexisting: true` marks something found and adopted (Homebrew, winetricks, CrossOver); adopted entries are
  never removed.
- `doctor --deep` re-runs each entry's `verified.checks`.
- The file lives only in `<root>` and is never committed. Home-folder paths are written as `~`.

### 4.5 Uninstall semantics

`bottlesmith uninstall [--dry-run] [--delete-games] [--keep-downloads] [--remove-brew-formulae] [--confirm uninstall]`

1. **Lock and stop.** Take the global lock (91 if busy). Stop running bottles cleanly (§10.2 quit flow) after
   confirmation; a busy bottle that will not stop gives 92.
2. **Plan.** Print the removal plan from the manifest. `--dry-run` stops here with exit 0.
3. **Confirm.** At a TTY the user types `uninstall`. Without a TTY, exit 20 unless the user typed
   `--confirm uninstall` themselves (Claude is denied this command, §13.3).
4. **Launchers.** Remove each one only if its Info.plist `BottlesmithGameId` and `tree_sha256` match the
   manifest. A launcher the user changed is skipped and listed.
5. **Bottles** hold save games ([spike]: saves land in the prefix). **They are kept by default.**
   - `--delete-games` asks again per bottle, by typing its id, or needs `--confirm <id>` per bottle.
   - Kept bottles stay in `<root>/bottles/`, and the root is reduced to that folder plus a README.
6. **Owned paths.** Remove runtimes, GPTK copies, engines, helpers, caches (unless `--keep-downloads`), logs and
   state, all through `host.remove()`.
7. **External caches:** remove the recorded `d3dm/<name>` folders.
8. **Homebrew formulae marked `owned`:** removed only with `--remove-brew-formulae`, and only formulae that
   nothing else needs (`brew uses --installed`). Otherwise print the command.
9. **Never touched:** Homebrew itself, the CLT, Rosetta, CrossOver, Whisky bottles, Steam libraries, other Wine
   prefixes, the GPTK DMG and the source game folders. Uninstall prints where each one's own removal steps are.
10. **Result:** exit 0, or 95 with the list of what is left.

`./setup --uninstall` calls `bin/bottlesmith uninstall` when Python is available. Otherwise it prints the root and
launcher paths, read from `manifest.json` with `/usr/bin/plutil` (judge-12), so the user can remove them by hand.

> **Amended (D-39, SEC-02, CR-06):** step 5: kept bottles keep their `games/<id>` records, and the README is never
> written over a README.txt of the user's; when files that are not gameport's stay, it says to move them out before
> `./setup` (45 otherwise). Step 6: in `bin/`, `cache/` and `games/` only gameport's own entries go (`bin/gameport`;
> the downloads, GStreamer registries, launcher binary, licence texts and toolchain; `games/<id>` records with a
> valid id and a `recipe.json` or `local.json`), each folder once it is empty. The plan names every game record it
> removes or keeps and lists anything else as not gameport's, which stays. `layout.json` goes last, so a run that
> leaves something still finds its root. Step 7: only manifest entries that name one folder in `d3dm/` go, and so
> does ./setup's stage-0 note (§4.3, amended). Step 8: gameport's pin on winetricks comes off in either case,
> before the `brew uses` check (§3.1, amended).

---

## 5. CLI

### 5.1 Contract shared by all commands

- **Output** [claudecode-40]. stdout carries data: with `--json`, exactly one object
  `{"ok", "code", "name", "step", "message", "next_step": {"text", "command", "url"}, "choices", "log", "data"}`.
  stderr carries progress and diagnostics. Human output always ends with what failed, the evidence (rc and a short
  log excerpt), one next step, and a docs anchor (`README.md#exit-NN`).
- **Prompts.** The CLI prompts only when stdin is a TTY and `--non-interactive` is absent. Claude Code's Bash tool
  has no TTY, so every needed answer becomes its own hands-on exit code (10-26) with the exact command to run.
- **`--yes`** approves the plan shown. It never accepts a licence and never approves a deletion.
- **Steps.** Every mutating command is a list of steps, each with `probe → plan → apply → verify → record`.
  - **Idempotence:** a step that probes "done and verified" is skipped, so a re-run is a no-op.
  - **Dry runs:** `--dry-run` prints the plans and exits 0.
  - **Checks:** `--check` exits 3 if any step would run.
  - **Resume:** steps are journaled under the global lock. An interrupted run resumes at the first step that is
    not done. Ctrl-C detaches images, releases locks, marks the journal and exits 130.
- **Paths.** `--` ends option parsing. `inspect` and `port` take exactly one path.
- **Environment.** Every Wine-family call gets the §7.3 environment, built from nothing.

### 5.2 Command tree

```text
bottlesmith [--root DIR] [--json] [--non-interactive] [--verbose|--quiet] [--version] <command>

  setup      [--dry-run|--check] [--repair] [--gptk PATH|--no-gptk] [--accept-gptk-license] [--no-homebrew]
             [--keep-toolchain] [--skip-selftest] [--offline DIR] [--root DIR]  (./setup runs this as --stage1)
  doctor     [--deep] [--strict] [--game ID]
  uninstall  [--dry-run] [--delete-games] [--keep-downloads] [--remove-brew-formulae] [--confirm uninstall]
  runtime    list | install ID | verify [ID] [--deep] | use ID [--game ID] | rollback [--game ID]
             | remove ID [--confirm ID]
  gptk       find | license [PATH] | import [PATH] [--accept-gptk-license] [--no-use] | list
             | verify [ID] [--repair] | use ID|none [--game ID] | rollback [--game ID] | remove ID [--confirm ID]
  selftest   [d3d11|d3d12|media|all] [--engine ID] [--negative-control] [--keep-bottle]
  inspect    [--max-files N] -- PATH
  port       [--name TITLE] [--id ID] [--exe RELPATH] [--folder|--installer] [--in-place] [--engine ID]
             [--backend auto|d3dmetal|dxvk|wined3d|dxmt] [--silent [--accept-installer-eula]] [--recipe FILE]
             [--plan-only] [--yes] [--no-launch] [--allow-foreign-source] -- PATH
  port       --resume ID
  game       list
             show ID | settings ID | history ID | logs ID [--path] [--last N]
             launch ID [--diagnose] [--test] [--timeout S] [--from-launcher] [-- GAME_ARGS...]
             stop ID [--force]
             set ID KEY=VALUE | unset ID KEY | undo ID
             fix ID list | fix ID apply FIX | fix ID revert FIX
             deps ID list | deps ID add VERB
             diagnose ID [--run latest|UTC]
             confirm ID --main-menu yes|no
             screenshot ID
             recipe ID [--export FILE]
             launcher ID create|verify|rebuild|remove [--dir DIR]
             snapshot ID | restore ID SNAPSHOT
             delete ID [--confirm ID]
  recipe     validate FILE
  store      steam install [--silent --accept-installer-eula] | start | status | stop | remove [--confirm store-steam]
  help       exit-codes [--markdown]
```

> **Amended (build-104, build-105):** `game screenshot ID` saves a PNG of the running game's own window in its
> latest run folder for R-VER-08, after the Screen Recording preflight (17); it is the request code 17 names.

Rules for the tree:
- `game set` takes exactly one `KEY=VALUE`; two pairs are a usage error (2). That makes "one change at a time" a
  rule of the tool, not only of the skill.
- Destructive verbs (`uninstall`, `game delete`, `gptk remove`, `runtime remove`, `store steam remove`) need a TTY
  confirmation or a `--confirm <id>` the user types.

> **Amended (D-41):** the tree has `game undo ID [--confirm ID]`, and `game confirm ID` takes exactly one of
> `--main-menu yes|no` and `--keep`, which keeps the pending change without a main-menu verdict (a tuning change, or
> a fix that is not about the menu). An undo that restores a snapshot (a `game deps` install, a switch to another
> runtime, a `game restore`) counts as a destructive verb: the snapshot takes the saved games back, so it needs the
> id typed at a TTY or `--confirm <id>` (20).

### 5.3 Exit codes (single source of truth: `data/exit-codes.json`)

> **Amended (D-20, 2026-11-19):** 15 `NEEDS_GATEKEEPER_APPROVAL` is gone. Its only trigger was the gate for
> the CrossOver adapter, which this version does not have, and nothing else gameport opens meets Gatekeeper:
> launchers are built on the Mac (spike-178), downloads use curl, and GPTK copies lose quarantine only after
> verification, a failure there being 53.

Codes 64-78 are unused on purpose, because sysexits(3) defines them (rel-12, checked today with `man sysexits`).
126-128 belong to the shell. A Tier A test checks that `data/exit-codes.json`, `errors.py`, stage 0's constants and
the README anchors agree, and that every code has at least one raise site and one test.

| Code | Name | Class | Raised when | Next step printed |
|---|---|---|---|---|
| 0 | OK | — | success, including a valid `--dry-run` | — |
| 1 | INTERNAL | bug | unexpected exception | log path; "please report" |
| 2 | USAGE | input | bad flags or arguments | `bottlesmith <cmd> --help` |
| 3 | PENDING | check | `--check` found work, or a plan needs approval in a non-interactive run without `--yes` | rerun without `--check`, or with `--yes` |
| 10 | NEEDS_ADMIN_PASSWORD | hands-on | a root step is pending, `sudo -n true` fails, and there is no TTY or `SUDO_ASKPASS` (plat-33, plat-52) | "Run `./setup` in Terminal; it asks for your password once" |
| 11 | NEEDS_CLT_DIALOG | hands-on | the CLT is missing, and either the run is non-interactive or Apple's dialog is open (plat-14) | "Click Install in Apple's dialog and agree, then run `./setup` again" |
| 12 | NEEDS_ROSETTA_LICENSE | hands-on | Rosetta is missing and not accepted (plat-17) | run `./setup` (prompt), or type `./setup --agree-rosetta-license` yourself |
| 13 | NEEDS_GPTK_IMAGE | hands-on (Apple sign-in) | no image found (§6.1) | Apple's page and button (gptk-01, gptk-02), then `bottlesmith gptk import <dmg>` |
| 14 | NEEDS_GPTK_LICENSE | hands-on | SLA not accepted (gptk-29, plat-32) | run `bottlesmith gptk import <dmg>` in Terminal (prompt), or type `--accept-gptk-license` yourself |
| 16 | NEEDS_FILES_ACCESS | hands-on (privacy) | EPERM on a TCC-protected place: Downloads, Desktop, Documents, removable or network volumes (plat-36) | allow the named app in Privacy & Security > Files & Folders, or move the file |
| 17 | NEEDS_SCREEN_RECORDING | hands-on (privacy) | a screenshot was requested and the preflight is false ([spike], plat-38) | grant Screen & System Audio Recording to the named app |
| 18 | NEEDS_STORE_SIGN_IN | hands-on (store) | the store's sign-in window is up (§12) | "Sign in in the Steam window, then run `bottlesmith store steam status`" |
| 19 | NEEDS_INSTALLER_WINDOW | hands-on | an installer window is open in a non-interactive run, or a silent run stalled on a visible dialog | finish the installer window, then `bottlesmith port --resume <id>` |
| 20 | NEEDS_CONFIRMATION | hands-on | a destructive action without a TTY confirmation | run it in Terminal, or type `--confirm <id>` yourself |
| 21 | NEEDS_PATH | input | `port` or `inspect` with no path in a non-interactive run | "Pass the game folder or installer: drag it from Finder" |
| 22 | NEEDS_CHOICE | input | several candidates (main exes, images, readings of a path); `choices` in JSON | `--exe <relpath>` or an explicit path |
| 23 | NEEDS_VISUAL_CHECK | hands-on | automatic checks passed, and only a person can confirm the main menu | `bottlesmith game confirm <id> --main-menu yes\|no` |
| 24 | NEEDS_OPT_IN | input | the source is inside another Wine prefix, bottle or Steam library; or a file fix was asked for on an in-place game | `--allow-foreign-source` (always copies), or re-port as a copy |
| 25 | NEEDS_INSTALLER_EULA | hands-on | `--silent` without the user's EULA acceptance | use the installer window, or type `--accept-installer-eula` yourself |
| 26 | NEEDS_GUI_SESSION | hands-on | a step needs a logged-in desktop (Aqua) session: the CLT dialog, a launcher or a game (rel-15) | run it from the Mac's desktop session, not over SSH |
| 30 | PATH_NOT_FOUND | path | no reading of the input exists; all readings tried are listed | check the path; drag it in again |
| 31 | PATH_UNSUPPORTED | path | `.app`, `.dmg`, `.iso`, an archive, a `.bin` installer part, a Windows path, or a name with a newline | type-specific hint: mount or extract first, pass `setup_*.exe`, give the macOS path |
| 32 | PATH_NO_PERMISSION | path | EACCES (POSIX permissions) | `ls -ld` hint |
| 33 | PATH_FORBIDDEN | path | `/`, the home folder itself, `/Users`, `/Applications`, `/System`, `/Library`, `/Volumes`, `<root>` or a bottle; more than 200,000 files | give the game's own folder |
| 34 | NO_WINDOWS_GAME | path | no PE executable or supported installer in scope | what was found |
| 35 | VERDICT_BLOCKED | verdict | Riot Vanguard, EA Javelin, Ricochet, or an AWACY "Denied" match by store id (compat rec 3) | why; no bypass is ever offered (compat rec 4) |
| 36 | SOURCE_CHANGED | copy | file count or bytes differ after the copy | close whatever updates it, then rerun |
| 37 | INPLACE_CONFLICT | copy | a file fix was requested on an in-place game | re-port in copy mode |
| 38 | GAME_UNSUPPORTED | verdict | an ARM64 PE, or a 16-bit or DOS executable | — |
| 39 | WRITE_REFUSED | guard | the write guard refused a path outside the allowed set (a bug class, reported explicitly) | report it; nothing was written |
| 40 | HOST_UNSUPPORTED | host | not arm64; macOS older than 15 (gptk-28); run as root (refused like Homebrew, plat-10) | — |
| 41 | ROSETTA_UNAVAILABLE | host | the Rosetta install failed, or Rosetta is still missing afterwards | the softwareupdate output in the log |
| 42 | CLT_UNAVAILABLE | host | the CLT, python3 ≥ 3.9 or clang is still missing after the install | `xcode-select --install` |
| 43 | HOMEBREW_FAILED | host | brew is missing or broken, or a formula install failed | `brew doctor`, or `--no-homebrew` |
| 44 | DISK_SPACE | host | the space pre-check failed, or ENOSPC | free N GB on volume X |
| 45 | ROOT_UNSUITABLE | host | the §4.1 rules | choose `--root` on a local APFS volume |
| 46 | NOT_ADMIN_ACCOUNT | host | the account is not in group admin (`dseditgroup` rc 67, plat-34) | ask an administrator to run `./setup` |
| 50 | NETWORK | download | curl failed after retries; the `.part` file is kept | rerun to resume; `--offline DIR` |
| 51 | CHECKSUM_MISMATCH | trust | size or sha256 differs from the pin | partial file deleted; rerun; report if it repeats |
| 52 | SIGNATURE_INVALID | trust | the Apple code requirement fails (codesign rc 1 or 3, rel-11); wrong pkg signer or team; invalid Authenticode | never imported; re-download from the vendor |
| 53 | QUARANTINE_BLOCKED | trust | a quarantined executable under `<root>` does not match its manifest hash, or Gatekeeper rejects a file bottlesmith built | `bottlesmith setup --repair` |
| 54 | GPTK_IMAGE_INVALID | trust | not an evaluation-environment image, wrong layout, major version not 4, nested image missing, or a Safari `.download` partial | re-download |
| 55 | IMAGE_ATTACH_FAILED | trust | `diskutil image attach` and the hdiutil fallback both failed | re-download (corrupt or incomplete) |
| 56 | RUNTIME_INCOMPATIBLE | trust | ntdll lacks `__wine_unix_call_dispatcher`, winemac lacks `_macdrv_functions`, wrong arch, or the media plugins are missing | use a pinned gptkCapable runtime |
| 57 | UNPINNED_ARTIFACT | trust | a local archive or runtime that is not in `pins.json` | — |
| 80 | WINE_FAILED | ops | wineboot or wineserver error, or a failed isolation check | log excerpt; `bottlesmith game show <id>` |
| 81 | INSTALLER_FAILED | ops | an installer error code (Inno 1, 3, 4, 7, 8; 2 or 5 mean cancelled, rel-02), or no new executable | log path; rerun without `--silent` |
| 82 | DEPENDENCY_FAILED | ops | a winetricks verb or a bundled redistributable failed | the winetricks log |
| 83 | LAUNCH_FAILED | ops | the game exited early with a failure signature, or showed no window before the deadline | `bottlesmith game diagnose <id>` |
| 84 | RENDER_UNPROVEN | ops | d3dmetal was required, but the two-signal proof failed (§11.4) | `bottlesmith game diagnose <id>` |
| 85 | SELFTEST_FAILED | ops | a D3D11, D3D12 or media self-test failed, or the test programs failed to build | `bottlesmith selftest <api> --keep-bottle` |
| 86 | TIMEOUT | ops | a deadline passed (installer, wineboot, Steam bootstrap) | rerun to resume |
| 87 | LAUNCHER_FAILED | ops | clang, codesign or the Info.plist write failed; or the stub could not spawn the tool | — |
| 88 | FILE_CHANGE_FAILED | ops | a reversible move or restore failed its hash check | `bottlesmith game fix <id> list` |
| 89 | COPY_VERIFY_FAILED | ops | a GPTK, runtime or game copy does not match its source | staging discarded; rerun |
| 90 | STATE_INVALID | state | manifest or journal unreadable, a newer layout, or a damaged launcher plist | `bottlesmith doctor --deep` |
| 91 | LOCKED | state | another bottlesmith operation is running | wait |
| 92 | BOTTLE_BUSY | state | the bottle's wineserver is up (`wineserver -k0` probe, stores-27) | quit the game, or `bottlesmith game stop <id>` |
| 93 | NOT_FOUND | state | unknown game, bottle, runtime or GPTK id; or the launcher cannot find the tool | `… list`; run `./setup` again |
| 94 | CONFLICT | state | the target exists and is not owned, or is still in use; or a change is pending without a verdict | — |
| 95 | UNINSTALL_INCOMPLETE | state | some entries remain | the list |
| 96 | NOTHING_TO_UNDO | state | no earlier state in the history or ledger | — |
| 97 | RECIPE_INVALID | state | a recipe fails schema or privacy validation (§10.1) | the failing keys |
| 100 | STORE_RUNTIME_UNSUPPORTED | store | the Steam route on a runtime other than winecx-gptk ≥ 4.8.3 (stores rec 1) | — |
| 101 | STORE_INSTALL_FAILED | store | `SteamSetup.exe /S` left no `steam.exe` or `uninstall.exe` (stores rec 4) | log |
| 102 | STORE_BOOTSTRAP_FAILED | store | a webhelper crash loop, or no sign-in window by the deadline (stores-32) | the next retry-ladder rung (§12) |
| 130 / 143 | INTERRUPTED / TERMINATED | signal | SIGINT or SIGTERM: images detached, lock released, journal marked | rerun to resume |

> **Amended (stage 3 review, 2026-11-19):** these rows now cover more cases; `data/exit-codes.json` holds the
> current wording. 20: also an undo that restores a snapshot (§5.2, amended). 24: also links that lead out of the
> game folder, dangle or loop (§7.4, amended). 26: every launch's preflight and a window-mode installer check it
> now (§10.2, §7.5). 31: any lone file that is not a folder, an `.exe` or an `.msi` (a document, a `.dll`, a
> script), while a DOS or 16-bit program is 38 whatever its name; 34 is left for an `.exe` or `.msi` without its
> header and a folder without a program. 33: also a folder that holds `<root>`. 45: also an existing folder that
> holds files gameport did not leave there, or that cannot be read (§4.1). 50: `--offline` covers only the runtime
> and llvm-mingw (§3.2). 52: also native code outside Apple's two signed components. 54: also a known build whose
> notices are missing or differ, and links out of `redist/lib` are now resolved as the kernel resolves them (§6.3).
> 89: also a lost or changed notice (`gptk verify`, doctor). 91 and 92: a change while a game started from its
> launcher runs is 92 when its wineserver is up (§2.4).

Stage 0 uses the same numbers for its subset: 2, 3, 10, 11, 12, 26, 40, 41, 42, 43, 44, 46, 50, 51, 52 and 130.

### 5.4 Path input (typed, pasted, Finder-dragged)

**Where the path comes from:** the positional argument, or, at a TTY, this prompt:

```text
Drag the game's folder or its installer into this window, then press Return.
(You can also paste a path or type one that starts with ~/)
>
```

**The normaliser** (`paths.py`, pure). It never globs, lists a parent folder or searches the disk.
1. Strip one trailing CR/LF and the surrounding spaces and tabs. A raw name that exists unstripped still wins.
2. Reject control, bidi and zero-width characters, unless the raw string names an existing path exactly.
3. Build readings in this order, expanding a leading `~` or `~/` in each:
   1. as given;
   2. without one pair of matching outer quotes, with `\" \\ \$ \`` unescaped inside double quotes;
   3. with backslash escapes outside quotes removed (`\ `, `\(`, `\'`, `\&` and so on), the form Terminal's drag
      and tab completion produce (exp-09; **SPIKE: A11** records the real bytes);
   4. a `file://` URL, percent-decoded, with an empty or `localhost` host;
   5. NFC and NFD forms of each (inference: HFS+ volumes).
4. The first reading that exists wins. The JSON reports `input.received`, `input.resolved` (the realpath) and
   `input.readings_tried`.
5. If none exists, exit 30. If two different readings exist, exit 22 with both as `choices`.
6. A relative path is accepted only at an interactive TTY, where the absolute path is shown for confirmation.
7. Refused locations exit 33. A path whose ancestors include a Wine prefix (a folder holding both `system.reg`
   and `dosdevices`) or a `steamapps/common` folder exits 24 unless `--allow-foreign-source`, which still only
   copies. That covers CrossOver (rt-28), Whisky, Heroic and Lutris bottles generically.

**Classifying the result:** a folder, a PE file (`.exe`: game or installer, decided by §7.5 detection, otherwise
`--folder`/`--installer`, else 22), an `.msi`, or an unsupported type (31). For a lone game `.exe`, the folder is
its parent and the exe is preselected.

> **Amended (CR-02, CR-07):** item 7's refused locations (33) include a folder that holds `<root>`, such as
> `~/Library/Application Support`, or `/Volumes/Games` after `setup --root /Volumes/Games/gameport`, and a lone
> game `.exe` in such a folder. Any other lone file (a document, a `.dll`, a `.bat`, `.cmd` or `.sh` script, a file
> with no extension) is 31 with a hint, while a DOS or 16-bit program is 38 whatever its name.

### 5.5 Setup flow

**Stage 0: `./setup`** (POSIX sh, base-OS binaries only)

`./setup [--dry-run|--check] [--non-interactive] [--agree-rosetta-license] [--no-homebrew] [--uninstall] [-- <stage-1 options>]`

1. **Host.**
   - `uname -m` must be `arm64` and `sw_vers -productVersion` at least 15.0 (40, gptk-28).
   - On 28 or later, warn that Rosetta is games-only (plat-19). On betas, show `game-test-tool status` (plat-20).
   - Refuse root (40, plat-10).
2. **Plan.** Probe each item without changing anything:
   - CLT: `xcode-select -p`, then `$dev/usr/bin/python3` (≥ 3.9) and `$dev/usr/bin/clang`;
   - Rosetta: the three plat-18 checks;
   - Homebrew: `/opt/homebrew/bin/brew` exists, or the user chose `--no-homebrew`.

   `--dry-run` prints the plan and stage 1's dry run, then exits 0. `--check` exits 3 when work is pending.
3. **Admin**, only if a root step is pending:
   - `dseditgroup -o checkmember -m "$(id -un)" admin` (46 if not a member, plat-34);
   - then `sudo -n true`;
   - interactive: one `sudo -v` in this terminal (the cache is per terminal, plat-52);
   - non-interactive: `SUDO_ASKPASS` with `sudo -A`, else exit 10.
4. **CLT** (no sudo):
   - `xcode-select --install`, then poll every 10 s for up to 30 min;
   - needs an Aqua session (26);
   - non-interactive: exit 11.
5. **Rosetta:**
   - interactive: show "Apple's Rosetta licence applies; type yes to accept", then
     `sudo softwareupdate --install-rosetta --agree-to-license`;
   - non-interactive: only with the user-typed `--agree-rosetta-license`, else 12;
   - verify afterwards (41).
6. **Homebrew** (unless adopted or `--no-homebrew`):
   1. Download the pinned `Homebrew.pkg` with curl and check it with `shasum -a 256`.
   2. `pkgutil --check-signature` must show "Developer ID Installer" and Team ID 927JGANW46, and
      `spctl -a -t install` must exit 0 (52 otherwise).
   3. `sudo installer -pkg … -target /`, then `brew --version` (43).
7. **Hand off:** `exec bin/bottlesmith setup --stage1 "$@"`.

> **Amended (LIC-07, LIC-05; build-145):** step 5's prompt names "Apple's software licence agreement for Rosetta"
> and says that Apple lists its licence agreements at https://www.apple.com/legal/sla/, the list Apple's own prompt
> names and `--agree-to-license` skips; the `--agree-rosetta-license` help line and the notice that flag prints give
> the same address. Step 7: stage 0 also appends each install (`clt`, `rosetta:prompt` or `rosetta:flag`, `homebrew`)
> to `~/Library/Caches/gameport-stage0-installed`, so a run that stops before stage 1 records them keeps them.
> Stage 1's stage0 step reads the note with `GAMEPORT_STAGE0_INSTALLED` and deletes it once recorded; until then
> `setup --check` reports stage0 as pending (3). A note that cannot be written only warns (D-45).

**Stage 1: `bottlesmith setup --stage1`** (Python; every item is a journaled step)

1. **Root:** initialise and check the root (45); write `<root>/bin/bottlesmith` and `layout.json`.
2. **brew-tools:** `brew install winetricks` with the §3.1 environment (skipped with `--no-homebrew`; doctor
   then warns that dependencies are unavailable).
3. **runtime:** download, verify, extract with bsdtar into staging, layout, gates and media checks, `files.json`,
   `chmod -R a-w`, then rename into place.
4. **helpers:**
   - fetch and verify llvm-mingw and build the four test programs, then delete the toolchain;
   - build the launcher stub once.
5. **gptk:**
   - discover the image (§6.1);
   - if found: licence (§6.2), import (§6.3), engine (§6.4);
   - if not found: record `gptk.status = absent`.
6. **warm-up and self-test.** On each engine, gp-mf-smoke pays Rosetta's first-run translation of the 231
   GStreamer plugins and builds the registry ([spike], unity rec 1). Then gp-d3d11-smoke and gp-d3d12-smoke run,
   with the D3DMetal proof on GPTK engines and the fallback checks on `+none` (§11.4).
7. **doctor:** print a summary.

> **Amended (stage 3 review):** before the global lock and step 1, a `--gptk PATH` is read as step 5 reads it, by
> stat alone. When it names no GPTK image (nothing there: 30; not a GPTK image: 54), `--dry-run` and `--check` say
> that setup would stop with that code before its first step (they still exit 0 and 3), and a real run stops there
> with nothing written to the root. Step 2 pins the winetricks it installs (§3.1, amended). In an `--offline` run,
> step 4 takes llvm-mingw from the download cache or the offline folder (§3.2, amended). Step 5 prints each game
> ported before the import that still plays on a `+none` engine, with `gameport game set <id> engine=default`, and
> setup's JSON data carries that list as `provisional_games` (§6.6, amended).

**Exit status:**
- 0 when everything is done;
- 13 when only the GPTK image is missing (all other steps are done, and a rerun skips them);
- 0 with `--no-gptk`, an explicit opt-out recorded in `config.json`;
- 85 when a self-test fails: the engine is kept as `unproven` and is not made the default.

**Getting the repo onto a fresh Mac:** `git clone` itself opens the CLT dialog, because `/usr/bin/git` is a shim
(plat-13). A copied or downloaded folder avoids that. The README says "copy or clone the folder, then run
`./setup`" and never suggests `curl | bash`, which auto mode also blocks (claudecode-23).

### 5.6 doctor

Each check reports `id`, `status` (ok, warn, fail or skip), `version`, `source` and `next_step`. `doctor` exits
with the code of the **first failing check in dependency order**. Warnings fail only with `--strict`. The JSON
lists every check, so a skill always gets one next step at a time.

| Check | What it looks at |
|---|---|
| `host.macos` | build, beta status, and a warning on 28 or later (plat-19); on betas, `game-test-tool status` (plat-20) |
| `host.arch`, `host.memory`, `host.session` | arm64; a warning below 16 GB (gptk-28); Aqua session (rel-15) |
| `host.disk`, `root.fs` | free space; the §4.1 rules |
| `clt`, `python`, `clang` | `xcode-select -p`, the CLT version, python3 ≥ 3.9, clang present |
| `rosetta` | the three plat-18 checks; `host.upgrade` re-checks after a macOS build change (plat-16) |
| `homebrew`, `winetricks` | version and prefix; drift from the recorded versions |
| `runtime.<id>` | recorded sha256, key files, gates, no quarantine, `wine --version` |
| `gptk.<id>` | `codesign -R` re-run, symlinks, file hashes against `gptk-builds.json`, licence acceptance on record; `--no-gptk` makes an absent image a warning |
| `engine.<id>` | overlay identical to the GPTK copy; last self-test result and date |
| `gstreamer.<engine>` | `libgstisomp4`, an H.264 decoder and an AAC decoder present (unity rec 1) |
| `helpers`, `stub` | built test programs and launcher stub present |
| `bottles.<id>` | engine pin valid; the isolation invariant (§7.2); winemenubuilder disabled; no stale wineserver |
| `launchers.<id>` | signature valid, `BottlesmithTool` resolves, tree hash unchanged, no quarantine |
| `privacy` | Screen Recording and microphone state through the read-only JXA preflight (plat-38); information only |

---

## 6. GPTK import

### 6.1 Discovery (never a disk search)

`bottlesmith gptk import [PATH]`; `setup` runs the same step. PATH may be:
- a `.dmg`;
- a mounted volume;
- a folder that holds `redist/lib`.

Without PATH, bottlesmith looks in exactly two places, neither recursively:
1. **Already-mounted volumes** named `/Volumes/Evaluation environment for Windows games*`. The user may have
   mounted it in Finder, and the volume name is confirmed (gptk-06).
2. **The top level of `~/Downloads`**:
   - `Evaluation_environment_for_Windows_games_*.dmg` (name confirmed, gptk-05);
   - `Game_Porting_Toolkit_*.dmg`, best effort, because its nesting is unverified (gptk-06).

How the result is handled:
- **One match** is used.
- **Several matches:** an interactive run asks. A non-interactive run exits 22 and lists them with the versions
  parsed from their names.
- **A Safari partial** (`*.download`) is rejected with 54.
- **EPERM on `~/Downloads`** (Files & Folders, plat-36) exits 16. The alternative is an explicit path.
- **Nothing found** exits 13 (§6.6).

### 6.2 Licence, before anything is mounted or copied

1. **Read the SLA without mounting.** For a DMG, read the UDIF `koly` trailer: XMLOffset and XMLLength are
   big-endian u64 at bytes 216-231 of the last 512. Parse that plist with `plistlib` and take
   `resource-fork → 'RTF ' → ID 5002 ("English SLA")`.
   - Tested today on the user's image: 18,254 bytes, sha256
     `5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8`, identical to `License.rtf` (judge-13,
     gptk-29).
   - `hdiutil udifderez` fails while the image is attached (gptk-47), which is one more reason not to use it.
   - For a folder or volume input, read `License.rtf` instead.
2. **Show it.** Convert with `/usr/bin/textutil -convert txt -stdout` (base OS) and page it with `less` at a TTY.
   Also write it to `<root>/cache/gptk-license-<sha>.txt`, so a skill can show the path.
3. **Accept.** Either the user types `accept` at the prompt, or the user types `--accept-gptk-license` on the
   command line. There is no other way. Claude is denied the flag (§13.3), and hdiutil cannot be relied on to
   prompt: it mounted this image silently with stdin from `/dev/null` (plat-32).
4. **Record** `{license_sha256, image_sha256, accepted_at, via}` in `state/licenses.json`.
   - Every new image import asks again, even when the text hash matches.
   - A different text hash is called out explicitly.
   - The Apache-2.0 file a full-toolkit image may carry is never shown as the licence (gptk-07, gptk rec 2).

> **Amended (D-33, LIC-06):** step 2: there is no pager. At a TTY the whole converted text is printed first, with
> every control character but newline and tab removed, since the text comes from the image; then come the scope
> (for the licence text on record), where the text is saved, and the prompt. With `--accept-gptk-license` only the
> path of the saved text is shown. Step 4: `image_sha256` is the `.dmg`'s, and null for a mounted volume or a
> folder.

### 6.3 Mount, verify, copy, clear quarantine

- **Mount:** `diskutil image attach --readOnly --nobrowse --mountPoint <root>/mnt/<op> <dmg> </dev/null`, with a
  120 s timeout. The flags were checked today (judge-10), and hdiutil itself recommends this form (plat-31).
  - If it fails: `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint <dir> <dmg> </dev/null`, which still
    works but is deprecated ([spike]).
  - Never convert to UDTO (plat rec 8).
  - **SPIKE: B2** records whether `diskutil` prompts for the SLA (gptk open question 1).
- **Nested image** (best effort): if the volume has no `redist/lib` but holds an `Evaluation environment*.dmg`
  within its top two levels, attach that too, one level at most. Whisky's importer does the same (rt-22).
- **Detach**, in a `finally` block: `diskutil eject <mountpoint>`, with `hdiutil detach` as fallback. There is no
  `diskutil image detach` (judge-10). A failed detach is a warning; the next run removes stale mounts.
- **Verify on the volume** before copying. Any failure stops the import, so nothing is copied:
  1. **Layout:** `redist/lib/external/{D3DMetal.framework, libd3dshared.dylib}`; `wine/x86_64-windows/` holds
     d3d10, d3d11, d3d12, d3d12core, dxgi, nvapi64 and nvngx-on-metalfx `.dll`; `wine/x86_64-unix/` holds the
     same 7 names as symlinks to `../../external/libd3dshared.dylib` (gptk-12, gptk-13). Otherwise 54.
  2. **Version:** `CFBundleShortVersionString` starts with `4.`; record `CFBundleVersion`, `SourceVersion` and
     `BuildVersion` (gptk-25). Otherwise 54.
  3. **Apple signature:** `codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple'` on
     the framework, and the same with `com.apple.libd3dshared` on the dylib (gptk-22, gptk-23). rc 1 or 3 gives
     52 (rel-11). "The chain ends in Apple Root CA" is never accepted on its own, because Developer ID chains end
     there too (gptk-23).
  4. **Extra check:** `spctl -a -t open --context context:primary-signature` must accept both (plat-26).
  5. **Architecture:** every Mach-O is x86_64, read by `macho.py` without `lipo` (gptk-26, rt-41).
  6. **Known build:** compare every file's sha256 with `data/gptk-builds.json`. This pins the six unsigned PE DLLs
     too; only `nvngx-on-metalfx.dll` carries Authenticode (gptk-24). An unknown build imports with a warning.
  7. **Optional:** `osslsigncode verify` on `nvngx-on-metalfx.dll`, signer Apple Inc. A failure is a warning.
- **Copy into staging:**
  - `ditto <vol>/redist/lib/ <root>/tmp/<op>/redist/lib/`, which keeps the symlinks.
  - Also copy the three RTFs: §2A says notices must be reproduced on each copy (gptk-31).
- **Re-verify the copy:** the same hashes, the same symlinks, and `codesign -R` again at the new location (spike B
  showed it still passes). A mismatch gives 89.
- **Quarantine:** the copies inherit `com.apple.quarantine` from a Safari-downloaded image ([spike], plat-26).
  - Only after the copy has passed verification: `xattr -drs com.apple.quarantine <staging copy>`.
  - Then `chmod -R a-w` and publish by renaming to `gptk/<gptk-id>/`.
  - Quarantine is never removed from anything else, including game folders (plat rec 7).
- **Record the variables the build supports:** scan the D3DMetal binary for `D3DM_*` names. Settings offer only
  names that are present (perf recs).

> **Amended (D-32, D-08; SEC-01, LIC-03, SEC-05):** on the volume, a Mach-O outside `external/D3DMetal.framework`
> and `external/libd3dshared.dylib` is refused with 52, since nothing verifies such code, and a link that leads out
> of `redist/lib` is refused with 54. Links are resolved as the kernel resolves them, chains included and at most
> 32 (build-135), and a dangling or looping link counts too. A known build is imported whole and must carry the
> three notices as `data/gptk-builds.json` records them (54 otherwise). Any other build, an id not on record or one
> whose files differ, brings only Apple's documented layout: the four layout folders, the seven forwarder DLLs,
> their seven `.so` links and the two signed components. The warning names the first five entries outside it and
> how many more there are, and import.json's `not_imported` records the first 20. What lies outside it leaves
> staging right after `ditto`, before the copy is re-checked and before quarantine is removed, so it is never
> verified, cleared or published; the unrecognised-build warning names the differences. `gptk verify` and doctor
> check `gptk/<id>/docs/` against import.json: a lost or changed notice is 89, and a re-import restores it.

### 6.4 Engine assembly (Apple's files unmodified)

1. **Clone:** `cp -c -R runtimes/<rt>/ tmp/<op>/engine/`. This is an APFS clone and took about 0 s in the spike
   (rel-09). On another file system, `cp -c` falls back to a full copy, and the free-space pre-check covers that.
2. **Overlay:** `ditto gptk/<gptk-id>/redist/lib/ tmp/<op>/engine/Libraries/Wine/lib/`, exactly spike B's
   assembly. Apple's `mv wine wine.old` would move Wine's own builtins away, so it is never followed (rt-26).
3. **MetalFX names**, per the Read Me (gptk-15):
   - `x86_64-windows/nvngx.dll` is a byte-identical copy of `nvngx-on-metalfx.dll`, which keeps Apple's embedded
     signature;
   - `x86_64-unix/nvngx.so` is a symlink to `../../external/libd3dshared.dylib`.
4. **Checks:**
   - every file from `redist/lib` is byte-identical in the engine;
   - every `x86_64-unix/*.so` bridge is still a symlink, because a copy fails with "Failed to dlopen D3DMetal"
     (rt-21);
   - the runtime gates still pass;
   - `codesign -R` passes in place.
5. **Never:** interposer copies (rt-23), byte patches (rt-42) or re-signing (gptk-32).
6. **Publish:** `chmod -R a-w`, rename to `engines/<rt>+<gptk-id>/`, then run `selftest all --engine <id>`.
   - Only a passing engine becomes `verified` and can become the default.
   - A failing one is kept as `unproven`, and the step exits 85.

**Known side effect:** Apple's `d3d10.dll` exports 2 of the 29 functions in Wine's builtin, and it replaces that
builtin for every bottle on the engine (gptk-43). Inspection therefore sends games that import `d3d10.dll` to the
`+none` engine with DXVK (§8.3), rather than editing Apple's file set.

> **Amended (D-08, LIC-03):** each engine also gets `apple-notices/`, read-only copies of `gptk/<gptk-id>/docs/`,
> and the overlay check (doctor's `engine.<id>`, `gptk verify`) covers them. When only `apple-notices/` is missing
> or differs, as in an engine assembled before the notices travelled with it, `gptk verify --repair`, `gptk use` and
> `setup --repair` write `apple-notices/` again and keep the engine's files and its self-test verdict. While
> `d3dmetal.metalfx` (§9) has placed Apple's `nvngx.dll` and `nvapi64.dll` in a bottle, the bottle's
> `prefix/apple-notices/` holds that engine's notices; they go when no Apple file is placed there.

### 6.5 Side by side, switch, rollback

- **Side by side.** Runtimes, GPTK builds and engines are separate folders, any number at once. `gptk list` and
  `runtime list` show each version, its source and build, its self-test result and the games using it.
- **`gptk use ID` or `runtime use ID`** (no `--game`) changes only the default engine for new games:
  1. assemble the engine if needed;
  2. run the self-test (85 on failure);
  3. write `config.json` atomically;
  4. append `{scope, from, to, at}` to `state/history.jsonl`.

  Existing games keep their own pins, so nothing changes under a working game.
- **`gptk use ID --game G`** moves one game:
  1. exit 92 if its wineserver is running;
  2. snapshot `prefix/` with an APFS clone into `snapshots/<UTC>-pre-switch`;
  3. change the pin and record it in the game's ledger.

  When the Wine version changes, Wine updates the prefix on the next start (inference), and the snapshot makes
  that reversible. **SPIKE: B9** checks that a switch between engines of the same Wine build needs no prefix
  update.
- **`rollback`** re-applies the previous history entry for that scope. It restores the snapshot when the Wine
  version differs. With no earlier entry it exits 96.
- **`remove ID`** exits 94 while any game or the default uses ID. It then needs confirmation (20) and removes the
  item through `host.remove()`.

> **Amended (DOC-12, D-41):** `--game` assembles the engine if needed but runs no self-test; prove a new engine
> first with `selftest all --engine <id> --require-d3dmetal`. The pre-switch snapshot is taken for every switch and
> put back by its undo only when the runtime differs, not the Wine version alone. That undo, and a `--game`
> rollback that runs it, needs the game's id typed at a TTY; otherwise it stops with 20 and names
> `gameport game undo <id> --confirm <id>`.

### 6.6 Defined behaviour when no image is supplied

- **`setup`** completes every other step, including the `+none` engine and its fallback self-test (D3D12 on
  vkd3d, D3D11 on DXVK). It records `gptk.status = "absent"` and exits **13** with the download steps:
  - the page https://developer.apple.com/games/game-porting-toolkit/;
  - the button "Download the evaluation environment for Windows games" (gptk-01);
  - a note that the download needs an Apple Account sign-in and cannot be scripted (gptk-02, gptk-03).

  A rerun after the download skips the finished steps. `--no-gptk` records an explicit opt-out and exits 0.
- **`port`** still works. `backend: auto` resolves to F2: DXVK for D3D10/11 and vkd3d for D3D12, on the `+none`
  engine. The plan says plainly: "D3DMetal is not available: GPTK is not imported. This game will use DXVK." The
  recipe records `"provisional": "gptk-absent"`.
- **After a later import,** `gptk import` and `doctor` list the games on provisional backends. Each one moves with
  one recorded, reversible change (`bottlesmith game set <id> engine=default`) and a test launch. Nothing switches
  silently.
- **A launcher whose recipe requires d3dmetal** shows the code-13 alert in its preflight.
- **`doctor`** reports `gptk` as failing with 13, or as a warning after `--no-gptk`.

> **Amended (D-37, CR-04):** the import's result carries `provisional_games`, one `{id, title, command}` for each
> game whose recipe is marked `gptk-absent` and whose bottle is still on a `+none` engine. `gptk import` prints them,
> with `gameport gptk use <gptk-id>` first when the default engine has no GPTK part, and setup's gptk step prints
> them and returns the same list in its JSON data. doctor checks the bottle's engine too, and keeping an engine
> change onto a GPTK engine clears the recipe's mark.

### 6.7 Failure table

| Situation | Code |
|---|---|
| No image | 13 |
| Several images | 22 |
| Files & Folders denied on Downloads | 16 |
| Licence not accepted | 14 |
| Attach fails | 55 |
| Not a GPTK 4 evaluation image; wrong layout; partial download | 54 |
| Signature or requirement fails | 52 |
| Copy does not match the volume | 89 |
| Runtime gate fails | 56 |
| Self-test fails | 85 (engine kept as `unproven`) |
| Ctrl-C | 130; the next run detaches stale mounts and discards staging |

---

## 7. Bottles, isolation, copy vs in-place, installers

### 7.1 Bottle model and creation

One bottle per game, so sync mode, settings and failures stay separate. Store clients get one bottle each
(stores rec 2).

```text
<root>/bottles/<id>/
  prefix/                        WINEPREFIX (drive_c, dosdevices, *.reg)
  bottle.json                    state (creating|ready|dirty), engine pin, sync, isolation, Wine version, created_by
  ledger.jsonl                   every change with its undo data (§11.3)
  home/{Desktop,Documents,Downloads,Music,Pictures,Videos,Templates}/   shell-folder targets inside the bottle
  xdg/{config,cache,data}/       XDG_* for every Wine call; config/user-dirs.dirs maps the shell folders
  cache/{dxvk,dxmt}/             DXVK_STATE_CACHE_PATH, DXVK_LOG_PATH, DXMT_SHADER_CACHE_PATH
  logs/<UTC>/                    per-launch logs; logs/latest; the newest 10 are kept
  snapshots/<UTC>-<reason>/      APFS clones of prefix/; the newest 3 are kept
  disabled/<fix-id>/             files moved aside by reversible fixes, with a sha256 manifest
  exchange/                      the fallback z: target, only if the spike requires a z: drive
```

> **Amended (D-41):** besides the newest 3, every `<UTC>-pre-undo` and `<UTC>-pre-restore` snapshot stays: none is
> pruned or counted, since each holds the prefix an undo or a restore replaced, saved games included.

The game copy lives in `prefix/drive_c/Games/<Folder>/`. Installers are staged in
`prefix/drive_c/bottlesmith/installers/`, engine logs go to `C:\bottlesmith\logs\`, and test programs to
`C:\bottlesmith\bin\`. The Windows user is `crossover` ([spike], unity-24), so recipes use paths relative to
`%USERPROFILE%`, never user names.

Creation steps, each resumable:
1. Write `state=creating`. Create `home/*` and `xdg/*`. Write `xdg/config/user-dirs.dirs` with an absolute,
   double-quoted target for each of `XDG_DESKTOP_DIR`, `XDG_DOCUMENTS_DIR`, `XDG_DOWNLOAD_DIR`, `XDG_MUSIC_DIR`,
   `XDG_PICTURES_DIR`, `XDG_VIDEOS_DIR` and `XDG_TEMPLATES_DIR`.
   - In this runtime, shell32 reads that file from `WINE_HOST_XDG_CONFIG_HOME`; ntdll passes host `XDG_*`
     variables through with that prefix.
   - Values must be double-quoted and start with `/` or `$HOME/`.
   - mountmgr ignores a target that does not exist and falls back to `$HOME/…`, so the targets must exist first
     (judge-06, exp-05).
2. Run `wine wineboot --init` with the §7.3 environment plus `WINEDLLOVERRIDES='winemenubuilder.exe='`, with a
   300 s timeout (measured: 41-42 s, [spike]). Then `wineserver -w`.
3. **Post-steps:**
   - Remove `dosdevices/z:`. Wine creates it only when it first creates `dosdevices` (judge-08), so it does not
     come back.
   - Write `HKCU\Software\Wine\DllOverrides` `winemenubuilder.exe = ""`; an empty order disables a DLL (rel-06,
     perf-21).
4. **Isolation invariant:** every symlink under `prefix/drive_c` and `prefix/dosdevices` must resolve inside
   `bottles/<id>`. The only exception is the recorded in-place `g:` drive. A violation exits 80 and lists the
   links. Doctor and every launch preflight re-check it. **SPIKE: A1.**
5. Write `state=ready`. A `creating` bottle found on resume is removed and recreated.

### 7.2 Isolation measures

| Leak (evidence) | Measure |
|---|---|
| `Documents`, `Downloads`, `Music`, `Pictures` and `Videos` link to the real home folders, and `Desktop/My Mac Desktop` links to `~/Desktop` (judge-07; CrossOver Hack 12791, judge-06) | `user-dirs.dirs` points them all into `home/` (§7.1). They also avoid Files & Folders prompts (plat-36). `bottlesmith game set <id> share.documents=on` is the opt-in that links one folder to the real home folder; it is recorded and warns about the prompt |
| `z:` maps `/`, so Windows programs see the whole Mac (judge-07) | removed after wineboot. **SPIKE: B5, B6** check D3DMetal and the game without it: libd3dshared calls `ntdll_get_dos_file_name` (rt-40). Fallback: `z:` → `exchange/` |
| winemenubuilder writes `.config/menus` and `.local/share` under `WINEHOMEDIR` (rel-05, min-05). In this runtime it runs in CrossOver mode, writing `<prefix>/windata/cxmenu` and calling `wineshelllink`, and shell32 starts it on every saved `.lnk` (exp-07, judge-08) | disabled through the env during wineboot and the registry afterwards; `XDG_*` inside the bottle as a second safeguard; PATH holds no `wineshelllink` |
| GStreamer's registry in `~/.cache/gstreamer-1.0` ([spike], unity-35) | `GST_REGISTRY_1_0` per engine plus `XDG_CACHE_HOME` inside the bottle |
| DXVK writes its state cache into the cwd ([spike]); DXMT's cache (perf-n10) | `DXVK_STATE_CACHE_PATH`, `DXVK_LOG_PATH` and `DXMT_SHADER_CACHE_PATH` (absolute) inside the bottle |
| D3DMetal's shader cache outside the root (gptk-39) | recorded per game (§4.3) |
| Removable volumes get DOS drives while the mount manager runs (min-06) | accepted residual exposure; documented |
| Existing prefixes and bottles | `WINEPREFIX` is always explicit, so `~/.wine` is never used; CrossOver goes through `CX_BOTTLE_PATH` (rt-28); sources inside other prefixes need opt-in and are always copied (24) |
| Cursor confinement through an event tap needs Accessibility (plat-47) | never set `UseConfinementCursorClipping=n` |

### 7.3 Environment contract (one function, `wineenv.build()`, for every wine, wineserver, wineboot, reg and winetricks call)

**Inherited from the host:** `HOME`, `USER`, `LOGNAME`, `LANG`, `LC_*` and `TMPDIR`. Everything else is dropped.

**Always set:**

| Variable | Value | Fact |
|---|---|---|
| `PATH` | `/usr/bin:/bin:/usr/sbin:/sbin` (winetricks calls add `/opt/homebrew/bin`) | exp-07 |
| `WINEPREFIX` | `<root>/bottles/<id>/prefix` | — |
| `WINEDEBUG` | `fixme-all`; diagnose mode `<exe>:+loaddll,+timestamp,+pid`; stderr goes to the launch log | perf-28 |
| `WINEMSYNC` | `1` or unset, **the same for every call in a bottle**; change it only after `wineserver -k` | perf-18, perf-19 |
| `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_DATA_HOME` | `bottles/<id>/xdg/{config,cache,data}` | unity-35, judge-06 |
| `GST_REGISTRY_1_0` | `<root>/cache/gst/<engine-id>/registry.x86_64.bin` | unity-35 |
| `DXVK_STATE_CACHE_PATH`, `DXVK_LOG_PATH`, `DXMT_SHADER_CACHE_PATH` | inside the bottle | perf-32, perf-n10 |
| `DOTNET_EnableWriteXorExecute` | `0` unless `dotnet.wxe_off=off`, as CrossOver does on every launch ("Fix for .NET 7/8 apps under Rosetta") | judge-09 |
| game-only variables | from settings (§9), only in the game process's environment | perf recs, stores-21 |

**Explicitly unset:** `GST_PLUGIN_PATH`, `GST_PLUGIN_PATH_1_0` and `GST_PLUGIN_SYSTEM_PATH_1_0`. The runtime's
winegstreamer sets its own system path when the variable is unset (unity-46, unity rec 1).

**Never written:**
- `WINEESYNC`, `WINEFSYNC`, `D3DM_VALIDATION`, `D3DM_SHADER_MODEL`, `D3DM_FORCE_D3D11`, `D3DM_FEATURE_LEVEL*`,
  `MESA_GL_VERSION_OVERRIDE` and `CX_GRAPHICS_BACKEND`: nothing in the runtime or D3DMetal reads them (perf
  recs).
- `METAL_DEVICE_WRAPPER_TYPE`, because Metal itself reads it (perf-n04).
- `D3DM_NO_WINDOW`, which DTS calls unsupported (gptk-40).
- `D3DM_DEVICE_*` and `D3DM_VENDOR_ID`, which would defeat the D3DMetal proof (perf-33).

**Left unset by default:**
- `CX_APPLEGPTK_LIBD3DSHARED_PATH` (spike B rendered without it, rt-43). **SPIKE: B8.**
- `CX_ACTIVE_GRAPHICS_BACKEND`, except for frame generation (rt-24).

**Tier A test:** a polluted host environment (`WINEPREFIX=~/.wine`, `DYLD_INSERT_LIBRARIES=x`,
`GST_PLUGIN_PATH=…`) never reaches the runner.

### 7.4 Copy (default) vs in-place (`--in-place`)

| | Copy (default) | In-place (opt-in) |
|---|---|---|
| How | `cp -c -R "<src>/" "<prefix>/drive_c/Games/<Folder>.partial/"`, a clone when source and root share an APFS volume (about 0 s, [spike]; rel-09), otherwise a real copy; then rename | `prefix/dosdevices/g:` → the source folder; the game runs as `G:\<exe>` |
| Space pre-check | same volume: 2 GB margin; other volume: the source size + 10 % (44) | none |
| Validation | file count and total bytes (36); `--verify-copy` adds sha256 on both sides (89) | none |
| The game writes into its own folder | only into the copy | **into the user's folder**; the plan warns: "The game itself may write here; bottlesmith will not" |
| File fixes (for example moving boot videos aside) | allowed, reversible, inside the copy | refused (37); the troubleshoot skill first offers "switch to a copy" |
| Symlinks pointing outside the source | refused unless `--allow-foreign-source` (`cp -R` copies links as links, rel-09) | same |
| Quarantine on the source | preserved as is and reported in the plan; never stripped from game files (plat rec 7) | same |

> **Amended (SEC-05, build-135):** a link "points outside the source" when the kernel would leave the folder
> through it. Each link is resolved against the snapshot: the links on the way are followed, at most 32 as macOS
> allows, and `..` climbs from the folder the path has really reached; a dangling or looping link counts too. The
> same rule guards the GPTK image's `redist/lib` (54) and the runtime archive (56). A copy passes the isolation
> check (§7.1 step 4) before it is renamed into place; a failure removes the partial copy and records nothing, so a
> rerun copies again.

bottlesmith never writes to the source in either mode:
- inspection opens files read-only;
- installers and their `.bin` parts are cloned into the bottle and run from there;
- Tier A runs the whole port flow against a `chmod -R a-w` fixture and compares tree hashes before and after;
- the write guard refuses any path outside the root (§2.4).

### 7.5 Installers

**Detection** is read-only and bounded:
- Inno Setup: the loader magic "Inno" or the installer resource, plus "Inno Setup Setup Data (" (min-15). GOG
  offline installers are Inno-based (compat-34).
- NSIS: "Nullsoft Install System" in the manifest, or the `NullsoftInst` marker (stores-06, min-16).
- MSI: the OLE compound-file magic `D0 CF 11 E0` plus `.msi` (inference: the standard signature).
- Anything else is "unknown" and runs with its own UI only.

**Staging:** all parts are cloned together into `prefix/drive_c/bottlesmith/installers/<id>/`, for example
`setup_x.exe` plus `setup_x-1.bin` with the same stem from the same folder (not recursive). The staged copy is
deleted after a successful install; the user's original is never touched.

**Default: the installer's own window**, with the destination pre-filled. The user sees and accepts the vendor's
licence in the installer itself. `--silent` needs `--accept-installer-eula` typed by the user, or a prompt (25).
Silent switches hide the wizard, which is where the licence page lives (inference from rel-01).

| Type | Window run (default) | `--silent` adds |
|---|---|---|
| Inno Setup | `/SP- /DIR="C:\Games\<Folder>" /LOG="C:\bottlesmith\logs\install.log"` (rel-01: `/DIR` must be fully qualified) | `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` |
| NSIS | `/D=C:\Games\<Folder>`, last and unquoted (rel-03) | `/S` before `/D=` |
| MSI | `wine msiexec /i C:\bottlesmith\installers\<id>\<file>.msi /l C:\bottlesmith\logs\msi.log` (Wine's msiexec parses `/i`, `/l` and `/q`, rel-04) | `/qn` |
| Unknown | no arguments | not offered |

**Running it:**
- At a TTY: start the installer and wait with `wineserver -w`, with a 60-minute deadline (`--timeout`).
- Without a TTY (a skill): start it detached, record `state=installing` and exit **19**: "Finish the installer
  window, then run `bottlesmith port --resume <id>`". `--resume` waits, bounded, for the bottle's wineserver to go
  idle, then continues.
- **Watchdog for silent runs.** If `drive_c` stops growing for 5 minutes while gp-winlist shows a visible
  installer window, the run exits 19 and lists the window titles. After the deadline it exits 86, marks the
  bottle `dirty`, and `--resume` reruns the installer.

> **Amended (CR-03, LIC-04):** a window run checks the desktop (Aqua) session first and stops with 26 before the
> installer starts when there is none, as over SSH; a silent run starts as before. A `--silent` run records the
> EULA acceptance in `state/licenses.json` before the installer starts, with the sha256 of the staged copy that
> runs, so a port resumed after the original's volume is gone still records it.

**Success** is judged by a new main executable, not by the exit code: NSIS installers return 0 or 512 (stores-07),
and Inno returns 0 on success (rel-02). Failures give 81 with the log.

**Finding the main exe after an install**, in order:
1. GOG `goggame-*.info` `playTasks[isPrimary]` (compat-34).
2. Targets of new `.lnk` files in the bottle's Start Menu and `home/Desktop`, read by `lnk.py`. They stay inside
   the bottle because winemenubuilder is off. Uninstall, readme and URL links are skipped. **SPIKE: A8.**
3. New `.exe` files under the pre-filled destination (a before/after diff of `drive_c`, excluding `windows/`).
4. The §8 ranking. One candidate is used; several give 22.

**Bundled redistributables:**
- Never run DirectX setup (`DXSETUP.exe`, `DirectX/`, `__Installer/directx/redist`) (compat-37, compat-60).
- Skip `UE*PrereqSetup_x64.exe` by default (compat-57).
- Run a bundled `vc_redist*.exe` (`/install /quiet /norestart`, min-13) only when the main exe's import closure
  needs `msvcp*`/`vcruntime*` DLLs the bottle lacks, or a missing-DLL signature appears (§11.2).

### 7.6 Common Windows dependencies

`bottlesmith game deps <id> add VERB` reads the allowlist in `data/deps.json`. Each install:
- takes an APFS snapshot of `prefix/` first;
- is recorded in the ledger as "undo = restore snapshot";
- fails with 82 and the winetricks log.

| Dependency | Preferred source | Fallback | When |
|---|---|---|---|
| corefonts | `winetricks -q corefonts` | — | default in store bottles, as in CrossOver's tie, winetricks and Lutris (stores-41 to stores-43); otherwise on a font signature |
| vcrun2022 | the game's own `_CommonRedist`/`__redist` installer (compat-38) | `winetricks -q vcrun2022` | a missing `VCRUNTIME140`/`MSVCP140` (§11.2) |
| d3dcompiler_47 | `winetricks -q d3dcompiler_47` | — | a missing `d3dcompiler_47.dll`; also in CrossOver's launcher dependencies (stores-43) |
| cjkfonts | `winetricks -q cjkfonts` | — | on request |
| DirectX 9 redist, `mf`, mf-install, native mfplat | **never** | — | compat-37, unity rec 6 |

winetricks runs as `WINE=<engine>/Libraries/Wine/bin/wine WINESERVER=<engine>/Libraries/Wine/bin/wineserver
/opt/homebrew/bin/winetricks -q <verb>` with the §7.3 environment (plus `/opt/homebrew/bin` on PATH). Its use with
this runtime is unverified. **SPIKE: A12.**

---

## 8. Inspection heuristics (read-only, generic, data-driven)

`bottlesmith inspect -- PATH` never executes anything from the game folder and never writes into it. The code
knows no engine and no game: engine knowledge, scores and markers are data in `data/engines.json`,
`data/main-exe.json`, `data/markers.json` and the vendored rules.

### 8.1 Pipeline

1. **Normalise and classify** the path (§5.4).
2. **Bounded walk** with `os.scandir`:
   - at most 200,000 entries, depth 12, and a time budget;
   - symlinks are never followed out of the tree;
   - files are opened read-only.
3. **Name rules:**
   - SteamDB's 401 file-name rules, compiled with `re.I` after the three rewrites (`++`→`+`, `}+`→`}`,
     `(?>`→`(?:`). They give Engine, AntiCheat, SDK, Launcher and Evidence hits, with Evidence feeding only a
     second pass (compat-10, compat-48).
   - `markers.json` adds installers, store markers, redistributable folders and override-risk DLL names.
4. **Metadata first** (compat rec 5):
   - GOG `goggame-*.info` `playTasks` (isPrimary, path, arguments, workingDir) (compat-34);
   - EOS `EasyAntiCheat/Settings.json` for the protected executable (compat-24);
   - Unreal's `*/Binaries/Win64/*-Win64-Shipping.exe` rather than the root bootstrap exe (compat-16);
   - `.egstore/*.mancpn` (compat-35) and `steam_appid.txt`.
5. **PE pass** (`pe.py`, stdlib `struct`, compat-39). It covers `.exe` files at depth 4 or less, DLLs next to them,
   DLLs named in the rule lists, and up to 400 more PE files by size. It reads:
   - machine (i386, x86_64, ARM64), PE32 or PE32+, subsystem;
   - imports, delay imports (data directory 200/216) and exports (`D3D12SDKVersion`/`D3D12SDKPath` mark the
     Agility SDK, compat-17);
   - the CLR header (208/224);
   - section names, with COFF long names (`/4`) resolved (compat-58), including `.bind` for SteamStub
     (compat-28);
   - the version resource (CompanyName, ProductName, FileVersion);
   - the certificate directory and the overlay size;
   - Detect It Easy's Denuvo, SecuROM, SafeDisc, StarForce, VMProtect and Arxan heuristics, as hints only
     (compat-29, compat-31, compat-59).
6. **Ranking** (§8.2), **graphics and backend** (§8.3), **override risk** (§8.4), **verdict** (§8.5).
7. **Output:** a JSON object with schema `bottlesmith.inspect/1` (§8.6), plus a five-line human summary.

### 8.2 Main-executable ranking (`data/main-exe.json`)

| Signal | Score | Source |
|---|---|---|
| GOG primary play task | +100 | compat-34 |
| EOS `Settings.json` protected executable | +90 | compat-24 |
| An engine layout rule matches (for example a `{stem}_Data/` sibling, or `*/Binaries/Win64/*-Win64-Shipping.exe`) | +40 | compat-15, compat-16 (data entries) |
| GUI subsystem | +20 | compat-39 |
| x86-64 | +15 | compat-39 |
| Imports a graphics API, or a DLL from the same folder that does | +10 | compat-39 |
| ProductName or stem resembles the folder name | +10 | design |
| Top level of the tree | +5 | design |
| Name matches `unins*`, `*setup*`, `install*`, `*crash*`, `*report*`, `*redist*`, `vc_redist*`, `dxsetup*`, `*prereq*`, `*server*`, `*editor*` or `start_protected_game` | −80 | design, compat-24 |
| Console subsystem | −50 | design |
| Inside a redistributable folder | −30 | compat-38 |

"Launcher" in a name is never a demotion on its own. If the top score leads the next by less than 15, the result
is ambiguous: an interactive run asks, and a non-interactive run exits 22 with `choices`.

### 8.3 Graphics, bitness and backend (`backend: auto`)

The API set is the union of graphics imports and delay imports of the main exe and of the DLLs it imports from the
same folder, one level deep. The names checked are d3d8, d3d9, d3d10, d3d10_1, d3d11, d3d12, dxgi, ddraw,
opengl32 and vulkan-1 (compat-39). For an engine whose player DLL imports several of these, the result is
reported as candidates with reasons, not as a verdict.

> **Amended (D-40, build-103):** the same files' data is also scanned for these DLL names, which marks DLLs
> loaded by name at run time (`how: named`). A named Direct3D 11 or 12 counts for the table below only when no
> import already settles the generation.

| Condition | Engine | Backend |
|---|---|---|
| 64-bit; D3D12 or D3D11; GPTK imported | `<rt>+<gptk>` | d3dmetal |
| 64-bit; D3D12 or D3D11; no GPTK | `<rt>+none` | D3D12 → vkd3d (builtin); D3D11 → DXVK natives in `system32` with `d3d11,d3d10core=n,b` and never dxgi (perf-r03, perf-n09); recipe marked `provisional` |
| Imports `d3d10.dll` or `d3d10_1.dll` | `<rt>+none` | DXVK, because Apple's d3d10 has 2 exports (gptk-43) |
| D3D9, D3D8, ddraw or OpenGL | `<rt>+none` | wined3d (OpenGL 4.1 on macOS; warn about performance, stores-17) |
| 32-bit main exe | `<rt>+none` | DXVK x32 for D3D10/11 (perf-n09), else wined3d. D3DMetal has no i386 DLLs (gptk-42) |
| ARM64 PE, 16-bit or DOS | — | 38 |
| No graphics import found, 64-bit | `<rt>+<gptk>` if imported | d3dmetal, recorded as a guess |

`backend=dxmt` exists only when named explicitly. It is experimental and never picked by `auto` (unity-18,
unity-47, stores-18). `backend=wined3d` and `backend=dxvk` can also be forced per game. A Unity title takes the
generic D3D11 row, which gives D3DMetal (unity rec 3); nothing in the code is Unity-specific. The demo's player
reaches that row through the names in its data, not through an import (build-103). Engine data never
disables `d3d12` for Unity players (`never_disable`, unity-53).

### 8.4 DLL override risk

The candidate runtime loads non-Microsoft DLLs from the game folder native-first (compat-19, compat-42). The
scanner reports every d3d8, d3d9, d3d10, d3d10_1, d3d10core, d3d11, d3d12 and dxgi DLL in the folder that either
has a CompanyName not starting with "Microsoft" or has no version resource (compat-47, compat rec 6). A DXVK or
ReShade proxy counts.
- With the d3dmetal backend, the recipe sets those names to `b` through `AppDefaults\<exe>\DllOverrides`.
- Files are never deleted or renamed.
- **SPIKE: A3, B7** check both halves of this rule on the hardware.

### 8.5 Verdict tiers (shown before any bottle exists; compat rec 3)

| Tier | Markers | Effect |
|---|---|---|
| **blocked** | Riot Vanguard (store id or exact title, compat-25); EA Javelin `EAAntiCheat.Installer.exe` (compat-26); Ricochet `Randgrid.sys` (compat-26); an AWACY "Denied" entry matched by Steam or Epic id (compat-01, inference) | exit 35 before any bottle; no bypass suggested |
| **online-broken** | EAC (`start_protected_game.exe` plus `EasyAntiCheat/`, `EasyAntiCheat*.dll`), BattlEye (`BEService*.exe`) (compat-11, compat-21, compat-23) | warn; continue only for offline modes the developer ships |
| **per-title** | GameGuard (`gameguard.des`), XIGNCODE3 (`*.xem`, `xhunter1.sys`), mhyprot, Denuvo Anti-Cheat, ACE, NetEase, FACEIT (compat-27, compat-43) | warn and show the AWACY status labelled "Linux status" (compat-02); never block |
| **needs-store** | SteamStub `.bind`; `steam_api*.dll` without a `goggame-*.info`; `uplay_r1_loader*`/`upc_r2_loader*`; EA `__Installer/installerdata.xml` or `Core/Activation*.dll`; `Rockstar-Games-Launcher.exe`; `.build.info`; `.egstore/`; the SteamDB [Launcher] list (compat-36, compat-54) | offer the store route (§12) |
| **info** | `goggame-*.info`, `Galaxy*.dll` (compat-51), VAC, VMProtect, Arxan, SecuROM, SafeDisc, Denuvo Anti-Tamper hints | shown; for Denuvo, a warning about 5 activations per 24 h, and bottles are never rebuilt needlessly (compat-30) |

Rules for verdicts:
- An AWACY match by name only is a warning that asks the user to confirm, never a block.
- AWACY data describes Linux only, so it is labelled that way and never called a macOS verdict (compat-02).
- `steamapps/appmanifest_*.acf` outside the given folder is never read (compat open question 8).
- Wiki ratings (AGW, PCGW) are never bundled. Notes such as "Requires bypassing Easy Anti-Cheat" are shown as
  "not supported by bottlesmith" (compat-44, compat rec 2).
- A GOG build that ships Steamworks DLLs next to a `goggame-*.info` is "info", not "needs-store": a GOG build ran
  with no Steam client present (unity-50, compat-33).

### 8.6 Output fields

`input{received,resolved,readings_tried}`, `kind` (folder, installer or exe), `installer{type,evidence,parts}`,
`candidates[{relpath,machine,pe,subsystem,score,reasons,imports,delay_imports,exports,clr,version}]`, `main_exe`,
`graphics{apis,agility_sdk,proxy_dlls}`, `engine[{name,rule,evidence,version}]` (the version comes from the
engine DLL's FileVersion, unity-28), `redists`, `markers{anticheat,drm,store,launchers}`,
`awacy{match,by,status,meaning:"Linux"}`, `verdict{tier,reasons}`, `backend{recommended,engine,why}`, `bitness`,
`plan_preview{copy_bytes,same_volume,free_bytes}`, `limits{files_scanned,truncated}`.

---

## 9. Settings schema

**Scope:**
- **launch:** environment variables for the game process only, set by the launcher. They are never bottle-wide,
  so Steam and launcher helpers do not inherit them (stores-21).
- **exe:** registry values under `HKCU\Software\Wine\AppDefaults\<exe>`.
- **bottle:** prefix-wide.

"Unset" means not exported, so the component's own default applies. Each `D3DM_*` key is offered only if its name
was found in the imported D3DMetal binary (§6.3). `game set` changes **one key per invocation** and records
before and after in the ledger.

| Key | Scope | Writes | Default | Values / notes | Facts |
|---|---|---|---|---|---|
| `engine` | game | the bottle's engine pin | `default` | `default` or an engine id; switching follows §6.5 | — |
| `backend` | exe | engine choice, DXVK/DXMT DLLs copied into `system32`, `AppDefaults\<exe>\DllOverrides` | `auto` (§8.3) | auto, d3dmetal, dxvk (`d3d11,d3d10core=n,b`, never dxgi), wined3d, dxmt (experimental: `dxgi,d3d11,d3d10core=n,b` plus `winemetal`) | perf recs, perf-r03, perf-n09, perf-n10 |
| `hud.enabled` | launch | `MTL_HUD_ENABLED=1`; off means unset | off | the HUD shows GPTK counters, MetalFX state and frame interpolation | perf-01, perf-03, perf-n13, perf-39 |
| `hud.log` | launch | `MTL_HUD_LOG_ENABLED=1` (needs the HUD) | off | where its output goes is open. **SPIKE: B10** | perf-01 |
| `hud.elements`, `hud.scale`, `hud.opacity`, `hud.alignment` | launch | `MTL_HUD_ELEMENTS`, `MTL_HUD_SCALE`, `MTL_HUD_OPACITY`, `MTL_HUD_ALIGNMENT` | unset | — | perf-02 |
| `d3dmetal.max_fps` | launch | `D3DM_MAX_FPS=<int>` | unset | an integer (inferred from the parsers D3DMetal imports). **SPIKE: B10** | gptk-36, perf-n15 |
| `d3dmetal.raytracing` | launch | `D3DM_SUPPORT_DXR=1` or `0` | unset (on for M3 and later, so on for the M6) | on, off, default | gptk-36, perf-07 |
| `d3dmetal.metal4` | launch | `D3DM_MTL4=0`, or unset | unset (Metal 4 on macOS 27) | off selects Metal 3, a diagnostic fallback | gptk-36, perf-07 |
| `d3dmetal.metalfx` | launch + bottle files | `D3DM_ENABLE_METALFX=1`; copy `nvngx.dll` and `nvapi64.dll` from the engine into `system32` (the Read Me step, reversible); `nvapi64=""` in AppDefaults for launcher helpers | off | only for games that offer DLSS; macOS 26 or later | gptk-15, gptk-36, perf-09, perf-n12, stores-19 |
| `d3dmetal.frame_generation` | launch | `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal` | off | **experimental**: reported to end the WindowServer session on 4.0b2. The tune skill warns first, and the CLI needs `--experimental` | perf-12, perf-13, rt-24; the DLSS-G mapping is unverified (gptk-48) |
| `d3dmetal.libd3dshared_path` | bottle | `CX_APPLEGPTK_LIBD3DSHARED_PATH=<engine>/Libraries/Wine/lib/external/libd3dshared.dylib` | off (as measured) | **SPIKE: B8** | rt-24, rt-43, perf-30 |
| `cpu.advertise_avx` | launch | `ROSETTA_ADVERTISE_AVX=1`; off means unset, never `0` | unset (Apple's Read Me default, and what spike B ran with) | it publishes CPUID only; AVX-512 is unsupported. **SPIKE: B10** A/B | gptk-36, perf-14 to perf-16 |
| `sync` | bottle | `WINEMSYNC=1` on every wine, wineboot, reg and wineserver call, or unset; `wineserver -k` before a change | none (what spike B ran with, judge-17) | msync, none. **SPIKE: A4, B8** may make msync the default | perf-18 to perf-20 |
| `windows.version` | exe | REG_SZ `Version` under `AppDefaults\<exe>` | inherit (win10) | ntdll names: win11, win10, win81, win8, win7, vista, winxp… | perf-25, perf-n08, stores-10 |
| `windows.build` | bottle | `winecfg /v <name>`, then HKLM `…\Windows NT\CurrentVersion` CurrentBuild and CurrentBuildNumber | inherit | takes effect only when no HKCU `Version` is set | perf-n08, gptk rec 12 |
| `dll_overrides.<dll>` | exe | REG_SZ under `AppDefaults\<exe>\DllOverrides` | none | `n`, `b`, `n,b`, `b,n`, or `""` to disable; never a global `WINEDLLOVERRIDES` (children inherit it) | perf-21, rel-06, stores-21 |
| `display.high_resolution` | bottle | `Mac Driver\RetinaMode=y` plus `LogPixels`=192 (DWORD) under `HKCU\Control Panel\Desktop` | off | prefix-wide by Wine's design | perf-26, perf-27 |
| `display.capture_fullscreen` | exe | `AppDefaults\<exe>\Mac Driver\CaptureDisplaysForFullscreen=y` | off | — | perf-26 |
| `input.option_as_alt`, `input.command_as_ctrl` | exe | `Left/RightOptionIsAlt`, `Left/RightCommandIsCtrl` | off | — | perf-26 |
| `launch.args`, `launch.workdir` | launch | appended argv; cwd | from inspection and engine data (for example windowed `-screen-fullscreen 0 -screen-width W -screen-height H` and `-logFile <path>` for Unity players) | a list | unity-25, unity-40 |
| `debug.level` | launch | `WINEDEBUG`; diagnose adds `GST_DEBUG=WINE:4` with `GST_DEBUG_FILE` in the run folder | normal (`fixme-all`) | quiet (stderr to /dev/null turns Wine logging off), normal, diagnose | perf-28, unity-37 |
| `debug.metal_validation` | launch | `MTL_DEBUG_LAYER=1` plus `MTL_DEBUG_LAYER_ERROR_MODE=nslog`; optionally `MTL_SHADER_VALIDATION=1` with `MTL_SHADER_VALIDATION_REPORT_TO_STDERR=1` | off | the default error mode asserts on the first error | perf-n03, perf-37 |
| `debug.gpu_capture` | launch | `MTL_CAPTURE_ENABLED=1` plus `D3DM_DXIL_PROCESS_DEBUG_INFORMATION=1`, then `/usr/bin/gpucapture` | off | — | perf-37, gptk-35 |
| `dotnet.wxe_off` | launch | `DOTNET_EnableWriteXorExecute=0` | on, as CrossOver sets it on every launch | on, off | judge-09 |
| `media.disable_gst_bytestream` | bottle | DWORD `HKCU\Software\Wine\MediaFoundation\DisableGstByteStreamHandler=1` | unset | a diagnostic toggle only (Wine 10.0 calls the FFmpeg path experimental) | unity-11, unity-52, unity rec 7 |
| `share.<folder>` | bottle | rewrites `user-dirs.dirs` and re-links one shell folder to the real home folder | off | Documents, Downloads, Desktop and so on; recorded; warns that macOS may ask for access | judge-06, plat-36 |

---

## 10. Recipes and launchers

### 10.1 Recipe schema (`bottlesmith.recipe/1`, JSON)

```json
{
  "schema": "bottlesmith.recipe/1",
  "id": "example-game",
  "title": "Example Game",
  "source": {"kind": "folder", "store": "gog", "store_ids": {"gog": "<product id>"},
             "fingerprint": {"main_exe": "Example Game.exe", "main_exe_size": 0, "main_exe_sha256": "<sha256>",
                             "file_count": 0}},
  "install": {"mode": "copy", "installer": null},
  "engine": {"use": "default", "min_runtime": "winecx-gptk-4.8.3", "min_gptk": "4.0b3", "requires": ["d3dmetal"],
             "tested_with": "winecx-gptk-4.8.3+4.0b3-33039000000000-1"},
  "bottle": {"windows_version": "win10", "sync": "none", "isolation": "strict", "deps": []},
  "launch": {"exe": "Example Game.exe", "workdir": ".",
             "args": ["-screen-fullscreen", "0", "-screen-width", "1280", "-screen-height", "720"],
             "log_args": ["-logFile", "{logdir_win}\\Player.log"]},
  "settings": {"backend": "auto", "hud.enabled": false},
  "dll_overrides": {},
  "fixes": [{"id": "boot-videos-aside", "op": "move-aside", "from_glob": "<Game>_Data/StreamingAssets/bootup/*",
             "applied": false, "files": [], "reason": "signature video-decode-missing + black screen reported"}],
  "verdict": {"tier": "info", "markers": ["goggame info", "steam_api64.dll next to a GOG info file"]},
  "verification": {"d3dmetal_proven": true, "window_seen": true, "main_menu": "unconfirmed",
                   "checked_on": {"macos": "27.3", "runtime": "winecx-gptk-4.8.3", "gptk": "4.0b3 (33039000000000-1)"}},
  "provisional": null,
  "history": [{"at": "2026-11-18T19:30:00Z", "change": "launch.args=windowed 1280x720", "result": "kept",
               "evidence": "window visible at t+75 s"}]
}
```

The values are illustrative. The real file is generated by `port`, `game set` and `game confirm`, never written by
hand in code, and nothing in the code names the example game.

**Where recipes live:**
- `<root>/games/<id>/recipe.json` is the active copy, rewritten after every kept change.
- `<repo>/recipes/<id>.json` holds curated, shareable copies, added only after `recipe validate` passes and a
  person reviews them.
- `port` looks for a curated recipe matching the main exe's name, size and sha256, and shows "a recipe exists for
  this game" in the plan.
- Machine-local data (source path, bottle id, launcher path) lives only in `games/<id>/local.json` and is never
  exported.

**Validation** (`recipe.py`, also run by the repo scan). It fails with 97 on the CLI and fails the repo scan. Unknown
keys are refused, and so are:
- any unix absolute path, `~`, `$HOME` or `/Users/`;
- a drive path other than `C:\Games\<Folder>` or a `%USERPROFILE%`-relative one;
- `C:\users\<name>` for any name other than `crossover` or `Public`;
- e-mail addresses, and URLs with query strings;
- keys named password, token, secret, cookie or session;
- high-entropy strings outside the `*sha256` fields;
- file contents of any kind (names, sizes and hashes only);
- files larger than 64 KB.

> **Amended (D-46):** the first rule now reads: a unix path of two or more parts; a `~` that starts a word with `/`
> or the end of the text right after it (`~/Games`, or the last character of `Game ~`); `$HOME` or `${HOME}` at the
> start of a word; and anything under `/Users`, `/home`, `/private`, `/Volumes` or `/var/folders`, also with
> backslashes after it (`/Users\<name>`). A word starts the text or follows a space, a quote, `=`, `(`, `,` or `;`.
> A one-part `/word` is a Windows switch, which a GOG play task's arguments may hold (compat-34), unless it holds
> `~` or `$HOME`. Any other `~` passes, such as one between words (`Game ~ Edition`).

**File fixes are data.** Engine data (`data/engines.json`) defines the fixes an engine allows, such as the generic
`move-aside` op with a glob. The code applies them generically. A fix moves files into
`bottles/<id>/disabled/<fix-id>/` with a sha256 manifest and never renames in place. PCGamingWiki says renamed boot
videos still play (unity-06). `game fix <id> revert` restores only when the hashes match (unity rec 4).

### 10.2 Launcher (a double-clickable `.app`)

**Bundle** (`~/Applications/Bottlesmith/<Title>.app`, or `--dir`; an existing path that bottlesmith does not own
is never overwritten, 94):
- **`Contents/MacOS/launcher`:** the stub from `launcher/stub.c`, about 45 lines of C using CoreFoundation and
  `posix_spawn`. It is built once at setup (§3.1) and copied byte-for-byte into every bundle. The judge compiled
  it today with `-Wall -Wextra -Werror` (judge-15). Its behaviour:
  1. Read `BottlesmithTool` and `BottlesmithGameId` from its Info.plist.
  2. If the tool is not executable, show a CFUserNotification alert ("bottlesmith is missing or was moved. Run
     ./setup in your bottlesmith folder; your games are safe.") and exit 93.
  3. Otherwise `posix_spawn` `<tool> game launch <id> --from-launcher`, **wait for it**, and return its exit
     status.

  The bundle's own code therefore stays the parent and the responsible process for privacy prompts (inference;
  **SPIKE: A5**).
- **`Contents/Info.plist`:**
  - `CFBundleIdentifier local.bottlesmith.<id>` (a non-registrable prefix, so it impersonates no organisation),
    `CFBundleName <Title>`, `CFBundleExecutable launcher` and `CFBundlePackageType APPL`;
  - `LSApplicationCategoryType public.app-category.games`;
  - `LSSupportsGameMode true`, whose effect through Wine's re-exec is untested (perf-38);
  - `LSMinimumSystemVersion 15.0`;
  - `LSUIElement true`, so the waiting stub adds no second Dock icon. **SPIKE: A5**;
  - `NSMicrophoneUsageDescription`, `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription`. Without a
    usage key, macOS kills an app that asks for the microphone (plat-37), and the CrossOver-patched Wine asks for
    it itself (plat-46). Whether TCC reads this plist for a Wine child process is unverified;
  - `BottlesmithTool` (`<root>/bin/bottlesmith`), `BottlesmithGameId` and `BottlesmithRoot`.
- **`Contents/Resources/AppIcon.icns`:** extracted best-effort from the exe's `RT_GROUP_ICON` with `sips` and
  `iconutil` (base OS). If that fails, a generic icon is used. No binary is ever committed.

> **Amended (D-43, DOC-03; build-150):** when `<Title>.app` in the launcher folder is another game's gameport
> launcher, the bundle is `<Title> (<id>).app`; anything else in the way is still 94, and a conflict says whose
> launcher is there. Behaviour step 2 also covers a tool that cannot run: the root's `bin/gameport` pointer outlives
> a moved or deleted checkout, and sh then exits 126 or 127, so for either code the launcher shows the same alert
> and exits 93 (`launcher/launcher.c`; Appendix C predates this).

**Signing and stability:**
- `codesign --force -s - <app>`, then `codesign --verify --strict` (works without the CLT, plat-43).
- The bundle is **never modified afterwards**. An ad-hoc designated requirement is a cdhash, so any change resets
  the microphone, Local Network and Screen Recording grants (plat-39, plat-45).
- Settings live in the bottle and recipe; the launcher only knows the tool path and the id.
- `launcher rebuild` is offered only when the root, title or icon changes, and it warns that macOS permissions
  will reset.

**No quarantine:** the bundle is built locally, so Gatekeeper does not prompt (plat-25). XProtect still scans it
on first open (plat-50). A bundle copied from another Mac would be quarantined and rejected as ad-hoc code
(plat-24), so the docs say to rebuild it instead. `launcher verify` checks the signature, quarantine and tool
path.

**Run flow (`game launch <id> --from-launcher`):**
1. **Preflight**, under 1 s. Each failure becomes an alert:
   - Rosetta present (12; the text says macOS upgrades can remove it, plat-16);
   - the engine exists and its key files match the manifest (53, 90);
   - GPTK present when the recipe requires d3dmetal (13);
   - the bottle is ready and not locked (91, 92);
   - the isolation invariant holds;
   - free disk space;
   - if the macOS build changed since the last run, a notice that the first start may take about 2 minutes while
     Rosetta translates the libraries again ([spike]).
2. **Start the game** from its unix working folder with the §7.3 environment plus the game's settings, under a
   shared bottle lock.
3. **Alerts** use `/usr/bin/osascript` with the text passed as `argv`, never interpolated into AppleScript
   (minimal §10.2). They have three buttons:
   - **Show Log** (`open -R <log folder>`);
   - **Copy Help Command**, which copies `cd <repo> && claude "/bottlesmith-troubleshoot <id>"` with `pbcopy`, so
     no Apple Events and no Automation prompt are needed (exp-15);
   - **OK**.
4. **After the game exits:** `wineserver -w` (with a timeout), the signature scan (§11.2), and the D3DMetal cache
   listing (§4.3). If the game ran for less than 30 s or a failure signature matched, an alert offers the
   diagnosis.

> **Amended (CR-03, D-47):** the preflight starts with the desktop (Aqua) session (26), for every launch mode, since
> a game window cannot open over SSH (rel-15). With `--from-launcher` the shared lock of step 2 is held until the
> game and its wineserver exit, so a change made meanwhile is 92 (§2.4, amended).

**Quitting:** `game stop` sends `wine taskkill /im <exe>`, which is WM_CLOSE; the example game quit within 1 s
([spike]). After a timeout comes `wineserver -k`.

**Logs** go to `bottles/<id>/logs/<UTC>/`, with `latest` pointing at the newest run:
- `launch.json`: argv, engine, settings hash, environment keys only (values of user variables redacted), timings,
  exit;
- `wine.log`: stderr;
- `game.log`: the engine log, when engine data defines a log switch (unity-40);
- `windows.txt` (gp-winlist) and `ps.txt`;
- `vmmap.txt`, in diagnose and test runs;
- `gst.log` and `d3dmetal-syslog.txt`, in diagnose runs.

---

## 11. Diagnosis

### 11.1 Capture

- **Normal launch:** stderr to `wine.log` with `WINEDEBUG=fixme-all` (perf-28), plus the engine log.
- **`--diagnose`**, used for the first launch and for troubleshooting, adds:
  - `WINEDEBUG=<exe>:+loaddll,+timestamp,+pid` (perf-28);
  - `GST_DEBUG=WINE:4` with `GST_DEBUG_FILE=<run>/gst.log` (unity-37, unity rec 5);
  - `vmmap -w <pid>`, gp-winlist and `ps` at t+30 s and t+90 s (perf-31, stores-45);
  - `/usr/bin/log show --style compact --start <t0> --predicate 'category == "D3DMetal"'` at the end. The full path
    is used because zsh's `log` builtin shadows the tool (perf-n16). An empty result proves nothing: spike B's
    clean runs logged nothing there ([spike], gptk rec 11).
- **Process scoping:**
  - Use the PIDs bottlesmith spawned.
  - For the bottle as a whole, use its own wineserver: a `wineserver -k0` probe (stores-27), `wine tasklist /FO
    CSV` (stores-29) and gp-winlist.
  - Never scope by environment through `ps` (exp-14), and never use `tasklist /fi WINDOWTITLE` (stores-29).
- **Privacy:** everything stays on this Mac, and there is no telemetry. The README says that D3DMetal itself links
  CoreAnalytics and holds a usage-statistics event, governed by the system's analytics setting (perf-n14; the
  purpose is inferred).

### 11.2 Known-failure signatures (`data/signatures.json`; each has a fixture log and a Tier A test)

| ID | Where / match | Meaning | The one next change | Facts |
|---|---|---|---|---|
| `rosetta-missing` | `Bad CPU type in executable` | Rosetta is gone, for example after a major upgrade | `./setup` (code 12) | plat-16, plat-18 |
| `msync-mismatch` | `Server is running with WINEMSYNC but this process is not` / `Failed bootstrap_look_up` | mixed sync settings (a bottlesmith bug) | `wineserver -k`, relaunch with the bottle's setting | perf-19 |
| `gptk-dlopen` | `Failed to dlopen D3DMetal` | the unix bridges are copies, not symlinks | `gptk verify --repair` (re-assemble the engine) | rt-21 |
| `dll-init-failed` | `c0000142` on the D3DMetal DLLs | the runtime lacks the dispatcher export | use a gated runtime | rt-03, rt-38 |
| `unwind-unsupported` | `calling personality routine in system library not supported yet` | upstream Wine without CrossOver's unwind support | use a gated runtime | rt-45 |
| `d3dm-no-drawable` | `Failed to get drawable for HWND` | D3DMetal got no surface | windowed launch arguments from engine data; `D3DM_NO_WINDOW` is not supported | gptk-40 |
| `d3dmetal-fatal` | `[D3DMetal:FATAL` in stderr or the system log | a fatal D3DMetal error | `d3dmetal.metal4=off`, then backend dxvk | perf-31, perf-07 |
| `wined3d-no-d3d11` | `D3D11CreateDevice` E_FAIL on builtin wined3d | macOS OpenGL 4.1 cannot do D3D11 | backend d3dmetal (or dxvk) | [spike], stores-17 |
| `missing-dll` | `Library <X> (which is needed by <Y>) not found` | a runtime DLL is missing | `game deps <id> add <mapped verb>` (for example `VCRUNTIME140` → vcrun2022) | judge-11 |
| `clr-no-mono` | `mscoree.dll not found, IL-only binary` | a .NET Framework exe without wine-mono | `runtime verify --deep` (wine-mono ships in the runtime) | judge-11, rel-18 |
| `delayload-disabled` | `c06d007e` | a delay-loaded DLL was disabled (for example d3d12 for a Unity player) | remove that override | unity-53 |
| `proxy-dll-native` | `+loaddll` shows a game-folder d3d11 or dxgi loaded "native" while the backend is d3dmetal | a proxy DLL (DXVK, ReShade) wins native-first | `dll_overrides.<dll>=b` | compat-19, compat-42 |
| `video-decode-missing` | window up, mf DLLs loaded, and no `autoplug_select_cb: Using` line or a GStreamer bus error | the media pipeline failed (black screen with a cursor) | (1) `selftest media`; (2) backend d3dmetal if on dxvk or dxmt; (3) the engine's reversible boot-video fix | unity-01 to unity-06, unity rec 3 to rec 5 |
| `mf-stub` | `fixme:mfplat:mfsource_CreatePresentationDescriptor` | the stub media-source path | confirm the GStreamer path, then the boot-video fix | unity-02 |
| `unity-null-shared-handle` | `Got null handle from IDXGIResource::GetSharedHandle` | shared-texture video unsupported on this backend | backend d3dmetal | unity-16, unity-18, unity-19 |
| `metal-validation-assert` | a Metal debug-layer assertion | validation in assert mode | `MTL_DEBUG_LAYER_ERROR_MODE=nslog`, or validation off | perf-n03 |
| `mic-denied` | `Microphone/audio capture permission was denied.` | a TCC denial | Privacy & Security > Microphone (hands-on) | plat-46 |
| `gatekeeper-block` | Wine killed at exec; quarantine on runtime files; spctl rejects | a quarantined runtime file | `runtime verify --repair` (re-verify, then clear quarantine on verified files only) | plat-25, plat-26, rt-49 |
| `steam-required` | an early exit, `steam_api*.dll` without a GOG info file, or `SteamAPI_Init` failure text | the game wants Steam running | the store route (§12) | compat-33, unity-31 |
| `anti-cheat-exit` | EAC or BattlEye markers plus an early exit | the anti-cheat refuses | stop and explain; no bypass | compat rec 3, compat rec 4 |
| `no-window` | process alive at 60 s, no visible window | a hidden or stuck window | windowed arguments, then `display.capture_fullscreen` | stores-31 |
| `first-run-translation` | more than 60 s to the first window right after an engine install, with no error | Rosetta translating the 231 GStreamer plugins | none; wait (setup's warm-up normally prevents it) | [spike], unity-60, unity-x02 (the corrected framing) |
| `steam-webhelper-loop` | `webhelper crashing too often, stopping restart`; a rising `-startcount` | Steam's CEF crash loop | the next retry-ladder rung (§12) | stores-32 |
| `steam-tos-assert` | `No control data returned even though we asked for TOS?` | the 4.8.3 networking bug | an opt-in pin of 4.8.4-beta.1 | stores-23 |
| **anti-signature** `unity-enlighten-tail` | the engine log ends at `Setting up \d+ worker threads for Enlighten` | normal for that player; **never** a trigger on its own | — | unity-43 |

### 11.3 One change at a time

1. **Collect:** `game launch <id> --diagnose`, then `game diagnose <id>`. It sorts the evidence into proven-good
   signals (window seen, D3DMetal mapped, no failure signature) and matched signatures, in a fixed priority order,
   and returns `{symptom, matched, proposed_change}` with **at most one** proposed change.
2. **Approve:** the user approves through the skill (AskUserQuestion) or applies it by hand.
3. **Apply:** `game set`, `game fix … apply` or `game deps … add`. Each writes a ledger entry
   `{at, kind, key, before, after, undo, reason, result: "pending"}`. A new change is refused (94) while an earlier
   one still has no verdict, so changes never stack.
4. **Re-run** with the same capture, then compare: process alive, visible window, D3DMetal proof, and the user's
   answer about the screen.
5. **Keep or undo.** Better means `result: kept`, also written into the recipe's history. The same or worse means
   `game undo <id>`, with the result recorded.
6. **Stop** on success, after 5 rejected changes, or when the ladder runs out. In those last two cases:
   - the recipe status becomes `not-working`;
   - the evidence bundle path is printed;
   - the optional next routes are listed: F3 CrossOver for owners, and AWACY or AGW notes as facts only;
   - anti-cheat or DRM bypasses, Microsoft media DLLs and Steam downgrades are **never** proposed (compat rec 4,
     unity rec 6, stores-16).

> **Amended (D-41):** in step 5, a change that is kept but was not about the main menu (a tuning change, or a fix
> for another problem) is `game confirm <id> --keep`, which leaves the recipe's main-menu verdict and status as they
> are. An undo that restores a snapshot needs the typed id or `--confirm <id>` (20), and its result names the
> snapshot that keeps what it replaced (`kept_as`); undoing a setting or a file fix asks nothing.

The person is the oracle for "the main menu was reached" (`game confirm`). There is no generic machine signal for
it, and engine logs are engine-specific.

### 11.4 Proof that D3DMetal rendered

> Amended after the wave B review (D-31): game launches are proven by signal 2 alone (D3DMetal mapped in a
> process of the game), with signal 1 as extra evidence when an engine log provides it; `selftest` still needs both.

`selftest --require-d3dmetal`, `game launch --test` with the d3dmetal backend, and `doctor` all require both
signals, with no `D3DM_VENDOR_ID`, `D3DM_DEVICE_ID` or `D3DM_DEVICE_DESCRIPTION` set (perf-33):
1. The reported adapter is the identity on record for that GPTK version in `data/d3dmetal-identity.json`. For
   4.0b3 that is "AMD Compatibility Mode", vendor 0x1002, device 0x66af ([spike], perf-29).
2. `vmmap -w <pid>`, taken while frames are presented, lists `D3DMetal.framework/Versions/A/D3DMetal` ([spike],
   perf recs).

A Tier B negative control runs the same exe on the `+none` engine, which must report "Apple M6" with vendor 0x106b
and no D3DMetal mapping ([spike]). This proves the check can tell the two apart.

These are **not** proof: a mapped libd3dshared, "builtin" in `+loaddll` output (perf-30), and the presence or
absence of D3DM log lines ([spike], gptk rec 11). For an unknown future GPTK version, signal 1 relaxes to "differs from the
negative control", and signal 2 stays mandatory.

---

## 12. Store-client route (Steam first, best effort)

`bottlesmith store steam install` runs these steps, each journaled:

| Step | Action | Evidence of success | Code on failure |
|---|---|---|---|
| gate | the engine's runtime is winecx-gptk ≥ 4.8.3; on a Wine 7.7-based runtime it stops with a message | — | 100 (stores rec 1) |
| bottle | a dedicated `store-steam` bottle on the default engine, Windows 10 (stores-10), with `corefonts` (stores rec 2, stores-43), and the same isolation as games | bottle ready | 80, 82 |
| fetch | the fastly URL, then akamai and cloudflare; only the allowlisted sha256 is accepted; optionally `osslsigncode verify` with an explicit CRL policy and a signer containing `CN=Valve Corp.` (stores-01 to stores-04, stores-40, stores-46) | hash ok | 50, 51, 52 |
| install | `wine C:\bottlesmith\installers\steam\SteamSetup.exe /S` with a 10-minute timeout. The silent switch needs the user's EULA acceptance (25), or the user runs the installer window | `Program Files (x86)/Steam/steam.exe` (matched case-insensitively; the spike made `Steam.exe`) and `uninstall.exe` exist; the rc is ignored (0 here, 512 in Lutris; judge-17, stores-07) | 101, 86 |
| scoping | `AppDefaults` for steam.exe, steamwebhelper.exe, steamservice.exe, gameoverlayui64.exe and GameOverlayUI.exe: DXVK `d3d11,d3d10core=n,b` with the DXVK DLLs in the bottle's `system32`, never dxgi; `nvapi,nvapi64,nvngx=""` for the helpers; `d3d12=""` for the helpers only when the GPTK payload is deployed. Never a global override (stores-19 to stores-21, perf-r03) | `reg query` | 80 |
| first run | plain `steam.exe`, no `-silent` and no `-noverifyfiles`, with a 30-minute deadline (stores rec 6, stores-08, stores-15). The first start downloads well over 362 MB (stores-50) | the state machine below | 102, 86 |
| hygiene | only when no Steam process runs in the bottle: zero `HKCU\Software\Valve\Steam\ActiveProcess\pid` and delete htmlcache `Singleton*` and `*.lock` (stores-33, stores-48) | — | — |
| stop | `steam.exe -shutdown` only while Steam runs (with no client it starts a 3-4 minute verify, stores-48), then `wineserver -w` with a timeout, then `-k` (stores rec 11) | — | 86 |

> **Amended (LIC-05):** with `--silent --accept-installer-eula`, the install step first records the acceptance in
> `state/licenses.json` (kind `installer-eula`, the sha256 of the allowlisted SteamSetup.exe that runs, `via`
> flag), then runs `/S`.

**The detector follows the bottle, not the first PID.** In the main session's spike, the first process exited 42
while a relaunched `Steam.exe` kept running. Only a window titled "Steam" appeared in 2 minutes (judge-17, exp-11).

| State | Signal |
|---|---|
| `updating` | a visible window of class `BootstrapUpdateUIClass`, titled "Steam" (exp-11) |
| `webhelper` | `bin/cef/cef.win64/steamwebhelper.exe` exists, and `logs/webhelper.txt` has a new "Startup - webhelper launched" line (stores-32) |
| `signin` | a visible window with a non-empty rect whose title is one of the localised `SignIn_Title` strings read from the installed client's `steamui_*-json.js`, steady for 30 s, with no new "webhelper launched" lines and no "crashing too often" (stores-44, stores rec 8) |
| `signed-in` | the main window replaces the sign-in title, and `connection_log.txt` shows a "Logged On" state. Only state words are read; nothing is copied out (stores-32) |
| `crash-loop` | "webhelper crashing too often" → 102 |

**Outcomes:**
- Reaching `signin` exits **18**, because signing in is a user step. `store steam status` returns 0 once the state
  is `signed-in`.
- A blank or black window with no `signin` by the deadline walks the **retry ladder**, one rung per attempt,
  recording the rung that worked: `-cef-disable-gpu-compositing`, then `-cef-disable-gpu`, then `-no-cef-sandbox`
  (stores rec 9, stores-12, stores-13).
- **Never:**
  - the removed flags (`-noreactlogin`, `-cef-force-32bit`, `-cef-in-process-gpu`, stores-11) or Whisky's
    environment variables (stores-28);
  - a steamwebhelper shim;
  - DevTools flags (stores-14);
  - downgrading Steam (stores-16);
  - copying macOS Steam's `config`, `registry.vdf` or `userdata` (stores-51);
  - reading or storing credentials.
- **Adopting a game:** `store steam adopt <appid>` (later phase) would make a recipe and launcher that hand
  `-applaunch <appid>` to the running client (stores-27).
- **Other stores** (GOG Galaxy, Epic, EA app, Battle.net, Ubisoft Connect) stay experimental and off the default
  path. CrossOver (F3) is recommended for them (stores rec 13). GOG offline installers go through the normal path
  flow.
- **SPIKE: A9, B13** decide whether this runtime reaches the sign-in window, with and without GPTK deployed.

---

## 13. Claude Code skills (`.claude/skills/`)

### 13.1 Rules shared by all skills

- **Names** are `bottlesmith-<verb>`: lowercase, the folder name equal to `name`, 64 characters or fewer
  (claudecode-13). They avoid bundled and built-in names (run, verify, doctor, simplify, review, code-review, init,
  status), the reserved `synced` and `anthropic-skills` (claudecode-38, claudecode-56), and Apple's `porting-*`
  skills (gptk rec 13).
- **Descriptions** are 1,024 characters or fewer, with no `<` or `>`: a capability sentence, then "Use when …"
  with the words users type (claudecode-11, claudecode-13, claudecode-35). There is no `when_to_use` field. The
  `argument-hint` is a quoted string, because YAML would read `[…]` as a list (inference); the lint checks it.
- **The CLI path** is always `"${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith"`. That path is substituted in both
  the body and `allowed-tools` (claudecode-18), and it works under `--add-dir`, where `${CLAUDE_PROJECT_DIR}`
  points elsewhere (claudecode-44).
  - The supported start is `claude` at the repo root. That is the only start that also loads
    `.claude/settings.json`, with its deny rules and hooks (claudecode-42, claudecode-43).
  - `doctor` warns when the repo path contains spaces or shell-special characters, because a quoted command may
    not match the pre-approval rules (claudecode open question 3).
- **`allowed-tools`** lists only exact subcommands, for example
  `Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith inspect *)`. It never lists `Bash(*)`, interpreters,
  destructive subcommands or licence flags. It is a convenience, not a boundary (claudecode-17, claudecode-20,
  claudecode-21).
- **Inline only**, never `context: fork`, so the skills can ask (claudecode-30). No `!` injection (claudecode-28,
  claudecode-45).
- **Asking:** the skill tells Claude to use AskUserQuestion explicitly whenever it needs an answer (claudecode-41).
  That keeps the turn, and probably the tool grant (claudecode-57, unverified).
- **Paths:** the user's text is passed unchanged as one single-quoted argument after `--`, with `'` written as
  `'\''`. The CLI does all reading of the game folder; Claude never uses Read, Glob or Grep on it (claudecode-32,
  claudecode rec 18).
- **Every call** uses `--json --non-interactive` and a Bash timeout of up to 10 minutes. The skill branches on
  `code`, shows `next_step.text`, and offers `choices` through AskUserQuestion.
- **Hands-on codes (10-26)** are explained in plain words. Steps that need a TTY, sudo or licence acceptance are
  handed to the user as one exact Terminal command (claudecode rec 6).
- **Bodies:** about 200 lines, with rules first, and details in `references/*.md` linked as "read X when Y"
  (claudecode-25 to claudecode-27). `references/exit-codes.md` is generated from `data/exit-codes.json`.

### 13.2 The five skills

**`bottlesmith-port`** (the main skill; user-only)

```yaml
---
name: bottlesmith-port
description: Takes a Windows game the user owns from a local folder or installer to a Finder launcher on this Mac, using Wine and Apple's D3DMetal. Inspects the given path read-only, gives an anti-cheat and DRM verdict, shows a plan, copies the game into an isolated bottle, launches it once, fixes problems one change at a time, and ends with a recipe, a launcher and how to start the game. Use when the user wants to port, install, set up or play a Windows game, .exe, GOG or Steam installer on the Mac.
argument-hint: "[game folder or installer path]"
disable-model-invocation: true
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith inspect *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith port *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game diagnose *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game set *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game undo *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game fix *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game deps *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game confirm *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game recipe *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game launcher *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith doctor *)
---
```

Rules first in the body:
- The path comes only from `$ARGUMENTS` (claudecode-24). If it is empty, ask with AskUserQuestion: "Which game?
  Choose Other and paste or drag its folder or installer here." **Never search, list or guess locations.**
- Stop at a `blocked` verdict (35). Never suggest anti-cheat or DRM bypasses.
- Copy by default; use `--in-place` only when the user asks for it.
- One change at a time. Never run setup, sudo, uninstall or delete, and never pass a licence flag.

Flow:
1. `inspect --json --non-interactive -- '<path>'`. Show the five-line summary and the verdict. On 30-34, explain
   the code. On 16 or 24, explain and ask. On 22, offer the `choices`.
2. `port --plan-only --json -- '<path>'`. Show the plan, then ask "Go ahead" (recommended), "Change something" or
   "Stop".
3. `port --yes --json -- '<path>'`.
   - On 13 or 14, give the Terminal command.
   - On 19, ask the user to finish the installer window, then run `port --resume <id>`.
4. `game launch <id> --test --diagnose --json` (a windowed first launch). Then ask "What do you see?": "Main menu",
   "Black screen", "It closed or crashed" or "Something else".
5. For anything but the main menu, run the §11.3 loop. Propose the one change from `game diagnose`, apply it on a
   yes, relaunch, then keep or undo.
6. On "Main menu", run `game confirm <id> --main-menu yes`, then `game launcher <id> create`, then `game recipe
   <id> --export`.
7. End with the recipe path, the launcher path, and how to start the game: "Double-click <Title> in
   ~/Applications/Bottlesmith, or run `bin/bottlesmith game launch <id>`."

**`bottlesmith-setup`** (user-only)

```yaml
---
name: bottlesmith-setup
description: Checks and repairs this Mac's bottlesmith environment (Command Line Tools, Rosetta 2, Homebrew, the pinned Wine runtime, Apple's Game Porting Toolkit libraries, the test programs and launcher stub) by running bottlesmith doctor, and gives the one Terminal command for anything that needs an admin password or a licence. Use when the user wants to set up, repair or check bottlesmith, Wine, Rosetta or GPTK on this Mac, or when a bottlesmith command failed with a setup or doctor error.
argument-hint: "[repair]"
disable-model-invocation: true
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith doctor *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith setup --dry-run *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith setup --check *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith selftest *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk find *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith uninstall --dry-run *)
---
```

The skill runs `doctor --json` and works on the first failing check only. The user runs `./setup` in their own
Terminal: auto mode blocks download-and-execute (claudecode-23), and sudo and licences are human steps. For
uninstall, the skill shows only the `--dry-run` plan and tells the user to run the real command.

**`bottlesmith-troubleshoot`** (Claude may invoke it; its changes are reversible and asked for first)

```yaml
---
name: bottlesmith-troubleshoot
description: Diagnoses a game set up with bottlesmith that will not start, crashes, shows a black screen, has no video or sound, or renders wrongly. Reads the last launch logs through the bottlesmith CLI, matches known failure signatures, proposes exactly one reversible change, relaunches, and keeps or undoes it based on the result. Use when the user reports a problem with a game or launcher installed through bottlesmith.
argument-hint: "[game id]"
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game diagnose *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game undo *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith doctor *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith selftest *)
---
```

Rules for the body:
- `game set`, `game fix` and `game deps` are **not** pre-approved. Each needs a yes through AskUserQuestion and
  then its own permission prompt.
- For an in-place game, the first step offered is "switch to a copy".
- Without an id, the skill runs `game list` and asks which game.

**`bottlesmith-tune`** (Claude may invoke it)

```yaml
---
name: bottlesmith-tune
description: Adjusts one performance or display setting at a time for a game set up with bottlesmith, such as the Metal HUD, a frame-rate cap, MetalFX upscaling for DLSS games, frame generation, ray tracing, AVX advertising under Rosetta, the Metal 3 fallback, sync mode, Windows version, high-resolution mode or DLL overrides, and records it in the game's recipe so it can be undone. Use when the user asks to make a bottlesmith game faster, smoother or sharper, cap its frame rate, show FPS, or undo a setting.
argument-hint: "[game id] [what to change]"
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game settings *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game history *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith game undo *)
---
```

The body offers only the §9 keys, flags the experimental ones, and asks before each `game set`, which needs its
own permission prompt. Before frame generation it gives the WindowServer warning (perf-13). Measurement uses
`metal-HUD:` log lines once **SPIKE: B10** shows where they go; until then the user reads the HUD.

**`bottlesmith-update`** (user-only)

```yaml
---
name: bottlesmith-update
description: Updates the toolkit side by side - imports a newer Game Porting Toolkit image the user downloaded, installs a newer pinned Wine runtime, proves with the D3D11 and D3D12 self-tests that D3DMetal renders, and switches or rolls back the default or one game at a time. Use when the user has a new GPTK download, wants a newer runtime, or wants to go back to the previous one.
argument-hint: "[path to the GPTK .dmg | list | rollback]"
disable-model-invocation: true
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk find *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk license *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk verify *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk use *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith gptk rollback *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith runtime list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith runtime use *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith runtime rollback *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith selftest *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith doctor *)
---
```

**Licence flow:**
1. `gptk license <dmg>` writes the text file and returns its path and sha256.
2. Claude quotes the licence scope (§2A) and gives the Terminal command
   `bin/bottlesmith gptk import '<dmg>'`. The user reads and accepts the licence there.
3. Claude then runs `gptk verify` and `selftest`, and switches one game at a time.

`gptk import`, `runtime install` (a download), and every `remove` are left to the user's Terminal.

### 13.3 Invocation control, deny rules, docs

- **User-only** (`disable-model-invocation: true`): port, setup and update (claudecode-15). Their descriptions
  leave Claude's context, so CLAUDE.md says "to port a game, the user runs `/bottlesmith-port <path>`".
- **Model-invocable:** troubleshoot and tune. "My game shows a black screen" then works in plain words, and every
  change is asked for first.
- **`.claude/settings.json`** holds deny rules only. They bind without trust, but only when Claude starts at the
  repo root, and they match command text only, so they are defence in depth (claudecode-07, claudecode-20,
  claudecode-42):
  - `Bash(*bottlesmith uninstall*)`, `Bash(*bottlesmith game delete*)`, `Bash(*bottlesmith gptk remove*)`,
    `Bash(*bottlesmith runtime remove*)`, `Bash(*bottlesmith store steam remove*)`;
  - `Bash(*--accept-gptk-license*)`, `Bash(*--agree-rosetta-license*)`, `Bash(*--accept-installer-eula*)`,
    `Bash(*--confirm *)`;
  - `Bash(sudo *)`, `Bash(*xattr -d*)`, `Bash(*xattr -c*)`, `Bash(*spctl *)`.

  Trade-off: these rules also stop the main session's own Claude runs from accepting the GPTK licence. That is
  intended: the user runs those commands.
- **The real guards** are in the CLI: the write guard; deletes only with a TTY confirmation or a user-typed
  `--confirm`; licences only at a prompt or by a user-typed flag; never writing the source folder.

**README.md** covers:
- **Quick start:**
  1. Copy or clone the folder.
  2. Download Apple's "Evaluation environment for Windows games" and leave it in Downloads.
  3. `./setup`.
  4. `claude` at the repo root, then `/bottlesmith-port <path>` (or drag the folder in).
  5. Double-click the launcher in `~/Applications/Bottlesmith`.
- **What you will be asked to do:** the hands-on codes from §5.3.
- **How it works:** one diagram of runtime + GPTK overlay → engine → bottle → launcher.
- **Limits:**
  - D3DMetal is x86_64 only and tied to Rosetta (rt-41, plat-19), and covers 64-bit D3D11/12 only (gptk-42);
  - the anti-cheat tiers;
  - Steam is best effort, and GPTK is a beta.
- **Troubleshooting:** one anchor per exit code (`#exit-NN`), plus `/bottlesmith-troubleshoot`.
- **Uninstall:** §4.5.
- **Legal:**
  - the GPTK licence scope quoted verbatim ("sole purpose of developing, testing, or evaluating video games", §2A,
    §2C, §2D; gptk-30 to gptk-32), with no legal advice;
  - no Apple files in the repo;
  - the runtime is fetched from upstream, with its LGPL source locations (rt rec 7);
  - THIRD_PARTY.md for the vendored MIT data;
  - no telemetry from bottlesmith, plus the D3DMetal analytics note (perf-n14).
- **Apple's source-level skills:** `/plugin marketplace add apple/game-porting-toolkit`, then
  `/plugin install game-porting-skills@game-porting-toolkit` (gptk-33).
- **Claude Code:** start `claude` at the repo root (claudecode-42); review the skills' `allowed-tools`, which
  apply in `-p` runs without trust (claudecode-06); minimum Claude Code version 2.1.311, the stable cask
  (claudecode-39).

**CLAUDE.md** is about 60 lines (claudecode-33, claudecode-34):
- **Commands:** `make verify`, `make verify-hw`, `bin/bottlesmith doctor`, `tools/fetch-dev-tools.sh`.
- **The user-only skills** and when to suggest them.
- **Invariants:**
  - never write a source game folder;
  - Apple files are never committed, modified or re-hosted;
  - writes only through `host.py`;
  - no sudo and no licence flags from Claude;
  - Python 3.9 stdlib and POSIX sh only;
  - `data/exit-codes.json` is the single source of truth.
- **Gotchas:**
  - llvm-mingw by absolute path (Homebrew's mingw-w64 owns the bare name, devtools-18);
  - `/usr/bin/log` in zsh (perf-n16);
  - GStreamer, XDG and DXVK cache variables;
  - one `WINEMSYNC` value per bottle;
  - `-isysroot` for the CLT's clang (judge-15).

---

## 14. Tests and verification

### 14.1 Entry points

- **`make verify`** is a thin wrapper around `tools/verify.sh`, which works without make. It runs, in order:
  `fetch-dev-tools` (pinned, sha256-checked into `.tools/`), `lint`, `unit`, `stage0`, `skills`, `docs`, `scans`.
  It stops at the first failing group and prints a summary. It needs no Wine, GPU, GPTK or game.
- **`make verify-hw`** is Tier B, local only:
  - build the test programs, then `bottlesmith selftest all --negative-control --json`;
  - with GPTK imported, the D3DMetal proofs;
  - optionally, an end-to-end `port` of `BOTTLESMITH_E2E_PATH=<folder>` given in an untracked local file. It
    compares the source's tree hash before and after.
- **`tools/py`** runs `"$(xcode-select -p)/usr/bin/python3" -I -B`, so developer tools never trigger the shim.

### 14.2 Tier A (CI and local)

| Group | Checks | Facts |
|---|---|---|
| lint | `shellcheck -s sh` on every shell file (`setup`, `bin/bottlesmith`, `tools/*.sh`, `tests/stage0/*.sh`); `/bin/sh -n` and `/bin/dash -n`; `shfmt -d -ln posix -i 2` with flags only; `ruff check` and `ruff format --check` with `target-version = "py39"`; `/usr/bin/python3 -I -m compileall -q src tools tests`; a test that imports only stdlib modules | devtools-01, devtools-05, devtools-08, devtools-11, devtools-40, judge-05 |
| unit | `tools/py -m unittest discover -s tests/unit` on `/usr/bin/python3` 3.9.6, and on the newest toolcache Python in CI. Every external command goes through `FakeHost`, which takes JSON scenarios (`argv_prefix`, rc, stdout, stderr, delay) with texts captured on this Mac or quoted in the topic files. File operations run on real temp folders, including roots that contain a space and non-ASCII characters | devtools-22, devtools-24 |
| stage0 | `tests/stage0/run.sh` runs `setup` under `/bin/sh`, `/bin/dash` and `/bin/bash` with `BOTTLESMITH_TEST=1` and a stub sysroot (`xcode-select`, `softwareupdate`, `arch`, `pkgutil`, `spctl`, `installer`, `sudo`, `curl`, `shasum`, `dseditgroup`) | plat-30 |
| skills | `tools/check_skills.py`: frontmatter fields on the 20-field allowlist, with warnings for non-spec fields; `name` equals the folder and matches the spec regex; description ≤ 1,024 characters, no `<`/`>`, contains "Use when"; `argument-hint` is a string; body under 500 lines; every `allowed-tools` entry is `Bash(${CLAUDE_SKILL_DIR}/../../../bin/bottlesmith <real subcommand> *)`; no destructive subcommand and no licence flag; the three user-only skills carry `disable-model-invocation: true`; no `context: fork` and no `!` injection; every `bin/bottlesmith …` line in a body parses against the real argparse tree. Plus `claude plugin validate .claude/skills` where `claude` is installed, which checks YAML only | claudecode-09, claudecode-13, claudecode-14, claudecode-25 |
| docs | `tools/check_docs.py`, grown from the 121-line prototype: relative links and anchors resolve; every exit code has `#exit-NN`; fenced `sh` blocks pass `/bin/sh -n`; JSON blocks parse; every `bottlesmith …` line parses against the CLI, flags included; the README exit-code table equals `help exit-codes --markdown`; external URLs only with `--online` | devtools-36 |
| scans | `tools/scan_repo.py`: `TODO`, `FIXME`, `XXX`, `HACK`, `stub`, `placeholder` and `NotImplementedError` in non-test code (its own pattern list allowlisted); unimplemented branches (an AST scan for bodies that are only `pass`/`...`/`raise NotImplementedError`, a subcommand without a handler or `--help` test, an exit code never raised or never tested, a Step without probe, apply and verify, a signature without a fixture, a settings key without a mapping and a test); tracked binaries (`git ls-files -z` content with NUL bytes or Mach-O, PE, ELF, zip, gzip or `koly` magic, and names like `D3DMetal*`, `libd3dshared*`, `*.dylib`, `nvngx*`, `*.exe`, `*.dll`, with no exceptions); secrets (private-key headers, `ghp_`, `github_pat_`, `AKIA`, `xox[abp]-`, `password\s*=`, `.env`); personal paths (`/Users/<name>/` other than `/Users/Shared`, `/home/<name>/`, `/private/var/folders/`, e-mail addresses, and locally the literal values of `$HOME` and `$USER`) | spec |

**Required failure paths.** The test names are the contract.

| Test | Scenario (stubbed) | Expected |
|---|---|---|
| `test_no_rosetta_noninteractive` | `arch` rc 1 "Bad CPU type in executable" (plat-18) | 12; nothing installed |
| `test_no_rosetta_install_fails` | the above plus the flag; softwareupdate rc 1 | 41; the journal shows the failed step |
| `test_no_rosetta_at_launch` | launcher preflight | the code-12 alert text; the game is not started |
| `test_sudo_needs_password` | `sudo -n true` rc 1 "a password is required" (plat-33) | 10 |
| `test_not_admin` | `dseditgroup` rc 67 (plat-34) | 46 |
| `test_no_clt` | `xcode-select -p` rc 2; python3 prints "xcrun: error: missing DEVELOPER_DIR path" | stage 0 non-interactive 11; `bin/bottlesmith` 42 |
| `test_no_image` | empty `~/Downloads` fixture, nothing in `/Volumes` | setup finishes the other steps and exits 13; the manifest says `gptk absent`; a rerun is a no-op until an image appears; `--no-gptk` gives 0 |
| `test_downloads_tcc_denied` | `PermissionError(EPERM)` on listing | 16 |
| `test_license_not_accepted` | non-interactive, no flag | 14; nothing copied |
| `test_image_bad_signature` | codesign rc 3 "code failed to satisfy specified code requirement(s)" (gptk-23, rel-11) | 52; no `gptk/` folder; image detached; staging removed |
| `test_image_unsigned` | codesign rc 1 "not signed at all" | 52 |
| `test_image_wrong_version`, `test_unix_bridge_not_symlink` | Info.plist "3.0"; a regular `.so` | 54 |
| `test_quarantine_cleared_only_after_verify` | quarantine xattr on staged copies; verification fails partway | quarantine still present; staging discarded |
| `test_gatekeeper_block` | quarantine plus a hash mismatch; `spctl` rc 3 "rejected" (plat-28) | 53 |
| `test_crossover_quarantined` | the F3 app carries quarantine | 15 |
| `test_installer_failed_inno_rc4`, `test_installer_cancelled_rc5` | `wine setup.exe` rc 4 / rc 5 (rel-02) | 81 ("fatal error" / "cancelled") |
| `test_installer_no_new_exe` | rc 0 and no new exe | 81 |
| `test_installer_window_noninteractive` | a window-mode installer without a TTY | 19; `port --resume` continues |
| `test_installer_stalled_dialog` | no `drive_c` growth plus a visible window in gp-winlist | 19, with the titles listed |
| `test_installer_timeout` | the deadline passes | 86; bottle `dirty`; `--resume` reruns |
| `test_silent_needs_eula` | `--silent` without `--accept-installer-eula` | 25 |
| `test_checksum_mismatch` | wrong bytes | 51; `.part` deleted |
| `test_network_resume` | curl rc 28, then success | 50, then the rerun uses `-C -` and ends 0 |
| `test_disk_precheck`, `test_enospc_mid_copy` | statvfs low; ENOSPC | 44; staging removed |
| `test_lock_held`, `test_bottle_busy` | flock held; `wineserver -k0` rc 0 | 91; 92 |
| `test_interrupt_resume` | SIGINT during extraction | 130; the rerun discards staging and ends 0 |
| `test_source_never_written` | a `chmod -R a-w` fixture through inspect, port, installer, launch and fix | tree hash unchanged |
| `test_write_guard` | any write outside the root, launcher folder and manifest paths | 39; nothing written |
| `test_delete_does_not_follow_links` | a bottle with `g:` → fixture source and `Documents` → fixture home | the targets are untouched |
| `test_isolation_invariant` | a fake prefix with `Documents -> /fixture/home/Documents` and `z: -> /` | 80, with the links listed |
| `test_env_scrubbing`, `test_msync_consistent` | a polluted host env | the runner env is exact; one `WINEMSYNC` value per bottle |
| `test_anticheat_blocked` | a fixture folder containing `EAAntiCheat.Installer.exe` | 35; no bottle folder created |
| `test_inplace_fix_refused` | `game fix … apply` on an in-place bottle | 37; the source untouched |
| `test_one_change_at_a_time` | `game set ID a=1 b=2`; a second change while one is pending | 2; 94 |
| `test_uninstall_owned_only` | adopted Homebrew; bottles present | only owned entries go; bottles kept; non-interactive without confirmation gives 20 |
| `test_recipe_rejects_personal` | `/Users/x`, an e-mail address, token-like strings | 97 |
| `test_exit_codes_consistent` | — | `exit-codes.json` = `errors.py` = stage-0 constants = README anchors |
| `test_every_code_raised_and_tested` | — | each code has at least one raise site and one test |

### 14.3 Path-input matrix (`tests/unit/test_paths.py`, real temp folders with these names)

| # | Raw input | Expected |
|---|---|---|
| 1 | `/tmp/x/My Game` (one argv) | that folder |
| 2 | `~/x/My Game` | `~` expanded |
| 3 | `'~/x/My Game'` with literal quotes | quotes stripped, then expanded |
| 4 | `"/tmp/x/My Game/"` with literal quotes | quotes stripped; the trailing slash keeps it a folder |
| 5 | `/tmp/x/My\ Game/Setup\ \(1\).exe` (drag style; **SPIKE: A11** captures the real form) | unescaped |
| 6 | `/tmp/x/Game  ` plus a newline (a paste) | stripped, unless the unstripped name exists |
| 7 | `file:///tmp/x/My%20Game/` | URL-decoded |
| 8 | NFC `é` where the disk has NFD | resolves; the realpath is reported |
| 9 | CJK and emoji names | resolves |
| 10 | `/tmp/x/Assassin's Creed` (an unquoted apostrophe) | the literal is used |
| 11 | ``/tmp/x/$HOME/`id` `` (a literal `$` and backticks) | no expansion; the literal is used, or 30 |
| 12 | `./Game` (relative) | TTY: resolved and shown for confirmation; skill: 30 with a request for an absolute path |
| 13 | a symlink to the folder | the target is resolved |
| 14 | a raw form and an unescaped form that both exist | 22 with both as choices |
| 15 | `.app` | 31 ("macOS app") |
| 16 | `.dmg`, `.iso`, `.zip`, `.rar`, `.7z` | 31 plus "mount or extract first" |
| 17 | `setup_x.exe`, `.msi` | the installer flow |
| 18 | `setup_x-1.bin` | 31 plus "pass setup_x.exe" |
| 19 | `…/Game.exe` (a game exe, not an installer) | the folder is the parent; the exe is preselected |
| 20 | a folder with no PE | 34 |
| 21 | `/`, `~`, `/Applications`, `<root>/…`, a bottle path | 33 |
| 22 | inside a Wine prefix (`system.reg` + `dosdevices` ancestor) or `…/steamapps/common/…` | 24 |
| 23 | nothing exists | 30, with the readings tried |
| 24 | empty or whitespace, non-interactive | 21 |
| 25 | two paths (two dragged items) | 22 |
| 26 | `C:\Games\X` | 31 plus "give the macOS path" |
| 27 | EPERM / EACCES | 16 / 32 |
| 28 | a leading `-` (`-weird`) | treated as a path after `--` |
| 29 | an embedded newline, or bidi or zero-width characters | 31, unless the raw name exists exactly |

> **Amended (CR-02, CR-07):** two rows were added. Row 30: a folder that holds `<root>`
> (`~/Library/Application Support`, or `/Volumes/Games` after `setup --root /Volumes/Games/gameport`), or a lone
> game `.exe` in it, is 33. Row 31: a lone file that is not a folder, an `.exe` or an `.msi` (`readme.txt`, a
> `.dll`, a `.bat`, `.cmd` or `.sh` script, no extension) is 31 plus a hint; a DOS or 16-bit program of any name is
> 38.

### 14.4 CI (dormant while the repo is local-only)

`.github/workflows/verify.yml`, with actions pinned by full commit SHA:
- **`lint` on ubuntu-24.04** with the static Linux ShellCheck, shfmt and ruff-musl binaries (devtools-03,
  devtools-07, devtools-09, devtools-42).
- **`unit` and `stage0` on macos-15 and macos-26 (arm64)**, with `/usr/bin/python3` 3.9.6 and the toolcache 3.14,
  plus `/bin/sh`, `/bin/dash` and `/bin/bash`. The C test programs and the launcher stub are built there as a
  compile check, with the toolchain cached by sha256.
- **An advisory `xcode-27` job** (preview, macOS 27.0.1) (devtools-25).
- **No `-intel` labels,** because those images are frozen (devtools-44).
- **No Wine, D3DMetal or game jobs:** the runners' paravirtual Metal device is unproven (devtools-45), and GPTK
  must never reach CI.

Until a remote exists, `make verify` is the gate.

### 14.5 The Windows test programs

**Sources:** the existing `testprogs/d3d11_smoke.c`, `d3d12_smoke.c`, `mf_smoke.c`, `winlist.c` and
`common.{c,h}`. The D3D programs:
- create a window, a device and a swap chain;
- present frames for `--frames N` or `--seconds N` (also `--width`, `--height`, `--report PATH`);
- clear to `336699ff` on the final frame and read back the centre pixel;
- exit 0 on a pass. Exit codes 2 and 10-17 name the failed stage: usage, window, factory, device, swap chain,
  render, present, readback, closed (judge-16, rel-20).

They print `key=value` lines: `program`, `api`, `wine_version`, `adapter`, `vendor_id`, `device_id`,
`dedicated_video_memory_mb`, `feature_level`, `swap_effect`, `frames_presented`, `elapsed_ms`,
`readback_center`, `readback_expected`, `readback_ok`, `result`, `exit_code` and `reason`.
- `gp-mf-smoke` takes no arguments. It prints decoder counts and HRESULTs and `result=pass|fail` (H.264 and AAC
  MFTs found and activated, [spike]).
- `gp-winlist [--all]` prints `window pid=… visible=… rect=… class="…" title="…" image="…"` (stores-45).

**Build:** `tools/build-testprogs.sh` calls
`<toolchain>/bin/x86_64-w64-mingw32-clang` by absolute path (devtools rec 3) with `-O2 -Wall -Wextra -Werror`. It
links `-ld3d11 -ldxgi`, `-ld3d12 -ldxgi`, `-lmfplat -lmfuuid -lole32` and `-luser32`. The headers and import
libraries ship inside llvm-mingw (devtools-15). Outputs go to `<root>/helpers/<toolchain-sha>-<src-sha>/` for
users and to `build/testprogs/` for developers, and no binary is ever committed.

**Proof that D3DMetal rendered:** §11.4.

---

## 15. On-hardware spike plan (main session, in order)

### 15.0 How to run it

- **Scope.** The plan tests the design's assumptions with the spike artifacts that already exist: the runtime
  and the spike-B engine under `.spike/rt/`, the built test programs in `build/testprogs/`, llvm-mingw in
  `.tools/`, and `SteamSetup.exe` in `.spike/dl/`. The CLI does not need to exist yet.
- **Where it writes.** Everything goes under `$S` (`<repo>/.spike/design`), inside the self-ignored `.spike/`.
- **What it never does.** No step reads or writes the user's original game folder; B6 clones spike B's copy
  instead. No step uses sudo, which the user's settings deny.
- **How to run a step.** Every block is bash 3.2. Run it as `/bin/bash -s <<'EOF'` … `EOF`. Each block starts by
  sourcing the helper file below.
- **Hands-on steps** are marked **[user]**. Long steps are marked **[background]**.

**A0 first saves this helper file** as `$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh`:

```bash
# spk.sh: sourced by every spike block (bash 3.2). Writes only under $S.
REPO="$HOME/dev/src/personal/mac-game-porting"
S="$REPO/.spike/design"
BASE="$REPO/.spike/rt/winecx-gptk-4.8.3/Libraries"   # runtime 4.8.3 without GPTK: Wine/ DXVK/ DXMT/
ASM="$REPO/.spike/rt/winecx-4.8.3+gptk-4.0b3"        # spike B's engine (no Libraries/ level, judge-16)
TP="$REPO/build/testprogs"
LLVM="$REPO/.tools/llvm-mingw-20261104-ucrt-macos-universal"
DMG="$HOME/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg"
GAMECOPY="$REPO/.spike/pfx/game-gptk/drive_c/Games/Desperados 3 Demo"   # spike B's clone, never the original
mkdir -p "$S/gst" "$S/mnt" "$S/runs"

# wenv ENGINE BOTTLE [NAME=VALUE ...] COMMAND [ARGS ...]: the §7.3 environment, built from nothing
wenv() {
  _we=$1 _wb=$2; shift 2
  env -i HOME="$HOME" USER="$USER" LOGNAME="$USER" TMPDIR="${TMPDIR:-/tmp}" LANG=en_US.UTF-8 \
    PATH=/usr/bin:/bin:/usr/sbin:/sbin WINEPREFIX="$_wb/prefix" WINEDEBUG="${SPK_WINEDEBUG:-fixme-all}" \
    XDG_CONFIG_HOME="$_wb/xdg/config" XDG_CACHE_HOME="$_wb/xdg/cache" XDG_DATA_HOME="$_wb/xdg/data" \
    GST_REGISTRY_1_0="$S/gst/$(printf '%s' "$_we" | /usr/bin/shasum | cut -c1-12).x86_64.bin" \
    DXVK_STATE_CACHE_PATH="$_wb/cache" DXVK_LOG_PATH="$_wb/cache" DOTNET_EnableWriteXorExecute=0 "$@"
}

# mkb BOTTLE: skeleton with in-bottle shell-folder targets and user-dirs.dirs (§7.1 step 1)
mkb() {
  case $1 in "$S"/*) ;; *) echo "mkb: refusing $1" >&2; return 1 ;; esac
  rm -rf "$1"
  mkdir -p "$1/xdg/config" "$1/xdg/cache" "$1/xdg/data" "$1/cache"
  for d in Desktop Documents Downloads Music Pictures Videos Templates; do mkdir -p "$1/home/$d"; done
  for p in DESKTOP:Desktop DOCUMENTS:Documents DOWNLOAD:Downloads MUSIC:Music PICTURES:Pictures \
           VIDEOS:Videos TEMPLATES:Templates; do
    printf 'XDG_%s_DIR="%s/home/%s"\n' "${p%%:*}" "$1" "${p#*:}"
  done >"$1/xdg/config/user-dirs.dirs"
}

# mkpfx ENGINE BOTTLE [NAME=VALUE ...]: wineboot, z: removed, winemenubuilder off, test programs copied in
mkpfx() {
  _me=$1 _mb=$2; shift 2
  mkb "$_mb" || return 1
  wenv "$_me" "$_mb" "$@" WINEDLLOVERRIDES='winemenubuilder.exe=' "$_me/Wine/bin/wine" wineboot --init \
    >"$_mb/wineboot.log" 2>&1 || { echo "wineboot failed"; return 1; }
  wenv "$_me" "$_mb" "$@" "$_me/Wine/bin/wineserver" -w
  rm -f "$_mb/prefix/dosdevices/z:"
  wenv "$_me" "$_mb" "$@" "$_me/Wine/bin/wine" reg add 'HKCU\Software\Wine\DllOverrides' \
    /v winemenubuilder.exe /t REG_SZ /d '' /f >>"$_mb/wineboot.log" 2>&1
  wenv "$_me" "$_mb" "$@" "$_me/Wine/bin/wineserver" -w
  mkdir -p "$_mb/prefix/drive_c/bottlesmith/bin" && cp "$TP"/gp-*.exe "$_mb/prefix/drive_c/bottlesmith/bin/"
}

# links BOTTLE: symlinks under prefix/drive_c and prefix/dosdevices that resolve outside the bottle (§7.1 step 4)
links() {
  /usr/bin/python3 -I - "$1" <<'PY'
import os, sys
b = os.path.realpath(sys.argv[1]); bad = []
for top in ("prefix/drive_c", "prefix/dosdevices"):
    for dp, dns, fns in os.walk(os.path.join(b, top)):
        for n in dns + fns:
            p = os.path.join(dp, n)
            if os.path.islink(p):
                t = os.path.realpath(p)
                if t != b and not t.startswith(b + os.sep):
                    bad.append("%s -> %s" % (os.path.relpath(p, b), os.readlink(p)))
print("outside_links=%d" % len(bad))
for x in bad:
    print("  " + x)
PY
}

# run ENGINE BOTTLE EXE [NAME=VALUE ...]: run a test program, vmmap it at t+4 s, print the proof lines (§11.4)
run() {
  _re=$1 _rb=$2 _rx=$3; shift 3
  case $_rx in gp-mf-smoke.exe) _ra= ;; *) _ra="--seconds 10" ;; esac
  wenv "$_re" "$_rb" "$@" "$_re/Wine/bin/wine" "C:\\bottlesmith\\bin\\$_rx" $_ra >"$_rb/$_rx.out" 2>"$_rb/$_rx.err" &
  _rw=$!
  sleep 4
  _rp=$(pgrep -f "bin.$_rx" | head -1)
  if [ -n "$_rp" ]; then /usr/bin/vmmap -w "$_rp" >"$_rb/$_rx.vmmap" 2>&1; else : >"$_rb/$_rx.vmmap"; fi
  wait "$_rw"; echo "rc=$?"
  echo "d3dmetal_mapped=$(grep -c 'D3DMetal.framework/Versions/A/D3DMetal' "$_rb/$_rx.vmmap")"
  grep -E '^(adapter|vendor_id|device_id|feature_level|frames_presented|elapsed_ms|readback_ok|result)=' "$_rb/$_rx.out"
  grep -E '_decoders=' "$_rb/$_rx.out"
}
```

### 15.A Steps that do not need the GPTK image

**A0. Prepare and re-check the pin.** Proves: C5 (the pin), and that the spike inputs exist.

```bash
mkdir -p "$HOME/dev/src/personal/mac-game-porting/.spike/design"   # then save spk.sh (above) there
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
ls -d "$BASE/Wine/bin/wine" "$ASM/Wine/bin/wine" "$TP"/gp-*.exe "$LLVM/bin/x86_64-w64-mingw32-clang" "$LLVM/bin/llvm-objdump"
/usr/bin/shasum -a 256 "$REPO/.spike/dl/winecx-gptk-4.8.3/Libraries.tar.gz"; cat "$REPO/.spike/dl/winecx-gptk-4.8.3/Libraries.tar.gz.sha256"
gh api repos/frankea/winecx-gptk/releases/tags/runtime-v4.8.3 --jq '.immutable, (.assets[] | select(.name == "Libraries.tar.gz") | .digest)'
"$BASE/Wine/bin/wine" --version
```

Expected: every path is listed. Both hashes are `08ffabd7…8818`. The API prints `false` and
`sha256:08ffabd7…8818`. `wine-11.19`.

**A1. An isolated bottle on the plain runtime.** Proves: D9 isolation, the safety rules and the bottle
deliverable.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a1"; touch "$S/a1.start"; mkpfx "$BASE" "$B" && echo "wineboot ok"
ls -la "$B/prefix/drive_c/users/crossover" "$B/prefix/drive_c/users/crossover/Desktop" "$B/prefix/dosdevices"
links "$B"; ls "$B/prefix/windata" 2>&1 | head -1
find "$HOME/.cache" "$HOME/.config" "$HOME/.local" "$HOME/Library/Caches" "$HOME/Applications" -maxdepth 3 -newer "$S/a1.start" \( -iname '*wine*' -o -iname '*gstreamer*' -o -name applications-merged -o -iname '*winetricks*' \) 2>/dev/null
```

Expected:
- `wineboot ok`;
- Documents, Downloads, Music, Pictures and Videos link into `$B/home/…`, and `Desktop/My Mac Desktop` links to
  `$B/home/Desktop`;
- `dosdevices` holds only `c:`;
- `outside_links=0`;
- no `windata` folder;
- `find` prints nothing.

If any link still points into the home folder, the `user-dirs.dirs` redirect failed. Fall back to replacing the
links after wineboot and re-check.

**A2. Fallback renderers and media in that bottle, through AppDefaults.** Proves: F2 and the no-image behaviour
(§6.6), the `backend=dxvk` mechanism (§9), and DXVK's cache staying in the bottle.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a1"; cp "$BASE/DXVK/x64/d3d11.dll" "$BASE/DXVK/x64/d3d10core.dll" "$B/prefix/drive_c/windows/system32/"
for d in d3d11 d3d10core; do wenv "$BASE" "$B" "$BASE/Wine/bin/wine" reg add 'HKCU\Software\Wine\AppDefaults\gp-d3d11-smoke.exe\DllOverrides' /v "$d" /t REG_SZ /d native,builtin /f; done
run "$BASE" "$B" gp-d3d11-smoke.exe; run "$BASE" "$B" gp-d3d12-smoke.exe; run "$BASE" "$B" gp-mf-smoke.exe
ls "$B/cache"; links "$B"
```

Expected:
- All three print `rc=0` and `result=pass`.
- D3D11 (DXVK) and D3D12 (vkd3d) both report adapter "Apple M6", vendor 0x106b; D3D12 is at feature level 11_0
  ([spike]).
- `d3dmetal_mapped=0` everywhere.
- The media test reports at least one H.264 decoder and one AAC decoder.
- DXVK cache files are in `$B/cache`.
- `outside_links=0`.

**A3. Native-first loading of a game-folder proxy DLL (plain runtime).** Proves: the §8.4 rule (compat open
question 1).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a3"; mkpfx "$BASE" "$B"; cp "$BASE/DXVK/x64/d3d11.dll" "$BASE/DXVK/x64/d3d10core.dll" "$B/prefix/drive_c/bottlesmith/bin/"
SPK_WINEDEBUG=+loaddll run "$BASE" "$B" gp-d3d11-smoke.exe
grep -i -E 'bottlesmith.bin.d3d1(1|0core)\.dll' "$B/gp-d3d11-smoke.exe.err" | head -4
```

Expected: `+loaddll` shows `C:\bottlesmith\bin\d3d11.dll` loaded as **native** with no override (compat-42), and
the test passes on "Apple M6".

**A4. msync A/B and the mismatch signature.** Proves: the `sync` default (D15), and the `msync-mismatch`
fixture.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a4m"; mkpfx "$BASE" "$B" WINEMSYNC=1
for i in 1 2 3; do run "$BASE" "$S/a1" gp-d3d12-smoke.exe | grep -E '^(rc|frames_presented|result)='; done
for i in 1 2 3; do run "$BASE" "$B" gp-d3d12-smoke.exe WINEMSYNC=1 | grep -E '^(rc|frames_presented|result)='; done
wenv "$BASE" "$B" WINEMSYNC=1 "$BASE/Wine/bin/wineserver" -p
wenv "$BASE" "$B" "$BASE/Wine/bin/wine" cmd /c exit 2>"$S/a4-mismatch.err"; echo "mismatch rc=$?"
grep -m1 -E 'WINEMSYNC|bootstrap_look_up' "$S/a4-mismatch.err"
wenv "$BASE" "$B" WINEMSYNC=1 "$BASE/Wine/bin/wineserver" -k
```

Expected:
- All six runs pass. Record the frame counts with and without msync.
- The mismatch run exits non-zero with "Server is running with WINEMSYNC but this process is not…" (perf-19).
  Save that text as the signature fixture.

**A5. The launcher stub.** Proves: the launcher deliverable and D11. It checks the alert path, `LSUIElement`, the
absence of quarantine and the cdhash designated requirement.

Save the `launcher/stub.c` source shown in Appendix C as `$S/a5/stub.c`, then:

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
A="$S/a5"; APP="$A/Probe Game.app"; mkdir -p "$APP/Contents/MacOS"
SDK=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
"$(xcode-select -p)/usr/bin/clang" -O2 -Wall -Wextra -Werror -mmacosx-version-min=15.0 -arch arm64 -isysroot "$SDK" -framework CoreFoundation -o "$A/launcher" "$A/stub.c"
cp "$A/launcher" "$APP/Contents/MacOS/launcher"
printf '#!/bin/bash\n. "%s/spk.sh"\nrun "$BASE" "%s/a1" gp-d3d11-smoke.exe >"%s/probe.out" 2>&1\n' "$S" "$S" "$A" >"$A/probe-tool"; chmod +x "$A/probe-tool"
P="$APP/Contents/Info.plist"; /usr/bin/plutil -create xml1 "$P"
for kv in CFBundleIdentifier=local.bottlesmith.probe "CFBundleName=Probe Game" CFBundleExecutable=launcher CFBundlePackageType=APPL LSApplicationCategoryType=public.app-category.games LSMinimumSystemVersion=15.0 "NSMicrophoneUsageDescription=The game may use the microphone." "NSCameraUsageDescription=The game may use the camera." "NSLocalNetworkUsageDescription=The game may use the local network." "BottlesmithTool=$A/probe-tool" BottlesmithGameId=probe; do /usr/bin/plutil -insert "${kv%%=*}" -string "${kv#*=}" "$P"; done
/usr/bin/plutil -insert LSUIElement -bool YES "$P"; /usr/bin/plutil -insert LSSupportsGameMode -bool YES "$P"
/usr/bin/codesign --force -s - "$APP" && /usr/bin/codesign --verify --strict "$APP" && /usr/bin/codesign -d -r- "$APP" 2>&1 | tail -1
xattr -l "$APP/Contents/MacOS/launcher"
open -W "$APP"; grep -E '^(rc|adapter|result)=' "$A/probe.out"
mv "$A/probe-tool" "$A/probe-tool.off"; open -W "$APP"; mv "$A/probe-tool.off" "$A/probe-tool"
```

Expected:
- The signature verifies, and the designated requirement is `cdhash H"…"`.
- No `com.apple.quarantine`, and no Gatekeeper dialog.
- The D3D11 window appears, then `rc=0`, "Apple M6" and `result=pass`.
- **[user] observes the Dock:** the stub should show no icon and Wine one icon.
- The second open shows the stub's alert "bottlesmith is missing or was moved…".

If `LSUIElement` hides the alert or the window misbehaves, try without `LSUIElement`. If the stub approach fails,
build the osacompile applet (exp-04) as the fallback.

**A6. Engine clone: cold start, and a read-only engine.** Proves: whether every new engine needs the media
warm-up (§5.5 step 6), and the read-only engine rule (§6.4).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-ro"; [ -d "$E" ] && chmod -R u+w "$E" && rm -rf "$E"; cp -c -R "$BASE" "$E"; chmod -R a-w "$E"
B="$S/a6"; mkpfx "$E" "$B"
for i in 1 2; do /usr/bin/time -p /bin/bash -c ". '$S/spk.sh'; run '$E' '$B' gp-mf-smoke.exe" 2>&1 | grep -E '^(rc|result|real)'; done
run "$E" "$B" gp-d3d12-smoke.exe | grep -E '^(rc|result)='
```

Expected: every run passes with no write errors.
- If the first media run takes about 120 s, Rosetta's translation cache is keyed by path, and every new engine
  needs the warm-up.
- If it takes about 3 s, the cache follows the clone, and the warm-up is needed once per runtime.

The second run takes about 3 s either way.

**A7. A root path with a space.** Proves: the default root (§4.1).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/with space/a7"; mkdir -p "$S/with space"; mkpfx "$BASE" "$B"; links "$B"
run "$BASE" "$B" gp-d3d12-smoke.exe | grep -E '^(rc|result)='; ls -la "$B/prefix/drive_c/users/crossover" | grep Documents
```

Expected: `outside_links=0`, `result=pass`, and Documents links into `…/with space/a7/home/Documents`.

**A8. Installer shortcuts stay inside the bottle, and the `.lnk` target is readable.** Proves: winemenubuilder is
off, and main-exe discovery after an install works (§7.5).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a8"; mkpfx "$BASE" "$B"; touch "$S/a8.start"; I="$B/prefix/drive_c/bottlesmith/installers/steam"; mkdir -p "$I"
cp "$REPO/.spike/dl/steamsetup/SteamSetup.exe" "$I/"; /usr/bin/shasum -a 256 "$I/SteamSetup.exe"
wenv "$BASE" "$B" "$BASE/Wine/bin/wine" 'C:\bottlesmith\installers\steam\SteamSetup.exe' /S; echo "rc=$?"; wenv "$BASE" "$B" "$BASE/Wine/bin/wineserver" -w
find "$B" -iname '*.lnk' -newer "$S/a8.start" >"$S/a8-lnk.txt"; cat "$S/a8-lnk.txt"; ls "$B/prefix/windata" 2>&1 | head -1
find "$HOME/Applications" "$HOME/.local" "$HOME/.config" "$HOME/Desktop" -maxdepth 2 -newer "$S/a8.start" 2>/dev/null | head; links "$B"
tr '\n' '\0' <"$S/a8-lnk.txt" | xargs -0 /usr/bin/python3 -I -c '
import struct, sys
for p in sys.argv[1:]:
    d = open(p, "rb").read(); t = "?"
    if d[:4] == b"\x4c\x00\x00\x00":
        fl = struct.unpack_from("<I", d, 0x14)[0]; o = 0x4c
        if fl & 1: o += 2 + struct.unpack_from("<H", d, o)[0]
        if fl & 2:
            b = o + struct.unpack_from("<I", d, o + 16)[0]; t = d[b:d.index(b"\0", b)].decode("latin-1")
    print(p.rsplit("/", 1)[-1], "->", t)'
```

Expected:
- the installer's sha256 is `7d3654…a12bcb` and `rc=0`;
- `.lnk` files exist only under `$B`, for example `home/Desktop` and the Start Menu;
- no `windata` folder;
- nothing new under the home locations;
- `outside_links=0`;
- the link target reads `C:\Program Files (x86)\Steam\steam.exe`.

**A9. [background, about 30 min] The Steam route, following the bottle.** Proves: Steam (the plus criterion), and
the §12 detector and scoping.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a8"; R="$B/prefix/drive_c/Program Files (x86)/Steam"
for x in steamwebhelper.exe steamservice.exe gameoverlayui64.exe GameOverlayUI.exe steam.exe; do
  for d in nvapi nvapi64 nvngx; do wenv "$BASE" "$B" "$BASE/Wine/bin/wine" reg add "HKCU\\Software\\Wine\\AppDefaults\\$x\\DllOverrides" /v "$d" /t REG_SZ /d '' /f >/dev/null; done
  for d in d3d11 d3d10core; do wenv "$BASE" "$B" "$BASE/Wine/bin/wine" reg add "HKCU\\Software\\Wine\\AppDefaults\\$x\\DllOverrides" /v "$d" /t REG_SZ /d native,builtin /f >/dev/null; done
done
cp "$BASE/DXVK/x64/d3d11.dll" "$BASE/DXVK/x64/d3d10core.dll" "$B/prefix/drive_c/windows/system32/"
wenv "$BASE" "$B" "$BASE/Wine/bin/wine" 'C:\Program Files (x86)\Steam\steam.exe' >"$S/a9-steam.out" 2>"$S/a9-steam.err" &
for i in $(seq 1 120); do
  sleep 15; wenv "$BASE" "$B" "$BASE/Wine/bin/wine" 'C:\bottlesmith\bin\gp-winlist.exe' >"$S/a9-win.txt" 2>/dev/null
  st=other; grep -q 'class="BootstrapUpdateUIClass"' "$S/a9-win.txt" && st=updating
  [ -f "$R/bin/cef/cef.win64/steamwebhelper.exe" ] && st=webhelper
  grep -q 'visible=1.*title="Sign in to Steam"' "$S/a9-win.txt" && st=signin
  grep -q -s 'crashing too often' "$R/logs/"*.txt && st=crash-loop
  echo "$(date +%T) poll $i state=$st titles=$(grep -o 'title="[^"]*"' "$S/a9-win.txt" | sort -u | tr '\n' ' ')" >>"$S/a9-timeline.txt"
  case $st in signin|crash-loop) break ;; esac
done
tail -3 "$S/a9-timeline.txt"
wenv "$BASE" "$B" "$BASE/Wine/bin/wine" 'C:\Program Files (x86)\Steam\steam.exe' -shutdown >/dev/null 2>&1; sleep 20; wenv "$BASE" "$B" "$BASE/Wine/bin/wineserver" -k
```

Expected: the timeline moves `updating` → `webhelper` → `signin` (the English client's "Sign in to Steam")
within 30 min. Otherwise record the last state and the titles, then retry with
`-cef-disable-gpu-compositing` appended to the start command (the first ladder rung).

**A10. F1's static gates.** Proves: F1 is ready for C1 (rt-38, gptk-20).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
D="$REPO/.spike/research/dl/judge-dappermint-4.8.1"; mkdir -p "$D"
/usr/bin/curl -fL --proto '=https' -o "$D/Libraries.tar.gz" https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz
/usr/bin/shasum -a 256 "$D/Libraries.tar.gz"
m=$(tar -tzf "$D/Libraries.tar.gz" | grep -E '/x86_64-(windows/ntdll\.dll|unix/winemac\.so)$'); echo "$m"
mkdir -p "$D/x" && tar -xzf "$D/Libraries.tar.gz" -C "$D/x" $m
"$LLVM/bin/llvm-objdump" -p "$(find "$D/x" -name ntdll.dll)" | grep -c __wine_unix_call_dispatcher
nm -gU "$(find "$D/x" -name winemac.so)" | grep -c _macdrv_functions
```

Expected: `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`, two member paths, and both counts at
least 1.

**A11. [user, 2 min] The real bytes of dragged and pasted paths.** Proves: path matrix rows 5, 10 and 11
(§14.3).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
mkdir -p "$S/a11/Path Test (1) 'q' & \$x"; open "$S/a11"
# In Terminal: run   read -r p   , drag the folder from Finder into the window, press Return, then run:
#   printf '%s' "$p" | od -c | head
# In Claude Code: drag the same folder into the prompt, and into an AskUserQuestion "Other" field.
```

Expected: the exact text each one delivers, saved as fixtures under `tests/fixtures/paths/` during the build.

**A12. winetricks on this runtime.** Needs `HOMEBREW_NO_AUTO_UPDATE=1 brew install winetricks`, **[user]**
approval first. Proves: the D16 dependency route, and that winetricks' cache stays in the bottle (rel-07).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a12"; mkpfx "$BASE" "$B"; ls -d "$HOME/Library/Caches/winetricks" 2>&1 | head -1
wenv "$BASE" "$B" PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" WINE="$BASE/Wine/bin/wine" WINESERVER="$BASE/Wine/bin/wineserver" /opt/homebrew/bin/winetricks -q corefonts; echo "rc=$?"
ls "$B/prefix/drive_c/windows/Fonts" | grep -i -c arial; ls "$B/xdg/cache"; ls -d "$HOME/Library/Caches/winetricks" 2>&1 | head -1; links "$B"
```

Expected:
- `rc=0` and an `arial` count of at least 1;
- `winetricks` appears under `$B/xdg/cache`;
- `~/Library/Caches/winetricks` is in the same state as before;
- `outside_links=0`.

**A13. Stage-0 guards, without touching the CLT.** Proves: the C2 detection logic (§5.5). A real fresh-Mac CLT
dialog stays a labelled risk (§16).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
DEVELOPER_DIR=/nonexistent /usr/bin/python3 -I -c 'print(1)'; echo "shim rc=$?"
dev=$(/usr/bin/xcode-select -p); echo "dev=$dev"; "$dev/usr/bin/python3" -I -c 'import sys; print(sys.version_info[:2] >= (3, 9))'
printf '%s' '{"homebrew":{"sha256":"8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789"}}' >"$S/pins-test.json"; /usr/bin/plutil -extract homebrew.sha256 raw -o - "$S/pins-test.json"; echo
/usr/sbin/dseditgroup -o checkmember -m "$(id -un)" admin; echo "admin rc=$?"; /bin/launchctl managername; /usr/bin/arch -x86_64 /usr/bin/true; echo "rosetta rc=$?"
```

Expected:
- the shim fails with "xcrun: error: missing DEVELOPER_DIR path" and a non-zero rc, and **no dialog appears**
  (min-08);
- `dev=/Library/Developer/CommandLineTools` and `True`;
- the hash prints;
- "is a member of admin" with rc 0, then `Aqua`, then `rosetta rc=0`.

### 15.B Steps that need the GPTK image (`$DMG`)

Run the A steps first. B5 and B9 reuse A1's bottle as the negative control, B12 needs A10's download, and B13
repeats A8 and A9. B5 to B12 use the engine that B3 and B4 build.

**B0. Precondition.** Proves: the image exists and is identified (information only).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
ls -l "$DMG" && /usr/bin/shasum -a 256 "$DMG"; xattr -p com.apple.quarantine "$DMG" 2>&1 | head -1
mount | grep -F "$REPO/.spike/mnt/gptk-probe" && diskutil eject "$REPO/.spike/mnt/gptk-probe"   # only if no task still uses that mount
```

Expected: 26,630,502 bytes and sha256 `afa311da…c1d` (gptk-41), or the hash of a newer download, recorded as
information only. The quarantine attribute comes from Safari.

**B1. The licence before mounting.** Proves: §6.2, the licence flow behind C3. The judge ran this today
(judge-13).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
/usr/bin/python3 -I - "$DMG" <<'PY'
import hashlib, plistlib, struct, sys
with open(sys.argv[1], "rb") as f:
    f.seek(-512, 2); k = f.read(512)
    if k[:4] != b"koly":
        sys.exit("not a UDIF image")
    off, ln = struct.unpack(">QQ", k[216:232]); f.seek(off); pl = plistlib.loads(f.read(ln))
r = [x for x in pl.get("resource-fork", {}).get("RTF ", []) if str(x.get("ID")) == "5002"]
d = r[0]["Data"] if r else b""
print("sla_entries=%d bytes=%d sha256=%s name=%r" % (len(r), len(d), hashlib.sha256(d).hexdigest(), r[0].get("Name") if r else None))
PY
```

Expected: `sla_entries=1 bytes=18254 sha256=5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8
name='English SLA'`.

**B2. Mount with `diskutil image attach` and detach with `diskutil eject`.** Proves: §6.3 and C2 (the mount
needs no interaction). It also answers gptk open question 1.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
M="$S/mnt/b2"; mkdir -p "$M"; diskutil image attach --readOnly --nobrowse --mountPoint "$M" "$DMG" </dev/null; echo "attach rc=$?"
ls "$M"; mount | grep -F "$M"; diskutil eject "$M"; echo "eject rc=$?"
```

Expected: `attach rc=0`, recording exactly whether any licence prompt appeared. The listing shows
Acknowledgements.rtf, License.rtf, Read Me.rtf and redist. The mount options include read-only and nobrowse.
`eject rc=0`.

**B3. Copy, verify, then clear quarantine on the verified copy only.** Proves: C1 (unmodified files), C3, and the
quarantine rule (§6.3).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
M="$S/mnt/b3"; G="$S/gptk-copy"; mkdir -p "$M"; rm -rf "$G"; mkdir -p "$G/redist"
diskutil image attach --readOnly --nobrowse --mountPoint "$M" "$DMG" </dev/null >/dev/null || hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$M" "$DMG" </dev/null
ditto "$M/redist/lib/" "$G/redist/lib/"; cp "$M/License.rtf" "$M/Acknowledgements.rtf" "$M/Read Me.rtf" "$G/"
(cd "$M/redist/lib" && find . -type f) | while read -r f; do cmp -s "$M/redist/lib/$f" "$G/redist/lib/$f" || echo "DIFF $f"; done; echo "files=$(cd "$G/redist/lib" && find . -type f | wc -l)"
find "$G/redist/lib/wine/x86_64-unix" -type l -lname '../../external/libd3dshared.dylib' | wc -l
codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' "$G/redist/lib/external/D3DMetal.framework"; echo "fw rc=$?"
codesign --verify --strict -R='identifier "com.apple.libd3dshared" and anchor apple' "$G/redist/lib/external/libd3dshared.dylib"; echo "dylib rc=$?"
echo "quarantined_before=$(xattr -lr "$G" 2>/dev/null | grep -c com.apple.quarantine)"; xattr -drs com.apple.quarantine "$G"; echo "quarantined_after=$(xattr -lr "$G" 2>/dev/null | grep -c com.apple.quarantine)"
diskutil eject "$M"
```

Expected: no `DIFF` lines, `files=18`, 7 symlinks, `fw rc=0` and `dylib rc=0`. `quarantined_before` is above 0
when the image is quarantined, and `quarantined_after=0`.

**B4. Assemble an engine the design's way.** Proves: §6.4 and C1 (an overlay of unmodified files).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-gptk"; [ -d "$E" ] && chmod -R u+w "$E" && rm -rf "$E"; cp -c -R "$BASE" "$E"
ditto "$S/gptk-copy/redist/lib/" "$E/Wine/lib/"
cp "$E/Wine/lib/wine/x86_64-windows/nvngx-on-metalfx.dll" "$E/Wine/lib/wine/x86_64-windows/nvngx.dll"; ln -s ../../external/libd3dshared.dylib "$E/Wine/lib/wine/x86_64-unix/nvngx.so"
(cd "$S/gptk-copy/redist/lib" && find . -type f) | while read -r f; do cmp -s "$S/gptk-copy/redist/lib/$f" "$E/Wine/lib/$f" || echo "DIFF $f"; done; echo "compare done"
find "$E/Wine/lib/wine/x86_64-unix" -type l -lname '../../external/libd3dshared.dylib' | wc -l
cmp "$E/Wine/lib/wine/x86_64-windows/nvngx.dll" "$S/gptk-copy/redist/lib/wine/x86_64-windows/nvngx-on-metalfx.dll" && echo "nvngx identical"
codesign --verify --strict -R='identifier "com.apple.D3DMetal" and anchor apple' "$E/Wine/lib/external/D3DMetal.framework"; echo "fw rc=$?"; chmod -R a-w "$E"
```

Expected: no `DIFF` lines, 8 symlinks (7 plus `nvngx.so`), `nvngx identical`, and `fw rc=0`.

**B5. The D3D11 and D3D12 proof in an isolated bottle, plus the negative control.** Proves: **C1 and C4 (test
programs)** with the design's isolation, including `z:` removed (D9).

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-gptk"; B="$S/b5"; mkpfx "$E" "$B"; links "$B"
run "$E" "$B" gp-d3d12-smoke.exe; run "$E" "$B" gp-d3d11-smoke.exe
run "$BASE" "$S/a1" gp-d3d12-smoke.exe   # negative control on the +none engine
```

Expected:
- `outside_links=0`.
- **D3D12:** `rc=0`, adapter "AMD Compatibility Mode", vendor 0x1002, device 0x66af, feature level 12_1,
  `readback_ok=1`, `result=pass`, `d3dmetal_mapped` of at least 1.
- **D3D11:** the same identity, feature level 11_1, `result=pass`, mapped.
- **Control:** "Apple M6", 0x106b, `d3dmetal_mapped=0`.

If D3DMetal fails only without `z:`, switch D9's fallback on (`z:` → `exchange/`) and rerun.

**B6. [user grants Screen Recording] The example game to its main menu in an isolated bottle.** Proves: **C4
(the main menu)** on the primary. It also checks isolation with the game, and that the copy source is never
written.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
osascript -l JavaScript -e 'ObjC.import("CoreGraphics"); $.CGPreflightScreenCaptureAccess()'   # must print true
E="$S/eng-gptk"; B="$S/b6"; mkpfx "$E" "$B"; mkdir -p "$B/prefix/drive_c/Games" "$B/prefix/drive_c/bottlesmith/logs"
(cd "$GAMECOPY" && find . -type f -exec stat -f '%N %z %m' {} + | sort) >"$S/b6-src-before.txt"
cp -c -R "$GAMECOPY" "$B/prefix/drive_c/Games/"; run "$E" "$B" gp-mf-smoke.exe | grep -E '^(rc|result)='
wenv "$E" "$B" "$E/Wine/bin/wine" 'C:\Games\Desperados 3 Demo\Desperados III.exe' -screen-fullscreen 0 -screen-width 1280 -screen-height 720 -logFile 'C:\bottlesmith\logs\Player.log' >"$B/game.out" 2>"$B/game.err" &
sleep 90; screencapture -x "$S/runs/b6-menu.png"; echo "screencapture rc=$?"
wenv "$E" "$B" "$E/Wine/bin/wine" 'C:\bottlesmith\bin\gp-winlist.exe' | grep -i unitywndclass
p=$(pgrep -f 'Desperados III.exe' | head -1); vmmap -w "$p" | grep -c 'D3DMetal.framework/Versions/A/D3DMetal'
grep -E 'Direct3D|Renderer' "$B/prefix/drive_c/bottlesmith/logs/Player.log"
wenv "$E" "$B" "$E/Wine/bin/wine" taskkill /im 'Desperados III.exe'; sleep 5; wenv "$E" "$B" "$E/Wine/bin/wineserver" -w
links "$B"; (cd "$GAMECOPY" && find . -type f -exec stat -f '%N %z %m' {} + | sort) >"$S/b6-src-after.txt"; cmp "$S/b6-src-before.txt" "$S/b6-src-after.txt" && echo "source unchanged"
```

Expected:
- the preflight prints `true`, and the media test passes;
- `b6-menu.png` shows the **main menu**; the main session or the user confirms it by eye;
- gp-winlist shows `UnityWndClass` visible;
- D3DMetal is mapped (count of at least 1);
- Player.log shows "Direct3D 11.0 [level 11.1]" and "AMD Compatibility Mode";
- a clean quit;
- `outside_links=0` and `source unchanged`.

**B7. A proxy DLL versus D3DMetal, and the `=b` override.** Proves: the §8.4 override end to end.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-gptk"; B="$S/b7"; mkpfx "$E" "$B"; cp "$BASE/DXVK/x64/d3d11.dll" "$B/prefix/drive_c/bottlesmith/bin/"
SPK_WINEDEBUG=+loaddll run "$E" "$B" gp-d3d11-smoke.exe | grep -E '^(rc|adapter|d3dmetal_mapped|result)='; grep -i -m2 'bottlesmith.bin.d3d11' "$B/gp-d3d11-smoke.exe.err"
wenv "$E" "$B" "$E/Wine/bin/wine" reg add 'HKCU\Software\Wine\AppDefaults\gp-d3d11-smoke.exe\DllOverrides' /v d3d11 /t REG_SZ /d builtin /f
run "$E" "$B" gp-d3d11-smoke.exe | grep -E '^(rc|adapter|d3dmetal_mapped|result)='
```

Expected: the first run loads the folder's d3d11 as native. It either runs on "Apple M6" or fails, and either
outcome shows the proxy wins. With `d3d11=builtin`, the run shows "AMD Compatibility Mode", is mapped, and
passes.

**B8. msync and `CX_APPLEGPTK_LIBD3DSHARED_PATH` on D3DMetal.** Proves: D15's defaults.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-gptk"; B="$S/b8m"; mkpfx "$E" "$B" WINEMSYNC=1
run "$E" "$B" gp-d3d12-smoke.exe WINEMSYNC=1 | grep -E '^(rc|adapter|frames_presented|d3dmetal_mapped|result)='
run "$E" "$S/b5" gp-d3d12-smoke.exe CX_APPLEGPTK_LIBD3DSHARED_PATH="$E/Wine/lib/external/libd3dshared.dylib" | grep -E '^(rc|adapter|frames_presented|d3dmetal_mapped|result)='
```

Then repeat B6's launch block in a bottle made with `mkpfx "$E" "$S/b8g" WINEMSYNC=1`, passing `WINEMSYNC=1` to
every `wenv` call, and once more with the `CX_APPLEGPTK_LIBD3DSHARED_PATH` assignment.

Expected: all pass with the D3DMetal identity and no sync errors. Record the frame counts and anything the game
does differently. Make msync the default only if every run passes and nothing regresses.

**B9. Switch engines and roll back without a prefix update.** Proves: §6.5 runtime management.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
B="$S/a1"
run "$S/eng-gptk" "$B" gp-d3d12-smoke.exe | grep -E '^(rc|adapter|d3dmetal_mapped|result)='
run "$BASE" "$B" gp-d3d12-smoke.exe | grep -E '^(rc|adapter|d3dmetal_mapped|result)='
grep -c 'has been updated' "$B/gp-d3d12-smoke.exe.err"
```

Expected: the first run shows the D3DMetal identity and is mapped. The second shows "Apple M6" with
`d3dmetal_mapped=0`. Zero "has been updated" lines.

**B10. Settings take effect.** Proves: the §9 mappings, the `hud.log` destination and the AVX default.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
E="$S/eng-gptk"; B="$S/b5"
run "$E" "$B" gp-d3d12-smoke.exe D3DM_MAX_FPS=30 | grep -E '^(rc|frames_presented|result)='
run "$E" "$B" gp-d3d12-smoke.exe D3DM_MTL4=0 | grep -E '^(rc|frames_presented|result)='
run "$E" "$B" gp-d3d12-smoke.exe MTL_HUD_ENABLED=1 MTL_HUD_LOG_ENABLED=1 | grep -E '^(rc|result)='
grep -c 'metal-HUD' "$B/gp-d3d12-smoke.exe.out" "$B/gp-d3d12-smoke.exe.err"; /usr/bin/log show --last 3m --style compact 2>/dev/null | grep -c 'metal-HUD'
run "$E" "$B" gp-d3d12-smoke.exe ROSETTA_ADVERTISE_AVX=1 | grep -E '^(rc|frames_presented|result)='
```

Expected:
- `D3DM_MAX_FPS=30` gives about 300 frames in 10 s; spike B saw 934 frames in 8 s uncapped.
- `D3DM_MTL4=0` passes on Metal 3.
- The `metal-HUD` lines appear in stdout, stderr or the unified log, which decides where `hud.log` reads them.
- The AVX run passes. Compare its frames with the default run; game A/B with the HUD is optional.

**B11. D3DMetal shader-cache naming.** Proves: the uninstall cleanup rule (§4.3).

```bash
ls -la "$(getconf DARWIN_USER_CACHE_DIR)d3dm/"
```

Expected: one folder per program that ran (the test programs and the game). Record how the names relate to the
exe names.

**B12. F1 on D3DMetal.** Needs A10. Proves: F1 meets C1 and the test-program half of C4, so its pin can gain a
`verified` record.

```bash
. "$HOME/dev/src/personal/mac-game-porting/.spike/design/spk.sh"
D="$REPO/.spike/research/dl/judge-dappermint-4.8.1"; R1="$S/rt-4.8.1"; mkdir -p "$R1"; tar -xzf "$D/Libraries.tar.gz" -C "$R1"
E1="$S/eng-4.8.1-gptk"; [ -d "$E1" ] && chmod -R u+w "$E1" && rm -rf "$E1"; cp -c -R "$R1/Libraries" "$E1"; ditto "$S/gptk-copy/redist/lib/" "$E1/Wine/lib/"
cp "$E1/Wine/lib/wine/x86_64-windows/nvngx-on-metalfx.dll" "$E1/Wine/lib/wine/x86_64-windows/nvngx.dll"; ln -s ../../external/libd3dshared.dylib "$E1/Wine/lib/wine/x86_64-unix/nvngx.so"
B="$S/b12"; mkpfx "$E1" "$B"; run "$E1" "$B" gp-d3d12-smoke.exe; run "$E1" "$B" gp-d3d11-smoke.exe
```

Expected: both pass with the D3DMetal identity and are mapped. If they do, record `verified` on the 4.8.1 row;
its `default` stays false.

**B13. [background] Steam with GPTK deployed.** Proves: the Steam plus with D3DMetal present (stores open
questions).

Repeat A8, then A9, with `$S/eng-gptk` in a new bottle `$S/b13`. Also add `d3d12` = `""` for the helpers
(stores rec 5).

Expected: the sign-in window is reached, or the ladder rung that works is recorded.

### 15.C Which step decides which marker

| SPIKE marker | Step(s) | What a failure changes |
|---|---|---|
| Shell folders in the bottle (D9) | A1, A7 | replace the links after wineboot instead |
| `z:` removed (D9) | B5, B6 | `z:` → `exchange/` |
| Fallback renderers (F2) | A2 | F2 limited to what passed |
| Proxy-DLL rule (§8.4) | A3, B7 | adjust the override names or order |
| `sync` default (D15) | A4, B8 | keep `none`, or switch to msync |
| `CX_APPLEGPTK_LIBD3DSHARED_PATH` (D15) | B8 | keep unset, or set it per engine |
| Launcher (D11) | A5 | the osacompile applet (exp-04) |
| Warm-up per engine (§5.5) | A6 | warm up per runtime only |
| Default root with a space (§4.1) | A7 | default to `~/Library/Bottlesmith` |
| `.lnk` discovery (§7.5) | A8 | the `drive_c` diff only |
| Steam route (§12) | A9, B13 | stays experimental; recommend CrossOver |
| F1 (D4) | A10, B12 | F1 dropped |
| Path forms (§5.4) | A11 | normaliser readings |
| winetricks deps (§7.6) | A12 | deps from bundled redists only |
| GPTK licence and mount (§6.2, §6.3) | B1, B2 | hdiutil fallback first |
| Unmodified import (§6.3, §6.4) | B3, B4 | stop: C1 at risk |
| **C1 and C4 (D3)** | **B5, B6** | **re-run on F1, then CrossOver as control (§1.3)** |
| Engine switch (§6.5) | B9 | snapshot plus `wineboot -u` on every switch |
| Settings (§9) | B10 | drop or relabel keys |
| D3DMetal cache naming (§4.3) | B11 | keep before/after listing only |

---

## 16. Risks and open questions

### 16.1 Risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| 1 | **The free runtime rests on one maintainer chain** (dappermint builds, frankea mirrors). Its scripts are unlicensed, its releases are mutable, it has no attestation, and its x86_64 inputs come from the closed nixpkgs 25.05 channel (rt-15 to rt-17, rt-50, judge-01) | the pinned asset could vanish or be replaced; future builds may stall | sha256 pins (a replaced asset fails 51); cached archives for reinstall; F1 as a pin row; F2 renderers; the documented rebuild from `crossover-sources-26.3.0` (rt-31); LGPL source pointers |
| 2 | **Rosetta's general-purpose life ends with macOS 27**, and D3DMetal 4.0b3, libd3dshared and the runtime are x86_64 only (rt-36, rt-41, plat-19, gptk-27, perf-17) | the whole stack may stop on macOS 28 unless Wine counts as a "legacy game" | doctor warns on 28 and later; README limits; nothing to engineer around today |
| 3 | **GPTK 4 is a beta.** "4.0b3" may name two builds (gptk-25), and libd3dshared patches Wine's call tables (rt-40), so a Wine bump can break the pairing (rt open questions). A December final is only a guess (gptk-54, unverified) | silent content changes; ABI breaks | the build id includes SourceVersion and BuildVersion; per-file hashes; self-test before any switch; side-by-side engines and rollback |
| 4 | **C4 is not met yet**: the main menu has not been seen, and Screen Recording is a hands-on grant ([spike]) | the primary's C4 is only partly proven | spike B6 |
| 5 | **The GPTK licence scope.** Apple licenses the toolkit "for the sole purpose of developing, testing, or evaluating video games" (gptk-30). Running owned games through it is the user's own decision | legal ambiguity | quote it verbatim; give no legal advice; ship no Apple files; human-only acceptance (D10). **The user decides how the README describes the project's purpose** |
| 6 | **The licence gate is only bottlesmith's prompt**: hdiutil mounted the SLA image silently (plat-32), and `diskutil`'s behaviour is unknown (gptk open question 1) | acceptance could be skipped by a script | read and show the SLA before mounting; record its hash; deny rules for Claude; spike B2 |
| 7 | **The CLT is required**, its python3 is 3.9.6 and past upstream EOL (rel-08), Apple may change it (plat-30), and a fresh-Mac CLT dialog flow cannot be tested here without removing the CLT | setup could break on a future macOS | 3.9 syntax tested on 3.14 too; `BOTTLESMITH_PYTHON`; stage 0 explains the next step without Python; stubbed stage-0 tests; spike A13 |
| 8 | **Root steps are untested on this Mac** (sudo is denied by the user's settings): Rosetta install, Homebrew.pkg install | a real fresh-Mac run may hit a surprise | stubbed tests of every branch; the commands come from Apple's and Homebrew's docs (plat-12, plat-17); first real use on a fresh Mac or VM is a follow-up |
| 9 | **Native-first DLL loading**: proxy DLLs in game folders beat D3DMetal unless overridden (compat-42); the evidence is static | wrong renderer, silently | inspection flags them; the `=b` override; the D3DMetal proof; spikes A3 and B7 |
| 10 | **Apple's d3d10 replaces Wine's in GPTK engines** (gptk-43) | D3D10 games break there | route D3D10 to `+none` with DXVK; a `d3d10_smoke` test program is a build-stage follow-up |
| 11 | **Steam** on 4.8.3: the P2P assert (stores-23), #403 (rt-35), CEF black windows (stores-17, stores-18), and no sign-in window in 2 min in the spike (judge-17) | the secondary route may not work | best effort, a state-reporting detector, the retry ladder, CrossOver recommended; spikes A9 and B13 |
| 12 | **TCC attribution for launchers** is unverified (plat-37), and so are the launcher's Dock behaviour and alerts | prompts may name the wrong app | the stub waits as the parent; usage keys; spike A5; the osacompile fallback |
| 13 | **Removing `z:` may break path conversions** (inference from libd3dshared's `ntdll_get_dos_file_name`, rt-40) | D3DMetal or games fail | spikes B5 and B6; `z:` → `exchange/` fallback |
| 14 | **macOS 27.3 here is a beta** (plat intro; game-test-tool exists only on betas, plat-20) | behaviour may change at release | re-run Tier B on the release build |
| 15 | **Inspection blind spots**: VAC and Denuvo have no file marker (compat-12); DIE's Denuvo rule is only a hint (compat-59); GOG multi-part installers may not be inspectable (compat-52) | a wrong or missing verdict | verdicts say "markers found", never "safe"; per-title tiers never block |
| 16 | **D3DMetal links CoreAnalytics** and holds a usage-statistics event (perf-n14, purpose inferred) | conflicts with "no telemetry" expectations | README disclosure; bottlesmith sends nothing, and sets `HOMEBREW_NO_ANALYTICS=1` on its own brew calls (judge-18) |
| 17 | **MoltenVK is deprecated by Khronos** (perf-35) | the DXVK and vkd3d fallbacks age | F2 is a fallback, not the goal; revisit if the runtime moves to KosmicKrisp |
| 18 | **The skills depend on Claude Code behaviour that is undocumented**: whether auto mode keeps skill `allowed-tools`, whether a grant survives AskUserQuestion, and whether quoted paths with spaces match the rules (claudecode open questions 1, 3, 5; claudecode-57) | extra permission prompts | the guards live in the CLI, so the worst case is more prompts; doctor warns about repo paths with spaces |
| 19 | **Disk use**: a runtime is about 1.4 GB, the toolchain about 0.8 GB while building, each bottle about 0.6 GB plus the game; clones are free only on the same APFS volume (rel-22, devtools-48) | space pressure | pre-checks (44); the toolchain is deleted after the build; clones by default |
| 20 | **The rename to bottlesmith** (D1) | the user may prefer "gameport" | a single search-and-replace before the first commit; the decision rests on the brief's own rule |

> **Amended (DOC-12):** risk 3's "self-test before any switch" holds for the default engine for new games only. A
> `--game` switch assembles the engine if needed but runs no self-test (§6.5, SPEC R-RT-13). The gameport-update
> skill proves the engine a moved game names with `selftest all --engine <id> --require-d3dmetal` (without
> `--require-d3dmetal` on a `+none` engine) before the game's test launch, unless that engine's self-test passed
> already.

### 16.2 Open questions for the main session or the user

1. **Name:** is the rename to `bottlesmith` accepted (D1)? It must be settled before the scaffold commit.
2. **README wording of the licence scope** (risk 5): how should the project describe its purpose?
3. **Main menu** (B6): Screen Recording must be granted to the terminal app for the screenshot.
4. **Steam** (A9, B13): does 4.8.3 reach the sign-in window with this scoping? Are Core Fonts or VC++ needed?
5. **`diskutil image attach` and the SLA** (B2); a nested full-toolkit image (gptk-06, unverified).
6. **Defaults to flip after measurement:** `sync` (A4, B8), `cpu.advertise_avx` (B10) and
   `CX_APPLEGPTK_LIBD3DSHARED_PATH` (B8).
7. **The warm-up policy** (A6): per engine or per runtime?
8. **A `testprogs/d3d10_smoke.c`** for the d3d10 risk (risk 10): include it in the build stage?
9. **F3 (CrossOver for owners)** stays out of v1. Does the user want it sooner?
10. **Agility SDK titles** that ship `D3D12\D3D12Core.dll`, given that GPTK brings its own d3d12core (compat-53,
    compat open question 2).
11. **The Unity shared-texture video path on D3DMetal** (unity open questions): B6 covers the boot videos of one
    title only.
12. **Is `~/Applications/Bottlesmith` acceptable** for launchers? It is outside the root, recorded, and removed by
    uninstall.

---

## Appendix A. Facts the judge checked today (2026-11-18)

Raw copies are in the session scratchpad. Nothing was installed, mounted, run from a download, or written outside
the scratchpad, apart from this file.

| ID | Fact | Source | Checked via |
|---|---|---|---|
| judge-01 | frankea/winecx-gptk `runtime-v4.8.3` (2026-11-15T00:50:16Z) is still frankea's newest release; the one before is runtime-v4.6.4 (2026-08-29). `immutable: false`. Assets: `Libraries.tar.gz` 479,015,992 B `sha256:08ffabd7…8818`, `Libraries.tar.gz.sha256` 83 B, `WhiskyWineVersion.plist` 501 B | GitHub releases API | `gh api repos/frankea/winecx-gptk/releases/tags/runtime-v4.8.3` |
| judge-02 | dappermint/winecx-gptk `runtime-v4.8.1` (2026-10-25T22:42:53Z) is dappermint's newest release, not immutable. `Libraries.tar.gz` 458,712,088 B, `sha256:e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`. Its notes pin "winecx \| `9f3f6447844add700bc0dde650e4f398fd5f69ab`", dxvk 1.10.3, dxmt 0.80 and moltenvk 1.4.2 | GitHub releases API | `gh api repos/dappermint/winecx-gptk/releases/tags/runtime-v4.8.1` |
| judge-03 | Homebrew 7.0.14: `Homebrew.pkg` 155,283,700 B, `sha256:8d7adb3cf2cd26a6fcdc3b93570e7e1ce79e832d780a52e5ba672a303dbf3789`, release `immutable: true` | GitHub releases API | `gh api repos/Homebrew/brew/releases/tags/7.0.14` |
| judge-04 | **gameport:** `gameport-project/gameport-app` is GPL-3.0, 46 stars, last pushed 2026-11-10, "Play your Android version of Steam games on Quest, Pico and any Android device". The GitHub user `gameport` exists (2015). **bottlesmith:** GitHub user 404; repository search total 0; "No available formula with the name "bottlesmith""; no cask; PyPI, npm, crates.io and RubyGems 404; no local command | GitHub API; Homebrew; registries | `gh api`; `brew info --json=v2`; `curl -w %{http_code}` with a generic User-Agent |
| judge-05 | ShellCheck v0.11.0 `ShellSupport.hs`: under `-s sh` it warns "In POSIX sh, … undefined." for process substitution (SC3001), brace expansion (SC3009), `[[ ]]` (SC3010), arrays (SC3030), `set -o pipefail` (SC3040), `local` (SC3043), and bash variables including `EPOCHSECONDS` and `EPOCHREALTIME`. Under dash these are errors ("In dash, … not supported.") | raw.githubusercontent.com/koalaman/shellcheck/v0.11.0/src/ShellCheck/Checks/ShellSupport.hs | `curl` + `grep` |
| judge-06 | In the runtime's Wine (winecx `9f3f644`, `dlls/shell32/shellpath.c`), `create_link()` takes each shell folder's target from `XDG_*_DIR` in `$WINE_HOST_XDG_CONFIG_HOME/user-dirs.dirs`. Values must be double-quoted and start with `/` or `$HOME/`; otherwise it falls back to `$HOME/…`. CrossOver Hack 12791 makes Desktop a real folder holding `My Mac Desktop` → `XDG_DESKTOP_DIR`. mountmgr's `set_shell_folder` ignores nonexistent targets, unlinks old links and rmdirs empty folders before linking. ntdll passes host `XDG_*` as `WINE_HOST_XDG_*` | the experience designer's copies of the 9f3f644 sources in `.spike/research/experience/src/` | `sed`/`grep` (re-read by the judge; confirms exp-05) |
| judge-07 | The spike prefix `.spike/pfx/gptk-tests` has `Documents`, `Downloads`, `Music`, `Pictures` and `Videos` as symlinks to the real home folders (`Videos` → `~/Movies`), `Desktop` as a real folder containing `My Mac Desktop -> ~/Desktop`, `dosdevices` with `c: -> ../drive_c` and `z: -> /`, and no `windata` | the spike prefix | `ls -la` |
| judge-08 | In the same 9f3f644 sources: `dlls/ntdll/unix/server.c` lines 1350-1355 create `dosdevices/c:` and `z:` only when `mkdir("dosdevices")` succeeds, so a removed `z:` is not recreated. `programs/winemenubuilder/cxmenu.c` sets `cx_mode = 1` and runs `wineshelllink`; `winemenubuilder.c` writes `windata\cxmenu`; shell32's `StartLinkProcessor` runs `winemenubuilder.exe` for every saved link | `.spike/research/experience/src/` copies | `grep -n` (confirms exp-06, exp-07 and min-03) |
| judge-09 | CrossOver 26.3's `wine` script, lines 696-697: `# Fix for .NET 7/8 apps under Rosetta` and `$ENV{DOTNET_EnableWriteXorExecute} = "0";`, unconditional. Line 693 puts the GStreamer registry in CrossOver's own Application Support folder | `~/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/CrossOver-Hosted Application/wine` | `sed -n`, `grep -n` |
| judge-10 | `diskutil image` subcommands: attach, info, create, resize and chpass (no detach). `diskutil eject [force] MountPoint\|DiskIdentifier\|DeviceNode`. `diskutil image attach` takes `--readOnly`, `--nobrowse`, `--mountPoint`, `--mountOptions`, `--noMount`, `--plist` and `--shadow` | this Mac | usage output only |
| judge-11 | Wine 11.19 `dlls/ntdll/loader.c` line 1179: `ERR("Library %s (which is needed by %s) not found\n"`; line 1462: `"mscoree.dll not found, IL-only binary %s cannot be loaded"` | raw.githubusercontent.com/wine-mirror/wine/wine-11.19/dlls/ntdll/loader.c | `curl` + `grep -n` |
| judge-12 | `/usr/bin/plutil -extract <key.path> raw -o - file.json` reads JSON (rc 0, including `list.0.id`); a missing key gives rc 1 with "No value at that key path". plutil links no libxcselect | this Mac | test file in the scratchpad; `otool -L` |
| judge-13 | A stdlib Python reader of the user's DMG `koly` trailer (XMLOffset/XMLLength big-endian at bytes 216-231) found one `'RTF '` resource with ID 5002 named "English SLA": 18,254 bytes, sha256 `5abb2d059be217663b00e8fd37e14411d374e11d17e3b744eebd49b8d17118c8`. That equals `shasum -a 256` of `License.rtf` on the already-attached volume. DMG size 26,630,502 B | `~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg` (read-only); `.spike/mnt/gptk-probe/License.rtf` | `/usr/bin/python3 -I`; `shasum` |
| judge-14 | `/bin/dash` exists (420,992 B); `/private/var/select/sh -> /bin/bash`; CLT python3 is 3.9.6; the CLT's clang is "Apple clang version 21.0.0"; `CFUserNotification.h` is in the CLT SDK; `/usr/bin/readlink -f` works and `/bin/realpath` exists | this Mac | `ls -l`, `--version` |
| judge-15 | The launcher stub (Appendix C) compiles with the CLT's clang and `-O2 -Wall -Wextra -Werror -isysroot "$(xcrun --sdk macosx --show-sdk-path)"`, and comes out `adhoc,linker-signed`. Without `-isysroot`, the CLT clang cannot find the CoreFoundation headers. Two builds of the same source differ (byte 977), so the binary is built once and copied | the scratchpad (compiled, never run) | `clang`, `codesign -dv`, `cmp` |
| judge-16 | Spike layout: `.spike/rt/winecx-gptk-4.8.3/Libraries/{Wine,DXVK,DXMT}`; `.spike/rt/winecx-4.8.3+gptk-4.0b3/{Wine,DXVK,DXMT,WhiskyWineVersion.plist}` (no `Libraries/` level); `build/testprogs/gp-{d3d11-smoke,d3d12-smoke,mf-smoke,winlist}.exe`; `.tools/llvm-mingw-20261104-ucrt-macos-universal/bin/{x86_64-w64-mingw32-clang,llvm-objdump}`; the GPTK volume still attached at `.spike/mnt/gptk-probe`; `SteamSetup.exe` cached in `.spike/dl/steamsetup/`; the runtime tarball's top level is `Libraries/`. `.gitignore` ignores `lib/`, `lib64/`, `build/`, `*.so`, `*.spec` and `*.manifest`; `LICENSE` is the Unlicense. `docs/PROGRESS.md`: the 4.0b3 image is in `~/Downloads`, licence acceptance for test runs was authorized and logged, and sudo is denied by the user's settings. The test programs take `--frames --seconds --width --height --report`, and `gp-mf-smoke` takes no arguments | the repo | `ls`, `grep`, `sed` |
| judge-17 | `.spike/run-snap.sh` exports only `WINEPREFIX`, `WINEDEBUG` and `GST_DEBUG` (no `WINEMSYNC`). The Steam spike timeline: installer exit=0 in 3 s; 8 polls over about 2 min, each showing only `title="Steam"`; "steam process exited"; `signin_window_found=0`; `steam exit=42`; `ps.txt` shows a `Steam.exe` with etime 00:10 (confirms exp-11) | `.spike/run-snap.sh`; `.spike/runs/steam-gptk-1/{timeline,ps}.txt` | `cat` |
| judge-18 | Homebrew 7.0.14's manpage: "`HOMEBREW_NO_ANALYTICS` — If set, do not send analytics." | `/opt/homebrew/docs/Manpage.md` line 4989 | `sed -n` |

Also re-checked today, and confirmed as the drafts state them:
- `man ditto` lists `--noqtn` (min-07);
- `man codesign`: exit 0, and 3 for "failed to satisfy the requirement specified with the -R option" (rel-11);
- `man sysexits`: EX_USAGE (64) to EX_CONFIG (78) (rel-12);
- `man cp`: `-c` uses clonefile and falls back to copyfile (rel-09);
- Inno Setup: "A fully qualified pathname must be specified"; `/SUPPRESSMSGBOXES` "Only has an effect when
  combined with /SILENT or /VERYSILENT"; "Setup was successfully run to completion" (rel-01, rel-02);
- NSIS: `/D` "must be the last parameter used in the command line and must not contain any quotes" (rel-03).

## Appendix B. Draft-only lookups this design relies on

These IDs come from the drafts' own appendices, not from the topic files.

| ID | Used for | Status |
|---|---|---|
| rel-01, rel-02, rel-03, rel-09, rel-11, rel-12 | installer switches and codes; `cp -c`; codesign exit codes; the sysexits range | re-checked today (Appendix A) |
| rel-04, min-12, exp-08 | msiexec switches | designer-verified; each switch is SPIKE-free but untested under Wine; MSI is the least common GOG case |
| rel-05, min-05, exp-07 | winemenubuilder behaviour | re-checked from source (judge-08) |
| rel-06 | an empty load order disables a DLL | consistent with perf-21 |
| rel-07 | winetricks honours `XDG_CACHE_HOME` | **SPIKE: A12** |
| rel-08, min-14 | Python 3.9 end-of-life | designer-verified (PEP 596) |
| rel-13, rel-15 | `/bin/dash`; `launchctl managername` | rel-13 re-checked (judge-14); rel-15 in spike A13 |
| rel-18, min-18 | runtime layout (mono, gecko, i386, DXVK x32) | consistent with judge-16 |
| rel-20, exp-12 | test-program output keys and exit codes | re-checked (judge-16) |
| rel-22 | disk use figures | designer-measured; used only for warnings |
| min-03, exp-05, exp-06 | `z:` and shell-folder creation | re-checked (judge-06, judge-08) |
| min-04 | shell32 links only missing folders | consistent with judge-06 |
| min-06 | removable volumes get drives | designer-verified; an accepted residual exposure |
| min-07, min-09, min-17, min-19 | `ditto --noqtn`; no `diskutil image detach`; `.gitignore`; LICENSE | re-checked (Appendix A, judge-10, judge-16) |
| min-13 | VC++ redist switches; floating permalinks | designer-verified |
| min-15, min-16 | Inno and NSIS markers | designer-verified; used as detection data, with synthetic fixtures |
| min-20 | bsdtar refuses `..` | designer-verified (`man bsdtar`) |
| exp-04 | the osacompile applet (fallback launcher) | designer-verified, never run; fallback only |
| exp-09 | dragged-path escaping is undocumented | **SPIKE: A11** |
| exp-11 | Steam spike behaviour | re-checked (judge-17) |
| exp-13 | the full License.rtf hash | re-checked (judge-13) |
| exp-14 | `ps -E` cannot scope Wine processes | designer probe; the design avoids that scoping |
| exp-15 | AppleScript error numbers carry the exit status | designer probe; the launcher passes text as argv anyway |

## Appendix C. `launcher/stub.c` (compiled today, judge-15)

> **Amended (DOC-03, build-150):** this is the listing the judge compiled. The tool builds `launcher/launcher.c`,
> which uses the gameport names and handles one more case: when the tool exits 126 or 127, sh's codes for a
> checkout that was moved or deleted, it shows the missing-or-moved alert and exits 93.

```c
#include <CoreFoundation/CoreFoundation.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

static void alert(CFStringRef message)
{
    CFUserNotificationDisplayAlert(0, kCFUserNotificationStopAlertLevel, NULL, NULL, NULL,
                                   CFSTR("This game could not start"), message, CFSTR("OK"),
                                   NULL, NULL, NULL);
}

static int plist_string(CFBundleRef bundle, CFStringRef key, char *out, CFIndex size)
{
    CFTypeRef value = CFBundleGetValueForInfoDictionaryKey(bundle, key);
    return value != NULL && CFGetTypeID(value) == CFStringGetTypeID() &&
           CFStringGetCString((CFStringRef)value, out, size, kCFStringEncodingUTF8);
}

int main(void)
{
    char tool[4096];
    char game_id[256];
    CFBundleRef bundle = CFBundleGetMainBundle();

    if (bundle == NULL || !plist_string(bundle, CFSTR("BottlesmithTool"), tool, sizeof tool) ||
        !plist_string(bundle, CFSTR("BottlesmithGameId"), game_id, sizeof game_id)) {
        alert(CFSTR("This launcher is damaged. Rebuild it with: bottlesmith game launcher <id> rebuild"));
        return 90;
    }
    if (access(tool, X_OK) != 0) {
        alert(CFSTR("bottlesmith is missing or was moved. Run ./setup in your bottlesmith folder; your games are safe."));
        return 93;
    }
    char *argv[] = {tool, "game", "launch", game_id, "--from-launcher", NULL};
    pid_t pid;
    if (posix_spawn(&pid, tool, NULL, NULL, argv, environ) != 0) {
        alert(CFSTR("bottlesmith could not be started."));
        return 87;
    }
    int status = 0;
    while (waitpid(pid, &status, 0) < 0) {
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
```

Build (once per tool version, at setup):

```text
"$(xcode-select -p)/usr/bin/clang" -O2 -Wall -Wextra -Werror -mmacosx-version-min=15.0 -arch arm64 \
  -isysroot "$(/usr/bin/xcrun --sdk macosx --show-sdk-path)" -framework CoreFoundation -o launcher launcher/stub.c
```

