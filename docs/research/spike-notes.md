# Main-session measurements (spike A, before the GPTK image arrived)

Measured on the target Mac (Apple M6, macOS 27.3 build 26C5035r) on 2026-11-18 by the main session.
Each line says how it was checked. These are leads for the research and design stages and become
FACTS.md rows once re-checked; nothing here is a design decision yet.

## Host baseline (commands run)
- `sw_vers`: macOS 27.3, build 26C5035r. `uname -sm`: Darwin arm64. `sysctl`: Apple M6, 32 GB, 12 CPUs.
- `xcode-select -p`: /Library/Developer/CommandLineTools; `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables`: 27.2.0.0.1792721180.
- Rosetta present: `pgrep oahd` finds it; `arch -x86_64 /usr/bin/true` exits 0; `pkgutil --pkgs` lists com.apple.pkg.RosettaUpdateAuto.
- `brew --version`: Homebrew 7.0.14; `brew tap` prints nothing (no taps).
- `/bin/bash --version`: 3.2.57; `zsh --version`: 5.9; `/usr/bin/python3 --version`: 3.9.6 (CLT, LibreSSL 2.8.3);
  `/usr/bin/jq --version`: jq-1.7.1-apple; `/usr/bin/expect` present; `perl -v`: 5.34.1.
- `CGPreflightScreenCaptureAccess()` from the terminal: false (Screen Recording not granted to the terminal app).
- A file fetched with `curl` gets the `com.apple.provenance` xattr and no `com.apple.quarantine` (`xattr -l`).

## Runtime candidate: frankea/winecx-gptk runtime-v4.8.3 (checked with gh api, tar, and by running it)
- Release asset `Libraries.tar.gz`, 479015992 bytes, sha256 08ffabd7b7c352470faee2b1d51061b341316e401439ca805c5302acc2fb8818
  (GitHub asset digest; a `Libraries.tar.gz.sha256` asset is also published). frankea/Whisky v4.8.3 ships the same bytes.
- Release notes (gh api): "Wine 11.19 with CrossOver's macOS patches (winecx `9f3f644`)", D3DMetal comes from the user's
  own GPTK import ("The stock engine can't run D3DMetal"), tested on macOS 27 with "Game Porting Toolkit 4.0 beta 3
  imported", Steam "installed, signed in and used" without a GPTK payload. Bundles DXVK 1.10.3, DXMT 0.80, MoltenVK 1.4.2, SDL2.
- Upstream build harness: dappermint/winecx-gptk ("ci build of a gptk-capable wine runtime ... from crossover 25 sources"),
  latest runtime-v4.8.1 (2026-10-25). Neither repo declares a license (gh api license: null); Wine itself is LGPL.
- Layout: Libraries/{Wine,DXVK,DXMT,WhiskyWineVersion.plist}; Wine/bin/{wine,wine64,wineloader -> ../lib/wine/x86_64-unix/wine,
  wineserver}; x86_64 Mach-O, `codesign -dv`: "code object is not signed at all". WhiskyWineVersion.plist has gptkCapable=true.
- Wine/lib/external/README (verbatim facts): the GPTK payload goes there "D3DMetal.framework and libd3dshared.dylib, as copies,
  with lib/wine/x86_64-unix/d3d10.so, d3d11.so, d3d12.so and dxgi.so as symlinks to ../../external/libd3dshared.dylib";
  "symlinks, never copies: libd3dshared resolves the framework through @rpath/D3DMetal.framework/D3DMetal and its only
  LC_RPATH is @loader_path"; "not shipped in this artifact: apple's gptk is not redistributable".
- Bundles GStreamer (lib/gstreamer-1.0, 231 plugins incl. isomp4, libav, openh264, faad, fdkaac, playback, applemedia),
  FFmpeg 7 libs (libavcodec.61), wine-mono and wine-gecko under share/wine, and lib/gptk-video/{d3d12shim,dxgishim}.dll.
- `wine --version`: wine-11.19. `wineboot --init` into a fresh prefix: exit 0 in 41 s.
- Fresh prefix: Windows user name is "crossover"; drive_c/users/crossover/{Documents,Downloads,Music,Pictures,Videos} are
  symlinks to the real macOS home folders (Desktop is a real folder); dosdevices has c: -> ../drive_c and z: -> /.

## Smoke tests (testprogs/, built with llvm-mingw 20261104), no GPTK installed
- gp-d3d12-smoke: PASS through Wine's builtin d3d12 (vkd3d over MoltenVK): feature_level 11_0, 239 frames, readback 336699ff.
- gp-d3d11-smoke: FAIL on builtin wined3d (D3D11CreateDevice E_FAIL), also with WINE_D3D_CONFIG=renderer=vulkan.
- gp-d3d11-smoke: PASS with the bundled DXVK d3d11.dll + d3d10core.dll next to the exe and WINEDLLOVERRIDES d3d11,d3d10core=n,b.
  DXVK writes a state cache into the current directory unless DXVK_STATE_CACHE_PATH is set.
- Every path reports adapter "Apple M6", vendor 0x106b, so the adapter name cannot prove D3DMetal; loaded-image evidence can.

## Example game, rendering through DXVK (no GPTK), copied into a throwaway prefix with `cp -c -R` (APFS clone, 0 s)
- Boot videos (AVFoundation probe, read-only): both H.264 (avc1) 1920x1080 + AAC, 9.8 s and 5.7 s.
- Player.log: "Initialize engine version: 2018.4.15f1", "Direct3D 11.0 [level 11.0]", "Renderer: Apple M6"; the log then
  stops after "Setting up 6 worker threads for Enlighten." The game ignored WM_CLOSE (`wine taskkill`) for 45 s.
- GStreamer's first-run registry scan under Rosetta took about 2 minutes (GST timestamps 0:00:26 to 0:01:55) before the Media
  Foundation pipeline started (wg_parser "stream-start"), and it wrote ~/.cache/gstreamer-1.0/registry.x86_64.bin outside
  the prefix. Isolation needs GST_REGISTRY_1_0 (and XDG_CACHE_HOME) pointed inside the tool root.
- The run was cut off before the video phase finished, so whether the videos play is still open (rerun pending).
- Saves land inside the prefix: drive_c/users/crossover/AppData/Local/Desperados III_Demo/user/userData.save.

## GPTK image: Evaluation_environment_for_Windows_games_4.0_beta_3.dmg (user-downloaded via Safari, inspected 2026-11-18)
- 26630502 bytes, sha256 afa311da371f5b6dd970b45378a3d3df567cc9e535818f56f9b3f9d4c9537c1d; kMDItemWhereFroms:
  https://download.developer.apple.com/Developer_Tools/Evaluation_environment_for_Windows_games_4.0_beta_1/Evaluation_environment_for_Windows_games_4.0_beta_3.dmg
  (the folder says beta_1, the file says beta_3); carries com.apple.quarantine (Safari).
- `codesign -dv` on the .dmg: "code object is not signed at all"; `spctl -a -t open --context context:primary-signature`:
  rejected, "no usable signature". Authenticity must be checked on the binaries inside.
- `hdiutil imageinfo -plist`: "Software License Agreement" = true (UDIF zlib). `hdiutil udifderez -xml` (deprecated warning,
  still works) exposes resources LPic 5000, "RTF " 5002 "English SLA", STR# 5002; decoded with textutil it is Apple's
  "SOFTWARE LICENSE AGREEMENT FOR GAME PORTING TOOLKIT", footer "EA18380 8/17/2023".
- `hdiutil attach -readonly -nobrowse -noautoopen -mountpoint <dir> <dmg> </dev/null` mounted in 3 s, rc 0, with NO license
  prompt, and warned: "'hdiutil attach -readonly -nobrowse -mountpoint ...' is deprecated. Please use 'diskutil image attach
  --readOnly --mountOptions nobrowse --mountPoint ...' instead." The tool must ask for acceptance itself.
- Volume root: Acknowledgements.rtf, License.rtf, Read Me.rtf, redist/lib/{external,wine}. No Wine build is included.
  external/: D3DMetal.framework (Versions/A, Current -> A), libd3dshared.dylib.
  wine/x86_64-windows/: d3d10.dll d3d11.dll d3d12.dll d3d12core.dll dxgi.dll nvapi64.dll nvngx-on-metalfx.dll
  wine/x86_64-unix/: the same 7 names as .so, every one a symlink to ../../external/libd3dshared.dylib.
- `codesign -dv --verbose=4`: D3DMetal.framework Identifier=com.apple.D3DMetal, libd3dshared.dylib Identifier=com.apple.libd3dshared,
  both Authority=Software Signing / Apple Code Signing Certification Authority / Apple Root CA, TeamIdentifier=not set, x86_64 thin;
  `codesign --verify --strict -R='anchor apple'` passes for both. No xattrs on files in the mounted volume.
- Framework Info.plist: CFBundleShortVersionString 4.0b3, DTPlatformVersion 26.4, LSMinimumSystemVersion 14.0.
- License (read in full) section 2A: use "for the sole purpose of developing, testing, or evaluating video games for use on
  Apple-branded products"; 2A(iii)/2C: distribution only non-commercial; the Framework only "in its entirety"; notices must be
  reproduced on each copy; 2C: no use on non-Apple devices, no hosting/renting; 2D: no modification or derivative works.
- Read Me (verbatim facts): runs on "Apple Silicon Macs running macOS 15 Sequoia or higher"; 16GB RAM or more recommended; libraries
  "must be configured with a custom version of the Wine translation environment"; install by `ditto ".../redist/lib/" .` into the
  Wine lib dir; MetalFX: rename nvngx-on-metalfx.{so,dll} to nvngx.{so,dll} and copy nvngx.dll + nvapi64.dll into the prefix's
  windows\system32; env vars D3DM_SUPPORT_DXR (default 0 on M1/M2, 1 on M3 and later), ROSETTA_ADVERTISE_AVX (default 0, macOS 15+),
  D3DM_ENABLE_METALFX (default 0, macOS 26: DLSS converted to MetalFX), D3DM_MTL4 (macOS 27+: Metal 4 backend on by default, 0 = Metal 3),
  D3DM_MAX_FPS (unset; caps frame rate); logging: messages prefixed "D3DM" in the terminal and in the system log under category
  "D3DMetal"; Metal debugging vars MTL_CAPTURE_ENABLED=1 D3DM_DXIL_PROCESS_DEBUG_INFORMATION=1 with `gpucapture` (macOS 27+);
  Windows build number via HKLM\Software\Microsoft\Windows NT CurrentBuild/CurrentBuildNumber after setting the version in winecfg;
  Mono/.NET/MSVCRT are not preinstalled; shader cache at $(getconf DARWIN_USER_CACHE_DIR)/d3dm/<GAME_NAME>/shaders.cache.
  The Read Me still says `brew install --cask --no-quarantine gcenx/wine/<XYZZY>` (that flag is gone from current Homebrew;
  verify). It documents no separate frame-generation switch.

## Spike B: winecx-gptk 4.8.3 (Wine 11.19) + GPTK 4.0b3, assembled per Apple's Read Me (2026-11-18 ~19:25)
- Assembly: APFS clone (`cp -c -R`) of the runtime, then `ditto <mounted image>/redist/lib/ <runtime>/Wine/lib/`, plus
  nvngx.dll as a byte-identical copy of nvngx-on-metalfx.dll and nvngx.so as a symlink to ../../external/libd3dshared.dylib
  (Read Me MetalFX step). All 18 regular files from redist/lib compared byte-identical by sha256; symlinks preserved;
  `codesign --verify --strict -R='anchor apple'` still passes for both Mach-O components in the new location.
- Quarantine: files on the mounted volume show no xattrs, but every copied file, directory and symlink inherited
  com.apple.quarantine from the Safari-downloaded image (same event UUID). Wine still loaded the quarantined Apple-signed
  dylibs without any prompt; the tool should still remove quarantine from the verified copies only.
- Fresh prefix on the assembled runtime: wineboot rc 0 in 42 s.
- gp-d3d12-smoke on D3DMetal: PASS, adapter "AMD Compatibility Mode", vendor 0x1002, device 0x66af, feature_level 12_1,
  934 frames in 8 s, readback 336699ff. vmmap of the running process lists .../lib/external/D3DMetal.framework/Versions/A/D3DMetal,
  .../Resources/libmetalirconverter.dylib and .../lib/external/libd3dshared.dylib.
- gp-d3d11-smoke on D3DMetal: PASS, same adapter identity, feature_level 11_1, 782 frames, readback ok; vmmap also lists
  libdxccontainer.dylib.
- D3DMetal identity differs from the builtin path ("Apple M6", vendor 0x106b, FL 11_0 on vkd3d), so adapter name + vendor id
  + loaded images together prove D3DMetal rendered. D3DMetal printed no D3DM lines to stderr and nothing under the
  "D3DMetal" log category during these clean runs (`log show --predicate 'category == "D3DMetal"'`).

## Example game on D3DMetal (spike B, runs game-gptk-1 and game-gptk-2, 2026-11-18 ~19:27-19:35)
- Bottle on the assembled runtime, game copied in with `cp -c -R` (APFS clone), launched windowed with
  `-screen-fullscreen 0 -screen-width 1280 -screen-height 720 -logFile C:\gameport\logs\Player.log` (Unity player arguments,
  recipe-level only). GST_REGISTRY_1_0 and XDG_CACHE_HOME pointed inside the spike root; ~/.cache stayed untouched.
- Player.log: "Direct3D 11.0 [level 11.1]", "Renderer: AMD Compatibility Mode (ID=0x66af)" (the D3DMetal identity);
  vmmap of the game process lists D3DMetal.framework/Versions/A/D3DMetal plus libdxccontainer, libdxilconv, libmetalirconverter,
  and lib/external/libd3dshared.dylib.
- Media path (GST_DEBUG=WINE:5): MP4 demux ("video/quicktime, variant=iso"), H.264 (avc) decoded to 1920x1080 NV12, AAC via
  "libav AAC (Advanced Audio Coding) decoder". Pipeline 1 set up at t+0 s, torn down and pipeline 2 set up at t+10 s, pipeline 2
  torn down at t+16 s (videos are 9.8 s and 5.7 s); no GStreamer bus "error" messages. Both boot videos played to the end.
- The known boot-video black screen did not reproduce with this runtime: no game-file change was needed.
- gp-winlist (EnumWindows helper built from testprogs/winlist.c) at t+75 s: one visible window, class "UnityWndClass",
  title "Desperados III", image C:\Games\Desperados 3 Demo\Desperados III.exe.
- `wine taskkill /im "Desperados III.exe"` (WM_CLOSE, no /F) ended the game within 1 s, exit 0, in both runs.
- Main menu not visually confirmed yet: `screencapture` failed with "could not create image from display" (no Screen Recording).
- First launch on a fresh runtime waited ~2 min before the videos started: Rosetta translating the 231 GStreamer plugins
  ahead of time on first load (cache under /private/var/db/oah). With the AOT cache warm, a cold registry rebuild took 3 s.

## Media Foundation self-test (testprogs/mf_smoke.c -> gp-mf-smoke.exe)
- On the assembled runtime: MFStartup ok; MFTEnumEx finds 1 H.264 video decoder and 1 AAC audio decoder; both activate (S_OK);
  result=pass. With an empty GST_REGISTRY_1_0 file it rebuilt the registry in 3 s wall (AOT cache already warm). Wine's MFTs
  publish no MFT_FRIENDLY_NAME_Attribute. Suitable as a per-runtime warm-up and a "can this runtime play game videos" check.
- llvm-mingw 20261104 extracted is 772 MB, so building helpers on a user's Mac needs a plan (fetch, build, prune).

## Steam installer (download only so far)
- https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe: 2380800 bytes, Last-Modified Mon, 20 May 2024 22:23:49 GMT,
  ETag "664bcd75-245400", sha256 7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb; `file`: PE32 Intel 80386,
  "Nullsoft Installer self-extracting archive"; manifest "Nullsoft Install System v3.0", requestedExecutionLevel requireAdministrator.
- `brew info --json=v2 osslsigncode`: 2.16, GPL-3.0-or-later, depends on openssl@4, bottle tag arm64_golden_gate.

## Steam client on the 4.8.3 + 4.0b3 engine (run steam-gptk-1, 2026-11-18 19:38-19:45, then evidence at ~22:50)
- Fresh prefix; `reg add HKCU\Software\Wine\AppDefaults\steamwebhelper.exe\DllOverrides /v nvapi64 /d ""` (disable) rc 0.
- `wine C:\gameport\SteamSetup.exe /S`: exit 0 after 3 s; C:\Program Files (x86)\Steam created.
- `steam.exe`: bootstrap_log.txt "Downloaded new manifest: /steam_client_win64 version 1794536281", "updater built Nov 12 2026";
  only a "Steam" (updater) window for ~2 min, then the first steam.exe exited 42 and the client relaunched itself
  (bootstrap_log "Startup - Steam Client launched" again at 19:41:46; "Download skipped ... installed version 1794536281"
  at 19:43:49). The spike script wrongly treated exit 42 as the end, so detection must follow the bottle, not the first PID.
- gp-winlist later showed: visible window, class "SDL_app", title "Sign in to Steam", rect 610,335,1310,775, image
  C:\Program Files (x86)\Steam\bin\cef\cef.win64\steamwebhelper.exe; processes alive: steam.exe, steamservice.exe
  /RunAsService, steamwebhelper.exe (main, network, storage, renderer, gpu-process).
- `wine "C:\Program Files (x86)\Steam\steam.exe" -shutdown`: rc 0, every Steam process gone within 3 s.
- No credentials were entered; Steam logs stayed inside the prefix.

## Isolated bottle per DESIGN §7.1-7.3 (spike A1/B5/B6 subset, run iso1, 2026-11-18 22:53-22:56)
- Clean environment via `env -i` (HOME, USER, LOGNAME, LANG, TMPDIR, PATH=/usr/bin:/bin:/usr/sbin:/sbin, WINEPREFIX,
  WINEDEBUG=fixme-all, XDG_CONFIG_HOME/XDG_CACHE_HOME/XDG_DATA_HOME inside the bottle, GST_REGISTRY_1_0 per engine,
  DXVK_STATE_CACHE_PATH, DXVK_LOG_PATH, DXMT_SHADER_CACHE_PATH, DOTNET_EnableWriteXorExecute=0); `xdg/config/user-dirs.dirs`
  with double-quoted absolute targets inside the bottle for DESKTOP, DOCUMENTS, DOWNLOAD, MUSIC, PICTURES, VIDEOS, TEMPLATES.
- `wineboot --init` with WINEDLLOVERRIDES='winemenubuilder.exe=': rc 0 in 8 s (Rosetta cache warm). Then dosdevices/z: removed
  and `reg add HKCU\Software\Wine\DllOverrides /v winemenubuilder.exe /d ""` rc 0. dosdevices then holds only c:.
- users/crossover/{Documents,Downloads,Music,Pictures,Videos} became symlinks into the bottle's home/; Desktop is a folder whose
  "My Mac Desktop" link also resolves inside the bottle. Symlink invariant over prefix/drive_c and prefix/dosdevices: 0 violations.
- With z: removed and the clean env: gp-d3d12-smoke PASS (AMD Compatibility Mode, FL 12_1), gp-d3d11-smoke PASS (FL 11_1),
  gp-mf-smoke PASS. ~/.cache unchanged.
- Example game in this bottle: Player.log "Direct3D 11.0 [level 11.1]", "Renderer: AMD Compatibility Mode (ID=0x66af)"; two
  GStreamer video pipelines 10.8 s apart (GST_DEBUG=WINE:4); visible window class UnityWndClass title "Desperados III";
  WM_CLOSE quit in 1 s, exit 0; saves under prefix/drive_c/users/crossover/AppData/Local/; nothing written under home/.
- `pgrep -f "<exe>"` can return the loader PID instead of the game process, so the D3DMetal image check must test every
  matching PID.
- D3DMetal shader cache ($(getconf DARWIN_USER_CACHE_DIR)d3dm/) uses one folder per executable image name, shared by every
  Wine wrapper on the Mac: entries "GalaxyClient.exe" and "GOG Galaxy Notifications Renderer.exe" dated 2026-11-16 predate this
  work; "Desperados III.exe", "gp-d3d11-smoke.exe", "gp-d3d12-smoke.exe", "steam.exe", "steamsysinfo.exe", "steamwebhelper.exe"
  were created by today's spikes (19:26-19:41). A tool may own only entries it observed appearing after its own launch.

## Launcher stub (spike A5, 2026-11-18 ~22:58)
- launcher/stub.c (CoreFoundation + posix_spawn; waitpid retried only on EINTR) built with
  `$(xcode-select -p)/usr/bin/clang -O2 -Wall -Wextra -Werror -mmacosx-version-min=15.0 -arch arm64 -isysroot "$(xcrun --sdk
  macosx --show-sdk-path)" -framework CoreFoundation`: SDK path /Library/Developer/CommandLineTools/SDKs/MacOSX.sdk; output
  "Mach-O 64-bit executable arm64", `codesign -dv` flags=0x20002(adhoc,linker-signed).
- Bundle Contents/{Info.plist,MacOS/launcher} with CFBundleIdentifier local.gameport.<id>, CFBundleExecutable launcher,
  CFBundlePackageType APPL, LSMinimumSystemVersion 15.0, LSUIElement true, GameportTool, GameportGameId; `plutil -lint` OK;
  `codesign --force -s -` then `codesign --verify --strict`: "valid on disk", "satisfies its Designated Requirement";
  xattrs: only com.apple.provenance (no quarantine).
- `open -W "<bundle>"` (Launch Services, as a Finder double-click) returned rc 0 after 10 s. Process tree: the bundle's
  launcher (PPID 1, launchd) spawned the tool with argv "game launch spike-smoke --from-launcher" and waited for it.
- Through that launcher, gp-d3d12-smoke in the isolated bottle passed on D3DMetal: adapter AMD Compatibility Mode,
  feature_level 12_1, D3DMetal.framework/Versions/A/D3DMetal and lib/external/libd3dshared.dylib in vmmap.
- Rosetta's AOT artefacts for the GPTK libraries appear in vmmap as /private/var/db/oah/<hash>/<hash>/D3DMetal.aot and
  libd3dshared.dylib.aot.
