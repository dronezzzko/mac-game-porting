---
name: gameport-tune
description: "Adjusts one performance or display setting at a time for a game ported with gameport, and records it so it can be undone: the Metal HUD for the frame rate, a frame-rate cap, MetalFX upscaling for DLSS games, ray tracing, the Metal 3 fallback, AVX advertising under Rosetta, sync mode, Windows version, high-resolution mode, DLL overrides, and the experimental frame-generation switch with its warning. Use when the user wants a gameport game faster, smoother or sharper, wants to see FPS or cap the frame rate, asks about MetalFX, DLSS, ray tracing or frame generation for it, or wants to undo a setting."
argument-hint: "[game id] [what to change]"
allowed-tools:
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game list *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game show *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game settings *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game history *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game launch *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game stop *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game logs *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game undo *)
  - Bash(${CLAUDE_SKILL_DIR}/../../../bin/gameport game confirm *)
---

# Tune a game set up with gameport

What the user asked: $ARGUMENTS

The CLI is "${CLAUDE_SKILL_DIR}/../../../bin/gameport" (always double-quoted), the repository's own tool; it
makes every change. Run it in exactly that spelling, `..` parts included, never by an absolute path or as
bin/gameport from the repository: this skill's permissions match only that spelling, so any other one makes
the user approve every call. The gameport folder is ${CLAUDE_SKILL_DIR}/../../..; only in commands written out
for the user's Terminal is it an absolute path without the `..` parts. Short forms such as `game settings
<id>` below mean that CLI call with `--json --non-interactive`.

## Rules that always hold

1. **Only documented settings.** Offer only the keys `game settings <id>` lists for this game with `available`
   true, and of a key with `values`, only the values whose own `available` is true, in their exact spelling. For a
   key or value that is not available, say why in plain words from its `reasons` instead of offering it (the
   `dll_overrides.<dll>` row has none: it is unavailable only while the game's main program is not recorded);
   `game set` refuses it with 2. [references/settings.md](references/settings.md) explains each one (read it
   when you map the user's goal to a setting). Never invent a key, set an environment variable or registry value
   by hand, or edit anything in the bottle or the game folder.
2. **One setting per change, asked first.** Ask with AskUserQuestion before every `game set` or `game unset`;
   neither is pre-approved, so the user also approves its permission prompt. Keep or undo each change before the
   next; the CLI refuses a second pending change with 94, and `game set` takes exactly one `KEY=VALUE`.
3. **Experimental settings are labelled.** Say "experimental" in the question for any setting whose status says
   so, never mark it as recommended, and add `--experimental` only after the user's explicit yes.
4. **Frame generation** (`d3dmetal.frame_generation`): before asking, quote the status `game settings` records for
   it and give the facts and the WindowServer warning from references/settings.md. Never say it works, is safe, or
   will raise the frame rate.
5. **Measure with the HUD.** gameport cannot read the HUD's numbers yet: the user reads the frame rate on the
   Metal HUD (`hud.enabled`), in the same scene before and after a change.
6. **Every CLI call** has `--json --non-interactive` and the Bash tool's `timeout: 600000`. Branch on `code`; show
   `message` and `next_step.text`; offer `choices` through AskUserQuestion; name the `log` file when something
   failed.
7. **Ask with AskUserQuestion**, never in plain text: at most four options, and wait for the answer.
8. **Never** run `./setup`, `setup`, sudo, `uninstall`, a `delete` or `remove` verb, `xattr` or `spctl`, and never
   pass a licence flag. `--confirm <id>` goes only on a `game undo` that ended with 20, after the user's explicit
   yes (step 5). Read [references/hands-on.md](references/hands-on.md) when a result has a code from 10 to 26.
9. **The root the CLI picks.** Never pass `--root` or set `GAMEPORT_ROOT`: every call works in the root the
   CLI resolves by itself. When a game or a step is not found there, say so and stop; never look for it in
   another root.

## Flow

### 1. Which game

If the user's words above start with a game id, use it. Otherwise run `game list`: with one game, say which and
use it; with several, ask, header "Game", with up to four (the best match first, the rest by id through Other);
with none, suggest `/gameport` with the game's folder first.

### 2. What can change

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game settings <id> --json --non-interactive
```

It gives each setting's current value, default, allowed values and status, and whether it is `available` in this
bottle, with `reasons` when it is not. `game history <id>` shows what was changed before, and whether a change is
still pending: settle a pending change first (launch, then keep or undo as in step 5).

### 3. Choose one setting

Map the user's goal to one available setting (references/settings.md), for example:
- see the frame rate: `hud.enabled`; smoother or capped: `d3dmetal.max_fps`;
- sharper or faster in a game that offers DLSS: `d3dmetal.metalfx`, then DLSS in the game's own settings;
- ray tracing: `d3dmetal.raytracing`; a game that wants AVX: `cpu.advertise_avx`;
- "make it faster" in general: turn on the HUD first, then try one candidate at a time.

Explain what it changes, its scope, its status, and that `game undo <id>` reverts it. Ask, header "Setting":
"Change it" or "Not now" (for frame generation, "Not now (Recommended)" first, then "Turn it on anyway").

### 4. Apply

Close the game if it runs (`game stop <id>`): settings take effect at the next launch. Then:

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game set <id> 'KEY=VALUE' --json --non-interactive
```

with the key and value from step 3, plus `--experimental` when rule 3 applies.

### 5. Try it, then keep or undo

```
"${CLAUDE_SKILL_DIR}/../../../bin/gameport" game launch <id> --json --non-interactive
```

The launch returns while the game runs. Ask, header "Result", "How is the game with this change?": "Keep it"
(better, or as wanted), "Undo it" (the same, worse or broken), "Look again" (launch once more first).
- "Keep it": `game confirm <id> --keep` keeps the change and leaves the recipe's main-menu verdict as it is.
- "Undo it": `game stop <id>`, since the game may still run, then `game undo <id>` reverts it. When the undo ends
  with 20, it would put a snapshot back, saved games included: ask as references/hands-on.md says under 20.
- "Look again": `game stop <id>`, since a second launch is refused with 92 while the first runs, then launch again
  with the same command and ask again.

Then go back to step 3 for the next goal, one setting at a time.

### 6. Report

List what was changed and kept, and what was undone (`game history <id>`). Say how to go back later: the last
change with `/gameport-tune <id> undo`, or one setting to its default the same way, which asks and then runs
`game unset <id> <key>`. When the last change installed a dependency, moved the game to another Wine runtime or
restored a snapshot, its undo puts a snapshot back, saved games included, and asks first (20).

## Reference files

- [references/settings.md](references/settings.md): read when you map a goal to a setting, and before frame
  generation.
- [references/hands-on.md](references/hands-on.md): read when a result has a code from 10 to 26.
- [references/exit-codes.md](references/exit-codes.md): read when a code is not covered above.
