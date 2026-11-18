# Unity players and the example game under Wine (verified)

Independent verification pass, 2026-11-18. Every row below was re-checked today from a source opened in this
pass (bug tracker XML, `gh api`, release pages, source code, `brew info`, remote archive listings, or the main
session's spike B logs under `.spike/runs/`). Fetched copies live in `.spike/research/unity-verify/` and
`.spike/research/dl/unity-vfy-*` (both git-ignored).

## Summary

The Desperados III demo's black screen came from Wine's stub Media Foundation media source failing on the two
H.264/AAC boot videos in `StreamingAssets/bootup`. This is Wine bug 49287, filed against Wine Staging 5.9 in 2020. The
bug was closed WORKSFORME in 2021 without anyone confirming the videos play. The developer, PCGamingWiki and the bug
all work around it by moving or deleting those two `.mp4` files; PCGamingWiki says renaming them does not help. The
candidate runtime is frankea/winecx-gptk 4.8.3. Its Wine tree is a third party's merge of CrossOver 26.3.0 sources
(Wine 11.0) with upstream Wine 11.19. With the user's GPTK 4.0b3 added, the main session's spike B showed the media
path working on D3DMetal. winegstreamer used the runtime's bundled GStreamer 1.26.3: qtdemux demuxed the MP4,
VideoToolbox (`vtdec_hw`) decoded the H.264, `avdec_aac` decoded the AAC, and both boot videos ran their full length.
Nobody has yet seen the frames on screen. The game loads `mfreadwrite.dll` (the Source Reader), not
`mfmediaengine.dll`. The open risk is Unity's shared-texture video path, which differs by graphics layer:
- **Wine's own dxgi:** `GetSharedHandle` is a stub.
- **DXVK:** refuses textures that were not created shareable.
- **DXMT:** returns a null handle for them, and its "fall back to software" hack is reported as not sufficient.
- **Wine 11.20:** has a change that pushes Unity onto software decoding, but the runtime's 11.19 tree does not.
- **D3DMetal:** its behaviour is unknown.

The first pass needs these corrections:
- Gcenx's Wine builds have bundled GStreamer.framework since 11.20.
- CrossOver 26.3 ships 17 GStreamer plugins with no gst-libav and no FFmpeg. It decodes H.264 and AAC through Apple's
  VideoToolbox and AudioToolbox (`vtdec`, `atdec`).
- A Player.log that ends at the "Enlighten" line is normal for this game, so it is not a failure signal.
- MelonLoader uses `app.info` only as a fallback.

`winetricks mf` and mf-install both depend on Microsoft binaries and must not be offered.

## Verified facts

Status: confirmed = re-checked and true; corrected = true only after the change written here; unverified = could not
be checked from a primary source today; refuted = false (kept so nobody reuses it).

| ID | Fact (as verified) | Source | Checked 2026-11-18 via | Status |
|---|---|---|---|---|
| unity-01 | Wine bug 49287 "Desperados 3 Demo only shows a black screen with a styled cursor": filed 2020-05-29, version 5.9, x86-64, Linux, component "-unknown", URL field `https://www.gog.com/game/desperados_iii_demo`. The hyperkitty thread 74A62HEC… is this bug's mail thread. | https://bugs.winehq.org/show_bug.cgi?id=49287 (ctype=xml); https://list.winehq.org/hyperkitty/list/wine-bugs@list.winehq.org/thread/74A62HEC6CCKGRMA7BKU7J6AUWXSNQH6/ | curl (XML with a non-browser UA; a browser UA gets an Anubis bot challenge) | confirmed |
| unity-02 | Attachment 67292 log: "Wine Staging 5.9 is a testing version…" and `fixme:mfplat:mfsource_CreatePresentationDescriptor (…): stub`. Reporter: "This seems to be due to missing mfplat functions." | https://bugs.winehq.org/attachment.cgi?id=67292 (decoded from bug XML) | curl + base64 decode, grep | confirmed |
| unity-03 | Comment 3: delete "00_thqnordic_logo_color_white.mp4" & "01_bootup_mimimi.mp4" in `Desperados III_Data/StreamingAssets/bootup`, then "you get into the game". Comment 2: installing native mfplat "didn`t make a difference". | bug 49287 | curl | confirmed |
| unity-04 | 2021-03-28: NEW → RESOLVED WORKSFORME ("can no longer be reproduced"). 2021-10-29: RESOLVED → CLOSED. `cf_fixedby_sha1sum` is empty and the target milestone is "---". Sivov asked "Do you see these video files playing correctly?" and nobody answered. | https://bugs.winehq.org/show_activity.cgi?id=49287; bug XML | curl | confirmed |
| unity-05 | Steam post by Frilke, 16 Jun 2020 12:11pm, written for the team ("We have not seen this before after testing with hundreds of PC setups"). Diagnosis: "Somehow the engine cant play these videos on your system". Fix: install the Windows Media Feature Pack, else "delete the two .mp4 files" in `…\Desperados III_Data\StreamingAssets\bootup\`. | https://steamcommunity.com/app/610370/discussions/0/2451595501488856703/ | curl | confirmed |
| unity-06 | PCGamingWiki "Skip intro videos": "Move or delete both video files" and "Renaming the video files does not prevent them from being shown upon game launch" (Refcheck 2020-06-17). That the game plays whatever is in the folder is inference. | https://www.pcgamingwiki.com/w/api.php?action=parse&page=Desperados_III&prop=wikitext&format=json | curl | confirmed |
| unity-07 | ProtonDB 610370: tier gold, bestReportedTier platinum, trendingTier platinum, 52 reports, confidence strong, score 0.69. 1297140 is the Steam demo (PCGW: `steam://install/1297140`): tier pending, provisionalTier borked, 1 report. | https://www.protondb.com/api/v1/reports/summaries/610370.json; …/1297140.json; PCGW wikitext | curl | confirmed |
| unity-08 | Individual ProtonDB reports were not read. The site is JS-only, and its report-data URL comes from an obfuscated, rate-limited client routine, which this pass did not try to get around. Two search-engine summaries describe Proton 5.x-era reports: black screen after the logo blamed on missing WMF, fixes with mf-install or a Proton-5.9-GE-2-MF build, and WMF DLLs clashing with Proton-GE. The specific "GE-Proton8-32 / 9-1 / 9-20" claims were not found. | WebSearch (2 queries); `.spike/research/dl/protondb-js/main.js` | WebSearch, read of the JS bundle | unverified |
| unity-09 | DominiqueLrx, who signs as a Unity audio/video developer (24 Feb 2017, thread tagged 5.6-beta): H.264 is "supported natively by Media Foundation on Windows", and Unity's VP8 decoder "on most platforms is a software implementation". Applying this to 2018.4 is inference. | https://discussions.unity.com/t/video-decoding-windowsvideomedia-error-0xc00d36b4/655771 | WebFetch (curl got HTTP 403) | confirmed |
| unity-10 | In spike B the 2018.4.15f1 game process mapped `mfreadwrite.dll`, `mfplat.dll`, `mf.dll` and `winegstreamer.dll`, and no `mfmediaengine.dll`. So this player uses the Source Reader, not IMFMediaEngine. Whether 2018.4 attaches a DXGI device manager is unverified. The bug 48258 comment 7 quote ("ReadSample series seems to have improved the situation in some of Unity titles") is confirmed. | `.spike/runs/game-gptk-{1,2}/vmmap.txt`; https://bugs.winehq.org/show_bug.cgi?id=48258 | grep of vmmap output; curl | corrected |
| unity-11 | In upstream master (VERSION "Wine version 11.22") and in the runtime's tree (dappermint/winecx 9f3f644), the MPEG-4 byte-stream handler goes to GStreamer unless two things hold: the DWORD `HKCU\Software\Wine\MediaFoundation\DisableGstByteStreamHandler` is non-zero, and winedmo supports video/mp4. | `dlls/mfsrcsnk/media_source.c` (both trees) | gh api | confirmed |
| unity-12 | The winegstreamer media source calls `wg_parser_create(WG_PARSER_CREATE_FLAG_NONE)` in master and in 9f3f644. wg_parser adds "an extra decodebin" for compressed streams. Spike B logs show NV12 video and decoded AAC leaving the source. | `dlls/winegstreamer/media_source.c`, `wg_parser.c`; `.spike/runs/game-gptk-2/wine.err` | gh api; grep | confirmed |
| unity-13 | `winedmo.spec` exports only `winedmo_demuxer_*`. `wg_h264_decoder` and `wg_aac_decoder` are winegstreamer coclasses, and the H.264 decoder is built on wg_transform. Bug 50277 comment 25: with winedmo active, AAC still went to GStreamer's aacparse ("Need codec_data for raw AAC"). | winedmo.spec, winegstreamer_classes.idl, video_decoder.c; bug 50277 | gh api; curl | confirmed |
| unity-14 | Wine 7.0 removed the QuickTime decoder library (wineqtdecoder): "GStreamer is required for all built-in multimedia codecs also on macOS." | https://raw.githubusercontent.com/wine-mirror/wine/wine-7.0/ANNOUNCE | curl | confirmed |
| unity-15 | Commit 34d085e3e0 "dxgi: Implement D3D11_CREATE_DEVICE_VIDEO_SUPPORT" (authored 2026-08-20, committed 2026-10-08) returns DXGI_ERROR_UNSUPPORTED when the device has no decode profiles. Its message: it "causes the Unity3D video player … to use a fallback path". It is 123 commits after wine-11.19 and is contained in wine-11.20. Nuance: d3d11 drops the flag when the adapter is NULL and the driver type is HARDWARE. | gh api commits/34d085e3e0, compare wine-11.19… and wine-11.20…; `dlls/d3d11/d3d11_main.c` | gh api | confirmed |
| unity-16 | In master, `dxgi_resource_GetSharedHandle` is a FIXME stub returning E_NOTIMPL, and d3d11 `OpenSharedResource`/`OpenSharedResource1` are E_NOTIMPL stubs too. The same stub is in winecx 9f3f644 and in CrossOver 26.3.0's source. | `dlls/dxgi/resource.c`, `dlls/d3d11/device.c` | gh api; tar source | confirmed |
| unity-17 | Bug 50277 "Haven intro video does not play" (UNCONFIRMED, winegstreamer, filed 2020-12-07) collects many Unity duplicates. Its comments trace the failure to UnityPlayer's second, video-capable device and cross-device GetSharedHandle/OpenSharedResource. MR-11398 (`no_create_flags=0x800`) and MR-11404 ("dxgi: Support GetSharedHandle() for UnityPlayer.dll") are both still "opened" today. Master has 0 hits for `no_create_flags`. | bug 50277 XML; https://gitlab.winehq.org/api/v4/projects/wine%2Fwine/merge_requests/11398 and /11404; gh code search | curl; gh api | confirmed |
| unity-18 | frankea/Whisky #308 (open): Unity 6000.0.68f1 on DXMT shows black video with audio, and Player.log has "Got null handle from IDXGIResource::GetSharedHandle". The maintainer said the reader code is the same in "wine-11.15, wine-11.16, master, and the winecx tree the 4.6.4 beta is built from". Checked directly: 4.8.3's tree (9f3f644) `mfreadwrite/reader.c` is byte-identical to master and takes `MF_SA_D3D11_SHARED*` only from the reader's own attributes. | gh api repos/frankea/Whisky/issues/308 (+comments); reader.c in both trees | gh api + diff | confirmed |
| unity-19 | The runtime's 64-bit d3d11 is Gcenx DXVK-macOS v1.10.3-20230507-repack (per the build workflow). Like upstream 1.10.3, its `GetSharedHandle` returns E_INVALIDARG unless the texture has `D3D11_RESOURCE_MISC_SHARED`, and neither handles VIDEO_SUPPORT. | Gcenx/DXVK-macOS and doitsujin/dxvk `src/d3d11/d3d11_resource.cpp`; `.spike/research/runtimes-verify/frankea_build.yml` | gh api | confirmed |
| unity-20 | Runtime 4.8.3 bundles GStreamer 1.26.3 (231 plugin files), and `winegstreamer.so` links it via `@loader_path/../../`. The stock 3.1.1 engine linked `/Library/Frameworks/GStreamer.framework`, and its videos stayed black until the user installed that framework (#165). Correction: "Wine 11.19 from CrossOver 26.3's sources" is a third-party build: dappermint/winecx branch wine1119, i.e. CrossOver 26.3.0 sources (Wine 11.0) with the upstream 11.15–11.19 release trees merged in. | frankea/Whisky v4.8.3, v4.8.4-beta.1 notes and #165; dappermint/winecx; runtime binary | gh api; `otool -L`/`otool -l` | corrected |
| unity-21 | Gcenx builds are configured `--with-ffmpeg --with-gstreamer`. Since 11.20 (and in 11.21) they bundle GStreamer.framework 1.28.1 inside the app ("included within these packages"; 207 plugins, among them isomp4, libav, openh264, applemedia and vpx). Up to 11.18, including the Homebrew cask versions 11.0_1 and 11.16, the framework had to be installed for all users. The README still lists gstreamer-runtime, and the (disabled) casks depend on it. | Gcenx/macOS_Wine_builds README and releases 11.0_1–11.21; listing of wine-devel-11.21-osx64.tar.xz (sha256 9909b486…a0ce = GitHub digest); brew info | gh api; streamed `tar -tJf` (not saved); brew | corrected |
| unity-22 | Homebrew has disabled wine-stable 11.0_1, wine@devel 11.16, wine@staging 11.16 and gstreamer-runtime 1.28.6 since 2026-09-01 (`fails_gatekeeper_check`). whisky 2.3.5 is deprecated (2025-04-09, unmaintained). crossover 26.3.0 is active. | `brew info --json=v2 --cask <name>` | command on this Mac | confirmed |
| unity-23 | CrossOver 26.3.0 source drop (149,054,023 B; sha256 ac99c8ca…6872, re-hashed) contains gst-libav source but no FFmpeg, and its GStreamer is 1.24.4. The shipped app has 17 plugins, none of them gst-libav, openh264, faad or fdkaac. Its `winedmo.so` links no FFmpeg. `libgstapplemedia.dylib` contains `vtdec`, `vtdec_hw` and `atdec` and links VideoToolbox and AudioToolbox, so H.264 and AAC go to Apple's codecs. | crossover-sources-26.3.0.tar.gz; https://media.codeweavers.com/pub/crossover/cxmac/demo/crossover-26.3.0.zip (central directory + 2 members via range requests) | shasum; Python zip listing; otool; strings | confirmed |
| unity-24 | Unity 2018.4 Windows player log: `C:\Users\username\AppData\LocalLow\CompanyName\ProductName\Player.log`. In the runtime's prefixes the Windows user is `crossover`, and in spike B the game created `AppData/LocalLow/Mimimi/Desperados III`. | https://docs.unity3d.com/2018.4/Documentation/Manual/LogFiles.html; `.spike/pfx/game-gptk` | curl; ls | confirmed |
| unity-25 | The 2018.4 standalone table lists `-adapter N`, `-force-d3d11` ("Force the game to use Direct3D 11 for rendering."), `-force-d3d11-singlethreaded`, `-popupwindow`, `-screen-fullscreen` ("This must be 0 or 1."), `-screen-width`, `-screen-height` and `-single-instance`. `-force-gfx-direct` and `-force-d3d11-no-singlethreaded` appear only in the UWP section. | https://docs.unity3d.com/2018.4/Documentation/Manual/CommandLineArguments.html | curl | confirmed |
| unity-26 | The 2018.4 page has 0 hits for `-force-d3d12`, `-force-vulkan` and `-window-mode`; the 2019.4 page lists all three. PCGW gives `direct3d versions = 11` for this game. | 2018.4 and 2019.4 manuals; PCGW | curl | confirmed |
| unity-27 | Unity 2018.4 PlayerPrefs: "stored in the registry under HKCU\Software\[company name]\[product name] key". PCGW gives `HKCU\Software\Mimimi\Desperados III\`. | https://docs.unity3d.com/2018.4/Documentation/ScriptReference/PlayerPrefs.html; PCGW | curl | confirmed |
| unity-28 | MelonLoader takes company and product from globalgamemanagers' PlayerSettings first. `app.info` (line 1 developer, line 2 name) is only its fallback. For the engine version: on Windows it reads the UnityPlayer.dll (or exe) FileVersion; it tries globalgamemanagers and data.unity3d only on other OSes. Unity's docs say nothing about `app.info` (none found). | https://github.com/LavaGang/MelonLoader `MelonLoader/InternalUtils/UnityInformationHandler.cs` | gh api | corrected |
| unity-29 | GOG: "DRM FREE. No activation or online connection required to play." Requirements: Windows 7 64-bit or higher, DirectX "Version 11", "20 GB available space". GOG Galaxy "usage is totally optional". The catalog lists the demo at $0.00, Windows-only. | https://www.gog.com/en/game/desperados_iii_demo; catalog.gog.com | curl | confirmed |
| unity-30 | GOG API: product 1793058586, released 2020-05-27, Windows only. One installer, `installer_windows_en`, version "1.0b", total_size 6,040,846,336 = 1,048,576 + 4,292,870,144 + 1,746,927,616. Each part is a whole number of MiB, so the sizes look rounded (inference); see unity-54. | https://api.gog.com/products/1793058586?expand=downloads,description&locale=en-US | curl | confirmed |
| unity-31 | Valve's docs: `SteamAPI_Init` returns false when "The Steam client isn't running", when the App ID can't be determined, when the user has no license, or when the App ID isn't fully set up. `RestartAppIfNecessary` "effectively runs steam://run/<AppId>", and a `steam_appid.txt` file forces it to return false. The docs say nothing about the case where Steam is not installed. | https://partner.steamgames.com/doc/api/steam_api | curl | confirmed |
| unity-32 | In both the current and the 2017-07 SteamManager.cs: `RestartAppIfNecessary` returning true → `Application.Quit()`; `DllNotFoundException` → Quit; `SteamAPI.Init()` false → LogError and return, with no quit. Steamworks.NET 11.0.0 (2017-11-19) notes: "No longer requires CSteamworks.dll!", so a CSteamworks.dll suggests a pre-11 build (inference). | rlabrecque/Steamworks.NET-SteamManager SteamManager.cs (HEAD and 8956b8463d); Steamworks.NET releases | gh api | confirmed |
| unity-33 | winetricks 20260125-next: the `mf` verb copies only `mf.dll` out of the Win7 SP1 (KB976932) x86 package, adds the x64 package on win64, and sets mf=native,builtin. HEAD requests today: x86 563,934,504 B, x64 947,070,088 B. | https://raw.githubusercontent.com/Winetricks/winetricks/master/src/winetricks; download.windowsupdate.com HEAD | curl | confirmed |
| unity-34 | Sikarugir-App/mf-install (not a GitHub fork, license null) commits these DLLs to `system32/`: colorcnv, mf, mferror, mfplat, mfplay, mfreadwrite, msmpeg2adec, msmpeg2vdec, sqmapi. Its `mfplat.dll` reports CompanyName "Microsoft Corporation", FileVersion 12.0.7600.16385 (win7_rtm). z0z0z/mf-install returns 404. | gh api repos/Sikarugir-App/mf-install, repos/z0z0z/mf-install; one DLL downloaded and parsed | gh api; version-string parse | confirmed |
| unity-35 | GStreamer 1.26.3 looks for its registry at `GST_REGISTRY_1_0`, then `GST_REGISTRY`, then `g_get_user_cache_dir()/gstreamer-1.0/registry.<cpu>.bin`. GLib's cache dir is `XDG_CACHE_HOME`, else `~/.cache`. Docs: GST_REGISTRY makes GStreamer "use a different file for the plugin cache / registry". | gstregistry.c @1.26.3; GNOME/glib gutils.c; https://gstreamer.freedesktop.org/documentation/gstreamer/running.html | gh api; curl | confirmed |
| unity-36 | Upstream winegstreamer starts GStreamer from `DllGetClassObject` ("if (!init_gstreamer()) return CLASS_E_CLASSNOTAVAILABLE"); `DllRegisterServer` does not start it. The init passes `--gst-disable-registry-fork`. Runtime tree 9f3f644 and CrossOver 26.3.0 keep that flag; 9f3f644 only adds `set_bundled_plugin_path()` (unity-46). | `dlls/winegstreamer/main.c`, `unixlib.c` (master, 9f3f644, CX 26.3.0 source) | gh api; tar source | confirmed |
| unity-37 | `GST_DEBUG` defaults come from WINEDEBUG's mfplat, quartz and wmvcore channels: trace → "WINE:9,4", warn → "3", err → "1". `GST_DEBUG_NO_COLOR` is set to "1". All use `setenv(…, FALSE)`, so values already set win. `GST_DEBUG_FILE` "redirect[s] all GStreamer debug messages to this file". | main.c, unixlib.c; running.html | gh api; curl | confirmed |
| unity-38 | Forum poster Tautvydas-Zilys (no staff badge in the fetched text) says the crash handler "captures the dump file of the crash game and writes it to disk", and that it "only handles hard application crashes, not C# exceptions". If you delete it, it "will not launch". The 2018.4 docs put crash reports in `%USERPROFILE%\AppData\LocalLow\(CompanyName)\(ProjectName)\Crashes`. | https://discussions.unity.com/threads/what-is-the-unity-crash-handler-do-i-need-it.929088/; Windows.CrashReporting-crashReportFolder (2018.4) | WebFetch; curl | corrected |
| unity-39 | In GStreamer 1.26.3: `isomp4/qtdemux.c` is in gst-plugins-good; `gstavviddec.c` and `gstavauddec.c` in gst-libav; `applemedia/vtdec.c` in gst-plugins-bad (1.26.3 has no atdec); `faad`, `openh264` and `fdkaac` in gst-plugins-bad. The runtime's `lib/gstreamer-1.0` (231 files) has isomp4, libav, openh264, faad, fdkaac, applemedia and vpx. | gh api GStreamer/gstreamer @1.26.3; ls of `.spike/rt/winecx-gptk-4.8.3` | gh api; ls | confirmed |
| unity-40 | The 2018.4 manual's `-logFile <pathname>` entry (in the Editor table) says it sets "where the Editor or Windows/Linux/OSX standalone log file are written". In spike B, `-logFile C:\gameport\logs\Player.log` produced that file (2,317 B). | CommandLineArguments 2018.4; `.spike/pfx/game-gptk/drive_c/gameport/logs` | curl; ls | confirmed |
| unity-41 | Spike B on D3DMetal: decodebin chose "QuickTime demuxer", "H.264 parser", "Apple VideoToolbox decoder (hardware only)", "AAC audio stream parser" and "libav AAC (Advanced Audio Coding) decoder", with "GStreamer library version GStreamer 1.26.3". In 1.26.3, `vtdec_hw` has rank PRIMARY+1 and `avdec_h264` has PRIMARY, so VideoToolbox wins. It worked under Rosetta. | `.spike/runs/game-gptk-2/wine.err`; vtdec.c, gstavviddec.c @1.26.3 | grep; gh api | confirmed |
| unity-42 | Spike B: parser 1 was created at 0:00:00.0099 and parser 2 at 0:00:10.84, and parser 2's pads were removed at 0:00:16.59. That matches the 9.8 s and 5.7 s boot videos running their full length. There were no bus errors, and a "Desperados III" window was up at t+75 s. The frames were not visually confirmed (no Screen Recording). | `.spike/runs/game-gptk-2/{wine.err,winlist.txt,timeline.txt}`; spike-notes.md | grep of logs | confirmed |
| unity-43 | The Player.log of that run ends at "Setting up 6 worker threads for Enlighten." even though both videos decoded. That is the same last line as spike A's stalled DXVK run. So a log that stops there is not, on its own, a failure signal for this game. | `.spike/runs/game-gptk-1/Player.log`; spike-notes.md (spike A) | read | confirmed |
| unity-44 | The runtime's Wine tree is dappermint/winecx branch wine1119 at 9f3f644 (VERSION "Wine version 11.19"). The repo calls itself a "mirror of https://media.codeweavers.com/pub/crossover/source/", but the branch has third-party commits "chore(upstream): import wine 11.19 release tree" and "feat(wine): merge wine 11.19". CrossOver 26.3.0's own source says "Wine version 11.0". | gh api repos/dappermint/winecx (VERSION @9f3f644 and @crossover-26.3.0, commits); CX source tarball | gh api; tar | confirmed |
| unity-45 | In 9f3f644, `dlls/dxgi/device.c` has no `D3D11_CREATE_DEVICE_VIDEO_SUPPORT` handling (34d085e3e0 is absent), and `GetSharedHandle` is the E_NOTIMPL stub. The runtime therefore does not have Wine's Unity software-decode fallback on wined3d. | dxgi/device.c, resource.c @9f3f644 | gh api + grep | confirmed |
| unity-46 | The runtime's `winegstreamer.so` has rpaths `@loader_path/`, a builder `/nix/store/…-gstreamer-1.26.3/lib` path, and `@loader_path/../../`. Its `set_bundled_plugin_path()` sets `GST_PLUGIN_SYSTEM_PATH_1_0` to `<lib>/gstreamer-1.0` and does not overwrite an existing value ("no overwrite: an explicit GST_PLUGIN_SYSTEM_PATH_1_0 stays in charge"). GStreamer also scans `GST_PLUGIN_PATH_1_0`/`GST_PLUGIN_PATH` on top of that path. | otool -l on runtime; unixlib.c @9f3f644; gstregistry.c @1.26.3 | otool; gh api | confirmed |
| unity-47 | DXMT 0.80 makes `CreateFence` return E_FAIL on a device created with VIDEO_SUPPORT. The commit says: "This makes Unity game fallbacks to software video decoding". For non-shared textures it returns S_OK with a NULL handle. Bug 50277 comment 50 says the hack "was found to not be sufficient". | 3Shain/dxmt v0.80 `src/d3d11/d3d11_device.cpp`, `d3d11_texture_device.cpp`; commit 14038e44; bug 50277 | gh api; curl | confirmed |
| unity-48 | Spike B process snapshots at 01:15 and 04:00 elapsed show only `Desperados III.exe`, wineserver and two winedevice.exe. No UnityCrashHandler64.exe was running, so for this game the launcher can watch the game process alone (inference for crash cases). | `.spike/runs/game-gptk-{1,2}/ps.txt` | read | confirmed |
| unity-49 | The main session's checksum baseline of the demo (4,810 files) has exactly two files under `StreamingAssets/bootup` (the two .mp4), no other loose video files, no `steam_appid.txt`, the GOG files `goggame-1793058586.*`, `UnityCrashHandler64.exe`, and one `resources.resource`. That last file is where Unity keeps imported clip data, so in-game videos may live there (inference). | `.evidence/preflight/desperados3demo.sha256` | grep | confirmed |
| unity-50 | The game ran with no Steam client in its bottle: the spike B prefix has no Steam folder, and the game window was up at t+75 s. A missing Steam did not stop this GOG build. | `.spike/pfx/game-gptk/drive_c`; winlist.txt | ls; read | confirmed |
| unity-51 | The frankea build's `lib/gptk-video/d3d12shim.dll` supplies a D3D12 video processor because "d3dmetal exposes no ID3D12VideoDevice". It is installed only by `install-whiskywine.sh --gptk`, so a runtime assembled per Apple's Read Me (as in spike B) does not have it. This game is D3D11-only, so the shim is irrelevant here (inference). | `.spike/research/runtimes-verify/frankea_build.yml`; gh api repos/frankea/winecx-gptk/contents/gptk-video | read; gh api | confirmed |
| unity-52 | Wine 10.0 added the opt-in FFmpeg backend: "It can be enabled by setting the value `DisableGstByteStreamHandler=1`" under `HKCU\Software\Wine\MediaFoundation`. The notes say it needs more work "especially for D3D-aware playback". | https://raw.githubusercontent.com/wine-mirror/wine/wine-10.0/ANNOUNCE.md | curl | confirmed |
| unity-53 | frankea/Whisky PR #285 (closed): "Unity 6000.3 players delay-load `d3d12.dll` at startup". Disabling d3d12 led to an unhandled 0xC06D007E at startup. This backs "never disable d3d12 for Unity". | gh api repos/frankea/Whisky/issues/285 | gh api | confirmed |
| unity-54 | All three GOG installer part sizes are exact multiples of 1,048,576 (1, 4,094 and 1,666 MiB). The API sizes therefore can't serve as an exact byte check for the user's `.exe`/`.bin` files (inference from the arithmetic). | api.gog.com (unity-30) | arithmetic | confirmed |
| unity-55 | Gcenx builds have bundled GStreamer.framework 1.28.1 inside the app since 11.20 (release notes: "`GStreamer.framework` v1.28.1 is included within these packages"). 11.18 and earlier needed a system-wide install. See unity-21. | Gcenx/macOS_Wine_builds releases 11.16–11.21; 11.21 tarball listing | gh api; streamed `tar -tJf` | confirmed |
| unity-56 | CrossOver 26.3.0 (zip 387,192,026 B, Last-Modified 2026-07-21) bundles 17 GStreamer plugins: applemedia, asf, audioconvert, audioparsers, audioresample, avi, coreelements, deinterlace, id3demux, isomp4, opengl, playback, typefindfunctions, videoconvertscale, videofilter, videoparsersbad and wavparse. Its applemedia links libgstreamer compat version 2405 (1.24 series) and contains `vtdec`, `vtdec_hw` and `atdec`. See unity-23. | https://media.codeweavers.com/pub/crossover/cxmac/demo/crossover-26.3.0.zip (range requests, about 2.6 MB read per member) | Python zip listing; otool; strings | confirmed |
| unity-57 | Wine MRs 11398 and 11404 are both in state "opened" (unmerged) on 2026-11-18. They were last updated 2026-08-21 and 2026-08-19. | GitLab API v4 merge_requests/11398, /11404 | curl | confirmed |
| unity-58 | The mf-install fork's `mfplat.dll` is Microsoft's Windows 7 RTM binary: "Microsoft Corporation", "12.0.7600.16385 (win7_rtm.090713-1255)". | Sikarugir-App/mf-install `system32/mfplat.dll` | downloaded into its own folder; version strings parsed | confirmed |
| unity-59 | In spike B the game process mapped the runtime's `mfreadwrite.dll`, `mf.dll`, `mfplat.dll` and `winegstreamer.dll`, plus D3DMetal's `d3d11.dll`/`dxgi.dll`. `mfmediaengine` appears 0 times in either vmmap. See unity-10. | `.spike/runs/game-gptk-{1,2}/vmmap.txt` | grep | confirmed |
| unity-60 | Rosetta AOT artefacts (`winegstreamer.so.aot`, `winedmo.so.aot`) are mapped in the game process. That fits the main session's finding that most of the ~2 min first-launch wait is Rosetta translating the 231 bundled plugins. The timing was not re-measured today, and the AOT cache folder is not readable without root. | `.spike/runs/game-gptk-1/vmmap.txt`; spike-notes.md | grep; `ls /private/var/db/oah` (Operation not permitted) | confirmed |
| unity-x01 | REFUTED framing from the first pass: "D3DMetal is untested" and "the spike run was cut off during the video phase". Spike B ran the game on D3DMetal and both boot videos decoded fully (unity-41/42); only the on-screen check is missing. | spike-notes.md; `.spike/runs/game-gptk-2` | read | refuted |
| unity-x02 | Corrected framing from the first pass: it said winegstreamer's in-process registry scan is what stalls the first launch. Per the main session, most of the ~2 min wait is Rosetta translating the 231 plugins on first load: a cold registry rebuild took 3 s once the translation cache was warm (main-session measurement, not re-run here). A warm-up exe at setup is still right, because it pays both costs. | spike-notes.md; unity-60 | read | corrected |

## Recommendations

1. **Runtime-level fix, the default:** ship the candidate runtime's bundled GStreamer, use D3DMetal for Unity D3D11
   titles, and make the media path deterministic.
   - At setup, check that the runtime's `lib/gstreamer-1.0` has `libgstisomp4`, at least one H.264 decoder
     (`libgstapplemedia` with `vtdec_hw`/`vtdec`, `libgstlibav`, or `libgstopenh264`) and at least one AAC decoder
     (`libgstlibav`, `libgstfaad` or `libgstfdkaac`). Fail loudly if any is missing.
   - In the launcher, set `GST_REGISTRY_1_0` to a per-runtime-version file under the tool root, and set
     `XDG_CACHE_HOME` under the tool root.
   - Unset `GST_PLUGIN_PATH` and `GST_PLUGIN_PATH_1_0`, so a user's own GStreamer can't add plugins.
   - Do not set `GST_PLUGIN_SYSTEM_PATH_1_0` to anything but the runtime's own `lib/gstreamer-1.0`. The runtime's
     winegstreamer supplies that path itself when the variable is unset.
   - Run `testprogs/mf_smoke.c` once per runtime install, after the GPTK step, as a warm-up and self-test. It pays the
     Rosetta translation cost and builds the registry at setup instead of during the first game launch.
2. **Prove the picture, not just the decode:** before claiming "boot videos work", record the screen once with
   Screen Recording granted, or add a frame probe. Today's evidence is decode timing plus a visible window.
   Until then, say "videos decode; display not yet confirmed".
3. **Unity backend default:** D3DMetal, which is the measured path. Do not make DXMT or DXVK the default for Unity
   titles without a measurement. Both mishandle Unity's shared-texture video path (DXMT returns null handles, DXVK
   returns E_INVALIDARG), and DXMT's software-fallback hack is reported as not sufficient. Re-test if the runtime moves
   to a Wine 11.20+ base; 34d085e3e0 only changes Wine's own d3d11/dxgi (wined3d).
4. **Reversible per-game fallback, bottle copy only:** for a Unity title whose `<Game>_Data/StreamingAssets/bootup/`
   holds videos, offer "disable boot videos".
   - Move every file in that folder to a tool-owned folder outside `StreamingAssets`, e.g.
     `<bottle>/gameport/disabled/<game-id>/bootup/`. Do not rename in place; PCGW says renamed files still play.
   - Write a manifest of relative paths and sha256 hashes, and give it a matching "restore" that checks the hashes.
   - For this demo the folder holds exactly the two `.mp4` files.
   - Trigger it only when the user reports a black screen with a cursor, or when GStreamer logs show no
     `autoplug_select_cb: Using` lines or a bus error. A Player.log that ends at the Enlighten line is not a trigger.
5. **Diagnostics:**
   - Launch with `-logFile` pointing into the tool's log directory, which works for this 2018.4 player.
   - Capture `GST_DEBUG=WINE:4` (or `2`) with `GST_DEBUG_FILE` inside the tool root. The `autoplug_select_cb: Using "…"`
     lines name the demuxer and decoders actually used.
   - On wined3d or DXMT, also look for `GetSharedHandle` lines: `WINEDEBUG=fixme+dxgi`, and Player.log's "Got null
     handle".
   - To find the default Player.log and Crashes folder, use LocalLow `<Company>/<Product>`. This game shows `Mimimi/Desperados III`.
6. **Do not offer `winetricks mf` or mf-install.** Both depend on Microsoft Windows 7 binaries: the winetricks verb
   pulls about 1.5 GB of SP1 packages, and the mf-install fork commits Microsoft DLLs with no license. Native mfplat
   also did not help this game in 2020 (bug 49287, comment 2). The project must never bundle, mirror or script-fetch
   these files.
7. **Keep `DisableGstByteStreamHandler` unset.** Expose it only as a diagnostic toggle: it changes demuxing only,
   decoding stays in GStreamer, and Wine 10.0 calls it experimental.
8. **Unity flags:** `-force-d3d11` is documented and harmless for 2018.4 D3D11 titles. Do not pass `-force-d3d12`, and
   never disable `d3d12.dll` for Unity titles. For a first launch use windowed mode
   (`-screen-fullscreen 0 -screen-width W -screen-height H`), as spike B did.
9. **Steamworks files in GOG builds:** never delete `steam_api64.dll` or `CSteamworks.dll`; the template quits when the
   DLL is missing. Keep Steam out of GOG bottles by default: this build reached its window without Steam, and
   `RestartAppIfNecessary` behaviour without Steam is undocumented.
10. **CrossOver as an optional backend:** its GStreamer (1.24.4) has no gst-libav, so H.264 and AAC depend on Apple's
   `vtdec` and `atdec`. Treat Unity video on CrossOver as "to be measured", not as equivalent to the default runtime.
11. **Gcenx/WineHQ builds, if ever used:** from 11.20 on they carry their own GStreamer.framework, so they need no
   separate install. The Homebrew casks are disabled, so don't depend on them.

## Open questions

- Do the boot videos actually render on screen under D3DMetal (not just decode)? This needs Screen Recording or a frame
  probe. Which path does Unity 2018.4 take on D3DMetal: hardware shared textures or the software fallback? Does
  D3DMetal's d3d11/dxgi accept `D3D11_CREATE_DEVICE_VIDEO_SUPPORT` and implement `GetSharedHandle`/`OpenSharedResource`?
  D3DMetal is closed source, so answering this needs a probe exe; this pass did not inspect Apple's binaries.
- Do the demo's in-game tutorial videos (probably VideoClips inside `resources.resource`; inference) also play? The
  boot-video fallback does not cover them.
- What do individual ProtonDB reports for 610370 say? They were not read, because the data endpoint is deliberately
  obfuscated and rate-limited.
- Does this build call `SteamAPI_RestartAppIfNecessary`, and with which App ID? The observable result is that it did
  not redirect when no Steam client was present.
- What do the Windows 7 SP1 (KB976932) license terms allow outside a licensed Windows 7 install? No primary source was
  found.
- Does CrossOver 26.3 play this game's videos through `vtdec` plus `atdec`? Not measured.
- Is UnityCrashHandler64.exe started on a crash under Wine, and what does it do then? It was not running during normal
  play (unity-48).
- A search summary of a Nexus Mods page says renaming or replacing the videos skips them, which conflicts with PCGW on
  renaming. Not checked first-hand. Moving the files, as recommended above, avoids the question.
