# Verdicts: what inspect found, in plain words

`inspect` gives its verdict before any bottle exists, from markers in the game's files. Say it plainly, with the
reason the result gives. Never suggest, describe or link a way around an anti-cheat or a DRM, never offer a
crack, and never present Linux data as a macOS verdict.

## The tiers (exit 0)

| Tier | What it means | What to do |
|---|---|---|
| `info` | Nothing blocks the port. The markers are worth knowing: a GOG build (a `goggame-*.info` file, Galaxy DLLs), VAC, or a VMProtect, Arxan, SecuROM, SafeDisc or Denuvo Anti-Tamper hint. | Go on. For Denuvo, add that it limits activations (per PCGamingWiki, five per game in 24 hours), so the bottle should not be rebuilt without need. |
| `needs-store` | The game expects its store client: the Steam DRM wrapper, Steam API DLLs without a GOG info file, or Ubisoft, EA, Rockstar, Battle.net or Epic markers. | Explain that it may refuse to start without its client. gameport's store route (Steam first) is secondary and best effort: `bin/gameport store steam install` sets Steam up in its own bottle, where the user signs in themselves; so far only reaching Steam's sign-in window has been measured, and gameport cannot make a launcher for a game run through Steam yet. Ask "Try it anyway" or "Stop". |
| `online-broken` | Easy Anti-Cheat or BattlEye. Their documented Wine support is for Proton on Linux, so online play they protect is not expected to work here (an inference from Epic's and Valve's documentation). | Say so. Ask "Continue for offline play" (only if the developer ships an offline mode) or "Stop". |
| `per-title` | A kernel-level anti-cheat whose behaviour under Wine varies by game: GameGuard, XIGNCODE3, mhyprot, Denuvo Anti-Cheat, ACE, NetEase or FACEIT. | Say results vary by game. If the result has an AWACY (Are We Anti-Cheat Yet) entry, give its status labelled "Linux status", never as a macOS verdict. Ask "Try it" or "Stop". |

When the AWACY match is by name only, say it may be another game and ask the user to confirm.

## Stops

| Code | What it means | What to say |
|---|---|---|
| 35 `VERDICT_BLOCKED` | Riot Vanguard, EA Javelin, Ricochet, or a game AWACY lists as "Denied" by its store id: an anti-cheat that refuses to run under Wine. | "<Game> uses <anti-cheat>, which refuses to run under Wine, so gameport cannot run it." gameport offers no way around it. Outside gameport, a Windows PC or a cloud-gaming service that carries the game are the alternatives. Stop. |
| 38 `GAME_UNSUPPORTED` | An ARM64 Windows build, or a 16-bit or DOS program. D3DMetal and the Wine runtime here run x86_64 Windows programs under Rosetta. | "gameport has no route for this kind of program." Outside gameport, a DOS emulator is the usual route for a DOS game, and a virtual machine running Windows for other programs. Stop. |
| 34 `NO_WINDOWS_GAME` | No Windows program or supported installer where the user pointed. | Say what the result found there, and that the user can start again with the folder or installer that holds the game's Windows `.exe`. Stop. |

## Backend lines worth explaining

- `d3dmetal`: a 64-bit D3D11 or D3D12 game on Apple's D3DMetal (needs an imported GPTK).
- `dxvk`: D3D10 or D3D11 through DXVK over MoltenVK. Used without GPTK, for games that import `d3d10.dll` (Apple's
  `d3d10.dll` is incomplete), and for 32-bit D3D10 or D3D11 games.
- `wined3d`: D3D9 and older, DirectDraw or OpenGL, through Wine's OpenGL path; slower.
- A 32-bit game never gets D3DMetal: Apple ships only 64-bit libraries.
- `provisional` in a plan means the game uses a fallback because GPTK is not imported; it can move to D3DMetal
  later with one change.
