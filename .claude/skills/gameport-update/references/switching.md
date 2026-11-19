# Side by side: proving, switching, rolling back and removing

Runtimes, GPTK builds and engines live side by side in their own folders, any number at once. An engine is one
runtime plus one GPTK build, named `<runtime-id>+<gptk-id>`, or `<runtime-id>+none` without GPTK. A new build or
runtime changes nothing for existing games: each bottle keeps its own engine pin until it is moved. Commands here
are short forms: run each as the skill's CLI path with `--json --non-interactive`.

## See what exists

`gameport gptk list` and `gameport runtime list` show each version, its source and build, its self-test result,
and the games that use it. `runtime list` also shows pinned runtimes that are not installed yet.

## Prove an engine before using it

```
gameport selftest all --engine <engine-id> --require-d3dmetal --json --non-interactive
```

It runs the D3D11 and D3D12 test programs and the media test in a throwaway bottle. On a GPTK engine,
`--require-d3dmetal` demands both proof signals: the adapter D3DMetal reports ("AMD Compatibility Mode" for
4.0b3) and D3DMetal's library loaded in the test process. On a `+none` engine, leave `--require-d3dmetal` out.
84 means the tests rendered without both D3DMetal proof signals, and 85 that a test failed. On 84 or 85 the
engine stays unproven: move no game to it, and it cannot become the default. Read the logs of the run its
`next_step` names (`--keep-bottle` keeps the test bottle).

## Switch one thing at a time

| Scope | Command | Effect |
|---|---|---|
| The default for new games | `gameport gptk use <gptk-id>`, or `gameport runtime use <runtime-id>` | Assembles and self-tests the engine if needed, then changes only the default. Existing games keep their pins. |
| One game | `gameport gptk use <gptk-id> --game <game-id>`, or `gameport runtime use <runtime-id> --game <game-id>` | Assembles the engine if needed, snapshots the game's prefix, then moves it. It runs no self-test. Refused with 92 while the game runs. |

`gameport gptk use none` makes "no GPTK" the default (the fallback renderers). After moving a game, prove the
engine it names with the self-test above unless `gptk list` or `runtime list` shows that engine's self-test
passed; on 84 or 85, roll the game back (below). Then test it with
`gameport game launch <game-id> --test --diagnose --json --non-interactive`, ask what the user sees, and keep it
(`gameport game confirm <game-id> --main-menu yes` when the user sees the main menu) or roll it back. The test
launch returns while the game runs, so close it with `gameport game stop <game-id>` before a rollback. Then the
next game, or the default.

## Roll back

`gameport gptk rollback` and `gameport runtime rollback` re-apply the previous history entry for the default.
With `--game <game-id>`, `gptk rollback` goes back over the game's newest switch that changed its GPTK build, and
`runtime rollback` over its newest one that changed its runtime. When that switch is still the game's newest
change, the rollback undoes it, and when the switch changed the runtime, that undo restores the prefix snapshot
taken before it. When another change came after the switch, the rollback is a new switch instead: it takes a new
pre-switch snapshot and restores nothing. 96 means there is nothing earlier to go back to. A game's rollback is
refused with 92 while it runs: run `gameport game stop <game-id>` first.

When a game's rollback would restore that snapshot, it ends with 20 and changes nothing yet: the whole bottle,
saved games included, would go back to how it was before the switch. Ask with AskUserQuestion, header "Roll
back": the switch, when it was made and that saved games since then go back too, as the result's `message` says;
options "Roll it back" and "Not now", none marked as recommended. Only "Roll it back" is a yes: then run the
result's `next_step.command`, `gameport game undo <game-id> --confirm <game-id>`, and the user approves its
permission prompt. Its `kept_as` names the snapshot that keeps the bottle as it was before the rollback. A
timeout, a dismissed question or other text is "Not now": the game stays on the new engine.

## Remove an old version (only on an explicit request)

`gptk remove <id>` and `runtime remove <id>` are refused with 94 while the default or any game uses that id, and
they need the user's confirmation. Only when the user explicitly asked for a removal, ask with AskUserQuestion,
header "Remove", naming exactly what is removed (a removed runtime can be downloaded again; a removed GPTK build
needs its image again). Options, none marked as recommended: "Remove it", "In Terminal", "Not now". Only
"Remove it" is a yes; a timeout, a dismissed question or other text is "Not now".
- After "Remove it":

  ```
  gameport gptk remove <gptk-id> --confirm <gptk-id> --json --non-interactive
  ```

  or `gameport runtime remove <runtime-id> --confirm <runtime-id> --json --non-interactive`. Neither is
  pre-approved: the user also approves the permission prompt.
- After "In Terminal": give `cd '<gameport folder>' && bin/gameport gptk remove <gptk-id>` (or `runtime remove`);
  it asks the user to type the id there.

## Games still on a fallback

After a GPTK import, the import result's `data.provisional_games` lists the games ported before GPTK was imported
that still play on a provisional fallback (DXVK or vkd3d), each with its `id`, `title` and `command`. Setup's
GPTK step lists them the same way, on screen and as `data.provisional_games` in `setup --json`, and `doctor` names
each one in a `games.<game-id>` warning. Each one moves on its own, asked first: with the per-game switch above
(`gameport gptk use <gptk-id> --game <game-id>`), or with its `command`,
`gameport game set <game-id> engine=default`, which moves it to D3DMetal only once a GPTK engine is the default
(an import with `--no-use` leaves the default as it was). Then the test launch above.
