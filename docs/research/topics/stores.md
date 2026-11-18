# Stores: Windows store clients inside Wine on macOS (verified 2026-11-18)

Scope: the secondary, best-effort route of installing a store client (Steam first) into a bottle.
Independent re-check of the `stores` researcher's 40 claims, plus facts that researcher did not report.
Nothing was installed or run. I downloaded artifacts into new folders under `.spike/research/dl/vfy-stores-*`
(repo-relative paths) only to hash, list or `strings` them. Whole files were fetched only when small;
large Steam and CrossOver packages were read by HTTP range requests (central directory, then single
members, CRC-checked). The helper scripts lived outside the repo. Wine, osslsigncode and Steam were not run.

## Summary

No claim was refuted, and most were confirmed from primary sources. The Steam installer is the same
2024 NSIS 3.0 bootstrapper (2.10.91.91, sha256 `7d3654…a12bcb`) on every Valve CDN host. It is
Authenticode-signed by Valve Corp. Its leaf certificate expired 2024-10-09, but a legacy DigiCert
countersignature dated 2024-05-20 covers it. The signed PE digest matches a hash I recomputed, OpenSSL 4.1.0
verifies it only with `-attime`, and a 1-byte tamper fails. Today's client (manifest 2026-11-13) is
64-bit only with `ostype win10`. The old flags (`-noreactlogin`, `-cef-force-32bit`,
`-cef-in-process-gpu`) are absent from today's binaries. `-cef-disable-gpu`, `-cef-disable-gpu-compositing` and
`-no-cef-sandbox` are present. Four claims needed correction:
- 09: Valve's note gives 1 Jan 2026 as the end of 32-bit updates, but a win32 manifest built 2026-01-30 is still served.
- 11: Valve said only that the flag removal would ship "sometime in January 2023".
- 15: the July 2026 `-silent` fix does not prove that `-silent` hides the sign-in window on a fresh client.
- 17: GPU rendering needs a working D3D11 (DXVK). gamify also reached a rendered sign-in window
  with software rendering, and frankea's build file contradicts itself on DXMT.

New facts that change the design:
- CrossOver 26's own Steam CrossTie uses a `win10_64` template plus "Game Launcher Dependencies":
  Core Fonts, VC++ x64, d3dcompiler_47, Asian fonts and MSync. It passes no Steam flags.
- Steam's sign-in title is localized (`SignIn_Title`: "Sign in to Steam", "Bei Steam anmelden").
- The repo already has an EnumWindows helper, `testprogs/winlist.c`.
- osslsigncode fetches CRLs online by default and has a Homebrew bottle only for macOS 27.
- Zeroing `ActiveProcess\pid` while Steam runs breaks `SteamAPI_Init` for older `steam_api` DLLs (gamify).

## Facts

| ID | Fact (as verified) | Source | Checked 2026-11-18 via | Status |
|---|---|---|---|---|
| stores-01 | Steam's About page links `https://cdn.fastly.steamstatic.com/client/installer/SteamSetup.exe`. cdn.akamai, cdn.cloudflare and steamcdn-a.akamaihd.net, plus `http://media.steampowered.com` and cdn.steamstatic.com, serve the same object: 2,380,800 bytes, `ETag "664bcd75-245400"`, Last-Modified 20 May 2024. | https://store.steampowered.com/about/ ; the CDN URLs | curl of the About page (`about_install_steam_link` href); `curl -sSI` on 6 hosts; fastly, akamai and cloudflare downloads hashed identical | confirmed |
| stores-02 | SteamSetup.exe sha256 `7d3654531c32d941b8cae81c4137fc542172bfa9635f169cb392f245a0a12bcb`, the same hash winget `Valve.Steam` 2.10.91.91 and winetricks' `steam` verb pin. | winget-pkgs manifests/v/Valve/Steam/2.10.91.91; winetricks master (`WINETRICKS_VERSION=20260125-next`) | `shasum -a 256` of 3 downloads; raw manifest: `InstallerSha256: 7D3654…12BCB`; winetricks `w_download … 7d3654…` | confirmed |
| stores-03 | Authenticode signer: `CN=Valve Corp., O=Valve Corp., L=Bellevue, ST=Washington, C=US`, issued by `DigiCert Trusted G4 Code Signing RSA4096 SHA384 2021 CA1`. | the binary | Own PE parser extracted the WIN_CERTIFICATE (rev 0x200, type 2, 11,624 bytes); `openssl pkcs7 -print_certs` | confirmed |
| stores-04 | Leaf valid 2021-10-07 to 2024-10-09. It carries a legacy PKCS#9 countersignature (signer "DigiCert Timestamp 2023") with signingTime `240520215932Z`. The signed digest `8E745D8B…BB99` equals my recomputed Authenticode SHA-256. OpenSSL 4.1.0 returns "certificate has expired" now and "Verification successful" with `-attime 1716242372`; flipping 1 byte gives "digest failure". OpenSSL does not check the countersignature itself; `-attime` only sets the time. | the binary | `openssl asn1parse`, `openssl smime -verify -inform DER -binary -purpose any -CAfile /etc/ssl/cert.pem [-attime …]`, tamper copy | confirmed |
| stores-05 | osslsigncode is a Homebrew formula at 2.16 (GPL-3.0-or-later, dep openssl@4, build dep cmake, bottle only `arm64_golden_gate`). Upstream 2.16 was released 2026-11-13. `verify` defaults CAfile, HTTPS-CAfile and TSA-CAfile to `get_cafile()`; on this Mac that is `/etc/ssl/cert.pem`, which holds DigiCert Trusted Root G4 and Assured ID Root CA. It returns failure `if (!timeok \|\| !verok)`. Not run. | brew; gh api releases; osslsigncode.c @2.16 | `brew info --json=v2 osslsigncode`; source lines `get_cafile`, `verify_signature`; `ls` of the 5 candidate CA paths | confirmed |
| stores-06 | PE32 i386 NSIS installer: manifest "Nullsoft Install System v3.0", `requireAdministrator`, FileVersion 2.10.91.91. NSIS: "/S runs the installer or uninstaller silently." winget: `InstallerType: nullsoft`, `InstallModes: … silent`. winetricks: `SteamSetup.exe ${W_OPT_UNATTENDED:+ /S}`. | binary; nsis.sourceforge.io Docs/Chapter3; winget; winetricks | `file`, `strings`, UTF-16 version resource; page fetches | confirmed |
| stores-07 | gamify (2026-10-16): "`SteamSetup.exe /S` (exit 0, ~3 s) installs only the 7 MB bootstrapper" (Steam.exe, bin, public, uninstall.exe; no bin/cef). Lutris' `steam-windows-latest` script expects `return_code: 512`. | github.com/itzhakos/gamify docs/app.md; lutris.net/games/install/16008/view | raw fetch; Lutris page YAML | confirmed (secondary) |
| stores-08 | gamify: with `-noverifyfiles` the bootstrapper logs "Verification skipped", downloads nothing and shows "Steam - Fatal Error". Without it, the client downloads and restarts itself twice before steamwebhelper starts. Both strings are in today's win64 steam.exe. | gamify docs/app.md; `steam_win64.zip.42bca491…` | strings of steam.exe from my own download | confirmed |
| stores-09 | Valve 2025-12-19: "The Steam client is now 64-bit on Windows 11 and Windows 10 64-bit." 32-bit Windows would get updates "until January 1, 2026". The win64 manifest (version 1794536281 = 2026-11-13, `ostype win10`) lists `steam_win64.zip.42bca491…`; its SHA-1 matches the name. It holds a PE32+ x86-64 steam.exe ("updater built Nov 12 2026"). Correction: the win32 manifest is still served, version 1769731672 = 2026-01-30, with a `bins_win64_win32` package. | GetNewsForApp 593110; client-update.steamstatic.com/steam_client_win64 and _win32 | API JSON search; manifest parse; `shasum -a 1`; `file` | corrected |
| stores-10 | Valve 2024-11-05: "This version of the Steam client will no longer run on Windows 7 or Windows 8." Wine 11.19 `version_init()` defaults to `current_version = &VersionData[WIN10];` (10.0.19045). | GetNewsForApp 593110; gitlab.winehq.org wine-11.19 dlls/ntdll/version.c | API JSON; raw source | confirmed |
| stores-11 | Valve (8 Dec 2022): "we are ending support for the -noreactlogin and -no-browser command line options". The release was only "expect[ed] … sometime in January 2023"; I did not check when it actually shipped. `noreactlogin`, `no-browser`, `cef-in-process-gpu` and `cef-force-32bit` are absent from today's SteamUI.dll, chromehtml.dll, steamclient64.dll and steam.exe. winetricks still warns on Darwin: "Steam must be launched with -allosarches -cef-force-32bit -cef-in-process-gpu -cef-disable-sandbox". Of those, `-allosarches` and `-cef-disable-sandbox` still exist. | steamcommunity SteamClientBeta thread 3710433479207750727; bins_win64 (Nov 2026) | page fetch; ASCII and UTF-16 byte scan of members range-extracted from `bins_win64.zip.119a2159…` | corrected |
| stores-12 | chromehtml.dll help table: "Disable GPU usage in CEF (force software rendering/compositing)" `-cef-disable-gpu`; "Disable GPU accelerated compositing in browsers" `-cef-disable-gpu-compositing`. | bin/chromehtml.dll (bins_win64, 2026-11-13) | `strings` | confirmed |
| stores-13 | "disables sandboxing in CEF": `-no-cef-sandbox` and `-cef-disable-sandbox` are aliases. Also present: `-cef-disable-gpu-sandbox`. | chromehtml.dll | `strings` | confirmed |
| stores-14 | "enables Chromium remote debugging, defaulting to localhost:8080" `-cef-enable-debugging`; SteamUI.dll also names the file `.cef-enable-remote-debugging`. | chromehtml.dll; SteamUI.dll | `strings`, byte scan | confirmed |
| stores-15 | Valve 2026-07-27: "Fixed login dialog showing when Steam client is started with -silent." That the sign-in window stays hidden under `-silent` on a never-signed-in client is inference. The 2026-08-03 note fixed a similar case "when auto account login has already started". Probing without `-silent` is still the safe default. | GetNewsForApp 593110 | API JSON | corrected |
| stores-16 | Whisky issue #72: "WSALookupServiceBegin failed with: 8", "Steam spawns new steamwebhelper every ~10 seconds". v3.0.0: "Upgraded Wine from 7.7 to 11.0 (Gcenx stable build)", which fixed #72. Apple's formula is `version "1.1"` from `crossover-sources-22.1.1`, and "CrossOver 22 includes Wine 7.7". AppleGamingWiki (edited 23 Nov 2025) downgrades Steam via `web.archive.org/web/20240520if_/media.steampowered.com/client` plus `steam.cfg` `BootStrapperInhibitAll=enable`. | gh api issues/72 and comments; releases/v3.0.0; apple/homebrew-apple formula; CrossOver changelog; applegamingwiki.com | API, raw, page fetches | confirmed (root cause per the frankea/Whisky maintainer) |
| stores-17 | With GPU rendering, Steam's CEF needs a working D3D11. frankea: "without a d3d11 implementation steam paints nothing: wined3d goes through apple's opengl, frozen at 4.1". This matches the spike's wined3d `D3D11CreateDevice E_FAIL`. Correction: gamify drew a rendered "Sign in to Steam" window with software rendering, using a steamwebhelper shim that adds `--disable-gpu --single-process`. The same build file also says "dxvk and dxmt are what make steam's ui appear" (line 579). | frankea/winecx-gptk .github/workflows/build.yml; gamify src/webhelper-shim; spike-notes.md | raw fetch, line reads | corrected |
| stores-18 | frankea: "dxmt refuses the cross-process swapchains steam's post-2026-08 webhelper creates, so the login window never maps" (twice in build.yml). Whisky's resolver agrees: "Chromium cannot draw on D3DMetal or DXMT". The older line 579 comment says otherwise. Not tested here. | build.yml; Whisky WineDLLOverrideRegistry.swift | raw fetch | confirmed (maintainer statement) |
| stores-19 | Whisky: Chromium "probes for an NVIDIA GPU on startup: answering makes it load D3DMetal and take the helper down". It disables `nvapi64`, `nvapi` and `nvngx` for helper executables only, not steam.exe. `d3d12` is turned off by the DXVK preset only when the GPTK payload is deployed. Today's steamwebhelper.exe names `nvapi64.dll` and calls `NvAPI_DRS_SaveSettings`. | Whisky WineDLLOverrideRegistry.swift, DLLOverride.swift, LauncherScopingTests.swift; bins_webhelpers_win64 | raw fetch; `strings` of steamwebhelper.exe | confirmed |
| stores-20 | Whisky: "Steam draws its client in `steamwebhelper.exe`, so an override on `steam.exe` alone leaves the window blank". Helpers: steamwebhelper.exe, steamservice.exe, gameoverlayui64.exe, GameOverlayUI.exe, plus steam.exe's own entry. The DXVK set is `dxgi`, `d3d9`, `d3d10core`, `d3d11` = `n,b`. Games are deliberately left out. | LauncherPresets.swift; LauncherScopingTests.swift `expectDXVK` | raw fetch | confirmed |
| stores-21 | Wine 11.19 load order: "1. The WINEDLLOVERRIDES environment variable 2. The per-application DllOverrides key". The key is `HKCU\Software\Wine\AppDefaults\app.exe\DllOverrides`, by basename. Inference: an env override set when starting steam.exe is inherited by its children and games. | wine-11.19 dlls/ntdll/unix/loadorder.c | raw source | confirmed |
| stores-22 | frankea/Whisky v4.8.3 (2026-11-15): "**No payload:** Steam installed, signed in and used. The Store, menus, popups and resizing render." With GPTK 4.0b3, "A Steam game … ran on D3DMetal". On v4.6.4-beta.1 the Store and popups "stayed black unless D3DMetal was deployed". The fix is "The hosted-layer geometry fix in winecx" (README: "win32 state mirroring for hosted layers"). | gh api frankea/Whisky releases; winecx-gptk README.md | API, raw | confirmed |
| stores-23 | 4.8.3: "every P2P or relay connection attempt asserted "No control data returned even though we asked for TOS?"", and each one wrote a minidump. Fixed in v4.8.4-beta.1, which notes "Not yet tested on this artifact: Steam's own networking". The assert string is in today's 64-bit steamclient64.dll. | release v4.8.4-beta.1; steamclient64.dll | API; byte scan | confirmed |
| stores-24 | CrossOver 26.3.0, "CrossOver - July 21, 2026" (cask 26.3.0). "CrossOver 26 includes Wine 11.0", "Update to D3DMetal 3.0". KB: the Steam icon "triggers an installer script that tells CrossOver what bottle type, dependencies, and file download locations to use", then Steam self-updates and the user signs in by password or QR code. | codeweavers.com/crossover/changelog; brew cask; codeweavers.helpjuice.com installing-steam-in-crossover | page fetches; `brew info --json=v2 --cask crossover` | confirmed |
| stores-25 | CX 26.3 ntdll patches CEF/Qt for specific launchers: `CW HACK 21548` ("Qt5WebEngineCore.dll 5.15.2.0 used by the EA Launcher"), 19252 and 25737 (32-bit libcef for Ubisoft Connect), 18582 and 22584 (Rockstar). kernelbase writes `vk_swiftshader_icd.json` for Ubisoft (19252). Neither file, nor the whole CX 26.3 Wine tree, contains "steamwebhelper". | dappermint/winecx @crossover-26.3.0 loader.c, process.c; crossover-sources-26.3.0 | raw fetch; grep of every `sources/wine/` file streamed from the tarball (0 hits). Its size matches the vendor's 149,054,023 bytes | confirmed |
| stores-26 | Heroic downloads Epic, GOG and Amazon titles with Legendary, gogdl and Nile, and runs them via CrossOver (`--bottle`, `CX_BOTTLE`), a GPTK `toolkit` wine type or Wineskin. Its Aurelia Steam integration (commit "Add Steam Integration with Aurelia Backend (#6045)", 2026-11-14) is off on macOS: `STEAM_UNSUPPORTED = 'Steam is not supported on macOS'`, "No Aurelia binaries for macOS". Latest release v2.22.4 (2026-10-15). | Heroic README, steam/utils.ts, launcher.ts; gh api | raw; gh code search; API | confirmed |
| stores-27 | Whisky 3.10.2 (2026-11-16): install is "Bottle → Run → Select SteamSetup.exe" in a Windows 10 bottle. It keeps `steam.exe -silent` running, hands `-applaunch` to it, reads `ps -Ao comm=`, and runs `tasklist.exe /FO CSV` only when a `wineserver -k0` probe says the server is up. | Whisky docs/SteamCompatibility.md, SteamClientDriver.swift, Wine+ProcessManagement.swift | raw fetch | confirmed |
| stores-28 | Whisky's Steam env vars `STEAM_DISABLE_CEF_SANDBOX`, `CEF_DISABLE_SANDBOX` and `STEAM_RUNTIME` appear (ASCII or UTF-16) in none of steam.exe, SteamUI.dll, chromehtml.dll, steamclient64.dll or steamwebhelper.exe. libcef.dll was not scanned. "Probably no-ops" is inference. | LauncherPresets.swift; Steam binaries | byte scan | confirmed (inference labelled) |
| stores-29 | Wine 11.19 tasklist filters only IMAGENAME, PID, SESSION, SESSIONNAME and MEMUSAGE. Others hit `WINE_WARN("Ignoring filter %s.\n")` and are skipped, so a WINDOWTITLE filter lists every process. There is no `/v` and no title column. | wine-11.19 programs/tasklist/tasklist.c | raw source | confirmed |
| stores-30 | `winedbg --command "info wnd"` needs no debuggee: the command file ends with `"\nquit\n"`. It prints handle, class (17 chars), style hex, wndproc, **thread id** and `%.14s` title; `info * wnd <hwnd>` prints full text and rects. Read from source, not run. | wine-11.19 programs/winedbg/info.c, winedbg.c, dbg.y | raw source | confirmed |
| stores-31 | Before sign-in a top-level window titled "Sign in to Steam" appears (gamify; Linux report #10435). Madeira measured `style=86ca0000 vis=0` versus `96ca0000 vis=1` while Steam's log reported `BrowserReady`. Madeira runs on iOS (FEX + Wine + DXMT), where the cause was its own ShowWindow hook. Still, check visibility, not just existence. | willfaust/Madeira Winios.m; gamify; steam-for-linux#10435 | raw; gh api | confirmed |
| stores-32 | steamwebhelper.exe logs "Startup - webhelper launched pid: %d commandline: %s", and chromehtml.dll passes `-startcount=%d`. #72 shows `-startcount` rising every ~10 s in a crash loop. chromehtml.dll has "webhelper crashing too often, stopping restart". gamify: connection_log.txt has CRLF line endings and is rotated on start; states seen were Connecting, Connected, Logging On, Logged On, Logging Off and Logged Off. | webhelper and chromehtml strings; #72; gamify docs/app.md | strings; API; raw | confirmed |
| stores-33 | gamify: a stale `HKCU\Software\Valve\Steam\ActiveProcess\pid` makes Steam quit after ~5 s; stale htmlcache `Singleton*`/`*.lock` files leave no window. `steam.exe -shutdown` plus `wineserver -w` end Steam in about 6 s. SteamUI.dll contains `ActiveProcess`, `htmlcache` and `-shutdown`. | gamify cli/Sources/CrossCore/Steam.swift, docs/app.md | raw; byte scan | confirmed (secondary) |
| stores-34 | Wine's `set_process_name()` ("Change the process name in the ps output.") calls `setprogname` and rewrites argv. Whisky reads Windows image names from `ps -Ao comm=`. ps is host-wide; gamify scopes processes by cwd inside the prefix (libproc). | wine-11.19 dlls/ntdll/unix/env.c; Whisky SteamClientDriver.swift; gamify | raw | confirmed |
| stores-35 | GOG Galaxy: CrossOver 25.0.0 "Support for GOG Galaxy and Epic Games Store."; 26.3.0 "Fix for GOG Galaxy client not loading after update." On gamify's CrossOver-25.1/Wine 10.0 runtime its window "stays blank". Today's installer is `setup_galaxy_2.1.13.83.exe`. | changelog; gamify; remote-config.gog.com webinstaller | page, raw, JSON | confirmed |
| stores-36 | Epic: supported since CX 25.0.0; 26.3.0 "Fix for Epic Games Launcher downloads not working on Mac after update." The URL returns 303 to `EpicInstaller-20.3.3.msi`. gamify used `msiexec /i … /passive /norestart` and reached "Sign in to Epic Games", saying its CEF "renders through D3DMetal". Whisky says D3DMetal or DXMT "leaves the launcher's Chromium window blank". CX 26.3 also moves EpicGamesLauncher.exe to the default winstation (CW Hack 24938). | changelog; curl; gamify; Whisky LauncherTroubleshooting.md; CX process.c | as listed | confirmed |
| stores-37 | EA app: CX 23.0.0 "Support for EA App.", 25.0.1 "Fix for latest EA App update.", 25.1.0 "Fix for EA app issue." Whisky: "GPU spoofing REQUIRED for EA App" (black screen). `EAappInstaller.exe` is 2,141,208 bytes, Last-Modified 13 Nov 2026. | changelog; Whisky docs, LauncherFixes.swift; curl -sSI | as listed | confirmed |
| stores-38 | Battle.net: CX 26.1.0 "Fix for Battle.net not installing for some users." The URL returns 302 to `…/installer/win/1.0.69/Battle.net-Setup.exe`. gamify: login "shows only its spinner" (32-bit CEF, so no D3DMetal). Whisky sets GPU spoofing and bottle-wide DXVK. | changelog; curl; gamify; LauncherFixes.swift | as listed | confirmed |
| stores-39 | Ubisoft Connect: CX 24.0.4 "Fix for latest Ubisoft Connect update.", 25.1.0 "Fix for Ubisoft issue.", plus the CEF hacks in stores-25. winetricks: "# NSIS installer", `/S`, and no checksum ("Changes too frequently"). The installer is 259,083,384 bytes, Last-Modified 10 Sep 2025. Whisky uses DXVK with async. | changelog; winetricks; curl; LauncherFixes.swift | as listed | confirmed |
| stores-40 | Today's 64-bit steam.exe is signed by CN=Valve Corp. with a different certificate (valid 2024-10-12 to 2027-10-08), and verifies at the current time. Pin subject plus chain, not the leaf hash. | steam.exe from steam_win64.zip.42bca491… | own PE parser, `openssl x509`, `smime -verify`; digest `548C4994…0504` matches recomputed | confirmed |
| stores-41 | winetricks `steam`: `w_download http://media.steampowered.com/…` plus sha256. It disables `gameoverlayrenderer` (bug 22053) and, on Wine ≥ 7.0, `libglesv2` for steamwebhelper.exe ("to make Store and Library function correctly"). On Darwin it adds `nocrashdialog`; it always adds `corefonts`. | winetricks master `load_steam()` | raw | confirmed |
| stores-42 | Lutris `steam-windows-latest`: win64 prefix, `winetricks win10 corefonts`, `/S` with `return_code: 512`, and launches `steam.exe` with `args: -cef-disable-gpu-compositing`. | lutris.net/games/install/16008/view | page fetch | confirmed (secondary) |
| stores-43 | CrossOver 26.3's own Steam CrossTie (cxversion 26, appid c4.206): `bottletemplate win10_64`. It depends on c4.21822 "Game Launcher Dependencies" = Core Fonts, VC++ Redistributable (latest) x64, d3dcompiler_47 x64 "(no DLL overrides)", Asian Fonts and Enable MSync. Env `WINE_WAIT_CHILD_PIPE_IGNORE=steam.exe`. No Steam flags or DLL overrides. 2025 notes removed `GPUAccelWebViews = 0` and steamwebhelper LargeAddressAware. The download redirects (302) to `http://media.steampowered.com/client/installer/SteamSetup.exe`. | crossover-26.3.0.zip `share/crossover/data/crossover.tie` | range-extracted member (CRC ok) into a new dir; XML read; `curl -sSIL` of the redirect | confirmed |
| stores-44 | The sign-in title comes from Steam's localization: `steamui_english-json.js` `"SignIn_Title":"Sign in to Steam"`, `steamui_german-json.js` `"Bei Steam anmelden"`. Whisky: the login page loads under German and Japanese locales. A title check must be language-aware; the installed client's own files provide the strings. | steamui_websrc_all.zip.6b12af23… ; Whisky SteamCompatibility.md | range-extracted members | confirmed |
| stores-45 | The repo already has `testprogs/winlist.c` (gp-winlist), an EnumWindows tool printing pid, visible, rect, class, UTF-8 title and image path. spike-notes record it finding the game window. | testprogs/winlist.c; docs/research/spike-notes.md | read | confirmed |
| stores-46 | osslsigncode 2.16 `verify` fetches the signer's CRL distribution point online by default and fails with "Use the "-CRLfile" option…" if it cannot get a CRL. `-ignore-crl` turns this off. Legacy PKCS#9 countersignatures are handled (`cms_get_timestamp`). | osslsigncode.c @2.16 | raw source | confirmed |
| stores-47 | osslsigncode's only Homebrew bottle is `arm64_golden_gate`; `brew ruby` reports this Mac as `golden_gate`/`arm64_golden_gate` (macOS 27). Inference: macOS 15 and 26 users would build from source. Upstream publishes `osslsigncode-2.16-macos-arm64.zip` (macOS 14+, `sha256:7dc68d1d…7a52`, SHA256SUMS + .asc). | brew; gh api releases/tags/macos-arm64-2.16 | commands | confirmed |
| stores-48 | gamify: zeroing `ActiveProcess\pid` while Steam runs made old `steam_api` DLLs fail `SteamAPI_Init` for the rest of the session. gamify now resets it only when no steam.exe runs in the bottle. Also, `steam.exe -shutdown` with no client running "starts the bootstrapper, which verifies the whole install … for 3-4 minutes". | gamify docs/app.md | raw | confirmed (secondary) |
| stores-49 | chromehtml.dll also offers `-cef-use-vulkan` ("Use vulkan ANGLE backend"), `-cef-disable-gpu-sandbox`, `-cef-disable-occlusion` and `-cef-disable-site-isolation`. steamwebhelper logs "Disabling GPU acceleration due to --disable-gpu-compositing". SteamUI.dll still names `GPUAccelWebViews`. Effect under Wine untested. | chromehtml.dll, steamwebhelper.exe, SteamUI.dll | strings | confirmed (effects unverified) |
| stores-50 | The first start pulls more than the win64 manifest's ~362 MB of zips for one region (my sum; the researcher said ~367 MB). gamify saw it install "the win32 then win64 client (~1.7 GB), restarting itself twice". | manifests; gamify | parse; raw | confirmed (size secondary) |
| stores-51 | AppleGamingWiki's "Use macOS Steam login" copies `config`, `registry.vdf` and `userdata` from the Mac Steam folder into the bottle, which carries login state. | applegamingwiki.com Game_Porting_Toolkit | page fetch | confirmed |
| stores-52 | CX 26.3 winemac.drv whitelists AppUserModelID `Valve.Steam.Client` for external quit requests (CW Hack 22310). | crossover-sources-26.3.0 dlls/winemac.drv/cocoa_app.m | grep | confirmed |

## Recommendations

1. **Runtime gate.** Offer the Steam route only on a Wine 11+ CrossOver-patched runtime: winecx-gptk ≥ 4.8.3
   (or a later verified build), or the optional CrossOver 26.x backend. On Wine 7.7-based GPTK builds, stop with
   a clear message. Do not downgrade Steam through the Wayback Machine or block updates with `steam.cfg` (stores-16).
2. **Bottle.** Use one dedicated 64-bit bottle per store, on Wine's default Windows 10 (never win7/8). Install
   Core Fonts by default: CrossOver 26's tie, winetricks and Lutris all do (stores-41/42/43). VC++ x64 and
   d3dcompiler_47 are optional until a spike shows they are needed.
3. **Installer.** Fetch the About-page fastly URL, with akamai and cloudflare as fallbacks. Accept only an
   allowlisted sha256 (seed `7d3654…a12bcb`).
   - Optional signature check: `osslsigncode verify -in SteamSetup.exe`. Require "Timestamp Server Signature
     verification: ok", "Signature verification: ok" and a signer subject containing `CN=Valve Corp.`.
   - Choose a CRL policy explicitly: online (the default; fails offline) or `-ignore-crl` (stores-46).
   - Homebrew needs a source build below macOS 27; the upstream macOS zip is an alternative (stores-47).
   - The `openssl smime -attime` method is a fallback only, because it skips the countersignature.
   - Never pin a leaf certificate; Valve rotates them (stores-40).
4. **Install.** Run `wine SteamSetup.exe /S` with a timeout. Judge success by
   `drive_c/Program Files (x86)/Steam/steam.exe` and `uninstall.exe`, not by the exit code (0 vs 512, stores-07).
5. **Graphics scoping.** Write AppDefaults DllOverrides for steam.exe, steamwebhelper.exe, steamservice.exe,
   gameoverlayui64.exe and GameOverlayUI.exe, mirroring Whisky:
   - DXVK set: `dxgi`, `d3d9`, `d3d10core`, `d3d11` = `n,b`.
   - Disable `nvapi`, `nvapi64` and `nvngx` for the helpers. Inference: also for steam.exe, whose DLLs name
     nvapi64; games do not inherit AppDefaults.
   - Disable `d3d12` only when the D3DMetal payload is deployed (stores-19/20).
   - Never set a global `WINEDLLOVERRIDES` (stores-21).
   - Prove which d3d11 a game actually loads with loaded-image evidence, as in the spike.
6. **First run.** Start plain `steam.exe`, with no `-silent` and no `-noverifyfiles`. Allow up to 30 min, as
   gamify does. Bootstrap is done when `bin/cef/cef.win64/steamwebhelper.exe` exists and `logs/webhelper.txt`
   has a new "Startup - webhelper launched" line.
7. **Start hygiene.** Only when no steam.exe runs in this bottle: zero `ActiveProcess\pid` and delete htmlcache
   `Singleton*`/`*.lock`. Never zero the pid while Steam runs (stores-48); the example game ships
   `steam_api64.dll`. Expect one self-quit after an unclean exit and retry once.
8. **Sign-in probe, no credentials.** Reuse gp-winlist (stores-45). Pass when, within the deadline and steady for
   30 s or more, all of these hold:
   - steam.exe and at least one steamwebhelper.exe for this bottle are running (ps, scoped by cwd in the prefix);
   - no new `webhelper launched` lines appear and nothing logs "crashing too often";
   - a visible, non-empty-rect window's title is one of the `SignIn_Title` values read from the installed
     client's `steamui/localization/steamui_*-json.js` (stores-44).

   Keep `winedbg --command "info wnd"` as a fallback (14-char titles, thread ids). Never use
   `tasklist /fi WINDOWTITLE`.
9. **Blank or black window: retry ladder.** Try `-cef-disable-gpu-compositing` (Lutris' default), then
   `-cef-disable-gpu`, then `-no-cef-sandbox`, and record which one worked.
   - Do not use the gone flags (`-noreactlogin`, `-cef-force-32bit`, `-cef-in-process-gpu`) or Whisky's env vars.
   - Do not replace steamwebhelper.exe with a shim: that modifies Steam's files and forces `-noverifyfiles`
     (judgment).
10. **Diagnostics off by default.** Keep `-cef-enable-debugging` and `.cef-enable-remote-debugging` off
    (localhost:8080 DevTools).
11. **Stop.** Run `steam.exe -shutdown` only if steam.exe is running; with no client it starts a 3–4 min verify
    (stores-48). Then run `wineserver -w` with a timeout, then `wineserver -k`.
12. **Credentials.** Never copy macOS Steam's `config`, `registry.vdf` or `userdata` into a bottle (stores-51).
13. **Other stores.** Keep them off the default path.
    - GOG offline installers fit the local-path flow; Heroic is the external option for Epic, GOG and Amazon.
    - Mark Galaxy, Epic, EA app, Battle.net and Ubisoft Connect experimental, with the CrossOver backend
      recommended. Epic (`msiexec /i … /passive`, DXVK per executable) is the likeliest to reach sign-in.
14. **Re-run the probe** on every runtime bump and Steam client update.

## Open questions

- Under winecx-gptk 4.8.3, which process owns the sign-in window, steamwebhelper.exe or steam.exe, and what is
  its class? Is its title in Steam's install-time language, so that `-language english` would change it?
- With the GPTK payload deployed, does DXVK's x64 d3d11 work beside D3DMetal's builtin dxgi in steamwebhelper?
  Whisky sets `dxgi=n,b`, but the macOS DXVK repack has no x64 dxgi. Does Steam's UI render with the payload?
  The v4.8.3 notes state a game ran on D3DMetal, not the UI.
- Do `-cef-disable-gpu` or `-cef-disable-gpu-compositing` alone render Steam without DXVK on 4.8.3? gamify also
  needed `--single-process`. Does `-cef-use-vulkan` work over MoltenVK? Does `GPUAccelWebViews=0` act as a
  software switch?
- Does `-silent` hide the sign-in window on a never-signed-in client?
- Does `osslsigncode verify` pass on SteamSetup.exe on macOS 27, both online (CRL fetch) and with `-ignore-crl`?
- Are Core Fonts and VC++ actually needed for the Store and Library on 4.8.3?
- Does connection_log.txt reach "Connected" before sign-in, giving a network signal without credentials?
- frankea's v4.8.4-beta.1 says "Steam is 32-bit", but today's client is 64-bit. Which Steam process, if any,
  still uses 32-bit sockets?
- Where should DXVK DLLs live so that Steam updates never remove them and games keep D3DMetal? Check against
  Whisky's layout.
- Without Screen Recording permission, are pixels or CGWindowList titles available? The spike's `screencapture`
  failed.
