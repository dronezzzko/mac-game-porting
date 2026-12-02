# Known failure signatures, in plain words

`game diagnose` matches the last launch's logs against gameport's signature data and names what it matched in
`matched`, with at most one `proposed_change`. Use this page to explain a match in plain words. The result's own
description and proposal always win over this page; the ids here follow the design and may differ.

| What the logs show | What it means | The one next change |
|---|---|---|
| "Bad CPU type in executable" (`rosetta-missing`) | Rosetta 2 is gone, for example after a macOS upgrade. | The user runs `./setup` in Terminal (code 12). |
| "Server is running with WINEMSYNC but this process is not", or "Failed bootstrap_look_up" (`msync-mismatch`) | Wine processes in one bottle used different sync settings: a gameport bug. | Stop the game, launch again, and report the bug with the log. |
| "Failed to dlopen D3DMetal" (`gptk-dlopen`) | The engine's links to D3DMetal are copies instead of symbolic links. | `gptk verify --repair` assembles the engine again. |
| `c0000142` on the D3DMetal DLLs (`dll-init-failed`) | The Wine runtime lacks what Apple's DLLs need. | Use a pinned, GPTK-capable runtime (gameport-update). |
| "calling personality routine in system library not supported yet" (`unwind-unsupported`) | A Wine build without CrossOver's unwinding support. | Use a pinned, GPTK-capable runtime. |
| "Failed to get drawable for HWND" (`d3dm-no-drawable`) | D3DMetal got no window surface to draw into. | Windowed launch arguments from the engine data. Never set `D3DM_NO_WINDOW`. |
| `[D3DMetal:FATAL` in the game's output or the system log (`d3dmetal-fatal`) | D3DMetal hit a fatal error. | `d3dmetal.metal4=off` (Metal 3) first, then the dxvk backend. |
| `D3D11CreateDevice` failing on Wine's built-in wined3d (`wined3d-no-d3d11`) | macOS's OpenGL 4.1 cannot do Direct3D 11. | The d3dmetal backend, or dxvk. |
| "Library X (which is needed by Y) not found" (`missing-dll`) | A Windows runtime library is missing. | `game deps <id> add <verb>` for the mapped verb, for example vcrun2022 for `VCRUNTIME140`. |
| "mscoree.dll not found, IL-only binary" (`clr-no-mono`) | A .NET Framework program, and Wine's own .NET (wine-mono) did not load. | `runtime verify --deep`, since wine-mono ships with the runtime. |
| `c06d007e` (`delayload-disabled`) | A DLL the game loads late was turned off, for example d3d12 for a Unity player. | Remove that override. |
| `+loaddll` shows a game-folder d3d11 or dxgi loaded "native" while the backend is d3dmetal (`proxy-dll-native`) | A proxy DLL in the game folder (DXVK, ReShade) takes over from D3DMetal. | `dll_overrides.<dll>=b` (builtin) for that DLL. |
| The window is up on the d3dmetal backend, but vmmap shows no D3DMetal in the game's processes (`d3dmetal-not-loaded`) | D3DMetal did not load, so the test launch ended with 84. | `gptk verify --repair` assembles the engine again; next, the engine without GPTK (DXVK or vkd3d), which `game undo` moves back. |
| The window is up and the media DLLs loaded, but no decoder was chosen or GStreamer reported an error (`video-decode-missing`) | The video pipeline failed: often a black screen with a cursor during the intro videos. | First `selftest media`; then the d3dmetal backend if the game is on dxvk or dxmt; then the engine's reversible boot-video fix, which moves the intro videos aside inside the bottle's copy. |
| Wine's media source reports `mfsource_CreatePresentationDescriptor` as unimplemented | Media Foundation took the incomplete path. | Confirm the GStreamer path (`selftest media`), then the boot-video fix. |
| "Got null handle from IDXGIResource::GetSharedHandle" (`unity-null-shared-handle`) | Shared-texture video is not supported on this backend. | The d3dmetal backend. |
| A Metal debug-layer assertion (`metal-validation-assert`) | Metal validation is on, in its default assert mode. | `debug.metal_validation` off, or its non-fatal mode (`MTL_DEBUG_LAYER_ERROR_MODE=nslog`). |
| "Microphone/audio capture permission was denied." (`mic-denied`) | macOS denied the microphone. | The user allows it in System Settings > Privacy & Security > Microphone. |
| Wine stopped at start, quarantine on runtime files (`gatekeeper-block`) | A runtime file is quarantined. | `runtime verify --repair`: it checks the files, then clears quarantine on verified files only. |
| An early exit with a Steam API DLL and no GOG info file, or a `SteamAPI_Init` failure (`steam-required`) | The game wants the Steam client running. | The best-effort Steam route; gameport cannot start this copy through Steam yet. |
| Easy Anti-Cheat or BattlEye files plus an early exit (`anti-cheat-exit`) | The anti-cheat refuses to run. | Stop and say so. No way around it is offered. |
| The process is alive at 60 s with no visible window (`no-window`) | The window is hidden or stuck. | Windowed launch arguments, then `display.capture_fullscreen`. |
| Over 60 s to the first window right after an engine install, with no error (`first-run-translation`) | Rosetta is translating the media libraries on first use. | None: launch once more and wait. |
| "webhelper crashing too often, stopping restart" (`steam-webhelper-loop`) | Steam's built-in browser keeps crashing. | The next step of the Steam route's retry ladder. |
| "No control data returned even though we asked for TOS?" (`steam-tos-assert`) | A known networking bug in the 4.8.3 runtime. | None: stop and say so; a newer runtime build fixes it, and gameport does not pin one yet. |

Not a failure: a Unity player's log that ends at "Setting up N worker threads for Enlighten" is normal and never
a signature on its own.
