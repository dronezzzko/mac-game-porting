# The settings gameport documents, in plain words

`game settings <id>` lists every setting, with each one's current value, default, allowed values, status and
`available`. A setting or value that cannot take effect in this bottle is listed too, with `available` false and
its `reasons`: for example a D3DMetal setting whose variable the imported D3DMetal build lacks, or any D3DMetal
setting on an engine without GPTK. A key with `values` gives `available` and `reasons` for each value, and is
itself `available` when one of its values other than the default is; any other key carries its own `reasons`,
except the `dll_overrides.<dll>` row, the template for any one DLL, which has `available` but no `reasons`: it
is false only while the game's main program is not recorded. Offer only keys and values whose `available` is
true, with their exact spelling, and explain the `reasons` of the others in plain words: `game set` refuses them
with 2 and records nothing. `game set <id> 'KEY=VALUE'` changes one setting per call and records the value
before and after; `game undo <id>` reverts the last change; `game unset <id> <key>` returns one setting to its
default. Commands here are short forms: run each as the skill's CLI path with `--json --non-interactive`.

Scopes: **launch** settings reach the game's process only, never Steam or launcher helpers; **exe** settings are
registry values for the game's program; **bottle** settings apply to the whole bottle.

## Performance and display

| Key | What it does | Values | Default | Scope | Status and mapping |
|---|---|---|---|---|---|
| `hud.enabled` | Apple's Metal HUD over the game: frame rate and frame time, plus GPTK counters, the MetalFX state and frame interpolation. The way to measure any other change. | on, off | off | launch | `MTL_HUD_ENABLED=1` |
| `hud.elements`, `hud.scale`, `hud.opacity`, `hud.alignment` | What the HUD shows, its size, its opacity and its position. | as listed | unset | launch | `MTL_HUD_ELEMENTS`, `MTL_HUD_SCALE`, `MTL_HUD_OPACITY`, `MTL_HUD_ALIGNMENT` |
| `hud.log` | Writes the HUD's statistics once per second as `metal-HUD:` log lines; needs the HUD. | on, off | off | launch | `MTL_HUD_LOG_ENABLED=1`; where the lines go is not yet measured, so the user reads the HUD instead |
| `d3dmetal.max_fps` | Caps the frame rate. | a whole number | unset | launch | `D3DM_MAX_FPS`; that it takes a whole number is an inference |
| `d3dmetal.metalfx` | MetalFX upscaling for games that offer DLSS: the user then picks DLSS in the game's own settings. | on, off | off | launch and bottle | macOS 26 or later. `D3DM_ENABLE_METALFX=1` plus Apple's documented, reversible copy of `nvngx.dll` and `nvapi64.dll` into the bottle. Not yet measured here |
| `d3dmetal.raytracing` | DirectX ray tracing (DXR). | on, off, default | default: on for M3 and later | launch | `D3DM_SUPPORT_DXR` |
| `d3dmetal.metal4` | Off makes D3DMetal use Metal 3 instead of Metal 4: a fallback when a game misbehaves, not a speed-up. | on, off | Metal 4 on macOS 27 | launch | `D3DM_MTL4=0` when off |
| `d3dmetal.frame_generation` | Frame generation, only for games that ship DLSS frame generation. | on, off | off | launch | **experimental and unconfirmed**; needs `--experimental`; read the next section first |
| `cpu.advertise_avx` | Tells games the CPU has AVX, for games that refuse to start without it. Rosetta publishes only the CPU flag and does not run AVX-512. | on, off | unset | launch | `ROSETTA_ADVERTISE_AVX=1`; off means unset, never 0. Its effect on macOS 27.3 is not yet measured |
| `sync` | Wine's msync synchronisation for the whole bottle, the mode CrossOver and Whisky use. | msync, none | none | bottle | `WINEMSYNC=1` on every Wine process of the bottle; gameport stops the bottle's Wine processes before the change |
| `windows.version` | The Windows version the game sees. | win11, win10, win81, win8, win7, vista, winxp | inherit (win10) | exe | — |
| `display.high_resolution` | High-resolution (Retina) mode: no pixel doubling, 192 DPI reported. | on, off | off | bottle | the whole bottle, by Wine's design |
| `display.capture_fullscreen` | Captures all displays while the game is fullscreen. | on, off | off | exe | — |
| `input.option_as_alt`, `input.command_as_ctrl` | The Option key as Alt, the Command key as Ctrl. | on, off | off | exe | — |
| `dll_overrides.<dll>` | Load order of one DLL for the game's program: `n` (the game's own), `b` (Wine's), `n,b`, `b,n`, or empty to turn it off. | as listed | none | exe | per program, never global |
| `backend` | Which Direct3D implementation the game uses. | auto, d3dmetal, dxvk, wined3d, dxmt | auto | exe | `dxmt` is experimental |
| `launch.args` | Extra arguments for the game, such as a windowed mode. | a list | from inspection | launch | — |

The engine (`engine`) and the bottle-wide diagnostic switches (`debug.*`) are not tuning: switching engines
belongs to gameport-update, and diagnostics to gameport-troubleshoot.

## Frame generation: what is known

Quote the status that `game settings` records for `d3dmetal.frame_generation`, and give these facts before the
question:
- Apple's 4.0b3 Read Me documents no frame-generation switch, although Apple's page lists frame generation among
  the toolkit's Metal features, and the 4.0b3 libraries contain DLSS frame-generation code. That this maps to
  MetalFX frame interpolation is an inference.
- The only known switch is third-party: the runtime's Wine reports Windows' hardware GPU-scheduling capability
  (WDDM 2.7) when `CX_ACTIVE_GRAPHICS_BACKEND=d3dmetal` is set, and the frankea/Whisky fork uses that as its only
  frame-generation switch for DLSS (Streamline) games. gameport sets it for the game's process only.
- **The warning:** one third-party test (Ready or Not on macOS 27.0, an M5, D3DMetal 4.0b2) saw MetalFX work fail
  with frame generation on, and WindowServer's watchdog then ended the whole macOS session. That logs the user
  out and closes every app, so unsaved work anywhere is lost.
- It cannot matter for a game without DLSS frame generation, and nothing was measured on this Mac.
- With the HUD on, its "MetalFX Frame Interpolator" row shows whether frame interpolation engaged.

Never say it works, is safe, or will raise the frame rate.
