# gameport

gameport sets up an Apple silicon Mac to run Windows games you own, and takes one such game from its folder or
installer on your disk to a launcher you double-click in Finder. The game runs unmodified in its own Wine
bottle, with its Direct3D 11 and 12 graphics on Apple's D3DMetal, the libraries in Apple's Game Porting Toolkit
(GPTK) 4. gameport is a command-line tool plus Claude Code skills: `./setup` prepares the Mac with one command,
and `/gameport <path>` in Claude Code does the porting.

gameport is for games you own and give it by local path. It ships no game files, no Apple files and no cracks,
it never searches your disk for games, and it never documents, suggests or performs a way around DRM or
anti-cheat.

[Quick start](#quick-start) · [What you will be asked to do](#what-you-will-be-asked-to-do) ·
[How it works](#how-it-works) · [Setup options](#setup-options) · [Claude Code skills](#claude-code-skills) ·
[Commands](#commands) · [Known limits](#known-limits) ·
[Games that cannot run here](#games-that-cannot-run-here) · [Troubleshooting](#troubleshooting) ·
[Uninstall](#uninstall) · [Legal notes](#legal-notes) · [Exit codes](#exit-codes)

## Quick start

You need an Apple silicon Mac with macOS 15 or later (gameport targets macOS 27; gptk-28), an administrator
account for the first setup, Claude Code 2.1.311 or later (the stable Homebrew cask today; claudecode-39), and
free disk space: about 1.3 GB for the Wine runtime plus its 0.4 GB download and the compiler's 0.1 GB download,
both kept for reinstalls, about 0.8 GB more while setup builds its test programs, and for each game about 0.6 GB
plus the game itself (rt-13, tool-04, rel-22, spike-136). Before it copies a game, a port's plan asks for
2.0 GB free when the game is on the same volume as the gameport root, where the copy is an APFS clone, and for
the game's size plus 10 % when it is on another volume. An installer also needs room for what it installs: its
own size again, plus 2.0 GB when it comes from another volume.

To install Claude Code, follow its install page: https://code.claude.com/docs/en/setup (build-156).

1. **Copy or clone this folder**, for example to `~/gameport`. A path without spaces is best: with spaces, the
   skills' pre-approved commands may not match, which means extra permission prompts (`bin/gameport doctor`
   warns). Keep it out of Desktop, Documents and Downloads, which macOS guards with its own permission prompts
   (plat-36). On a Mac without Apple's Command Line Tools, `git clone` opens Apple's install dialog first,
   because `/usr/bin/git` is one of the macOS shims that ask for those tools (plat-13); copying a downloaded
   folder avoids that.
2. **Download Apple's "Evaluation environment for Windows games"** yourself: open
   https://developer.apple.com/games/game-porting-toolkit/, sign in with your Apple Account, click "Download
   the evaluation environment for Windows games", and leave the `.dmg` in `~/Downloads` (gptk-01, gptk-05).
   The download needs your sign-in, so no tool can fetch it for you (gptk-02, gptk-03).
3. **Run `./setup`** in Terminal, in this folder:

   ```sh
   cd ~/gameport   # wherever you put this folder
   ./setup
   ```

   It shows its plan, then asks only for what only you can give (next section). Running it again is safe: every
   finished step is skipped, and a `--no-homebrew` or `--no-gptk` you gave once still holds.
4. **Start Claude Code at the root of this folder** and run the porting skill with the game's folder or
   installer. Type `/gameport ` and drag the folder from Finder into the window, or type the path:

   ```sh
   cd ~/gameport
   claude "/gameport ~/Games/My Game"
   ```

   The skill inspects the game read-only, tells you what it found and how likely the game is to work, shows
   its plan and asks before it copies anything.
5. **Double-click the launcher** that the skill made in `~/Applications/Gameport` (in Finder: your home folder,
   then Applications, then Gameport).

## What you will be asked to do

Some steps only you can do. gameport never waits silently for them: it stops with its own exit code, says
exactly what to do, and the same command continues at the first unfinished step once you have done it. Claude
Code hands these steps to you; it never types or sees a password, an Apple Account, a store sign-in or a
two-factor code.

| Code | When | What you do |
|---|---|---|
| [10](#exit-10) | Rosetta 2 or Homebrew needs installing | type your administrator password once, in the Terminal that runs `./setup` |
| [11](#exit-11) | Apple's Command Line Tools are missing | click Install, then Agree, in Apple's dialog; then run `./setup` again |
| [12](#exit-12) | Rosetta 2 is missing | type `yes` at `./setup`'s prompt for Apple's software licence agreement for Rosetta, or run `./setup --agree-rosetta-license` yourself; Apple lists its licence agreements at https://www.apple.com/legal/sla/ (build-145) |
| [13](#exit-13) | no GPTK image was found | download it from Apple as in the quick start, then run `./setup` again |
| [14](#exit-14) | Apple's GPTK licence is not accepted | read it and type `accept` at the prompt of `./setup` or of `bin/gameport gptk import -- '<dmg>'` |
| [16](#exit-16) | macOS denied access to Downloads, Desktop, Documents or a volume | allow the app you run gameport from under Privacy & Security > Files & Folders, or move the file |
| [17](#exit-17) | a screenshot was requested | grant Screen & System Audio Recording to that app |
| [18](#exit-18) | Steam's sign-in window is up | sign in there, in Steam's own window |
| [19](#exit-19) | a game installer's window is open | finish it there (that is where you accept the vendor's licence), then `bin/gameport port --resume <id>` |
| [20](#exit-20) | a deletion, an uninstall, or an undo that puts a snapshot back needs confirming | run it in Terminal and type the confirmation word |
| [21](#exit-21), [22](#exit-22), [24](#exit-24) | a path, a choice or an opt-in is needed | answer the question the skill asks |
| [23](#exit-23) | only a person can tell whether the main menu is on screen | look at the game window and say what you see |
| [25](#exit-25) | a silent install, or a Windows dependency under Microsoft's licence (corefonts, vcrun2022, d3dcompiler_47), needs your acceptance of that licence | use the installer's own window (the default); for a dependency, type `accept` at the prompt of `bin/gameport game deps <id> add <verb>`, which names the licence |
| [26](#exit-26) | a step needs the Mac's desktop session: Apple's dialog, a launcher, a game or an installer's window | run it on the Mac itself, not over SSH |

Licences stay your choice. The tool accepts Apple's GPTK licence, Rosetta's licence, an installer's licence or
the licence of a Windows dependency it installs (Microsoft's, for the core fonts, the Visual C++ runtime and
d3dcompiler_47) only at its own prompt in Terminal or through a flag that names it. A Claude Code skill passes
such a flag only after you choose "I accept" in a question that showed the licence scope and the path of its
full text (for a dependency, the licence's name and where its text is); a timeout or an unclear answer never
counts. Deleting a game, uninstalling, or an undo that puts a snapshot back (your saved games roll back with
it) follows the same rule, and `--yes` approves a plan, never a licence or a deletion.

## How it works

```text
 pinned Wine runtime ---------------+
 (winecx-gptk runtime-v4.8.3,       |
  Wine 11.19, fetched from upstream) +--> engine --------------> bottle ----------------> Finder launcher
                                    |    (APFS clone of the     (one isolated Wine        (~/Applications/
 your GPTK 4 libraries (D3DMetal),  |     runtime with Apple's   prefix per game, with     Gameport/<Title>.app)
 copied unmodified from your image -+     files laid over it)    its saves and logs)
```

- **Runtime.** The default runtime is frankea/winecx-gptk `runtime-v4.8.3`: Wine 11.19 with CrossOver 26.3's
  macOS patches (rt-13, rt-14). Setup downloads it from its upstream release with curl and uses it only when
  its size and sha256 match `data/pins.json`. It holds no Apple files (rt-17).
- **GPTK.** Setup imports Apple's D3DMetal from your own image after you accept Apple's licence: it reads the
  licence before mounting anything, mounts the image read-only, checks Apple's code signatures, the layout and
  the version, refuses native code outside Apple's two signed components ([52](#exit-52), or [54](#exit-54) for
  one without x86_64 code), checks every file's hash against the builds it has on record, and copies the files
  unmodified (gptk-12, gptk-13, gptk-22, gptk-23, gptk-32). A build that is not on record, or differs from its
  record, imports with a warning that names the differences, and brings only Apple's documented layout. The
  D3DMetal 4.0b3 libraries are x86_64 only, so everything runs under Rosetta 2 (rt-41).
- **Engine.** An engine is one runtime plus one GPTK build: an APFS clone of the runtime with Apple's files laid
  over it byte for byte, as Apple's Read Me describes (gptk-16). Before it becomes the default for new games, it
  must pass the D3D11 and D3D12 self-tests, which prove D3DMetal rendered by two signals: the adapter D3DMetal
  reports and its framework loaded in the process (perf-29, rt-43). Runtimes, GPTK builds and engines live side
  by side, so an update never changes a working game until you move it.
- **Bottle.** Each game gets its own Wine prefix. Windows programs see only the bottle: Wine's drive that maps
  the whole Mac is removed, the Documents, Downloads, Desktop and other shell folders point into the bottle,
  Wine's menu builder is off, and every symlink must resolve inside the bottle (spike-155 to spike-158). Wine,
  GStreamer and DXVK keep their caches in the gameport root (`GST_REGISTRY_1_0`, `XDG_CACHE_HOME`,
  `DXVK_STATE_CACHE_PATH`; spike-152). The game is copied into the bottle by default (an instant APFS clone on
  the same volume, spike-53) and gameport never writes to your original folder. Your saved games live inside
  the bottle (spike-165).
- **Launcher.** A small app in `~/Applications/Gameport` that starts the game through `bin/gameport` and waits
  for it (spike-170 to spike-177); when something is missing, or this folder was moved, it shows an alert
  instead (build-150). It is named after the game's title; a second game with the same title gets
  `<Title> (<id>).app`. It is built and signed on your Mac and never changed afterwards, because any change
  resets the macOS permissions you granted it (plat-39).
- **Recipe.** Each game's settings, fixes, verdict and test results are kept in a recipe you can export and
  share. It holds no game files and no personal paths; machine-local details stay in a separate file.

Everything gameport keeps is in one folder, `~/Library/Application Support/gameport` (or the root you choose),
plus the launchers and the D3DMetal shader-cache folders that appear for your games under
`$(getconf DARWIN_USER_CACHE_DIR)d3dm/` (gptk-39, spike-167). gameport records exactly those, removes them on
uninstall, and writes nowhere else: no `~/.wine`, no `~/.cache`, no shell profile. The one other file is
`~/Library/Caches/gameport-stage0-installed`, where `./setup` notes what it installed until stage 1 records it,
so a run that stops early does not lose, for example, your Rosetta licence acceptance; uninstall removes it
too.

### Without a GPTK image

Setup still installs everything else, including the runtime-only engine and its self-test, then exits with code
[13](#exit-13) and Apple's download steps. Games still port: D3D10 and D3D11 games run on DXVK and D3D12 games
on Wine's vkd3d (spike-47, spike-50), the plan says plainly that D3DMetal is not available, and the recipe is
marked provisional. After you import GPTK later, nothing switches by itself: setup's GPTK step and
`bin/gameport gptk import` list each game still on DXVK or vkd3d with the one recorded, reversible change that
moves it, `bin/gameport game set <id> engine=default`, which you follow with a test launch. A game on the GPTK
engine is no longer provisional: doctor stops listing it, and keeping that change clears the mark in its
recipe. `./setup -- --no-gptk` records that you want no GPTK and exits 0; later runs of `./setup` keep that
choice until you import an image with `./setup -- --gptk <dmg>` or `bin/gameport gptk import <dmg>`.

## Setup options

`./setup` (stage 0, a POSIX shell script) checks the Mac, installs Apple's Command Line Tools through Apple's
own dialog, Rosetta 2 after you accept its licence, and Homebrew 7.0.14 when it is missing (from its signed,
notarized package, plat-12), then hands over to `bin/gameport setup` (stage 1), which installs the runtime,
winetricks, the test programs, the launcher binary and GPTK, and runs the self-tests. A winetricks that setup
installs is pinned (`brew pin winetricks`), so Homebrew upgrades leave it at the version setup tested; one you
already had is left as it is (plat-09, build-125).

| `./setup` option | What it does |
|---|---|
| `--dry-run` | show the plans of both stages and change nothing (exit 0) |
| `--check` | exit 3 if any step would run, 13 if only the GPTK import is left and no image is there, 0 if none would |
| `--non-interactive` | never prompt: an answer only you can give ends the run with its own code |
| `--agree-rosetta-license` | accept Apple's software licence agreement for Rosetta without the prompt (type it yourself); Apple lists its licence agreements at https://www.apple.com/legal/sla/ (build-145) |
| `--no-homebrew` | set up without Homebrew, so without winetricks and its Windows dependencies; config.json records it, so later runs keep this choice |
| `--with-homebrew` | use Homebrew and winetricks again after an earlier `--no-homebrew` |
| `--uninstall` | remove what gameport installed (runs `bin/gameport uninstall`; see [Uninstall](#uninstall)) |
| `-- OPTIONS` | pass the options after `--` to stage 1 (or to the uninstaller) |

Stage-1 options go after `--`; `./setup` refuses any other option before it (exit 2):

| Stage-1 option | What it does |
|---|---|
| `--gptk PATH` | import GPTK from this `.dmg`, mounted volume or folder instead of looking in `/Volumes` and `~/Downloads`; a folder must hold `redist/lib` and, for a build gameport knows, Apple's three notices. A PATH that names no GPTK image stops stage 1 before its first step, with [30](#exit-30) when nothing is there or [54](#exit-54) when it is not a GPTK image; stage 0 may first install the Command Line Tools, Rosetta or Homebrew. `--dry-run` and `--check` say so once they reach stage 1 |
| `--no-gptk` | set up without GPTK on purpose (exit 0); config.json records it, so later runs keep this choice until `--gptk PATH` or `bin/gameport gptk import` imports an image |
| `--accept-gptk-license` | accept Apple's GPTK licence without the prompt (type it yourself, after reading it: the flag only names the file that holds the text) |
| `--keep-toolchain` | keep the compiler used for the test programs instead of deleting it after the build |
| `--skip-selftest` | skip the D3D11, D3D12 and media self-tests; on a first setup no engine is then proven, so new games get no default engine and a port needs `--engine <id>` until `./setup` runs again without it |
| `--offline DIR` | take setup's pinned downloads, the Wine runtime and llvm-mingw, from the download cache or DIR (under their download names) instead of the network, still checking every hash. It does not cover Homebrew, winetricks or Steam's installer, so a missing winetricks is still installed over the network; `runtime install` and `store steam install` have no such option |
| `--root DIR` | keep gameport's state in DIR: a new or empty folder, or a root gameport made before (what an uninstall left there included); a link at the default path points there, so no shell profile changes |
| `--repair` | re-check what setup installed and repair it |

```sh
./setup --dry-run
./setup -- --gptk ~/Downloads/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg
./setup -- --root ~/Games/gameport-root
```

Setup exits 0 when everything is done, 13 when only the GPTK image is missing, and 85 when a self-test fails
(that engine is kept as unproven and never becomes the default). `--check` exits 3 while a step would run, and
13 (not 3) when the only work left is the GPTK import and no image is there.

## Claude Code skills

Start `claude` at the root of this folder. That is the only start that also loads `.claude/settings.json`
(claudecode-42). Its deny rules, `Bash(*sudo *)`, `Bash(*sudo)`, `Bash(*xattr *)` and `Bash(*spctl *)`, refuse
any command Claude tries in which `sudo` is followed by a space or ends the command, or `xattr` or `spctl` is
followed by a space. Its ask rules make Claude Code show you the exact command, even in auto mode (build-97),
before it runs a licence flag (`--accept-gptk-license`, `--agree-rosetta-license`, `--accept-installer-eula`),
`--confirm`, `--delete-games`, `--remove-brew-formulae`, `game launcher <id> remove`, or `./setup`
(`Bash(./setup*)`, `Bash(*/setup)`, `Bash(*/setup *)`, and `Bash(*sh setup*)` for `sh setup` or `bash setup`),
on top of the skills asking you first. These rules match the command's text only, so they back up the skills'
own rules and are no security boundary (claudecode-19, claudecode-20). The skills call this folder's
`bin/gameport` with `--json --non-interactive` and branch on its exit codes.

| Skill | Who can start it | Use it to |
|---|---|---|
| `/gameport <path>` | You, or Claude when you ask it to port a game | port a Windows game from its folder or installer to a Finder launcher: inspect, plan, copy, test-launch, fix one change at a time, then the launcher and the recipe |
| `/gameport-troubleshoot [game id]` | You, or Claude when you report a problem | a game that will not start, crashes, shows a black screen or has no video or sound |
| `/gameport-tune [game id]` | You, or Claude when you ask for it | one performance or display setting at a time: the Metal HUD, a frame-rate cap, MetalFX upscaling, sync mode, and more |
| `/gameport-setup` | You only (`disable-model-invocation: true`) | check and repair this Mac's setup through `bin/gameport doctor`, or plan an uninstall |
| `/gameport-update` | You only (`disable-model-invocation: true`) | import a newer GPTK image or runtime side by side, prove it with the self-tests, switch or roll back |

`/gameport` is the main skill. It takes the path only from you: with no path it asks, and it never searches
your disk or guesses a folder. `/gameport-setup` and `/gameport-update` are user-only because they can run
destructive steps when you ask (an uninstall, removing an old version), always with the tool's own confirmation
(claudecode-15). The other three change nothing without asking first, and every change they make can be undone.

Review each skill's `allowed-tools` list in `.claude/skills/*/SKILL.md` before you use them: those gameport
subcommands are pre-approved for the turn that invokes the skill, also in a `claude -p` run in a folder you
never trusted (claudecode-06, claudecode-17). The `*` that ends each entry pre-approves any options and words
after the subcommand too. No entry names an uninstall, a `delete` or `remove` subcommand or a licence flag, but
through that `*` a few reach further:

- `/gameport`'s `port *` also covers `--accept-installer-eula`, and its `game launcher *` covers
  `game launcher <id> remove` and `game launcher <id> rebuild`. Started at this folder's root, the ask rules
  still prompt for the licence flag and for `remove`; `rebuild` replaces a launcher with no prompt
  (`game launcher <id> create` makes it again). Started anywhere else, this folder's ask rules do not load, and
  all of them run without a prompt.
- The `game undo *` of `/gameport`, `/gameport-troubleshoot` and `/gameport-tune` also covers
  `game undo <id> --confirm <id>`, an undo that puts a snapshot back with your saved games; the ask rule for
  `--confirm` still prompts for it.
- `/gameport-setup`'s `setup --dry-run *` and `setup --check *` also cover `--accept-gptk-license`, although a
  dry run or a check accepts nothing.

A skill adds a licence flag only after your "I accept", as [above](#what-you-will-be-asked-to-do).

When a launcher fails, its alert has a Copy Help Command button that copies a Terminal command that opens
Claude Code in this folder with `/gameport-troubleshoot` for that game.

## Commands

Run the tool from this folder as `bin/gameport`. `bin/gameport --help` lists the commands, and `--help` after
any command lists its options with a line on what each does, for example `bin/gameport port --help`. Add
`--json` for one JSON object on stdout and `--non-interactive` to never be prompted. A path always goes last,
after `--`, so a name that starts with `-` stays a path.

| Command | What it does |
|---|---|
| `bin/gameport doctor` | check every part of the setup; exits with the code of the first failing check and its next step |
| `bin/gameport inspect -- '<folder or installer>'` | read-only report: main executable, 32- or 64-bit, graphics API, store, DRM and anti-cheat markers, verdict |
| `bin/gameport port -- '<folder or installer>'` | port a game into its own bottle (`--plan-only` shows the plan once `./setup` has chosen a default engine, or with `--engine` naming an installed one; `--in-place` runs it from your folder instead of a copy, and the game itself may then write there) |
| `bin/gameport port --resume <id>` | continue a port after an installer window or an interruption |
| `bin/gameport game list` | list ported games |
| `bin/gameport game launch <id>` | start a game; `--test --diagnose` adds the checks and full logs of a first test launch |
| `bin/gameport game stop <id>` | quit a running game the way its window's close button does |
| `bin/gameport game settings <id>` | list a game's settings, their values and status |
| `bin/gameport game set <id> hud.enabled=on` | change exactly one setting, recorded so it can be undone |
| `bin/gameport game undo <id>` | undo the last change. Undoing a dependency, a switch to another runtime or a restore puts a snapshot back, so the whole bottle goes back, saved games included: it asks you to type the game's id, or takes `--confirm <id>`, and keeps the bottle as it was as a snapshot that `bin/gameport game restore <id> <snapshot>` brings back. Undoing a setting or a file fix asks nothing |
| `bin/gameport game diagnose <id>` | explain the last launch and propose one change |
| `bin/gameport game confirm <id> --main-menu yes` | keep the pending change and record what you saw on screen; `--keep` keeps it without a main-menu verdict, for a change that was not about the menu |
| `bin/gameport game screenshot <id>` | save a picture of the running game's window in its run folder (needs Screen Recording) |
| `bin/gameport game logs <id> --path` | print the folder that holds the game's launch logs |
| `bin/gameport game launcher <id> create` | make the Finder launcher, `<Title>.app`, or `<Title> (<id>).app` when another game's launcher already has that name |
| `bin/gameport game recipe <id> --export` | export the game's recipe |
| `bin/gameport gptk import -- '<dmg>'` | import Apple's libraries from your image (at a terminal it prints the licence first), then list the games still on a provisional backend |
| `bin/gameport gptk list` | list imported GPTK builds; `runtime list` does the same for runtimes |
| `bin/gameport gptk rollback --game <id>` | move one game back to its previous GPTK build; `runtime rollback --game <id>` does the same for its runtime. When the switch it goes back over is still the game's newest change, it undoes that change; if that switch changed the runtime, the undo puts back the snapshot from before it, saved games included, so it asks you to type the game's id. Without a terminal, or with anything else typed, it stops with [20](#exit-20) and names `bin/gameport game undo <id> --confirm <id>`, which does the same undo. When another change came after that switch, it moves the game back with a new switch, which puts nothing back |
| `bin/gameport selftest all` | prove that an engine renders D3D11 and D3D12 and plays media |
| `bin/gameport store steam install` | install the Windows Steam client into its own bottle (best effort) |
| `bin/gameport uninstall --dry-run` | show what an uninstall would remove |
| `bin/gameport help exit-codes` | print the exit-code table below |

## Known limits

- **Rosetta 2 and Intel code.** D3DMetal 4.0b3 and its libraries are x86_64 only, so the runtime and every game
  run translated by Rosetta 2 (rt-41, gptk-26). Apple says Rosetta stays available "through macOS 27 — as a
  general-purpose tool", and from macOS 28 only "for certain older, unmaintained games that rely on Intel-based
  frameworks" (plat-19, gptk-27). Whether Wine with D3DMetal will count is unknown, so the whole stack may stop
  working on macOS 28; `bin/gameport doctor` warns there. A macOS upgrade can also remove Rosetta (plat-16):
  run `./setup` again afterwards.
- **64-bit Direct3D 11 and 12.** D3DMetal ships only 64-bit libraries (gptk-42). 32-bit games run on DXVK or
  on Wine's own wined3d instead. D3D10 games run on DXVK, because Apple's `d3d10.dll` exports only 2 of the 29
  functions of Wine's, which it replaces (gptk-43). D3D9 and older run on wined3d over macOS's OpenGL, which is
  slower (stores-17).
- **Anti-cheat and DRM.** Before anything is copied, inspection gives one of five verdicts: *blocked* (Riot
  Vanguard, EA Javelin, Ricochet, or a game that AreWeAntiCheatYet lists as "Denied", matched by its store id;
  gameport stops with [35](#exit-35)), *online-broken* (Easy Anti-Cheat or BattlEye: at most the offline modes
  the developer ships), *per-title* (other anti-cheat systems: a warning), *needs-store* (the game needs its
  store client running, see Steam below) and *info*. The verdict says which markers were found, never that a
  game is safe. AreWeAntiCheatYet describes Linux, so its statuses are shown as "Linux status" (compat-02).
- **Steam is best effort.** `bin/gameport store steam install` puts the Windows Steam client in its own bottle;
  on this runtime with GPTK it reached its "Sign in to Steam" window about 5 minutes after the first start, and
  signing in is your step (spike-143 to spike-150). Steam's peer-to-peer networking on runtime 4.8.3 has a
  known fault (stores-23). Other store clients have no route in gameport; offline installers, such as GOG's,
  port like any other installer.
- **GPTK is a beta.** The newest build found when this was written is 4.0 beta 3 (gptk-04), and one name may
  cover more than one build (gptk-25). gameport records each build's version fields and file hashes,
  self-tests it before it becomes the default for new games, and keeps the previous build for rollback. Moving
  one game with `--game` runs no self-test: run
  `bin/gameport selftest all --engine <engine-id> --require-d3dmetal` first, or check `bin/gameport gptk list`.
- **Frame generation is experimental and unconfirmed.** Apple's 4.0b3 Read Me documents no switch for it. The
  `d3dmetal.frame_generation` setting turns on the runtime's own capability switch for games that ship DLSS
  frame generation; one third-party test saw it end the whole macOS session (perf-12, perf-13). It is off by
  default, needs `--experimental`, and `/gameport-tune` warns before it.
- **CrossOver** is only detected in this version: an existing CrossOver.app is never modified, and games do not
  run through it.
- **Confirmed on the test Mac:** the example game, ported once by path and once by prompt, reached its main
  menu on D3DMetal when started from its Finder launcher, and `bin/gameport store steam install` reached
  Steam's sign-in window (build-155). **Not yet confirmed:** the winetricks verbs on this runtime, and a first
  setup on a fresh Mac (the Rosetta and Homebrew installs could not be run there). macOS 27.3 on the test Mac
  is a beta (plat-20).

## Games that cannot run here

gameport stops with a plain reason when it has no route for a game: an anti-cheat that refuses Wine
([35](#exit-35)), a Windows ARM64, 16-bit or DOS program ([38](#exit-38)), or a folder with no Windows game in it
([34](#exit-34)). It never offers a workaround. Two alternatives exist outside gameport: running the game in a
Windows virtual machine, or playing it through a cloud gaming service. gameport sets up neither, and whether a
given game works there depends on the game, its anti-cheat and the service.

## Troubleshooting

Start Claude Code in this folder and run `/gameport-troubleshoot <id>`: it launches the game with diagnostics,
matches the logs against known failure signatures and proposes one reversible change at a time. Without Claude
Code:

```
bin/gameport doctor
bin/gameport game launch <id> --test --diagnose
bin/gameport game diagnose <id>
bin/gameport game logs <id> --path
```

Every failure ends with what failed, the evidence, one next step and a `README.md#exit-NN` anchor that lands on
its row of the [exit-code table](#exit-codes).

| What you see | What to do |
|---|---|
| A start waits about 2 minutes before anything appears | nothing: the first time a runtime starts, Rosetta translates its 231 media plugins ahead of time (spike-131), which setup's media self-test normally pays; that a macOS update can make Rosetta do it again is an inference |
| An alert when you open a launcher | it names the cause; Show Log opens the run's log folder and Copy Help Command copies the troubleshooting command. An alert with only OK that says "gameport is missing or was moved" means the launcher cannot find the tool: run `./setup` in this folder again; your games and saves are safe |
| A black screen, no window, or the game closes at once | `/gameport-troubleshoot <id>`, or `bin/gameport game diagnose <id>` |
| No video or no sound | `/gameport-troubleshoot <id>`; `bin/gameport selftest media` checks the media path |
| macOS asks whether an app may access Documents, Downloads or Desktop | gameport is reading a game or an image you keep there: allow it, or move the file and give its new path ([16](#exit-16)) |
| The game runs slowly | `/gameport-tune <id>`; `bin/gameport game set <id> hud.enabled=on` shows the frame rate. Quit the game first: a change while it runs, also one started from its launcher, stops with [92](#exit-92) |
| A launcher stopped working after you moved this folder | run `./setup` here again; it rewrites the path the launchers use. A launcher made by an earlier version of gameport may show no alert at all; `bin/gameport game launcher <id> rebuild` makes it again |
| doctor or `bin/gameport gptk verify` says an engine lacks Apple's notices or has changed ones ([89](#exit-89)) | `bin/gameport gptk verify <gptk-id> --repair` writes only the engine's `apple-notices/` again, so the engine and its self-test stay, and copies them into each bottle that holds Apple's MetalFX DLLs from that engine (a bottle in use is skipped with a warning and gets them at its next change); engines assembled before the notices travelled with them need this once. For the GPTK copy's own notices, import the image again |

## Uninstall

```sh
bin/gameport uninstall --dry-run
bin/gameport uninstall
```

The dry run prints the removal plan from gameport's install manifest and changes nothing. The real run asks you
to type `uninstall`, then removes what gameport installed and owns: runtimes, GPTK copies, engines, test
programs, caches (`--keep-downloads` keeps the downloaded archives), logs and state, every launcher you have not
changed, the D3DMetal cache folders it recorded, and `~/Library/Caches/gameport-stage0-installed` when a
`./setup` that stopped early left it. Files of yours next to gameport's own folders in the root, or inside its
`bin`, `cache`, `games` and `bottles` folders (a folder in `bottles` without a `bottle.json` is not a bottle),
are kept and listed as not gameport's, and the plan names each game record (`games/<id>`) it removes or keeps.

- **Bottles are kept**, because they hold your saved games: the gameport root shrinks to its `bottles` folder,
  the records of the kept games in `games`, and a note. To delete games too, run
  `bin/gameport uninstall --delete-games`; it asks for each game by its id.
- **Homebrew formulae** that gameport installed (winetricks) go only with `--remove-brew-formulae`, and only
  when nothing else needs them. gameport's brew calls set `HOMEBREW_NO_AUTOREMOVE`, so Homebrew does not also
  remove other formulae that nothing needs any more (build-108). Uninstall always takes off the pin setup put
  on winetricks, so a formula that stays upgrades and uninstalls normally again (build-125).
- **Never touched:** Homebrew itself, the Command Line Tools, Rosetta, CrossOver, Whisky bottles, Steam
  libraries, other Wine prefixes, your GPTK image and your games' own folders. The uninstaller prints where
  each one's own removal steps are.

It exits 0, or [95](#exit-95) with the list of what is left. `./setup --uninstall` runs the same uninstaller;
without Python it prints the root and launcher paths so you can remove them by hand. `./setup` installs
everything again later. gameport leaves the files of yours that the uninstall listed as not gameport's alone,
and while they are in the root it keeps `layout.json` there too, so the folder stays gameport's: `./setup`,
`bin/gameport uninstall --delete-games` and every other command still work in it. Move those files out and run
the uninstall again to remove `layout.json` as well.

## Legal notes

- **gameport's own code** is MIT-licensed ([LICENSE](LICENSE)). [THIRD_PARTY.md](THIRD_PARTY.md) lists the
  third-party data in this repository with its licences, and the components fetched at install time or when you
  add a Windows dependency, each with its licence.
- **No Apple files are in this repository**, and gameport never downloads, modifies or redistributes them. It
  copies Apple's files unmodified from your own image into your gameport root, with Apple's `License.rtf`,
  `Acknowledgements.rtf` and `Read Me.rtf` next to them (gptk-08, gptk-31). Every further copy carries those
  three notices too: each engine keeps them in `apple-notices/`, and a bottle keeps them in its prefix's
  `apple-notices/` while the MetalFX setting has placed Apple's `nvngx.dll` and `nvapi64.dll` there (gptk-15). A
  build gameport knows is not imported without its notices as `data/gptk-builds.json` records them
  ([54](#exit-54)), and `bin/gameport gptk verify` and doctor report a notice lost or changed later
  ([89](#exit-89)).
- **You accept Apple's licence yourself**: at gameport's prompt in Terminal, which first prints the whole text,
  then, for the text gameport has on record, its scope, and where the text is saved; or with
  `--accept-gptk-license`, which shows no text and only names that file, so read it first (see
  [What you will be asked to do](#what-you-will-be-asked-to-do)). Each acceptance is recorded in your gameport
  root with the licence's sha256, and with the image's sha256 when you import a `.dmg`.
- **The licence's scope**, quoted from the 4.0 beta 3 text (gptk-30 to gptk-32): section 2A(i) lets you
  "install, internally use, and test the Apple Software for the sole purpose of developing, testing, or
  evaluating video games" and ends "for use on Apple-branded products"; its "IMPORTANT NOTE" allows use only
  with "non-copyrighted materials, materials in which you own the copyright", or "materials you are authorized
  or legally permitted to use"; 2A(iii) allows distribution "solely for non-commercial purposes", and 2C says
  "the Framework in its entirety or any part of the Redistributables may be distributed separately", also only
  non-commercially; 2B says the software is supported "only on Apple-branded hardware"; 2C forbids you to
  "install, use or run the Apple Software on any non-Apple-branded devices" and to "rent, lease, lend, host,
  sell" it; 2D forbids you to "decompile, reverse engineer, disassemble ... modify, or create derivative works";
  and section 3 says a copy Apple provides for evaluation "may only be used for such purposes and may not be
  resold or transferred". Whether your use fits that scope is your decision. This README is not legal advice.
- **The Wine runtime** is fetched at install time from its upstream release and checked by sha256; it is never
  re-hosted (rt-13, build-02). Wine is LGPL-2.1-or-later (thirdparty-01), and its sources are
  https://github.com/dappermint/winecx/tree/9f3f6447844add700bc0dde650e4f398fd5f69ab (build-05) and
  https://media.codeweavers.com/pub/crossover/source/crossover-sources-26.3.0.tar.gz (build-06);
  `data/pins.json` records both. The archive mixes LGPL and GPL parts: its FFmpeg is a GPL-3.0-or-later build
  linked with x264 and x265 (GPL-2.0-or-later), GStreamer's FAAD2 and x265 plugins are GPL, and its fdk-aac
  plugin brings Fraunhofer's FDK AAC library under Fraunhofer's own licence (thirdparty-02 to thirdparty-06).
  Those libraries come from the nixpkgs revision that the release's build pins (rt-16, thirdparty-07);
  [THIRD_PARTY.md](THIRD_PARTY.md) lists each with its licence.
- **No telemetry.** gameport sends nothing about you, your Mac or your games, and has no telemetry setting. Its
  own Homebrew calls set `HOMEBREW_NO_ANALYTICS=1` (judge-18). Apple's D3DMetal itself links Apple's
  CoreAnalytics and contains a usage-statistics event, `com.apple.metal.d3dmetal.statistics` (perf-n14); that
  it sends per-session statistics under macOS's own analytics setting is an inference.
- **Logs stay on your Mac.** Launch logs and other evidence that may show game content stay in your gameport
  root; while gameport itself is developed, evidence and screenshots go to the git-ignored `.evidence/` and
  `.spike/` folders, never into git.

### Apple's source-level porting skills

gameport runs games unmodified. To port a game's own source code to Metal, Apple publishes its own Claude Code
skills (game-porting-skills; gptk-33). Install them in Claude Code with:

```text
/plugin marketplace add apple/game-porting-toolkit
/plugin install game-porting-skills@game-porting-toolkit
```

## Exit codes

Every gameport command and `./setup` exit with one of these codes; with `--json` it is also the `code` field.
Codes 10 to 26 are the hands-on steps above. Codes 64 to 78 stay unused because sysexits(3) defines them
(rel-12). The table comes from `data/exit-codes.json`; `bin/gameport help exit-codes --markdown` prints it. In
its Next step column, `gameport` means `bin/gameport`, run from this folder; when a next step names a command,
the error output prints it ready to type.

| Code | Name | Class | Raised when | Next step |
|---|---|---|---|---|
| <a id="exit-0"></a>0 | `OK` | — | success, including a valid `--dry-run` | None needed. |
| <a id="exit-1"></a>1 | `INTERNAL` | bug | unexpected exception | This is a gameport bug. Please report it and attach the log file named above. |
| <a id="exit-2"></a>2 | `USAGE` | input | bad flags or arguments | Check the command's options with `gameport <command> --help`. |
| <a id="exit-3"></a>3 | `PENDING` | check | `--check` found work, or a plan needs approval in a non-interactive run without `--yes` | Rerun without `--check` to do the work, or add `--yes` to approve the plan shown. |
| <a id="exit-10"></a>10 | `NEEDS_ADMIN_PASSWORD` | hands-on | a root step is pending, `sudo -n true` fails, and there is no TTY or `SUDO_ASKPASS` | Run `./setup` in Terminal; it asks for your password once. |
| <a id="exit-11"></a>11 | `NEEDS_CLT_DIALOG` | hands-on | the Command Line Tools are missing, and either the run is non-interactive or Apple's dialog is open | Click Install in Apple's dialog and agree, then run `./setup` again. |
| <a id="exit-12"></a>12 | `NEEDS_ROSETTA_LICENSE` | hands-on | Rosetta is missing and its licence is not accepted | Run `./setup` in Terminal and accept Rosetta's licence at the prompt, or type `./setup --agree-rosetta-license` yourself. |
| <a id="exit-13"></a>13 | `NEEDS_GPTK_IMAGE` | hands-on (Apple sign-in) | no Game Porting Toolkit image was found | Sign in on Apple's Game Porting Toolkit page, click "Download the evaluation environment for Windows games", then run `gameport gptk import <dmg>`. |
| <a id="exit-14"></a>14 | `NEEDS_GPTK_LICENSE` | hands-on | the Game Porting Toolkit licence is not accepted | Run `gameport gptk import <dmg>` in Terminal and accept the licence at the prompt, or type `--accept-gptk-license` yourself. |
| <a id="exit-16"></a>16 | `NEEDS_FILES_ACCESS` | hands-on (privacy) | macOS denied access (EPERM) to a protected place: Downloads, Desktop, Documents, removable or network volumes | Allow the app you run gameport from in System Settings > Privacy & Security > Files & Folders, or move the file to another folder. |
| <a id="exit-17"></a>17 | `NEEDS_SCREEN_RECORDING` | hands-on (privacy) | a screenshot was requested and the Screen Recording preflight is false | Grant Screen & System Audio Recording to the app you run gameport from in System Settings > Privacy & Security. |
| <a id="exit-18"></a>18 | `NEEDS_STORE_SIGN_IN` | hands-on (store) | the store's sign-in window is up | Sign in in the Steam window, then run `gameport store steam status`. |
| <a id="exit-19"></a>19 | `NEEDS_INSTALLER_WINDOW` | hands-on | an installer window is open in a non-interactive run, or a silent run stalled on a visible dialog | Finish the installer window, then run `gameport port --resume <id>`. |
| <a id="exit-20"></a>20 | `NEEDS_CONFIRMATION` | hands-on | a destructive action without a confirmation typed at a terminal | Run the command in Terminal and type the confirmation word, or type `--confirm <id>` yourself. |
| <a id="exit-21"></a>21 | `NEEDS_PATH` | input | `port` or `inspect` with no path in a non-interactive run | Pass the game folder or installer: drag it from Finder. |
| <a id="exit-22"></a>22 | `NEEDS_CHOICE` | input | several candidates (main executables, images, readings of a path); the JSON lists them under `choices` | Pick one of the choices: pass `--exe <relpath>` or the exact path. |
| <a id="exit-23"></a>23 | `NEEDS_VISUAL_CHECK` | hands-on | automatic checks passed, and only a person can confirm the main menu | Look at the game window, then run `gameport game confirm <id> --main-menu yes` (or `--main-menu no`). |
| <a id="exit-24"></a>24 | `NEEDS_OPT_IN` | input | the source is inside another Wine prefix, bottle or Steam library, or links in the game folder lead outside it, dangle or loop | Add `--allow-foreign-source`: a game inside another prefix or library is then always copied, and a copy leaves out the links that lead outside the game folder. |
| <a id="exit-25"></a>25 | `NEEDS_INSTALLER_EULA` | hands-on | `--silent`, or a Windows dependency that comes under a licence, without the user's acceptance of that licence | Use the installer's own window, or type `--accept-installer-eula` yourself; for a dependency, typing `accept` at its prompt in Terminal also accepts. |
| <a id="exit-26"></a>26 | `NEEDS_GUI_SESSION` | hands-on | a step needs a logged-in desktop (Aqua) session: the Command Line Tools dialog, a launcher, a game or an installer's window | Run it from the Mac's desktop session, not over SSH. |
| <a id="exit-30"></a>30 | `PATH_NOT_FOUND` | path | no reading of the input exists; all readings tried are listed | Check the path, or drag the folder or installer into the window again. |
| <a id="exit-31"></a>31 | `PATH_UNSUPPORTED` | path | `.app`, `.dmg`, `.iso`, an archive, a `.bin` installer part, any other file that is not an `.exe` or `.msi` (a document, a `.dll`, a script), a Windows path, or a name with a newline or invisible characters | Mount or extract it first, pass the `setup_*.exe` itself, give the game's folder or its `.exe`, or give the macOS path. |
| <a id="exit-32"></a>32 | `PATH_NO_PERMISSION` | path | the file permissions deny access (EACCES) | Check the permissions with `ls -ld <path>`. |
| <a id="exit-33"></a>33 | `PATH_FORBIDDEN` | path | `/`, the home folder itself, `/Users`, `/Applications`, `/System`, `/Library`, `/Volumes`, the gameport root, a folder that holds it, or a bottle; more than 200,000 files | Give the game's own folder. |
| <a id="exit-34"></a>34 | `NO_WINDOWS_GAME` | path | a folder with no Windows `.exe` or `.msi` in it, or an `.exe` or `.msi` without its header | Give the folder or installer that holds the game's Windows `.exe`; the message lists what was found. |
| <a id="exit-35"></a>35 | `VERDICT_BLOCKED` | verdict | Riot Vanguard, EA Javelin, Ricochet, or an AWACY "Denied" match by store id | This game's anti-cheat refuses to run under Wine; gameport never offers a bypass. |
| <a id="exit-36"></a>36 | `SOURCE_CHANGED` | copy | the file count or bytes differ after the copy | Close whatever updates the game folder, then rerun. |
| <a id="exit-37"></a>37 | `INPLACE_CONFLICT` | copy | a file fix was requested on an in-place game | Port the game again in copy mode. |
| <a id="exit-38"></a>38 | `GAME_UNSUPPORTED` | verdict | an ARM64 PE, or a 16-bit or DOS executable | gameport has no route for this kind of executable. |
| <a id="exit-39"></a>39 | `WRITE_REFUSED` | guard | the write guard refused a path outside the allowed set (a bug class, reported explicitly) | Nothing was written. This is a gameport bug: please report it with the log file. |
| <a id="exit-40"></a>40 | `HOST_UNSUPPORTED` | host | not arm64; macOS older than 15; run as root | Use an Apple silicon Mac with macOS 15 or later, and run gameport as your own user, not as root. |
| <a id="exit-41"></a>41 | `ROSETTA_UNAVAILABLE` | host | the Rosetta install failed, or Rosetta is still missing afterwards | Read the softwareupdate output in the log, then run `./setup` again. |
| <a id="exit-42"></a>42 | `CLT_UNAVAILABLE` | host | the Command Line Tools, their python3 (3.9 or later) or clang are still missing after the install | Install Apple's Command Line Tools with `xcode-select --install`, then run `./setup` again. |
| <a id="exit-43"></a>43 | `HOMEBREW_FAILED` | host | brew is missing or broken, or a formula install failed | Run `brew doctor`, or rerun setup with `--no-homebrew`. |
| <a id="exit-44"></a>44 | `DISK_SPACE` | host | the free-space check failed, or the disk filled up (ENOSPC) | Free the space named above on that volume, then rerun. |
| <a id="exit-45"></a>45 | `ROOT_UNSUITABLE` | host | the root is not on a local, writable APFS or HFS+ volume, is inside iCloud Drive, `~/Desktop`, `~/Documents` or the gameport folder, is or holds the home folder, its path contains a newline, `"` or `\`, or it is an existing folder that holds files gameport did not leave there (or cannot be read) | Move the files listed above out of that folder, or choose another root with `--root`: a new or empty folder on a local APFS volume. |
| <a id="exit-46"></a>46 | `NOT_ADMIN_ACCOUNT` | host | the account is not in the admin group (`dseditgroup` rc 67) | Ask an administrator to run `./setup`. |
| <a id="exit-50"></a>50 | `NETWORK` | download | curl failed after retries (the `.part` file is kept), or an `--offline` run found a pinned archive in neither the download cache nor DIR | Rerun to resume the download. Only setup's Wine runtime and llvm-mingw archives can come from files you already have, with `./setup -- --offline DIR`. |
| <a id="exit-51"></a>51 | `CHECKSUM_MISMATCH` | trust | the size or sha256 differs from the pin | The partial file was deleted. Rerun, and report it if it happens again. |
| <a id="exit-52"></a>52 | `SIGNATURE_INVALID` | trust | the Apple code requirement fails (codesign rc 1 or 3); native code in a GPTK image outside Apple's two signed components (54 when that code has no x86_64 slice); wrong package signer or team; invalid Authenticode | Nothing was imported. Download the file again from its vendor. |
| <a id="exit-53"></a>53 | `QUARANTINE_BLOCKED` | trust | a quarantined executable under the gameport root does not match its manifest hash, or Gatekeeper rejects a file gameport built | Run `gameport setup --repair`. |
| <a id="exit-54"></a>54 | `GPTK_IMAGE_INVALID` | trust | not an evaluation-environment image, wrong layout, major version not 4, nested image missing, native code in `redist/lib` without an x86_64 slice, links in `redist/lib` that lead outside it, a known build whose three notices are missing or differ from `data/gptk-builds.json`, or a Safari `.download` partial | Download the evaluation environment image again from Apple. |
| <a id="exit-55"></a>55 | `IMAGE_ATTACH_FAILED` | trust | `diskutil image attach` and the hdiutil fallback both failed | Download the image again: it is corrupt or incomplete. |
| <a id="exit-56"></a>56 | `RUNTIME_INCOMPATIBLE` | trust | ntdll lacks `__wine_unix_call_dispatcher`, winemac lacks `_macdrv_functions`, wrong architecture, the media plugins are missing, or links in the archive lead outside it | Use a pinned runtime that is GPTK-capable (`gameport runtime list`). |
| <a id="exit-57"></a>57 | `UNPINNED_ARTIFACT` | trust | a local archive or runtime that is not in `pins.json` | Use a runtime pinned in `data/pins.json` (`gameport runtime list`). |
| <a id="exit-80"></a>80 | `WINE_FAILED` | ops | wineboot or wineserver error, or a failed isolation check | Read the log excerpt above, then run `gameport game show <id>`. |
| <a id="exit-81"></a>81 | `INSTALLER_FAILED` | ops | an installer error code (Inno 1, 3, 4, 7, 8; 2 or 5 mean cancelled), or no new executable | Read the installer log named above, then rerun without `--silent`. |
| <a id="exit-82"></a>82 | `DEPENDENCY_FAILED` | ops | a winetricks verb or a bundled redistributable failed | Read the winetricks log named above. |
| <a id="exit-83"></a>83 | `LAUNCH_FAILED` | ops | the game exited early with a failure signature, or showed no window before the deadline | Run `gameport game diagnose <id>`. |
| <a id="exit-84"></a>84 | `RENDER_UNPROVEN` | ops | d3dmetal was required, but D3DMetal is not proven: it is not mapped in the game, or the game's engine log names another adapter (a self-test needs both proof signals) | Run `gameport game diagnose <id>`. |
| <a id="exit-85"></a>85 | `SELFTEST_FAILED` | ops | a D3D11, D3D12 or media self-test failed, or the test programs failed to build | Run `gameport selftest <api> --keep-bottle` and read its log. |
| <a id="exit-86"></a>86 | `TIMEOUT` | ops | a deadline passed (installer, wineboot, Steam bootstrap) | Rerun the same command to resume. |
| <a id="exit-87"></a>87 | `LAUNCHER_FAILED` | ops | clang, codesign or the Info.plist write failed; or the launcher could not spawn the tool | Read the clang, codesign or plist error in the log, then run `gameport game launcher <id> create` again. |
| <a id="exit-88"></a>88 | `FILE_CHANGE_FAILED` | ops | a reversible move or restore failed its hash check | Run `gameport game fix <id> list`. |
| <a id="exit-89"></a>89 | `COPY_VERIFY_FAILED` | ops | a GPTK, runtime or game copy does not match its source, or Apple's notices beside a GPTK copy or an engine were lost or changed | A copy that failed while it was being made was already discarded, so a rerun starts clean. A damaged runtime or engine is repaired by the command given here: `gameport runtime verify <id> --repair`, or `gameport gptk verify <id> --repair`, which also puts back an engine's lost or changed notices. A damaged GPTK copy needs its image imported again. |
| <a id="exit-90"></a>90 | `STATE_INVALID` | state | manifest or journal unreadable, a newer layout, or a damaged launcher plist | Run `gameport doctor --deep`. |
| <a id="exit-91"></a>91 | `LOCKED` | state | another gameport operation is running, or a launch still holds the bottle while its wineserver is down (for example while a launcher's alert is open) | Wait for the other gameport command or the launch to finish, then rerun. |
| <a id="exit-92"></a>92 | `BOTTLE_BUSY` | state | the bottle's wineserver is up (`wineserver -k0` probe), also while a game started from its Finder launcher runs | Quit the game, or run `gameport game stop <id>`. |
| <a id="exit-93"></a>93 | `NOT_FOUND` | state | unknown game, bottle, runtime or GPTK id; no engine installed or chosen as the default yet; or the launcher cannot find the tool (also when the gameport folder was moved) | List what exists with `gameport game list` (or `runtime list`, `gptk list`), or run `./setup` again. |
| <a id="exit-94"></a>94 | `CONFLICT` | state | the target exists and is not owned, or is still in use; or a change is pending without a verdict | Move the existing item away or choose another name; keep or undo a pending change before the next one. |
| <a id="exit-95"></a>95 | `UNINSTALL_INCOMPLETE` | state | some entries remain | Remove the entries listed above by hand, or rerun `gameport uninstall`. |
| <a id="exit-96"></a>96 | `NOTHING_TO_UNDO` | state | no earlier state in the history or ledger | Nothing to undo: `gameport game history <id>` lists the recorded changes. |
| <a id="exit-97"></a>97 | `RECIPE_INVALID` | state | a recipe fails schema or privacy validation | Fix the failing keys listed above. |
| <a id="exit-100"></a>100 | `STORE_RUNTIME_UNSUPPORTED` | store | the Steam route on a runtime other than winecx-gptk 4.8.3 or later | Use the default winecx-gptk 4.8.3 (or later) engine for the Steam bottle. |
| <a id="exit-101"></a>101 | `STORE_INSTALL_FAILED` | store | `SteamSetup.exe /S` left no `steam.exe` or `uninstall.exe` | Read the installer log named above. |
| <a id="exit-102"></a>102 | `STORE_BOOTSTRAP_FAILED` | store | a webhelper crash loop, or no sign-in window by the deadline | Run `gameport store steam start` again; it tries the next rung of the retry ladder. |
| <a id="exit-130"></a>130 | `INTERRUPTED` | signal | SIGINT (Ctrl-C): images detached, lock released, journal marked | Rerun the same command to resume. |
| <a id="exit-143"></a>143 | `TERMINATED` | signal | SIGTERM: images detached, lock released, journal marked | Rerun the same command to resume. |

## Development

[CLAUDE.md](CLAUDE.md) holds the verification commands and the rules for working on this repository.
[docs/SPEC.md](docs/SPEC.md) states every requirement, [docs/DECISIONS.md](docs/DECISIONS.md) records the
decisions, [docs/research/FACTS.md](docs/research/FACTS.md) holds the evidence behind every version, URL, flag
and variable (the fact IDs in parentheses above are its rows), and [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) is
the short hands-on check for you to run.
