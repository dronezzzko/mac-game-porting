# Third-party notices

gameport's own code and data are under the MIT licence in [LICENSE](LICENSE). This file lists what else is
involved, in three groups:

1. [Data vendored in this repository](#data-vendored-in-this-repository): three files under `data/rules/`,
   with their upstream commits, hashes, licences and copyright lines.
2. [Components fetched at install time](#components-fetched-at-install-time): downloaded by `./setup` from
   their original source onto your Mac, checked by size and sha256 where they are pinned, and never stored in
   or re-hosted from this repository; also what winetricks downloads when you add a Windows dependency.
3. [Apple's Game Porting Toolkit](#apples-game-porting-toolkit), which only you supply.

The fact IDs in parentheses are rows of [docs/research/FACTS.md](docs/research/FACTS.md).

## Data vendored in this repository

All three come from MIT-licensed projects (compat-49). The MIT permission notice that each upstream licence
carries is reproduced once, [below](#mit-licence-text).

### `data/rules/steamdb-rules.ini`

- **What:** SteamDB's file-name rules, `rules.ini`, copied byte for byte. Inspection matches a game's file
  names against them to find its engine, SDKs, launchers and anti-cheat markers (compat-10, compat-48).
- **Upstream:** SteamDB FileDetectionRuleSets, `github.com/SteamDatabase/FileDetectionRuleSets`, commit
  `243cf741921d2c8fd6b844f83831edf4692cf788` (2026-04-01; build-27).
- **sha256:** `719633617b1cbb394c837203889414bba6c6b310d6e6229c0e70efa5c2b2507d` (16,475 bytes; build-28).
- **Also used:** the engine-deduction pass of its `tests/FileDetector.php` (TryDeduceEngine and IsEngineGodot)
  is restated as data in `data/engines.json` and in `src/gameport/rules.py` (build-29).
- **Licence:** MIT. Copyright line: "Copyright (c) 2021 SteamDB".

### `data/rules/awacy-games.json`

- **What:** AreWeAntiCheatYet's `games.json`, copied byte for byte. Inspection looks a game up by its Steam or
  Epic id, or by its title, to report its anti-cheat status (compat-01). Its statuses describe Linux, so
  gameport shows them as "Linux status", never as a macOS verdict (compat-02).
- **Upstream:** AreWeAntiCheatYet, `github.com/AreWeAntiCheatYet/AreWeAntiCheatYet`, commit
  `6c26305efc3dccdbf84ebf55a2d6118c2778848f` (2026-10-24; build-30).
- **sha256:** `0efecbb16b75f1c447039292d13099d07616b2e14ac3c9a3a987cffd2dbdf70f` (469,570 bytes; build-31).
- **Licence:** MIT. Copyright line: "Copyright © 2021 Starz0r, Curve" (build-32).

### `data/rules/protectors.json`

- **What:** PE heuristics for Denuvo, BattlEye, the Steam DRM wrapper, Arxan, SafeDisc, SecuROM, StarForce
  and VMProtect, ported from Detect It Easy's `db/PE` rules into gameport's own data format. They feed the
  inspection verdict as hints, never as proof (compat-56, compat-59, build-35).
- **Upstream:** Detect It Easy, `github.com/horsicq/Detect-It-Easy`, commit
  `987f00d813e087ea23572845aea7e10ce7dbbc9f` (2026-11-18; build-34).
- **sha256:** `6f06ca0dfcef992b687d76eb6cb15669b016e05f9ef10f6a806269b255c2d5c4`, of this repository's file.
  It is gameport's own format, derived from the rules, so no upstream file has this hash.
- **Licence:** MIT. Copyright line: "Copyright (c) 2012-2026 hors" (build-36). The upstream LICENSE line also
  gives the author's e-mail address, which this repository leaves out because it holds no e-mail addresses;
  see the upstream LICENSE at that commit for the full line.

### MIT licence text

The three upstream licences carry this permission notice, each under its own copyright line above:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
> documentation files (the "Software"), to deal in the Software without restriction, including without
> limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the
> Software, and to permit persons to whom the Software is furnished to do so, subject to the following
> conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions
> of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
> TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
> THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
> CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
> DEALINGS IN THE SOFTWARE.

### Cited as facts only

gameport copies no code or data from these; its fact log only records what they say or do (compat-49,
rt-17): frankea/Whisky (GPL-3.0), the winecx-gptk build scripts (no licence declared), Heroic, legendary and
Bottles (GPL-3.0), Steamless (Creative Commons Attribution-NonCommercial-NoDerivatives 4.0), innoextract
(zlib licence; compat-52), Godot's pack format, and Microsoft's MS-SHLLINK specification for Windows shortcuts.
No data from AppleGamingWiki, PCGamingWiki, CodeWeavers' compatibility database or ProtonDB is bundled (compat
rec 2).

## Components fetched at install time

### The Wine runtime

- **What:** frankea/winecx-gptk release `runtime-v4.8.3`, asset `Libraries.tar.gz`: Wine 11.19 with
  CrossOver 26.3's macOS patches (rt-13, rt-14), from
  https://github.com/frankea/winecx-gptk/releases/download/runtime-v4.8.3/Libraries.tar.gz (build-02). The same
  bytes at https://github.com/frankea/Whisky/releases/download/v4.8.3/Libraries.tar.gz serve as a mirror
  (build-03).
- **Checked:** 479,015,992 bytes, sha256 `08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818`,
  pinned in `data/pins.json`; a mismatch is never used (rt-13).
- **Licence:** the archive mixes LGPL and GPL parts. Wine is LGPL-2.1-or-later (spike-29, thirdparty-01). Its
  FFmpeg is a GPL-3.0-or-later build, configured with `--enable-gpl` and `--enable-version3` and linked with
  x264 and x265, which are GPL-2.0-or-later (thirdparty-02, thirdparty-03). GStreamer is LGPL, but its FAAD2 and
  x265 plugins are GPL, and its fdk-aac plugin links Fraunhofer's FDK AAC library, which comes under
  Fraunhofer's own licence (thirdparty-04 to thirdparty-06). The table below lists the other components. The
  winecx-gptk repositories declare no licence for their build scripts, so gameport uses none of them (rt-17),
  and the archive carries no licence texts (rt-50).
- **Sources (LGPL):** the dappermint/winecx commit the release was built from,
  https://github.com/dappermint/winecx/tree/9f3f6447844add700bc0dde650e4f398fd5f69ab (build-05, judge-02),
  and CodeWeavers' CrossOver 26.3.0 sources,
  https://media.codeweavers.com/pub/crossover/source/crossover-sources-26.3.0.tar.gz (149,054,023 bytes,
  sha256 `ac99c8ca4b3848f3e81784135f023df266b61c2345726ea55a50b3e030dd6872`; build-06, rt-31).
  `data/pins.json` lists both as `lgpl_sources`. FFmpeg, GStreamer and the codec libraries were built from the
  nixpkgs revision `ac62194c3917d5f474c1a844b6fd6da2db95077d` that the release's build pins, and SDL2 and
  MoltenVK from their own releases (rt-16, thirdparty-07).
- **Holds no Apple files** (rt-17).
- **Second pin:** `data/pins.json` also pins dappermint/winecx-gptk release `runtime-v4.8.1`. It is not the
  default, and gameport fetches it only when you run `bin/gameport runtime install winecx-gptk-4.8.1`, from
  https://github.com/dappermint/winecx-gptk/releases/download/runtime-v4.8.1/Libraries.tar.gz (458,712,088
  bytes, sha256 `e8b23bafa4e41be6c8ad468581bc92b86758bfd13c6fb4091585a33a4ec257d7`; build-04, judge-02). It is
  built from the same dappermint/winecx commit (build-05), so Wine's licence and the two source links above
  apply to it too. The other licence statements above, for the archive's FFmpeg, x264, x265, GStreamer plugins
  and FDK AAC, were checked in the 4.8.3 archive only (thirdparty-02 to thirdparty-06), not in this one.

Inside the default runtime's archive, covered by its sha256, are these components that the fact log records,
among others (rt-16, spike-26, spike-38, spike-39, rel-18):

| Component | Version | Licence |
|---|---|---|
| DXVK, the macOS repack and upstream's `dxgi` that pairs with it | 1.10.3 | zlib (perf-35, thirdparty-16) |
| DXMT | 0.80 | MIT, as the v0.80 tag carries it; DXMT moved to LGPL 2.1 or later two days after that release (perf-34, thirdparty-16) |
| MoltenVK | 1.4.2 | Apache-2.0 (thirdparty-08) |
| GStreamer, 231 plugin files | 1.26.3 (unity-20) | LGPL 2.1; the FAAD2 and x265 plugins are GPL (thirdparty-04) |
| FFmpeg libraries | 7.1.1 | GPL-3.0-or-later as built (thirdparty-02) |
| x264 and x265, linked by FFmpeg and the x265 plugin | not recorded | GPL-2.0-or-later (thirdparty-03) |
| FAAD2, used by the FAAD2 plugin | 2.11.2 | GPL-2.0-or-later (thirdparty-05) |
| Fraunhofer FDK AAC, used by the fdk-aac plugin | not recorded | Fraunhofer's own licence for the FDK AAC codec library (thirdparty-06) |
| wine-mono | 11.3.0 | mixed: parts under the MIT, LGPL, GPL and other licences, each named in its `COPYING` (thirdparty-10) |
| wine-gecko | 2.47.4 | mostly MPL 2.0, the rest under other free licences (thirdparty-11) |
| SDL2 | 2.32.10 | zlib (thirdparty-09) |

### Other downloads

| Component | Used for | Source and check | Licence |
|---|---|---|---|
| Homebrew 7.0.14 | installs winetricks; adopted if already installed | https://github.com/Homebrew/brew/releases/download/7.0.14/Homebrew.pkg, signed and notarized, sha256-pinned in `data/pins.json`, Developer ID Installer with Team ID 927JGANW46 (build-01, plat-12, judge-03) | BSD-2-Clause (thirdparty-12) |
| winetricks | the Windows dependencies on its allowlist | homebrew/core, with cabextract and p7zip; its version is recorded, and when setup installs it, setup pins it with `brew pin` and uninstall takes the pin off (plat-09, build-125) | LGPL-2.1-or-later (compat-40); cabextract GPL-3.0-or-later; p7zip LGPL-2.1-or-later and GPL-2.0-or-later (thirdparty-13) |
| llvm-mingw 20261104 | builds the four Windows test programs from `testprogs/`, then is deleted unless you pass `--keep-toolchain` | https://github.com/mstorsjo/llvm-mingw/releases/download/20261104/llvm-mingw-20261104-ucrt-macos-universal.tar.xz, sha256 `66cbd5178c4a71b0d473e68ede172f8eb7d15d023e67f39201d0a69e21f6bf3c` (tool-04, devtools-16) | ISC for llvm-mingw's own scripts; the toolchain itself comes mainly under LLVM's Apache 2.0 licence with LLVM exceptions (thirdparty-14) |
| Steam client installer | only for `bin/gameport store steam install` | `SteamSetup.exe` from https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe, or from https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe when that download fails, accepted only with sha256 `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb` (stores-01, stores-02, spike-137) | Valve's Steam Subscriber Agreement, https://store.steampowered.com/subscriber_agreement/, which covers the Steam client software (build-170); the installer runs silently only when you add `--silent --accept-installer-eula` yourself |

Apple's Command Line Tools come through Apple's own dialog, where you accept Apple's licence (plat-14), and
Rosetta 2 through Apple's `softwareupdate` after you accept its licence at `./setup`'s prompt (plat-17). The
Windows test programs and the launcher binary are this repository's own code (`testprogs/`,
`launcher/launcher.c`, MIT), built on your Mac; no built binary is ever committed.

### Fetched when you add a dependency

`bin/gameport game deps <id> add <verb>` runs winetricks, which downloads these and installs them into that
game's bottle. A verb under Microsoft's licence installs only after you accept that licence: `accept` typed at
the prompt, which names it, or `--accept-installer-eula`.

| Verb | What winetricks downloads | Licence |
|---|---|---|
| corefonts | eleven Microsoft font installers, such as `arial32.exe`, from the pushcx/corefonts repository on GitHub (build-98) | Microsoft's End-User License Agreement for its TrueType core fonts, inside each installer (build-99) |
| vcrun2022 | `vc_redist.x86.exe` from https://aka.ms/vs/17/release/vc_redist.x86.exe (build-98); when the game ships its own Visual C++ installer, gameport runs that one first and calls winetricks only if it fails | the Microsoft Software License Terms of the Visual C++ Redistributable, https://aka.ms/VCRedistLicense (build-100) |
| d3dcompiler_47 | `d3dcompiler_47.dll` and `d3dcompiler_47_32.dll` from Mozilla's fxc2 repository on GitHub (build-98) | Microsoft's file, "All rights reserved"; the repository declares no licence and no licence text comes with it (build-101) |
| cjkfonts | Adobe's Source Han Sans 2.004R and GNU Unifont 13.0.06 (build-98) | SIL Open Font License 1.1; Unifont also GPLv2+ with the GNU Font Embedding Exception (build-102) |

### Developer tools

For work on this repository only; never shipped to users. `tools/fetch-dev-tools.sh` fetches them into the
git-ignored `.tools/` folder and checks each against a pinned sha256 (devtools-01 to devtools-09):
ShellCheck v0.11.0 (GPL-3.0), shfmt v3.14.1 (BSD-3-Clause) and ruff 0.17.5 (MIT), plus llvm-mingw 20261104,
above (thirdparty-15).

## Apple's Game Porting Toolkit

Apple's Game Porting Toolkit (the evaluation environment, with D3DMetal) is not part of gameport and is never
downloaded, committed, modified or redistributed by it. You download the image from Apple yourself, signed in
with your Apple Account (gptk-01, gptk-02), and accept Apple's licence yourself before anything is copied.
gameport then copies the libraries unmodified from your image into your own gameport root, together with
Apple's `License.rtf`, `Acknowledgements.rtf` and `Read Me.rtf`, as the licence requires for every copy
(gptk-08, gptk-31). Those files carry Apple's licence and notices for the toolkit, and every further copy
carries them too: each engine keeps them in `apple-notices/`, and a bottle keeps the engine's notices in its
prefix's `apple-notices/` while the MetalFX setting has placed Apple's `nvngx.dll` and `nvapi64.dll` there
(gptk-15). A build gameport knows is not imported without its three notices as `data/gptk-builds.json`
records them (exit 54), and `bin/gameport gptk verify` and doctor report a notice lost or changed later (exit
89). Importing the image again puts a GPTK copy's notices back, and `bin/gameport gptk verify <id> --repair`
an engine's, then those of each bottle that holds Apple's DLLs from that engine.

`data/gptk-builds.json` holds only the version fields, file paths, sizes, link targets and sha256 values of
known builds, so that an import can recognise one; it contains no Apple bytes.

CrossOver, when present, is only detected: gameport never downloads, installs or changes CrossOver.app.
